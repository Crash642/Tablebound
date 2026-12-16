"""S3 — encounter Monte Carlo on the candidate model (MODEL-ONLY, not the real engine).

Abstraction: a 1-D lane of cells (distance only, no walls/LOS); melee reach 1 cell, ranged/spell
reach 6. Turn order: all heroes in fixed order, then enemies one by one. A turn = optional move +
at most one meaningful check (attack / ability / stun exit) which ends the turn; drinking a potion
is a simple action. Every attack is a 2d6 check vs defense (double-1 fumbles, double-6 crit +2).
Enemies pick among LEGAL actions by profile weights (illegal filtered first), seeded RNG.

Run: python tools/balance/s3_encounters.py [n_per_cell]
"""

from __future__ import annotations

import sys
from collections import Counter
from itertools import product

from common import (bootstrap_quantile_ci, manifest, md_table, pct, quantile, rng_for, wilson,
                    write_csv, write_json, write_md)
from dice_model import DEFAULT_SCALES, roll_check
from s2_stats import allocations, best_eval
from stats_model import CANDIDATE_VARIANT, CLASS_BY_ID, derived

EXP = "S3-encounters-v1"
SC = DEFAULT_SCALES["2d6"]
REACH = {"melee": 1, "finesse": 1, "ranged": 6, "spell": 6}
ROUND_CAP = 40
STUN = {"exit": "normal", "max_turns": 3, "immunity": 1}
POTION_HEAL = 6
HEAL_AMOUNT, HEAL_CHARGES = 5, 3

ENEMY_STATS = {  # atk, dmg, hp, def, move, reach, ability
    "minion": dict(atk=2, dmg=2, hp=5, def_=8, move=4, reach=1, ability=None),
    "soldier": dict(atk=3, dmg=4, hp=12, def_=9, move=4, reach=1, ability=None),
    "brute": dict(atk=3, dmg=6, hp=18, def_=8, move=3, reach=1, ability=None),
    "archer": dict(atk=3, dmg=3, hp=8, def_=9, move=4, reach=6, ability=None),
    "caster": dict(atk=4, dmg=4, hp=8, def_=8, move=4, reach=6, ability="stun_bolt"),
    "acolyte": dict(atk=2, dmg=2, hp=9, def_=8, move=4, reach=1, ability="mend"),
    "elite": dict(atk=5, dmg=6, hp=28, def_=11, move=4, reach=1, ability=None),
}
PROFILES = {  # relative weights over legal action categories
    "aggressive": {"attack": 6, "advance": 4, "retreat": 0, "hold": 0.5, "ability": 2, "support": 0},
    "defensive": {"attack": 5, "advance": 1, "retreat": 0.5, "hold": 3, "ability": 2, "support": 1},
    "cautious": {"attack": 4, "advance": 0.5, "retreat": 3, "hold": 1, "ability": 2, "support": 0},
    "support": {"attack": 2, "advance": 1, "retreat": 1, "hold": 1, "ability": 2, "support": 6},
}
ENCOUNTERS = {  # id: (distance, [(enemy, profile), ...])
    "two_soldiers": (4, [("soldier", "aggressive"), ("soldier", "aggressive")]),
    "brute": (3, [("brute", "aggressive")]),
    "minion_pack": (5, [("minion", "aggressive")] * 4),
    "archers_guard": (7, [("soldier", "defensive"), ("archer", "cautious"), ("archer", "cautious")]),
    "cult_cell": (6, [("caster", "cautious"), ("acolyte", "support"), ("soldier", "aggressive")]),
    "elite": (3, [("elite", "defensive")]),
}
SOLO_ENCOUNTERS = {
    "one_soldier": (4, [("soldier", "aggressive")]),
    "brute": (3, [("brute", "aggressive")]),
    "minion_pair": (5, [("minion", "aggressive")] * 2),
    "archer_guard": (7, [("minion", "defensive"), ("archer", "cautious")]),
    "caster_pair": (6, [("caster", "cautious"), ("minion", "aggressive")]),
}
DUOS = ["warrior+healer", "guardian+mage", "rogue+ranger", "berserker+scout", "paladin+envoy",
        "wanderer+wanderer", "mage+healer", "warrior+guardian", "fortune_seeker+rogue",
        "scout+mage", "ranger+healer", "wanderer+mage"]
