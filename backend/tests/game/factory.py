"""Tiny hand-built campaign versions for engine unit tests (no corpus, no DB)."""

from __future__ import annotations

import copy
from typing import Any

from app.game.dice import RngSource, ScriptedRng
from app.game.engine import Actor, EngineContext, Outcome, apply, build_context, new_playthrough
from app.game.rules import BUILTIN, Ruleset
from app.game.state import Playthrough
from app.game.world import CampaignVersion

STATS_OK = {"strength": 2, "dexterity": 2, "intellect": 2, "endurance": 2, "perception": 1, "luck": 1}

# 10 x 6, wall column at x=6 except a doorway at y=2
MASK = [
    "..........",
    "......#...",
    "..........",
    "......#...",
    "......#...",
    "......#...",
]


def eff(id_, canonical, polarity, mode, potency, duration, **kw) -> dict[str, Any]:
    return {"id": id_, "kind": "effect", "name": id_,
            "effect": {"canonical": canonical, "polarity": polarity, "mode": mode, "potency": potency,
                       "duration_turns": duration, **kw}}


def enemy(id_, profile, weights, stats=None, hp=6, attacks=None, abilities=None) -> dict[str, Any]:
    return {"id": id_, "kind": "enemy", "name": id_, "subtype": "goblin", "role": "minion",
            "body": {"stats": stats or {"strength": 1, "dexterity": 1, "endurance": 0}, "hp": hp,
                     "attacks": attacks if attacks is not None else
                     [{"name": "stab", "stat": "strength", "range": 1, "damage": 2}],
                     "abilities": abilities or []},
            "behaviour": {"profile": profile, "weights": weights}}


