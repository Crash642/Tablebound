"""Autobalance (ADR-0012 §5, master task §3.3 / §7.2): one pure function for every path.

Workshop forms, the corpus generator check, procedural / AI preparation and tests all call the same two
functions:

- ``propose(kind, request, ruleset) -> Proposal``: a request in "human" terms (role + difficulty tier,
  a desired property + optional counterweight, a risk, a list of event ops...) becomes concrete, valid
  values with Russian explanations and allowed alternatives - or a refusal with a machine code.
- ``evaluate(definition, ruleset) -> Assessment``: the budget / threat / impact of an existing
  definition plus issues (codes + params, English message; Russian texts live in ``issue_texts``),
  used to show consequences while a draft is edited.

Principles (master task §3.3): an ordinary item needs no artificial drawback; an enhanced property must be
paid for by a counterweight that really acts in the game loop (accuracy, damage, movement, defense, a stat,
a shield slot, a risk check that really fails); a drawback with no effect in play ("ugly", flavour text)
is refused; impossible combinations are refused with an explanation. Everything is deterministic: no RNG,
no clock; an optional request ``seed`` only picks a variant inside the allowed range via sha256.

Value model (research candidate, model-only, docs/BALANCE.md; numbers are not final balance): the ruleset's dice give exact check probabilities; 1 value unit ~ 1 HP of expected effect.
Every constant below is versioned with ``AUTOBALANCE_VERSION``; a published campaign pins the definitions it
uses, so a new autobalance version never rebalances an active playthrough.
"""

from __future__ import annotations

import hashlib
import itertools
import math
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.game import rules as rules_mod
from app.game.catalog import Catalog, Definition, EffectDef_
from app.game.rules import DIFFICULTIES, STATS, Ruleset

AUTOBALANCE_VERSION = "autobalance-1.0.0"
SUPPORTED_KINDS = ("enemy", "weapon", "gear", "consumable", "event", "effect")

# ---------------------------------------------------------------- parameter tables (research candidate)

REF_HERO_MOD = 3            # typical primary-stat modifier of a hero (S2 budget 10 + class +2)
REF_HERO_STAT = 2           # typical modifier of a secondary stat (risk checks, saves, stun exit)
REF_HERO_DEFENSE = 10       # hero defense 8 (candidate-1 formula, stats 2/2) + medium armor 2
REF_ENEMY_DEFENSE = 9       # standard-tier enemy defense (S3 "hard" soldier)
TIERS = {"common": 1.0, "fine": 1.15, "masterwork": 1.3}
BAND = 0.10                 # +-10 % around a tier target
WEAK_FLOOR = 0.6            # below 60 % of the common target an item is "useless" (warning, still allowed)
ON_HIT_SHARE = 0.5          # one instance per canonical type: repeated hits do not stack (S4)
RANGE_VALUE = 0.08          # value of one extra cell of reach over the category baseline (S8)
CATEGORY_BASE = {"melee": {"damage": 4, "accuracy": 0, "range": 1},
                 "ranged": {"damage": 4, "accuracy": 0, "range": 6},
                 "magic": {"damage": 4, "accuracy": 0, "range": 6}}
CATEGORY_STAT = {"melee": "strength", "ranged": "perception", "magic": "intellect"}
# weapon counterweights that act in play -> share of the target they pay for
WEAPON_COUNTERWEIGHTS = {"two_handed": 0.15, "movement": 0.12}   # movement: per point of movement_mod < 0
# S2 marginal value of +1 effective stat, normalised to mean 1 (candidate E3)
STAT_WEIGHT = {"strength": 1.07, "dexterity": 1.10, "intellect": 0.88, "endurance": 1.05, "perception": 1.02,
               "luck": 0.70}
GEAR_WEIGHT = {"defense": 1.25, "movement": 0.5, "resist": 0.4}
GEAR_SLOT_REF = {"armor": 2.5, "shield": 1.25, "accessory": 0.75}
GEAR_TIERS = {"common": 1.0, "fine": 1.3, "masterwork": 1.6}
# modifier effects per point and turn (HP equivalent)
MOD_TURN_VALUE = {"stat": 0.5, "defense": 0.75, "damage": 0.75, "movement": 0.35}
CONTROL_TURN_VALUE = {"stun": 3.0, "root": 1.5, "silence": 1.5}
CLEANSE_VALUE = 1.5         # per canonical debuff type removed
CONSUMABLE_TARGET = 5.0     # common healing potion (5 HP)
RISK_MIN_FAIL = 0.15        # a risk that fails less often is not a real counterweight (S8)
RISK_BAND_BONUS = 0.25      # a real risk lets the benefit exceed the tier band by 25 %
CONSUMABLE_MAX_HEAL = 20
EVENT_RECIPIENTS = {"party": 2.0, "area": 2.0}
EVENT_SPAWN_COST = {"trivial": 0.5, "easy": 1.0, "normal": 2.0, "hard": 3.0, "very_hard": 4.5, "heroic": 6.0}
ENEMY_HARD_LIMITS = {"attack_mod": 8, "defense": 14}     # beyond: hero checks pointless (S1)
POTENCY_BY_STRENGTH = {"minor": 1, "moderate": 2, "strong": 3, "severe": 4, "extreme": 5}
STUN_EXIT_BY_SEVERITY = {"light": "easy", "normal": "normal", "heavy": "hard"}

# enemy role templates (corpus candidate; S3 "hard" became the STANDARD tier): stats, hp, dmg, acc, range, profile
ROLE_TEMPLATES: dict[str, dict[str, Any]] = {
    "minion": {"stats": {"strength": 3, "dexterity": 2, "intellect": 0, "endurance": 2, "perception": 2, "luck": 0},
               "hp": 8, "damage": 3, "accuracy": 0, "range": 1, "profile": "aggressive",
               "weights": {"attack": 0.6, "advance": 0.35, "hold": 0.05}},
    "brute": {"stats": {"strength": 4, "dexterity": 1, "intellect": 0, "endurance": 5, "perception": 1, "luck": 0},
              "hp": 26, "damage": 6, "accuracy": 0, "range": 1, "profile": "aggressive",
              "weights": {"attack": 0.6, "advance": 0.35, "hold": 0.05}},
    "skirmisher": {"stats": {"strength": 2, "dexterity": 5, "intellect": 0, "endurance": 4, "perception": 3, "luck": 1},
                   "hp": 14, "damage": 4, "accuracy": 0, "range": 1, "profile": "cautious",
                   "weights": {"attack": 0.5, "advance": 0.2, "retreat": 0.25, "hold": 0.05}},
    "archer": {"stats": {"strength": 1, "dexterity": 4, "intellect": 0, "endurance": 3, "perception": 4, "luck": 0},
               "hp": 14, "damage": 5, "accuracy": 0, "range": 6, "profile": "cautious",
               "weights": {"attack": 0.6, "retreat": 0.25, "hold": 0.1, "advance": 0.05}},
    "caster": {"stats": {"strength": 0, "dexterity": 2, "intellect": 5, "endurance": 2, "perception": 3, "luck": 0},
               "hp": 12, "damage": 5, "accuracy": 0, "range": 5, "profile": "defensive",
               "weights": {"attack": 0.65, "retreat": 0.2, "hold": 0.15}},
    "support": {"stats": {"strength": 1, "dexterity": 2, "intellect": 4, "endurance": 4, "perception": 2, "luck": 1},
                "hp": 16, "damage": 3, "accuracy": 0, "range": 1, "profile": "support",
                "weights": {"attack": 0.65, "retreat": 0.15, "hold": 0.2}},
    "elite": {"stats": {"strength": 5, "dexterity": 4, "intellect": 2, "endurance": 5, "perception": 3, "luck": 1},
              "hp": 32, "damage": 6, "accuracy": 1, "range": 1, "profile": "aggressive",
              "weights": {"attack": 0.6, "advance": 0.35, "hold": 0.05}},
    "boss": {"stats": {"strength": 6, "dexterity": 4, "intellect": 5, "endurance": 6, "perception": 4, "luck": 3},
             "hp": 60, "damage": 7, "accuracy": 1, "range": 1, "profile": "boss",
             "weights": {"attack": 0.6, "advance": 0.3, "hold": 0.1}},
}
ROLE_ATTACK_STAT = {"archer": "perception", "caster": "intellect", "support": "intellect"}
# difficulty tier -> (+accuracy, +damage, x hp) relative to the standard tier (S3: old normal / hard / deadly)
ENEMY_TIERS = {"easy": (-1, -1, 0.67), "standard": (0, 0, 1.0), "hard": (1, 1, 1.33)}
ENEMY_TIER_ALIASES = {"normal": "standard", "weak": "easy", "deadly": "hard", "strong": "hard"}
# accepted threat range per role, as multiples of the role's standard-tier threat
ROLE_THREAT_RANGE = (0.5, 2.0)

ROLE_RU = {"minion": "рядовой", "brute": "громила", "skirmisher": "застрельщик", "archer": "стрелок",
           "caster": "заклинатель", "support": "поддержка", "elite": "элита", "boss": "босс"}