STRATEGIES = ["focus", "careless"]
TIERS = {"normal": (0, 0, 1.0), "hard": (1, 1, 1.5), "deadly": (2, 2, 2.0)}  # +atk, +dmg, x hp


class Unit:
    __slots__ = ("name", "side", "hp", "max_hp", "defense", "move", "attacks", "pos", "stun",
                 "immune", "potions", "heals", "profile", "ability_uses", "end", "cls", "lost")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))


_BEST = {}


def hero_unit(cid, pos):
    if cid not in _BEST:
        cls = CLASS_BY_ID[cid]
        best = None
        for b in allocations(10):
            u, pick = best_eval(b, cls, CANDIDATE_VARIANT)
            if best is None or u["total"] > best[0]["total"]:
                best = (u, pick, b)
        from stats_model import effective
        _BEST[cid] = best + (effective(best[2], cls, best[1]),)
    u = _BEST[cid][0]
    der = u["derived"]
    cls = CLASS_BY_ID[cid]
    atks = [(mode, a[0], a[1], REACH[mode]) for mode, a in der["attacks"].items()]
    # effective END for stun exit
    return Unit(name=cid, side="hero", hp=der["hp"], max_hp=der["hp"], defense=der["defense"],
                move=der["move"], attacks=atks, pos=pos, stun=0, immune=0, potions=1,
                heals=HEAL_CHARGES if "heal" in cls.abilities else 0, profile=None, ability_uses=0,
                end=_BEST[cid][3]["endurance"], cls=cid, lost=0)


def enemy_unit(kind, profile, pos, tier="normal"):
    s = ENEMY_STATS[kind]
    da, dd, mh = TIERS[tier]
    hp = round(s["hp"] * mh)
    return Unit(name=kind, side="enemy", hp=hp, max_hp=hp, defense=s["def_"], move=s["move"],
                attacks=[("ranged" if s["reach"] > 1 else "melee", s["atk"] + da, s["dmg"] + dd, s["reach"])],
                pos=pos, stun=0, immune=0, potions=0, heals=0, profile=profile,
                ability_uses=2 if s["ability"] else 0, end=1, cls=kind, lost=0)


def dist(a, b):
    return abs(a.pos - b.pos)


def step_toward(u, target, max_steps, keep=0):
    d = target.pos - u.pos
    want = abs(d) - max(keep, 1)
    steps = max(0, min(max_steps, want))
    u.pos += steps if d > 0 else -steps


def attack(rng, att, tgt, atk, stats):
    mode, mod, dmg, reach = atk
    ok, crit, _ = roll_check(rng, mod, tgt.defense)
    stats["checks"] += 1
    if ok:
        tgt.hp -= max(1, dmg + (2 if crit else 0))
    return ok


def stun_phase(rng, u, end_stat, stats):
    """Returns True if the unit's turn is consumed by the stun."""
    if u.stun <= 0:
        if u.immune > 0:
            u.immune -= 1
        return False
    ok, _, _ = roll_check(rng, end_stat, SC[STUN["exit"]])
    u.stun -= 1
    u.lost += 1
    stats["stun_lost_turns"] += 1
    if ok or u.stun <= 0:
        u.stun = 0
        u.immune = STUN["immunity"]
    return True


def hero_turn(rng, h, heroes, enemies, strategy, stats, end_stat):
    if stun_phase(rng, h, end_stat, stats):
        return
    # simple action: potion when low (does not end the turn)
    if h.potions and h.hp <= 0.4 * h.max_hp and strategy == "focus" or (h.potions and h.hp <= 0.25 * h.max_hp):
        h.hp = min(h.max_hp, h.hp + POTION_HEAL)
        h.potions -= 1
        stats["potions"] += 1
    # healer: heal ends the turn (counted as the meaningful action, no roll), limited charges
    if h.heals:
        wounded = [a for a in heroes if a.hp > 0 and a.hp <= (0.5 if strategy == "focus" else 0.3) * a.max_hp]
        if wounded:
            t = min(wounded, key=lambda a: a.hp / a.max_hp)
            t.hp = min(t.max_hp, t.hp + HEAL_AMOUNT)
            h.heals -= 1
            stats["heals"] += 1
            return
    alive = [e for e in enemies if e.hp > 0]
    if not alive:
        return
    best_atk = max(h.attacks, key=lambda a: (a[2] * 1.0, a[3]))
    ranged = [a for a in h.attacks if a[3] > 1]
    if strategy == "focus":
        target = min(alive, key=lambda e: (e.hp, dist(h, e)))
    else:
        target = min(alive, key=lambda e: dist(h, e))
    atk = best_atk
    if ranged and dist(h, target) > 1:
        atk = max(ranged, key=lambda a: a[2])
    if dist(h, target) > atk[3]:
        step_toward(h, target, h.move, keep=1 if atk[3] == 1 else 0)
    if dist(h, target) <= atk[3]:
        attack(rng, h, target, atk, stats)


