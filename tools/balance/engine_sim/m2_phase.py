"""M2 phase-death risk: exact convolution (MODEL) vs the real engine (ENGINE), task §5.3.

1. Synthetic case of the task text: k independent attacks (+3 vs DEF 9, damage 4, crit +2 on double six,
   double one fails) against a hero with HP 8..16. MODEL = exact convolution; ENGINE = the real reducer
   with k research dummy enemies (attack-only behaviour, attack stat 3) next to a hero whose HP is set
   before the first enemy phase; P(hero down inside ONE enemy phase).
2. Corpus worst case: for every supported encounter x every solo template (first per class), the exact
   probability that the hero goes from full HP to 0 if EVERY enemy of the encounter attacks it once with
   its strongest attack (upper bound of one enemy phase: no movement/range limits, no misses from AI choice).

Run: TB_BACKEND=... TB_BALANCE_OUT=... backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/m2_phase.py [n]
"""

from __future__ import annotations

import csv
import json
import sys
import time
from fractions import Fraction
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import BACKEND, corpus, git_sha, make_version, out_dir, seed_for, supported, wilson  # noqa: E402

from app.game import effects as fx  # noqa: E402
from app.game.dice import CounterRng  # noqa: E402
from app.game.engine import Actor, apply, build_context, new_playthrough  # noqa: E402
from app.game.rules import load  # noqa: E402
from app.game.testmaps import open_field  # noqa: E402


def attack_dist(m: int, defense: int, dmg: int, min_dmg: int = 1) -> dict[int, Fraction]:
    out: dict[int, Fraction] = {}
    for a, b in product(range(1, 7), repeat=2):
        p = Fraction(1, 36)
        hit = not (a == 1 and b == 1) and a + b + m >= defense
        d = 0
        if hit:
            d = max(min_dmg, dmg + (2 if a == 6 and b == 6 else 0))
        out[d] = out.get(d, Fraction(0)) + p
    return out


def convolve(ds: list[dict[int, Fraction]]) -> dict[int, Fraction]:
    acc = {0: Fraction(1)}
    for d in ds:
        nxt: dict[int, Fraction] = {}
        for x, px in acc.items():
            for y, py in d.items():
                nxt[x + y] = nxt.get(x + y, Fraction(0)) + px * py
        acc = nxt
    return acc


def p_down(ds, hp: int) -> float:
    return float(sum((p for v, p in convolve(ds).items() if v >= hp), Fraction(0)))


DUMMY = {"id": "enemy.research.dummy", "kind": "enemy", "name": "Research dummy", "status": "supported", "version": 1,
         "subtype": "bandit", "role": "minion", "family": "research", "origin": "builtin", "setting": "fantasy",
         "behaviour": {"profile": "aggressive", "weights": {"attack": 1.0}},
         "body": {"hp": 50, "stats": {"strength": 0, "dexterity": 0, "intellect": 0, "endurance": 0, "perception": 3, "luck": 0},
                  "attacks": [{"name": "poke", "stat": "perception", "range": 4, "damage": 4, "accuracy": 0}]}}


