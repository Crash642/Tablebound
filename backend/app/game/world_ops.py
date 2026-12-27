"""Shared helpers of the WORLD systems (events / triggers / narrative / quests / dialogue / challenges).

Everything here works on the engine transaction ``Tx`` and the core op machinery
(``effects.apply_ops``); nothing bypasses the reducer.

* ``preflight(tx, ops, ...)`` — checks that a list of prepared ops can run *here and now*
  (supported targets, pinned definitions, a receiving hero for items, the items every ``remove_item`` takes
  (F03: all of them, together — otherwise the WHOLE list is skipped), a known area, enough
  legal free cells for a spawn within the world-spawn limit). A world system never lets a
  prepared effect reject the player's command half-way: it refuses the whole effect with a
  GM-only log entry instead (``safe_apply``).
* ``condition_ok`` / ``authorize_hero`` / ``require_turn`` / ``require_gm`` — thin wrappers of the
  engine's authority helpers so every WORLD module uses the exact same rules.
* ``wstate(tx, key)`` — the WORLD sub-dictionary in ``Playthrough.world`` (JSON-only values).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.game import effects as fx
from app.game import grid
from app.game.catalog import (
    Condition, EffectDef, EncounterDef, EnemyDef, GroupDef, NpcDef, OpApplyEffect, OpDamage, OpEndTurn, OpGiveItem,
    OpHeal, OpNpcState, OpRemoveEffect, OpRemoveItem, OpRevealArea, OpSpar, OpSpawnEncounter, OpStartQuest, OpTalk, QuestDef,
)
from app.game.sparring import misfit
from app.game.state import Character, EngineReject

if TYPE_CHECKING:
    from app.game.engine import Tx

ITEM_KINDS = ("item", "consumable", "weapon", "gear", "tool")


def _givable(d) -> bool:
    """What a hero can carry: an item, or a portable world object (a key, a story object) — the same rule as
    taking one from the map and as the validator's pick-ups."""
    return d.kind in ITEM_KINDS or bool(getattr(d, "portable", False))
SUPPORTED_TARGETS = ("self", "ally", "enemy", "any_character", "party")


# ------------------------------------------------------------------ state

def wstate(tx: "Tx", key: str) -> dict[str, Any]:
    return tx.pt.world.setdefault(key, {})


# ------------------------------------------------------------------ authority (engine rules, one place)

def condition_ok(tx: "Tx", cond: Condition, hero: Character | None) -> bool:
    from app.game.engine import _condition_ok
    return _condition_ok(tx, cond, hero)


def authorize_hero(tx: "Tx", hero_id: str) -> Character:
    from app.game.engine import _authorize_hero
    return _authorize_hero(tx, hero_id)


def require_turn(tx: "Tx", hero_id: str) -> Character:
    from app.game.engine import _require_turn
    return _require_turn(tx, hero_id)


def require_gm(tx: "Tx") -> None:
    from app.game.engine import _require_gm
    _require_gm(tx)


def is_gm(tx: "Tx") -> bool:
    a = tx.ctx.actor
    return a.role == "system" or (a.role == "gm" and tx.pt.mode in ("gm", "test"))


def require_host_or_gm(tx: "Tx") -> None:
    """Table-level decisions (skip a disconnected player's wait, close a vote): host, GM, system, or the solo player."""
    a = tx.ctx.actor
    if a.role in ("system", "host"):
        return
    if a.role == "gm" and tx.pt.mode in ("gm", "test"):
        return
    if a.role == "player" and tx.pt.mode == "solo":
        return
    raise EngineReject("forbidden", "only the host or the game master can do this")


def living_heroes(tx: "Tx", scene: str | None = None) -> list[Character]:
    return [h for h in tx.pt.hero_chars() if h.alive and (scene is None or h.pos.scene == scene)]


def in_rects(cell: tuple[int, int] | None, rects: list[Any]) -> bool:
    if cell is None:
        return False
    return any(r.x <= cell[0] < r.x + r.w and r.y <= cell[1] < r.y + r.h for r in rects)


# ------------------------------------------------------------------ spawn limits