def enemy_turn(rng, e, heroes, enemies, stats, hero_end):
    if stun_phase(rng, e, 1, stats):
        return
    alive_h = [h for h in heroes if h.hp > 0]
    if not alive_h:
        return
    target = min(alive_h, key=lambda h: (dist(e, h), h.hp))
    atk = e.attacks[0]
    w = PROFILES[e.profile]
    legal = {}
    in_range = dist(e, target) <= atk[3]
    if in_range:
        legal["attack"] = w["attack"]
    if dist(e, target) > atk[3] or (atk[3] == 1 and dist(e, target) > 1):
        legal["advance"] = w["advance"]
    if any(dist(e, h) <= 1 for h in alive_h):
        legal["retreat"] = w["retreat"]
    legal["hold"] = w["hold"]
    kind = ENEMY_STATS[e.name]["ability"]
    if kind == "stun_bolt" and e.ability_uses > 0 and in_range and target.immune == 0 and target.stun == 0:
        legal["ability"] = w["ability"]
    wounded = [a for a in enemies if a.hp > 0 and a.hp < a.max_hp * 0.6 and a is not e]
    if kind == "mend" and e.ability_uses > 0 and wounded:
        legal["support"] = w["support"]
    legal = {k: v for k, v in legal.items() if v > 0}
    if not legal:
        stats["enemy_actions"]["no_legal"] += 1
        return
    keys = sorted(legal)
    choice = rng.choices(keys, weights=[legal[k] for k in keys])[0]
    stats["enemy_actions"][f"{e.profile}:{choice}"] += 1
    if choice == "attack":
        attack(rng, e, target, atk, stats)
    elif choice == "advance":
        step_toward(e, target, e.move, keep=1 if atk[3] == 1 else 0)
        if dist(e, target) <= atk[3]:
            attack(rng, e, target, atk, stats)
    elif choice == "retreat":
        e.pos += e.move if e.pos >= target.pos else -e.move
        if atk[3] > 1 and dist(e, target) <= atk[3]:
            attack(rng, e, target, atk, stats)
    elif choice == "ability":
        e.ability_uses -= 1
        ok = attack(rng, e, target, (atk[0], atk[1], 2, atk[3]), stats)
        if ok and target.hp > 0:
            target.stun = STUN["max_turns"]
            stats["stuns_applied"] += 1
    elif choice == "support":
        e.ability_uses -= 1
        t = min(wounded, key=lambda a: a.hp / a.max_hp)
        t.hp = min(t.max_hp, t.hp + 4)


def fight(rng, party, enc, strategy, tier="normal"):
    distance, members = enc
    heroes = [hero_unit(cid, -i) for i, cid in enumerate(party)]
    end_stats = {h.name: h.end for h in heroes}
    enemies = [enemy_unit(k, p, distance + i % 2, tier) for i, (k, p) in enumerate(members)]
    stats = {"checks": 0, "potions": 0, "heals": 0, "stun_lost_turns": 0, "stuns_applied": 0,
             "enemy_actions": Counter(), "max_phase_damage_frac": 0.0, "one_shots": 0, "downs": 0}
    total_hp = sum(h.max_hp for h in heroes)
    for rnd in range(1, ROUND_CAP + 1):
        for h in heroes:
            if h.hp > 0:
                hero_turn(rng, h, heroes, enemies, strategy, stats, end_stats[h.name])
        if all(e.hp <= 0 for e in enemies):
            return "win", rnd, heroes, stats
        before = {id(h): h.hp for h in heroes}
        for e in enemies:
            if e.hp > 0:
                enemy_turn(rng, e, heroes, enemies, stats, end_stats)
        lost = sum(max(0, before[id(h)] - max(h.hp, 0)) for h in heroes)
        stats["max_phase_damage_frac"] = max(stats["max_phase_damage_frac"], lost / total_hp)
        for h in heroes:
            if before[id(h)] > 0 and h.hp <= 0:
                stats["downs"] += 1
                if before[id(h)] >= h.max_hp:
                    stats["one_shots"] += 1
        if all(h.hp <= 0 for h in heroes):
            return "loss", rnd, heroes, stats
    return "timeout", ROUND_CAP, heroes, stats


