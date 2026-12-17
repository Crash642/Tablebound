"""Research VARIANTS for the stabilization balance study (M1-M5, task 2026-12-17 §5).

Nothing here changes the shipped rules. A variant is a named, composable transformation applied
inside the research harness only:

* ruleset variants  -> a modified COPY of candidate-1 (``Ruleset.model_validate`` of a patched dump);
* corpus variants   -> a modified COPY of the supported definitions passed to ``make_version``;
* engine variants   -> a research continuation for the ``attack`` check kind, registered in the
                       worker process only (``combat.register_check_kind``), never in the app.

Variant names (join with ``+``):

  base         candidate-1 as shipped (control)
  floor0       stats.effective_min = 0 (plain max(0, x) floor of every effective stat; heroes AND enemies)
  comp         hero templates re-distributed so base_i >= max(0, -class_mod_i) (budget kept 10);
               meant to be combined with floor0 (then the floor never fires for template heroes)
  int          derived.spell_damage_bonus = floor(INT/2) (0..4) for magic attacks (Q22 ablation)
  meleeprop    STR melee bonus decided by the weapon category 'melee' (reach spears keep it), not range==1
  ctrlzero     an attack whose base damage is 0 and that has on-hit ops is pure control:
               no min_damage, no stat bonus, no crit damage (ops still apply)
  cap1         encounter trimmed to at most party_size + 1 enemies (composition / action-economy ablation)
  cap0         encounter trimmed to at most party_size enemies
  ehp80        enemy HP x0.8 (rounded half up, >= 1)
  edmg1        enemy attack damage -1 for attacks with damage >= 2
  tmplweap     hero templates whose weapon attack stat is below their best class stat among STR/DEX/INT/PER get a
               weapon of an allowed category on that stat, only when the current attack mod is <= +1 (healer -> weapon.wand.base, INT): template generator fix
  move5        movement = 5 + 0.25*DEX (min 3, max 7) instead of 4 + 0.334*DEX (2..7)   [M3 formula]
  gearcap1     heavy gear/weapon movement penalties capped at -1 in total                   [M3]
"""

from __future__ import annotations

import copy
import math
from typing import Any

STATS = ("strength", "dexterity", "intellect", "endurance", "perception", "luck")


def parts(name: str) -> list[str]:
    return [p for p in name.split("+") if p and p != "base"]


# ------------------------------------------------------------------ ruleset

def ruleset_for(name: str):
    from app.game.rules import Ruleset, load
    rs = load("candidate-1")
    ps = parts(name)
    if not any(p in ("floor0", "int", "move5") for p in ps):
        return rs
    d = rs.model_dump(mode="json")
    if "floor0" in ps:
        d["stats"]["effective_min"] = 0
    if "int" in ps:
        d["derived"]["spell_damage_bonus"] = {"base": 0, "per": {"intellect": 0.5}, "min": 0, "max": 4}
    if "move5" in ps:
        d["derived"]["movement"] = {"base": 5, "per": {"dexterity": 0.25}, "min": 3, "max": 7}
    d["id"] = "research-" + "-".join(sorted(p for p in ps if p in ("floor0", "int", "move5")))
    d["notes"] = "RESEARCH VARIANT of candidate-1 built in tools/balance/engine_sim/variants.py; not shipped."
    return Ruleset.model_validate(d)


# ------------------------------------------------------------------ hero templates (M1 'comp')

def compensate_base(base: dict[str, int], mods: dict[str, int], base_max: int = 4) -> dict[str, int]:
    """base_i >= max(0, -mod_i) keeping the budget: raise deficit stats, take the points from the
    highest base among stats with class mod <= 0 that are not themselves at their minimum
    (keeps the class plus stats intact); fall back to any stat above its minimum."""
    b = {s: int(base.get(s, 0)) for s in STATS}
    need = {s: max(0, -mods.get(s, 0)) for s in STATS}
    debt = 0
    for s in STATS:
        if b[s] < need[s]:
            debt += need[s] - b[s]
            b[s] = need[s]
    order_pref = [s for s in STATS if mods.get(s, 0) <= 0]
    while debt > 0:
        cand = [s for s in order_pref if b[s] > need[s]] or [s for s in STATS if b[s] > need[s]]
        if not cand:
            raise ValueError("cannot compensate within the budget")
        s = max(cand, key=lambda k: (b[k], -STATS.index(k)))
        b[s] -= 1
        debt -= 1
    assert all(0 <= v <= base_max for v in b.values())
    return b


def _templates_comp(defs: dict[str, dict]) -> None:
    for d in defs.values():
        if d["kind"] != "hero_template":
            continue
        cls = defs.get(d["class_id"])
        if cls is None:
            continue
        d["base_stats"] = compensate_base(d["base_stats"], cls.get("stat_mods", {}))


WEAPON_FOR_STAT = {("magic", "intellect"): "weapon.wand.base", ("ranged", "perception"): "weapon.shortbow.base",
                   ("melee", "dexterity"): "weapon.rapier.base", ("melee", "strength"): "weapon.mace.base"}


def _templates_weapon(defs: dict[str, dict]) -> None:
    for d in defs.values():
        if d["kind"] != "hero_template":
            continue
        cls = defs.get(d["class_id"], {})
        mods = cls.get("stat_mods", {})
        eff = {s: d["base_stats"].get(s, 0) + mods.get(s, 0) for s in STATS}
        w = next((defs[x] for x in d.get("equipped", []) if defs.get(x, {}).get("kind") == "weapon"), None)
        cur = eff.get(w["attack"]["stat"], 0) + w["attack"].get("accuracy", 0) if w else -9
        best = None
        for (cat, stat), wid in WEAPON_FOR_STAT.items():
            if cat in cls.get("weapon_categories", ["melee", "ranged", "magic"]) and wid in defs:
                val = eff.get(stat, 0) + defs[wid]["attack"].get("accuracy", 0)
                if best is None or val > best[0]:
                    best = (val, wid)
        if best and cur <= 1 and best[0] >= cur + 2:   # only clearly mismatched kits (attack mod <= +1)
            d["equipped"] = [x for x in d.get("equipped", []) if defs.get(x, {}).get("kind") != "weapon"] + [best[1]]
            d["items"] = [x for x in d.get("items", []) if defs.get(x, {}).get("kind") != "weapon"] + [best[1]]