TIER_RU = {"common": "обычный", "fine": "хороший", "masterwork": "мастерский", "weak": "слабее обычного",
           "over": "сильнее мастерского", "easy": "лёгкий", "standard": "стандартный", "hard": "сложный"}
STAT_RU = {"strength": "сила", "dexterity": "ловкость", "intellect": "интеллект", "endurance": "выносливость",
           "perception": "восприятие", "luck": "удача"}


# ---------------------------------------------------------------- result models

class Issue(BaseModel):
    level: Literal["error", "warning", "info"]
    code: str
    message: str                                   # English; Russian via app.game.issue_texts
    params: dict[str, Any] = Field(default_factory=dict)


class Proposal(BaseModel):
    ok: bool
    kind: str
    values: dict[str, Any] = Field(default_factory=dict)       # fields to put into the definition
    explanation: list[str] = Field(default_factory=list)       # Russian, for the form
    alternatives: list[dict[str, Any]] = Field(default_factory=list)
    refusal_code: str | None = None
    refusal_params: dict[str, Any] = Field(default_factory=dict)
    assessment: dict[str, Any] | None = None
    version: str = AUTOBALANCE_VERSION


class Assessment(BaseModel):
    kind: str
    verdict: Literal["ok", "weak", "strong", "out_of_range", "refused", "not_applicable"]
    budget: dict[str, Any] = Field(default_factory=dict)
    threat: float | None = None
    impact: float | None = None
    issues: list[Issue] = Field(default_factory=list)
    explanation: list[str] = Field(default_factory=list)
    version: str = AUTOBALANCE_VERSION

    @property
    def in_range(self) -> bool:
        return self.verdict in ("ok", "weak", "strong")


class Refusal(Exception):
    def __init__(self, code: str, message_ru: str, **params: Any) -> None:
        super().__init__(code)
        self.code, self.message_ru, self.params = code, message_ru, params


DEFINITION = TypeAdapter(Definition)


# ---------------------------------------------------------------- dice (exact, from the ruleset)

@lru_cache(maxsize=4096)
def _p_check(count: int, sides: int, fumble: bool, modifier: int, target: int) -> tuple[float, float]:
    """(P(success), P(crit)) of `count`d`sides` + modifier >= target; all-ones fails when `fumble`;
    a crit is a success with every die at max."""
    ok = crit = 0
    total = sides ** count
    for faces in itertools.product(range(1, sides + 1), repeat=count):
        if fumble and all(f == 1 for f in faces):
            continue
        if sum(faces) + modifier >= target:
            ok += 1
            if all(f == sides for f in faces):
                crit += 1
    return ok / total, crit / total


def p_check(rs: Ruleset, modifier: int, target: int, attack: bool = False) -> float:
    """Success chance of any check (``attack`` is kept for callers: the double-one rule holds for every check)."""
    return _p_check(rs.dice.count, rs.dice.sides, rs.combat.fumble == "min_roll_fail", int(modifier), int(target))[0]


def p_crit(rs: Ruleset, modifier: int, target: int) -> float:
    if rs.combat.crit == "none":
        return 0.0
    return _p_check(rs.dice.count, rs.dice.sides, rs.combat.fumble == "min_roll_fail", int(modifier), int(target))[1]


def expected_hit(rs: Ruleset, damage: float, modifier: int, defense: int) -> float:
    """Expected damage of one attack (crit per ruleset)."""
    p = p_check(rs, modifier, defense, attack=True)
    pc = p_crit(rs, modifier, defense)
    extra = damage if rs.combat.crit == "max_roll_double" else (2 if rs.combat.crit == "natural_max_plus2" else 0)
    return p * max(damage, rs.combat.min_damage_on_hit) + pc * extra


# ---------------------------------------------------------------- effects

def effect_potency(e: EffectDef_ | dict) -> int:
    """Canonical potency scale (research candidate-1): modifier = sum |mods|; periodic = HP per tick;
    stun = exit difficulty (easy 1 / normal 2 / hard 3 / harder 4-5); root/silence = turns; instant = HP/4 or
    the number of cleansed types (max 5)."""
    e = e if isinstance(e, EffectDef_) else EffectDef_.model_validate(e)
    if e.mode == "modifier":
        return sum(abs(v) for v in e.stat_mods.values()) + abs(e.defense_mod) + abs(e.damage_mod) + abs(e.movement_mod)
    if e.mode == "periodic":
        return e.damage or e.heal
    if e.mode == "control":
        if e.control == "stun":
            return {"trivial": 1, "easy": 1, "normal": 2, "hard": 3, "very_hard": 4, "heroic": 5}.get(e.exit_check or "hard", 3)
        return e.duration_turns
    if e.cleanses:
        return min(len(e.cleanses), 5)
    return max(1, math.ceil(max(e.damage, e.heal) / 4))


def _stun_lost_turns(rs: Ruleset, exit_level: str | None, duration: int) -> float:
    """Expected own turns lost to a stun: the exit check at the start of each turn also spends that turn."""
    d = min(duration, rs.statuses.max_control_turns)
    q = 1.0 - p_check(rs, REF_HERO_STAT, rs.target(exit_level or "hard"))
    return sum(q ** k for k in range(d))


def effect_value(e: EffectDef_ | dict, rs: Ruleset) -> float:
    """HP-equivalent of one application (absolute: benefit for buffs, harm for debuffs)."""
    e = e if isinstance(e, EffectDef_) else EffectDef_.model_validate(e)
    if e.mode == "instant":
        return float(e.damage + e.heal) + CLEANSE_VALUE * len(e.cleanses)
    if e.mode == "periodic":
        return float((e.damage or e.heal) * e.duration_turns)
    if e.mode == "control":
        if e.control == "stun":
            return CONTROL_TURN_VALUE["stun"] * _stun_lost_turns(rs, e.exit_check, e.duration_turns)
        return CONTROL_TURN_VALUE.get(e.control, 1.5) * min(e.duration_turns, rs.statuses.max_control_turns)
    per_turn = (sum(abs(v) * STAT_WEIGHT[s] for s, v in e.stat_mods.items()) * MOD_TURN_VALUE["stat"]
                + abs(e.defense_mod) * MOD_TURN_VALUE["defense"] + abs(e.damage_mod) * MOD_TURN_VALUE["damage"]
                + abs(e.movement_mod) * MOD_TURN_VALUE["movement"])
    return per_turn * e.duration_turns


def _effect_of(ref: str, catalog: Catalog | None) -> EffectDef_ | None:
    if catalog is None:
        return None
    d = catalog.defs.get(ref)
    return d.effect if d is not None and d.kind == "effect" else None   # type: ignore[union-attr]


def _ops_value(ops: list, rs: Ruleset, catalog: Catalog | None, issues: list[Issue]) -> tuple[float, float]:
    """(benefit, harm) of a list of ops on one recipient, HP-equivalent."""
    benefit = harm = 0.0
    for op in ops:
        o = op if isinstance(op, dict) else op.model_dump()
        k = o["op"]
        if k == "heal":
            benefit += o["amount"]
        elif k == "damage":
            harm += o["amount"]
        elif k == "apply_effect":
            e = _effect_of(o["effect"], catalog)
            if e is None:
                issues.append(Issue(level="warning", code="effect_unknown",
                                    message=f"effect {o['effect']} is not in the library: its value is not counted",
                                    params={"ref": o["effect"]}))
                continue
            if e.polarity == "buff":
                benefit += effect_value(e, rs)
            elif e.polarity == "debuff":
                harm += effect_value(e, rs)
        elif k == "remove_effect":
            benefit += CLEANSE_VALUE
        elif k == "give_item":
            benefit += 1.0 * o.get("count", 1)
        elif k == "remove_item":
            harm += 1.0 * o.get("count", 1)
        elif k == "end_turn":
            harm += CONTROL_TURN_VALUE["stun"]
    return benefit, harm


# ---------------------------------------------------------------- helpers

def _rs(ruleset: Ruleset | str | None) -> Ruleset:
    if isinstance(ruleset, Ruleset):
        return ruleset
    return rules_mod.load(ruleset or "candidate-1")


def _r(x: float, n: int = 3) -> float:
    return round(float(x), n)


def _seed_pick(seed: Any, salt: str, choices: list) -> Any:
    h = hashlib.sha256(f"{AUTOBALANCE_VERSION}:{salt}:{seed}".encode()).digest()
    return choices[int.from_bytes(h[:4], "big") % len(choices)]


def _tier_of(ratio: float, tiers: dict[str, float]) -> str:
    """Name of the tier band a value/target ratio falls into (weak / common / fine / masterwork / over)."""
    lo_common = tiers["common"] * (1 - BAND)
    if ratio < lo_common:
        return "weak"
    for name in ("common", "fine", "masterwork"):
        if ratio <= tiers[name] * (1 + BAND):
            return name
    return "over"


def _bands(target: float, tiers: dict[str, float]) -> dict[str, list[float]]:
    return {t: [_r(target * m * (1 - BAND)), _r(target * m * (1 + BAND))] for t, m in tiers.items()}


# ================================================================ weapons

