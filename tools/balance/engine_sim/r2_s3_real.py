"""R2-S3-real: encounter series on the REAL engine with corpus heroes, encounters and test maps.

Run (from repo root):
  backend/.venv/Scripts/python tools/balance/engine_sim/r2_s3_real.py [n_per_cell] [workers] [ruleset_json]

Cells = parties (12 solo: one template per class; 12 duos) x supported corpus encounters x 4
hero strategies. Each replica has its own engine seed and its own open-field map (4 map seeds).
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import (corpus, git_sha, make_version, out_dir, run_fight, seed_for, supported,  # noqa: E402
                 wilson)

EXP = "R2-S3-real-v2"        # v2: engine with the disengage-only retreat + round counting fix
SEED_NS = "R2-S3-real-v1"    # seeds stay the same across versions so before/after are paired
SEED = 20261217
STRATS = ("aggressive", "kiting", "cautious", "random")
MAP_SEEDS = 4


def parties() -> list[tuple[str, ...]]:
    temps = sorted(supported("hero_template"), key=lambda d: d["id"])
    by_class: dict[str, list[str]] = {}
    for t in temps:
        by_class.setdefault(t["class_id"], []).append(t["id"])
    classes = sorted(by_class)
    solo = [(by_class[c][0],) for c in classes]
    duos = []
    for i, c in enumerate(classes):
        o = classes[(i + 5) % len(classes)]
        duos.append((by_class[c][0], by_class[o][-1]))
    return solo + duos


def encounters() -> list[dict]:
    return sorted(supported("encounter"), key=lambda d: d["id"])


_VERSIONS: dict = {}
_RULESET = None


def _version(enc_id: str, map_seed: int):
    key = (enc_id, map_seed)
    if key not in _VERSIONS:
        from app.game.testmaps import open_field
        m = open_field(map_seed)
        mid = m.grid.rows // 2
        _VERSIONS[key] = make_version(m, [{"id": "enc", "ref": enc_id, "cell": {"x": 12, "y": mid}}])
    return _VERSIONS[key]


def _init(ruleset_path: str | None):
    global _RULESET
    if ruleset_path:
        from app.game.rules import Ruleset
        _RULESET = Ruleset.model_validate(json.loads(Path(ruleset_path).read_text(encoding="utf-8")))


def run_cell(args):
    party, enc_id, strat, n, seed_tag = args
    from policies import POLICIES
    pol = POLICIES[strat]
    heroes = [{"id": f"h{i + 1}", "name": f"H{i + 1}", "template_id": t} for i, t in enumerate(party)]
    res = Counter()
    rounds, hp_left, peaks = [], [], []
    agg = Counter()
    eacts, hacts = Counter(), Counter()
    for r in range(n):
        seed = seed_for(SEED_NS, seed_tag, "+".join(party), enc_id, strat, r)
        fr, _ = run_fight(_version(enc_id, r % MAP_SEEDS), heroes, pol, seed, ruleset=_RULESET)
        res[fr.outcome] += 1
        rounds.append(fr.rounds)
        peaks.append(fr.phase_peak)
        if fr.outcome == "win":
            hp_left.append(fr.hp_left)
        for k in ("consumables", "one_shots", "downs", "lost_turns_control", "rejections", "commands", "checks",
                  "empty_turns"):
            agg[k] += getattr(fr, k)
        agg["max_control_streak"] = max(agg["max_control_streak"], fr.max_control_streak)
        agg["max_empty_streak"] = max(agg["max_empty_streak"], fr.max_empty_streak)
        eacts.update(fr.enemy_actions)
        hacts.update(fr.hero_actions)
    rounds.sort(); hp_left.sort(); peaks.sort()
    q = lambda xs, p: xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None  # noqa: E731
    lo, hi = wilson(res["win"], n)
    return {"party": "+".join(party), "size": len(party), "encounter": enc_id,
            "difficulty": corpus()[enc_id].get("difficulty"), "strategy": strat, "n": n,
            "win": res["win"], "loss": res["loss"], "timeout": res["timeout"], "softlock": res["softlock"],
            "win_rate": res["win"] / n, "win_ci": [lo, hi],
            "rounds_mean": sum(rounds) / n, "rounds_p95": q(rounds, 0.95),
            "hp_left_win_p50": q(hp_left, 0.5), "phase_peak_p95": q(peaks, 0.95),
            **{f"{k}_per_fight": agg[k] / n for k in ("consumables", "one_shots", "downs", "lost_turns_control",
                                                       "rejections", "commands", "checks", "empty_turns")},
            "max_control_streak": agg["max_control_streak"], "max_empty_streak": agg["max_empty_streak"],
            "enemy_actions": dict(eacts), "hero_actions": dict(hacts)}


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    ruleset_path = sys.argv[3] if len(sys.argv) > 3 else None
    tag = sys.argv[4] if len(sys.argv) > 4 else "main"
    cells = [(p, e["id"], s, n, tag) for p in parties() for e in encounters() for s in STRATS]
    t0 = time.time()
    with Pool(workers, initializer=_init, initargs=(ruleset_path,)) as pool:
        rows = pool.map(run_cell, cells, chunksize=8)
    name = f"R04_cells_{tag}_{EXP[-2:]}.jsonl"
    with open(out_dir() / name, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta = {"experiment": EXP, "git": git_sha(), "n_per_cell": n, "cells": len(cells),
            "fights": n * len(cells), "seed_tag": tag, "ruleset_override": ruleset_path,
            "seconds": round(time.time() - t0, 1),
            "command": "backend/.venv/Scripts/python tools/balance/engine_sim/r2_s3_real.py " + " ".join(sys.argv[1:])}
    (out_dir() / f"R04_manifest_{tag}_{EXP[-2:]}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
