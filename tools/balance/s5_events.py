"""S5 — two-stage event probability from impact; curves; shuffled pool sequential checks (MODEL-ONLY).

Run: python tools/balance/s5_events.py [replicas]
"""

from __future__ import annotations

import math
import sys
from collections import Counter

from common import manifest, md_table, pct, quantile, rng_for, wilson, write_csv, write_json, write_md
from dice_model import DEFAULT_SCALES, p_check

EXP = "S5-events-v1"
R, P_MAX, P_MIN = 2.0, 0.6, 0.01
STAGE2 = "normal"
P2 = p_check(0, STAGE2)  # system roll, no modifier


def curve(kind, impact, steep=None):
    x = max(0.0, impact - R) / R
    if kind == "exp":
        s = 0.7 if steep is None else steep
        return P_MAX * math.exp(-s * x)
    if kind == "power":
        k = 1.01 if steep is None else steep
        return P_MAX * (R / max(impact, R)) ** k
    if kind == "logistic":
        a = math.log(3) if steep is None else steep
        return P_MAX * 2 / (1 + math.exp(a * x))
    raise ValueError(kind)


IMPACTS = [0.5, 1, 2, 3, 4, 6, 8, 10, 14, 20, 30]
MAGNITUDES = {"minor": 1.0, "moderate": 2.0, "strong": 4.0, "severe": 8.0, "extreme": 20.0}


def make_pool(rng, spec):
    """spec: {category: count}. Impacts sampled from an author-like mix."""
    pool = []
    for cat, cnt in sorted(spec.items()):
        for i in range(cnt):
            if cat == "neutral":
                imp = 0.5
            else:
                imp = rng.choices([1, 2, 4, 8], weights=[3, 4, 2, 1])[0]
            pool.append({"id": f"{cat}{i}", "cat": cat, "impact": imp,
                         "repeatable": rng.random() < 0.5 and cat != "story"})
    return pool


def run_session(rng, pool_spec, rounds, heroes, freq, curve_kind):
    pool = make_pool(rng, pool_spec)
    order = pool[:]
    rng.shuffle(order)
    ptr = 0
    fired_once = set()
    attempts, hits = Counter(), Counter()
    timeline = []  # per check: fired category or None
    checks_per_round = heroes if freq == "turn" else 1
    exhausted_at = None
    for rnd in range(rounds):
        for _ in range(checks_per_round):
            if ptr >= len(order):
                order = [e for e in pool if e["repeatable"] or e["id"] not in fired_once]
                rng.shuffle(order)
                ptr = 0
                if not order:
                    exhausted_at = exhausted_at or rnd
                    timeline.append((rnd, None))
                    continue
            ev = order[ptr]
            ptr += 1
            p1 = curve(curve_kind, ev["impact"])
            if p1 < P_MIN:
                timeline.append((rnd, None))  # refused-as-too-extreme events never fire
                continue
            attempts[ev["impact"]] += 1
            occurred = rng.random() < p1 and rng.random() < P2
            if occurred:
                hits[ev["impact"]] += 1
                if not ev["repeatable"]:
                    fired_once.add(ev["id"])
                    order = [e for e in order[:ptr]] + [e for e in order[ptr:] if e["id"] != ev["id"]]
                timeline.append((rnd, ev["cat"]))
            else:
                timeline.append((rnd, None))
    return timeline, attempts, hits, exhausted_at


def gaps_and_bursts(timeline, rounds):
    ev_rounds = sorted({r for r, c in timeline if c})
    per_round = Counter(r for r, c in timeline if c)
    gaps = []
    last = -1
    for r in ev_rounds:
        gaps.append(r - last - 1)
        last = r
    gaps.append(rounds - last - 1)
    bursts = sum(1 for r, n in per_round.items() if n >= 2) + sum(
        1 for r in ev_rounds if r + 1 in per_round)
    return max(gaps) if gaps else rounds, bursts, len([1 for _, c in timeline if c])