REAL_WEAPON_CW = {"two_handed": "двуручное: щит не используется", "heavy": "тяжёлое: движение −1, пока оружие в руках",
                  "movement": "движение −1, пока оружие в руках", "accuracy": "точность ниже",
                  "damage": "урон ниже"}


def _weapon_value(rs: Ruleset, category: str, damage: int, accuracy: int, rng: int, on_hit: list,
                  catalog: Catalog | None, issues: list[Issue]) -> tuple[float, float]:
    """(value, on-hit part). Value = expected damage of one attack vs a standard enemy at a typical hero modifier,
    + a share of the on-hit effects, + reach over the category baseline. The hero's own stat bonus is not counted:
    it is the same for every weapon of the category."""
    base = CATEGORY_BASE[category]
    v = expected_hit(rs, damage, REF_HERO_MOD + accuracy, REF_ENEMY_DEFENSE)
    p = p_check(rs, REF_HERO_MOD + accuracy, REF_ENEMY_DEFENSE, attack=True)
    _, harm = _ops_value(on_hit, rs, catalog, issues)
    oh = p * ON_HIT_SHARE * harm
    return v + oh + (rng - base["range"]) * RANGE_VALUE, oh


def _weapon_target(rs: Ruleset, two_handed: bool, movement_mod: int) -> tuple[float, float]:
    base = CATEGORY_BASE["melee"]
    t = expected_hit(rs, base["damage"], REF_HERO_MOD + base["accuracy"], REF_ENEMY_DEFENSE)
    cw = (WEAPON_COUNTERWEIGHTS["two_handed"] if two_handed else 0.0) + WEAPON_COUNTERWEIGHTS["movement"] * max(0, -movement_mod)
    return t * (1 + cw), cw


def _assess_weapon(d: Any, rs: Ruleset, catalog: Catalog | None) -> Assessment:
    issues: list[Issue] = []
    a = d.attack
    value, oh = _weapon_value(rs, d.category, a.damage, a.accuracy, a.range, a.on_hit, catalog, issues)
    target, cw = _weapon_target(rs, d.two_handed, d.movement_mod)
    ratio = value / target
    tier = _tier_of(ratio, TIERS)
    expl = [f"Ожидаемый урон за атаку против защиты {REF_ENEMY_DEFENSE} при модификаторе +{REF_HERO_MOD}: {value:.2f} "
            f"(эффекты при попадании дают {oh:.2f})."]
    if cw:
        expl.append(f"Реальные противовесы ({'двуручное' if d.two_handed else ''}"
                    f"{', ' if d.two_handed and d.movement_mod else ''}"
                    f"{f'движение {d.movement_mod}' if d.movement_mod else ''}) поднимают допустимую силу на {cw:.0%}.")
    if a.stat != CATEGORY_STAT[d.category] and not (d.category != "magic" and a.stat in ("dexterity", "strength")):
        issues.append(Issue(level="warning", code="weapon_stat_unusual",
                            message=f"{d.category} weapon uses {a.stat}",
                            params={"category": d.category, "stat": a.stat}))
    if d.category == "melee" and a.range > 2:
        issues.append(Issue(level="error", code="melee_reach", message="melee weapons reach at most 2 cells",
                            params={"range": a.range}))
    verdict = _verdict_from_tier(tier, ratio, issues, "weapon")
    expl.append(f"Уровень: {TIER_RU[tier]} (отношение к обычному оружию {ratio:.2f}).")
    return Assessment(kind="weapon", verdict=verdict, issues=issues, explanation=expl,
                      budget={"value": _r(value), "target": _r(target), "ratio": _r(ratio), "tier": tier,
                              "bands": _bands(target, TIERS), "counterweight_share": _r(cw)})


def _verdict_from_tier(tier: str, ratio: float, issues: list[Issue], kind: str) -> str:
    if any(i.level == "error" for i in issues):
        return "out_of_range"
    if tier == "over":
        issues.append(Issue(level="error", code="too_strong",
                            message=f"{kind} is stronger than the masterwork band (ratio {ratio:.2f})",
                            params={"ratio": _r(ratio, 2)}))
        return "out_of_range"
    if ratio < WEAK_FLOOR:
        issues.append(Issue(level="warning", code="too_weak",
                            message=f"{kind} is far below an ordinary one (ratio {ratio:.2f})",
                            params={"ratio": _r(ratio, 2)}))
        return "out_of_range"
    if tier == "weak":
        return "weak"
    return "strong" if tier == "masterwork" else "ok"


def _propose_weapon(req: dict, rs: Ruleset, catalog: Catalog | None) -> Proposal:
    cat = req.get("category", "melee")
    if cat not in CATEGORY_BASE:
        raise Refusal("unknown_category", f"Неизвестная категория оружия «{cat}»", category=cat)
    tier = req.get("tier", "common")
    if tier not in TIERS:
        raise Refusal("unknown_tier", f"Неизвестный уровень «{tier}»", tier=tier)
    base = dict(CATEGORY_BASE[cat])
    w = {"damage": base["damage"], "accuracy": base["accuracy"], "range": base["range"]}
    props = dict(req.get("properties") or {})
    on_hit: list[dict] = []
    for k, v in props.items():
        if k in ("damage", "accuracy", "range"):
            if not isinstance(v, int):
                raise Refusal("bad_property", f"Свойство «{k}» должно быть целым числом", property=k)
            w[k] += v
        elif k == "on_hit_effect":
            if catalog is not None and _effect_of(str(v), catalog) is None:
                raise Refusal("effect_unknown", f"Эффекта {v} нет в библиотеке", ref=v)
            on_hit = [{"op": "apply_effect", "effect": str(v), "target": "enemy"}]
        else:
            raise Refusal("unsupported_property", f"Свойство «{k}» не поддерживается оружием", property=k)
    if cat == "melee" and w["range"] > 2:
        raise Refusal("melee_reach", "Оружие ближнего боя достаёт не дальше 2 клеток; для дальности выберите "
                                     "категорию «дальний бой»", range=w["range"])
    if w["damage"] > 12 or w["accuracy"] > 4 or w["range"] > 12 or w["damage"] < 1 or w["accuracy"] < -4:
        raise Refusal("out_of_engine_range", "Значения вне допустимых пределов: урон 1–12, точность −4…+4, "
                                             "дальность ≤ 12", **w)
    two_handed, movement_mod, expl = bool(req.get("two_handed", False)), 0, []
    for c in req.get("counterweights") or []:
        if c not in REAL_WEAPON_CW:
            raise Refusal("fake_counterweight", f"Недостаток «{c}» не действует в игре и не может быть "
                                                "компенсацией. Реальные противовесы: двуручное, тяжёлое "
                                                "(движение −1), меньше точности или урона.", counterweight=c)
        if c == "two_handed":
            two_handed = True
        elif c in ("heavy", "movement"):
            movement_mod -= 1
        expl.append(f"Противовес: {REAL_WEAPON_CW[c]}.")
    if movement_mod < -3:
        raise Refusal("out_of_engine_range", "Штраф движения оружия не больше −3", movement_mod=movement_mod)
    issues: list[Issue] = []
    target, _ = _weapon_target(rs, two_handed, movement_mod)
    hi = target * TIERS[tier] * (1 + BAND)
    lo = target * TIERS[tier] * (1 - BAND)
    value, _ = _weapon_value(rs, cat, w["damage"], w["accuracy"], w["range"], on_hit, catalog, issues)
    alts: list[dict] = []
    if value > hi:
        # keep the requested property; pay with the other parameters (damage first, then accuracy)
        keep = [k for k in ("damage", "accuracy") if k in props and props[k] > 0]
        def search(fixed: list[str]) -> list[tuple[float, int, int]]:
            out = []
            for d_ in range(1, w["damage"] + 1):
                for a_ in range(-2, w["accuracy"] + 1):
                    if ("damage" in fixed and d_ != w["damage"]) or ("accuracy" in fixed and a_ != w["accuracy"]):
                        continue
                    v_, _ = _weapon_value(rs, cat, d_, a_, w["range"], on_hit, catalog, [])
                    if v_ <= hi:
                        out.append((v_, d_, a_))
            return out

        cands = search(keep) or search(keep[:1]) or search([])
        if not cands:
            alts = [{"add_counterweight": c} for c in ("two_handed", "heavy") if c not in (req.get("counterweights") or [])]
            alts += [{"tier": "masterwork"}] if tier != "masterwork" else []
            raise Refusal("too_strong", f"Слишком сильно для уровня «{TIER_RU[tier]}» ({value:.2f} > {hi:.2f}) даже "
                                        "после снижения других параметров. Добавьте реальный противовес или "
                                        "повысьте уровень.", value=_r(value, 2), max=_r(hi, 2), alternatives=alts)
        v_, d_, a_ = max(cands)
        expl.append(f"Запрошенная сила {value:.2f} выше уровня «{TIER_RU[tier]}» (до {hi:.2f}): "
                    f"урон {w['damage']}→{d_}, точность {w['accuracy']:+d}→{a_:+d}.")
        w["damage"], w["accuracy"], value = d_, a_, v_
        alts = [{"add_counterweight": "heavy"}, {"tier": "masterwork"} if tier != "masterwork" else {"tier": "fine"}]
    elif value < lo:
        expl.append(f"Слабее уровня «{TIER_RU[tier]}» (меньше {lo:.2f}): допустимо как простой предмет.")
        alts = [{"tier": "common"}] if tier != "common" else []
    stat = req.get("stat") or CATEGORY_STAT[cat]
    if stat not in STATS:
        raise Refusal("bad_property", f"Неизвестная характеристика «{stat}»", property="stat")
    values = {"category": cat, "two_handed": two_handed, "movement_mod": movement_mod,
              "attack": {"name": req.get("attack_name") or "Удар", "stat": stat, "range": w["range"],
                         "damage": w["damage"], "accuracy": w["accuracy"], "on_hit": on_hit}}
    expl.insert(0, f"Ожидаемый урон за атаку: {value:.2f}; уровень «{TIER_RU[tier]}» допускает {lo:.2f}–{hi:.2f}.")
    return Proposal(ok=True, kind="weapon", values=values, explanation=expl, alternatives=alts)