# ------------------------------------------------------------------ encounters / enemies (M2)

def trim_members(members: list[dict], cap: int) -> list[dict]:
    """Remove units from the member with the highest count (ties: the later member) until <= cap."""
    ms = [dict(m) for m in members]
    while sum(m["count"] for m in ms) > cap and sum(m["count"] for m in ms) > 1:
        i = max(range(len(ms)), key=lambda k: (ms[k]["count"], k))
        ms[i]["count"] -= 1
        if ms[i]["count"] == 0:
            ms.pop(i)
    return ms


def defs_for(name: str, base_defs: dict[str, dict], party_size: int) -> dict[str, dict]:
    ps = parts(name)
    touch = [p for p in ps if p in ("comp", "cap1", "cap0", "ehp80", "edmg1", "tmplweap")]
    if not touch:
        return base_defs
    defs = copy.deepcopy(base_defs)
    if "comp" in ps:
        _templates_comp(defs)
    if "tmplweap" in ps:
        _templates_weapon(defs)
    cap = None
    if "cap1" in ps:
        cap = party_size + 1
    if "cap0" in ps:
        cap = party_size
    if cap is not None:
        for d in defs.values():
            if d["kind"] == "encounter":
                d["members"] = trim_members(d["members"], cap)
    for d in defs.values():
        if d["kind"] != "enemy":
            continue
        body = d["body"]
        if "ehp80" in ps and body.get("hp"):
            body["hp"] = max(1, int(math.floor(body["hp"] * 0.8 + 0.5)))
        if "edmg1" in ps:
            for a in body.get("attacks", []):
                if a["damage"] >= 2:
                    a["damage"] -= 1
    return defs


# ------------------------------------------------------------------ engine research continuations

_INSTALLED: str | None = None


def install_engine_variant(name: str) -> None:
    """Register the research 'attack' continuation in THIS process (worker initializer)."""
    global _INSTALLED
    ps = parts(name)
    melee_prop, ctrl_zero = "meleeprop" in ps, "ctrlzero" in ps
    gear_cap = "gearcap1" in ps
    from app.game import combat, effects as fx
    if not hasattr(combat, "_research_orig_attack_cont"):
        combat._research_orig_attack_cont = combat.CONTINUATIONS["attack"]
        fx._research_orig_movement = fx.movement
    if not (melee_prop or ctrl_zero):
        combat.register_check_kind("attack", combat._research_orig_attack_cont)
    else:
        combat.register_check_kind("attack", _make_attack_cont(melee_prop, ctrl_zero))
    # engine.py / views.py call fx.movement through the module object, so patching the attribute is enough
    fx.movement = _movement_gearcap if gear_cap else fx._research_orig_movement
    _INSTALLED = name


def _make_attack_cont(melee_prop: bool, ctrl_zero: bool):
    from pydantic import TypeAdapter

    from app.game.catalog import Attack, Op, WeaponDef
    from app.game.effects import apply_ops, damage_bonus, deal_damage

    def cont(tx, pc, success, faces, total):
        attacker = tx.pt.characters[pc.hero]
        target = tx.pt.characters.get(pc.context["target"])
        if not success or target is None or not target.alive:
            return
        atk = Attack.model_validate(pc.context["attack"])
        rules = tx.ctx.ruleset.combat
        ops = list(atk.on_hit) + [TypeAdapter(Op).validate_python(o) for o in pc.context.get("extra_ops", [])]
        pure_control = ctrl_zero and atk.damage == 0 and bool(ops)
        if not pure_control:
            melee = atk.range == 1
            if melee_prop:
                src = tx.ctx.catalog.defs.get(pc.context.get("origin"))
                if isinstance(src, WeaponDef):
                    melee = src.category == "melee"
            dmg = atk.damage + damage_bonus(tx.ctx, attacker, melee=melee, magic=bool(pc.context.get("magic")))
            if pc.context.get("_crit"):
                dmg = dmg * 2 if rules.crit == "max_roll_double" else dmg + 2
            dmg = max(rules.min_damage_on_hit, dmg)
            deal_damage(tx, target, dmg, attacker.id, pc.context.get("origin", atk.name))
        if ops:
            apply_ops(tx, ops, attacker, target, pc.context.get("origin", atk.name))
    return cont


def _movement_gearcap(ctx, ch):
    from app.game import effects as fx
    if fx.has_control(ch, "root") or fx.has_control(ch, "stun"):
        return 0
    v = ctx.ruleset.eval(ctx.ruleset.derived.movement, fx.effective_stats(ctx, ch))
    pen = sum(g.movement_mod for g in fx._gear(ctx, ch))
    w = fx._weapon(ctx, ch)
    if w is not None:
        pen += w.movement_mod
    v += max(-1, pen) if pen < 0 else pen
    v = max(ctx.ruleset.derived.movement.min, v)
    v += sum(e.movement_mod for e in fx.active_modifiers(ctx, ch))
    return max(0, v)


def describe(name: str) -> dict[str, Any]:
    return {"variant": name or "base", "parts": parts(name) or ["base"]}
