"""Aggregate R04 real-engine series: before/after (paired seeds) and holdout tables in Markdown.

Run: backend/.venv/Scripts/python tools/balance/engine_sim/r2_analyze.py BEFORE.jsonl AFTER.jsonl [HOLDOUT.jsonl]
(paths relative to the R2 output folder). Writes R04_analysis.md and prints it.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import out_dir, wilson  # noqa: E402

OUTS = ("win", "loss", "timeout", "softlock")


def load(name):
    return [json.loads(x) for x in (out_dir() / name).read_text(encoding="utf-8").splitlines() if x.strip()]


def agg(rows, key):
    g = defaultdict(Counter)
    extra = defaultdict(lambda: defaultdict(float))
    for r in rows:
        k = key(r)
        for o in OUTS:
            g[k][o] += r[o]
        g[k]["n"] += r["n"]
        for f in ("one_shots_per_fight", "empty_turns_per_fight", "rounds_mean", "consumables_per_fight",
                  "lost_turns_control_per_fight", "rejections_per_fight"):
            extra[k][f] += r[f] * r["n"]
        extra[k]["max_empty_streak"] = max(extra[k]["max_empty_streak"], r["max_empty_streak"])
        extra[k]["max_control_streak"] = max(extra[k]["max_control_streak"], r["max_control_streak"])
        extra[k]["phase_peak_p95_max"] = max(extra[k]["phase_peak_p95_max"], r["phase_peak_p95"] or 0)
    return g, extra


def rate(c, o):
    lo, hi = wilson(c[o], c["n"])
    return f"{c[o] / c['n']:.3f} [{lo:.3f}, {hi:.3f}]"


def table(title, sets, key, keys=None):
    lines = [f"### {title}", ""]
    hdr = "| group | " + " | ".join(f"{name} win | {name} timeout | {name} softlock" for name, _ in sets) + " |"
    lines += [hdr, "|" + "---|" * (1 + 3 * len(sets))]
    aggs = [agg(rows, key)[0] for _, rows in sets]
    for k in keys or sorted(set().union(*[a.keys() for a in aggs]), key=str):
        cells = []
        for a in aggs:
            c = a.get(k)
            cells += ([rate(c, "win"), rate(c, "timeout"), f"{c['softlock']}/{c['n']}"] if c else ["-", "-", "-"])
        lines.append(f"| {k} | " + " | ".join(cells) + " |")
    return lines + [""]


def main():
    before, after = load(sys.argv[1]), load(sys.argv[2])
    hold = load(sys.argv[3]) if len(sys.argv) > 3 else None
    sets = [("before", before), ("after", after)] + ([("holdout", hold)] if hold else [])
    md = ["# R04 real-engine series: before / after / holdout", ""]
    md += table("by strategy", sets, lambda r: r["strategy"])
    md += table("by difficulty", sets, lambda r: r["difficulty"],
                [d for d in ("easy", "normal", "hard", "very_hard", "deadly") if any(r["difficulty"] == d for r in after)])
    md += table("by party size", sets, lambda r: r["size"])
    md += table("all", sets, lambda r: "all")
    # pacing / control metrics after
    g, ex = agg(after, lambda r: r["strategy"])
    md += ["### pacing and control (after)", "",
           "| strategy | rounds mean | empty turns/fight | max empty streak | one-shots/fight | lost turns to control/fight | max control streak | phase peak p95 (max over cells) | rejections/fight |",
           "|---|---|---|---|---|---|---|---|---|"]
    for k in sorted(g):
        n = g[k]["n"]
        e = ex[k]
        md.append(f"| {k} | {e['rounds_mean'] / n:.2f} | {e['empty_turns_per_fight'] / n:.2f} | {int(e['max_empty_streak'])} | "
                  f"{e['one_shots_per_fight'] / n:.4f} | {e['lost_turns_control_per_fight'] / n:.3f} | {int(e['max_control_streak'])} | "
                  f"{e['phase_peak_p95_max']:.2f} | {e['rejections_per_fight'] / n:.4f} |")
    md.append("")
    # worst timeout cells after (non-random strategies)
    worst = sorted((r for r in after if r["strategy"] != "random"), key=lambda r: -r["timeout"])[:12]
    md += ["### top timeout cells after (scripted strategies)", "", "| party | encounter | strategy | timeout/n | enemy actions |",
           "|---|---|---|---|---|"]
    for r in worst:
        md.append(f"| {r['party']} | {r['encounter']} | {r['strategy']} | {r['timeout']}/{r['n']} | {r['enemy_actions']} |")
    md.append("")
    enc = defaultdict(Counter)
    for r in after:
        if r["strategy"] == "random":
            continue
        enc[r["encounter"]]["win"] += r["win"]
        enc[r["encounter"]]["n"] += r["n"]
    md += ["### encounters by win rate after (scripted strategies, solo+duo)", "", "| encounter | win rate |", "|---|---|"]
    for k, c in sorted(enc.items(), key=lambda kv: kv[1]["win"] / kv[1]["n"]):
        md.append(f"| {k} | {rate(c, 'win')} |")
    text = "\n".join(md) + "\n"
    (out_dir() / "R04_analysis.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
