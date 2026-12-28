"""A training fight of the heroes themselves (op ``spar``): real turns, real dice, real damage — and nothing is lost.

* Who fights: one hero with the trainer; two with each other; three — the one who took up the challenge with the next
  hero, then the one who is left with the trainer. The bouts go one after another, the others watch.
* A bout begins with full health and ends when one of the two is down (0 HP) or after ``ROUNDS`` rounds (nobody wins).
  Nobody dies: the one who is down is brought back at once, both stand up with full health, and the marks of the bout
  (statuses, cooldowns, things used up) are gone. It is not a death (no revival is spent, no defeat of the party,
  nobody counts as fallen) and not a victory over an enemy (no loot, no ``defeat`` goal): the campaign learns only from
  the flags.
* ``flag`` is set once when the last bout is over; ``<flag>_pair`` / ``<flag>_win`` / ``<flag>_loss`` / ``<flag>_draw``
  say what there was: a bout of two heroes; the trainer beaten, not beaten, or stopped by time. Only a bout that was
  fought leaves such a mark: a hero struck at all (a miss counts), and two heroes who were parted by time have BOTH
  struck — one who only stood there was not in a fight, while a victory needs no answer. When there was none in the
  whole training, ``<flag>_idle`` is set instead: the campaign ends the scene without praise and without a prize.
* ``weapon`` of the op is the training weapon: for the time of the bout it is in everybody's hand instead of the own one,
  and the bout knows no other blow — no attack ability, no thrown thing, no fist. The own weapon waits in the state and is
  back in the hand when the bout is over, after a load too.
* While the training goes on the story waits (``CLOSED``): nobody talks, picks things up, opens, leaves or changes the
  equipment, neither between two bouts. To move, strike, use an own thing or ability and end the turn is all there is.
* The heroes are rivals only inside their bout: ``rival`` / ``against`` are the one rule of who may be attacked.

State: ``world.spar = {flag, encounter, npc, weapon, at, bouts: [[hero, hero | None]], i, foe, opens, turns, blows,
struck: [hero], down, was, marks}``; ``blows`` and ``struck`` are of the present bout alone. It is gone when the training
is over, so nothing of it reaches the rest of the game."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.game import grid
from app.game.catalog import EncounterDef, OpSetFlag, OpSpar, WeaponDef
from app.game.state import Character, Playthrough, Pos, StatusInst

if TYPE_CHECKING:
    from app.game.engine import Hooks, Tx

ROUNDS = 12
RESULTS = ("pair", "win", "loss", "draw")
IN_THE_RING = "spar_in_progress"      # the refusal of everything the story offers beside the ring
CLOSED = frozenset({"dialogue_start", "interact", "take_item", "travel", "equip", "unequip"})


def state(pt: Playthrough) -> dict[str, Any] | None:
    return pt.world.get("spar")


def fighters(pt: Playthrough) -> list[str]:
    """The heroes of the bout that is going on (none = no training now); the one who was called strikes first."""
    s = state(pt)
    return [h for h in reversed(s["bouts"][s["i"]]) if h] if s else []


def order(pt: Playthrough) -> list[str]:
    """Whose turns there are among the heroes."""
    return fighters(pt) or pt.heroes


def watches(pt: Playthrough, cid: str) -> bool:
    """This hero stands beside the ring now: no turn, and nobody's target."""
    return state(pt) is not None and cid in pt.heroes and cid not in fighters(pt)


def rivals(pt: Playthrough) -> bool:
    return len(fighters(pt)) == 2


def rival(pt: Playthrough, a: Character, b: Character) -> bool:
    """The two heroes fight each other in this very bout."""
    two = fighters(pt)
    return a.id != b.id and a.id in two and b.id in two


def against(pt: Playthrough, a: Character, b: Character) -> bool:
    """Whether the two are not of one side: by their kind, or as the rivals of one bout."""
    return a.side != b.side or rival(pt, a, b)


def closed(pt: Playthrough) -> str | None:
    """Why the yard around the ring offers nothing now (None: no training goes on)."""
    return IN_THE_RING if state(pt) is not None else None


def armed(pt: Playthrough, cid: str) -> bool:
    """This hero fights with the training weapon now, and with nothing else."""
    s = state(pt)
    return bool(s and s.get("weapon") and cid in s.get("was", {}))


def misfit(defs: dict[str, Any], op: OpSpar, party: int) -> str | None:
    """Why this training cannot be held by a party of ``party``: the ring has room for one trainer, and what is to be
    fought with must be a weapon. The same words for the validator and for the refusal of the op."""
    enc = defs.get(op.encounter)
    if not isinstance(enc, EncounterDef):
        return f"unknown_encounter:{op.encounter}"
    if sum(m.count for m in enc.members_for(party)) != 1:
        return f"spar_one_foe:{op.encounter}"
    if op.weapon is not None and not isinstance(defs.get(op.weapon), WeaponDef):
        return f"unknown_weapon:{op.weapon}"
    return None


