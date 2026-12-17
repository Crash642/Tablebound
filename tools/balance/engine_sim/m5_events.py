"""M5 (task 2026-12-17 §5.6): event probability sensitivity, real recipients 1-4, sequential pool simulation.

ENGINE functions used: app.game.events.stage1_probability / stage2_probability / occurrence_probability,
app.game.autobalance.event_impact / max_impact (with EVENT_RECIPIENTS patched to k for the recipient study).
MODEL: the sequential pool walk re-implements the documented contract of app/game/events.py (prepared
shuffled order, cursor always advances, one-shot fires once, reshuffle of repeatable events at the end,
at most one event per round boundary with the local pool first, round frequency, subject = one random
living hero for self/ally ops, party ops hit every living hero). It is NOT the engine reducer.

Run: TB_BACKEND=... TB_BALANCE_OUT=... backend/.venv/Scripts/python -X utf8 tools/balance/engine_sim/m5_events.py [sessions]
"""

from __future__ import annotations

import csv
import json
import math
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim import BACKEND, corpus, git_sha, out_dir, seed_for, supported  # noqa: E402

from app.game import autobalance as ab  # noqa: E402
from app.game import events as ev  # noqa: E402
from app.game.rules import load  # noqa: E402


def hp_effect(op: dict, defs: dict) -> tuple[float, float]:
    """(damage, heal) per recipient of one op (instant + periodic summed over duration)."""
    if op["op"] == "damage":
        return op["amount"], 0
    if op["op"] == "heal":
        return 0, op["amount"]
    if op["op"] == "apply_effect":
        e = defs.get(op["effect"], {}).get("effect")
        if not e:
            return 0, 0
        mult = e["duration_turns"] if e["mode"] == "periodic" else 1
        return e.get("damage", 0) * mult, e.get("heal", 0) * mult
    return 0, 0


def recipients(target: str, k: int) -> int:
    return k if target in ("party", "area") else 1