def run_cell(exp_key, party, enc_id, enc, strategy, n, seed, tier="normal"):
    res = Counter()
    rounds, hp_left, phase_peaks = [], [], []
    acts = Counter()
    agg = Counter()
    for r in range(n):
        rng = rng_for(exp_key, seed, r)
        outcome, rnd, heroes, st = fight(rng, party, enc, strategy, tier)
        res[outcome] += 1
        rounds.append(rnd)
        phase_peaks.append(st["max_phase_damage_frac"])
        if outcome == "win":
            hp_left.append(sum(max(0, h.hp) for h in heroes) / sum(h.max_hp for h in heroes))
        acts.update(st["enemy_actions"])
        for k in ("potions", "heals", "stun_lost_turns", "stuns_applied", "one_shots", "downs", "checks"):
            agg[k] += st[k]
    rounds.sort()
    hp_left.sort()
    phase_peaks.sort()
    lo, hi = wilson(res["win"], n)
    return {
        "party": "+".join(party), "encounter": enc_id, "tier": tier, "strategy": strategy, "n": n,
        "seed": seed,
        "win": res["win"], "loss": res["loss"], "timeout": res["timeout"],
        "win_rate": res["win"] / n, "win_ci_lo": lo, "win_ci_hi": hi,
        "rounds_mean": sum(rounds) / n, "rounds_p50": quantile(rounds, 0.5),
        "rounds_p95": quantile(rounds, 0.95),
        "hp_left_on_win_p50": quantile(hp_left, 0.5) if hp_left else None,
        "phase_damage_peak_p95": quantile(phase_peaks, 0.95),
        "one_shots_per_fight": agg["one_shots"] / n, "downs_per_fight": agg["downs"] / n,
        "potions_per_fight": agg["potions"] / n, "heals_per_fight": agg["heals"] / n,
        "stun_lost_turns_per_fight": agg["stun_lost_turns"] / n,
        "enemy_actions": dict(sorted(acts.items())),
    }


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    seed = 20261217
    rows = []
    cells = [((cid,), eid, enc, t) for cid in sorted(CLASS_BY_ID) for eid, enc in SOLO_ENCOUNTERS.items()
             for t in ("normal", "hard")]
    cells += [(tuple(d.split("+")), eid, enc, t) for d in DUOS for eid, enc in ENCOUNTERS.items()
              for t in TIERS]
    for party, eid, enc, tier in cells:
        for strat in STRATEGIES:
            key = f"{EXP}:{'+'.join(party)}:{eid}:{tier}:{strat}"
            rows.append(run_cell(key, party, eid, enc, strat, n, seed, tier))
    write_csv("S3_cells.csv", [{k: v for k, v in r.items() if k != "enemy_actions"} for r in rows])
    from common import write_jsonl
    write_jsonl("S3_cells.jsonl", rows)
    write_json("S3_manifest.json", manifest(EXP, seeds=[seed], n=f"{n} per cell x {len(rows)} cells",
                                            params={"round_cap": ROUND_CAP, "stun": STUN,
                                                    "enemies": ENEMY_STATS, "profiles": PROFILES,
                                                    "encounters": ENCOUNTERS, "solo": SOLO_ENCOUNTERS,
                                                    "duos": DUOS, "tiers": TIERS, "variant": CANDIDATE_VARIANT}))
    summary(rows, n)