def base_defs() -> dict[str, dict[str, Any]]:
    defs = [
        {"id": "cls.fighter", "kind": "class", "name": "Fighter", "stat_mods": {"strength": 1},
         "abilities": ["ab.rally", "ab.tough"], "starting_items": ["wpn.sword"]},
        {"id": "cls.rogue", "kind": "class", "name": "Rogue", "stat_mods": {"dexterity": 1},
         "weapon_categories": ["melee", "ranged"], "abilities": ["ab.bash"]},
        {"id": "wpn.sword", "kind": "weapon", "name": "Sword", "category": "melee",
         "attack": {"name": "sword", "stat": "strength", "range": 1, "damage": 3}},
        {"id": "wpn.staff", "kind": "weapon", "name": "Staff", "category": "magic",
         "attack": {"name": "staff", "stat": "intellect", "range": 3, "damage": 2}},
        {"id": "gear.shield", "kind": "gear", "name": "Shield", "slot": "shield", "defense": 1},
        {"id": "gear.amulet", "kind": "gear", "name": "Amulet", "slot": "accessory", "resist": ["poison"]},
        {"id": "pot.heal", "kind": "consumable", "name": "Healing potion", "ops": [{"op": "heal", "amount": 4}]},
        {"id": "pot.might", "kind": "consumable", "name": "Might draught",
         "ops": [{"op": "apply_effect", "effect": "fx.might", "target": "self"}]},
        {"id": "pot.swift", "kind": "consumable", "name": "Swift tonic",
         "ops": [{"op": "apply_effect", "effect": "fx.swift", "target": "self"}]},
        {"id": "pot.risky", "kind": "consumable", "name": "Risky brew", "ops": [{"op": "heal", "amount": 6}],
         "risk": [{"op": "damage", "amount": 3, "target": "self"}],
         "risk_check": {"stat": "endurance", "difficulty": "normal"}},
        {"id": "bomb.fire", "kind": "consumable", "name": "Fire flask", "target": "enemy", "range": 3, "ops": [],
         "attack": {"name": "flask", "stat": "dexterity", "range": 3, "damage": 2}},
        {"id": "key.iron", "kind": "item", "name": "Iron key"},
        {"id": "tool.picks", "kind": "tool", "name": "Lockpicks", "bonus": 2},
        {"id": "grp.key", "kind": "group", "name": "Iron keys", "purpose": "open", "members": ["key.iron"]},
        {"id": "grp.picks", "kind": "group", "name": "Picks", "purpose": "tool", "members": ["tool.picks"]},
        eff("fx.might", "might", "buff", "modifier", 3, 3, stat_mods={"strength": 2}),
        eff("fx.swift", "swift", "buff", "modifier", 1, 2, movement_mod=1),
        eff("fx.regen", "regen", "buff", "periodic", 1, 2, heal=1),
        eff("fx.poison", "poison", "debuff", "periodic", 2, 3, damage=1),
        eff("fx.poison_weak_long", "poison", "debuff", "periodic", 1, 6, damage=1),
        eff("fx.poison_equal_long", "poison", "debuff", "periodic", 2, 5, damage=1),
        eff("fx.poison_strong", "poison", "debuff", "periodic", 4, 1, damage=2),
        eff("fx.toxin", "toxin", "debuff", "periodic", 1, 2, damage=1),
        eff("fx.slow", "slow", "debuff", "modifier", 1, 2, movement_mod=-2),
        eff("fx.stun", "stun", "debuff", "control", 2, 3, control="stun", exit_check="normal"),
        eff("fx.stun_long", "stun", "debuff", "control", 3, 9, control="stun", exit_check="heroic"),
        eff("fx.root", "root", "debuff", "control", 1, 2, control="root"),
        eff("fx.tough", "tough", "neutral", "modifier", 0, 1, defense_mod=1),
        {"id": "ab.rally", "kind": "ability", "name": "Rally", "target": "self", "range": 0,
         "ops": [{"op": "apply_effect", "effect": "fx.regen", "target": "self"}], "cooldown_turns": 2},
        {"id": "ab.tough", "kind": "ability", "name": "Tough", "target": "self", "range": 0, "passive": True,
         "ops": [{"op": "apply_effect", "effect": "fx.tough", "target": "self"}]},
        {"id": "ab.bash", "kind": "ability", "name": "Shield bash", "target": "enemy", "range": 1,
         "attack": {"name": "bash", "stat": "strength", "range": 1, "damage": 1},
         "ops": [{"op": "apply_effect", "effect": "fx.stun", "target": "enemy"}]},
        {"id": "obj.chest", "kind": "world_object", "name": "Chest", "subtype": "container",
         "states": ["closed", "open"], "initial_state": "closed",
         "interactions": [{"action": "open", "from_states": ["closed"], "to_state": "open"}]},
        {"id": "obj.door", "kind": "world_object", "name": "Door", "subtype": "door",
         "states": ["locked", "closed", "open"], "initial_state": "locked",
         "blocks_movement": {"locked": True, "closed": True, "open": False},
         "interactions": [
             {"action": "unlock", "from_states": ["locked"], "to_state": "closed", "open_group": "grp.key"},
             {"action": "open", "from_states": ["closed"], "to_state": "open"},
             {"action": "pick_lock", "from_states": ["locked"], "to_state": "open",
              "check": {"stat": "dexterity", "difficulty": "normal", "tool_group": "grp.picks"}},
             {"action": "force", "from_states": ["locked", "closed"], "to_state": "open",
              "check": {"stat": "strength", "difficulty": "hard"}},
         ]},
        {"id": "obj.trap", "kind": "world_object", "name": "Spike trap", "subtype": "trap",
         "states": ["armed", "triggered", "disarmed"], "initial_state": "armed",
         "trap": [{"op": "damage", "amount": 2, "target": "enemy"}],
         "trap_detect": {"stat": "perception", "difficulty": "heroic"},
         "interactions": [{"action": "disarm", "from_states": ["armed"], "to_state": "disarmed",
                           "check": {"stat": "dexterity", "difficulty": "normal"}}]},
        {"id": "obj.altar", "kind": "world_object", "name": "Altar", "subtype": "story_object",
         "interactions": [{"action": "use", "ops": [{"op": "set_flag", "flag": "revive_ready"}]}]},
        enemy("en.goblin", "aggressive", {"attack": 6, "advance": 3, "hold": 1}),
        enemy("en.coward", "cautious", {"retreat": 6, "hold": 3, "attack": 1}),
        enemy("en.guard", "defensive", {"hold": 6, "attack": 3}),
        enemy("en.brute", "aggressive", {"attack": 1}, stats={"strength": 3, "dexterity": 0}, hp=30,
              attacks=[{"name": "smash", "stat": "strength", "range": 1, "damage": 6}]),
        enemy("en.stunner", "aggressive", {"attack": 1}, hp=30,
              attacks=[{"name": "daze", "stat": "strength", "range": 1, "damage": 0,
                        "on_hit": [{"op": "apply_effect", "effect": "fx.stun", "target": "enemy"}]}]),
        enemy("en.statue", "defensive", {"hold": 0}, attacks=[]),
        {"id": "enc.pack", "kind": "encounter", "name": "Goblin pack",
         "members": [{"ref": "en.goblin", "count": 2}]},
    ]
    return {d["id"]: d for d in defs}