def main():
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    seed = 20261217
    curves_tab = []
    for imp in IMPACTS:
        row = {"impact": imp}
        for k in ("exp", "power", "logistic"):
            p1 = curve(k, imp)
            row[f"{k}_p1"] = p1
            row[f"{k}_total"] = p1 * P2
            row[f"{k}_refused"] = p1 < P_MIN
        curves_tab.append(row)
    write_csv("S5_curves.csv", curves_tab)

    scenarios = []
    pool_specs = {"small(5+3+3)": {"positive": 5, "negative": 3, "neutral": 3},
                  "large(12+8+6)": {"positive": 12, "negative": 8, "neutral": 6}}
    agg_rows = []
    pred_rows = []
    for curve_kind in ("exp", "power", "logistic"):
        for pname, spec in pool_specs.items():
            for freq, heroes in (("round", 1), ("round", 2), ("turn", 1), ("turn", 2), ("turn", 4)):
                for rounds in (20, 60):
                    key = f"{EXP}:{curve_kind}:{pname}:{freq}:{heroes}:{rounds}"
                    ev_counts, max_gaps, bursts = [], [], 0
                    att, hit = Counter(), Counter()
                    cats = Counter()
                    exh = 0
                    for r in range(reps):
                        rng = rng_for(key, seed, r)
                        tl, a, h, ex = run_session(rng, spec, rounds, heroes, freq, curve_kind)
                        mg, b, n = gaps_and_bursts(tl, rounds)
                        ev_counts.append(n)
                        max_gaps.append(mg)
                        bursts += b
                        att.update(a)
                        hit.update(h)
                        cats.update(c for _, c in tl if c)
                        exh += 1 if ex is not None else 0
                    ev_counts.sort()
                    max_gaps.sort()
                    agg_rows.append({"curve": curve_kind, "pool": pname, "freq": freq, "heroes": heroes,
                                     "rounds": rounds, "reps": reps,
                                     "events_per_10_rounds": 10 * sum(ev_counts) / (reps * rounds),
                                     "events_p50": quantile(ev_counts, 0.5),
                                     "events_p95": quantile(ev_counts, 0.95),
                                     "max_gap_rounds_p50": quantile(max_gaps, 0.5),
                                     "max_gap_rounds_p95": quantile(max_gaps, 0.95),
                                     "bursts_per_session": bursts / reps,
                                     "exhausted_share": exh / reps,
                                     "cat_mix": dict(sorted(cats.items()))})
                    if pname.startswith("small") and freq == "round" and heroes == 1 and rounds == 60:
                        for imp in sorted(att):
                            lo, hi = wilson(hit[imp], att[imp])
                            pred_rows.append({"curve": curve_kind, "impact": imp, "attempts": att[imp],
                                              "hits": hit[imp], "measured": hit[imp] / att[imp],
                                              "ci_lo": lo, "ci_hi": hi,
                                              "predicted": curve(curve_kind, imp) * P2,
                                              "inside_ci": lo <= curve(curve_kind, imp) * P2 <= hi})
    write_csv("S5_sessions.csv", [{k: v for k, v in r.items() if k != "cat_mix"} for r in agg_rows])
    write_csv("S5_predicted_vs_measured.csv", pred_rows)
    # linked-object trigger multiplier
    linked = [{"impact": imp, "random_p": curve("exp", imp) * P2,
               "linked_x3_p": min(P_MAX, 3 * curve("exp", imp)) * P2, "linked_direct_stage2": P2}
              for imp in (1, 2, 4, 8)]
    write_json("S5_manifest.json", manifest(EXP, seeds=[seed], n=f"{reps} sessions per scenario",
                                            params={"R": R, "p_max": P_MAX, "p_min": P_MIN,
                                                    "stage2": STAGE2, "p2": P2, "pools": pool_specs}))
    md = [f"# S5 — events ({EXP}) — MODEL-ONLY\n",
          f"Stage 1 p1 = curve(impact), reference R={R}, p_max={P_MAX}; p1 < p_min={P_MIN} -> event refused "
          f"(too extreme). Stage 2 = system 2d6 vs `{STAGE2}` ({pct(P2)}). Total = p1 x p2 per check of the "
          "current pool candidate. Curves calibrated to the same anchor p1(2R) ~ p_max/2.\n",
          "\n## Curves: total per-check probability by impact\n"]
    md.append(md_table(["impact", "exp", "power", "logistic", "exp refused?"],
                       [[r["impact"], f"{r['exp_total']:.5f}", f"{r['power_total']:.5f}",
                         f"{r['logistic_total']:.6f}", r["exp_refused"]] for r in curves_tab]))
    md.append("\n## Predicted vs measured per-check occurrence (small pool, per round, 60 rounds)\n")
    md.append(md_table(["curve", "impact", "attempts", "hits", "measured [95% CI]", "predicted", "in CI"],
                       [[r["curve"], r["impact"], r["attempts"], r["hits"],
                         f"{r['measured']:.4f} [{r['ci_lo']:.4f}–{r['ci_hi']:.4f}]", f"{r['predicted']:.4f}",
                         r["inside_ci"]] for r in pred_rows]))
    md.append("\n## Sessions (exp curve)\n")
    md.append(md_table(["pool", "freq", "heroes", "rounds", "events/10 rounds", "events p95", "max gap p50",
                        "max gap p95", "bursts/session", "pool exhausted"],
                       [[r["pool"], r["freq"], r["heroes"], r["rounds"], f"{r['events_per_10_rounds']:.2f}",
                         r["events_p95"], r["max_gap_rounds_p50"], r["max_gap_rounds_p95"],
                         f"{r['bursts_per_session']:.2f}", pct(r["exhausted_share"])]
                        for r in agg_rows if r["curve"] == "exp"]))
    md.append("\n## Curve comparison (small pool, per round, 2 heroes, 60 rounds)\n")
    md.append(md_table(["curve", "events/10 rounds", "max gap p95", "category mix"],
                       [[r["curve"], f"{r['events_per_10_rounds']:.2f}", r["max_gap_rounds_p95"], r["cat_mix"]]
                        for r in agg_rows if r["pool"].startswith("small") and r["freq"] == "round"
                        and r["heroes"] == 2 and r["rounds"] == 60]))
    md.append("\n## Linked object trigger (exp)\n")
    md.append(md_table(["impact", "random", "linked x3 (capped p_max)", "linked direct stage 2"],
                       [[l["impact"], f"{l['random_p']:.4f}", f"{l['linked_x3_p']:.4f}", f"{l['linked_direct_stage2']:.4f}"]
                        for l in linked]))
    write_md("S5_summary.md", "\n".join(md) + "\n")
    print("S5 done")


if __name__ == "__main__":
    main()
