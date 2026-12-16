"""S9 — pacing metrics on a synthetic exploration session (MODEL-ONLY).

A scene is a chain of rooms (sizes like testmaps.rooms_chain / open areas). The party walks
room to room; room content comes from capacity budgets (S6 formula, candidate coefficients);
random events come from the S5 two-stage model; fights last a number of rounds sampled from the
S3 'hard'-tier duo distribution (approximated). A round is "empty" when no new room/area is
revealed, no object interaction, no event, no fight and no dialogue happens.

Run: python tools/balance/s9_pacing.py [replicas]
"""

from __future__ import annotations

import math
import sys
from collections import Counter

from common import manifest, md_table, pct, quantile, rng_for, wilson, write_csv, write_json, write_md
from s5_events import P2, curve

EXP = "S9-pacing-v1"

PARAM_SETS = {
    "candidate-1": dict(stage2=P2, freq="round", heroes=2, cpc=40, cpe=30, cpt=60, enemy_group=3),
    "events_easy_stage2": dict(stage2=0.583, freq="round", heroes=2, cpc=40, cpe=30, cpt=60, enemy_group=3),
    "per_turn_events": dict(stage2=P2, freq="turn", heroes=2, cpc=40, cpe=30, cpt=60, enemy_group=3),
    "sparse_content": dict(stage2=P2, freq="round", heroes=2, cpc=80, cpe=60, cpt=120, enemy_group=3),
    "dense_content": dict(stage2=P2, freq="round", heroes=2, cpc=20, cpe=15, cpt=30, enemy_group=3),
}
SCENES = {"rooms_chain_5x30": [30] * 5, "big_open_300": [300], "corridor_rooms_mixed": [12, 40, 12, 60, 12, 40]}
MOVE = 5


def fight_rounds(rng):
    return max(2, min(16, round(rng.gauss(6.5, 2.5))))


def session(rng, rooms, ps):
    acc_total = sum(rooms)
    budget_c = math.floor(acc_total / ps["cpc"])
    budget_e = math.floor(acc_total / ps["cpe"])
    budget_t = math.floor(acc_total / ps["cpt"])
    # distribute content to rooms proportional to size (seeded)
    content = [Counter() for _ in rooms]
    for kind, n in (("container", budget_c), ("enemy", budget_e), ("trigger", budget_t)):
        for _ in range(n):
            i = rng.choices(range(len(rooms)), weights=rooms)[0]
            content[i][kind] += 1
    timeline = []  # per round: set of tags
    pool = [rng.choice([1, 1, 2, 2, 4, 8]) for _ in range(11)]
    ptr = 0
    max_threats, spawn_in_fight = 0, 0
    for i, size in enumerate(rooms):
        walk_rounds = max(1, math.ceil(math.sqrt(size) * 1.5 / MOVE))
        objs = content[i]["container"] + content[i]["trigger"]
        enemies = content[i]["enemy"]
        groups = math.ceil(enemies / ps["enemy_group"]) if enemies else 0
        plan = ["reveal"] + ["walk"] * (walk_rounds - 1)
        # interactions spread over walking rounds (an interaction can share a round with walking)
        for k in range(objs):
            plan.append("interact") if k >= len(plan) - 1 else None
        rounds = []
        for k, step in enumerate(plan):
            tags = {step} if step != "walk" else set()
            if k < objs and step == "walk":
                tags.add("interact")
            rounds.append(tags)
        for g in range(groups):
            size_g = min(ps["enemy_group"], enemies - g * ps["enemy_group"])
            for r in range(fight_rounds(rng)):
                rounds.append({"fight", f"threats:{size_g}"})
        for tags in rounds:
            checks = ps["heroes"] if ps["freq"] == "turn" else 1
            for _ in range(checks):
                imp = pool[ptr % len(pool)]
                ptr += 1
                if rng.random() < curve("exp", imp) and rng.random() < ps["stage2"]:
                    tags.add("event")
                    if imp >= 4 and rng.random() < 0.3:  # negative spawn-type event
                        tags.add("spawn")
                        if "fight" in tags:
                            spawn_in_fight += 1
            thr = sum(int(t.split(":")[1]) for t in tags if t.startswith("threats:")) + (2 if "spawn" in tags else 0)
            max_threats = max(max_threats, thr)
            timeline.append(tags)
    return timeline, max_threats, spawn_in_fight


def metrics(timeline):
    empty = [not t for t in timeline]
    streaks, cur = [], 0
    for e in empty:
        if e:
            cur += 1
        else:
            if cur:
                streaks.append(cur)
            cur = 0
    if cur:
        streaks.append(cur)
    return sum(empty), len(timeline), max(streaks) if streaks else 0


def main():
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    seed = 20261217
    rows = []
    for pname, ps in PARAM_SETS.items():
        for sname, rooms in SCENES.items():
            key = f"{EXP}:{pname}:{sname}"
            empt, tot, mx, thr, spawn_fight = 0, 0, [], [], 0
            events, fights = 0, 0
            for r in range(reps):
                rng = rng_for(key, seed, r)
                tl, mthr, sif = session(rng, rooms, ps)
                e, t, m = metrics(tl)
                empt += e
                tot += t
                mx.append(m)
                thr.append(mthr)
                spawn_fight += sif
                events += sum(1 for x in tl if "event" in x)
                fights += sum(1 for x in tl if "fight" in x)
            mx.sort()
            thr.sort()
            lo, hi = wilson(empt, tot)
            rows.append({"params": pname, "scene": sname, "reps": reps, "rounds_mean": tot / reps,
                         "empty_share": empt / tot, "empty_ci_lo": lo, "empty_ci_hi": hi,
                         "max_empty_streak_p50": quantile(mx, 0.5), "max_empty_streak_p95": quantile(mx, 0.95),
                         "events_per_session": events / reps, "fight_round_share": fights / tot,
                         "max_threats_p95": quantile(thr, 0.95), "max_threats_max": thr[-1],
                         "spawn_during_fight_per_session": spawn_fight / reps})
    write_csv("S9_pacing.csv", rows)
    write_json("S9_manifest.json", manifest(EXP, seeds=[seed], n=f"{reps} sessions per cell",
                                            params={"param_sets": PARAM_SETS, "scenes": SCENES}))
    md = [f"# S9 — pacing ({EXP}) — MODEL-ONLY\n",
          "Empty round = no reveal, interaction, event or fight. Threats = simultaneously active enemies "
          "(+2 for an event spawn in that round). Dialogue/quests are NOT modelled (they would reduce empty share).\n"]
    md.append(md_table(["params", "scene", "rounds", "empty share [95% CI]", "max empty streak p50/p95",
                        "events/session", "fight share", "max threats p95/max", "spawn during fight /session"],
                       [[r["params"], r["scene"], f"{r['rounds_mean']:.1f}",
                         f"{pct(r['empty_share'])} [{pct(r['empty_ci_lo'])}–{pct(r['empty_ci_hi'])}]",
                         f"{r['max_empty_streak_p50']:.0f}/{r['max_empty_streak_p95']:.0f}",
                         f"{r['events_per_session']:.2f}", pct(r["fight_round_share"]),
                         f"{r['max_threats_p95']:.0f}/{r['max_threats_max']}",
                         f"{r['spawn_during_fight_per_session']:.3f}"] for r in rows]))
    write_md("S9_summary.md", "\n".join(md) + "\n")
    print("S9 done")


if __name__ == "__main__":
    main()
