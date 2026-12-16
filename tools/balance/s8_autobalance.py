"""S8 — autobalance prototype: request (kind / role / properties / tier / seed) -> proposal or refusal
with explanations (MODEL-ONLY prototype; the engine's game/autobalance.py is owned by the integrator).

Value model: expected damage per attack vs reference defense (S1 2d6 table), threat = duel proxy
(S2/S3), event impact -> probability via the S5 exp curve. Counterweights count only when the
mechanic really exists in the loop (movement penalty, two-handed with a shield-using class, a risk
check with a real failure chance); "flavour" drawbacks are rejected.

Run: python tools/balance/s8_autobalance.py
"""

from __future__ import annotations

import hashlib
import json
import math

from common import manifest, md_table, rng_for, write_json, write_jsonl, write_md
from dice_model import p_check
from s5_events import P2, P_MIN, curve

EXP = "S8-autobalance-v1"
REF_DEF = 9          # reference enemy defense (standard tier)
REF_ATK_MOD = 3      # typical primary-stat modifier of a hero
TIERS = {"common": 1.0, "fine": 1.15, "masterwork": 1.3}
BAND = 0.10          # +-10% of the tier target value

WEAPON_BASE = {"melee": {"damage": 4, "accuracy": 0, "range": 1},
               "ranged": {"damage": 4, "accuracy": 0, "range": 6},
               "magic": {"damage": 4, "accuracy": 0, "range": 6}}
REAL_COUNTERWEIGHTS = {"heavy": "movement -1 while equipped (GearDef/Weapon movement penalty)",
                       "two_handed": "no shield (real only for shield-using classes)",
                       "slow_reload": None, "ugly": None, "cursed_text": None}


def exp_damage(dmg, acc, mod=REF_ATK_MOD, defense=REF_DEF):
    p = p_check(mod + acc, defense)
    p_crit = 1 / 36  # double six on a success (+2) — for mod+acc >= defense-12 always a success
    return p * dmg + p_crit * 2


def weapon(req):
    cat = req.get("category", "melee")
    base = dict(WEAPON_BASE[cat])
    tier = req.get("tier", "common")
    target = exp_damage(base["damage"], 0) * TIERS[tier]
    expl, alts = [], []
    w = dict(base)
    for prop, val in req.get("properties", {}).items():
        if prop in ("damage", "accuracy"):
            w[prop] += val
        elif prop == "range":
            if cat == "melee" and val > 0:
                return refuse(req, "melee weapons have reach 1; use category 'ranged' for range")
            w["range"] += val
        elif prop == "on_hit_status":
            w["on_hit"] = val
    cw = req.get("counterweights", [])
    cw_value = 0.0
    for c in cw:
        if REAL_COUNTERWEIGHTS.get(c) is None:
            return refuse(req, f"counterweight '{c}' has no effect in the game loop (not a real drawback)")
        cw_value += 0.06 if c == "heavy" else 0.04
        expl.append(f"counterweight {c}: {REAL_COUNTERWEIGHTS[c]} (worth ~{0.06 if c == 'heavy' else 0.04:.0%})")
    val = exp_damage(w["damage"], w["accuracy"])
    if "on_hit" in w:
        pot, dur = w["on_hit"]
        val += p_check(REF_ATK_MOD + w["accuracy"], REF_DEF) * pot * dur * 0.6
        expl.append(f"on-hit status potency {pot} x {dur} turns adds ~{pot * dur * 0.6:.1f} damage-equivalent per hit")
    val += max(0, w["range"] - base["range"]) * 0.08
    eff_target = target * (1 + cw_value)
    lo, hi = eff_target * (1 - BAND), eff_target * (1 + BAND)
    expl.append(f"expected damage/attack vs DEF {REF_DEF} at mod +{REF_ATK_MOD}: {val:.2f}; tier '{tier}' band {lo:.2f}–{hi:.2f}")
    if w["accuracy"] > 4 or w["damage"] > 12 or w["range"] > 12:
        return refuse(req, "outside engine ranges (accuracy <= 4, damage <= 12 for a hero weapon, range <= 12)", expl)
    if val > hi:
        # propose: reduce damage first, then accuracy
        prop = dict(w)
        rng_bonus = max(0, prop["range"] - base["range"]) * 0.08
        cands = [(d, a) for d in range(1, w["damage"] + 1) for a in range(0, w["accuracy"] + 1)]
        inside = [(d, a) for d, a in cands if lo <= exp_damage(d, a) + rng_bonus <= hi]
        pool = inside or cands
        # keep as much of the requested property as possible: prefer the largest value <= hi
        d, a = max(pool, key=lambda t: (exp_damage(*t) + rng_bonus <= hi, exp_damage(*t), t[1]))
        prop["damage"], prop["accuracy"] = d, a
        alts.append({"reduce_damage_to": prop["damage"]})
        alts.append({"add_real_counterweight": "heavy"})
        alts.append({"raise_tier": "masterwork" if tier != "masterwork" else None})
        if tier == "masterwork" and not cw and val > hi * 1.5:
            return refuse(req, f"too strong for any tier ({val:.2f} > {hi:.2f}) without real counterweights", expl, alts)
        return {"request": req, "verdict": "adjust", "proposal": prop, "value": round(val, 3),
                "band": [round(lo, 3), round(hi, 3)], "explanations": expl, "alternatives": alts}
    if val < lo:
        expl.append("weaker than the tier: allowed as a plain item, consider a lower tier")
        return {"request": req, "verdict": "ok_weak", "proposal": w, "value": round(val, 3),
                "band": [round(lo, 3), round(hi, 3)], "explanations": expl, "alternatives": [{"tier": "common"}]}
    return {"request": req, "verdict": "ok", "proposal": w, "value": round(val, 3),
            "band": [round(lo, 3), round(hi, 3)], "explanations": expl, "alternatives": []}