# ================================================================ gear

def _gear_net(d: Any, catalog: Catalog | None, issues: list[Issue]) -> tuple[float, list[str]]:
    parts = []
    net = d.defense * GEAR_WEIGHT["defense"]
    if d.defense:
        parts.append(f"защита {d.defense:+d} ({d.defense * GEAR_WEIGHT['defense']:+.2f})")
    for s, v in sorted(d.stat_mods.items()):
        net += v * STAT_WEIGHT[s]
        parts.append(f"{STAT_RU[s]} {v:+d} ({v * STAT_WEIGHT[s]:+.2f})")
    net += d.movement_mod * GEAR_WEIGHT["movement"]
    if d.movement_mod:
        parts.append(f"движение {d.movement_mod:+d} ({d.movement_mod * GEAR_WEIGHT['movement']:+.2f})")
    known = None
    if catalog is not None:
        known = {e.effect.canonical for e in catalog.of("effect") if e.effect.polarity == "debuff"}  # type: ignore[union-attr]
    for c in d.resist:
        if known is not None and c not in known:
            issues.append(Issue(level="warning", code="resist_without_effect",
                                message=f"no debuff of canonical type '{c}' exists: the resistance does nothing",
                                params={"canonical": c}))
            continue
        net += GEAR_WEIGHT["resist"]
        parts.append(f"иммунитет «{c}» (+{GEAR_WEIGHT['resist']:.2f})")
    return net, parts


def _assess_gear(d: Any, rs: Ruleset, catalog: Catalog | None) -> Assessment:
    issues: list[Issue] = []
    net, parts = _gear_net(d, catalog, issues)
    ref = GEAR_SLOT_REF[d.slot]
    ratio = net / ref
    hi = GEAR_TIERS["masterwork"] * (1 + BAND)
    tier = "weak" if ratio < 1 - BAND else next((t for t, m in GEAR_TIERS.items() if ratio <= m * (1 + BAND)), "over")
    expl = ["Ценность: " + (", ".join(parts) if parts else "нет механических свойств") + f" = {net:+.2f}."]
    verdict = "ok"
    if tier == "over":
        issues.append(Issue(level="error", code="too_strong",
                            message=f"{d.slot} net value {net:.2f} exceeds the masterwork band ({ref * hi:.2f})",
                            params={"value": _r(net, 2), "max": _r(ref * hi, 2)}))
        verdict = "out_of_range"
    elif net < -ref:
        issues.append(Issue(level="warning", code="too_weak",
                            message=f"{d.slot} net value {net:.2f} is below {-ref:.2f}: only drawbacks",
                            params={"value": _r(net, 2), "min": _r(-ref, 2)}))
        verdict = "out_of_range"
    elif tier == "masterwork":
        verdict = "strong"
    elif tier == "weak":
        verdict = "weak"
    if any(i.level == "error" for i in issues):
        verdict = "out_of_range"
    expl.append(f"Слот «{d.slot}»: обычный уровень ≈ {ref:.2f}, мастерский до {ref * hi:.2f}; итог — {TIER_RU[tier]}.")
    return Assessment(kind="gear", verdict=verdict, issues=issues, explanation=expl,
                      budget={"value": _r(net), "target": ref, "ratio": _r(ratio), "tier": tier,
                              "bands": {t: [_r(ref * m * (1 - BAND)), _r(ref * m * (1 + BAND))] for t, m in GEAR_TIERS.items()}})


GEAR_CW = {  # counterweight name -> (field, delta)
    "movement": ("movement_mod", -1), "heavy": ("movement_mod", -1), "defense": ("defense", -1),
    **{s: ("stat", s) for s in STATS},
}


def _propose_gear(req: dict, rs: Ruleset, catalog: Catalog | None) -> Proposal:
    slot = req.get("slot", "armor")
    if slot not in GEAR_SLOT_REF:
        raise Refusal("unknown_slot", f"Неизвестный слот «{slot}»", slot=slot)
    tier = req.get("tier", "common")
    if tier not in GEAR_TIERS:
        raise Refusal("unknown_tier", f"Неизвестный уровень «{tier}»", tier=tier)
    g = {"slot": slot, "defense": 0, "stat_mods": {}, "movement_mod": 0, "resist": []}
    for k, v in (req.get("properties") or {}).items():
        if k == "defense":
            g["defense"] += int(v)
        elif k == "movement":
            g["movement_mod"] += int(v)
        elif k == "resist":
            for c in ([v] if isinstance(v, str) else list(v)):
                if catalog is not None and c not in {e.effect.canonical for e in catalog.of("effect")}:  # type: ignore[union-attr]
                    raise Refusal("resist_without_effect", f"Состояния «{c}» нет в библиотеке: иммунитет ничего не даст",
                                  canonical=c)
                g["resist"].append(c)
        elif k in STATS:
            g["stat_mods"][k] = g["stat_mods"].get(k, 0) + int(v)
        else:
            raise Refusal("unsupported_property", f"Свойство «{k}» не поддерживается снаряжением", property=k)
    if not -3 <= g["defense"] <= 6 or not -3 <= g["movement_mod"] <= 2 or any(abs(v) > 3 for v in g["stat_mods"].values()):
        raise Refusal("out_of_engine_range", "Значения вне пределов: защита −3…+6, движение −3…+2, характеристика ±3")
    ref = GEAR_SLOT_REF[slot]
    hi = ref * GEAR_TIERS[tier] * (1 + BAND)
    expl: list[str] = []
    cws = list(req.get("counterweights") or [])
    for c in cws:
        if c not in GEAR_CW:
            raise Refusal("fake_counterweight", f"Недостаток «{c}» не действует в игре и не может быть компенсацией. "
                                                "Реальные противовесы: движение, защита или одна из шести "
                                                "характеристик.", counterweight=c)

    class _G:  # light view for _gear_net
        def __init__(self, x: dict) -> None:
            self.__dict__.update(x)

    net, _ = _gear_net(_G(g), catalog, [])
    applied = []
    guard = 0
    while net > hi and guard < 12:
        guard += 1
        if not cws:
            break
        c = cws[(guard - 1) % len(cws)]
        field, delta = GEAR_CW[c]
        if field == "stat":
            if g["stat_mods"].get(delta, 0) <= -3 or g["stat_mods"].get(delta, 0) > 0:
                cws.remove(c)
                continue
            g["stat_mods"][delta] = g["stat_mods"].get(delta, 0) - 1
        elif field == "movement_mod":
            if g["movement_mod"] <= -3:
                cws.remove(c)
                continue
            g["movement_mod"] -= 1
        else:
            if g["defense"] <= -3 or "defense" in (req.get("properties") or {}):
                cws.remove(c)
                continue
            g["defense"] -= 1
        applied.append(c)
        net, _ = _gear_net(_G(g), catalog, [])
    if net > hi:
        alts = [{"add_counterweight": c} for c in ("movement", "dexterity") if c not in (req.get("counterweights") or [])]
        if tier != "masterwork":
            alts.append({"tier": "masterwork"})
        raise Refusal("needs_counterweight" if not req.get("counterweights") else "too_strong",
                      f"Ценность {net:.2f} выше уровня «{TIER_RU[tier]}» (до {hi:.2f}). Нужен реальный противовес "
                      "(движение, защита, характеристика) или более высокий уровень.",
                      value=_r(net, 2), max=_r(hi, 2), alternatives=alts)
    if applied:
        expl.append("Противовесы применены: " + ", ".join(applied) + ".")
    g["stat_mods"] = {k: v for k, v in g["stat_mods"].items() if v}
    expl.insert(0, f"Ценность {net:+.2f}; уровень «{TIER_RU[tier]}» в слоте «{slot}» допускает до {hi:.2f}.")
    return Proposal(ok=True, kind="gear", values=g, explanation=expl, alternatives=[])


# ================================================================ consumables

def _risk_fail(rs: Ruleset, check: Any) -> float:
    lvl = check.difficulty if hasattr(check, "difficulty") else check["difficulty"]
    return 1.0 - p_check(rs, REF_HERO_STAT, rs.target(lvl))