# ------------------------------------------------------------------ the bout

def _op_spar(tx: "Tx", op: OpSpar, source: Character | None, primary: Character | None, origin: str) -> None:
    from app.game.world_ops import living_heroes
    heroes = living_heroes(tx, tx.pt.scene)
    if (state(tx.pt) is not None or tx.pt.combat or not heroes or tx.pt.flags.get(op.flag)
            or misfit(tx.ctx.catalog.defs, op, tx.pt.party_size())):
        tx.log("world_refused", "gm", origin=origin, reason="spar")
        return
    first = source if source in heroes else heroes[0]
    line = [first.id, *(h.id for h in heroes if h is not first)]
    pairs = [line[i:i + 2] for i in range(0, len(line), 2)]
    npc = tx.pt.characters.get(f"{tx.pt.scene}.{op.npc}") if op.npc else None
    at = (npc.pos.cell() if npc is not None and tx.in_scene(npc) else None) or first.pos.cell()
    tx.pt.world["spar"] = {"flag": op.flag, "encounter": op.encounter, "npc": op.npc, "at": list(at) if at else None,
                           "weapon": op.weapon,
                           "bouts": [p if len(p) == 2 else [p[0], None] for p in pairs], "i": 0, "foe": None}
    _begin(tx)


def _begin(tx: "Tx") -> None:
    s = state(tx.pt)
    assert s is not None
    a, b = s["bouts"][s["i"]]
    at = tuple(s["at"]) if s["at"] else None
    if b is None and s["npc"]:                       # the trainer himself steps into the ring
        tx.set_npc_state(None, s["npc"], "gone", None)
    _into_the_ring(tx, [h for h in (a, b) if h], at)
    s["foe"] = None
    if b is None:
        enc = tx.defn(s["encounter"])
        assert isinstance(enc, EncounterDef)
        s["foe"] = tx.spawn_encounter(enc, _two_steps_from(tx, a, at) or at or tx.pt.characters[a].pos.cell(), "spar")[0]
        tx.pt.characters[s["foe"]].engaged = True    # nobody «spots» the one they have just shaken hands with
    s["was"] = {}
    for h in fighters(tx.pt):
        ch = tx.pt.characters[h]
        s["was"][h] = {"buff": ch.temp_buff.model_dump(mode="json") if ch.temp_buff else None,
                       "debuffs": {k: v.model_dump(mode="json") for k, v in ch.debuffs.items()},
                       "cooldowns": dict(ch.cooldowns), "immunity": ch.control_immunity, "used": []}
        if s.get("weapon"):
            s["was"][h]["weapon"] = ch.equipped.get("weapon")
            ch.equipped["weapon"] = s["weapon"]
        ch.temp_buff, ch.debuffs, ch.cooldowns, ch.control_immunity = None, {}, {}, 0
        ch.hp = ch.max_hp
    s.update(opens=True, turns=0, blows=0, struck=[], down=None)
    tx.log("spar_started", "all", heroes=[a, b] if b else [a], foe=s["foe"], bout=s["i"] + 1, bouts=len(s["bouts"]),
           who_names=_names(tx.pt, a, b, s["foe"]))
    _stop_the_turn(tx)


def _names(pt: Playthrough, *ids: str | None) -> dict[str, str]:
    """The trainer leaves the table with the bout: the journal keeps the names itself."""
    return {i: pt.characters[i].name for i in ids if i in pt.characters}


def _stop_the_turn(tx: "Tx") -> None:
    if tx.pt.turn.active is not None:
        tx.pt.turn.movement_left = 0
        tx.end_turn_requested = True


def _into_the_ring(tx: "Tx", heroes: list[str], at: tuple[int, int] | None) -> None:
    """The fighters stand by the trainer, two steps from each other; without a free place each one stays put."""
    if at is None:
        return
    stands: list[tuple[int, int]] = []
    for h in heroes:
        ch = tx.pt.characters[h]
        sp, here = tx.space(ch.id), ch.pos.cell()
        if sp is None or here is None:
            return
        way = grid.distances_to(sp, stands)          # two steps on foot: nobody stands between them
        fits = [c for c in ([here] if tx.distance(here, at) <= 3 else []) + grid.free_cells_near(sp, at, 24)
                if not stands or way.get(c) == 2]
        if fits and fits[0] != here:
            ch.pos = Pos(scene=ch.pos.scene, x=fits[0][0], y=fits[0][1])
            tx.explore_around(ch)
        stands.append(fits[0] if fits else here)


