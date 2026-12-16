"""Candidate stat / class / derived-formula model (model-only).

Shared by S2 (enumeration), S3 (encounters) and the ruleset builder. All numbers are research
candidates, not approved rules.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from dice_model import DEFAULT_SCALES, FAMILIES

STATS = ["strength", "dexterity", "intellect", "endurance", "perception", "luck"]
SHORT = {"strength": "STR", "dexterity": "DEX", "intellect": "INT", "endurance": "END",
         "perception": "PER", "luck": "LCK"}

BASE_MIN, BASE_MAX = 0, 4
DIFF_MIX = {"easy": 0.25, "normal": 0.45, "hard": 0.25, "very_hard": 0.05}

ARMOR = {  # defense bonus, dexterity-to-defense cap, movement penalty
    "none": (0, 9, 0), "light": (1, 3, 0), "medium": (2, 1, 0), "heavy": (3, 0, 1)}


@dataclass(frozen=True)
class HeroClass:
    id: str
    name: str
    mods: dict
    attacks: tuple  # allowed attack modes: melee / finesse / ranged / spell
    armor: str
    hp_bonus: int = 0
    shield: int = 0
    melee_weapon: int = 3
    ranged_weapon: int = 3
    spell_power: int = 3
    flex: int = 0  # generalist: number of free +1 picks (max +1 per stat, no negatives)
    abilities: tuple = field(default_factory=tuple)
    role: str = ""


CLASSES = [
    HeroClass("warrior", "Warrior", {"strength": 2, "endurance": 1, "intellect": -1, "luck": -1},
              ("melee",), "heavy", hp_bonus=2, melee_weapon=4, abilities=("power_strike",),
              role="melee damage"),
    HeroClass("guardian", "Guardian", {"endurance": 2, "strength": 1, "dexterity": -1, "intellect": -1},
              ("melee",), "heavy", hp_bonus=4, shield=1, abilities=("shield_wall", "taunt"),
              role="tank / protector"),
    HeroClass("berserker", "Berserker", {"strength": 2, "endurance": 1, "perception": -1, "intellect": -1},
              ("melee",), "medium", hp_bonus=3, melee_weapon=5, abilities=("rage",),
              role="high-risk melee"),
    HeroClass("ranger", "Ranger", {"perception": 2, "dexterity": 1, "intellect": -1, "luck": -1},
              ("ranged", "melee"), "medium", hp_bonus=1, ranged_weapon=4,
              abilities=("aimed_shot", "track"), role="ranged damage / wilds"),
    HeroClass("rogue", "Rogue", {"dexterity": 2, "luck": 1, "endurance": -1, "strength": -1},
              ("finesse", "ranged"), "light", abilities=("sneak_attack", "pick_lock"),
              role="locks / traps / burst"),
    HeroClass("scout", "Scout", {"dexterity": 2, "perception": 1, "strength": -1, "endurance": -1},
              ("ranged", "finesse"), "light", abilities=("spot_ambush", "dash"),
              role="detection / mobility"),
    HeroClass("mage", "Mage", {"intellect": 2, "perception": 1, "endurance": -1, "strength": -1},
              ("spell",), "none", spell_power=4, abilities=("firebolt", "ward"),
              role="ranged magic damage / lore"),
    HeroClass("healer", "Healer", {"intellect": 2, "endurance": 1, "dexterity": -1, "strength": -1},
              ("spell", "melee"), "medium", hp_bonus=1, spell_power=2,
              abilities=("heal", "cleanse"), role="support / healing"),
    HeroClass("paladin", "Paladin", {"strength": 1, "endurance": 1, "intellect": 1, "luck": -1, "dexterity": -1},
              ("melee",), "heavy", hp_bonus=2, melee_weapon=4, abilities=("lay_on_hands",),
              role="hybrid melee / support"),
    HeroClass("envoy", "Envoy", {"intellect": 2, "luck": 1, "strength": -1, "endurance": -1},
              ("spell", "finesse"), "light", spell_power=2, abilities=("inspire", "parley"),
              role="social / buffs"),
    HeroClass("fortune_seeker", "Fortune-seeker", {"luck": 2, "perception": 1, "endurance": -1, "strength": -1},
              ("ranged", "finesse"), "light", abilities=("lucky_find", "second_wind"),
              role="events / loot / scavenging"),
    HeroClass("wanderer", "Wanderer (generalist)", {}, ("melee", "ranged"), "medium",
              hp_bonus=1, flex=1, abilities=("adapt",), role="generalist, no weak stat"),
]
CLASS_BY_ID = {c.id: c for c in CLASSES}

# Derived-formula variants compared in S2. B is candidate-1.
VARIANTS = {
    "A_dex_heavy": dict(dex_def_div=1, dex_def_capped=False, def_from_end=False,
                        move_base=4, move_dex_div=2, ranged_dmg_stat="dexterity",
                        finesse_dmg_stat="dexterity", trap_save="dexterity"),
    "B2_split_capped": dict(dex_def_div=2, dex_def_capped=True, def_from_end=False,
                            move_base=4, move_dex_div=3, ranged_dmg_stat="perception",
                            finesse_dmg_stat=None, trap_save="luck", unarmored_dex_cap=2),
    "D_ranged_by_per": dict(dex_def_div=2, dex_def_capped=True, def_from_end=False,
                            move_base=4, move_dex_div=3, ranged_dmg_stat="dexterity",
                            ranged_atk_stat="perception", finesse_dmg_stat=None,
                            trap_save="luck", unarmored_dex_cap=2),
    "E_engine_expressible": dict(dex_def_div=2, dex_def_capped=False, def_from_end=False,
                                 move_base=4, move_dex_div=3, ranged_dmg_stat=None,
                                 ranged_atk_stat="perception", finesse_dmg_stat=None,
                                 trap_save="luck"),
    "E2_def_dex_third": dict(def_per={"dexterity": 0.34}, dex_def_div=2, dex_def_capped=False,
                             def_from_end=False, move_base=4, move_dex_div=3, ranged_dmg_stat=None,
                             ranged_atk_stat="perception", finesse_dmg_stat=None, trap_save="luck"),
    "E3_def_dex_end_quarter": dict(def_per={"dexterity": 0.25, "endurance": 0.25}, dex_def_div=2,
                                   dex_def_capped=False, def_from_end=False, move_base=4,
                                   move_dex_div=3, ranged_dmg_stat=None, ranged_atk_stat="perception",
                                   finesse_dmg_stat=None, trap_save="luck", spell_dmg_stat=None),
    "E3s_spell_int_bonus": dict(def_per={"dexterity": 0.25, "endurance": 0.25}, dex_def_div=2,
                                dex_def_capped=False, def_from_end=False, move_base=4,
                                move_dex_div=3, ranged_dmg_stat=None, ranged_atk_stat="perception",
                                finesse_dmg_stat=None, trap_save="luck", spell_dmg_stat="intellect"),
    "E4_def_dex_end_half": dict(def_per={"dexterity": 0.5, "endurance": 0.5}, dex_def_div=2,
                                dex_def_capped=False, def_from_end=False, move_base=4,
                                move_dex_div=3, ranged_dmg_stat=None, ranged_atk_stat="perception",
                                finesse_dmg_stat=None, trap_save="luck"),
    "C_end_defense": dict(dex_def_div=None, dex_def_capped=False, def_from_end=True,
                          move_base=5, move_dex_div=None, ranged_dmg_stat="perception",
                          finesse_dmg_stat=None, trap_save="luck"),
}
CANDIDATE_VARIANT = "E3_def_dex_end_quarter"

DEF_BASE = 7
HP_BASE, HP_PER_END = 10, 2


def effective(base: dict, cls: HeroClass, flex_pick: tuple = ()) -> dict:
    eff = {s: base[s] + cls.mods.get(s, 0) for s in STATS}
    for s in flex_pick:
        eff[s] += 1
    return eff


def derived(eff: dict, cls: HeroClass, variant: str = CANDIDATE_VARIANT) -> dict:
    v = VARIANTS[variant]
    armor_def, dex_cap, move_pen = ARMOR[cls.armor]
    if v.get("def_per"):
        import math
        dodge = math.floor(sum(k * eff[st] for st, k in v["def_per"].items()))
    elif v["def_from_end"]:
        dodge = max(0, eff["endurance"] // 2)
    else:
        dodge = eff["dexterity"] // v["dex_def_div"]
        if v["dex_def_capped"]:
            cap = v.get("unarmored_dex_cap", dex_cap) if cls.armor == "none" else dex_cap
            dodge = min(dodge, cap)
        dodge = max(dodge, -1)
    defense = DEF_BASE + armor_def + cls.shield + dodge
    if v["move_dex_div"]:
        move = v["move_base"] + max(-1, eff["dexterity"] // v["move_dex_div"]) - move_pen
    else:
        move = v["move_base"] - move_pen
    hp = HP_BASE + HP_PER_END * eff["endurance"] + cls.hp_bonus
    attacks = {}
    for mode in cls.attacks:
        if mode == "melee":
            attacks[mode] = (eff["strength"], max(1, cls.melee_weapon + eff["strength"] // 2), 1)
        elif mode == "finesse":
            st = v["finesse_dmg_stat"]
            bonus = eff[st] // 2 if st else 0
            attacks[mode] = (eff["dexterity"], max(1, 3 + bonus), 1)
        elif mode == "ranged":
            st = v["ranged_dmg_stat"]
            rbonus = eff[st] // 2 if st else 1  # no stat bonus -> ranged weapons get +1 base
            atk_stat = v.get("ranged_atk_stat", "dexterity")
            attacks[mode] = (eff[atk_stat], max(1, cls.ranged_weapon + rbonus), 4)
        elif mode == "spell":
            sst = v.get("spell_dmg_stat", "intellect")
            sbonus = eff[sst] // 2 if sst else 1  # engine-expressible: flat +1 base, no INT bonus
            attacks[mode] = (eff["intellect"], max(1, cls.spell_power + sbonus), 4)
    return {"defense": defense, "move": max(2, move), "hp": max(4, hp), "attacks": attacks}


# Reference enemies (candidate tier "standard"): attack mod, damage, hp, defense
REF_ENEMIES = [
    {"id": "skirmisher", "atk": 4, "dmg": 3, "hp": 9, "def": 10},
    {"id": "soldier", "atk": 3, "dmg": 4, "hp": 12, "def": 9},
    {"id": "brute", "atk": 3, "dmg": 6, "hp": 18, "def": 8},
    {"id": "caster", "atk": 4, "dmg": 5, "hp": 8, "def": 8},
]

_P = {}


def p(mod: int, target: int) -> float:
    key = (mod, target)
    if key not in _P:
        _P[key] = float(FAMILIES["2d6"].p_success(mod, target, "fumble"))
    return _P[key]


def p_level_mix(mod: int) -> float:
    sc = DEFAULT_SCALES["2d6"]
    return sum(w * p(mod, sc[lv]) for lv, w in DIFF_MIX.items())


def combat_score(der: dict) -> float:
    """Duel proxy vs reference enemies: E_k / (E_k + H_k) using expected turns-to-kill.

    Ranged/spell attacks get one extra free round (the enemy must close the distance)."""
    total = 0.0
    for e in REF_ENEMIES:
        best = 0.0
        p_e = p(e["atk"], der["defense"])
        e_turns = -(-der["hp"] // e["dmg"]) / max(p_e, 1e-9)
        for mode, (atk, dmg, rng) in der["attacks"].items():
            ph = p(atk, e["def"])
            h_turns = -(-e["hp"] // dmg) / max(ph, 1e-9)
            et = e_turns + (1.0 if rng > 1 else 0.0)
            best = max(best, et / (et + h_turns))
        total += best
    return total / len(REF_ENEMIES)


# Weighted catalog of action contexts (assumed frequencies in a typical starter campaign).
# kind: check (2d6 vs difficulty mix), cond (availability threshold), derived, combat.
CONTEXTS = [
    # pillar, id, weight, kind, stat(s)
    ("combat", "fight_reference_enemies", 0.36, "combat", None),
    ("combat", "movement_cells", 0.04, "derived", "move"),
    ("combat", "stun_exit", 0.03, "check", "endurance"),
    ("combat", "resist_poison", 0.03, "check", "endurance"),
    ("combat", "resist_mind", 0.02, "check", "intellect"),
    ("combat", "use_arcane_item", 0.02, "check", "intellect"),
    ("explore", "lockpick", 0.05, "check", "dexterity"),
    ("explore", "disarm_trap", 0.03, "check", "dexterity"),
    ("explore", "force_door", 0.04, "check", "strength"),
    ("explore", "lift_heavy", 0.02, "check", "strength"),
    ("explore", "detect_trap", 0.05, "check", "perception"),
    ("explore", "find_secret", 0.04, "check", "perception"),
    ("explore", "decipher_lore", 0.04, "check", "intellect"),
    ("explore", "squeeze_or_climb", 0.03, "cond", ("dexterity", 2, "strength", 3)),
    ("social", "persuade", 0.04, "check", "intellect"),
    ("social", "insight", 0.03, "check", "perception"),
    ("social", "intimidate", 0.03, "check", "strength"),
    ("fortune", "trap_save", 0.03, "trap_save", None),
    ("fortune", "event_save", 0.04, "check", "luck"),
    ("fortune", "lucky_find", 0.02, "check", "luck"),
    ("fortune", "last_chance", 0.02, "check", "luck"),
]
PILLARS = ["combat", "explore", "social", "fortune"]


def context_values(eff: dict, der: dict, variant: str = CANDIDATE_VARIANT) -> dict:
    vals = {}
    for pillar, cid, w, kind, stat in CONTEXTS:
        if kind == "combat":
            v = combat_score(der)
        elif kind == "derived":
            v = min(1.0, max(0.0, (der["move"] - 2) / 5))
        elif kind == "check":
            v = p_level_mix(eff[stat])
        elif kind == "trap_save":
            v = p_level_mix(eff[VARIANTS[variant]["trap_save"]])
        elif kind == "cond":
            s1, t1, s2, t2 = stat
            v = 1.0 if (eff[s1] >= t1 or eff[s2] >= t2) else 0.0
        vals[cid] = v
    return vals


def utility(eff: dict, cls: HeroClass, variant: str = CANDIDATE_VARIANT) -> dict:
    der = derived(eff, cls, variant)
    vals = context_values(eff, der, variant)
    pill = {pl: 0.0 for pl in PILLARS}
    wsum = {pl: 0.0 for pl in PILLARS}
    total = 0.0
    for pillar, cid, w, _, _ in CONTEXTS:
        pill[pillar] += w * vals[cid]
        wsum[pillar] += w
        total += w * vals[cid]
    return {"total": total / sum(c[2] for c in CONTEXTS),
            "pillars": {pl: pill[pl] / wsum[pl] for pl in PILLARS},
            "derived": der, "values": vals}