def engine_synthetic(k: int, hp: int, n: int, template: str) -> tuple[int, int, int]:
    defs = {kk: v for kk, v in corpus().items() if v.get("status", "supported") == "supported"}
    defs = dict(defs)
    defs[DUMMY["id"]] = DUMMY
    enc = {"id": "encounter.research.dummies", "kind": "encounter", "name": "dummies", "status": "supported", "version": 1,
           "origin": "builtin", "setting": "fantasy", "family": "research",
           "members": [{"ref": DUMMY["id"], "count": k}], "difficulty": "normal", "min_cells": 9}
    defs[enc["id"]] = enc
    m = open_field(0, rocks=0.0)
    v = make_version(m, [{"id": "enc", "ref": enc["id"], "cell": {"x": 4, "y": m.grid.rows // 2}}], defs=defs)
    rs = load("candidate-1")
    downs = 0
    hero_def = None
    for r in range(n):
        ctx = build_context(v, Actor("system"), rng=CounterRng(), ruleset=rs)
        pt = new_playthrough(ctx, "m2p", "solo", seed=seed_for("M2-phase", k, hp, r))
        o = apply(pt, {"type": "start", "heroes": [{"id": "h1", "name": "H", "template_id": template}]}, ctx)
        pt = o.state
        h = pt.characters["h1"]
        h.hp = hp
        h.max_hp = hp
        hero_def = fx.defense(ctx, h)
        in_range = sum(1 for e in pt.enemies() if e.alive and ctx.ruleset and fx and
                       max(abs(e.pos.x - h.pos.x), abs(e.pos.y - h.pos.y)) <= 4)
        if in_range != k:
            raise RuntimeError(f"only {in_range}/{k} dummies in range")
        o = apply(pt, {"type": "end_turn", "hero": "h1"}, ctx)
        if not o.state.characters["h1"].alive:
            downs += 1
    return downs, n, hero_def


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    t0 = time.time()
    od = out_dir()
    rows = []
    # template with defense 9 under candidate-1 (berserker family has DEF 9 in M1)
    tmpl = sorted(t["id"] for t in supported("hero_template") if t["class_id"].endswith("berserker"))[0]
    for k in (2, 3, 4):
        for hp in (8, 10, 12, 14, 16):
            dn, nn, hdef = engine_synthetic(k, hp, n if k == 3 else max(500, n // 3), tmpl)
            model = p_down([attack_dist(3, hdef, 4)] * k, hp)
            model_def9 = p_down([attack_dist(3, 9, 4)] * k, hp)
            lo, hi = wilson(dn, nn)
            rows.append({"attacks": k, "hp": hp, "hero_defense_engine": hdef, "model_p_down": round(model, 4),
                         "model_p_down_def9": round(model_def9, 4), "engine_downs": dn, "engine_n": nn,
                         "engine_p_down": round(dn / nn, 4), "engine_ci_lo": round(lo, 4), "engine_ci_hi": round(hi, 4),
                         "model_inside_ci": lo - 1e-9 <= model <= hi + 1e-9})
            print(rows[-1], flush=True)
    # corpus worst case
    rs = load("candidate-1")
    temps = sorted(supported("hero_template"), key=lambda d: d["id"])
    first = {}
    for t in temps:
        first.setdefault(t["class_id"], t["id"])
    from m1_stats import _ctx_and_pt
    hero_stats = {}
    for cid, tid in sorted(first.items()):
        ctx, pt = _ctx_and_pt(rs, heroes=[{"id": "h1", "name": "H", "template_id": tid}])
        ch = pt.characters["h1"]
        hero_stats[tid] = (ch.max_hp, fx.defense(ctx, ch))
    from m1_stats import enemy_table
    et = {e["enemy"]: e for e in enemy_table(rs)}
    worst = []
    for enc in sorted(supported("encounter"), key=lambda d: d["id"]):
        units = [et[m["ref"]] for m in enc["members"] for _ in range(m["count"])]
        for tid, (hp, dfn) in hero_stats.items():
            ds = [attack_dist(u["attack_mod"] or 0, dfn, u["attack_damage"]) for u in units if u["attack_damage"] > 0]
            worst.append({"encounter": enc["id"], "difficulty": enc["difficulty"], "enemies": len(units), "template": tid,
                          "hero_hp": hp, "hero_def": dfn, "p_down_if_all_attack_once": round(p_down(ds, hp), 4),
                          "expected_phase_damage": round(sum(float(sum(v * p for v, p in d.items())) for d in ds), 2)})
    for name, data in (("M2_phase_synthetic.csv", rows), ("M2_phase_corpus_upper.csv", worst)):
        with open(od / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    (od / "M2_phase_manifest.json").write_text(json.dumps({"experiment": "M2-phase", "git": git_sha(),
        "backend_snapshot": BACKEND.parent.name, "n": n, "seed_ns": "M2-phase", "template": tmpl,
        "seconds": round(time.time() - t0, 1)}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