def spawn_cap(tx: "Tx") -> int:
    """How many characters the WORLD systems may add to the current scene in total (capacity rule)."""
    m = tx.map()
    if m.grid is None:
        return tx.ctx.ruleset.capacity.no_grid_manual_cap
    return max(2, int(m.free_cells() // tx.ctx.ruleset.capacity.cells_per_enemy))


def spawned_alive(tx: "Tx") -> int:
    """Characters the WORLD systems added to the current scene that still hold a place there. The limit is about
    room (cells per enemy): a fallen one frees its cell, so a story fight after a won one is not refused — the
    answer that starts it would otherwise tell of a fight that never comes and block the way for good."""
    here = tx.pt.scene or ""
    alive = sum(1 for c in tx.pt.characters.values() if c.side != "hero" and c.alive and c.pos.scene == here
                and (c.placement or "").startswith("spawn"))
    return min(int(wstate(tx, "spawns").get(here, 0)), alive)


def spawn_anchor(tx: "Tx", preferred: tuple[int, int] | None, fallback: Character | None) -> tuple[int, int] | None:
    """Author-prepared anchor first (trigger area / object), then a map spawn point, then the hero's cell."""
    if preferred is not None:
        return preferred
    m = tx.map()
    for p in m.points:
        if p.kind == "spawn" and p.cell is not None:
            return (p.cell.x, p.cell.y)
    return fallback.pos.cell() if fallback is not None else None


# ------------------------------------------------------------------ preflight + safe apply

def preflight(tx: "Tx", ops: list[Any], source: Character | None, primary: Character | None,
              cell: tuple[int, int] | None) -> str | None:
    """Return a refusal reason if the ops cannot run now; None when every op is executable."""
    cat = tx.ctx.catalog.defs
    spawned = 0
    # F03: the removals of the whole list are checked together (owner, quantity); a shortfall refuses everything
    for op in ops:
        if isinstance(op, OpRemoveItem):
            d = cat.get(op.item)
            if d is None or not _givable(d):
                return f"unknown_item:{op.item}"
    _, missing = fx.plan_removals(tx, ops, source)
    if missing is not None:
        return missing
    for op in ops:
        if isinstance(op, (OpDamage, OpHeal, OpApplyEffect, OpRemoveEffect)):
            if op.target not in SUPPORTED_TARGETS:
                return f"unsupported_target:{op.target}"
            if isinstance(op, OpApplyEffect) and not isinstance(cat.get(op.effect), EffectDef):
                return f"unknown_effect:{op.effect}"
        elif isinstance(op, OpGiveItem):
            receiver = source if source is not None and source.side == "hero" else tx.active_hero()
            if receiver is None:
                return "no_receiving_hero"
            if op.item is not None:
                d = cat.get(op.item)
                if d is None or not _givable(d):
                    return f"unknown_item:{op.item}"
            elif op.group is not None:
                g = cat.get(op.group)
                if not isinstance(g, GroupDef):
                    return f"unknown_group:{op.group}"
                members = [x for x in tx.ctx.catalog.group_members(op.group) if x in cat and _givable(cat[x])]
                if not members or len(members) != len(tx.ctx.catalog.group_members(op.group)):
                    return f"group_not_items:{op.group}"
            else:
                return "give_item_without_item"
        elif isinstance(op, OpSpawnEncounter):
            enc = cat.get(op.encounter)
            if not isinstance(enc, EncounterDef):
                return f"unknown_encounter:{op.encounter}"
            for mem in enc.members:
                if not isinstance(cat.get(mem.ref), (EnemyDef, NpcDef)):
                    return f"bad_member:{mem.ref}"
            total = sum(mem.count for mem in enc.members_for(tx.pt.party_size()))
            already = spawned_alive(tx)
            if already + spawned + total > spawn_cap(tx):
                return "spawn_limit"
            sp = tx.space(None)
            if sp is not None:
                near = cell or (source.pos.cell() if source else None)
                if near is None:
                    return "no_spawn_cell"
                if len(grid.free_cells_near(sp, near, total)) < total:
                    return "no_space"
            spawned += total
        elif isinstance(op, OpStartQuest):
            if not isinstance(cat.get(op.quest), QuestDef):
                return f"unknown_quest:{op.quest}"
        elif isinstance(op, OpRevealArea):
            if not any(r.id == op.area for r in tx.map().regions):
                return f"unknown_area:{op.area}"
        elif isinstance(op, OpNpcState):
            if not tx.npc_scenes(op.scene, op.npc):
                return f"unknown_npc:{op.npc}"
        elif isinstance(op, OpSpar):
            enc = cat.get(op.encounter)
            if not isinstance(enc, EncounterDef) or not isinstance(cat.get(enc.members[0].ref), (EnemyDef, NpcDef)):
                return f"unknown_encounter:{op.encounter}"
            if (why := misfit(cat, op, tx.pt.party_size())) is not None:
                return why
            if op.npc is not None and (tx.pt.scene is None or not tx.is_npc_placement(tx.pt.scene, op.npc)):
                return f"unknown_npc:{op.npc}"
        elif isinstance(op, OpTalk):
            if tx.pt.scene is None or not tx.is_npc_placement(tx.pt.scene, op.npc):
                return f"unknown_npc:{op.npc}"
    return None


def safe_apply(tx: "Tx", ops: list[Any], source: Character | None, primary: Character | None, origin: str,
               cell: tuple[int, int] | None = None, *, allow_end_turn: bool = True, say: str | None = None,
               said: int | None = None) -> bool:
    """Preflight then run through the core op machinery. A refusal is logged (GM) and changes nothing."""
    run = [op for op in ops if allow_end_turn or not isinstance(op, OpEndTurn)]
    reason = preflight(tx, run, source, primary, cell)
    if reason is not None:
        tx.log("world_refused", "gm", origin=origin, reason=reason)
        return False
    reserve_spawns(tx, run)
    fx.apply_ops(tx, run, source, primary, origin, cell, say=say, said=said)
    return True


def reserve_spawns(tx: "Tx", ops: list[Any]) -> None:
    """Count the characters a preflighted op list will spawn against the scene's world-spawn limit."""
    spawned = sum(sum(m.count for m in tx.ctx.catalog.defs[op.encounter].members_for(tx.pt.party_size()))  # type: ignore[union-attr]
                  for op in ops if isinstance(op, OpSpawnEncounter))
    if spawned:
        sp = wstate(tx, "spawns")
        sp[tx.pt.scene or ""] = int(sp.get(tx.pt.scene or "", 0)) + spawned