def summary(rows, n):
    md = [f"# S3 — encounter Monte Carlo ({EXP}) — MODEL-ONLY\n",
          f"n = {n} fights per cell, seed 20261217, independent RNG per replica. 1-D lane abstraction "
          "(no walls/LOS), heroes-then-enemies order, every attack is a check. Wilson 95% CI on win rate.\n"]
    for strat, tier in [("focus", "normal"), ("focus", "hard"), ("careless", "hard")]:
        md.append(f"\n## Solo heroes — win rate, strategy `{strat}`, tier `{tier}`\n")
        encs = list(SOLO_ENCOUNTERS)
        tab = []
        for cid in sorted(CLASS_BY_ID):
            r = [x for x in rows if x["party"] == cid and x["strategy"] == strat and x["tier"] == tier]
            by = {x["encounter"]: x for x in r}
            tab.append([cid] + [f"{pct(by[e]['win_rate'])}" for e in encs] +
                       [f"{sum(by[e]['win_rate'] for e in encs) / len(encs):.2f}"])
        md.append(md_table(["class"] + encs + ["mean"], tab))
    for strat, tier in [("focus", "normal"), ("focus", "hard"), ("focus", "deadly"), ("careless", "hard")]:
        md.append(f"\n## Duos — win rate, strategy `{strat}`, tier `{tier}`\n")
        encs = list(ENCOUNTERS)
        tab = []
        for d in DUOS:
            by = {x["encounter"]: x for x in rows if x["party"] == d and x["strategy"] == strat and x["tier"] == tier}
            tab.append([d] + [pct(by[e]["win_rate"]) for e in encs] +
                       [f"{sum(by[e]['win_rate'] for e in encs) / len(encs):.2f}"])
        md.append(md_table(["duo"] + encs + ["mean"], tab))
    md.append("\n## Encounter-level aggregates (duos, focus, all 12 duos pooled)\n")
    tab = []
    for e, tier in product(ENCOUNTERS, TIERS):
        r = [x for x in rows if x["encounter"] == e and x["tier"] == tier and x["strategy"] == "focus" and "+" in x["party"]]
        w = sum(x["win"] for x in r)
        t = sum(x["timeout"] for x in r)
        N = sum(x["n"] for x in r)
        lo, hi = wilson(w, N)
        tab.append([f"{e}/{tier}", N, f"{pct(w / N)} [{pct(lo)}–{pct(hi)}]", t,
                    f"{sum(x['rounds_mean'] for x in r) / len(r):.1f}",
                    f"{max(x['rounds_p95'] for x in r):.0f}",
                    f"{sum(x['one_shots_per_fight'] for x in r) / len(r):.3f}",
                    f"{max(x['phase_damage_peak_p95'] for x in r):.2f}",
                    f"{sum(x['stun_lost_turns_per_fight'] for x in r) / len(r):.2f}"])
    md.append(md_table(["encounter", "fights", "win [95% CI]", "timeouts", "rounds mean",
                        "rounds p95 (max over parties)", "one-shots/fight",
                        "party HP lost in one enemy phase p95 (max)", "stun lost turns/fight"], tab))
    # enemy action distribution per profile
    acts = Counter()
    for x in rows:
        acts.update(x["enemy_actions"])
    md.append("\n## Enemy action distribution by profile (all cells)\n")
    profs = sorted({k.split(":")[0] for k in acts if ":" in k})
    tab = []
    for p in profs:
        tot = sum(v for k, v in acts.items() if k.startswith(p + ":"))
        tab.append([p, tot] + [pct(acts.get(f"{p}:{c}", 0) / tot) for c in
                               ("attack", "advance", "retreat", "hold", "ability", "support")])
    md.append(md_table(["profile", "actions", "attack", "advance", "retreat", "hold", "ability", "support"], tab))
    md.append(f"\nno-legal-action turns: {acts.get('no_legal', 0)}\n")
    timeouts = sum(x["timeout"] for x in rows)
    md.append(f"\nTotal fights {sum(x['n'] for x in rows)}, timeouts (round cap {ROUND_CAP}, soft-lock "
              f"indicator) {timeouts}.\n")
    write_md("S3_summary.md", "\n".join(md) + "\n")
    print("S3 done", len(rows), "cells")


if __name__ == "__main__":
    main()
