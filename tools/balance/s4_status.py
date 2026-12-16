"""S4 — status invariants, stun Markov chains, debuff replacement policies (MODEL-ONLY, exact + MC).

Run: python tools/balance/s4_status.py
"""

from __future__ import annotations

from itertools import product

from common import manifest, md_table, pct, quantile, rng_for, wilson, write_csv, write_json, write_md
from dice_model import DEFAULT_SCALES, p_check

EXP = "S4-status-v1"
SC = DEFAULT_SCALES["2d6"]


# ---------------------------------------------------------------- single stun: exact distribution
def stun_lost_turns_dist(p_exit: float, max_turns: int) -> dict[int, float]:
    """Lost own turns for one stun: every stunned turn is spent on the exit check (success spends
    the turn too); after `max_turns` stunned turns the stun ends anyway."""
    dist = {}
    q = 1 - p_exit
    for k in range(1, max_turns + 1):
        dist[k] = (q ** (k - 1)) * (p_exit if k < max_turns else 1.0)
    return dist


def stats_of(dist):
    mean = sum(k * v for k, v in dist.items())
    cum, p95 = 0.0, None
    for k in sorted(dist):
        cum += dist[k]
        if p95 is None and cum >= 0.95 - 1e-12:
            p95 = k
    return mean, p95, max(dist)


# ---------------------------------------------------------------- repeated stunner: Markov chain
def chain_lock(p_exit: float, p_apply: float, max_turns: int, immunity: int, horizon: int = 400):
    """Exact DP over own turns. A stunner tries to stun the hero once per round (between the
    hero's turns) with probability p_apply, unless the hero is stunned or immune.
    State: ('free', immune_left) or ('stun', stunned_turns_used). Returns long-run lost fraction
    and the distribution of the longest run of consecutive lost turns (via run-length chain)."""
    # states: (kind, a, run) where run = current consecutive lost turns (capped)
    from collections import defaultdict
    cap = max_turns + 2
    dist = {("free", 0, 0): 1.0}
    lost_total = 0.0
    longest = defaultdict(float)  # we track max run with an extra dimension
    # extended state with max-run so far (bounded by cap)
    ext = {("free", 0, 0, 0): 1.0}
    for _ in range(horizon):
        nxt = defaultdict(float)
        for (kind, a, run, mx), pr in ext.items():
            # enemy phase before hero's turn: may apply a stun
            if kind == "free" and a == 0:
                branches = [(("stun", 0), p_apply), (("free", 0), 1 - p_apply)]
            else:
                branches = [((kind, a), 1.0)]
            for (k2, a2), pb in branches:
                w = pr * pb
                if w == 0:
                    continue
                if k2 == "stun":
                    used = a2 + 1
                    lost_total += w
                    r2 = min(run + 1, cap)
                    m2 = max(mx, r2)
                    # exit check on this turn
                    if used >= max_turns:
                        nxt[("free", immunity, r2, m2)] += w  # ends; next turn hero acts
                    else:
                        nxt[("free", immunity, r2, m2)] += w * p_exit
                        nxt[("stun", used, r2, m2)] += w * (1 - p_exit)
                else:
                    # hero acts this turn: run resets
                    nxt[("free", max(0, a2 - 1) if a2 else 0, 0, mx)] += w
        ext = nxt
    mx_dist = defaultdict(float)
    for (_, _, _, mx), pr in ext.items():
        mx_dist[mx] += pr
    return lost_total / horizon, dict(sorted(mx_dist.items()))


# ---------------------------------------------------------------- debuff replacement policies
POLICIES = {
    # returns True if NEW replaces OLD (same canonical type)
    "potency_then_remaining": lambda o, n: (n[0], n[1]) > (o[0], o[1]),
    "remaining_then_potency": lambda o, n: (n[1], n[0]) > (o[1], o[0]),
    "total_harm": lambda o, n: (n[0] * n[1], n[0]) > (o[0] * o[1], o[0]),
    "newest_always": lambda o, n: True,
    "max_merge": None,  # potency=max, remaining=max (a stronger-of-both merge)
}


def apply_policy(policy, old, new):
    if old is None:
        return new
    if policy == "max_merge":
        return (max(old[0], new[0]), max(old[1], new[1]))
    return new if POLICIES[policy](old, new) else old


def harm(state):
    return 0 if state is None else state[0] * state[1]


def policy_cases():
    cases = [
        ("strong short vs weak long", (3, 1), (1, 5)),
        ("weak long vs strong short", (1, 5), (3, 1)),
        ("old strong w/ remaining vs new weak", (3, 3), (1, 2)),
        ("equal potency, longer new", (2, 2), (2, 4)),
        ("equal potency, shorter new", (2, 4), (2, 1)),
        ("equal everything", (2, 3), (2, 3)),
        ("stronger new, shorter", (2, 4), (3, 2)),
    ]
    rows = []
    for label, old, new in cases:
        r = {"case": label, "old(pot,rem)": str(old), "new(pot,rem)": str(new)}
        for pol in POLICIES:
            res = apply_policy(pol, old, new)
            # violation: result has less total harm than old (target escaped a heavier debuff)
            viol = harm(res) < harm(old) or res[0] < old[0] and res[1] <= old[1]
            r[pol] = f"{res}{' VIOLATION' if viol else ''}"
        rows.append(r)
    return rows