def consumable(req):
    tier = req.get("tier", "common")
    heal = req.get("properties", {}).get("heal", 6)
    target = 6 * TIERS[tier]
    expl = []
    risk = req.get("risk")
    ev = heal
    if risk:
        lvl, harm_hp = risk["check"], risk["damage_on_fail"]
        p_fail = 1 - p_check(risk.get("stat_mod", 1), lvl)
        if p_fail < 0.15:
            return refuse(req, f"risk check fails only {p_fail:.0%} of the time: not a real counterweight (need >= 15%)")
        ev = heal * (1 - p_fail) - harm_hp * p_fail
        expl.append(f"risk: {p_fail:.0%} failure x {harm_hp} HP; expected net heal {ev:.1f}")
    lo, hi = target * (1 - BAND - 0.1), target * (1 + BAND + (0.25 if risk else 0))
    expl.append(f"tier '{tier}' expected heal band {lo:.1f}–{hi:.1f} (risky items may exceed the band by 25%)")
    if heal > 20:
        return refuse(req, "heal above 20 HP exceeds the largest derived HP pool share allowed for one item", expl)
    if ev < lo:
        expl.append("expected net effect is below the tier band: allowed, but players will rarely use it")
        return {"request": req, "verdict": "ok_weak", "proposal": {"heal": heal, "risk": risk},
                "explanations": expl, "alternatives": [{"easier_risk_check": True}, {"lower_fail_damage": True}]}
    if ev > hi:
        return {"request": req, "verdict": "adjust", "proposal": {"heal": math.floor(heal * hi / ev)},
                "explanations": expl, "alternatives": [{"add_risk": "normal check, 4 HP on fail"}, {"tier": "fine"}]}
    return {"request": req, "verdict": "ok", "proposal": {"heal": heal, "risk": risk}, "explanations": expl,
            "alternatives": []}


def event(req):
    effects = req["effects"]  # list of (hp_delta, recipients, potency, duration)
    rf = {"one": 1.0, "two": 1.6, "party": 2.0, "area": 2.0}
    imp = 0.0
    for e in effects:
        imp += abs(e.get("hp", 0)) / 4 * rf[e.get("recipients", "one")]
        imp += e.get("potency", 0) * e.get("duration", 0) / 2 * rf[e.get("recipients", "one")]
        imp += e.get("spawn_threat", 0)
    p1 = curve("exp", imp)
    expl = [f"impact {imp:.2f} (positive and negative parts add in absolute value)",
            f"stage1 p1 {p1:.4f}, stage2 {P2:.3f}, per-check total {p1 * P2:.5f}"]
    if p1 < P_MIN:
        return refuse(req, f"impact {imp:.1f} is too extreme (p1 {p1:.4f} < p_min {P_MIN}); rarity does not "
                           "justify a destructive effect — reduce magnitude, recipients or duration", expl,
                      [{"max_impact": round(2.0 * (1 + math.log(0.6 / P_MIN) / 0.7), 2)}])
    return {"request": req, "verdict": "ok", "proposal": {"impact": round(imp, 3), "p_stage1": round(p1, 5),
            "p_total_per_check": round(p1 * P2, 6)}, "explanations": expl, "alternatives": []}