def make_version(placements: list[dict[str, Any]] | None = None, *, defs: dict[str, dict] | None = None,
                 extra_defs: list[dict[str, Any]] | None = None, party: dict[str, Any] | None = None,
                 mask: list[str] | None = None, entry=(1, 2), scenes: list[dict[str, Any]] | None = None,
                 maps: dict[str, dict] | None = None, transitions: list[dict] | None = None,
                 regions: list[dict] | None = None) -> CampaignVersion:
    d = copy.deepcopy(defs or base_defs())
    for x in extra_defs or []:
        d[x["id"]] = x
    m = mask or MASK
    map0 = {"id": "map.hall", "name": "Hall", "grid": {"cols": len(m[0]), "rows": len(m), "cell_px": 64},
            "blocked": m, "points": [{"id": "in", "kind": "entry", "cell": {"x": entry[0], "y": entry[1]}},
                                     {"id": "out", "kind": "exit", "cell": {"x": len(m[0]) - 1, "y": 2}}],
            "regions": regions or []}
    all_maps = {"map.hall@1": map0, **(maps or {})}
    sc = scenes or [{"id": "s1", "map_id": "map.hall", "map_version": 1, "name": "Hall",
                     "placements": placements or []}]
    camp = {"id": "camp.test", "name": "Test", "scenes": sc, "start_scene": sc[0]["id"],
            "party": {"min_heroes": 1, "max_heroes": 4, **(party or {})}, "transitions": transitions or []}
    return CampaignVersion.model_validate({
        "campaign_id": "camp.test", "version": 1, "campaign": camp, "maps": all_maps, "defs": d,
        "ruleset": "candidate-1", "ruleset_version": 1, "seed": 1, "content_hash": "x"})


def hero(id_, cls="cls.fighter", **kw) -> dict[str, Any]:
    return {"id": id_, "name": id_.title(), "class_id": cls, "base_stats": dict(STATS_OK), **kw}


SYSTEM = Actor("system")


def make_ctx(version: CampaignVersion, rng: RngSource | None = None, actor: Actor = SYSTEM,
             ruleset: Ruleset | None = BUILTIN) -> EngineContext:
    """Unit tests pin the built-in ruleset so research tuning of candidate-1 never breaks them."""
    return build_context(version, actor, rng=rng or ScriptedRng(), ruleset=ruleset)


def start_game(version: CampaignVersion | None = None, heroes: list[dict] | None = None, *, mode="solo",
               dice_mode="digital", death_mode="permadeath", seed=7, rng: RngSource | None = None,
               actor: Actor = SYSTEM, ruleset: Ruleset | None = BUILTIN) -> tuple[Playthrough, EngineContext]:
    version = version or make_version()
    ctx = make_ctx(version, rng, actor, ruleset)
    pt = new_playthrough(ctx, "pt1", mode, seed=seed)
    out = apply(pt, {"type": "start", "heroes": heroes or [hero("ann")], "dice_mode": dice_mode,
                     "death_mode": death_mode}, ctx)
    assert out.ok, out.rejection
    return out.state, ctx


def ok(pt: Playthrough, ctx: EngineContext, cmd: dict[str, Any]) -> tuple[Playthrough, Outcome]:
    out = apply(pt, cmd, ctx)
    assert out.ok, (cmd, out.rejection)
    return out.state, out


def rejected(pt: Playthrough, ctx: EngineContext, cmd: dict[str, Any], code: str | None = None) -> Outcome:
    out = apply(pt, cmd, ctx)
    assert not out.ok, f"expected rejection for {cmd}"
    assert out.state is pt
    if code is not None:
        assert out.rejection.code == code, out.rejection
    return out


def kinds(out: Outcome) -> list[str]:
    return [e.kind for e in out.logs]


def tx_of(pt: Playthrough, ctx: EngineContext):
    """A working transaction for direct unit tests of effects (state copy is returned via tx.pt)."""
    from app.game.engine import Tx
    return Tx(pt.model_copy(deep=True), ctx)


def as_actor(ctx: EngineContext, actor: Actor) -> EngineContext:
    return ctx.as_actor(actor)