def _assess_consumable(d: Any, rs: Ruleset, catalog: Catalog | None) -> Assessment:
    issues: list[Issue] = []
    benefit, harm_self = _ops_value(d.ops, rs, catalog, issues)
    expl = []
    attack_v = 0.0
    if d.attack is not None:
        attack_v = expected_hit(rs, d.attack.damage, REF_HERO_MOD + d.attack.accuracy, REF_ENEMY_DEFENSE)
        _, oh = _ops_value(d.attack.on_hit, rs, catalog, issues)
        attack_v += p_check(rs, REF_HERO_MOD + d.attack.accuracy, REF_ENEMY_DEFENSE, attack=True) * oh
        expl.append(f"Атака предметом: ожидаемый эффект {attack_v:.2f}.")
    if d.target in ("enemy",) or (d.attack is None and harm_self and not benefit):
        benefit, harm_self = benefit + harm_self, 0.0    # offensive ops hit the enemy: their harm is the benefit
    gross = benefit + attack_v
    if d.target in ("party", "area"):
        gross *= EVENT_RECIPIENTS[d.target]
    risk_harm = p_fail = 0.0
    if d.risk:
        if d.risk_check is None:
            issues.append(Issue(level="error", code="risk_without_check", message="risk ops need a risk check",
                                params={}))
        else:
            p_fail = _risk_fail(rs, d.risk_check)
            _, rh = _ops_value(d.risk, rs, catalog, issues)
            risk_harm = rh
            if p_fail < RISK_MIN_FAIL:
                issues.append(Issue(level="error", code="fake_risk",
                                    message=f"risk check fails only {p_fail:.0%}: not a real counterweight",
                                    params={"p_fail": _r(p_fail, 2), "min": RISK_MIN_FAIL}))
            expl.append(f"Риск: провал {p_fail:.0%} × вред {rh:.1f} → ожидаемый вред {p_fail * rh:.2f}.")
    ev = gross - p_fail * risk_harm - harm_self
    cap = CONSUMABLE_TARGET * TIERS["masterwork"] * (1 + BAND + (RISK_BAND_BONUS if d.risk and p_fail >= RISK_MIN_FAIL else 0))
    ratio = ev / CONSUMABLE_TARGET
    tier = _tier_of(ratio, TIERS) if gross > 0 else "weak"
    expl.insert(0, f"Ожидаемая польза {ev:.2f} (обычное зелье лечения = {CONSUMABLE_TARGET:.0f}).")
    verdict = "ok"
    heal_amounts = [o.amount for o in d.ops if o.op == "heal"]
    if heal_amounts and max(heal_amounts) > CONSUMABLE_MAX_HEAL:
        issues.append(Issue(level="error", code="heal_too_large", message="one item heals at most 20 HP",
                            params={"amount": max(heal_amounts), "max": CONSUMABLE_MAX_HEAL}))
    if any(i.level == "error" for i in issues):
        verdict = "out_of_range"
    elif ev > cap:
        issues.append(Issue(level="error", code="too_strong",
                            message=f"expected value {ev:.2f} exceeds the masterwork band {cap:.2f}",
                            params={"value": _r(ev, 2), "max": _r(cap, 2)}))
        verdict = "out_of_range"
    elif ev <= 0 and gross > 0:
        issues.append(Issue(level="warning", code="too_weak",
                            message=f"expected value {ev:.2f}: the risk outweighs the benefit",
                            params={"value": _r(ev, 2)}))
        verdict = "out_of_range"
    elif tier == "weak":
        verdict = "weak"
    elif tier in ("masterwork", "over"):
        verdict = "strong"
    return Assessment(kind="consumable", verdict=verdict, issues=issues, explanation=expl,
                      budget={"value": _r(ev), "gross": _r(gross), "risk_fail": _r(p_fail), "risk_harm": _r(risk_harm),
                              "target": CONSUMABLE_TARGET, "ratio": _r(ratio), "tier": tier, "max": _r(cap)})


def _propose_consumable(req: dict, rs: Ruleset, catalog: Catalog | None) -> Proposal:
    tier = req.get("tier", "common")
    if tier not in TIERS:
        raise Refusal("unknown_tier", f"Неизвестный уровень «{tier}»", tier=tier)
    props = req.get("properties") or {}
    heal = int(props.get("heal", 0))
    effect = props.get("effect")
    if heal <= 0 and not effect:
        raise Refusal("no_effect", "Расходник должен что-то делать: лечение или эффект")
    if heal > CONSUMABLE_MAX_HEAL:
        raise Refusal("heal_too_large", f"Один предмет лечит не больше {CONSUMABLE_MAX_HEAL} ОЗ", amount=heal)
    ops: list[dict] = []
    if heal:
        ops.append({"op": "heal", "amount": heal, "target": "self"})
    if effect:
        if catalog is not None and _effect_of(effect, catalog) is None:
            raise Refusal("effect_unknown", f"Эффекта {effect} нет в библиотеке", ref=effect)
        ops.append({"op": "apply_effect", "effect": effect, "target": "self"})
    risk = req.get("risk")
    risk_ops, risk_check = [], None
    expl: list[str] = []
    if risk:
        lvl = risk.get("check", "normal")
        if lvl not in DIFFICULTIES:
            raise Refusal("bad_property", f"Неизвестная сложность «{lvl}»", property="risk.check")
        stat = risk.get("stat", "endurance")
        risk_check = {"stat": stat, "difficulty": lvl}
        p_fail = _risk_fail(rs, risk_check)
        if p_fail < RISK_MIN_FAIL:
            raise Refusal("fake_risk", f"Проверка риска проваливается лишь в {p_fail:.0%} случаев — это не "
                                       f"настоящий противовес (нужно ≥ {RISK_MIN_FAIL:.0%}). Выберите проверку сложнее.",
                          p_fail=_r(p_fail, 2), alternatives=[{"risk": {"check": "normal"}}, {"risk": {"check": "hard"}}])
        if risk.get("damage_on_fail"):
            risk_ops.append({"op": "damage", "amount": int(risk["damage_on_fail"]), "target": "self"})
        if risk.get("effect_on_fail"):
            risk_ops.append({"op": "apply_effect", "effect": risk["effect_on_fail"], "target": "self"})
        if not risk_ops:
            raise Refusal("fake_risk", "Риск без последствий при провале не является противовесом")
    from app.game.catalog import ConsumableDef

    draft = ConsumableDef.model_validate({"id": "x", "kind": "consumable", "name": "x", "target": "self", "ops": ops,
                                         "risk": risk_ops, "risk_check": risk_check})
    a = _assess_consumable(draft, rs, catalog)
    target_hi = CONSUMABLE_TARGET * TIERS[tier] * (1 + BAND + (RISK_BAND_BONUS if risk_ops else 0))
    alts: list[dict] = []
    if a.budget["value"] > target_hi and heal:
        excess = a.budget["value"] - target_hi
        new_heal = max(1, heal - math.ceil(excess))
        if new_heal == heal:
            new_heal = heal - 1
        expl.append(f"Польза {a.budget['value']:.2f} выше уровня «{TIER_RU[tier]}» (до {target_hi:.2f}): лечение "
                    f"{heal}→{new_heal}.")
        ops[0]["amount"] = new_heal
        alts = [{"add_risk": {"check": "normal", "damage_on_fail": 4}}, {"tier": "fine" if tier == "common" else "masterwork"}]
        draft = draft.model_copy(update={"ops": ConsumableDef.model_validate(
            {"id": "x", "kind": "consumable", "name": "x", "ops": ops}).ops})
        a = _assess_consumable(draft, rs, catalog)
    elif a.verdict == "out_of_range":
        raise Refusal(a.issues[0].code if a.issues else "too_strong", "Комбинация вне допустимого диапазона: "
                      + "; ".join(i.message for i in a.issues), **(a.issues[0].params if a.issues else {}))
    expl = a.explanation + expl
    values = {"target": "self", "range": 0, "ops": ops, "risk": risk_ops, "risk_check": risk_check}
    return Proposal(ok=True, kind="consumable", values=values, explanation=expl, alternatives=alts,
                    assessment=a.model_dump())


# ================================================================ events

def event_curve(rs: Ruleset, impact: float) -> float:
    ev = rs.events
    r = ev.reference_impact
    if ev.curve == "exp":
        return ev.p_max * math.exp(-ev.steepness * max(0.0, impact - r) / r)
    if ev.curve == "power":
        return ev.p_max * (r / max(impact, r)) ** ev.steepness
    x = max(0.0, impact - r) / r
    return ev.p_max * 2 / (1 + math.exp(ev.steepness * x))


def max_impact(rs: Ruleset) -> float:
    """Largest impact whose stage-1 probability stays >= p_min (binary search on the monotonic curve)."""
    lo, hi = 0.0, 100.0
    if event_curve(rs, hi) >= rs.events.p_min:
        return hi
    for _ in range(60):
        mid = (lo + hi) / 2
        if event_curve(rs, mid) >= rs.events.p_min:
            lo = mid
        else:
            hi = mid
    return lo


