"""S6 — capacity vs accessible cells on synthetic maps.

Uses the REAL engine functions (backend/app/game: testmaps, capacity.compute_capacity,
placement.mandatory_path_cells) with ruleset candidate-1, plus coefficient alternatives computed
by the same formula. Run with the backend venv:
    backend/.venv/Scripts/python tools/balance/s6_capacity.py
"""

from __future__ import annotations

import math
import os
import sys
import time
import tracemalloc

from common import REPO, manifest, md_table, write_csv, write_json, write_md

sys.path.insert(0, os.environ.get("TB_BACKEND") or str(REPO / "backend"))  # TB_BACKEND: exported snapshot
from app.game import capacity as cap_mod  # noqa: E402
from app.game import placement, rules, testmaps  # noqa: E402

EXP = "S6-capacity-v1"
SEEDS = list(range(10))
SHAPES = {
    "small_room": lambda s: testmaps.small_room(s),
    "small_room_10x8": lambda s: testmaps.small_room(s, cols=10, rows=8),
    "open_field": lambda s: testmaps.open_field(s),
    "corridors": lambda s: testmaps.corridors(s),
    "water": lambda s: testmaps.water(s),
    "rooms_chain3": lambda s: testmaps.rooms_chain(s)[0],
    "large_hall": lambda s: testmaps.large_hall(s),
}
ALT = {  # alternatives for cells_per_enemy / reward (formula identical to the engine's)
    "enemy20": 20, "enemy30(candidate)": 30, "enemy40": 40,
}


def main():
    rs = rules.load("candidate-1")
    rows = []
    tracemalloc.start()
    for shape, fn in SHAPES.items():
        for s in SEEDS:
            t0 = time.perf_counter()
            m = fn(s)
            c = cap_mod.compute_capacity(m, rs)
            try:
                path = placement.mandatory_path_cells(m, ruleset=rs)
            except Exception as exc:  # pragma: no cover - report, do not hide
                path = set()
                print("path error", shape, s, exc)
            c2 = cap_mod.compute_capacity(m, rs, path=path)
            dt = (time.perf_counter() - t0) * 1000
            row = {"shape": shape, "seed": s, "grid": f"{m.grid.cols}x{m.grid.rows}",
                   "total_cells": c2.total_cells if hasattr(c2, "total_cells") else m.grid.cols * m.grid.rows,
                   "free": m.free_cells(), "accessible": c2.accessible, "path_cells": len(path),
                   "usable": c2.usable, "ms": round(dt, 2),
                   **{f"budget_{k}": v for k, v in c2.budgets.items()},
                   "warnings": "; ".join(c2.warnings)}
            for name, cpe in ALT.items():
                row[f"enemies_{name}"] = max(0, min(math.floor(c2.accessible / cpe), c2.usable))
            row["enemies_per_100_acc"] = round(100 * c2.budgets["enemies"] / max(1, c2.accessible), 2)
            row["inaccessible_share"] = round(1 - c2.accessible / max(1, m.free_cells()), 3)
            rows.append(row)
    cur, peak = tracemalloc.get_traced_memory()
    write_csv("S6_capacity.csv", rows)
    write_json("S6_manifest.json", manifest(EXP, seeds=SEEDS, n=len(rows),
                                            params={"ruleset": "candidate-1", "capacity": rs.capacity.model_dump(),
                                                    "alternatives": ALT, "peak_mem_bytes": peak},
                                            notes="REAL ENGINE functions for capacity/path; densities are analysis"))
    md = [f"# S6 — capacity vs accessible cells ({EXP})\n",
          "Label: **real engine functions** (`app.game.capacity.compute_capacity`, `placement.mandatory_path_cells`, "
          "`testmaps`) with ruleset candidate-1; coefficient alternatives computed with the same formula. "
          f"10 seeds per shape. Peak traced memory {peak / 1e6:.1f} MB.\n"]
    shapes = list(SHAPES)
    tab = []
    for sh in shapes:
        r = [x for x in rows if x["shape"] == sh]
        avg = lambda k: sum(x[k] for x in r) / len(r)
        tab.append([sh, r[0]["grid"], f"{avg('accessible'):.0f}", f"{avg('path_cells'):.0f}", f"{avg('usable'):.0f}",
                    f"{avg('budget_containers'):.1f}", f"{avg('budget_enemies'):.1f}",
                    f"{avg('budget_event_triggers'):.1f}", f"{avg('budget_rewards'):.1f}",
                    f"{avg('enemies_enemy20'):.1f}/{avg('enemies_enemy40'):.1f}",
                    f"{avg('inaccessible_share'):.2f}", f"{max(x['ms'] for x in r):.1f}"])
    md.append(md_table(["shape", "grid", "accessible", "path", "usable", "containers", "enemies", "event trig",
                        "rewards", "enemies @20/@40", "inaccessible free share", "max ms"], tab))
    zero = [x for x in rows if x["accessible"] == 0 or x["warnings"]]
    md.append(f"\nRows with warnings / zero access: {len(zero)}\n")
    for x in zero[:10]:
        md.append(f"- {x['shape']} seed {x['seed']}: {x['warnings']}")
    write_md("S6_summary.md", "\n".join(md) + "\n")
    print("S6 done", len(rows))


if __name__ == "__main__":
    main()
