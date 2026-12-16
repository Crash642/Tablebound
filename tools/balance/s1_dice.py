"""S1 — exact enumeration of dice families x modifiers x difficulty scale (model-only, exact).

Run: python tools/balance/s1_dice.py
Outputs (ignored dir): S1_dice_table.csv, S1_metrics.json, S1_manifest.json, S1_summary.md
"""

from __future__ import annotations

from common import manifest, md_table, pct, write_csv, write_json, write_md
from dice_model import DEFAULT_SCALES, FAMILIES, LEVELS, MODS

EXP = "S1-dice-v1"
# Target probabilities at reference modifier +2 ("trained" hero) used to calibrate each family
# fairly; the readable DEFAULT_SCALES are compared against this.
REF_MOD = 2
TARGET_AT_REF = {"trivial": 0.92, "easy": 0.80, "normal": 0.60, "hard": 0.38,
                 "very_hard": 0.18, "heroic": 0.07}
TYPICAL_MODS = list(range(0, 6))  # most heroes' effective modifiers in the stat that matters


def calibrated_scale(fam, naturals):
    scale = {}
    for lv in LEVELS:
        best = None
        for t in range(-5, 40):
            p = float(fam.p_success(REF_MOD, t, naturals))
            d = abs(p - TARGET_AT_REF[lv])
            if best is None or d < best[0]:
                best = (d, t)
        scale[lv] = best[1]
    return scale


def table(fam, scale, naturals):
    return {m: {lv: float(fam.p_success(m, scale[lv], naturals)) for lv in LEVELS} for m in MODS}


def metrics(fam, tab):
    cells = [tab[m][lv] for m in MODS for lv in LEVELS]
    meaningful = sum(1 for p in cells if 0.05 <= p <= 0.95)
    sens = []
    for lv in ("easy", "normal", "hard"):
        for m in TYPICAL_MODS[:-1]:
            sens.append(abs(tab[m + 1][lv] - tab[m][lv]))
    bounds = {}
    for lv in LEVELS:
        auto = [m for m in MODS if tab[m][lv] > 0.95]
        pointless = [m for m in MODS if tab[m][lv] < 0.05]
        bounds[lv] = {"automatic_from_mod": min(auto) if auto else None,
                      "pointless_up_to_mod": max(pointless) if pointless else None}
    return {
        "meaningful_cells": meaningful, "total_cells": len(cells),
        "sens_per_plus1_mean_typical": sum(sens) / len(sens),
        "sens_per_plus1_max_typical": max(sens),
        "stat_spread_normal_0_to_5": tab[5]["normal"] - tab[0]["normal"],
        "levels_distinct_at_ref": len({round(tab[REF_MOD][lv], 4) for lv in LEVELS}),
        "max_dice_entered": max(fam.dice_entered(m) for m in MODS),
        "common_physical_dice": fam.common_physical,
        "bounds": bounds,
    }


def main():
    rows, out = [], {}
    for naturals in (True, "fumble", False):
        for fid, fam in FAMILIES.items():
            for scale_kind in ("readable", "calibrated"):
                scale = DEFAULT_SCALES[fid] if scale_kind == "readable" else calibrated_scale(fam, naturals)
                tab = table(fam, scale, naturals)
                key = f"{fid}|{scale_kind}|naturals={naturals}"
                out[key] = {"scale": scale, "metrics": metrics(fam, tab),
                            "at_ref_mod": {lv: tab[REF_MOD][lv] for lv in LEVELS}}
                for m in MODS:
                    for lv in LEVELS:
                        rows.append({"family": fid, "scale": scale_kind, "naturals": naturals,
                                     "modifier": m, "level": lv, "target": scale[lv],
                                     "p_success": round(tab[m][lv], 6)})
    write_csv("S1_dice_table.csv", rows)
    write_json("S1_metrics.json", out)
    write_json("S1_manifest.json", manifest(EXP, seeds=[], n="exact enumeration",
                                            params={"mods": MODS, "levels": LEVELS,
                                                    "ref_mod": REF_MOD, "targets": TARGET_AT_REF}))
    # Markdown summary
    md = [f"# S1 — dice families (exact enumeration, {EXP})\n",
          "MODEL-ONLY, exact arithmetic (fractions). Check = roll + modifier >= target; pool = "
          "count successes. `naturals=True`: extreme natural results always fail/succeed "
          "(2d6: double-1 / double-6; 3d6: <=4 / >=17; d20: 1 / 20; pool: none).\n"]
    for fid, fam in FAMILIES.items():
        nat = "fumble" if fid == "2d6" else True
        key = f"{fid}|readable|naturals={nat}"
        sc = out[key]["scale"]
        md.append(f"\n## {fid} — {fam.describe()} — readable scale {sc} (naturals={nat})\n")
        tab = table(fam, sc, nat)
        md.append(md_table(["mod"] + LEVELS, [[m] + [pct(tab[m][lv]) for lv in LEVELS] for m in MODS]))
        mt = out[key]["metrics"]
        md.append(f"\nmeaningful cells (5–95%): {mt['meaningful_cells']}/{mt['total_cells']}; "
                  f"mean |dP| per +1 (mods 0..5, easy/normal/hard): {pct(mt['sens_per_plus1_mean_typical'])}; "
                  f"max {pct(mt['sens_per_plus1_max_typical'])}; spread normal mod0→5: "
                  f"{pct(mt['stat_spread_normal_0_to_5'])}; max dice to enter: {mt['max_dice_entered']}\n")
        md.append(md_table(["level", "automatic (>95%) from mod", "pointless (<5%) up to mod"],
                           [[lv, mt["bounds"][lv]["automatic_from_mod"], mt["bounds"][lv]["pointless_up_to_mod"]]
                            for lv in LEVELS]))
    md.append("\n## Family comparison (naturals on both sides; 2d6 also fumble-only = candidate)\n")
    cmp_rows = []
    for fid, nat in [(f, True) for f in FAMILIES] + [("2d6", "fumble")]:
        for kind in ("readable", "calibrated"):
            mt = out[f"{fid}|{kind}|naturals={nat}"]["metrics"]
            cmp_rows.append([f"{fid} nat={nat}", kind, f"{mt['meaningful_cells']}/{mt['total_cells']}",
                             pct(mt["sens_per_plus1_mean_typical"]), pct(mt["sens_per_plus1_max_typical"]),
                             pct(mt["stat_spread_normal_0_to_5"]), mt["max_dice_entered"],
                             mt["common_physical_dice"], str(out[f"{fid}|{kind}|naturals={nat}"]["scale"])])
    md.append(md_table(["family", "scale", "meaningful", "mean dP/+1", "max dP/+1",
                        "spread n 0→5", "max dice", "common dice", "targets"], cmp_rows))
    write_md("S1_summary.md", "\n".join(md) + "\n")
    print("S1 done:", len(rows), "rows")


if __name__ == "__main__":
    main()