def event_impact(ops: list, catalog: Catalog | None, issues: list[Issue] | None = None) -> float:
    """Candidate-1 impact (identical to the corpus generator, unclamped): |hp|/4 x recipients, lasting effects
    potency x duration / 2 x recipients, spawn by encounter difficulty; positive and negative parts add."""
    issues = issues if issues is not None else []
    total = 0.0
    for op in ops:
        o = op if isinstance(op, dict) else op.model_dump()
        m = EVENT_RECIPIENTS.get(o.get("target", ""), 1.0)
        k = o["op"]
        if k in ("damage", "heal"):
            total += o["amount"] / 4 * m
        elif k == "apply_effect":
            e = _effect_of(o["effect"], catalog)
            if e is None:
                issues.append(Issue(level="warning", code="effect_unknown",
                                    message=f"effect {o['effect']} is not in the library: impact not counted",
                                    params={"ref": o["effect"]}))
            elif e.mode == "instant":
                total += max(e.damage, e.heal) / 4 * m + 0.25 * len(e.cleanses) * m
            else:
                total += e.potency * e.duration_turns / 2 * m
        elif k == "remove_effect":
            total += 0.5 * m
        elif k in ("give_item", "remove_item"):
            total += 0.5 * o.get("count", 1)
        elif k == "spawn_encounter":
            d = catalog.defs.get(o["encounter"]) if catalog is not None else None
            if d is None:
                issues.append(Issue(level="warning", code="encounter_unknown",
                                    message=f"encounter {o['encounter']} is not in the library: assumed normal",
                                    params={"ref": o["encounter"]}))
                total += EVENT_SPAWN_COST["normal"]
            else:
                total += EVENT_SPAWN_COST[d.difficulty]   # type: ignore[union-attr]
        elif k == "set_flag":
            total += 0.1
        elif k == "start_quest":
            total += 0.3
        elif k == "end_turn":
            total += 1.0
        elif k == "reveal_area":
            total += 0.3
    return total


def _harmful(o: dict, catalog: Catalog | None) -> bool:
    if o["op"] in ("damage", "spawn_encounter", "end_turn", "remove_item"):
        return True
    if o["op"] == "apply_effect":
        e = _effect_of(o["effect"], catalog)
        return e is not None and e.polarity == "debuff"
    return False


def _beneficial(o: dict, catalog: Catalog | None) -> bool:
    if o["op"] in ("heal", "give_item", "remove_effect"):
        return True
    if o["op"] == "apply_effect":
        e = _effect_of(o["effect"], catalog)
        return e is not None and e.polarity == "buff"
    return False


def _assess_event_ops(category: str, ops: list, declared: float | None, rs: Ruleset, catalog: Catalog | None
                      ) -> Assessment:
    issues: list[Issue] = []
    raw = [o if isinstance(o, dict) else o.model_dump() for o in ops]
    imp = event_impact(raw, catalog, issues)
    p1 = event_curve(rs, imp)
    p2 = p_check(rs, 0, rs.target(rs.events.stage2_difficulty))
    mx = max_impact(rs)
    expl = [f"Влияние {imp:.2f} (положительные и отрицательные части складываются по модулю).",
            f"Вероятность первой стадии {p1:.4f}, второй {p2:.3f}; итог за проверку {p1 * p2:.5f}."]
    harm = [o["op"] for o in raw if _harmful(o, catalog)]
    good = [o["op"] for o in raw if _beneficial(o, catalog)]
    if category == "positive" and (harm or not good):
        issues.append(Issue(level="error", code="category_mismatch",
                            message="a positive event must help and must not harm",
                            params={"category": category, "harmful": harm, "beneficial": good}))
    if category == "negative" and not harm:
        issues.append(Issue(level="error", code="category_mismatch",
                            message="a negative event needs at least one harmful op",
                            params={"category": category, "harmful": harm, "beneficial": good}))
    ref = rs.events.reference_impact
    mixed = bool(harm) and bool(good)
    if category == "neutral" and (any(o["op"] in ("damage", "spawn_encounter") for o in raw)
                                  or imp > (2 * ref if mixed else ref)):
        issues.append(Issue(level="error", code="category_mismatch",
                            message="a neutral event deals no damage, spawns nothing and is either a trade-off "
                                    f"(impact <= {2 * ref}) or minor (impact <= {ref})",
                            params={"category": category, "impact": _r(imp, 2), "max": 2 * ref if mixed else ref,
                                    "mixed": mixed}))
    if p1 < rs.events.p_min:
        issues.append(Issue(level="error", code="too_extreme",
                            message=f"impact {imp:.2f} is too extreme (p1 {p1:.4f} < p_min {rs.events.p_min}); rarity "
                                    "does not justify a destructive effect",
                            params={"impact": _r(imp, 2), "max": _r(mx, 2), "p1": _r(p1, 5), "p_min": rs.events.p_min}))
    elif imp > 10:
        issues.append(Issue(level="error", code="impact_out_of_range", message="event impact is limited to 10",
                            params={"impact": _r(imp, 2), "max": 10}))
    if declared is not None and abs(declared - min(10.0, imp)) > 0.05:
        issues.append(Issue(level="warning", code="impact_mismatch",
                            message=f"declared impact {declared} differs from the computed {imp:.2f}",
                            params={"declared": declared, "computed": _r(min(10.0, imp), 2)}))
    verdict = "out_of_range" if any(i.level == "error" for i in issues) else ("strong" if imp > 2 * rs.events.reference_impact else "ok")
    return Assessment(kind="event", verdict=verdict, impact=_r(imp), issues=issues, explanation=expl,
                      budget={"impact": _r(imp), "max_impact": _r(mx), "p_stage1": _r(p1, 5), "p_stage2": _r(p2, 4),
                              "p_per_check": _r(p1 * p2, 6), "reference": rs.events.reference_impact})


def _propose_event(req: dict, rs: Ruleset, catalog: Catalog | None) -> Proposal:
    category = req.get("category", "neutral")
    if category not in ("positive", "negative", "neutral", "story"):
        raise Refusal("unknown_category", f"Неизвестная категория события «{category}»", category=category)
    ops = req.get("ops")
    if not isinstance(ops, list) or not ops:
        raise Refusal("no_effect", "Событию нужен хотя бы один эффект (операция)")
    from app.game.catalog import EventDef

    try:
        draft = EventDef.model_validate({"id": "x", "kind": "event", "name": "x", "category": category, "impact": 0,
                                         "ops": ops})
    except ValidationError as e:
        err = e.errors()[0]
        raise Refusal("invalid_ops", "Недопустимая операция: " + ".".join(str(x) for x in err["loc"]),
                      field=".".join(str(x) for x in err["loc"])) from None
    a = _assess_event_ops(category, draft.ops, None, rs, catalog)
    errs = [i for i in a.issues if i.level == "error"]
    if errs:
        i = errs[0]
        msg = {"too_extreme": f"Слишком сильное событие (влияние {a.impact:.1f}, допустимо до {a.budget['max_impact']:.1f}): "
                              "редкость не оправдывает разрушительный эффект — уменьшите силу, число получателей или "
                              "длительность.",
               "category_mismatch": "Операции не соответствуют категории события.",
               "impact_out_of_range": "Влияние события ограничено 10."}.get(i.code, i.message)
        raise Refusal(i.code, msg, **i.params, alternatives=[{"max_impact": a.budget["max_impact"]}])
    values = {"category": category, "ops": [o.model_dump(mode="json") for o in draft.ops], "impact": round(min(10.0, a.impact or 0), 2)}
    return Proposal(ok=True, kind="event", values=values, explanation=a.explanation, assessment=a.model_dump())


# ================================================================ effects

