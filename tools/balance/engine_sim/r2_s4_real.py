"""R2-S4-real: stun chains and debuff replacement on the REAL engine, compared with tools/balance/s4_status.py.

Part A (stun): a lone hero (synthetic class, no gear, END 0/2/4) next to 1 or 2 stunner enemies whose
melee attack applies a 3-turn stun on hit (exit easy/normal/hard). The hero only ends turns (an editor
test playthrough restores its HP so it never dies). Measured per cell: hit rate of the stunner (= the
model's p_apply), exit-check success rate, lost turns per stun (mean / p95 / max), lost fraction of
own turns, longest run of consecutive lost turns. Model values: s4.stun_lost_turns_dist and
s4.chain_lock fed with the engine's measured p_apply and the model's p_check.

Part B (debuffs): every (old potency, old remaining) x (new potency, new duration) in 1..5 is applied
through the real effects.apply_effect for both ruleset policies; result vs s4.apply_policy and the
'weaker debuff shortened a stronger one' invariant.

Run: backend/.venv/Scripts/python tools/balance/engine_sim/r2_s4_real.py [replicas] [rounds] [workers]
"""

from __future__ import annotations

import copy
import json
import sys
import time
from itertools import product
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import corpus, git_sha, make_version, out_dir, seed_for, wilson  # noqa: E402

EXP = "R2-S4-real-v1"
STAT_KEYS = ("strength", "dexterity", "intellect", "endurance", "perception", "luck")
ACC = {"low": -1, "mid": 2, "high": 6}           # stunner perception = attack modifier (range-2 attack: no STR damage bonus)


