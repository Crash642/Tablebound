"""Analyse M2 paired series: Wilson intervals, paired bootstrap of differences, strata, worst cells.

Run: backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/m2_analyze.py --tag main \
        --ref base --variants base,floor0,... [--holdout-variants base,<cand>] [--out M2_analysis.md]
Reads M2_fights_<tag>_<variant>.csv from TB_BALANCE_OUT; writes M2_analysis.md + M2_table_*.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import out_dir, wilson  # noqa: E402

CELL = ("party", "encounter", "strategy", "geom")


def load(tag, variant):
    p = out_dir() / f"M2_fights_{tag}_{variant.replace('+', '_')}.csv"
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def q(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def summarize(rows) -> dict:
    n = len(rows)
    if not n:
        return {"n": 0}
    win = sum(r["outcome"] == "win" for r in rows)
    lo, hi = wilson(win, n)
    one = sum(int(r["one_shots"]) > 0 for r in rows)
    ol, oh = wilson(one, n)
    anyd = sum(int(r["heroes_dead"]) > 0 for r in rows)
    wins = [r for r in rows if r["outcome"] == "win"]
    loss_hp = [1 - float(r["hp_left"]) for r in wins]
    rounds = [int(r["rounds"]) for r in rows]
    far = [int(r["first_action_round"]) for r in rows if int(r["first_action_round"]) > 0]
    return {"n": n, "win": win / n, "win_lo": lo, "win_hi": hi,
            "loss": sum(r["outcome"] == "loss" for r in rows) / n,
            "timeout": sum(r["outcome"] == "timeout" for r in rows) / n,
            "softlock": sum(r["outcome"] == "softlock" for r in rows),
            "any_death": anyd / n,
            "fights_with_fullhp_down": one / n, "fhd_lo": ol, "fhd_hi": oh,
            "fullhp_downs_per_fight": sum(int(r["one_shots"]) for r in rows) / n,
            "rounds_p50": q(rounds, .5), "rounds_p90": q(rounds, .9), "rounds_p95": q(rounds, .95),
            "hploss_win_p50": q(loss_hp, .5), "hploss_win_p90": q(loss_hp, .9), "hploss_win_p95": q(loss_hp, .95),
            "empty_turns": statistics.mean(int(r["empty_turns"]) for r in rows),
            "max_empty_streak_p95": q([int(r["max_empty_streak"]) for r in rows], .95),
            "first_action_round_mean": statistics.mean(far) if far else None,
            "lost_turns_control": statistics.mean(int(r["lost_turns_control"]) for r in rows),
            "rejections": statistics.mean(int(r["rejections"]) for r in rows)}


def paired_bootstrap(ref_rows, var_rows, metric="win", reps=1000, seed=20261217):
    """Resample CELLS (same party/encounter/strategy/geometry, shared seeds) with replacement."""
    def per_cell(rows):
        g = defaultdict(lambda: [0, 0])
        for r in rows:
            k = tuple(r[c] for c in CELL)
            g[k][1] += 1
            if metric == "win":
                g[k][0] += r["outcome"] == "win"
            elif metric == "fhd":
                g[k][0] += int(r["one_shots"]) > 0
        return g
    a, b = per_cell(ref_rows), per_cell(var_rows)
    keys = sorted(set(a) & set(b))
    if not keys:
        return None
    d = [(b[k][0] - a[k][0], a[k][1]) for k in keys]
    tot = sum(n for _, n in d)
    est = sum(x for x, _ in d) / tot
    rng = random.Random(seed)
    boots = []
    for _ in range(reps):
        s = [d[rng.randrange(len(d))] for _ in range(len(d))]
        boots.append(sum(x for x, _ in s) / sum(n for _, n in s))
    boots.sort()
    return est, boots[int(.025 * reps)], boots[int(.975 * reps) - 1]


def fmt(x, nd=3):
    return "-" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def group(rows, key):
    g = defaultdict(list)
    for r in rows:
        g[key(r)].append(r)
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="main")
    ap.add_argument("--ref", default="base")
    ap.add_argument("--variants", required=True)
    ap.add_argument("--holdout-variants", default="")
    ap.add_argument("--out", default="M2_analysis.md")
    a = ap.parse_args()
    vs = a.variants.split(",")
    data = {v: load(a.tag, v) for v in vs}
    ref = data[a.ref]
    md = [f"# M2 paired engine series ({a.tag})", ""]
    # overall + paired diff
    md += ["## Overall (all cells) and paired difference vs " + a.ref, "",
           "| variant | n | win [Wilson95] | Δwin vs ref [paired bootstrap 95%] | loss | timeout | softlock | any hero death | fights with ≥1 full-HP→0 [Wilson] | full-HP→0 per fight | Δ share full-HP→0 [boot] | rounds p50/p90/p95 | HP loss on win p50/p90/p95 | empty turns | first action round |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    table_rows = []
    for v in vs:
        s = summarize(data[v])
        pb = paired_bootstrap(ref, data[v]) if v != a.ref else None
        pf = paired_bootstrap(ref, data[v], "fhd") if v != a.ref else None
        table_rows.append({"variant": v, **s, "dwin": pb[0] if pb else 0, "dwin_lo": pb[1] if pb else 0, "dwin_hi": pb[2] if pb else 0})
        md.append(f"| {v} | {s['n']} | {s['win']:.3f} [{s['win_lo']:.3f}, {s['win_hi']:.3f}] | "
                  + (f"{pb[0]:+.3f} [{pb[1]:+.3f}, {pb[2]:+.3f}]" if pb else "—")
                  + f" | {s['loss']:.3f} | {s['timeout']:.3f} | {s['softlock']} | {s['any_death']:.3f} | "
                  f"{s['fights_with_fullhp_down']:.3f} [{s['fhd_lo']:.3f}, {s['fhd_hi']:.3f}] | {s['fullhp_downs_per_fight']:.3f} | "
                  + (f"{pf[0]:+.3f} [{pf[1]:+.3f}, {pf[2]:+.3f}]" if pf else "—")
                  + f" | {s['rounds_p50']}/{s['rounds_p90']}/{s['rounds_p95']} | {fmt(s['hploss_win_p50'], 2)}/{fmt(s['hploss_win_p90'], 2)}/{fmt(s['hploss_win_p95'], 2)}"
                  f" | {s['empty_turns']:.2f} | {fmt(s['first_action_round_mean'], 2)} |")
    md.append("")
    strata = [("party size", lambda r: r["size"]), ("tier", lambda r: r["difficulty"]),
              ("strategy", lambda r: r["strategy"]), ("geometry", lambda r: r["geom"]),
              ("size x tier (open field, tactical)", lambda r: f"{r['size']}|{r['difficulty']}" if r["geom"] == "open" and r["strategy"] == "tactical" else None),
              ("solo class (open field, tactical)", lambda r: r["classes"] if r["size"] == "1" and r["geom"] == "open" and r["strategy"] == "tactical" else None)]
    csv_rows = []
    for title, key in strata:
        md += [f"## Win rate by {title}", "",
               "| group | " + " | ".join(f"{v}" for v in vs) + " |", "|---|" + "---|" * len(vs)]
        groups = {v: group(data[v], key) for v in vs}
        keys = sorted(k for k in set().union(*[g.keys() for g in groups.values()]) if k is not None)
        for k in keys:
            cells = []
            for v in vs:
                rs = groups[v].get(k, [])
                s = summarize(rs)
                if s["n"]:
                    cells.append(f"{s['win']:.3f} [{s['win_lo']:.2f},{s['win_hi']:.2f}] fhd {s['fights_with_fullhp_down']:.2f}")
                    csv_rows.append({"stratum": title, "group": k, "variant": v, **s})
                else:
                    cells.append("-")
            md.append(f"| {k} | " + " | ".join(cells) + " |")
        md.append("")
    # encounter x size (open, tactical) for ref and last variant
    last = vs[-1]
    md += [f"## Encounters (open field, tactical): win by party size — {a.ref} → {last}", "",
           "| encounter | tier | enemies | solo | duo | trio | quad |", "|---|---|---|---|---|---|---|"]
    enc_rows = []
    for enc, rs in sorted(group([r for r in ref if r["geom"] == "open" and r["strategy"] == "tactical"], lambda r: r["encounter"]).items()):
        lv = [r for r in data[last] if r["encounter"] == enc and r["geom"] == "open" and r["strategy"] == "tactical"]
        cells = []
        for sz in "1234":
            x = [r for r in rs if r["size"] == sz]
            y = [r for r in lv if r["size"] == sz]
            wx = sum(r["outcome"] == "win" for r in x) / len(x) if x else None
            wy = sum(r["outcome"] == "win" for r in y) / len(y) if y else None
            cells.append(f"{fmt(wx, 2)}→{fmt(wy, 2)}")
            enc_rows.append({"encounter": enc, "size": sz, "ref_win": wx, "last_win": wy})
        md.append(f"| {enc} | {rs[0]['difficulty']} | {rs[0]['enemies']}→{lv[0]['enemies'] if lv else '-'} | " + " | ".join(cells) + " |")
    md.append("")
    # worst cells for the last variant
    cellg = group([r for r in data[last] if r["strategy"] == "tactical"], lambda r: tuple(r[c] for c in CELL))
    worst = sorted(cellg.items(), key=lambda kv: (sum(r["outcome"] == "win" for r in kv[1]) / len(kv[1]), kv[0]))[:20]
    md += [f"## 20 worst cells ({last}, tactical)", "", "| party | encounter | geom | n | win | timeout | full-HP→0 fights | example loss seed rep |",
           "|---|---|---|---|---|---|---|---|"]
    for k, rs in worst:
        loss = next((r["rep"] for r in rs if r["outcome"] != "win"), "-")
        md.append(f"| {k[0]} | {k[1]} | {k[3]} | {len(rs)} | {sum(r['outcome'] == 'win' for r in rs) / len(rs):.2f} | "
                  f"{sum(r['outcome'] == 'timeout' for r in rs) / len(rs):.2f} | {sum(int(r['one_shots']) > 0 for r in rs) / len(rs):.2f} | {loss} |")
    md.append("")
    if a.holdout_variants:
        md += ["## Holdout (independent seed space, not used for choices)", "",
               "| variant | n | win [Wilson] | fights with ≥1 full-HP→0 | timeout | solo | duo | trio | quad |", "|---|---|---|---|---|---|---|---|---|"]
        for v in a.holdout_variants.split(","):
            hr = load("holdout", v)
            s = summarize(hr)
            bys = group(hr, lambda r: r["size"])
            md.append(f"| {v} | {s['n']} | {s['win']:.3f} [{s['win_lo']:.3f}, {s['win_hi']:.3f}] | {s['fights_with_fullhp_down']:.3f} | {s['timeout']:.3f} | "
                      + " | ".join(f"{summarize(bys.get(z, []))['win']:.3f}" if bys.get(z) else "-" for z in "1234") + " |")
            for sz, rs in bys.items():
                csv_rows.append({"stratum": "holdout size", "group": sz, "variant": v, **summarize(rs)})
        md.append("")
    od = out_dir()
    # coverage of definitions actually invoked in the engine runs (union over the variants' manifests)
    cov: dict[str, set] = defaultdict(set)
    for v in vs:
        mf = od / f"M2_manifest_{a.tag}_{v.replace('+', '_')}.json"
        if mf.exists():
            for k, xs in json.loads(mf.read_text(encoding="utf-8")).get("coverage", {}).items():
                cov[k].update(xs)
    if cov:
        md += ["## Invoked in the engine runs (union of variants)", "", "| kind | invoked ids |", "|---|---|"]
        for k, xs in sorted(cov.items()):
            md.append(f"| {k} | {len(xs)} |")
        md.append("")
        (od / f"M2_coverage_{a.tag}.json").write_text(json.dumps({k: sorted(x) for k, x in cov.items()}, indent=1,
                                                                  ensure_ascii=False), encoding="utf-8")
    (od / a.out).write_text("\n".join(md) + "\n", encoding="utf-8")
    for name, rows in (("M2_table_overall.csv", table_rows), ("M2_table_strata.csv", csv_rows), ("M2_table_encounters.csv", enc_rows)):
        keys = list(dict.fromkeys(k for r in rows for k in r))
        with open(od / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
    print("\n".join(md[:20]))


if __name__ == "__main__":
    main()