def _two_steps_from(tx: "Tx", hero: str, at: tuple[int, int] | None) -> tuple[int, int] | None:
    """Where the trainer begins: like two heroes, he and his pupil have a step to make before the first blow."""
    sp, here = tx.space(hero), tx.pt.characters[hero].pos.cell()
    if sp is None or here is None or at is None:
        return None
    way = grid.distances_to(sp, [here])
    return next((c for c in grid.free_cells_near(sp, at, 24) if way.get(c) == 2), None)


def opening(pt: Playthrough) -> bool:
    """A bout has just begun: its own order starts from the top (asked once)."""
    s = state(pt)
    return bool(s and s.pop("opens", False))


def counted(pt: Playthrough) -> None:
    """One more turn of the bout has begun."""
    s = state(pt)
    if s is not None:
        s["turns"] += 1


def struck(pt: Playthrough, ch: Character) -> None:
    """A hero in the ring strikes at the other one (whether it hits or not)."""
    s = state(pt)
    if s is not None and ch.id in fighters(pt):
        s["blows"] = s.get("blows", 0) + 1
        who = s.get("struck")                            # None: a bout begun by an earlier build does not know them
        if who is not None and ch.id not in who:
            who.append(ch.id)


def _fought(s: dict[str, Any]) -> bool:
    """Whether the bout that is over was a fight. A bout begun by an earlier build is judged by what it had counted."""
    a, b = s["bouts"][s["i"]]
    if s.get("blows", 1) == 0:
        return False
    return b is None or s["down"] is not None or "struck" not in s or {a, b} <= set(s["struck"])


def used_up(pt: Playthrough, ch: Character, item: str) -> None:
    """A thing spent in the ring is given back when the bout is over."""
    s = state(pt)
    if s is not None and ch.id in s["was"]:
        s["was"][ch.id]["used"].append(item)


def falls(tx: "Tx", ch: Character, source: str | None) -> bool:
    """A fighter has no strength left: in the ring this is the end of the bout, not a death."""
    s = state(tx.pt)
    if s is None or (ch.id != s["foe"] and ch.id not in fighters(tx.pt)):
        return False
    if s["down"] is None:
        s["down"] = ch.id
        tx.log("spar_down", "all", who=ch.id, by=source, who_names=_names(tx.pt, ch.id, source))
    return True


def over(pt: Playthrough) -> bool:
    s = state(pt)
    return s is not None and (s["down"] is not None or s["turns"] > 2 * ROUNDS)


def settle(tx: "Tx") -> bool:
    """When the bout is over: everybody is whole again, the next pair steps in, or the training ends."""
    s = state(tx.pt)
    if s is None or not over(tx.pt):
        return False
    a, b = s["bouts"][s["i"]]
    down = s["down"]
    won = next(x for x in (a, b or s["foe"]) if x != down) if down else None
    fought = _fought(s)
    tx.log("spar_over", "all", winner=won, loser=down, heroes=[h for h in (a, b) if h], foe=s["foe"],
           who_names=_names(tx.pt, a, b, s["foe"]), **({} if fought else {"idle": True}))
    for h, was in s["was"].items():
        ch = tx.pt.characters[h]
        ch.hp = ch.max_hp
        ch.temp_buff = StatusInst(**was["buff"]) if was["buff"] else None
        ch.debuffs = {k: StatusInst(**v) for k, v in was["debuffs"].items()}
        ch.cooldowns, ch.control_immunity = dict(was["cooldowns"]), was["immunity"]
        ch.inventory.extend(was["used"])
        if "weapon" in was:
            ch.equipped["weapon"] = was["weapon"]
    if s["foe"] is not None:
        tx.pt.characters.pop(s["foe"])
        tx.pt.enemy_order = [e for e in tx.pt.enemy_order if e != s["foe"]]
        if s["npc"]:
            tx.set_npc_state(None, s["npc"], "active", None)
    result = "pair" if b else "draw" if won is None else "win" if won == a else "loss"
    s["marks"] = sorted({*s.get("marks", []), *([result] if fought else [])})
    s["i"] += 1
    if s["i"] < len(s["bouts"]):
        _begin(tx)
        return True
    tx.pt.world.pop("spar")
    _stop_the_turn(tx)
    from app.game.world_ops import safe_apply
    first = tx.pt.characters[s["bouts"][0][0]]
    safe_apply(tx, [OpSetFlag(op="set_flag", flag=f) for f in (*(f"{s['flag']}_{m}" for m in s["marks"] or ["idle"]), s["flag"])],
               first, first, "spar")
    return True


def view(pt: Playthrough) -> dict[str, Any] | None:
    s = state(pt)
    if s is None:
        return None
    return {"fighters": fighters(pt), "foe": s["foe"], "bout": s["i"] + 1, "bouts": len(s["bouts"])}


def install(hooks: "Hooks") -> None:
    hooks.op_handlers["spar"] = _op_spar
