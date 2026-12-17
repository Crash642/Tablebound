"""M3 (task 2026-12-17 §5.4, D36): movement of all hero templates under the shipped formula and research
candidates (ENGINE: app.game.effects.movement on a started playthrough, research variants from variants.py),
plus enemy movement and movement-changing effects. Pacing in real fights comes from m2_paired.py runs with
the move variants (first action round, empty turns, idle streaks) — see BALANCE_REPORT.

Run: TB_BACKEND=... TB_BALANCE_OUT=... backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/m3_movement.py
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import BACKEND, corpus, git_sha, out_dir, supported  # noqa: E402
from variants import install_engine_variant, ruleset_for  # noqa: E402

from app.game import effects as fx  # noqa: E402

from m1_stats import _ctx_and_pt, enemy_table  # noqa: E402

VARIANTS = ("base", "floor0", "floor0+move5", "floor0+gearcap1", "floor0+move5+gearcap1")


def main():
    t0 = time.time()
    od = out_dir()
    temps = sorted(supported("hero_template"), key=lambda d: d["id"])
    rows = []
    for v in VARIANTS:
        install_engine_variant(v)
        rs = ruleset_for(v)
        for t in temps:
            ctx, pt = _ctx_and_pt(rs, heroes=[{"id": "h1", "name": "H", "template_id": t["id"]}])
            ch = pt.characters["h1"]
            eff = fx.effective_stats(ctx, ch)
            gear_pen = sum(g.movement_mod for g in fx._gear(ctx, ch))
            w = fx._weapon(ctx, ch)
            rows.append({"variant": v, "template": t["id"], "class": t["class_id"].split(".")[-1], "dex": eff["dexterity"],
                         "gear_movement_mod": gear_pen, "weapon_movement_mod": w.movement_mod if w else 0,
                         "armor": ch.equipped.get("armor"), "shield": ch.equipped.get("shield"), "weapon": ch.equipped.get("weapon"),
                         "movement": fx.movement(ctx, ch)})
    install_engine_variant("base")
    agg = []
    for v in VARIANTS:
        xs = [r for r in rows if r["variant"] == v]
        allm = sorted(r["movement"] for r in xs)
        agg.append({"variant": v, "class": "ALL", "min": allm[0], "median": statistics.median(allm), "max": allm[-1],
                    "hist": dict(sorted(Counter(allm).items())), "spread_max_min": allm[-1] - allm[0]})
        by = {}
        for r in xs:
            by.setdefault(r["class"], []).append(r["movement"])
        for c, m in sorted(by.items()):
            agg.append({"variant": v, "class": c, "min": min(m), "median": statistics.median(m), "max": max(m),
                        "hist": dict(sorted(Counter(m).items())), "spread_max_min": max(m) - min(m)})
    effs = [{"effect": e["id"], "movement_mod": e["effect"].get("movement_mod", 0), "control": e["effect"].get("control", "none"),
             "duration": e["effect"]["duration_turns"]}
            for e in supported("effect") if e["effect"].get("movement_mod") or e["effect"].get("control") in ("root", "stun")]
    from variants import ruleset_for as rf
    en = enemy_table(rf("base"))
    em = sorted(e["movement"] for e in en)
    for name, data in (("M3_movement_templates.csv", rows), ("M3_movement_by_class.csv", agg), ("M3_movement_effects.csv", effs)):
        with open(od / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in data for k in r)))
            w.writeheader()
            for r in data:
                w.writerow({k: (json.dumps(x) if isinstance(x, (dict, list)) else x) for k, x in r.items()})
    summ = {"enemy_movement": {"min": em[0], "median": statistics.median(em), "max": em[-1], "hist": dict(sorted(Counter(em).items()))},
            "all_templates": [a for a in agg if a["class"] == "ALL"]}
    (od / "M3_summary.json").write_text(json.dumps(summ, indent=1), encoding="utf-8")
    (od / "M3_manifest.json").write_text(json.dumps({"experiment": "M3", "git": git_sha(), "backend_snapshot": BACKEND.parent.name,
                                                     "seconds": round(time.time() - t0, 1)}, indent=1), encoding="utf-8")
    for a in agg:
        print(a)
    print(summ["enemy_movement"])


if __name__ == "__main__":
    main()