def enemy(req):
    from s3_encounters import ENEMY_STATS, TIERS as ETIERS
    role, tier = req["role"], req.get("tier", "hard")
    if role not in ENEMY_STATS:
        return refuse(req, f"unknown role '{role}'")
    if tier not in ETIERS:
        return refuse(req, f"unknown tier '{tier}'")
    s = dict(ENEMY_STATS[role])
    da, dd, mh = ETIERS[tier]
    prop = {"attack_mod": s["atk"] + da, "damage": s["dmg"] + dd, "hp": round(s["hp"] * mh), "defense": s["def_"]}
    for k, v in req.get("properties", {}).items():
        prop[k] = prop.get(k, 0) + v
    def raw(hp, dmg, atk, df):
        return hp * exp_damage(dmg, 0, atk, 10) / max(0.05, p_check(REF_ATK_MOD, df))
    ref = raw(18, 5, 4, 9)  # soldier at tier 'hard'
    threat = raw(prop["hp"], prop["damage"], prop["attack_mod"], prop["defense"]) / ref
    expl = ["S3 note: tier 'hard' is the calibrated STANDARD challenge for a duo (S3 'normal' was ~100% wins)",
            f"threat score {threat:.2f} (1.00 = soldier at tier 'hard'; hp x expected damage / hero hit chance)"]
    if prop["attack_mod"] > 8 or prop["defense"] > 14:
        return refuse(req, "attack mod > 8 or defense > 14 makes hero checks pointless (S1: < 5% for typical mods)", expl)
    return {"request": req, "verdict": "ok", "proposal": prop, "explanations": expl, "alternatives": []}


def refuse(req, reason, expl=None, alts=None):
    return {"request": req, "verdict": "refused", "reason": reason, "explanations": expl or [],
            "alternatives": alts or []}


KINDS = {"weapon": weapon, "consumable": consumable, "event": event, "enemy": enemy}


def propose(req):
    return KINDS[req["kind"]](req)


EXAMPLES = [
    {"label": "ordinary sword", "kind": "weapon", "category": "melee", "tier": "common"},
    {"label": "strong sword, no counterweight", "kind": "weapon", "category": "melee", "tier": "common",
     "properties": {"damage": 3, "accuracy": 1}},
    {"label": "strong sword + heavy (real)", "kind": "weapon", "category": "melee", "tier": "masterwork",
     "properties": {"damage": 1}, "counterweights": ["heavy"]},
    {"label": "strong sword + 'ugly' (fake drawback)", "kind": "weapon", "category": "melee", "tier": "fine",
     "properties": {"damage": 2}, "counterweights": ["ugly"]},
    {"label": "impossible bow", "kind": "weapon", "category": "ranged", "tier": "masterwork",
     "properties": {"accuracy": 6, "range": 10, "damage": 12}},
    {"label": "poison dagger", "kind": "weapon", "category": "melee", "tier": "fine",
     "properties": {"damage": -1, "on_hit_status": [1, 2]}},
    {"label": "healing potion", "kind": "consumable", "tier": "common", "properties": {"heal": 6}},
    {"label": "risky elixir (real risk)", "kind": "consumable", "tier": "common", "properties": {"heal": 10},
     "risk": {"check": "normal", "damage_on_fail": 4, "stat_mod": 1}},
    {"label": "risky elixir (fake risk, trivial check)", "kind": "consumable", "tier": "common",
     "properties": {"heal": 12}, "risk": {"check": "trivial", "damage_on_fail": 4, "stat_mod": 3}},
    {"label": "event: small gift", "kind": "event", "effects": [{"hp": 4, "recipients": "one"}]},
    {"label": "event: party heal 8 + party poison", "kind": "event",
     "effects": [{"hp": 8, "recipients": "party"}, {"potency": 2, "duration": 3, "recipients": "party"}]},
    {"label": "event: full heal or HP to 1 (extreme)", "kind": "event", "effects": [{"hp": 30, "recipients": "party"}]},
    {"label": "enemy: standard soldier", "kind": "enemy", "role": "soldier", "tier": "hard"},
    {"label": "enemy: invulnerable guard", "kind": "enemy", "role": "soldier", "tier": "hard",
     "properties": {"defense": 7}},
]