def _defs(end: int, sev: str, acc: str) -> dict:
    d = copy.deepcopy({k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"})
    base_t = d["hero_template.berserker.hillman"]
    cls = copy.deepcopy(d[base_t["class_id"]])
    cls.update(id="r2.cls.plain", stat_mods={}, abilities=[], starting_items=[], free_points=0)
    cls.pop("hp_bonus", None)
    d[cls["id"]] = cls
    t = copy.deepcopy(base_t)
    t.update(id="r2.tpl.end", class_id=cls["id"], equipped=[], items=[],
             base_stats={**{s: 0 for s in STAT_KEYS}, "endurance": end})
    d[t["id"]] = t
    d["r2.fx.stun"] = {"id": "r2.fx.stun", "kind": "effect", "name": "R2 stun",
                       "effect": {"canonical": "stun", "polarity": "debuff", "mode": "control", "control": "stun",
                                  "potency": 3, "duration_turns": 3, "exit_check": sev}}
    d["r2.en.stunner"] = {"id": "r2.en.stunner", "kind": "enemy", "name": "stunner", "subtype": "bandit",
                          "role": "minion",
                          "body": {"stats": {**{s: 0 for s in STAT_KEYS}, "perception": ACC[acc], "endurance": 10},
                                   "hp": 60,
                                   "attacks": [{"name": "cosh", "stat": "perception", "range": 2, "damage": 0,
                                                "on_hit": [{"op": "apply_effect", "effect": "r2.fx.stun",
                                                            "target": "enemy"}]}]},
                          "behaviour": {"profile": "aggressive", "weights": {"attack": 1}}}
    return d


def _arena(n_enemies: int):
    from app.game.world import Cell, Grid, MapDef, Point
    m = MapDef(id="r2.pit", name="pit", grid=Grid(cols=5, rows=3, cell_px=64), blocked=["....."] * 3,
               points=[Point(id="entry", kind="entry", cell=Cell(x=2, y=1))])
    pl = [{"id": f"s{i}", "ref": "r2.en.stunner", "cell": {"x": 3 if i == 0 else 1, "y": 1}} for i in range(n_enemies)]
    return m, pl


def stun_cell(args):
    end, sev, acc, n_en, replicas, rounds = args
    from app.game.dice import CounterRng
    from app.game.engine import Actor, apply, build_context, new_playthrough
    from app.game.rules import load
    m, pl = _arena(n_en)
    v = make_version(m, pl, defs=_defs(end, sev, acc))
    base = load("candidate-1")
    # S4 measures control only: hits deal no damage (min_damage_on_hit 0) so the hero never dies mid-stun
    rs = base.model_copy(update={"combat": base.combat.model_copy(update={"min_damage_on_hit": 0})})
    ctx = build_context(v, Actor("system"), rng=CounterRng(), ruleset=rs)
    agg = dict(turns=0, lost=0, stuns=0, attacks=0, hits=0, exits=0, exit_ok=0, longest=[], per_stun=[],
               resisted_immune=0, resisted_controlled=0)
    for r in range(replicas):
        pt = new_playthrough(ctx, "s4", "solo", seed=seed_for(EXP, end, sev, acc, n_en, r), test=True)
        pt = apply(pt, {"type": "start", "heroes": [{"id": "h1", "name": "H", "template_id": "r2.tpl.end"}]}, ctx).state
        run = longest = cur_stun = 0
        while pt.turn.round <= rounds:
            if pt.outcome is not None:
                raise RuntimeError(f"hero died in an S4 run: {pt.outcome}")
            h = pt.characters["h1"]
            cmd = ({"type": "debug_set_hp", "character": "h1", "hp": h.max_hp} if h.hp < h.max_hp
                   else {"type": "end_turn", "hero": "h1"})
            out = apply(pt, cmd, ctx)
            if not out.ok:
                raise RuntimeError(out.rejection)
            pt = out.state
            for e in out.logs:
                if e.kind == "turn_started" and e.data.get("character") == "h1":
                    agg["turns"] += 1
                elif e.kind == "check" and e.data.get("kind") == "stun_exit":
                    agg["lost"] += 1
                    agg["exits"] += 1
                    agg["exit_ok"] += bool(e.data.get("success"))
                    run += 1
                    cur_stun += 1
                    longest = max(longest, run)
                elif e.kind == "check" and e.data.get("kind") == "attack" and e.data.get("actor") != "h1":
                    agg["attacks"] += 1
                    agg["hits"] += bool(e.data.get("success"))
                elif e.kind == "debuff_applied" and e.data.get("target") == "h1":
                    agg["stuns"] += 1
                elif e.kind == "status_resisted" and e.data.get("target") == "h1":
                    agg["resisted_immune" if e.data["reason"] == "control_immunity" else "resisted_controlled"] += 1
                elif e.kind == "status_ended" and e.data.get("target") == "h1" and e.data.get("canonical") == "stun":
                    agg["per_stun"].append(cur_stun)
                    cur_stun = 0
                elif e.kind == "end_turn" and e.data.get("hero") == "h1":
                    run = 0          # the hero acted (ended its own turn by choice)
        agg["longest"].append(longest)
    return (end, sev, acc, n_en), agg


def _q(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def debuff_policies():
    from app.game import effects as fx
    from app.game.engine import Actor, Tx, apply, build_context, new_playthrough
    from app.game.rules import load
    from app.game.state import StatusInst
    import s4_status as s4
    d = copy.deepcopy({k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"})
    for p, r in product(range(1, 6), range(1, 6)):
        d[f"r2.fx.p{p}d{r}"] = {"id": f"r2.fx.p{p}d{r}", "kind": "effect", "name": "poison",
                                "effect": {"canonical": "poison", "polarity": "debuff", "mode": "periodic",
                                           "potency": p, "duration_turns": r, "damage": 1}}
    m, _ = _arena(0)
    v = make_version(m, [], defs=d)
    out = {}
    for policy in ("potency_then_remaining", "total_harm"):
        base = load("candidate-1")
        rs = base.model_copy(update={"statuses": base.statuses.model_copy(update={"debuff_replace": policy})})
        ctx = build_context(v, Actor("system"), ruleset=rs)
        pt0 = new_playthrough(ctx, "d", "solo", seed=1)
        pt0 = apply(pt0, {"type": "start", "heroes": [{"id": "h1", "name": "H",
                                                       "template_id": "hero_template.berserker.hillman"}]}, ctx).state
        mism, viol, total, examples = 0, 0, 0, []
        for op, orr, np_, nr in product(range(1, 6), repeat=4):
            tx = Tx(pt0.model_copy(deep=True), ctx)
            h = tx.pt.characters["h1"]
            h.debuffs["poison"] = StatusInst(ref=f"r2.fx.p{op}d{orr}", canonical="poison", polarity="debuff",
                                             mode="periodic", potency=op, remaining=orr, control="none", source=None)
            fx.apply_effect(tx, h, f"r2.fx.p{np_}d{nr}", None)
            got = (h.debuffs["poison"].potency, h.debuffs["poison"].remaining)
            want = s4.apply_policy(policy, (op, orr), (np_, nr))
            total += 1
            if got != tuple(want):
                mism += 1
                if len(examples) < 5:
                    examples.append({"old": (op, orr), "new": (np_, nr), "engine": got, "model": want})
            if s4.harm(got) < s4.harm((op, orr)):
                viol += 1
        out[policy] = {"pairs": total, "engine_vs_model_mismatch": mism, "harm_reduced_by_new": viol,
                       "mismatch_examples": examples}
    return out


def main():
    replicas = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    t0 = time.time()
    import s4_status as s4
    from dice_model import p_check
    jobs = [(end, sev, acc, n_en, replicas, rounds) for end, sev, acc, n_en in
            product((0, 2, 4), ("easy", "normal", "hard"), ("low", "mid", "high"), (1, 2))]
    with Pool(workers) as pool:
        res = pool.map(stun_cell, jobs)
    rows = []
    for (end, sev, acc, n_en), a in res:
        p_apply = a["hits"] / a["attacks"] if a["attacks"] else 0.0
        p_exit_eng = a["exit_ok"] / a["exits"] if a["exits"] else None
        p_exit_mod = p_check(end, sev)
        mean_m, p95_m, max_m = s4.stats_of(s4.stun_lost_turns_dist(p_exit_mod, 3))
        # model chain: one stun attempt per enemy phase; with 2 stunners per round p = 1-(1-p)^2
        p_round = 1 - (1 - p_apply) ** n_en
        frac_m, mx_m = s4.chain_lock(p_exit_mod, p_round, 3, 1, horizon=rounds)
        ps = a["per_stun"]
        rows.append({"end": end, "exit": sev, "stunner_acc": acc, "stunners": n_en, "hero_turns": a["turns"],
                     "p_apply_engine": round(p_apply, 4), "p_exit_engine": round(p_exit_eng, 4) if p_exit_eng is not None else None,
                     "p_exit_model": round(p_exit_mod, 4),
                     "stuns": a["stuns"], "lost_per_stun_engine": round(sum(ps) / len(ps), 3) if ps else None,
                     "lost_per_stun_model": round(mean_m, 3),
                     "lost_per_stun_p95_engine": _q(ps, 0.95), "lost_per_stun_p95_model": p95_m,
                     "lost_per_stun_max_engine": max(ps) if ps else None,
                     "lost_fraction_engine": round(a["lost"] / a["turns"], 4),
                     "lost_fraction_ci": [round(x, 4) for x in wilson(a["lost"], a["turns"])],
                     "lost_fraction_model": round(frac_m, 4),
                     "longest_run_p95_engine": _q(a["longest"], 0.95), "longest_run_max_engine": max(a["longest"]),
                     "longest_run_max_model": max(mx_m),
                     "resisted_immune": a["resisted_immune"], "resisted_controlled": a["resisted_controlled"]})
    deb = debuff_policies()
    R = out_dir()
    (R / "R05_stun_cells.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (R / "R05_debuff_policies.json").write_text(json.dumps(deb, indent=1), encoding="utf-8")
    meta = {"experiment": EXP, "git": git_sha(), "replicas": replicas, "rounds": rounds, "cells": len(rows),
            "seconds": round(time.time() - t0, 1),
            "command": "backend/.venv/Scripts/python tools/balance/engine_sim/r2_s4_real.py " + " ".join(sys.argv[1:])}
    (R / "R05_manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for r in rows:
        print(r["end"], r["exit"], r["stunner_acc"], r["stunners"], "papp", r["p_apply_engine"],
              "pexit", r["p_exit_engine"], r["p_exit_model"], "lost/stun", r["lost_per_stun_engine"], r["lost_per_stun_model"],
              "frac", r["lost_fraction_engine"], r["lost_fraction_model"], "run95/max", r["longest_run_p95_engine"],
              r["longest_run_max_engine"], "model max", r["longest_run_max_model"])
    print(json.dumps(deb, indent=1))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