def _assess_effect(d: Any, rs: Ruleset, catalog: Catalog | None) -> Assessment:
    e: EffectDef_ = d.effect
    issues: list[Issue] = []
    expect = effect_potency(e)
    val = effect_value(e, rs)
    expl = [f"Каноническая сила по шкале: {expect} (указано {e.potency}); ценность ≈ {val:.2f} ОЗ-эквивалента."]
    if e.potency != expect:
        issues.append(Issue(level="warning", code="potency_mismatch",
                            message=f"potency {e.potency} differs from the canonical scale value {expect}",
                            params={"declared": e.potency, "expected": expect}))
    if e.mode == "control":
        if e.duration_turns > rs.statuses.max_control_turns:
            issues.append(Issue(level="error", code="control_too_long",
                                message=f"control lasts {e.duration_turns} turns, the cap is {rs.statuses.max_control_turns}",
                                params={"duration": e.duration_turns, "max": rs.statuses.max_control_turns}))
        if e.polarity == "buff":
            issues.append(Issue(level="error", code="polarity_mode_mismatch", message="a control effect is never a buff",
                                params={"polarity": e.polarity, "mode": e.mode}))
        if e.control == "stun" and e.exit_check in ("very_hard", "heroic"):
            issues.append(Issue(level="error", code="stun_exit_too_hard",
                                message="a stun exit check harder than 'hard' makes chain locks likely",
                                params={"exit_check": e.exit_check}))
    if e.mode == "modifier":
        signs = [v for v in e.stat_mods.values()] + [e.defense_mod, e.damage_mod, e.movement_mod]
        if e.polarity == "buff" and any(v < 0 for v in signs) and not any(v > 0 for v in signs):
            issues.append(Issue(level="error", code="polarity_mode_mismatch", message="a buff with only penalties",
                                params={"polarity": e.polarity}))
        if e.polarity == "debuff" and any(v > 0 for v in signs):
            issues.append(Issue(level="error", code="polarity_mode_mismatch", message="a debuff with a bonus",
                                params={"polarity": e.polarity}))
    if e.mode in ("instant", "periodic") and e.polarity == "buff" and e.damage:
        issues.append(Issue(level="error", code="polarity_mode_mismatch", message="a buff that deals damage",
                            params={"polarity": e.polarity}))
    if e.mode in ("instant", "periodic") and e.polarity == "debuff" and e.heal:
        issues.append(Issue(level="error", code="polarity_mode_mismatch", message="a debuff that heals",
                            params={"polarity": e.polarity}))
    if e.duration_turns > 6 and e.mode != "control":
        issues.append(Issue(level="warning", code="duration_long",
                            message=f"{e.duration_turns} turns is long for a status", params={"duration": e.duration_turns}))
    if expect > 6:
        issues.append(Issue(level="error", code="too_strong", message=f"potency {expect} exceeds the scale (<= 6)",
                            params={"value": expect, "max": 6}))
    verdict = "out_of_range" if any(i.level == "error" for i in issues) else ("strong" if expect >= 4 else "ok")
    return Assessment(kind="effect", verdict=verdict, issues=issues, explanation=expl,
                      budget={"potency_expected": expect, "potency": e.potency, "value": _r(val)})


def _propose_effect(req: dict, rs: Ruleset, catalog: Catalog | None) -> Proposal:
    canonical = req.get("canonical")
    polarity = req.get("polarity", "debuff")
    mode = req.get("mode", "modifier")
    strength = req.get("strength", "moderate")
    if strength not in POTENCY_BY_STRENGTH:
        raise Refusal("bad_property", f"Неизвестная сила «{strength}»", property="strength")
    mag = POTENCY_BY_STRENGTH[strength]
    dur = int(req.get("duration", 0 if mode == "instant" else 2))
    body: dict[str, Any] = {"canonical": canonical, "polarity": polarity, "mode": mode, "potency": 0,
                            "duration_turns": dur}
    if catalog is not None and canonical:
        same = [x.effect for x in catalog.of("effect") if x.effect.canonical == canonical]  # type: ignore[union-attr]
        if same and any(s.polarity != polarity or s.mode != mode for s in same):
            raise Refusal("canonical_conflict", f"Тип «{canonical}» уже существует с другой полярностью или режимом: "
                                                "одинаковый канонический тип должен складываться одинаково",
                          canonical=canonical)
    if mode == "control":
        if polarity != "debuff":
            raise Refusal("polarity_mode_mismatch", "Контроль (оглушение, обездвиживание, немота) — всегда отрицательный эффект")
        control = req.get("control", "stun")
        if control not in CONTROL_TURN_VALUE:
            raise Refusal("bad_property", f"Неизвестный контроль «{control}»", property="control")
        if dur > rs.statuses.max_control_turns:
            raise Refusal("control_too_long", f"Контроль длится не больше {rs.statuses.max_control_turns} ходов "
                                              "(защита от бесконечного оглушения)", duration=dur,
                          max=rs.statuses.max_control_turns, alternatives=[{"duration": rs.statuses.max_control_turns}])
        body["control"] = control
        if control == "stun":
            body["exit_check"] = STUN_EXIT_BY_SEVERITY.get(req.get("severity", "normal"), "normal")
    elif mode == "modifier":
        field = req.get("field", "damage_mod")
        sign = 1 if polarity == "buff" else -1
        if field in STATS:
            body["stat_mods"] = {field: sign * min(mag, 3)}
        elif field in ("defense_mod", "damage_mod", "movement_mod"):
            body[field] = sign * min(mag, 3)
        else:
            raise Refusal("bad_property", f"Неизвестный параметр «{field}»", property="field")
        if dur < 1:
            raise Refusal("bad_property", "Длящемуся эффекту нужна длительность ≥ 1", property="duration")
    elif mode == "periodic":
        body["heal" if polarity == "buff" else "damage"] = mag
        if dur < 1:
            raise Refusal("bad_property", "Длящемуся эффекту нужна длительность ≥ 1", property="duration")
    elif mode == "instant":
        body["duration_turns"] = 0
        body["heal" if polarity == "buff" else "damage"] = 4 * mag - 1 if mag > 1 else 3
    else:
        raise Refusal("bad_property", f"Неизвестный режим «{mode}»", property="mode")
    if not canonical:
        raise Refusal("bad_property", "Нужен канонический тип (например, poison)", property="canonical")
    try:
        e = EffectDef_.model_validate(body)
    except ValidationError as err:
        raise Refusal("invalid_effect", str(err.errors()[0].get("msg")), field=".".join(map(str, err.errors()[0]["loc"]))) from None
    body["potency"] = effect_potency(e)
    from app.game.catalog import EffectDef

    a = _assess_effect(EffectDef.model_validate({"id": "x", "kind": "effect", "name": "x", "effect": body}), rs, catalog)
    if a.verdict == "out_of_range":
        i = next(x for x in a.issues if x.level == "error")
        raise Refusal(i.code, i.message, **i.params)
    return Proposal(ok=True, kind="effect", values={"effect": body}, explanation=a.explanation, assessment=a.model_dump())


# ================================================================ enemies

def _enemy_numbers(stats: dict[str, int], hp: int | None, attack: Any, rs: Ruleset) -> dict[str, float]:
    eff = {s: max(rs.stats.floor, min(rs.stats.effective_max, int(stats.get(s, 0)))) for s in STATS}
    a = attack if isinstance(attack, dict) else attack.model_dump()
    atk_mod = eff[a["stat"]] + a.get("accuracy", 0)
    dfn = rs.eval(rs.derived.defense, eff)
    hp_v = hp if hp is not None else rs.eval(rs.derived.hp, eff)
    dmg = a["damage"] + (rs.eval(rs.derived.melee_damage_bonus, eff) if a["range"] == 1 else 0)
    return {"attack_mod": atk_mod, "defense": dfn, "hp": hp_v, "damage": dmg, "range": a["range"]}


def _raw_threat(n: dict[str, float], rs: Ruleset, on_hit_harm: float = 0.0, abilities: int = 0) -> float:
    p_atk = p_check(rs, int(n["attack_mod"]), REF_HERO_DEFENSE, attack=True)
    dmg = expected_hit(rs, n["damage"], int(n["attack_mod"]), REF_HERO_DEFENSE) + p_atk * ON_HIT_SHARE * on_hit_harm
    hero_hit = max(0.05, p_check(rs, REF_HERO_MOD, int(n["defense"]), attack=True))
    raw = n["hp"] * dmg / hero_hit
    if n["range"] > 1:
        raw *= 1.15
    return raw * (1 + 0.1 * abilities)


def _reference_raw(rs: Ruleset) -> float:
    """Threat 1.0 = the S3 soldier at the standard tier (attack +4, damage 5, HP 18, DEF 9, melee)."""
    return _raw_threat({"attack_mod": 4, "defense": 9, "hp": 18, "damage": 5, "range": 1}, rs)


def _role_template_threat(role: str, rs: Ruleset) -> float:
    t = ROLE_TEMPLATES[role]
    stat = ROLE_ATTACK_STAT.get(role, "strength" if t["stats"]["strength"] >= t["stats"]["dexterity"] else "dexterity")
    n = _enemy_numbers(t["stats"], t["hp"], {"stat": stat, "damage": t["damage"], "accuracy": t["accuracy"],
                                              "range": t["range"]}, rs)
    return _raw_threat(n, rs) / _reference_raw(rs)


