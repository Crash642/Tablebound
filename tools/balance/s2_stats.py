"""S2 — enumerate all legal base allocations x classes x derived-formula variants (model-only).

Run: python tools/balance/s2_stats.py
Outputs: S2_builds_<variant>_b<budget>.csv (candidate variant only, full), S2_metrics.json,
S2_manifest.json, S2_summary.md
"""

from __future__ import annotations

from itertools import combinations, product

from common import manifest, md_table, write_csv, write_json, write_md
from stats_model import (BASE_MAX, BASE_MIN, CANDIDATE_VARIANT, CLASS_BY_ID, CLASSES, PILLARS,
                         SHORT, STATS, VARIANTS, effective, utility)

EXP = "S2-stats-v1"
BUDGETS = [8, 10, 12]


def allocations(budget):
    out = []
    for combo in product(range(BASE_MIN, BASE_MAX + 1), repeat=len(STATS)):
        if sum(combo) == budget:
            out.append(dict(zip(STATS, combo)))
    return out


def best_eval(base, cls, variant):
    """Utility of a base allocation for a class; generalist picks its best flex stats."""
    if cls.flex:
        best = None
        for pick in combinations(STATS, cls.flex):
            u = utility(effective(base, cls, pick), cls, variant)
            if best is None or u["total"] > best[0]["total"]:
                best = (u, pick)
        return best
    return utility(effective(base, cls), cls, variant), ()


def fmt_alloc(base):
    return " ".join(f"{SHORT[s]}{base[s]}" for s in STATS)


def pareto_front(items):
    """items: list of (key, vector). Return keys not dominated."""
    front = []
    vecs = [v for _, v in items]
    for i, (k, v) in enumerate(items):
        dominated = False
        for j, w in enumerate(vecs):
            if j != i and all(a >= b for a, b in zip(w, v)) and any(a > b for a, b in zip(w, v)):
                dominated = True
                break
        if not dominated:
            front.append(k)
    return front