def main():
    sessions = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    t0 = time.time()
    od = out_dir()
    rs = load("candidate-1")
    p2 = ev.stage2_probability(rs)
    # 1. sensitivity
    sens = []
    for i10 in range(0, 101, 5):
        imp = i10 / 10
        p1 = ev.stage1_probability(rs.events, imp)
        pt = ev.occurrence_probability(rs, imp)
        sens.append({"impact": imp, "p1": round(p1, 5), "refused": ev.refused_as_extreme(rs.events, imp), "p_total": round(pt, 5),
                     "p_none_10_checks": round((1 - pt) ** 10, 4), "expected_checks_to_fire": round(1 / pt, 1) if pt else None})
    curves = []
    for steep in (0.5, 0.7, 0.9):
        for pmax in (0.5, 0.6):
            r2 = rs.events.model_copy(update={"steepness": steep, "p_max": pmax})
            for imp in (2, 4, 6, 8, 10):
                p1 = ev.stage1_probability(r2, imp)
                curves.append({"steepness": steep, "p_max": pmax, "impact": imp, "p1": round(p1, 5),
                               "p_total": round(p1 * p2 if p1 >= r2.p_min else 0, 5)})
    max_imp = ab.max_impact(rs)
    # 2. corpus events with real recipients
    defs = {k: v for k, v in corpus().items() if v.get("status", "supported") == "supported"}
    from app.game.dice import CounterRng
    from app.game.engine import Actor, build_context
    from app.game.testmaps import open_field
    from sim import make_version
    catalog = build_context(make_version(open_field(0), []), Actor("system"), rng=CounterRng(), ruleset=rs).catalog
    evs = sorted(supported("event"), key=lambda d: d["id"])
    rows = []
    orig = dict(ab.EVENT_RECIPIENTS)
    for e in evs:
        row = {"event": e["id"], "category": e["category"], "scope": e.get("scope", "any"), "repeatable": e.get("repeatable", False),
               "declared_impact": e["impact"], "has_party_op": any(o.get("target") in ("party", "area") for o in e["ops"]),
               "has_spawn": any(o["op"] == "spawn_encounter" for o in e["ops"]), "save": bool(e.get("save")),
               "p_total_declared": round(ev.occurrence_probability(rs, e["impact"]), 5)}
        for k in (1, 2, 3, 4):
            ab.EVENT_RECIPIENTS.update({"party": float(k), "area": float(k)})
            try:
                imp_k = ab.event_impact(e["ops"], catalog)
            except Exception:
                imp_k = None
            dmg = sum(hp_effect(o, defs)[0] * recipients(o.get("target", ""), k) for o in e["ops"])
            heal = sum(hp_effect(o, defs)[1] * recipients(o.get("target", ""), k) for o in e["ops"])
            row[f"impact_k{k}"] = round(imp_k, 3) if imp_k is not None else None
            row[f"party_dmg_k{k}"] = dmg
            row[f"party_heal_k{k}"] = heal
        ab.EVENT_RECIPIENTS.clear()
        ab.EVENT_RECIPIENTS.update(orig)
        rows.append(row)
    # 3. sequential pool simulation (MODEL of the documented contract)
    sim_rows = []
    rng_master = random.Random(seed_for("M5", "pools"))
    catpool = {c: [e for e in evs if e["category"] == c] for c in ("positive", "negative", "neutral", "story")}
    local_cands = [e for e in evs if e.get("scope", "any") in ("local", "any") and e["category"] != "story"]
    global_cands = [e for e in evs if e.get("scope", "any") in ("global", "any") and e["category"] != "story"]
    hp_ref = {"fragile": 10, "typical": 19}
    for pool_size in (6, 20):
        for k in (1, 2, 3, 4):
            stats = Counter()
            per_session_events, max_neg_streaks, net_hp = [], [], []
            lethal = Counter()
            for s in range(sessions):
                rng = random.Random(seed_for("M5", pool_size, k, s))
                local = rng.sample(local_cands, min(pool_size, len(local_cands)))
                glob = rng.sample(global_cands, min(max(3, pool_size // 3), len(global_cands)))
                pools = []
                for p in (local, glob):
                    order = p[:]
                    rng.shuffle(order)
                    pools.append({"order": order, "cursor": 0, "used": set(), "exhausted": False, "all": p})
                dmg = [0.0] * k
                fired, neg_streak, max_neg = 0, 0, 0
                for rnd in range(1, 41):
                    fired_now = None
                    for pl in pools:
                        if pl["exhausted"] or fired_now:
                            continue
                        if pl["cursor"] >= len(pl["order"]):
                            rep = [e for e in pl["all"] if e.get("repeatable")]
                            if not rep:
                                pl["exhausted"] = True
                                continue
                            pl["order"] = rep[:]
                            rng.shuffle(pl["order"])
                            pl["cursor"] = 0
                        e = pl["order"][pl["cursor"]]
                        pl["cursor"] += 1
                        if e["id"] in pl["used"]:
                            continue
                        p = ev.occurrence_probability(rs, e["impact"])
                        if rng.random() < p:
                            fired_now = e
                            if not e.get("repeatable"):
                                pl["used"].add(e["id"])
                    if fired_now:
                        fired += 1
                        stats[fired_now["category"]] += 1
                        subj = rng.randrange(k)
                        for o in fired_now["ops"]:
                            d_, h_ = hp_effect(o, defs)
                            tg = range(k) if o.get("target") in ("party", "area") else [subj]
                            for t in tg:
                                dmg[t] += d_ - h_
                        if fired_now["category"] == "negative":
                            neg_streak += 1
                            max_neg = max(max_neg, neg_streak)
                        elif fired_now["category"] == "positive":
                            neg_streak = 0
                per_session_events.append(fired)
                max_neg_streaks.append(max_neg)
                net_hp.extend(dmg)
                for name, hp in hp_ref.items():
                    if max(dmg) >= hp:
                        lethal[name] += 1
            net_hp.sort()
            sim_rows.append({"pool_size": pool_size, "heroes": k, "sessions": sessions, "rounds": 40,
                             "events_per_10_rounds": round(statistics.mean(per_session_events) / 4, 3),
                             "share_positive": round(stats["positive"] / max(1, sum(stats.values())), 3),
                             "share_negative": round(stats["negative"] / max(1, sum(stats.values())), 3),
                             "max_negative_streak_p95": sorted(max_neg_streaks)[int(.95 * sessions)],
                             "max_negative_streak_max": max(max_neg_streaks),
                             "net_event_damage_per_hero_p50": net_hp[len(net_hp) // 2],
                             "net_event_damage_per_hero_p95": net_hp[int(.95 * len(net_hp))],
                             "net_event_damage_per_hero_max": net_hp[-1],
                             "p_some_hero_net_dmg_ge_10hp": round(lethal["fragile"] / sessions, 4),
                             "p_some_hero_net_dmg_ge_19hp": round(lethal["typical"] / sessions, 4)})
    for name, data in (("M5_sensitivity.csv", sens), ("M5_curves.csv", curves), ("M5_corpus_events.csv", rows),
                       ("M5_pool_sim.csv", sim_rows)):
        with open(od / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in data for k in r)))
            w.writeheader()
            w.writerows(data)
    summ = {"p2": p2, "max_impact_before_refusal": max_imp,
            "events": len(evs), "by_category": dict(Counter(e["category"] for e in evs)),
            "declared_impact_range": [min(e["impact"] for e in evs), max(e["impact"] for e in evs)],
            "events_with_party_ops": sum(r["has_party_op"] for r in rows),
            "refused_at_k": {k: sum(1 for r in rows if r[f"impact_k{k}"] is not None and ev.refused_as_extreme(rs.events, r[f"impact_k{k}"]))
                             for k in (1, 2, 3, 4)},
            "declared_vs_k2_mismatch": sum(1 for r in rows if r["impact_k2"] is not None and abs(r["impact_k2"] - r["declared_impact"]) > 0.05)}
    (od / "M5_summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False), encoding="utf-8")
    (od / "M5_manifest.json").write_text(json.dumps({"experiment": "M5", "git": git_sha(), "backend_snapshot": BACKEND.parent.name,
                                                     "sessions": sessions, "seed_ns": "M5", "seconds": round(time.time() - t0, 1)}, indent=1),
                                         encoding="utf-8")
    print(json.dumps(summ, indent=1))
    for r in sim_rows:
        print(r)


if __name__ == "__main__":
    main()