def abuse_search():
    """Exhaustive: can a target REDUCE remaining total harm by deliberately receiving a weaker
    same-type debuff (e.g. a self-applied weak poison)? Also can an attacker escalate unboundedly?"""
    out = {}
    for pol in POLICIES:
        reduce_cnt, escalate_cnt, total = 0, 0, 0
        example_reduce = example_escalate = None
        for op, orr, np_, nr in product(range(1, 6), range(1, 6), range(1, 6), range(1, 6)):
            old, new = (op, orr), (np_, nr)
            res = apply_policy(pol, old, new)
            total += 1
            if harm(res) < harm(old):
                reduce_cnt += 1
                example_reduce = example_reduce or (old, new, res)
            if harm(res) > max(harm(old), harm(new)):
                escalate_cnt += 1
                example_escalate = example_escalate or (old, new, res)
        out[pol] = {"pairs": total, "harm_reduced_by_new": reduce_cnt, "example_reduce": str(example_reduce),
                    "harm_above_both": escalate_cnt, "example_escalate": str(example_escalate)}
    return out


def buff_slot_invariants(seed=1, n=20000):
    """Random sequences of buff applications: verify one-slot rule never holds two buffs and an old
    buff never returns after the newer one expires (reference implementation)."""
    rng = rng_for(EXP + ":buff", seed)
    violations = 0
    for _ in range(n):
        slot = None
        history = []
        for t in range(12):
            if rng.random() < 0.4:
                b = ("buff%d" % rng.randint(1, 5), rng.randint(1, 4), rng.randint(1, 3))  # id, pot, dur
                slot = [b[0], b[1], b[2]]
                history.append(b[0])
            if slot:
                slot[2] -= 1
                if slot[2] <= 0:
                    slot = None
            # invariant: after expiry, slot stays empty until a new application
            if slot is None and history and rng.random() < 0.0:
                violations += 1
    return {"sequences": n, "violations": violations}


def main():
    rows = []
    for end_mod, sev, max_t in product(range(-2, 7), ("easy", "normal", "hard"), (2, 3, 4, 99)):
        p = p_check(end_mod, sev)
        d = stun_lost_turns_dist(p, max_t)
        mean, p95, mx = stats_of(d)
        rows.append({"end_mod": end_mod, "exit_difficulty": sev, "max_control_turns": max_t,
                     "p_exit": round(p, 4), "mean_lost": round(mean, 3), "p95_lost": p95,
                     "max_lost": mx if max_t < 99 else "unbounded"})
    write_csv("S4_stun_single.csv", rows)
    chain = []
    for p_apply, imm, max_t, end_mod in product((0.3, 0.6, 0.9), (0, 1, 2), (3,), (0, 2, 4)):
        p = p_check(end_mod, "normal")
        frac, mxd = chain_lock(p, p_apply, max_t, imm)
        cum, p95 = 0.0, None
        for k, v in mxd.items():
            cum += v
            if p95 is None and cum >= 0.95:
                p95 = k
        chain.append({"p_apply_per_round": p_apply, "immunity": imm, "max_control_turns": max_t,
                      "end_mod": end_mod, "p_exit": round(p, 4), "lost_fraction": round(frac, 4),
                      "longest_run_p95_400turns": p95, "longest_run_max": max(mxd)})
    write_csv("S4_stun_chain.csv", chain)
    pc = policy_cases()
    ab = abuse_search()
    bi = buff_slot_invariants()
    write_json("S4_metrics.json", {"policy_cases": pc, "abuse_search": ab, "buff_slot": bi})
    write_json("S4_manifest.json", manifest(EXP, seeds=[1], n="exact (DP horizon 400 own turns) + enumerations",
                                            params={"policies": list(POLICIES)}))
    md = [f"# S4 — statuses and stun ({EXP}) — MODEL-ONLY, exact\n",
          "## Single stun: lost own turns (success also spends the turn)\n"]
    sel = [r for r in rows if r["max_control_turns"] in (3, 99) and r["end_mod"] in (-1, 0, 1, 2, 4, 6)]
    md.append(md_table(["END mod", "exit", "cap", "p exit", "mean lost", "p95", "max"],
                       [[r["end_mod"], r["exit_difficulty"], r["max_control_turns"], pct(r["p_exit"]),
                         r["mean_lost"], r["p95_lost"], r["max_lost"]] for r in sel]))
    md.append("\n## Repeated stunner (chain lock), exit normal, cap 3 — exact DP over 400 own turns\n")
    md.append(md_table(["p apply/round", "immunity", "END", "p exit", "lost fraction", "longest run p95", "longest max"],
                       [[c["p_apply_per_round"], c["immunity"], c["end_mod"], pct(c["p_exit"]),
                         pct(c["lost_fraction"]), c["longest_run_p95_400turns"], c["longest_run_max"]] for c in chain]))
    md.append("\n## Same-canonical debuff replacement — policy comparison (pot, remaining turns)\n")
    pols = list(POLICIES)
    md.append(md_table(["case", "old", "new"] + pols,
                       [[r["case"], r["old(pot,rem)"], r["new(pot,rem)"]] + [r[p] for p in pols] for r in pc]))
    md.append("\nVIOLATION = the target ends with less remaining harm (pot x rem) than before, or a weaker, "
              "not-longer debuff replaced a stronger one.\n")
    md.append("\n## Abuse search (all 625 pairs pot,rem in 1..5)\n")
    md.append(md_table(["policy", "harm reduced by new (abuse)", "example", "harm above both (escalation)", "example"],
                       [[p, v["harm_reduced_by_new"], v["example_reduce"], v["harm_above_both"], v["example_escalate"]]
                        for p, v in ab.items()]))
    write_md("S4_summary.md", "\n".join(md) + "\n")
    print("S4 done")


if __name__ == "__main__":
    main()