def main():
    import sys
    only = sys.argv[1].split(",") if len(sys.argv) > 1 else list(VARIANTS)
    budgets = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else BUDGETS
    metrics = {}
    for variant in only:
        for budget in budgets:
            allocs = allocations(budget)
            key = f"{variant}|b{budget}"
            per_class = {}
            marg = {s: [] for s in STATS}
            marg_by_class = {}
            rows = []
            for cls in CLASSES:
                evals = []
                mc = {s: [] for s in STATS}
                for base in allocs:
                    u, pick = best_eval(base, cls, variant)
                    evals.append((base, u, pick))
                    for s in STATS:
                        if base[s] < BASE_MAX:
                            b2 = dict(base)
                            b2[s] += 1
                            u2, _ = best_eval(b2, cls, variant)
                            d = u2["total"] - u["total"]
                            marg[s].append(d)
                            mc[s].append(d)
                    if variant == CANDIDATE_VARIANT and budget == 10:
                        rows.append({"class": cls.id, "alloc": fmt_alloc(base),
                                     "flex": "+".join(SHORT[x] for x in pick),
                                     "total": round(u["total"], 5),
                                     **{pl: round(u["pillars"][pl], 5) for pl in PILLARS},
                                     "hp": u["derived"]["hp"], "def": u["derived"]["defense"],
                                     "move": u["derived"]["move"]})
                evals.sort(key=lambda t: -t[1]["total"])
                best = evals[0]
                tot = [e[1]["total"] for e in evals]
                # Pareto on pillar vector, within class
                items = [(i, tuple(round(e[1]["pillars"][pl], 9) for pl in PILLARS))
                         for i, e in enumerate(evals)]
                front = pareto_front(items) if variant == CANDIDATE_VARIANT else []
                front_stat_avg = {s: (sum(evals[i][0][s] for i in front) / len(front)) if front else None
                                  for s in STATS}
                per_class[cls.id] = {
                    "best_total": best[1]["total"], "best_alloc": fmt_alloc(best[0]),
                    "best_flex": list(best[2]), "best_pillars": best[1]["pillars"],
                    "mean_total": sum(tot) / len(tot), "worst_total": tot[-1],
                    "pareto_front_size": len(front), "pareto_front_mean_base": front_stat_avg,
                }
                marg_by_class[cls.id] = {s: sum(v) / len(v) for s, v in mc.items() if v}
            mv = {s: sum(v) / len(v) for s, v in marg.items()}
            ranking = sorted(per_class, key=lambda c: -per_class[c]["best_total"])
            metrics[key] = {
                "n_allocations": len(allocs), "per_class": per_class,
                "marginal_value_per_base_point": mv,
                "marginal_value_by_class": marg_by_class,
                "marginal_max_over_min": max(mv.values()) / max(min(mv.values()), 1e-9),
                "dominant_stat": max(mv, key=mv.get), "weakest_stat": min(mv, key=mv.get),
                "class_ranking_best_total": ranking,
                "generalist_rank": ranking.index("wanderer") + 1,
                "best_minus_worst_class": per_class[ranking[0]]["best_total"] - per_class[ranking[-1]]["best_total"],
            }
            if rows:
                write_csv(f"S2_builds_{variant}_b{budget}.csv", rows)
            print(key, "allocs", len(allocs), "dominant", metrics[key]["dominant_stat"],
                  "ratio %.2f" % metrics[key]["marginal_max_over_min"],
                  "generalist rank", metrics[key]["generalist_rank"])

    # Extreme builds / counterexamples (candidate variant, budget 10)
    extremes = [
        ("all-in DEX rogue", "rogue", {"strength": 0, "dexterity": 4, "intellect": 2, "endurance": 0, "perception": 4, "luck": 0}),
        ("glass-cannon mage (END 0)", "mage", {"strength": 0, "dexterity": 2, "intellect": 4, "endurance": 0, "perception": 4, "luck": 0}),
        ("tank guardian (END+STR max)", "guardian", {"strength": 4, "dexterity": 0, "intellect": 0, "endurance": 4, "perception": 2, "luck": 0}),
        ("luck stacker fortune-seeker", "fortune_seeker", {"strength": 0, "dexterity": 4, "intellect": 0, "endurance": 2, "perception": 0, "luck": 4}),
        ("dump-luck warrior", "warrior", {"strength": 4, "dexterity": 2, "intellect": 0, "endurance": 4, "perception": 0, "luck": 0}),
        ("flat generalist 2/2/2/2/1/1", "wanderer", {"strength": 2, "dexterity": 2, "intellect": 2, "endurance": 2, "perception": 1, "luck": 1}),
        ("DEX warrior (wrong stat)", "warrior", {"strength": 0, "dexterity": 4, "intellect": 2, "endurance": 2, "perception": 2, "luck": 0}),
        ("social envoy, no combat", "envoy", {"strength": 0, "dexterity": 0, "intellect": 4, "endurance": 2, "perception": 2, "luck": 2}),
    ]
    ext_rows = []
    for variant in only:
        for label, cid, base in extremes:
            cls = CLASS_BY_ID[cid]
            u, pick = best_eval(base, cls, variant)
            ext_rows.append({"variant": variant, "build": label, "class": cid, "alloc": fmt_alloc(base),
                             "total": round(u["total"], 4),
                             **{pl: round(u["pillars"][pl], 4) for pl in PILLARS},
                             "hp": u["derived"]["hp"], "def": u["derived"]["defense"],
                             "move": u["derived"]["move"]})
    metrics["extremes"] = ext_rows

    # Duo analysis (candidate, b10): best build per class, pair = mean combat, max per check
    from stats_model import CONTEXTS
    best_builds = {}
    allocs10 = allocations(10)
    for cls in CLASSES:
        best = max((best_eval(b, cls, CANDIDATE_VARIANT) for b in allocs10),
                   key=lambda t: t[0]["total"])
        best_builds[cls.id] = best[0]
    duo = []
    wsum = sum(c[2] for c in CONTEXTS)
    for a, b in combinations([c.id for c in CLASSES], 2):
        ua, ub = best_builds[a], best_builds[b]
        tot = 0.0
        for pillar, cid, w, kind, _ in CONTEXTS:
            if kind in ("combat", "derived", "trap_save") or cid in ("stun_exit", "resist_poison", "resist_mind"):
                v = (ua["values"][cid] + ub["values"][cid]) / 2
            else:
                v = max(ua["values"][cid], ub["values"][cid])
            tot += w * v
        duo.append({"pair": f"{a}+{b}", "total": round(tot / wsum, 4)})
    duo.sort(key=lambda r: -r["total"])
    metrics["duo"] = duo
    write_json("S2_metrics.json", metrics)
    write_csv("S2_extremes.csv", ext_rows)
    write_json("S2_manifest.json", manifest(EXP, seeds=[], n="exhaustive enumeration",
                                            params={"budgets": BUDGETS, "base_range": [BASE_MIN, BASE_MAX],
                                                    "variants": VARIANTS}))
    write_summary(metrics)


