"""M2 encounter composition analysis of the supported corpus (STRUCTURAL + exact per-attack expectations).

For each of the supported encounters: enemy count, roles, total HP, sum of expected damage per enemy phase
against a reference hero (DEF from the engine for the first template of each class), enemy actions per hero
turn for party sizes 1-4, ranged share, control-capable members. Uses the engine enemy table from m1_stats.

Run: TB_BACKEND=... TB_BALANCE_OUT=... backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/m2_compose.py
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import BACKEND, corpus, git_sha, out_dir, supported  # noqa: E402

from app.game.rules import load  # noqa: E402

from m1_stats import enemy_table, expected_damage  # noqa: E402


def main():
    rs = load("candidate-1")
    et = {e["enemy"]: e for e in enemy_table(rs)}
    defs = corpus()
    rows = []
    for enc in sorted(supported("encounter"), key=lambda d: d["id"]):
        units = [m["ref"] for m in enc["members"] for _ in range(m["count"])]
        roles = Counter(defs[u]["role"] for u in units)
        hp = sum(et[u]["hp"] for u in units)
        ranged = sum(1 for u in units if et[u]["attack_range"] > 1)
        ctrl = sum(1 for u in units if any(defs.get(a, {}).get("attack", {}) and any(
            o.get("op") == "apply_effect" and "stun" in o.get("effect", "") or "root" in o.get("effect", "")
            for o in defs[a]["attack"].get("on_hit", [])) for a in defs[u]["body"].get("abilities", []))
            or any("stun" in o.get("effect", "") or "root" in o.get("effect", "") for at in defs[u]["body"].get("attacks", [])
                   for o in at.get("on_hit", [])))
        row = {"encounter": enc["id"], "difficulty": enc["difficulty"], "enemies": len(units), "roles": dict(roles),
               "total_hp": hp, "mean_enemy_def": round(statistics.mean(et[u]["defense"] for u in units), 2),
               "ranged_members": ranged, "control_members": ctrl, "min_cells": enc.get("min_cells")}
        for dfn in (7, 9, 11, 13):
            row[f"exp_phase_dmg_vs_def{dfn}"] = round(sum(expected_damage(dfn, et[u]["attack_mod"] or 0, et[u]["attack_damage"])
                                                          for u in units if et[u]["attack_damage"] > 0), 2)
        for k in (1, 2, 3, 4):
            row[f"enemy_actions_per_hero_turn_k{k}"] = round(len(units) / k, 2)
        rows.append(row)
    od = out_dir()
    with open(od / "M2_composition.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v) for k, v in r.items()})
    summ = {"encounters": len(rows), "enemy_count_hist": dict(sorted(Counter(r["enemies"] for r in rows).items())),
            "tier_hist": dict(Counter(r["difficulty"] for r in rows)),
            "by_tier": {t: {"mean_enemies": round(statistics.mean(r["enemies"] for r in rows if r["difficulty"] == t), 2),
                            "mean_total_hp": round(statistics.mean(r["total_hp"] for r in rows if r["difficulty"] == t), 1),
                            "mean_phase_dmg_def9": round(statistics.mean(r["exp_phase_dmg_vs_def9"] for r in rows if r["difficulty"] == t), 2)}
                        for t in sorted({r["difficulty"] for r in rows})},
            "git": git_sha(), "backend_snapshot": BACKEND.parent.name}
    (od / "M2_composition_summary.json").write_text(json.dumps(summ, indent=1), encoding="utf-8")
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
