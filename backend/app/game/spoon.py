"""Scene-specific rules for the Seventh Spoon. No data in old saves is reinterpreted."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.game.engine import Tx
    from app.game.state import Character

CAMPAIGN = "witches_spoon"


def scene_icon(flags: dict[str, bool], ref: str, original: str | None) -> str | None:
    # Only for contacts already visible in this viewer's scene. No concealed flags in the DTO.
    if ref == "sp.npc.c1.fed" and flags.get("downbarrel"):
        return "sp.art.pawn-fed"
    states = {
        "sp.npc.c3.box": ("spent", "opened"),
        "sp.npc.c8.gate": ("wheel", "turning"),
        "sp.npc.c8.knot": ("free", "loose"),
        "sp.npc.c5.watch": ("passed", "straw"),
        "sp.npc.c2.cat": ("night", "spoon"),
        "sp.npc.c6.guard": ("access", "steps"),
    }
    if ref == "sp.npc.c8.pool" and not flags.get("boat"):
        return "sp.art.brook"
    if ref in states:
        flag, art = states[ref]
        if flags.get(flag):
            return "sp.art." + art
    return original


def at_well(tx: Tx, hero: Character) -> bool:
    well = next((c for c in tx.pt.characters.values() if c.ref == "sp.npc.c7.well"), None)
    return bool(well and tx.in_scene(well) and tx.in_scene(hero)
                and tx.distance(well.pos.cell(), hero.pos.cell()) <= 1)


def actor_flag(tx: Tx, hero: Character | None, name: str) -> bool:
    if hero is None:
        return False
    if name == "sp_canrevive":
        return at_well(tx, hero) and any(
            not h.alive and h.revive_left > 0 and at_well(tx, h)
            and tx.distance(hero.pos.cell(), h.pos.cell()) <= 1 for h in tx.pt.hero_chars()
        )
    injured = tx.pt.world.get("spoon", {}).get("injured")
    if name == "sp_injured":
        return injured == hero.id
    if name == "sp_ally":
        victim = tx.pt.characters.get(injured)
        return bool(victim and victim.alive and injured != hero.id and tx.in_scene(victim))
    return False


def record_flag(tx: Tx, hero: Character | None, flag: str) -> None:
    if flag == "sp_rollcall" and tx.pt.scene == "dawn":
        # The party can lose a companion after the well. Count only those still missing.
        tx.pt.flags["sp_missing"] = any(not h.alive for h in tx.pt.hero_chars())
    if flag == "fallen" and hero:
        tx.pt.world.setdefault("spoon", {})["injured"] = hero.id
    if flag == "stick":
        tx.pt.turn.acted = True
    if flag == "pulled" and hero:
        tx.pt.world.setdefault("spoon", {})["puller"] = hero.id