def write_summary(m):
    md = [f"# S2 — stats, classes, derived formulas ({EXP})\n",
          "MODEL-ONLY. Exhaustive enumeration of base allocations (6 stats, base 0..4, budget B) x 12 "
          "classes x 3 derived-formula variants. Utility = weighted catalog of action contexts "
          "(combat duel proxy vs 4 reference enemies, checks at a difficulty mix easy 25%/normal 45%/"
          "hard 25%/very hard 5% using 2d6+mod with naturals, availability conditions, movement). "
          "Weights are assumptions (see stats_model.CONTEXTS).\n",
          "\n## Marginal value of +1 base point (mean dU over all allocations x classes)\n"]
    rows = []
    for key, v in m.items():
        if "|" not in key:
            continue
        mv = v["marginal_value_per_base_point"]
        rows.append([key, v["n_allocations"]] + [f"{1000 * mv[s]:.1f}" for s in STATS] +
                    [f"{v['marginal_max_over_min']:.2f}", SHORT[v["dominant_stat"]],
                     v["generalist_rank"], f"{1000 * v['best_minus_worst_class']:.1f}"])
    md.append(md_table(["variant|budget", "allocs"] + [SHORT[s] for s in STATS] +
                       ["max/min", "dominant", "generalist rank /12", "best-worst class (milli-U)"], rows))
    md.append("\n(values in milli-utility per base point)\n")
    key = f"{CANDIDATE_VARIANT}|b10"
    v = m[key]
    md.append(f"\n## Candidate {key}: classes (best allocation, mean over all allocations)\n")
    rows = []
    for cid in v["class_ranking_best_total"]:
        pc = v["per_class"][cid]
        rows.append([cid, f"{pc['best_total']:.4f}", pc["best_alloc"], "+".join(SHORT[s] for s in pc["best_flex"]),
                     f"{pc['mean_total']:.4f}", f"{pc['worst_total']:.4f}"] +
                    [f"{pc['best_pillars'][pl]:.3f}" for pl in PILLARS] + [pc["pareto_front_size"]])
    md.append(md_table(["class", "best U", "best alloc", "flex", "mean U", "worst U"] + PILLARS +
                       ["pareto front"], rows))
    md.append(f"\n## Marginal value by class ({key}, milli-U per base point)\n")
    rows = [[cid] + [f"{1000 * v['marginal_value_by_class'][cid][s]:.1f}" for s in STATS]
            for cid in v["class_ranking_best_total"]]
    md.append(md_table(["class"] + [SHORT[s] for s in STATS], rows))
    md.append("\n## Extreme builds / counterexamples (budget 10)\n")
    rows = [[r["variant"], r["build"], r["alloc"], r["total"], r["combat"], r["explore"], r["social"],
             r["fortune"], r["hp"], r["def"], r["move"]] for r in m["extremes"]]
    md.append(md_table(["variant", "build", "alloc", "U", "combat", "explore", "social", "fortune",
                        "HP", "DEF", "move"], rows))
    md.append("\n## Duo (best builds, candidate b10): top 8 and bottom 4 pairs\n")
    d = m["duo"]
    md.append(md_table(["pair", "U"], [[r["pair"], r["total"]] for r in d[:8] + d[-4:]]))
    gen = [r for r in d if "wanderer" in r["pair"]]
    md.append(f"\nGeneralist pairs: best {gen[0]['pair']} {gen[0]['total']}, worst {gen[-1]['pair']} {gen[-1]['total']}; "
              f"overall pair range {d[-1]['total']}–{d[0]['total']}.\n")
    write_md("S2_summary.md", "\n".join(md) + "\n")


if __name__ == "__main__":
    main()