def _assess_enemy(d: Any, rs: Ruleset, catalog: Catalog | None) -> Assessment:
    issues: list[Issue] = []
    body = d.body
    if not body.attacks:
        issues.append(Issue(level="warning", code="enemy_no_attack", message="an enemy without an attack only moves",
                            params={}))
        atk = {"stat": "strength", "damage": rs.combat.unarmed_damage, "accuracy": 0, "range": 1, "on_hit": []}
    else:
        atk = max((a.model_dump() for a in body.attacks), key=lambda a: a["damage"])
    n = _enemy_numbers(body.stats, body.hp, atk, rs)
    _, oh = _ops_value(atk.get("on_hit", []), rs, catalog, issues)
    threat = _raw_threat(n, rs, oh, len(body.abilities)) / _reference_raw(rs)
    role_t = _role_template_threat(d.role, rs)
    lo, hi = role_t * ROLE_THREAT_RANGE[0], role_t * ROLE_THREAT_RANGE[1]
    expl = [f"Атака +{n['attack_mod']:.0f}, урон {n['damage']:.0f}, ОЗ {n['hp']:.0f}, защита {n['defense']:.0f}.",
            f"Угроза {threat:.2f} (1.00 = солдат стандартного уровня; ОЗ × ожидаемый урон / шанс героя попасть).",
            f"Роль «{ROLE_RU.get(d.role, d.role)}»: стандарт {role_t:.2f}, допустимо {lo:.2f}–{hi:.2f}."]
    if n["attack_mod"] > ENEMY_HARD_LIMITS["attack_mod"] or n["defense"] > ENEMY_HARD_LIMITS["defense"]:
        issues.append(Issue(level="error", code="hero_checks_pointless",
                            message="attack > +8 or defense > 14 makes hero checks pointless",
                            params={"attack_mod": n["attack_mod"], "defense": n["defense"]}))
    if d.threat is not None and abs(d.threat - threat) > 0.05:
        issues.append(Issue(level="info", code="threat_mismatch",
                            message=f"stored threat {d.threat} differs from the computed {threat:.2f}",
                            params={"declared": d.threat, "computed": _r(threat, 2)}))
    if d.role == "boss" and not d.campaign_bound:
        issues.append(Issue(level="warning", code="boss_not_bound",
                            message="a boss should be bound to a campaign, not in universal pools", params={}))
    verdict = "ok"
    if any(i.level == "error" for i in issues):
        verdict = "out_of_range"
    elif threat > hi:
        issues.append(Issue(level="error", code="too_strong", message=f"threat {threat:.2f} above the {d.role} range {hi:.2f}",
                            params={"value": _r(threat, 2), "max": _r(hi, 2), "role": d.role}))
        verdict = "out_of_range"
    elif threat < lo:
        issues.append(Issue(level="warning", code="too_weak", message=f"threat {threat:.2f} below the {d.role} range {lo:.2f}",
                            params={"value": _r(threat, 2), "min": _r(lo, 2), "role": d.role}))
        verdict = "out_of_range"
    elif threat > role_t * 1.35:
        verdict = "strong"
    elif threat < role_t * 0.75:
        verdict = "weak"
    return Assessment(kind="enemy", verdict=verdict, threat=_r(threat), issues=issues, explanation=expl,
                      budget={"threat": _r(threat), "role_standard": _r(role_t), "range": [_r(lo), _r(hi)], **n})


def _propose_enemy(req: dict, rs: Ruleset, catalog: Catalog | None) -> Proposal:
    role = req.get("role")
    if role not in ROLE_TEMPLATES:
        raise Refusal("unknown_role", f"Неизвестная роль «{role}»", role=role, allowed=sorted(ROLE_TEMPLATES))
    tier = req.get("difficulty", "standard")
    tier = ENEMY_TIER_ALIASES.get(tier, tier)
    if tier not in ENEMY_TIERS:
        raise Refusal("unknown_tier", f"Неизвестный уровень сложности «{tier}»", tier=tier, allowed=list(ENEMY_TIERS))
    subtype = req.get("subtype", "bandit")
    t = ROLE_TEMPLATES[role]
    da, dd, mh = ENEMY_TIERS[tier]
    stats = dict(t["stats"])
    for k, v in (req.get("stats") or {}).items():
        if k not in STATS:
            raise Refusal("bad_property", f"Неизвестная характеристика «{k}»", property=k)
        stats[k] = int(v)
    if any(not rs.stats.floor <= v <= rs.stats.effective_max for v in stats.values()):
        raise Refusal("out_of_engine_range", f"Характеристики врага в пределах {rs.stats.floor}…"
                                             f"{rs.stats.effective_max}")
    hp = max(1, round(t["hp"] * mh))
    if req.get("seed") is not None:            # deterministic variant inside +-10 %
        hp = max(1, hp + _seed_pick(req["seed"], f"{role}:{tier}:hp", [-1, 0, 1]) * max(1, round(hp * 0.1)))
    rng = int(req.get("range", t["range"]))
    stat = ROLE_ATTACK_STAT.get(role, "strength" if stats["strength"] >= stats["dexterity"] else "dexterity")
    if rng > 1 and role not in ROLE_ATTACK_STAT:
        stat = "perception"
    attack = {"name": req.get("attack_name") or "Удар", "stat": stat, "range": rng,
              "damage": max(1, t["damage"] + dd), "accuracy": max(-4, min(4, t["accuracy"] + da)), "on_hit": []}
    if req.get("on_hit_effect"):
        if catalog is not None and _effect_of(req["on_hit_effect"], catalog) is None:
            raise Refusal("effect_unknown", f"Эффекта {req['on_hit_effect']} нет в библиотеке", ref=req["on_hit_effect"])
        attack["on_hit"] = [{"op": "apply_effect", "effect": req["on_hit_effect"], "target": "enemy"}]
    from app.game.catalog import EnemyDef

    values = {"subtype": subtype, "role": role, "campaign_bound": role == "boss",
              "body": {"stats": stats, "hp": hp, "attacks": [attack], "abilities": list(req.get("abilities") or [])},
              "behaviour": {"profile": t["profile"], "weights": dict(t["weights"])}}
    try:
        draft = EnemyDef.model_validate({"id": "x", "kind": "enemy", "name": "x", **values})
    except ValidationError as err:
        raise Refusal("invalid_enemy", str(err.errors()[0].get("msg")), field=".".join(map(str, err.errors()[0]["loc"]))) from None
    a = _assess_enemy(draft, rs, catalog)
    errs = [i for i in a.issues if i.level == "error"]
    if errs:
        i = errs[0]
        msg = {"hero_checks_pointless": "Атака выше +8 или защита выше 14 делают проверки героев бессмысленными.",
               "too_strong": f"Угроза {a.threat} выше допустимой для роли."}.get(i.code, i.message)
        raise Refusal(i.code, msg, **i.params, alternatives=[{"difficulty": "standard"}, {"stats": {}}])
    values["threat"] = a.threat
    expl = [f"Роль «{ROLE_RU[role]}», уровень «{TIER_RU[tier]}»: точность {attack["accuracy"]:+d}, урон {attack['damage']}, "
            f"ОЗ {hp}."] + a.explanation
    alts = [{"difficulty": x} for x in ENEMY_TIERS if x != tier]
    return Proposal(ok=True, kind="enemy", values=values, explanation=expl, alternatives=alts, assessment=a.model_dump())


# ================================================================ public API

_ASSESS = {"weapon": _assess_weapon, "gear": _assess_gear, "consumable": _assess_consumable, "enemy": _assess_enemy,
           "effect": _assess_effect}
_PROPOSE = {"weapon": _propose_weapon, "gear": _propose_gear, "consumable": _propose_consumable,
            "enemy": _propose_enemy, "event": _propose_event, "effect": _propose_effect}


def propose(kind: str, request: dict | None, ruleset: Ruleset | str | None = None,
            catalog: Catalog | None = None) -> Proposal:
    """A request in human terms -> concrete values + explanations, or a refusal with a machine code."""
    rs = _rs(ruleset)
    if kind not in _PROPOSE:
        return Proposal(ok=False, kind=str(kind), refusal_code="unsupported_kind",
                        refusal_params={"kind": kind, "supported": list(SUPPORTED_KINDS)},
                        explanation=[f"Автобаланс не поддерживает тип «{kind}»."])
    if not isinstance(request, dict):
        return Proposal(ok=False, kind=kind, refusal_code="bad_request", explanation=["Запрос должен быть объектом."])
    try:
        return _PROPOSE[kind](request, rs, catalog)
    except Refusal as r:
        params = dict(r.params)
        alts = params.pop("alternatives", [])
        return Proposal(ok=False, kind=kind, refusal_code=r.code, refusal_params=params, explanation=[r.message_ru],
                        alternatives=alts)
    except (TypeError, ValueError) as e:      # malformed numbers in the request: refuse, never guess
        return Proposal(ok=False, kind=kind, refusal_code="bad_request", refusal_params={"error": type(e).__name__},
                        explanation=["Запрос содержит недопустимые значения."])


def evaluate(definition: Any, ruleset: Ruleset | str | None = None, catalog: Catalog | None = None) -> Assessment:
    """Budget / threat / impact + issues of an existing definition (dict or model). Never raises on bad input:
    an invalid definition comes back as verdict 'refused' with the schema problem."""
    rs = _rs(ruleset)
    if isinstance(definition, dict):
        try:
            definition = DEFINITION.validate_python(definition)
        except ValidationError as e:
            err = e.errors()[0]
            loc = ".".join(str(x) for x in err.get("loc", ()))
            return Assessment(kind=str(definition.get("kind")), verdict="refused",
                              issues=[Issue(level="error", code="schema_invalid", message=f"{loc}: {err.get('msg')}",
                                            params={"field": loc})])
    kind = definition.kind
    if kind == "event":
        return _assess_event_ops(definition.category, definition.ops, definition.impact, rs, catalog)
    fn = _ASSESS.get(kind)
    if fn is None:
        return Assessment(kind=kind, verdict="not_applicable",
                          explanation=[f"Для типа «{kind}» автобаланс не считает бюджет."])
    return fn(definition, rs, catalog)