def random_requests(n, seed):
    rng = rng_for(EXP + ":random", seed)
    out = []
    for i in range(n):
        k = rng.choice(["weapon", "consumable", "event", "enemy"])
        if k == "weapon":
            out.append({"kind": k, "category": rng.choice(["melee", "ranged", "magic"]),
                        "tier": rng.choice(list(TIERS)),
                        "properties": {"damage": rng.randint(-1, 5), "accuracy": rng.randint(0, 3)},
                        "counterweights": rng.sample(["heavy", "two_handed", "ugly"], rng.randint(0, 1))})
        elif k == "consumable":
            r = {"kind": k, "tier": rng.choice(list(TIERS)), "properties": {"heal": rng.randint(3, 24)}}
            if rng.random() < 0.4:
                r["risk"] = {"check": rng.choice(["easy", "normal", "hard"]), "damage_on_fail": rng.randint(1, 8),
                             "stat_mod": rng.randint(0, 4)}
            out.append(r)
        elif k == "event":
            out.append({"kind": k, "effects": [{"hp": rng.choice([0, 2, 4, 8, 16, 30]),
                                                "recipients": rng.choice(["one", "two", "party"]),
                                                "potency": rng.randint(0, 3), "duration": rng.randint(0, 4)}]})
        else:
            out.append({"kind": k, "role": rng.choice(["minion", "soldier", "brute", "archer", "caster", "elite"]),
                        "tier": rng.choice(["normal", "hard", "deadly"]),
                        "properties": {"defense": rng.randint(0, 6)}})
    return out


def main():
    ex = []
    for e in EXAMPLES:
        req = {k: v for k, v in e.items() if k != "label"}
        res = propose(req)
        ex.append({"label": e["label"], **res})
    rnd = random_requests(3000, 1)
    res_rnd = [propose(r) for r in rnd]
    h1 = hashlib.sha256(json.dumps(res_rnd, sort_keys=True, default=str).encode()).hexdigest()
    h2 = hashlib.sha256(json.dumps([propose(r) for r in random_requests(3000, 1)], sort_keys=True,
                                   default=str).encode()).hexdigest()
    from collections import Counter
    verdicts = Counter((r["request"]["kind"], r["verdict"]) for r in res_rnd)
    reasons = Counter(r.get("reason", "").split(":")[0].split("(")[0].strip() for r in res_rnd if r["verdict"] == "refused")
    write_jsonl("S8_examples.jsonl", ex)
    write_jsonl("S8_random.jsonl", res_rnd)
    write_json("S8_manifest.json", manifest(EXP, seeds=[1], n=3000, params={"band": BAND, "tiers": TIERS},
                                            notes=f"repeatability hash equal: {h1 == h2}"))
    md = [f"# S8 — autobalance prototype ({EXP}) — MODEL-ONLY\n",
          f"Repeatability: same seed -> identical outputs (sha256 equal: {h1 == h2}).\n",
          "\n## Examples\n"]
    md.append(md_table(["request", "verdict", "proposal / reason", "explanation"],
                       [[e["label"], e["verdict"], json.dumps(e.get("proposal") or e.get("reason"), ensure_ascii=False)[:90],
                         "; ".join(e["explanations"])[:160]] for e in ex]))
    md.append("\n## Random requests (n=3000): verdicts by kind\n")
    md.append(md_table(["kind", "verdict", "count"], [[k, v, c] for (k, v), c in sorted(verdicts.items())]))
    md.append("\n## Refusal reasons\n")
    md.append(md_table(["reason", "count"], [[r, c] for r, c in reasons.most_common()]))
    write_md("S8_summary.md", "\n".join(md) + "\n")
    print("S8 done", h1 == h2)


if __name__ == "__main__":
    main()
