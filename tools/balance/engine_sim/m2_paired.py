"""M2 paired engine series (task 2026-12-17 §5.3 / §5.7): baseline vs research variants on SHARED seeds.

Cells = parties (12 solo, 12 duo, 4 trio, 3 quad) x the 54 supported encounters x strategies x geometry
(open field / maze corridors). The seed of replica r of a cell is seed_for("M2", tag, party, encounter,
strategy, geometry, r) and does NOT depend on the variant, so every variant replays the same dice stream
start (paired comparison). ``tag`` = main | holdout (holdout uses an independent seed space and must not
be used to choose parameters).

One CSV row per fight -> paired bootstrap / Wilson in m2_analyze.py.

Run (repo root):
  TB_BACKEND=<snap>/backend TB_BALANCE_OUT=<out> backend/.venv/Scripts/python -X utf8 \
      tools/balance/engine_sim/m2_paired.py --variants base,floor0 --n 20 --tag main --workers 14
Options: --strats tactical,cautious  --geoms open,corr  --sizes 1,2,3,4  --corr-n 10  --encounters <ids>
         --trace "<variant>|<party>|<enc>|<strat>|<geom>|<rep>" (writes the full log of one fight)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import BACKEND, corpus, git_sha, make_version, out_dir, run_fight, seed_for, supported  # noqa: E402
from variants import defs_for, install_engine_variant, parts, ruleset_for  # noqa: E402

MAP_SEEDS = 4
TRIOS = (("guardian", "mage", "healer"), ("warrior", "ranger", "envoy"), ("berserker", "rogue", "paladin"),
         ("scout", "fortune_seeker", "wanderer"))
QUADS = (("guardian", "mage", "healer", "ranger"), ("warrior", "rogue", "envoy", "paladin"),
         ("berserker", "scout", "fortune_seeker", "wanderer"))


def parties(sizes=(1, 2, 3, 4)) -> list[tuple[str, ...]]:
    temps = sorted(supported("hero_template"), key=lambda d: d["id"])
    by_class: dict[str, list[str]] = {}
    for t in temps:
        by_class.setdefault(t["class_id"].split(".")[-1], []).append(t["id"])
    classes = sorted(by_class)
    out = []
    if 1 in sizes:
        out += [(by_class[c][0],) for c in classes]
    if 2 in sizes:   # same pairing rule as R04
        out += [(by_class[c][0], by_class[classes[(i + 5) % len(classes)]][-1]) for i, c in enumerate(classes)]
    if 3 in sizes:
        out += [tuple(by_class[c][1 % len(by_class[c])] for c in t) for t in TRIOS]
    if 4 in sizes:
        out += [tuple(by_class[c][2 % len(by_class[c])] for c in q) for q in QUADS]
    return out


_V: dict = {}
_RS = None
_VARIANT = "base"
_BASE_DEFS = None


def _init(variant: str):
    global _RS, _VARIANT, _BASE_DEFS
    _VARIANT = variant
    _RS = ruleset_for(variant)
    install_engine_variant(variant)
    _BASE_DEFS = {k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"}


def _geom_map(geom: str, map_seed: int):
    from app.game import testmaps
    if geom == "open":
        m = testmaps.open_field(map_seed)
        return m, {"x": 12, "y": m.grid.rows // 2}
    if geom == "corr":
        m = testmaps.corridors(map_seed, cols=21, rows=13)
        ex = next(p for p in m.points if p.kind == "exit")
        return m, {"x": ex.cell.x, "y": ex.cell.y}
    raise ValueError(geom)


def _version(enc_id: str, geom: str, map_seed: int, size: int):
    corpus_parts = tuple(p for p in parts(_VARIANT) if p in ("comp", "cap1", "cap0", "ehp80", "edmg1", "tmplweap"))
    key = (corpus_parts, enc_id, geom, map_seed, size if any(p.startswith("cap") for p in corpus_parts) else 0)
    if key not in _V:
        m, cell = _geom_map(geom, map_seed)
        defs = defs_for(_VARIANT, _BASE_DEFS, size)
        _V[key] = make_version(m, [{"id": "enc", "ref": enc_id, "cell": cell}], defs=defs)
    return _V[key]


def _policy(strat):
    from policies import POLICIES
    from policies_m2 import POLICIES_M2
    return {**POLICIES, **POLICIES_M2}[strat]


def run_cell(args):
    party, enc_id, strat, geom, n, tag = args[:6]
    r0 = args[6] if len(args) > 6 else 0
    pol = _policy(strat)
    heroes = [{"id": f"h{i + 1}", "name": f"H{i + 1}", "template_id": t} for i, t in enumerate(party)]
    rows = []
    cov = {"abilities": set(), "items": set(), "effects": set(), "enemies": set(), "damage_heal_causes": set()}

    def sink(cmd, logs):
        if cmd.get("type") == "use_ability":
            cov["abilities"].add(cmd["ability"])
        if cmd.get("type") == "use_item":
            cov["items"].add(cmd["item"])
        for e in logs:
            if e.kind in ("debuff_applied", "buff_applied"):
                cov["effects"].add(e.data.get("effect"))
            elif e.kind in ("damage", "heal") and str(e.data.get("cause", "")).startswith(("ability.", "weapon.", "consumable.")):
                cov["damage_heal_causes"].add(e.data.get("cause"))

    for r in range(r0, r0 + n):
        seed = seed_for("M2", tag, "+".join(party), enc_id, strat, geom, r)
        v = _version(enc_id, geom, r % MAP_SEEDS, len(party))
        fr, pt = run_fight(v, heroes, pol, seed, ruleset=_RS, log_sink=sink)
        enemies = [e for e in pt.enemies()]
        cov["enemies"].update(e.ref for e in enemies)
        dead = sum(1 for h in pt.hero_chars() if not h.alive)
        rows.append({"variant": _VARIANT, "tag": tag, "party": "+".join(party), "size": len(party),
                     "classes": "+".join(t.split(".")[1] for t in party), "encounter": enc_id,
                     "difficulty": corpus()[enc_id].get("difficulty"), "strategy": strat, "geom": geom, "rep": r,
                     "seed": seed, "outcome": fr.outcome, "rounds": fr.rounds, "hp_left": round(fr.hp_left, 4),
                     "one_shots": fr.one_shots, "downs": fr.downs, "heroes_dead": dead, "enemies": len(enemies),
                     "empty_turns": fr.empty_turns, "max_empty_streak": fr.max_empty_streak,
                     "first_action_round": fr.first_action_round, "lost_turns_control": fr.lost_turns_control,
                     "max_control_streak": fr.max_control_streak, "rejections": fr.rejections,
                     "consumables": fr.consumables, "phase_peak": round(fr.phase_peak, 4), "commands": fr.commands})
    return rows, {k: sorted(x for x in v if x) for k, v in cov.items()}


def trace(spec: str):
    variant, party, enc, strat, geom, rep = spec.split("|")
    _init(variant)
    tag = "main"
    plist = tuple(party.split("+"))
    seed = seed_for("M2", tag, party, enc, strat, geom, int(rep))
    lines = []

    def sink(cmd, logs):
        lines.append(f"CMD {json.dumps(cmd, ensure_ascii=False)}")
        for e in logs:
            lines.append(f"   {e.kind} {json.dumps(e.data, ensure_ascii=False, default=str)}")
    heroes = [{"id": f"h{i + 1}", "name": f"H{i + 1}", "template_id": t} for i, t in enumerate(plist)]
    fr, pt = run_fight(_version(enc, geom, int(rep) % MAP_SEEDS, len(plist)), heroes, _policy(strat), seed,
                       ruleset=_RS, log_sink=sink)
    name = f"M2_trace_{variant}_{enc.split('.', 1)[1]}_{strat}_{geom}_{rep}.log".replace("+", "_")
    (out_dir() / name).write_text(f"# {spec} seed={seed} outcome={fr.outcome} rounds={fr.rounds}\n" + "\n".join(lines),
                                  encoding="utf-8")
    print(name, fr.outcome, fr.rounds)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="base")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--corr-n", type=int, default=None)
    ap.add_argument("--tag", default="main")
    ap.add_argument("--strats", default="tactical,cautious")
    ap.add_argument("--geoms", default="open,corr")
    ap.add_argument("--corr-strats", default="tactical", help="strategies for the maze geometry (old policies have no path finding)")
    ap.add_argument("--sizes", default="1,2,3,4")
    ap.add_argument("--encounters", default="")
    ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--trace", default="")
    ap.add_argument("--rep-start", type=int, default=0, help="first replica index (extend a series with NEW seeds)")
    ap.add_argument("--file-suffix", default="", help="appended to output file names (e.g. _ext)")
    a = ap.parse_args()
    if a.trace:
        trace(a.trace)
        return
    sizes = tuple(int(x) for x in a.sizes.split(","))
    encs = [e for e in a.encounters.split(",") if e] or [e["id"] for e in sorted(supported("encounter"), key=lambda d: d["id"])]
    corr_n = a.corr_n if a.corr_n is not None else max(1, a.n // 2)
    cells = [(p, e, s, g, (a.n if g == "open" else corr_n), a.tag, a.rep_start)
             for p in parties(sizes) for e in encs for g in a.geoms.split(",")
             for s in (a.strats.split(",") if g == "open" else a.corr_strats.split(","))]
    od = out_dir()
    for variant in a.variants.split(","):
        t0 = time.time()
        with Pool(a.workers, initializer=_init, initargs=(variant,)) as pool:
            res = pool.map(run_cell, cells, chunksize=4)
        rows = [r for rs_, _ in res for r in rs_]
        cov: dict[str, set] = {}
        for _, c in res:
            for k, v in c.items():
                cov.setdefault(k, set()).update(v)
        fn = od / f"M2_fights_{a.tag}_{variant.replace('+', '_')}{a.file_suffix}.csv"
        with open(fn, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        meta = {"experiment": "M2-paired", "variant": variant, "tag": a.tag, "git_head": git_sha(),
                "backend_snapshot": BACKEND.parent.name, "fights": len(rows), "cells": len(cells),
                "n_open": a.n, "n_corr": corr_n, "rep_start": a.rep_start, "strats": a.strats, "geoms": a.geoms, "sizes": a.sizes,
                "parties": ["+".join(p) for p in parties(sizes)], "encounters": encs,
                "seed_ns": "M2", "seconds": round(time.time() - t0, 1),
                "coverage": {k: sorted(v) for k, v in cov.items()},
                "command": "tools/balance/engine_sim/m2_paired.py " + " ".join(sys.argv[1:])}
        (od / f"M2_manifest_{a.tag}_{variant.replace('+', '_')}{a.file_suffix}.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False),
                                                                                 encoding="utf-8")
        print(variant, len(rows), "fights", meta["seconds"], "s", flush=True)


if __name__ == "__main__":
    main()
