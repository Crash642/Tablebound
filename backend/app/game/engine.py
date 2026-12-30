"""Rules-v2 pure command reducer (ADR-0012).

    outcome = apply(pt, cmd, ctx)

* ``pt`` — the current ``Playthrough`` (never mutated; the reducer works on a deep copy).
* ``cmd`` — a typed command (or a dict parsed by ``parse_command``).
* ``ctx`` — ``EngineContext``: resolved ``CampaignVersion``, ``Catalog`` built from its
  pinned defs, ``Ruleset``, the acting ``Actor`` (role + controlled heroes, set by the
  server from the authenticated principal, never from the payload), an injectable
  ``RngSource`` and ``Hooks`` (extension points for the WORLD modules).
* ``Outcome`` — new state + typed log entries (audience ``all`` / ``gm`` / ``hero:<id>``)
  or a ``Rejection`` (code, message) with the ORIGINAL state unchanged.

No I/O. Revisions and the idempotency log (command_id) live in the storage service;
duplicate physical rolls are refused here because the pending check id is consumed.

Extension points for WORLD (events.py, quests.py, dialogue.py, narrative.py, triggers.py):
  hooks.on(event, fn(tx, **data))            events: turn_started, turn_ended, round_started,
                                             character_died, item_gained, object_interacted,
                                             flag_set, quest_started, narrate, scene_entered,
                                             combat_started, combat_ended, moved_step
  hooks.move_step.append(fn(tx, ch, cell) -> StepSignal | None)   stop movement / end turn on a cell
  hooks.op_handlers[op_name] = fn(tx, op, source, primary, origin) override a core op (e.g. start_quest)
  hooks.register_command(Model, handler, allowed_in_pause=False)  new command types (e.g. dialogue_choose)
  hooks.pause_resolvers[kind] = fn(tx, pause)                     what happens when a pause is acknowledged
  combat.register_check_kind(kind, continuation)                  new pending-check kinds
"""

from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Annotated, Any, Callable, Iterable, Literal, Union

from pydantic import Field, TypeAdapter, ValidationError

from app.game import combat as combat_mod
from app.game import effects as fx
from app.game import enemy_ai
from app.game import grid
from app.game import sparring
from app.game import visibility
from app.game.catalog import (
    AbilityDef, Catalog, ClassDef, Condition, ConsumableDef, Definition, EncounterDef, EnemyDef, GearDef,
    HeroTemplateDef, Interaction, NpcDef, ToolDef, WeaponDef, WorldObjectDef, ability_context,
)
from app.game.dice import DEFAULT_RNG, RngSource
from app.game.rules import STATS, Ruleset, RulesetIntegrityError, Stat, ruleset_hash
from app.game.rules import from_snapshot as ruleset_from_snapshot
from app.game.rules import load as load_ruleset
from app.game.state import (
    Character, DeathMode, DiceMode, EngineReject, LogEntry, Mode, ObjectState, Pause, PendingCheck, Playthrough,
    Pos, Rejection, S, SceneState,
)
from app.game.world import CampaignVersion, MapDef, Placement, Scene, Transition

ITEM_KINDS = ("item", "consumable", "weapon", "gear", "tool")
MAX_AUTO_STEPS = 5000


# ====================================================================== context

@dataclass(frozen=True)
class Actor:
    """Who sends the command. Built by the server from the authenticated principal.

    role: ``player`` (controls ``heroes``; a solo PC controls all heroes), ``gm`` (GM mode only),
    ``host`` (no-GM host device: lobby/start, never GM powers), ``system`` (server internals/tests).
    """
    role: Literal["player", "gm", "host", "system"]
    heroes: frozenset[str] = frozenset()

    @staticmethod
    def player(*heroes: str) -> "Actor":
        return Actor("player", frozenset(heroes))


@dataclass
class StepSignal:
    stop: bool = True
    end_turn: bool = False
    reason: str = "trigger"


@dataclass
class Hooks:
    listeners: dict[str, list[Callable[..., None]]] = field(default_factory=dict)
    move_step: list[Callable[..., StepSignal | None]] = field(default_factory=list)
    op_handlers: dict[str, Callable[..., None]] = field(default_factory=dict)
    commands: dict[str, tuple[type, Callable[["Tx", Any], None], bool]] = field(default_factory=dict)
    pause_resolvers: dict[str, Callable[["Tx", Pause, bool], None]] = field(default_factory=dict)

    def on(self, event: str, fn: Callable[..., None]) -> None:
        self.listeners.setdefault(event, []).append(fn)

    def register_command(self, model: type, handler: Callable[["Tx", Any], None], allowed_in_pause: bool = False) -> None:
        t = model.model_fields["type"].default
        if t in CORE_COMMANDS:
            raise ValueError(f"command type {t} is a core command")
        self.commands[t] = (model, handler, allowed_in_pause)


@dataclass(frozen=True)
class EngineContext:
    version: CampaignVersion
    catalog: Catalog
    ruleset: Ruleset
    actor: Actor
    rng: RngSource = DEFAULT_RNG
    hooks: Hooks = field(default_factory=Hooks)
    ruleset_hash: str = ""
    command: str = ""        # what tells this command from any other one, also after a save was loaded (``Tx.play_id``)

    def as_actor(self, actor: Actor, command: str = "") -> "EngineContext":
        return replace(self, actor=actor, command=command)

    def scene_def(self, scene_id: str) -> Scene:
        for s in self.version.campaign.scenes:
            if s.id == scene_id:
                return s
        raise EngineReject("bad_reference", f"unknown scene {scene_id}")

    def map_for(self, scene: Scene) -> MapDef:
        key = f"{scene.map_id}@{scene.map_version}"
        if key not in self.version.maps:
            raise EngineReject("bad_reference", f"map {key} is not pinned in the campaign version")
        return self.version.maps[key]


_DEF_ADAPTER: TypeAdapter = TypeAdapter(Definition)


def build_catalog(version: CampaignVersion) -> Catalog:
    return Catalog(defs={k: _DEF_ADAPTER.validate_python(v) for k, v in version.defs.items()})


def build_context(version: CampaignVersion, actor: Actor, rng: RngSource | None = None,
                  ruleset: Ruleset | None = None, hooks: Hooks | None = None,
                  installers: Iterable[Callable[[Hooks], None]] = ()) -> EngineContext:
    """Resolve the pinned catalog + ruleset of a campaign version. ``installers`` let WORLD modules add hooks.

    D06: a version carrying a ruleset snapshot always plays with exactly those numbers (hash verified); an older
    version without one loads the shipped ruleset by id and must match its pinned version."""
    rs = ruleset or pinned_ruleset(version)
    h = hooks or Hooks()
    for inst in installers:
        inst(h)
    return EngineContext(version=version, catalog=build_catalog(version), ruleset=rs, actor=actor,
                         rng=rng or DEFAULT_RNG, hooks=h, ruleset_hash=ruleset_hash(rs))


def pinned_ruleset(version: CampaignVersion) -> Ruleset:
    if version.ruleset_snapshot is not None:
        rs = ruleset_from_snapshot(version.ruleset_snapshot, version.ruleset_hash)
        if (rs.id, rs.version) != (version.ruleset, version.ruleset_version):
            raise RulesetIntegrityError("the ruleset snapshot does not match the version's ruleset id/version")
        return rs
    rs = load_ruleset(version.ruleset)
    if rs.version != version.ruleset_version:
        raise RulesetIntegrityError(f"ruleset {version.ruleset} v{version.ruleset_version} is not available "
                                    f"(this build ships v{rs.version})")
    return rs


# ====================================================================== commands

class Cmd(S):
    type: str


class HeroSpec(S):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]{0,31}$")
    name: str = Field(min_length=1, max_length=40)
    class_id: str | None = None
    template_id: str | None = None
    base_stats: dict[Stat, int] | None = None
    bonus: dict[Stat, int] = Field(default_factory=dict)   # generalist free points (ClassDef.free_points)
    controller: str | None = Field(default=None, max_length=64)


class StartCmd(Cmd):
    type: Literal["start"] = "start"
    heroes: list[HeroSpec] = Field(min_length=1, max_length=8)
    dice_mode: DiceMode = "digital"
    death_mode: DeathMode = "permadeath"


class MoveCmd(Cmd):
    type: Literal["move"] = "move"
    hero: str
    x: int = Field(ge=0, lt=200)
    y: int = Field(ge=0, lt=200)


InteractAction = Literal["open", "close", "unlock", "pick_lock", "force", "search", "disarm", "use",
                         "pull", "read", "take", "talk", "travel"]


class InteractCmd(Cmd):
    type: Literal["interact"] = "interact"
    hero: str
    object: str
    action: InteractAction


class TakeItemCmd(Cmd):
    type: Literal["take_item"] = "take_item"
    hero: str
    object: str
    item: str | None = None        # None = take everything


class UseItemCmd(Cmd):
    type: Literal["use_item"] = "use_item"
    hero: str
    item: str
    target: str | None = None


class EquipCmd(Cmd):
    type: Literal["equip"] = "equip"
    hero: str
    item: str


class UnequipCmd(Cmd):
    type: Literal["unequip"] = "unequip"
    hero: str
    slot: Literal["weapon", "armor", "shield", "accessory"]


class AttackCmd(Cmd):
    type: Literal["attack"] = "attack"
    hero: str
    target: str
    unarmed: bool = False


class UseAbilityCmd(Cmd):
    type: Literal["use_ability"] = "use_ability"
    hero: str
    ability: str
    target: str | None = None


class RollCmd(Cmd):
    type: Literal["roll"] = "roll"
    hero: str
    check_id: str
    faces: list[int] = Field(min_length=1, max_length=4)


class EndTurnCmd(Cmd):
    type: Literal["end_turn"] = "end_turn"
    hero: str


class EnemyActCmd(Cmd):
    type: Literal["enemy_act"] = "enemy_act"
    enemy: str
    action: Literal["move", "attack", "ability", "end"]
    x: int | None = None
    y: int | None = None
    target: str | None = None
    attack: int = Field(default=0, ge=0, le=16)
    ability: str | None = None


class GmSetEnemyControlCmd(Cmd):
    type: Literal["gm_set_enemy_control"] = "gm_set_enemy_control"
    mode: Literal["auto", "manual"]


class ReviveCmd(Cmd):
    type: Literal["revive"] = "revive"
    hero: str                       # the reviving (living) hero
    target: str                     # the dead hero


class TravelCmd(Cmd):
    type: Literal["travel"] = "travel"
    hero: str
    transition: str


class AckCmd(Cmd):
    type: Literal["ack"] = "ack"
    hero: str | None = None         # None = acknowledged as GM
    accept: bool = True
    # audit-2 P2: an answer is bound to what the player saw. A transition answer MUST name its proposal (tr-N):
    # without it, or for an older proposal, it is refused, so a retried/late consent can never apply to a newer
    # proposal. `pause` (optional for narration) names the pause id the answer was given to.
    proposal: str | None = Field(default=None, max_length=32)
    pause: str | None = Field(default=None, max_length=64)


class DebugSetHpCmd(Cmd):
    type: Literal["debug_set_hp"] = "debug_set_hp"
    character: str
    hp: int = Field(ge=0, le=500)


class DebugTeleportCmd(Cmd):
    type: Literal["debug_teleport"] = "debug_teleport"
    character: str
    x: int = Field(ge=0, lt=200)
    y: int = Field(ge=0, lt=200)


Command = Annotated[Union[StartCmd, MoveCmd, InteractCmd, TakeItemCmd, UseItemCmd, EquipCmd, UnequipCmd, AttackCmd,
                          UseAbilityCmd, RollCmd, EndTurnCmd, EnemyActCmd, GmSetEnemyControlCmd, ReviveCmd,
                          TravelCmd, AckCmd, DebugSetHpCmd, DebugTeleportCmd],
                    Field(discriminator="type")]
_CMD_ADAPTER: TypeAdapter = TypeAdapter(Command)
CORE_COMMANDS: tuple[str, ...] = ("start", "move", "interact", "take_item", "use_item", "equip", "unequip", "attack",
                                  "use_ability", "roll", "end_turn", "enemy_act", "gm_set_enemy_control", "revive",
                                  "travel", "ack", "debug_set_hp", "debug_teleport")


def parse_command(data: dict[str, Any], hooks: Hooks | None = None) -> Cmd:
    t = data.get("type")
    if hooks is not None and t in hooks.commands:
        return hooks.commands[t][0].model_validate(data)
    return _CMD_ADAPTER.validate_python(data)


# ====================================================================== outcome

@dataclass(frozen=True)
class Outcome:
    state: Playthrough
    logs: list[LogEntry]
    rejection: Rejection | None = None

    @property
    def ok(self) -> bool:
        return self.rejection is None


# ====================================================================== transaction

OFFSTAGE = "@offstage"      # ``Pos.scene`` of an NPC that left (never a scene id: LOCAL_ID has no "@")


def npc_talks(pt: Playthrough, npc_id: str) -> bool:
    """False while the story keeps this NPC silent (op ``npc_state``)."""
    return ((pt.world.get("npc") or {}).get(npc_id) or {}).get("state", "active") == "active"


class Tx:
    """Working copy of one command. Every mutation goes through this object."""

    def __init__(self, pt: Playthrough, ctx: EngineContext):
        self.pt = pt
        self.ctx = ctx
        self.logs: list[LogEntry] = []
        self.end_turn_requested = False
        self._in_auto = False
        self._private: list[str] = []     # stack of "hero:<id>" scopes (secret dialogue option / secret quest)
        self.turn_spent: str | None = None    # whose check is being resolved: that turn can no longer use a new effect
        self.turn_counted = False             # the end-of-turn countdown of the active character has already run
        self.ahead = False                    # the step being run now is told by a line of its list that is still to come
        self.arriving = False                 # the party enters a scene: how it stands there is the first thing they see

    # -- logging / hooks ---------------------------------------------------------
    def _named(self, data: dict[str, Any]) -> dict[str, Any]:
        """P8: the player-facing names of what an entry refers to, resolved from the pinned definitions WHEN it
        happens — a picked-up key, an object of an earlier scene or an item no longer carried is not in the later
        view, so a client could only show its technical id. Hidden objects are never named."""
        def obj_name(oid: Any) -> str | None:
            ss = self.pt.scenes.get(self.pt.scene or "")
            o = ss.objects.get(oid) if ss is not None and isinstance(oid, str) else None
            if o is None or o.hidden:
                return None
            d = self.ctx.catalog.defs.get(o.ref)
            return d.name if d is not None else None

        def def_name(ref: Any) -> str | None:
            d = self.ctx.catalog.defs.get(ref) if isinstance(ref, str) else None
            return d.name if d is not None else None

        out = dict(data)
        if "object" in data and "object_name" not in data and (n := obj_name(data["object"])):
            out["object_name"] = n
        if isinstance(data.get("changed"), list) and "changed_names" not in data:
            out["changed_names"] = {c: n for c in data["changed"] if (n := obj_name(c))}
        if "item" in data and "item_name" not in data and (n := def_name(data["item"])):
            out["item_name"] = n
        if "quest" in data and "quest_name" not in data and "name" not in data and (n := def_name(data["quest"])):
            out["quest_name"] = n
        if "npc" in data and "npc_name" not in data:
            c = self.pt.characters.get(data["npc"]) if isinstance(data["npc"], str) else None
            if c is not None and c.name:
                out["npc_name"] = c.name
        # the acting / affected characters (never a source/cause field: those are stripped from neutral copies)
        if "origin" in data and "origin_name" not in data and (n := def_name(data["origin"])):
            out["origin_name"] = n
        if "ability" in data and "ability_name" not in data and (n := def_name(data["ability"])):
            out["ability_name"] = n
        # what has been lifted is on nobody any more when the journal is read, so no view names it (B5.4)
        if "effect" in data and "effect_name" not in data and (n := def_name(data["effect"])):
            out["effect_name"] = n
        who = {}
        for k in ("hero", "target", "attacker", "character", "actor", "against", "on"):
            c = self.pt.characters.get(data[k]) if isinstance(data.get(k), str) else None
            if c is not None and c.name:
                who[c.id] = c.name
        if who and "who_names" not in data:
            out["who_names"] = who
        return out

    def log(self, kind: str, audience: str = "all", /, **data: Any) -> None:
        data = self._named(data)
        if self._private and audience == "all":
            scope = self._private[-1]
            self.pt.log_seq += 1
            self._append(LogEntry(seq=self.pt.log_seq, kind=kind, audience=scope, data=data))
            neutral = _neutral_entry(kind, data)
            if neutral is not None:
                self.pt.log_seq += 1
                self._append(LogEntry(seq=self.pt.log_seq, kind=kind, audience="others:" + scope[5:], data=neutral))
            return
        self.pt.log_seq += 1
        self._append(LogEntry(seq=self.pt.log_seq, kind=kind, audience=audience, data=data))

    def play_id(self) -> str:
        """The name of ONE occurrence of a line or a moment. The number of the journal alone would come again after a
        save is loaded, and what then happens anew would be taken for what was already heard."""
        return f"{self.ctx.command or 'x'}.{self.pt.log_seq + 1}"

    def moment(self, ref: str) -> None:
        """The ops named ``ref`` run now. For the GM and for what is bound to it (``app.game.stage``): a player's screen
        gets only the sound or the effect, never the name."""
        self.log("moment", "gm", ref=ref, scene=self.pt.scene, play=self.play_id(),
                 **({"hero": self._private[-1][5:]} if self._private else {}))

    def _append(self, e: LogEntry) -> None:
        self.logs.append(e)
        if e.kind in CHRONICLE_KINDS and _chronicle_worthy(e):
            ch = self.pt.chronicle
            ch.append({"seq": e.seq, "kind": e.kind, "audience": e.audience, "data": dict(e.data),
                       "round": self.pt.turn.round, "scene": self.pt.scene})
            if len(ch) > CHRONICLE_MAX:
                del ch[:len(ch) - CHRONICLE_MAX]

    def private(self, hero_id: str | None) -> "_PrivateScope":
        """Everything logged for 'all' inside the scope goes to that hero only; the other viewers get a neutral
        copy of world-visible consequences (no cause/source/quest/option), or nothing (D01/D02)."""
        return _PrivateScope(self, hero_id)

    def emit(self, event: str, /, **data: Any) -> None:
        for fn in self.ctx.hooks.listeners.get(event, []):
            fn(self, **data)

    # -- rng -------------------------------------------------------------------------
    def randint(self, lo: int, hi: int) -> int:
        v = self.ctx.rng.draw(self.pt.rng_seed, self.pt.rng_cursor, lo, hi)
        self.pt.rng_cursor += 1
        return v

    def roll(self, count: int, sides: int) -> list[int]:
        return [self.randint(1, sides) for _ in range(count)]

    # -- lookups ---------------------------------------------------------------------
    def char(self, cid: str) -> Character:
        ch = self.pt.characters.get(cid)
        if ch is None:
            raise EngineReject("unknown_character", "no such character")
        return ch

    def defn(self, ref: str) -> Definition:
        if ref not in self.ctx.catalog.defs:
            raise EngineReject("bad_reference", f"definition {ref} is not pinned in this campaign version")
        return self.ctx.catalog.get(ref)

    def scene(self) -> Scene:
        if self.pt.scene is None:
            raise EngineReject("not_started", "the playthrough has no active scene")
        return self.ctx.scene_def(self.pt.scene)

    def map(self) -> MapDef:
        return self.ctx.map_for(self.scene())

    def scene_state(self) -> SceneState:
        assert self.pt.scene is not None
        return self.pt.scenes[self.pt.scene]

    def active_hero(self) -> Character | None:
        a = self.pt.turn.active
        if a and a in self.pt.characters and self.pt.characters[a].side == "hero":
            return self.pt.characters[a]
        return None

    def in_scene(self, ch: Character) -> bool:
        return ch.pos.scene == self.pt.scene

    def adjacency(self) -> grid.Adjacency:
        return self.ctx.ruleset.combat.adjacent

    # -- visibility ------------------------------------------------------------------
    # the one policy lives in app.game.visibility (audit F05): views, offered actions and command checks agree
    def explored(self, x: int, y: int, scene_id: str | None = None) -> bool:
        return visibility.cell_explored(self.pt, scene_id or self.pt.scene or "", x, y)

    def is_secret_char(self, ch: Character) -> bool:
        return visibility.character_secret(self.pt, ch)

    def is_secret_obj(self, obj: ObjectState) -> bool:
        return visibility.object_secret(self.pt, obj)

    # -- geometry --------------------------------------------------------------------
    def space(self, mover: str | None, include_hidden: bool = True) -> grid.Space | None:
        m = self.map()
        if m.grid is None:
            return None
        sp = grid.Space(cols=m.grid.cols, rows=m.grid.rows, mask=m.blocked, adjacency=self.adjacency())
        for obj in self.scene_state().objects.values():
            if obj.removed or obj.x is None or obj.y is None or obj.kind != "world_object":
                continue
            if not include_hidden and self.is_secret_obj(obj):
                continue        # F05: an object a player cannot see (hidden or under the fog) is bumped into
            d = self.ctx.catalog.defs.get(obj.ref)
            if isinstance(d, WorldObjectDef):
                if d.blocks_movement.get(obj.state, False):
                    sp.blocked_objects.add((obj.x, obj.y))
                if d.subtype == "trap" and not obj.hidden and obj.state not in ("disarmed", "triggered"):
                    sp.avoid.add((obj.x, obj.y))
        for ch in self.pt.characters.values():
            if ch.id == mover or not ch.alive or not self.in_scene(ch):
                continue
            if not include_hidden and self.is_secret_char(ch):
                continue
            c = ch.pos.cell()
            if c is not None:
                sp.occupied.add(c)
        return sp

    def distance(self, a: tuple[int, int] | None, b: tuple[int, int] | None) -> int:
        if a is None or b is None:
            return 0     # no-grid scene: everything is "here"
        return grid.distance(a, b, self.adjacency())

    def explore_around(self, ch: Character) -> None:
        c = ch.pos.cell()
        m = self.map()
        if c is None or m.grid is None:
            return
        ss = self.scene_state()
        rows = [list(r) for r in ss.explored]
        sp = grid.Space(cols=m.grid.cols, rows=m.grid.rows, mask=m.blocked, adjacency=self.adjacency())
        for x, y in sp.cells_within(c, self.ctx.ruleset.exploration.sight_radius):
            rows[y][x] = "1"
        ss.explored = ["".join(r) for r in rows]

    # -- turn control ----------------------------------------------------------------
    def request_end_turn(self, cid: str) -> None:
        if self.pt.turn.active == cid:
            self.end_turn_requested = True
            self.pt.turn.acted = True

    def interrupt_turn(self, origin: str) -> None:
        if self.pt.turn.active is not None:
            self.pt.turn.movement_left = 0
            self.end_turn_requested = True
            self.log("turn_interrupted", "all", character=self.pt.turn.active, origin=origin)

    # -- world helpers used by effects ----------------------------------------------
    def give_item(self, hero: Character, item: str, origin: str, told: bool = False) -> None:
        """``told``: the action's own line already names this item (a take) — the gain is not told twice."""
        self.defn(item)
        _keep_secrets(self.pt)            # what is gone by now does not hide this new one
        if self._private:
            self.pt.world.setdefault("secret_items", {}).setdefault(hero.id, []).append(item)
        hero.inventory.append(item)
        # S4: a quest's reward says in the hero's own journal what it was given for
        why = {"quest": origin[6:]} if origin.startswith("quest:") else {}
        self.log("item_gained", f"hero:{hero.id}", hero=hero.id, item=item, origin=origin, **why, **({"told": True} if told else {}))
        self.emit("item_gained", hero=hero.id, item=item, origin=origin)

    def spawn_encounter(self, enc: EncounterDef, near: tuple[int, int] | None, origin: str) -> list[str]:
        # characters (helpers) never enter the enemy order: its length alone named the next group like the last one
        n, taken = len(self.pt.enemy_order), {c.placement for c in self.pt.characters.values()}
        while f"spawn{n}" in taken:
            n += 1
        return _spawn_encounter(self, self.pt.scene or "", enc, near, f"spawn{n}", hidden=False)

    def reveal_area(self, area_id: str) -> None:
        m = self.map()
        region = next((r for r in m.regions if r.id == area_id), None)
        if region is None:
            raise EngineReject("bad_reference", f"unknown area {area_id}")
        cells = {c for r in region.rects for c in r.cells()}
        ss = self.scene_state()
        if ss.explored:
            rows = [list(r) for r in ss.explored]
            for x, y in cells:
                if y < len(rows) and x < len(rows[0]):
                    rows[y][x] = "1"
            ss.explored = ["".join(r) for r in rows]
        for obj in ss.objects.values():
            if obj.hidden and obj.x is not None and (obj.x, obj.y) in cells:
                obj.hidden = False
        for ch in self.pt.characters.values():
            if ch.hidden and self.in_scene(ch) and ch.pos.cell() in cells:
                ch.hidden = False
        self.log("area_revealed", "all", area=area_id)

    # -- NPCs the story moves off the stage (0.3.3, op ``npc_state``) ----------------
    def is_npc_placement(self, scene_id: str, placement: str) -> bool:
        scene = next((s for s in self.ctx.version.campaign.scenes if s.id == scene_id), None)
        if scene is None:
            return False
        pl = next((p for p in [*self.ctx.map_for(scene).objects, *scene.placements] if p.id == placement), None)
        return pl is not None and isinstance(self.ctx.catalog.defs.get(pl.ref), NpcDef)

    def npc_scenes(self, scene_id: str | None, placement: str) -> list[str]:
        """The scenes an op ``npc_state`` speaks of: the named one; else the current one when the NPC is placed there;
        else every scene of the campaign it is placed on (a quest reward, a trap or a potion may act far from it)."""
        if scene_id is not None:
            return [scene_id] if self.is_npc_placement(scene_id, placement) else []
        if self.pt.scene is not None and self.is_npc_placement(self.pt.scene, placement):
            return [self.pt.scene]
        return [s.id for s in self.ctx.version.campaign.scenes if self.is_npc_placement(s.id, placement)]

    def set_npc_state(self, scene_id: str | None, placement: str, state: str, icon: str | None) -> None:
        scenes = self.npc_scenes(scene_id, placement)
        if not scenes:
            raise EngineReject("bad_reference", f"unknown npc {placement}")
        for sid in scenes:
            self._set_npc_state(f"{sid}.{placement}", state, icon)

    def _set_npc_state(self, cid: str, state: str, icon: str | None) -> None:
        from app.game.narrative import keep
        ch = self.pt.characters.get(cid)
        if ch is not None:
            rec = (self.pt.world.get("npc") or {}).get(cid)
            keep(self, "npc", cid, {"rec": dict(rec) if rec else None, "pos": ch.pos.model_dump(mode="json")})
        rec = self.pt.world.setdefault("npc", {}).setdefault(cid, {})
        rec["state"] = state
        if icon:
            rec["icon"] = icon
        self.apply_npc_state(cid)
        self.log("npc_state", "gm", npc=cid, state=state)

    def apply_npc_state(self, cid: str) -> None:
        """Put the recorded state on the character (none yet = its scene was not entered: applied on entry)."""
        rec = (self.pt.world.get("npc") or {}).get(cid)
        ch = self.pt.characters.get(cid)
        if rec is None or ch is None:
            return
        if rec["state"] == "gone":
            if ch.pos.scene != OFFSTAGE:
                rec["back"] = [ch.pos.scene, ch.pos.x, ch.pos.y]
                ch.pos = Pos(scene=OFFSTAGE)
        elif ch.pos.scene == OFFSTAGE and rec.get("back"):
            scene, x, y = rec.pop("back")
            ch.pos = Pos(scene=scene, x=x, y=y)
            if x is not None and scene == self.pt.scene:
                # someone may stand where the NPC used to: the nearest free cell then
                sp = self.space(cid)
                if sp is not None and (x, y) in sp.occupied:
                    free = grid.free_cells_near(sp, (x, y), 1)
                    if free:
                        ch.pos = Pos(scene=scene, x=free[0][0], y=free[0][1])


PRIVATE_ONLY_KINDS = frozenset({
    "check", "check_pending", "dialogue_choice", "dialogue_node", "dialogue_started", "dialogue_ended",
    "quest_started", "quest_progress", "quest_done", "quest_rewarded", "quest_failed", "quest_abandoned",
    "item_gained", "item_removed", "item_used_up", "item_taken", "flag", "narrate", "narrate_private", "turn_interrupted",
})
SOURCE_FIELDS = ("cause", "origin", "origin_name", "ability_name", "source", "quest", "quest_name", "option", "node", "dialogue", "by",
                 "reason")


def _neutral_entry(kind: str, data: dict[str, Any]) -> dict[str, Any] | None:
    """What the other viewers may learn of an entry made in a private scope: only the visible consequence."""
    if kind in PRIVATE_ONLY_KINDS:
        return None
    return {k: v for k, v in data.items() if k not in SOURCE_FIELDS}


class _PrivateScope:
    def __init__(self, tx: Tx, hero_id: str | None):
        self.tx, self.hero = tx, hero_id

    def __enter__(self) -> Tx:
        if self.hero:
            self.tx._private.append(f"hero:{self.hero}")
        return self.tx

    def __exit__(self, *exc: Any) -> None:
        if self.hero:
            self.tx._private.pop()


# D23: what belongs to the adventure's story (not turn mechanics, enemy AI or technical bookkeeping)
CHRONICLE_KINDS = frozenset({
    "started", "scene_entered", "combat_started", "enemy_spotted", "check", "death", "revived", "revive_failed",
    "item_taken", "item_delivered", "interacted", "interaction_result", "interact_failed", "trap_triggered",
    "trap_found", "quest_started", "quest_progress", "quest_done", "quest_failed", "quest_rewarded",
    "dialogue_started", "dialogue_choice", "dialogue_ended", "narrative", "narrate", "event", "challenge_resolved",
    "transition", "transition_declined", "transition_cancelled", "outcome", "equipped", "unequipped", "item_used",
    "damage", "heal",      # UX audit: who was hurt / healed and by how much belongs to the story (same audience)
    "status_ended",        # B5.4: what a deed or the story has lifted (`_chronicle_worthy`), not what ran out by itself
    "spar_started", "spar_over",        # a training fight: who stepped into the ring and who stood up last
    "item_gained", "item_removed",      # S4: what was given or handed over, in the journal of the hero concerned
})
CHRONICLE_MAX = 400


def _chronicle_worthy(e: LogEntry) -> bool:
    if e.kind == "interaction_result":
        return bool(e.data.get("changed")) or bool(e.data.get("nothing_visible")) or bool(e.data.get("hp_full"))
    if e.kind == "item_gained":
        return not e.data.get("told")       # a take has already named the thing
    if e.kind == "status_ended":
        return e.data.get("reason") in ("cleansed", "removed")
    return True


def log_visible(audience: str, viewer: str) -> bool:
    """viewer: 'public' | 'gm' | 'hero:<id>'. ``others:<id>`` = the neutral copy of a private-scope entry: every
    viewer except that hero and the GM (both already get the full entry)."""
    if audience.startswith("others:"):
        return viewer not in ("gm", "hero:" + audience[7:])
    return audience == "all" or viewer == "gm" or audience == viewer


def log_visible_any(audience: str, viewers: Iterable[str]) -> bool:
    """For a device seeing several heroes: the neutral copy is hidden as soon as it sees the full entry."""
    vs = list(viewers)
    if audience.startswith("others:"):
        return not any(v in ("gm", "hero:" + audience[7:]) for v in vs)
    return any(log_visible(audience, v) for v in vs)


# ====================================================================== public API

def new_playthrough(ctx: EngineContext, playthrough_id: str, mode: Mode, seed: int, test: bool = False) -> Playthrough:
    """A lobby-state playthrough (not started). ``seed`` must be secret in live play (dice.new_seed())."""
    if mode == "test":
        test = True
    return Playthrough(id=playthrough_id, campaign_id=ctx.version.campaign_id,
                       campaign_version=ctx.version.version, ruleset_id=ctx.ruleset.id,
                       ruleset_version=ctx.ruleset.version, ruleset_hash=ctx.ruleset_hash or ruleset_hash(ctx.ruleset),
                       mode=mode, test=test, rng_seed=seed)


def apply(pt: Playthrough, cmd: Cmd | dict[str, Any], ctx: EngineContext) -> Outcome:
    if isinstance(cmd, dict):
        try:
            cmd = parse_command(cmd, ctx.hooks)
        except ValidationError as e:
            return Outcome(pt, [], Rejection(code="invalid_command", message=str(e.errors()[0].get("msg", "invalid"))[:200]))
    tx = Tx(pt.model_copy(deep=True), ctx)
    try:
        _gate(tx, cmd)
        _dispatch(tx, cmd)
        _finish(tx)
    except EngineReject as e:
        return Outcome(pt, [], Rejection(code=e.code, message=e.message))
    return Outcome(tx.pt, tx.logs, None)


def settle_fallen_talk(pt: Playthrough, ctx: EngineContext) -> Playthrough:
    """A save of an earlier build may hold a conversation whose speaker has fallen: nobody else could close it. It ends
    and the turn passes exactly as it does now at the moment of the fall; any other state is returned as it is."""
    talk = dialogue_open(pt)
    if pt.outcome is not None or not talk or talk["awaiting_check"] or pt.characters[talk["hero"]].alive:
        return pt
    tx = Tx(pt.model_copy(deep=True), ctx)
    _finish(tx)
    return tx.pt


# ====================================================================== gate & dispatch

GM_COMMANDS = ("gm_set_enemy_control", "enemy_act")
DIALOGUE_ALLOWED = ("dialogue_choose", "dialogue_leave", "dialogue_skip_wait", "roll", "ack", "narrative_skip_wait", "challenge_vote",
                    "challenge_refuse", "challenge_close")


def dialogue_open(pt: Playthrough) -> dict[str, Any] | None:
    return (pt.world.get("dialogue") or {}).get("active")


def _gate(tx: Tx, cmd: Cmd) -> None:
    pt = tx.pt
    if pt.format != 2:
        raise EngineReject("bad_format", "unsupported playthrough format")
    if (pt.ruleset_id, pt.ruleset_version) != (tx.ctx.ruleset.id, tx.ctx.ruleset.version):
        raise EngineReject("ruleset_mismatch", "the playthrough is pinned to another ruleset version")
    if pt.ruleset_hash is not None and pt.ruleset_hash != (tx.ctx.ruleset_hash or ruleset_hash(tx.ctx.ruleset)):
        raise EngineReject("ruleset_mismatch", "the playthrough's rules differ from these numbers (same id/version)")
    if (pt.campaign_id, pt.campaign_version) != (tx.ctx.version.campaign_id, tx.ctx.version.version):
        raise EngineReject("campaign_mismatch", "the playthrough is pinned to another campaign version")
    if cmd.type.startswith("debug_") and not pt.test:
        raise EngineReject("forbidden", "debug commands exist only in an editor test")
    if not pt.started:
        if cmd.type not in ("start", "gm_set_enemy_control"):
            raise EngineReject("not_started", "the playthrough has not started")
        return
    if cmd.type == "start":
        raise EngineReject("already_started", "the playthrough has already started")
    if pt.outcome is not None and not (cmd.type in ("ack", "narrative_skip_wait") and pt.pause is not None):
        # the ending's own narration (shown on entering the final scene) is still read and closed
        raise EngineReject("game_over", "the playthrough has ended")
    allowed_pause = cmd.type in ("ack", "gm_set_enemy_control") or cmd.type.startswith("debug_") or (
        cmd.type in tx.ctx.hooks.commands and tx.ctx.hooks.commands[cmd.type][2])
    if pt.pause is not None and not allowed_pause:
        raise EngineReject("paused", "the game is paused until the current narration/confirmation is acknowledged")
    if pt.pending is not None and cmd.type not in ("roll", "gm_set_enemy_control") and not cmd.type.startswith("debug_"):
        raise EngineReject("check_pending", "a check is waiting for its dice")
    if dialogue_open(pt) and cmd.type not in DIALOGUE_ALLOWED and not cmd.type.startswith(("debug_", "gm_")):
        # D08/D32: an open conversation is finished or left first (no walking away, no end of turn, no other action)
        raise EngineReject("dialogue_active", "finish or leave the conversation first")
    if cmd.type in sparring.CLOSED and sparring.closed(pt):
        raise EngineReject(sparring.IN_THE_RING, "finish the training fight first")


def _dispatch(tx: Tx, cmd: Cmd) -> None:
    if cmd.type in tx.ctx.hooks.commands:
        tx.ctx.hooks.commands[cmd.type][1](tx, cmd)
        return
    HANDLERS[cmd.type](tx, cmd)


def _finish(tx: Tx) -> None:
    pt = tx.pt
    _keep_secrets(pt)
    if not pt.started or pt.outcome is not None:
        return
    from app.game.dialogue import close_fallen
    _refresh_combat(tx)
    if pt.pending is None and sparring.settle(tx):
        _refresh_combat(tx)
    close_fallen(tx)
    act = tx.pt.characters.get(pt.turn.active or "")
    if act is not None and not act.alive and pt.pending is None:
        tx.end_turn_requested = True
    if tx.end_turn_requested and pt.turn.active is not None and pt.pending is None and not dialogue_open(pt):
        _close_turn(tx)     # a turn ended by a risky answer closes when the conversation is over (D32)
    if _check_outcome(tx):
        return
    if pt.turn.active is None and pt.pause is None and pt.pending is None:
        _advance(tx)


# ====================================================================== what was given in private

def secret_items(world: dict[str, Any], hero_id: str, inventory: Iterable[str]) -> Counter[str]:
    """What this hero still carries of the things given in private (a secret answer, a secret motive, a talk in
    private). They are the hero's like any other and stand on the own screen; a screen that everybody looks at leaves
    them out (``app.play.hub._hand``)."""
    return Counter((world.get("secret_items") or {}).get(hero_id, ())) & Counter(inventory)


def _keep_secrets(pt: Playthrough) -> None:
    """A thing that was used, handed over or put on is no secret any more: the same thing got later is an ordinary one."""
    if known := pt.world.get("secret_items"):
        left = {h: sorted(secret_items(pt.world, h, pt.characters[h].inventory).elements()) for h in known}
        pt.world["secret_items"] = {h: items for h, items in left.items() if items}
        if not pt.world["secret_items"]:
            del pt.world["secret_items"]


# ====================================================================== authority helpers

def _authorize_hero(tx: Tx, hero_id: str) -> Character:
    ch = tx.pt.characters.get(hero_id)
    if ch is None or ch.side != "hero":
        raise EngineReject("unknown_hero", "no such hero")
    a = tx.ctx.actor
    if a.role == "system":
        return ch
    if a.role == "gm" and tx.pt.mode in ("gm", "test"):
        return ch
    if a.role == "player" and hero_id in a.heroes:
        return ch
    raise EngineReject("forbidden", "this device does not control that hero")


def _require_turn(tx: Tx, hero_id: str) -> Character:
    ch = _authorize_hero(tx, hero_id)
    if not ch.alive:
        raise EngineReject("dead", "a dead hero cannot act")
    t = tx.pt.turn
    if t.side != "heroes" or t.active != hero_id:
        raise EngineReject("not_your_turn", "it is not this hero's turn")
    if t.acted:
        raise EngineReject("turn_over", "the turn is already ending")
    return ch


def _require_gm(tx: Tx) -> None:
    a = tx.ctx.actor
    if a.role == "system":
        return
    if a.role != "gm" or tx.pt.mode not in ("gm", "test"):
        raise EngineReject("forbidden", "only the game master can do this")


def _condition_ok(tx: Tx, cond: Condition, hero: Character | None) -> bool:
    pt = tx.pt
    if cond.has_item and (hero is None or cond.has_item not in _owned(hero)):
        return False
    if cond.has_item_in_group and (hero is None or not _held_from_group(tx, hero, cond.has_item_in_group)):
        return False
    if cond.stat_at_least and hero is not None:
        eff = fx.effective_stats(tx.ctx, hero)
        if any(eff.get(s, 0) < v for s, v in cond.stat_at_least.items()):
            return False
    elif cond.stat_at_least:
        return False
    if cond.flags_all or cond.flags_none:
        def holds(name: str) -> bool:
            if pt.campaign_id == "witches_spoon" and name in ("sp_ally", "sp_injured", "sp_canrevive"):
                from app.game.spoon import actor_flag
                return actor_flag(tx, hero, name)
            return bool(pt.flags.get(name))
        if not all(map(holds, cond.flags_all)) or any(map(holds, cond.flags_none)):
            return False
    if cond.flag and not pt.flags.get(cond.flag, False):
        return False
    if cond.flag_absent and pt.flags.get(cond.flag_absent, False):
        return False
    if cond.quest_active and pt.quests.get(cond.quest_active, {}).get("status") != "active":
        return False
    if cond.quest_done and pt.quests.get(cond.quest_done, {}).get("status") != "done":
        return False
    return True


def _owned(hero: Character) -> list[str]:
    return list(hero.inventory) + [v for v in hero.equipped.values() if v]


def _held_from_group(tx: Tx, hero: Character, group: str) -> str | None:
    if group not in tx.ctx.catalog.defs:
        raise EngineReject("bad_reference", f"group {group} is not pinned")
    members = set(tx.ctx.catalog.group_members(group))
    for it in hero.inventory:
        if it in members:
            return it
    for v in hero.equipped.values():
        if v and v in members:
            return v
    return None


# public names for WORLD modules (world_ops, dialogue); the private spellings stay as aliases
authorize_hero = _authorize_hero
require_turn = _require_turn
require_gm = _require_gm
condition_ok = _condition_ok
held_from_group = _held_from_group


def _visible_target(tx: Tx, target_id: str) -> Character:
    ch = tx.pt.characters.get(target_id)
    if ch is None or not tx.in_scene(ch) or tx.is_secret_char(ch):
        raise EngineReject("unknown_target", "no such target")
    if not ch.alive:
        raise EngineReject("target_dead", "the target is already dead")
    return ch


# ====================================================================== lobby / start

def _validate_stats(rs: Ruleset, stats: dict[str, int]) -> None:
    if set(stats) != set(STATS):
        raise EngineReject("invalid_hero", "all six stats are required")
    r = rs.stats
    if any(not r.base_min <= v <= r.base_max for v in stats.values()):
        raise EngineReject("invalid_hero", f"each base stat must be within {r.base_min}..{r.base_max}")
    if sum(stats.values()) > r.budget:
        raise EngineReject("invalid_hero", f"base stats exceed the budget of {r.budget}")


def _h_start(tx: Tx, cmd: StartCmd) -> None:
    pt, ctx = tx.pt, tx.ctx
    if ctx.actor.role == "player" and pt.mode != "solo":
        raise EngineReject("forbidden", "only the host or GM starts the playthrough")
    camp = ctx.version.campaign
    party = camp.party
    if pt.mode in ("gm", "no_gm", "solo") and pt.mode not in party.modes:
        raise EngineReject("mode_not_allowed", "the campaign does not allow this mode")
    if cmd.death_mode not in party.death_modes:
        raise EngineReject("death_mode_not_allowed", "the campaign does not allow this death mode")
    if not party.min_heroes <= len(cmd.heroes) <= party.max_heroes:
        raise EngineReject("party_size", f"party must have {party.min_heroes}..{party.max_heroes} heroes")
    ids = [h.id for h in cmd.heroes]
    if len(set(ids)) != len(ids):
        raise EngineReject("invalid_hero", "duplicate hero ids")
    pt.dice_mode = cmd.dice_mode
    pt.death_mode = cmd.death_mode
    class_count: dict[str, int] = {}
    if not camp.scenes:
        raise EngineReject("no_scenes", "the campaign has no scenes")
    start_scene = camp.start_scene or camp.scenes[0].id
    for spec in cmd.heroes:
        ch = _make_hero(tx, spec, start_scene)
        class_count[ch.class_id or ""] = class_count.get(ch.class_id or "", 0) + 1
        if party.allowed_classes and ch.class_id not in party.allowed_classes:
            raise EngineReject("class_not_allowed", f"class {ch.class_id} is not allowed in this campaign")
        lim = party.class_limits.get(ch.class_id or "")
        if lim is not None and class_count[ch.class_id or ""] > lim:
            raise EngineReject("class_limit", f"class {ch.class_id} is limited to {lim}")
        pt.characters[ch.id] = ch
        pt.heroes.append(ch.id)
    pt.started = True
    if pt.death_mode == "lenient":
        pt.flags[LENIENT_FLAG] = True   # F07: authored revival events read it (no revival hints in permadeath)
    tx.log("started", "all", heroes=list(pt.heroes), dice_mode=pt.dice_mode, death_mode=pt.death_mode, mode=pt.mode)
    _enter_scene(tx, start_scene, camp.start_point if start_scene == (camp.start_scene or camp.scenes[0].id) else None)
    pt.turn.round = 1
    pt.turn.side = "heroes"
    pt.turn.active = None
    pt.turn.last = None


def _make_hero(tx: Tx, spec: HeroSpec, scene: str) -> Character:
    ctx = tx.ctx
    tmpl: HeroTemplateDef | None = None
    items: list[str] = []
    equip: list[str] = []
    class_id = spec.class_id
    stats = spec.base_stats
    if spec.template_id:
        d = tx.defn(spec.template_id)
        if not isinstance(d, HeroTemplateDef):
            raise EngineReject("invalid_hero", "template_id is not a hero template")
        tmpl = d
        if class_id and class_id != d.class_id:
            raise EngineReject("invalid_hero", "the template fixes the class")
        class_id = d.class_id
        stats = stats or dict(d.base_stats)
        items += d.items
        equip += d.equipped
    if not class_id:
        raise EngineReject("invalid_hero", "a hero needs a class")
    cls = tx.defn(class_id)
    if not isinstance(cls, ClassDef) or cls.status != "supported":
        raise EngineReject("invalid_hero", "unknown or unsupported class")
    if stats is None:
        raise EngineReject("invalid_hero", "base stats are required")
    _validate_stats(ctx.ruleset, dict(stats))
    stats = dict(stats)
    low = [s_ for s_, m in cls.stat_mods.items() if stats.get(s_, 0) + m < 0]
    if low:
        # §1.4 / D13: a class penalty is paid from the base budget (base >= -modifier), never turned negative and
        # never silently clamped into a free point
        raise EngineReject("invalid_hero", "a class penalty would make a stat negative: put at least "
                           + ", ".join(f"{-cls.stat_mods[s_]} point(s) into {s_}" for s_ in low))
    if spec.bonus:
        if any(v < 0 for v in spec.bonus.values()) or sum(spec.bonus.values()) > cls.free_points:
            raise EngineReject("invalid_hero", f"this class gives {cls.free_points} free point(s)")
        for s_, v in spec.bonus.items():
            stats[s_] = stats.get(s_, 0) + v
            if stats[s_] + cls.stat_mods.get(s_, 0) > ctx.ruleset.stats.effective_max:
                raise EngineReject("invalid_hero", f"{s_} would exceed the effective maximum")
    if tmpl is None:
        items = list(cls.starting_items)   # a ready-made hero's template lists its whole kit (the class kit included)
    max_hp = fx.max_hp_for(ctx, dict(stats), class_id)
    ch = Character(id=spec.id, side="hero", name=spec.name, ref=class_id, class_id=class_id,
                   template_id=tmpl.id if tmpl else None, base_stats=dict(stats), hp=max_hp, max_hp=max_hp,
                   pos=Pos(scene=scene), abilities=list(cls.abilities), controller=spec.controller,
                   revive_left=ctx.ruleset.death.revive_attempts_lenient if tx.pt.death_mode == "lenient" else 0)
    for it in items:
        tx.defn(it)
        ch.inventory.append(it)
    _apply_passives(tx, ch)
    for it in equip:
        if it not in ch.inventory:
            ch.inventory.append(it)
        _wear(tx, ch, it)
    # auto-equip starting gear into empty slots
    for it in list(ch.inventory):
        d = ctx.catalog.get(it)
        slot = "weapon" if isinstance(d, WeaponDef) else (d.slot if isinstance(d, GearDef) else None)
        if slot and ch.equipped.get(slot) is None:  # type: ignore[call-overload]
            _wear(tx, ch, it)
    return ch


def _wear(tx: Tx, ch: Character, item: str) -> None:
    """Put on a thing of the starting kit. What this hero cannot wear — a shield next to a two-handed weapon, a weapon of
    another class — stays in the bag: one odd kit must neither refuse the start nor close the lobby for everybody."""
    try:
        _equip(tx, ch, item, log=False)
    except EngineReject:
        pass            # refused before anything changed; the campaign check tells the author (hero_kit_unwearable)


def hero_preview(ctx: EngineContext, template_id: str) -> dict[str, Any]:
    """What a ready-made hero is at the start of a game — made by the same code as in play (lobby choice): max HP,
    defense, movement, the weapon's damage and range, its name and the class abilities."""
    tx = Tx(new_playthrough(ctx, "preview", "solo", 0), ctx)
    scene = ctx.version.campaign.scenes[0].id
    ch = _make_hero(tx, HeroSpec(id="preview", name="preview", template_id=template_id), scene)
    d = _derived(tx, ch)
    weapon = ctx.catalog.defs.get(ch.equipped.get("weapon") or "")
    return {"hp": ch.max_hp, "defense": d["defense"], "movement": d["movement"], "damage": d["damage"],
            "range": d["range"], "weapon": weapon.name if weapon is not None else None,
            "abilities": [ctx.catalog.defs[a].name for a in ch.abilities if a in ctx.catalog.defs]}


def _apply_passives(tx: Tx, ch: Character) -> None:
    from app.game.catalog import OpApplyEffect
    for ab in ch.abilities:
        d = tx.defn(ab)
        if isinstance(d, AbilityDef) and d.passive:
            for op in d.ops:
                if isinstance(op, OpApplyEffect) and op.target == "self":
                    ch.permanent_effects.append(op.effect)


# ====================================================================== scenes & spawning

def _enter_scene(tx: Tx, scene_id: str, point_id: str | None) -> None:
    pt, ctx = tx.pt, tx.ctx
    scene = ctx.scene_def(scene_id)
    m = ctx.map_for(scene)
    first = scene_id not in pt.scenes
    if first:
        ss = SceneState(id=scene_id)
        if m.grid is not None:
            ss.explored = ["0" * m.grid.cols for _ in range(m.grid.rows)]
        pt.scenes[scene_id] = ss
    pt.scene = scene_id
    if first:
        for pl in list(m.objects) + list(scene.placements):
            _instantiate(tx, scene_id, pl)
            tx.apply_npc_state(f"{scene_id}.{pl.id}")
    ss = pt.scenes[scene_id]
    ss.entered = True
    if scene.atmosphere:
        ss.atmosphere = scene.atmosphere[0]
    # place living heroes at the entry point
    cell = None
    if m.grid is not None:
        pts = [p for p in m.points if p.id == point_id] if point_id else []
        if not pts:
            pts = [p for p in m.points if p.kind == "entry"] or [p for p in m.points if p.kind == "spawn"] or list(m.points)
        if pts and pts[0].cell is not None:
            cell = (pts[0].cell.x, pts[0].cell.y)
        else:
            free = [(x, y) for y in range(m.grid.rows) for x in range(m.grid.cols) if m.blocked[y][x] == "."]
            if not free:
                raise EngineReject("bad_map", "the map has no free cell")
            cell = free[0]
    living = [h for h in pt.hero_chars() if h.alive]
    # F07: in lenient mode the party carries its fallen (those with revive attempts left) to the next place, so a
    # revive authorised there can be tried; a body never blocks a cell
    bodies = [h for h in pt.hero_chars() if _carried(pt, h)]
    if cell is not None:
        sp = tx.space(None)
        assert sp is not None
        spots = grid.free_cells_near(sp, cell, len(living))
        if len(spots) < len(living):
            raise EngineReject("bad_map", "not enough free cells at the entry point")
        for h, c in zip(living, spots):
            h.pos = Pos(scene=scene_id, x=c[0], y=c[1])
            sp.occupied.add(c)
        if bodies:
            drop = cell
            if pt.campaign_id == "witches_spoon" and scene_id == "court":
                well = next((c for c in pt.characters.values() if c.ref == "sp.npc.c7.well"), None)
                if well and well.pos.cell():
                    drop = well.pos.cell()
            near_spots = grid.free_cells_near(sp, drop, len(bodies)) or [spots[0] if spots else cell]
            for i, h in enumerate(bodies):
                c = near_spots[min(i, len(near_spots) - 1)]
                h.pos = Pos(scene=scene_id, x=c[0], y=c[1])
    else:
        for h in living + bodies:
            h.pos = Pos(scene=scene_id)
    for h in living:
        tx.explore_around(h)
    tx.log("scene_entered", "all", scene=scene_id, name=scene.name, first=first)
    _refresh_combat(tx)
    tx.arriving, before = True, tx.arriving
    tx.emit("scene_entered", scene=scene_id, first=first)
    tx.arriving = before
    if scene.outcome in ("victory", "defeat", "neutral") and pt.outcome is None:
        if pt.campaign_id == "witches_spoon" and pt.pause and pt.pause.kind == "narrative":
            # Keep the party at dawn until the final shared epilogue has been acknowledged.
            pt.world.setdefault("spoon", {})["ending"] = scene.outcome
            return
        pt.outcome = scene.outcome
        tx.log("outcome", "all", outcome=scene.outcome, reason="terminal_scene", scene=scene_id)


def _instantiate(tx: Tx, scene_id: str, pl: Placement) -> None:
    d = tx.defn(pl.ref)
    ss = tx.pt.scenes[scene_id]
    cell = (pl.cell.x, pl.cell.y) if pl.cell else None
    if isinstance(d, WorldObjectDef):
        state = pl.state or d.initial_state
        if state not in d.states:
            raise EngineReject("bad_reference", f"placement {pl.id} uses an undeclared state")
        ss.objects[pl.id] = ObjectState(id=pl.id, ref=pl.ref, kind="world_object", x=cell[0] if cell else None,
                                        y=cell[1] if cell else None, state=state, contents=list(pl.contents),
                                        hidden=pl.hidden, open_group=pl.open_group)
    elif d.kind in ITEM_KINDS:
        ss.objects[pl.id] = ObjectState(id=pl.id, ref=pl.ref, kind="loose", x=cell[0] if cell else None,
                                        y=cell[1] if cell else None, hidden=pl.hidden)
    elif isinstance(d, (EnemyDef, NpcDef)):
        _spawn_char(tx, scene_id, f"{scene_id}.{pl.id}", d, cell, pl.hidden, pl.id)
    elif isinstance(d, EncounterDef):
        _spawn_encounter(tx, scene_id, d, cell, pl.id, pl.hidden)
    else:
        raise EngineReject("unsupported_mechanic", f"a {d.kind} cannot be placed on a scene")


def _spawn_char(tx: Tx, scene_id: str, cid: str, d: EnemyDef | NpcDef, cell: tuple[int, int] | None,
                hidden: bool, placement: str) -> Character:
    if cid in tx.pt.characters:
        raise EngineReject("bad_reference", f"duplicate character id {cid}")
    body = d.body
    stats = {s: (body.stats.get(s, 0) if body else 0) for s in STATS}  # type: ignore[call-overload]
    max_hp = fx.max_hp_for(tx.ctx, stats, None, body.hp if body else 1) if body else 1
    ch = Character(id=cid, side="enemy" if isinstance(d, EnemyDef) else "npc", name=d.name, ref=d.id,
                   base_stats=stats, hp=max_hp, max_hp=max_hp,  # type: ignore[arg-type]
                   pos=Pos(scene=scene_id, x=cell[0] if cell else None, y=cell[1] if cell else None),
                   abilities=list(body.abilities) if body else [], hidden=hidden, placement=placement)
    _apply_passives(tx, ch)
    tx.pt.characters[cid] = ch
    if ch.side == "enemy":
        tx.pt.enemy_order.append(cid)
    return ch


def _spawn_encounter(tx: Tx, scene_id: str, enc: EncounterDef, near: tuple[int, int] | None, base_id: str,
                     hidden: bool) -> list[str]:
    from app.game.narrative import keep
    members = enc.members_for(tx.pt.party_size())
    total = sum(m.count for m in members)
    spots: list[tuple[int, int] | None]
    prev_scene = tx.pt.scene
    tx.pt.scene = scene_id
    sp = tx.space(None)
    tx.pt.scene = prev_scene
    if sp is not None:
        if near is None:
            raise EngineReject("bad_reference", f"encounter {enc.id} needs a cell on a grid scene")
        found = grid.free_cells_near(sp, near, total)
        if len(found) < total:
            raise EngineReject("no_space", f"not enough free cells for encounter {enc.id}")
        spots = list(found)
    else:
        spots = [None] * total
    out = []
    i = 0
    for m in members:
        d = tx.defn(m.ref)
        if not isinstance(d, (EnemyDef, NpcDef)):
            raise EngineReject("bad_reference", f"encounter member {m.ref} is not a character")
        for _ in range(m.count):
            ch = _spawn_char(tx, scene_id, f"{scene_id}.{base_id}.{i}", d, spots[i], hidden, base_id)
            keep(tx, "spawn", ch.id, None)
            out.append(ch.id)
            i += 1
    tx.log("encounter_spawned", "gm", encounter=enc.id, members=out, scene=scene_id)
    return out


def _in_reach(tx: Tx, foes: list[Character]) -> set[str]:
    """Audit F08: the engaged foes that can still fight — some living hero of this scene can reach or strike them, or
    they can reach or strike a hero, now or after legal moves (``app.game.reach``: changeable geometry such as doors
    counts as passable, ranges are the engine's pure distances, no line of sight). A foe walled off for good from a
    party that has nothing to reach it with is a stand-off, not a fight: it does not hold the party in combat."""
    from app.game import reach
    m = tx.map()
    heroes = [h for h in tx.pt.hero_chars() if h.alive and tx.in_scene(h) and h.pos.cell() is not None]
    if m.grid is None or not heroes:
        return {f.id for f in foes}         # no geometry to judge (or nobody to hold): everything is "here"
    cat = tx.ctx.catalog
    cols, rows, adj = m.grid.cols, m.grid.rows, tx.adjacency()
    objs = [o for o in tx.scene_state().objects.values() if not o.removed and o.x is not None and o.y is not None]
    # F16: a blocker counts as passable only when the party can meet what opening it needs — with the items it
    # holds or can get in the area it can walk to (grown until stable: a key behind a door it opens counts; E2: a
    # key inside a chest counts once the chest can be opened, so a ring of locked chests gives nothing)
    items: set[str] = {r for h in heroes for r in _owned(h)}
    flags: set[str] = set()                 # what an action within reach can still set (a lever on this side of the gate)
    while True:
        solid: set[tuple[int, int]] = set()
        for obj in objs:
            d = cat.defs.get(obj.ref)
            if obj.kind == "world_object" and isinstance(d, WorldObjectDef) and not reach.may_stop_blocking(
                    d, obj.state, _performable(tx, obj, d, items, heroes, flags), _tried_out(tx, obj, d, items, heroes)):
                solid.add((obj.x, obj.y))
        h_cells = reach.flood(cols, rows, m.blocked, adj, [h.pos.cell() for h in heroes],  # type: ignore[misc]
                              solid.__contains__)
        near = _items_near(tx, objs, h_cells, adj, items, heroes, flags)
        known = len(flags)
        flags |= _flags_near(tx, objs, h_cells, adj, items, heroes, flags)
        if near <= items and len(flags) == known:
            break
        items |= near
    unarmed = combat_mod.unarmed(tx).range
    # ranges: what the heroes carry (a weapon still on the floor is not a strike yet — the F08 rule)
    h_range = max(reach.refs_range(cat, [*_owned(h), *h.abilities], unarmed) for h in heroes)
    out: set[str] = set()
    regions: list[set[tuple[int, int]]] = []
    for f in foes:
        c = f.pos.cell()
        if c is None:
            out.add(f.id)
            continue
        if c in h_cells:
            out.add(f.id)                   # the same walkable area as a hero: melee is always possible
            continue
        reg = next((r for r in regions if c in r), None)
        if reg is None:
            reg = reach.flood(cols, rows, m.blocked, adj, [c], solid.__contains__)
            regions.append(reg)
        if reach.sides_meet(cols, rows, adj, h_cells, h_range, reg, reach.foe_range(cat, f.ref, f.abilities)):
            out.add(f.id)
    return out


def _performable(tx: Tx, obj: ObjectState, d: WorldObjectDef, items: set[str], heroes: list[Character],
                 flags: set[str]) -> Callable[[Interaction], bool]:
    """Whether an interaction of a placed object can be performed by somebody here holding ``items``."""
    from app.game import reach
    return lambda it: _holds_here(tx, it.condition, heroes, flags) and reach.interaction_possible(
        it, items, tx.ctx.catalog, _group_for(obj, d, it), it.ops != [] and d.interactions.index(it) in obj.used_ops)


def _holds_here(tx: Tx, c: Condition, heroes: list[Character], flags: set[str]) -> bool:
    """The part of a condition that is not a thing (flags, quests, characteristics): true now, or by a flag an action
    within reach sets (``flags``). What can only come from another scene must not hold the party in a fight here: it
    could neither leave for it nor strike the foe. The fight starts by itself as soon as the way can be opened."""
    if any(not tx.pt.flags.get(f, False) and f not in flags for f in [*([c.flag] if c.flag else []), *c.flags_all]):
        return False
    rest = c.model_copy(update={"flag": None, "flags_all": [], "has_item": None, "has_item_in_group": None})
    return any(_condition_ok(tx, rest, h) for h in heroes)


def _tried_out(tx: Tx, obj: ObjectState, d: WorldObjectDef, items: set[str], heroes: list[Character]) -> frozenset[int]:
    """E2/D34: the risky interactions every hero here has already failed with each suitable tool they carry or can
    still pick up. Until the object changes, nobody may try them again: they no longer open anything."""
    if not obj.attempts:
        return frozenset()
    cat = tx.ctx.catalog
    owned = {r for h in heroes for r in _owned(h)}
    out: set[int] = set()
    for i, it in enumerate(d.interactions):
        if it.check is None:
            continue
        gid = it.check.tool_group
        tools = set(cat.group_members(gid)) if gid and gid in cat.defs else set()

        def left(h: Character, i: int = i, it: Interaction = it, tools: set[str] = tools) -> bool:
            mine = [t for t in _owned(h) if t in tools]
            tries: list[str | None] = [*mine, *sorted((items - owned) & tools)]
            if not mine and not it.check.tool_required:      # type: ignore[union-attr]
                tries.append(None)
            return any(h.id not in obj.attempts.get(attempt_key(i, t), []) for t in tries)

        if not any(left(h) for h in heroes):
            out.add(i)
    return frozenset(out)


def _flags_near(tx: Tx, objs: list[ObjectState], cells: set[tuple[int, int]], adj: str, items: set[str],
                heroes: list[Character], flags: set[str]) -> set[str]:
    """The flags that actions within reach can still set for a party holding ``items``."""
    from app.game import reach
    steps = [(0, 0), *reach._steps(adj)]
    out: set[str] = set()
    for obj in objs:
        d = tx.ctx.catalog.defs.get(obj.ref)
        if not isinstance(d, WorldObjectDef) or not any((obj.x + dx, obj.y + dy) in cells for dx, dy in steps):  # type: ignore[operator]
            continue
        _, doable = reach.outlook(d, obj.state, _performable(tx, obj, d, items, heroes, flags),
                                  _tried_out(tx, obj, d, items, heroes))
        out.update(op.flag for i in doable if i not in obj.used_ops for op in d.interactions[i].ops
                   if op.op == "set_flag" and op.value)
    return out


def _items_near(tx: Tx, objs: list[ObjectState], cells: set[tuple[int, int]], adj: str, items: set[str],
                heroes: list[Character], flags: set[str]) -> set[str]:
    """F16: what the party, holding ``items``, can pick up or take out of something in the area it walks: a loose
    item or a portable object on a walkable cell, the contents of an object it can stand next to when a chain of
    actions somebody can perform opens it (E2: what lies in a chest nobody can open is out of reach), the gifts of
    such an action not granted yet."""
    from app.game import reach
    cat = tx.ctx.catalog
    steps = ((0, 0), (0, -1), (1, 0), (0, 1), (-1, 0)) + (((1, -1), (1, 1), (-1, 1), (-1, -1)) if adj == "chebyshev" else ())
    out: set[str] = set()
    for obj in objs:
        c = (obj.x, obj.y)
        if not any((c[0] + dx, c[1] + dy) in cells for dx, dy in steps):
            continue
        d = cat.defs.get(obj.ref)
        if obj.kind == "loose" or (isinstance(d, WorldObjectDef) and d.portable):
            if c in cells or obj.kind != "loose":
                out.add(obj.ref)
        if isinstance(d, WorldObjectDef):
            states, doable = reach.outlook(d, obj.state, _performable(tx, obj, d, items, heroes, flags),
                                           _tried_out(tx, obj, d, items, heroes))
            if obj.contents and reach.contents_open(d, obj.opened, states, doable):
                out.update(obj.contents)
            for idx in doable:
                if idx not in obj.used_ops:
                    out.update(reach.gifts(cat, d.interactions[idx].ops))
    return out


def _refresh_combat(tx: Tx) -> bool:
    """Engage enemies that are visible; update the combat flag. Returns True if combat just started.
    Audit F08: combat is on only while an engaged enemy can actually fight (``_in_reach``); a stand-off with foes
    nobody can ever reach ends it (logged with ``reason: out_of_reach``) and it starts again as soon as a hero or a
    foe comes within reach (a hero picks up a bow, a party walks into the other area...)."""
    pt = tx.pt
    if pt.scene is None:
        return False
    spotted = []
    for e in pt.enemies():
        if e.alive and not e.engaged and tx.in_scene(e) and not tx.is_secret_char(e):
            e.engaged = True
            tx.log("enemy_spotted", "all", enemy=e.id, name=e.name)
            spotted.append(e)
    engaged = [e for e in pt.enemies() if e.alive and e.engaged and tx.in_scene(e)]
    live = _in_reach(tx, engaged) if engaged else set()
    for e in spotted:
        if e.id not in live:
            tx.log("enemy_out_of_reach", "all", enemy=e.id, name=e.name)
    now = bool(live) or sparring.rivals(pt)
    started = now and not pt.combat
    if now != pt.combat:
        pt.combat = now
        extra = {"reason": "out_of_reach", "enemies": [e.id for e in engaged if not tx.is_secret_char(e)]} \
            if not now and engaged else {}
        tx.log("combat_started" if now else "combat_ended", "all", round=pt.turn.round, **extra)
        tx.emit("combat_started" if now else "combat_ended")
    return started


# ====================================================================== turn flow

def _close_turn(tx: Tx) -> None:
    pt = tx.pt
    cid = pt.turn.active
    tx.end_turn_requested = False
    if cid is None:
        return
    ch = pt.characters[cid]
    if ch.alive:
        fx.end_of_turn(tx, ch)
    tx.log("turn_ended", "gm" if tx.is_secret_char(ch) else "all", character=cid, round=pt.turn.round)
    tx.turn_counted = True              # an event that strikes now (pool «every turn») is not skipped by a countdown
    tx.emit("turn_ended", character=cid)
    tx.turn_counted = False
    pt.turn.last = cid
    pt.turn.active = None
    pt.turn.movement_left = 0
    pt.turn.acted = False


def _check_outcome(tx: Tx) -> bool:
    pt = tx.pt
    if pt.outcome is not None:
        return True
    if pt.heroes and not any(h.alive for h in pt.hero_chars()):
        if pt.campaign_id == "witches_spoon":
            pt.pause = None  # no survivor can acknowledge the cost of the final pull
        pt.outcome = "defeat"
        pt.pending = None
        tx.log("outcome", "all", outcome="defeat", reason="all_heroes_dead")
        tx.emit("outcome", outcome="defeat")
        return True
    return False


def _next_actor(tx: Tx, last: str | None, side: str) -> str | None:
    """Pick the next character in the fixed order; rolls the round over when needed."""
    pt = tx.pt
    heroes = sparring.order(pt)
    if sparring.opening(pt):
        side = "none"                       # a bout of a training fight starts with a round of its own
    if side == "heroes":
        idx = heroes.index(last) + 1 if last in heroes else 0
        for h in heroes[idx:]:
            if pt.characters[h].alive:
                pt.turn.side = "heroes"
                return h
        if pt.combat:
            for e in pt.enemies():
                if e.alive and e.engaged and tx.in_scene(e):
                    pt.turn.side = "enemies"
                    return e.id
    elif side == "enemies" and pt.combat:   # F08: a stand-off ended the fight — the remaining foes do not act
        order = pt.enemy_order
        idx = order.index(last) + 1 if last in order else 0
        for eid in order[idx:]:
            e = pt.characters[eid]
            if e.alive and e.engaged and tx.in_scene(e):
                pt.turn.side = "enemies"
                return eid
    pt.turn.round += 1
    pt.turn.side = "heroes"
    tx.log("round_started", "all", round=pt.turn.round)
    tx.emit("round_started", round=pt.turn.round)
    for h in heroes:
        if pt.characters[h].alive:
            return h
    # a round_started listener (world event, hazard) may have killed the last hero just now
    if _check_outcome(tx):
        return None
    raise EngineReject("internal", "no living hero")   # guarded by _check_outcome


def _advance(tx: Tx) -> None:
    """Run turn transitions until someone must give input (hero, physical check, manual enemy, pause, outcome)."""
    pt = tx.pt
    steps = 0
    while True:
        steps += 1
        if steps > MAX_AUTO_STEPS:
            raise RuntimeError("turn advance did not converge (engine invariant broken)")
        if sparring.settle(tx):
            _refresh_combat(tx)
        if _check_outcome(tx) or pt.pause is not None or pt.pending is not None:
            return
        nxt = _next_actor(tx, pt.turn.last, pt.turn.side)
        if nxt is None:                      # the outcome was decided while rolling the round over
            return
        if _begin_turn(tx, nxt) == "wait":
            return
        _refresh_combat(tx)


def _apply_control_request(tx: Tx) -> None:
    ec = tx.pt.enemy_control
    if ec.requested is not None:
        if ec.requested != ec.mode:
            ec.mode = ec.requested
            tx.log("enemy_control", "all", mode=ec.mode)
        ec.requested = None


def _begin_turn(tx: Tx, cid: str) -> Literal["wait", "spent"]:
    pt = tx.pt
    ch = pt.characters[cid]
    pt.turn.active = cid
    pt.turn.acted = False
    pt.turn.movement_left = 0
    _apply_control_request(tx)          # safe boundary for the GM's auto/manual switch
    aud = "gm" if tx.is_secret_char(ch) else "all"
    tx.log("turn_started", aud, character=cid, round=pt.turn.round, side=pt.turn.side)
    sparring.counted(pt)
    fx.start_of_turn(tx, ch)
    if not ch.alive or sparring.over(pt):
        _close_turn(tx)
        return "spent"
    stun = next((s for s in ch.debuffs.values() if s.control == "stun"), None)
    if stun is not None:
        eff = fx._effect(tx.ctx, stun.ref)
        target = tx.ctx.ruleset.target(eff.exit_check or "normal")
        stat = tx.ctx.ruleset.statuses.stun_exit_stat
        pc = combat_mod.start_check(tx, ch, "stun_exit", stat, target, 0, {"canonical": stun.canonical})
        if pc is not None:
            return "wait"               # physical hero: the exit check waits for the dice; the turn is spent after it
        _close_turn(tx)
        return "spent"
    pt.turn.movement_left = fx.movement(tx.ctx, ch)
    tx.emit("turn_started", character=cid)
    if pt.pause is not None:
        return "wait"
    if ch.side == "enemy":
        if pt.enemy_control.mode == "auto":
            enemy_ai.take_turn(tx, ch)
            if pt.pending is None and pt.turn.active == cid:
                _close_turn(tx)
            return "spent"
        return "wait"
    return "wait"


def _stun_cont(tx: Tx, pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    ch = tx.pt.characters[pc.hero]
    if success and pc.context.get("canonical") in ch.debuffs:
        fx.remove_status(tx, ch, pc.context["canonical"], "exit_check")


combat_mod.register_check_kind("stun_exit", _stun_cont)


# ====================================================================== hero commands

def _h_end_turn(tx: Tx, cmd: EndTurnCmd) -> None:
    _require_turn(tx, cmd.hero)
    tx.log("end_turn", "all", hero=cmd.hero)
    tx.request_end_turn(cmd.hero)


def _h_move(tx: Tx, cmd: MoveCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    # The path is planned on what the player can see (the same space as legal_moves), so a displayed
    # cell is never refused because of something unseen; the walk then bumps into unseen blockers.
    sp = tx.space(ch.id, include_hidden=False)
    full = tx.space(ch.id)
    if sp is None or full is None:
        raise EngineReject("no_grid", "this scene has no grid; movement is narrative")
    start = ch.pos.cell()
    assert start is not None
    goal = (cmd.x, cmd.y)
    if tx.pt.turn.movement_left <= 0:
        raise EngineReject("no_movement", "no movement left this turn")
    # D26: say exactly why a visible destination is refused (wall / object in its blocking state / someone there)
    if not sp.static_free(goal):
        raise EngineReject("wall", "that cell is not walkable")
    if goal in sp.blocked_objects:
        raise EngineReject("object_blocks", "an object blocks that cell in its current state")
    if goal in sp.occupied:
        raise EngineReject("occupied", "someone is standing there")
    path = grid.find_path(sp, start, goal, tx.pt.turn.movement_left)
    if path is None:
        raise EngineReject("unreachable", "that cell cannot be reached with the remaining movement")
    walked = [start]
    stop_reason = None
    for cell in path:
        if not full.passable(cell):
            _reveal_blocker(tx, cell)
            stop_reason = "blocked"
            break
        trap = _trap_at(tx, cell)
        if trap is not None:
            if _detect_trap(tx, ch, trap):
                stop_reason = "trap_detected"
                break
        ch.pos = Pos(scene=ch.pos.scene, x=cell[0], y=cell[1])
        tx.pt.turn.movement_left -= 1
        walked.append(cell)
        tx.explore_around(ch)
        if trap is not None:
            _fire_trap(tx, ch, trap)
            tx.pt.turn.movement_left = 0
            stop_reason = "trap"
            break
        sig = None
        for fn in tx.ctx.hooks.move_step:
            sig = fn(tx, ch, cell) or sig
        tx.emit("moved_step", character=ch.id, cell=list(cell))
        if sig is not None and sig.stop:
            tx.pt.turn.movement_left = 0
            stop_reason = sig.reason
            if sig.end_turn:
                tx.interrupt_turn(sig.reason)
            break
        if _refresh_combat(tx):
            stop_reason = "enemy_spotted"
            break
        if tx.pt.pause is not None or not ch.alive:
            stop_reason = "pause" if ch.alive else "dead"
            break
    tx.log("moved", "all", hero=ch.id, path=[list(c) for c in walked], stopped=stop_reason,
           movement_left=tx.pt.turn.movement_left)


def _reveal_blocker(tx: Tx, cell: tuple[int, int]) -> None:
    """Bumping into something unseen reveals it (an ambusher or a hidden door/obstacle)."""
    for c in tx.pt.characters.values():
        if c.alive and tx.in_scene(c) and c.pos.cell() == cell:
            c.hidden = False
            ss = tx.scene_state()
            if ss.explored:
                row = list(ss.explored[cell[1]])
                row[cell[0]] = "1"
                ss.explored[cell[1]] = "".join(row)
            tx.log("bumped", "all", x=cell[0], y=cell[1], character=c.id)
    for o in tx.scene_state().objects.values():
        if not o.removed and (o.x, o.y) == cell and o.hidden:
            o.hidden = False
            tx.log("bumped", "all", x=cell[0], y=cell[1], object=o.id)


def _trap_at(tx: Tx, cell: tuple[int, int]) -> ObjectState | None:
    for obj in tx.scene_state().objects.values():
        if obj.removed or (obj.x, obj.y) != cell or obj.kind != "world_object":
            continue
        d = tx.ctx.catalog.defs.get(obj.ref)
        if isinstance(d, WorldObjectDef) and d.subtype == "trap" and obj.state not in ("disarmed", "triggered"):
            return obj
    return None


def _detect_trap(tx: Tx, ch: Character, trap: ObjectState) -> bool:
    """Passive system check (always digital, not a hero action, never ends the turn)."""
    d = tx.ctx.catalog.get(trap.ref)
    assert isinstance(d, WorldObjectDef)
    if not trap.hidden or d.trap_detect is None:
        return False
    eff = fx.effective_stats(tx.ctx, ch)
    faces = tx.roll(tx.ctx.ruleset.dice.count, tx.ctx.ruleset.dice.sides)
    total = sum(faces) + eff.get(d.trap_detect.stat, 0)
    target = tx.ctx.ruleset.target(d.trap_detect.difficulty)
    ok = combat_mod.passes(tx.ctx.ruleset, faces, total, target)
    tx.log("trap_detect", f"hero:{ch.id}", hero=ch.id, faces=faces, total=total, target=target, success=ok)
    if ok:
        trap.hidden = False
        tx.log("trap_found", "all", hero=ch.id, object=trap.id, x=trap.x, y=trap.y)
    return ok


def _fire_trap(tx: Tx, ch: Character, trap: ObjectState) -> None:
    d = tx.ctx.catalog.get(trap.ref)
    assert isinstance(d, WorldObjectDef)
    trap.hidden = False
    if "triggered" in d.states:
        trap.state = "triggered"
    tx.log("trap_triggered", "all", hero=ch.id, object=trap.id, x=trap.x, y=trap.y)
    ops = list(d.trap)
    if d.trap_save is not None:
        # system-digital save of whoever triggered it (not an action: never ends the turn by itself)
        eff = fx.effective_stats(tx.ctx, ch)
        faces = tx.roll(tx.ctx.ruleset.dice.count, tx.ctx.ruleset.dice.sides)
        total = sum(faces) + eff.get(d.trap_save.stat, 0)
        target = tx.ctx.ruleset.target(d.trap_save.difficulty)
        saved = combat_mod.passes(tx.ctx.ruleset, faces, total, target)
        tx.log("trap_save", "all", character=ch.id, object=trap.id, stat=d.trap_save.stat, faces=faces,
               total=total, target=target, success=saved)
        if saved:
            ops = [o for o in ops if o.op == "end_turn"]   # harm avoided; a prepared interrupt still applies
    if ops:
        # a trap must never refuse the step that set it off: with an op the engine cannot run (an op target «area» in an
        # older published version) the hero could not enter the cell at all and a corridor was closed for good
        from app.game.world_ops import preflight
        cell = (trap.x, trap.y) if trap.x is not None and trap.y is not None else None
        reason = preflight(tx, ops, None, ch, cell)
        if reason is None or reason == "spawn_limit":       # the limit is for world events; an alarm trap always calls
            fx.apply_ops(tx, ops, None, ch, trap.id, cell, say=f"w:{trap.ref}")
        else:
            tx.log("world_refused", "gm", origin=trap.id, reason=reason)


def _scene_object(tx: Tx, obj_id: str, ch: Character) -> ObjectState:
    obj = tx.scene_state().objects.get(obj_id)
    if obj is None or tx.is_secret_obj(obj):       # F05: an unseen object is refused like a missing one
        raise EngineReject("unknown_object", "no such object here")
    if obj.x is not None and tx.distance(ch.pos.cell(), (obj.x, obj.y)) > 1:  # type: ignore[arg-type]
        raise EngineReject("too_far", "the object is not adjacent")
    return obj


def _select_interaction(tx: Tx, ch: Character, obj: ObjectState, d: WorldObjectDef,
                        action: str) -> tuple[int, Interaction]:
    """The interaction a hero would perform now, or the EngineReject explaining why not (read-only)."""
    cands = [(i, it) for i, it in enumerate(d.interactions) if it.action == action]
    if not cands:
        raise EngineReject("no_such_action", f"'{action}' is not possible here")
    every = cands
    cands = [(i, it) for i, it in cands if (not it.from_states or obj.state in it.from_states)
             and (it.to_state is None or it.to_state != obj.state) and not _spent_once(obj, i, it)]
    if not cands:
        if any((it.to_state is not None and it.to_state == obj.state) or _spent_once(obj, i, it) for i, it in every):
            # P8: the action already did what it does here (a used campfire, an opened door): say so
            raise EngineReject("already_done", f"'{action}' has already been done here")
        raise EngineReject("not_available", f"'{action}' is not possible in the current state")
    reason = None
    for i, it in cands:
        if not _condition_ok(tx, it.condition, ch):
            reason = reason or ("condition_unmet", "a requirement is not met")
            continue
        if it.ops and i not in obj.used_ops and fx.plan_removals(tx, list(it.ops), ch)[1] is not None:
            # F03: the action hands something over (remove_item) that the hero does not carry: like a has_item
            reason = reason or ("condition_unmet", "a requirement is not met")
            continue
        grp = _group_for(obj, d, it)
        if grp and not _held_from_group(tx, ch, grp):
            reason = reason or ("needs_key", "you need a matching key")
            continue
        if it.check and it.check.tool_required and it.check.tool_group and not _held_from_group(tx, ch, it.check.tool_group):
            reason = reason or ("needs_tool", "you need a suitable tool")
            continue
        if it.check is not None:
            if ch.id in obj.attempts.get(attempt_key(i, _tool_for(tx, ch, obj, i, it)), []):
                reason = reason or ("already_tried", "you already tried this here")
                continue
        return i, it
    assert reason is not None
    raise EngineReject(*reason)


# U11: an action that changes no state of its object is done once per object when it granted something (its ops
# are spent) or when it is by nature one-time (searching a kennel, forcing a lid): the second try is refused as
# already_done by the server, whatever the client shows. Reading, talking and travelling stay repeatable (the same
# text / way again, nothing granted twice); a plain «use»/«pull» without ops stays repeatable — a device that only
# drives the scene's own triggers (each trigger keeps its own «once»).
REPEATABLE_ACTIONS = frozenset({"read", "talk", "travel"})
ONE_TIME_ACTIONS = frozenset({"search", "take", "force", "pick_lock", "unlock", "disarm"})


def _spent_once(obj: ObjectState, idx: int, it: Interaction) -> bool:
    if it.to_state is not None or it.action in REPEATABLE_ACTIONS or idx not in obj.used_ops:
        return False
    return bool(it.ops) or it.action in ONE_TIME_ACTIONS


def _h_interact(tx: Tx, cmd: InteractCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    obj = _scene_object(tx, cmd.object, ch)
    d = tx.ctx.catalog.get(obj.ref)
    if not isinstance(d, WorldObjectDef):
        raise EngineReject("no_such_action", "nothing to do with that except taking it")
    chosen = _select_interaction(tx, ch, obj, d, cmd.action)
    idx, it = chosen
    if cmd.action == "travel":
        _travel_from_object(tx, ch, obj)
        return
    if it.check is not None:
        bonus = 0
        tool = _tool_for(tx, ch, obj, idx, it)
        if tool:
            td = tx.ctx.catalog.get(tool)
            bonus = td.bonus if isinstance(td, ToolDef) else 0
        key = attempt_key(idx, tool)
        if ch.id in obj.attempts.get(key, []):
            raise EngineReject("already_tried", "you already tried this here; it needs another way, tool or hero")
        if tool:
            td = tx.ctx.catalog.get(tool)
            if isinstance(td, ToolDef) and td.consumed_on_use:
                ch.inventory.remove(tool)
                tx.log("item_used_up", f"hero:{ch.id}", hero=ch.id, item=tool)
        tx.log("interact_attempt", "all", hero=ch.id, object=obj.id, action=cmd.action)
        combat_mod.start_check(tx, ch, "interact", it.check.stat, tx.ctx.ruleset.target(it.check.difficulty), bonus,
                               {"object": obj.id, "interaction": idx, "scene": tx.pt.scene, "attempt": key})
        return
    _interaction_success(tx, ch, obj, d, it)


def _tool_for(tx: Tx, ch: Character, obj: ObjectState, idx: int, it: Interaction) -> str | None:
    """The tool this hero would use for a risky interaction: the first suitable one that has not failed here yet
    (D34: «another tool» is another try, also when both are in the same pack), else the first one held."""
    gid = it.check.tool_group if it.check is not None else None
    if not gid:
        return None
    first = _held_from_group(tx, ch, gid)
    members = set(tx.ctx.catalog.group_members(gid))
    return next((t for t in _owned(ch) if t in members and ch.id not in obj.attempts.get(attempt_key(idx, t), [])), first)


def _group_for(obj: ObjectState, d: WorldObjectDef, it: Interaction) -> str | None:
    """A placement's open_group overrides the group of its unlock/open interactions (those that declare a group;
    if the definition declares none at all, it applies to every unlock/open interaction)."""
    if obj.open_group and it.action in ("unlock", "open"):
        if it.open_group is not None or not any(x.open_group for x in d.interactions):
            return obj.open_group
    return it.open_group


def _visible_situation(tx: Tx, ch: Character, skip: str) -> dict[str, tuple[str, frozenset[str]]]:
    """What a player can notice about the other objects of the scene: state and which actions are open to them now
    (conditions met). Hidden/removed objects are ignored (no spoilers)."""
    sc = tx.pt.scenes.get(tx.pt.scene or "")
    out: dict[str, tuple[str, frozenset[str]]] = {}
    for oid, o in (sc.objects.items() if sc else ()):
        if oid == skip or tx.is_secret_obj(o) or o.kind == "loose":
            continue
        od = tx.ctx.catalog.defs.get(o.ref)
        if not isinstance(od, WorldObjectDef):
            continue
        acts = frozenset(i.action for i in od.interactions if (not i.from_states or o.state in i.from_states)
                         and _condition_ok(tx, i.condition, ch))
        out[oid] = (o.state, acts)
    return out


def _interaction_success(tx: Tx, ch: Character, obj: ObjectState, d: WorldObjectDef, it: Interaction) -> None:
    situation = _visible_situation(tx, ch, obj.id)       # D30: to report what visibly changed
    first_log = len(tx.logs)
    grp = _group_for(obj, d, it)
    if it.consumes_key and grp:
        key = _held_from_group(tx, ch, grp)
        if key and key in ch.inventory:
            ch.inventory.remove(key)
            tx.log("item_used_up", f"hero:{ch.id}", hero=ch.id, item=key)
    old = obj.state
    if it.to_state:
        obj.state = it.to_state
    if obj.state != old:
        obj.attempts.clear()            # a meaningful change of the situation: earlier failed tries no longer count
    if it.action in ("open", "search"):
        obj.opened = True
    elif it.action == "close":
        obj.opened = False
    found = list(obj.contents) if it.action in ("open", "search") and _container_open(d, obj) else None
    tx.log("interacted", "all", hero=ch.id, object=obj.id, action=it.action, from_state=old, state=obj.state,
           **({"found": found} if found is not None else {}))
    took = False
    if it.action == "take":
        took = bool(d.portable or obj.contents)     # P8: taking something is a visible result in itself
        if d.portable:
            obj.removed = True
            tx.give_item(ch, obj.ref, obj.id, told=True)
        elif obj.contents:                      # 'take' on a container takes everything inside
            taking = list(obj.contents)
            obj.contents.clear()
            obj.looted = True
            for item in taking:
                tx.give_item(ch, item, obj.id)
    idx = d.interactions.index(it)
    if it.ops and idx not in obj.used_ops:      # the ops of one interaction are granted once
        obj.used_ops.append(idx)
        fx.apply_ops(tx, list(it.ops), ch, ch, obj.id, (obj.x, obj.y) if obj.x is not None else None)  # type: ignore[arg-type]
    elif it.to_state is None and it.action in ONE_TIME_ACTIONS and idx not in obj.used_ops:
        obj.used_ops.append(idx)                # U11: a search is done once even when it finds nothing
    tx.emit("object_interacted", hero=ch.id, object=obj.id, action=it.action, state=obj.state)
    # D24/D30: tell the table what actually happened — other objects that changed or opened up, or that nothing
    # visible happened (no object ids of hidden things, no flag names)
    after = _visible_situation(tx, ch, obj.id)
    changed = sorted(o for o in after if o in situation and after[o] != situation[o])
    mine = [e for e in tx.logs[first_log:] if e.kind not in ("interacted", "item_used_up") and e.audience == "all"]
    # a heal that restored nothing (health already full) is not an effect: the result names who was already full
    hp_full = sorted({str(e.data.get("target")) for e in mine if e.kind == "heal" and not e.data.get("amount")})
    effects = [e.kind for e in mine if not (e.kind == "heal" and not e.data.get("amount"))]
    tx.log("interaction_result", "all", hero=ch.id, object=obj.id, action=it.action, changed=changed,
           effects=sorted(set(effects)), **({"hp_full": hp_full} if hp_full else {}),
           **({"text": it.text} if it.text else {}),
           nothing_visible=(not changed and not effects and obj.state == old and not found and not took and not hp_full
                            and not it.text))


def _interact_cont(tx: Tx, pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    ch = tx.pt.characters[pc.hero]
    ss = tx.pt.scenes[pc.context["scene"]]
    obj = ss.objects[pc.context["object"]]
    d = tx.ctx.catalog.get(obj.ref)
    assert isinstance(d, WorldObjectDef)
    it = d.interactions[pc.context["interaction"]]
    if success:
        _interaction_success(tx, ch, obj, d, it)
    else:
        key = pc.context.get("attempt") or attempt_key(pc.context["interaction"], None)
        obj.attempts.setdefault(key, [])
        if ch.id not in obj.attempts[key]:
            obj.attempts[key].append(ch.id)
        # U32: the failure says what it means (the author's text), and that another hero / tool / way may still work
        tx.log("interact_failed", "all", hero=ch.id, object=obj.id, action=it.action,
               **({"text": it.fail_text} if it.fail_text else {}))


def attempt_key(idx: int, tool: str | None) -> str:
    return f"{idx}:{tool or '-'}"


combat_mod.register_check_kind("interact", _interact_cont)


def _container_open(d: WorldObjectDef, obj: ObjectState) -> bool:
    """D07: physical access follows the CURRENT state. With an open interaction the contents are reachable only in a
    state an 'open' leads to (closing takes them out of reach again); a search-only object (a bookshelf) is
    reachable once searched; an object with neither is always reachable. Knowing the contents is not access."""
    opens = [it for it in d.interactions if it.action == "open"]
    if opens:
        states = {it.to_state for it in opens if it.to_state}
        return obj.state in states if states else obj.opened
    searches = [it for it in d.interactions if it.action == "search"]
    if searches:
        states = {it.to_state for it in searches if it.to_state}
        return obj.opened or (obj.state in states if states else False)
    return True


container_open = _container_open


def _item_names(tx: Tx, refs: list[str]) -> dict[str, str]:
    """UX audit: the journal says WHAT was taken (catalog names of the pinned version, never a raw id)."""
    out: dict[str, str] = {}
    for r in refs:
        d = tx.ctx.catalog.defs.get(r)
        name = getattr(d, "name", None)
        if isinstance(name, str) and name:
            out[r] = name
    return out


def _h_take_item(tx: Tx, cmd: TakeItemCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    obj = _scene_object(tx, cmd.object, ch)
    if obj.kind == "loose":
        if cmd.item not in (None, obj.ref):
            raise EngineReject("no_such_item", "that item is not here")
        obj.removed = True
        tx.log("item_taken", "all", hero=ch.id, object=obj.id, items=[obj.ref], item_names=_item_names(tx, [obj.ref]))
        tx.give_item(ch, obj.ref, obj.id, told=True)
        return
    d = tx.ctx.catalog.get(obj.ref)
    assert isinstance(d, WorldObjectDef)
    if not _container_open(d, obj):
        raise EngineReject("closed", "open it first")
    if not obj.contents:
        raise EngineReject("empty", "there is nothing inside")
    if cmd.item is not None and cmd.item not in obj.contents:
        raise EngineReject("no_such_item", "that item is not inside")
    taking = [cmd.item] if cmd.item is not None else list(obj.contents)
    for it in taking:
        obj.contents.remove(it)
    if not obj.contents:
        obj.looted = True
    tx.log("item_taken", "all", hero=ch.id, object=obj.id, count=len(taking), items=taking,
           item_names=_item_names(tx, taking))
    for it in taking:
        tx.give_item(ch, it, obj.id, told=True)


def _consume(tx: Tx, ch: Character, item: str) -> None:
    ch.inventory.remove(item)
    sparring.used_up(tx.pt, ch, item)
    tx.log("item_used_up", f"hero:{ch.id}", hero=ch.id, item=item)


def _target_in_range(tx: Tx, user: Character, target_kind: str, target_id: str | None, rng: int) -> Character | None:
    if target_kind == "self":
        return user
    if target_kind == "party":
        return None
    if target_kind in ("area", "object"):
        raise EngineReject("unsupported_mechanic", f"target '{target_kind}' is not supported by the engine yet")
    if target_id is None:
        raise EngineReject("target_required", "choose a target")
    if target_id == user.id:
        t = user
    elif user.side == "hero":
        t = _visible_target(tx, target_id)          # players only target what they can see
    else:
        t = tx.char(target_id)                      # enemies/NPCs know where their allies and foes are
        if not t.alive or not tx.in_scene(t):
            raise EngineReject("invalid_target", "the target is not here")
    if sparring.watches(tx.pt, t.id):
        raise EngineReject("invalid_target", "they stand beside the ring")
    if target_kind == "enemy" and not sparring.against(tx.pt, user, t):
        raise EngineReject("invalid_target", "that is not an enemy")
    if target_kind == "ally" and sparring.against(tx.pt, user, t):
        raise EngineReject("invalid_target", "that is not an ally")
    if tx.distance(user.pos.cell(), t.pos.cell()) > max(1, rng):
        raise EngineReject("out_of_range", "the target is out of range")
    return t


def _h_use_item(tx: Tx, cmd: UseItemCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    if cmd.item not in ch.inventory:
        raise EngineReject("no_such_item", "you do not carry that")
    d = tx.defn(cmd.item)
    if not isinstance(d, ConsumableDef):
        raise EngineReject("not_usable", "that item cannot be used like this")
    if d.attack is not None:
        if cmd.target is None:
            raise EngineReject("target_required", "choose a target")
        t = _visible_target(tx, cmd.target)
        if not sparring.against(tx.pt, ch, t):
            raise EngineReject("invalid_target", "attack items target enemies")
        if sparring.armed(tx.pt, ch.id):
            raise EngineReject("ring_weapon", "only the training weapon strikes in the ring")
        if tx.distance(ch.pos.cell(), t.pos.cell()) > d.attack.range:
            raise EngineReject("out_of_range", "the target is out of range")
        _consume(tx, ch, cmd.item)
        tx.emit("item_used", hero=ch.id, item=cmd.item, target=t.id)
        combat_mod.attack_check(tx, ch, t, d.attack, cmd.item, list(d.ops))
        return
    target = _target_in_range(tx, ch, d.target, cmd.target, d.range)
    _refuse_idle(tx, d, ch, target)
    _consume(tx, ch, cmd.item)
    tx.log("item_used", "all", hero=ch.id, item=cmd.item, target=target.id if target else None, rolls=d.risk_check is not None)
    tx.emit("item_used", hero=ch.id, item=cmd.item, target=target.id if target else None)
    if d.risk_check is not None:
        combat_mod.start_check(tx, ch, "use_item", d.risk_check.stat, tx.ctx.ruleset.target(d.risk_check.difficulty),
                               0, {"item": cmd.item, "target": target.id if target else None})
        return
    fx.apply_ops(tx, list(d.ops), ch, target, cmd.item)


def _use_item_cont(tx: Tx, pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    ch = tx.pt.characters[pc.hero]
    d = tx.ctx.catalog.get(pc.context["item"])
    assert isinstance(d, ConsumableDef)
    target = tx.pt.characters.get(pc.context.get("target") or "")
    if not pc.context.get("risk_only"):          # the risk of an attack item: its effect was the attack itself
        fx.apply_ops(tx, list(d.ops), ch, target, d.id)
    if not success and d.risk:
        fx.apply_ops(tx, list(d.risk), ch, target, d.id)


combat_mod.register_check_kind("use_item", _use_item_cont)


def _equip(tx: Tx, ch: Character, item: str, log: bool = True) -> None:
    if item not in ch.inventory:
        raise EngineReject("no_such_item", "you do not carry that")
    d = tx.defn(item)
    if isinstance(d, WeaponDef):
        slot = "weapon"
        if ch.class_id:
            cls = tx.ctx.catalog.get(ch.class_id)
            if isinstance(cls, ClassDef) and d.category not in cls.weapon_categories:
                raise EngineReject("class_restriction", "your class cannot use this weapon")
        if d.two_handed and ch.equipped.get("shield"):
            ch.inventory.append(ch.equipped["shield"])  # type: ignore[arg-type]
            ch.equipped["shield"] = None
    elif isinstance(d, GearDef):
        slot = d.slot
        w = ch.equipped.get("weapon")
        if slot == "shield" and w:
            wd = tx.ctx.catalog.get(w)
            if isinstance(wd, WeaponDef) and wd.two_handed:
                raise EngineReject("two_handed", "a two-handed weapon leaves no hand for a shield")
    else:
        raise EngineReject("not_equippable", "that item cannot be equipped")
    ch.inventory.remove(item)
    old = ch.equipped.get(slot)  # type: ignore[call-overload]
    if old:
        ch.inventory.append(old)
    ch.equipped[slot] = item  # type: ignore[index]
    if log:
        tx.log("equipped", "all", hero=ch.id, slot=slot, item=item, replaced=old)


def _h_equip(tx: Tx, cmd: EquipCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    _equip(tx, ch, cmd.item)


def _h_unequip(tx: Tx, cmd: UnequipCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    item = ch.equipped.get(cmd.slot)
    if not item:
        raise EngineReject("slot_empty", "nothing equipped there")
    ch.equipped[cmd.slot] = None
    ch.inventory.append(item)
    tx.log("unequipped", "all", hero=ch.id, slot=cmd.slot, item=item)


def hero_attack(tx: Tx, ch: Character, unarmed: bool = False):
    w = ch.equipped.get("weapon")
    if w and not unarmed:
        d = tx.ctx.catalog.get(w)
        if isinstance(d, WeaponDef):
            return d.attack, w
    return combat_mod.unarmed(tx), "unarmed"


def _h_attack(tx: Tx, cmd: AttackCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    t = _visible_target(tx, cmd.target)
    if t.side != "enemy" and not sparring.rival(tx.pt, ch, t):
        raise EngineReject("invalid_target", "only enemies can be attacked")
    if cmd.unarmed and sparring.armed(tx.pt, ch.id):
        raise EngineReject("ring_weapon", "only the training weapon strikes in the ring")
    atk, origin = hero_attack(tx, ch, cmd.unarmed)
    if tx.distance(ch.pos.cell(), t.pos.cell()) > atk.range:
        raise EngineReject("out_of_range", "the target is out of range")
    tx.log("attack", "all", attacker=ch.id, target=t.id, weapon=origin)
    combat_mod.attack_check(tx, ch, t, atk, origin)


def use_ability(tx: Tx, ch: Character, ability: str, target_id: str | None) -> None:
    """Shared by heroes (use_ability) and enemies (AI / GM enemy_act)."""
    if ability not in ch.abilities:
        raise EngineReject("unknown_ability", "this character does not have that ability")
    d = tx.defn(ability)
    if not isinstance(d, AbilityDef):
        raise EngineReject("bad_reference", "not an ability")
    if d.passive:
        raise EngineReject("passive", "a passive property is always active")
    _check_ability_context(tx.pt, tx.ctx, d)
    if ch.cooldowns.get(ability, 0) > 0:
        raise EngineReject("cooldown", "the ability is not ready")
    if fx.silenced(tx.ctx, ch, d):
        raise EngineReject("silenced", "silenced characters cannot use abilities")
    if d.attack is not None:
        if target_id is None:
            raise EngineReject("target_required", "choose a target")
        t = _visible_target(tx, target_id) if ch.side == "hero" else tx.char(target_id)
        if not t.alive or not sparring.against(tx.pt, ch, t) or sparring.watches(tx.pt, t.id):
            raise EngineReject("invalid_target", "that is not an enemy")
        if sparring.armed(tx.pt, ch.id):
            raise EngineReject("ring_weapon", "only the training weapon strikes in the ring")
        if tx.distance(ch.pos.cell(), t.pos.cell()) > d.attack.range:
            raise EngineReject("out_of_range", "the target is out of range")
        _set_cooldown(ch, d)
        tx.log("ability", "all", user=ch.id, ability=ability, target=t.id, rolls=True)
        combat_mod.attack_check(tx, ch, t, d.attack, ability, list(d.ops))
        return
    target = _target_in_range(tx, ch, d.target, target_id, d.range)
    _refuse_idle(tx, d, ch, target)
    _set_cooldown(ch, d)
    # an enemy may help an ally nobody has found yet: the players see the deed, not whom it was for (like its ``heal``)
    shown = target if target is not None and not tx.is_secret_char(target) else None
    # ``rolls``: whether dice decide, even when nobody at the table sees them. A deed is not a success until something says so
    tx.log("ability", "all", user=ch.id, ability=ability, target=shown.id if shown else None, rolls=d.check is not None)
    if d.check is not None:
        combat_mod.start_check(tx, ch, "ability", d.check.stat, tx.ctx.ruleset.target(d.check.difficulty), 0,
                               {"ability": ability, "target": target.id if target else None})
        return
    fx.apply_ops(tx, list(d.ops), ch, target, ability)


IDLE = {"full_health": "health is full already", "nobody_hurt": "nobody is hurt", "nothing_to_lift": "there is nothing it can lift",
        "no_need": "health is full and there is nothing to lift"}


def _refuse_idle(tx: Tx, d: AbilityDef | ConsumableDef, ch: Character, target: Character | None) -> None:
    """B5.3: a help that would change nothing is not confirmed: the cooldown, the thing and the turn stay. The same words
    (``fx.idle``) stand beforehand on the button, so what is offered and what is accepted cannot part."""
    if (why := fx.idle(tx, list(d.ops), ch, target)) is not None:
        raise EngineReject(why, IDLE[why])


def _helped(tx: Tx, ch: Character) -> list[Character]:
    """Whom a help for one's own side may be meant for here (the rule of ``_target_in_range`` without the distance)."""
    pt = tx.pt
    return [c for h in pt.heroes if (c := pt.characters[h]).alive and tx.in_scene(c) and not sparring.watches(pt, h)
            and (h == ch.id or not sparring.against(pt, ch, c))]


def _idle_for(tx: Tx, d: AbilityDef | ConsumableDef, ch: Character) -> str | None:
    """Before a target is chosen: would it do nothing, whoever it is used on?"""
    if d.attack is not None or d.target not in ("self", "ally", "party") or ch.side != "hero" or not ch.alive:
        return None
    if d.target != "ally":
        return fx.idle(tx, list(d.ops), ch, ch if d.target == "self" else None)
    whys = [fx.idle(tx, list(d.ops), ch, c) for c in _helped(tx, ch)]
    return None if not whys or None in whys else "nobody_hurt" if len(whys) > 1 and whys[0] == "full_health" else whys[0]


def _check_ability_context(pt: Playthrough, ctx: EngineContext, d: AbilityDef) -> None:
    """D15: an exploration ability is not usable in combat; a combat ability outside combat only when it attacks an
    enemy (that deliberately opens the encounter, like a plain attack), never as a free out-of-combat buff."""
    c = ability_context(d, ctx.catalog)
    if c == "exploration" and pt.combat:
        raise EngineReject("wrong_context", "this ability is used outside combat")
    if c == "combat" and not pt.combat and d.attack is None:
        raise EngineReject("wrong_context", "this ability is used in combat")


def ability_options(pt: Playthrough, ctx: EngineContext, hero_id: str) -> list[dict[str, Any]]:
    """D15/D17: the server's own list of a hero's abilities — context, target kind, range, cooldown and whether it is
    usable now with the reason code if not (the same checks use_ability makes; target choice is left to the UI)."""
    ch = pt.characters.get(hero_id)
    if ch is None:
        return []
    out = []
    tx = Tx(pt, ctx)
    for aid in ch.abilities:
        d = ctx.catalog.get(aid) if aid in ctx.catalog.defs else None
        if not isinstance(d, AbilityDef):
            continue
        c = ability_context(d, ctx.catalog)
        reason = None
        if c == "passive":
            reason = "passive"
        else:
            try:
                _check_ability_context(pt, ctx, d)
            except EngineReject as e:
                reason = e.code
            if reason is None and ch.cooldowns.get(aid, 0) > 0:
                reason = "cooldown"
            elif reason is None and fx.silenced(ctx, ch, d):
                reason = "silenced"
            elif reason is None and not ch.alive:
                reason = "dead"
            elif reason is None and d.attack is not None and sparring.armed(pt, ch.id):
                reason = "ring_weapon"
            elif reason is None:
                reason = _idle_for(tx, d, ch)
        rng = d.attack.range if d.attack is not None else d.range
        out.append({"id": aid, "context": c, "target": "enemy" if d.attack is not None else d.target, "range": rng,
                    "cooldown": ch.cooldowns.get(aid, 0), "cooldown_turns": d.cooldown_turns,
                    "usable": reason is None, "reason": reason,
                    # night task §1.2: an attack or a check ends the turn whatever the result — said before the tap
                    "ends_turn": d.attack is not None or d.check is not None,
                    # U10: this attack's own correction of the roll, apart from the hero's stat
                    **({"accuracy": d.attack.accuracy} if d.attack is not None else {})})
    return out


def _derived(tx: Tx, ch: Character) -> dict[str, int]:
    ctx = tx.ctx
    atk, origin = hero_attack(tx, ch)
    return {**fx.effective_stats(ctx, ch), "defense": fx.defense(ctx, ch), "movement": fx.movement(ctx, ch),
            "damage": combat_mod.hit_damage(ctx, ch, atk, **combat_mod.strike_kind(ctx, atk, origin)),
            "accuracy": atk.accuracy, "range": atk.range}


def _delta(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    return {k: after[k] - before[k] for k in before if after.get(k) != before[k]}


def item_options(pt: Playthrough, ctx: EngineContext, hero_id: str) -> dict[str, Any]:
    """D27: what the hero can really do with each carried and equipped thing, from the server (no guessing by kind):
    equip (slot, what it replaces, the concrete changes of stats/defense/movement, or the refusal), unequip (the
    changes of taking it off), use for consumables (target kind, range). Tools and plain items have no button — a
    tool helps checks by itself, a plain item matters for quests/keys."""
    ch = pt.characters.get(hero_id)
    out: dict[str, Any] = {"carried": [], "equipped": []}
    if ch is None:
        return out
    tx = Tx(pt, ctx)   # read-only use: the simulations run on copies of the character
    block = turn_block(pt, hero_id)
    before = _derived(tx, ch)
    for item, n in Counter(ch.inventory).items():
        d = ctx.catalog.defs.get(item)
        entry: dict[str, Any] = {"item": item, "count": n, "kind": d.kind if d else None, "actions": []}
        if isinstance(d, (WeaponDef, GearDef)):
            slot = "weapon" if isinstance(d, WeaponDef) else d.slot
            sim = ch.model_copy(deep=True)
            reason, changes = block or sparring.closed(pt), {}
            try:
                _equip(tx, sim, item, log=False)
                changes = _delta(before, _derived(tx, sim))
            except EngineReject as e:
                reason = e.code
            entry["actions"].append({"type": "equip", "slot": slot, "replaces": ch.equipped.get(slot),
                                     "changes": changes, "available": reason is None, "reason": reason})
        elif isinstance(d, ConsumableDef):
            entry["actions"].append({"type": "use", "target": "enemy" if d.attack is not None else d.target,
                                     "range": d.attack.range if d.attack is not None else d.range,
                                     # UX audit: the client can warn before a heal is spent at full health
                                     "heals": any(getattr(o, "op", None) == "heal" for o in d.ops),
                                     "available": (no := block or ("ring_weapon" if d.attack is not None and sparring.armed(pt, ch.id) else None)
                                                   or _idle_for(tx, d, ch)) is None,
                                     # whom it would do nothing for, and why, by the rule of the command: the button knows before the tap
                                     **({"idle": {c.id: why for c in _helped(tx, ch) if (why := fx.idle(tx, list(d.ops), ch, c))}}
                                        if d.target == "ally" and d.attack is None else {}),
                                     "reason": no})
        out["carried"].append(entry)
    for slot, item in ch.equipped.items():
        if not item:
            continue
        sim = ch.model_copy(deep=True)
        sim.equipped[slot] = None   # type: ignore[index]
        shut = block or sparring.closed(pt)
        out["equipped"].append({"slot": slot, "item": item, "changes": _delta(before, _derived(tx, sim)),
                                "available": shut is None, "reason": shut})
    return out


def _set_cooldown(ch: Character, d: AbilityDef) -> None:
    if d.cooldown_turns > 0:
        ch.cooldowns[d.id] = d.cooldown_turns + 1   # the end of the current turn already counts one


def _ability_cont(tx: Tx, pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    if not success:
        return
    ch = tx.pt.characters[pc.hero]
    d = tx.ctx.catalog.get(pc.context["ability"])
    assert isinstance(d, AbilityDef)
    target = tx.pt.characters.get(pc.context.get("target") or "")
    fx.apply_ops(tx, list(d.ops), ch, target, d.id)


combat_mod.register_check_kind("ability", _ability_cont)


def _h_use_ability(tx: Tx, cmd: UseAbilityCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    use_ability(tx, ch, cmd.ability, cmd.target)


def _h_roll(tx: Tx, cmd: RollCmd) -> None:
    _authorize_hero(tx, cmd.hero)
    pt = tx.pt
    if pt.dice_mode != "physical":
        raise EngineReject("digital_dice", "dice are digital in this playthrough")
    pc = pt.pending
    if pc is None or pc.id != cmd.check_id or pc.hero != cmd.hero:
        raise EngineReject("stale_check", "there is no such pending check (already resolved?)")
    if len(cmd.faces) != pc.dice_count or any(not 1 <= f <= pc.dice_sides for f in cmd.faces):
        raise EngineReject("invalid_faces", f"enter {pc.dice_count} values from 1 to {pc.dice_sides}")
    combat_mod.resolve_check(tx, pc, list(cmd.faces), source="physical")


# ====================================================================== death & revive

# Lenient death (owner decisions v11 §18.3, audit F07). Permadeath is the default. In lenient mode each hero has the
# ruleset's number of revive attempts; a revive needs (1) an AUTHORISED revival prepared by the campaign — a flag set
# by an authored event: ``revive_ready.<hero>`` (this hero, anywhere), ``revive_ready.scene.<scene>`` (anyone, only on
# that scene: the shipped campaigns set it on entering a sacred/safe place) or ``revive_ready`` (anyone, anywhere);
# (2) a living ally standing next to the body on their turn and (3) a successful check of the ruleset's stat and
# difficulty (digital or physical dice). Death alone never revives; the authorisation and one attempt are spent
# together, atomically, whatever the roll — a retry, a reconnect or a return to the place gives no extra roll.
# The fallen with attempts left are carried with the party on every scene change (``_enter_scene``) so the body can
# reach the authorised place. Owner decision: when no hero is left alive — solo or group — the game ends in defeat;
# a revive needs a living ally, so a lone hero is never revived.
LENIENT_FLAG = "death_mode.lenient"     # set at the start of a lenient playthrough: authored events may read it


def _revive_flag(pt: Playthrough, target: str) -> str | None:
    for f in (f"revive_ready.{target}", f"revive_ready.scene.{pt.scene}", "revive_ready"):
        if pt.flags.get(f):
            return f
    return None


def _carried(pt: Playthrough, h: Character) -> bool:
    """A fallen hero whose body travels with the party: lenient mode and attempts left."""
    return h.side == "hero" and not h.alive and pt.death_mode == "lenient" and h.revive_left > 0


def revive_status(pt: Playthrough, ctx: EngineContext, hero_id: str) -> dict[str, Any]:
    """The party-level truth about reviving ``hero_id`` (shown on every hero of the views as ``revive``):
    ``available`` — an authorised attempt waits here now; a living ally next to the body may try it on their turn
    (the per-ally action in ``hero_actions`` adds the turn and the distance); ``possible`` — a revive can still ever
    happen for this hero in this playthrough; ``reason`` — why not available: alive | permadeath | game_over |
    no_revives_left | no_ally (a one-hero party: nobody can ever revive it) | not_here | revive_unavailable
    (no authorised revival on this scene yet); ``attempts_left``."""
    h = pt.characters.get(hero_id)
    left = h.revive_left if h is not None else 0
    allies = [x for x in pt.hero_chars() if x.id != hero_id]
    can_ever = (pt.death_mode == "lenient" and left > 0 and bool(allies) and pt.outcome is None
                and (h is None or h.alive or any(x.alive for x in allies)))
    reason: str | None
    if h is None or h.alive:
        reason = "alive"
    elif pt.death_mode != "lenient":
        reason = "permadeath"
    elif pt.outcome is not None:
        reason = "game_over"
    elif left <= 0:
        reason = "no_revives_left"
    elif not any(x.alive for x in allies):
        reason = "no_ally"
    elif h.pos.scene != pt.scene:
        reason = "not_here"
    elif _revive_flag(pt, hero_id) is None:
        reason = "revive_unavailable"
    else:
        reason = None
    if reason == "alive" and pt.death_mode == "lenient" and not allies:
        reason = "no_ally"
    return {"available": reason is None, "possible": can_ever, "reason": reason, "attempts_left": left}


def _h_revive(tx: Tx, cmd: ReviveCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    pt = tx.pt
    if pt.death_mode != "lenient":
        raise EngineReject("permadeath", "death is permanent in this playthrough")
    t = pt.characters.get(cmd.target)
    if t is None or t.side != "hero":
        raise EngineReject("unknown_hero", "no such hero")
    if t.alive:
        raise EngineReject("not_dead", "that hero is alive")
    if t.revive_left <= 0:
        raise EngineReject("no_revives_left", "this hero has no revive attempts left")
    if t.pos.scene != pt.scene:
        raise EngineReject("too_far", "the fallen hero is not here")
    if tx.distance(ch.pos.cell(), t.pos.cell()) > 1:
        raise EngineReject("too_far", "stand next to the fallen hero")
    flag = _revive_flag(pt, t.id)
    if flag is None:
        raise EngineReject("revive_unavailable", "no prepared revival is available here")
    if pt.campaign_id == "witches_spoon" and flag == "revive_ready.scene.court":
        from app.game.spoon import at_well
        if not at_well(tx, ch) or not at_well(tx, t):
            raise EngineReject("too_far", "both heroes must be at the well")
    pt.flags[flag] = False          # the prepared condition is used up
    t.revive_left -= 1              # one attempt is spent whatever the result
    tx.log("revive_attempt", "all", hero=ch.id, target=t.id, attempts_left=t.revive_left)
    rs = tx.ctx.ruleset.death
    combat_mod.start_check(tx, ch, "revive", rs.revive_stat, tx.ctx.ruleset.target(rs.revive_difficulty), 0,
                           {"target": t.id})


def _revive_cont(tx: Tx, pc: PendingCheck, success: bool, faces: list[int], total: int) -> None:
    t = tx.pt.characters[pc.context["target"]]
    if not success:
        tx.log("revive_failed", "all", target=t.id, attempts_left=t.revive_left)
        return
    t.alive = True
    t.hp = min(t.max_hp, tx.ctx.ruleset.death.revive_hp)
    sp = tx.space(t.id)
    if sp is not None and t.pos.cell() is not None:
        spot = grid.free_cells_near(sp, t.pos.cell(), 1)  # type: ignore[arg-type]
        if spot:
            t.pos = Pos(scene=t.pos.scene, x=spot[0][0], y=spot[0][1])
    tx.log("revived", "all", target=t.id, hp=t.hp)
    if tx.pt.campaign_id == "witches_spoon" and tx.pt.scene == "court":
        tx.pt.flags["sp_revived"] = True
        tx.emit("flag_set", flag="sp_revived", value=True)


combat_mod.register_check_kind("revive", _revive_cont)


# ====================================================================== enemies & GM

def _h_gm_set_enemy_control(tx: Tx, cmd: GmSetEnemyControlCmd) -> None:
    _require_gm(tx)
    ec = tx.pt.enemy_control
    if not tx.pt.started:
        ec.mode = cmd.mode
        ec.requested = None
        tx.log("enemy_control", "all", mode=cmd.mode)
        return
    if ec.mode == cmd.mode and ec.requested is None:
        raise EngineReject("no_change", "enemy control is already in that mode")
    ec.requested = None if ec.mode == cmd.mode else cmd.mode
    tx.log("enemy_control_requested", "gm", mode=cmd.mode)


def _h_enemy_act(tx: Tx, cmd: EnemyActCmd) -> None:
    _require_gm(tx)
    pt = tx.pt
    if pt.enemy_control.mode != "manual":
        raise EngineReject("auto_control", "enemies are controlled automatically")
    if pt.turn.side != "enemies" or pt.turn.active != cmd.enemy:
        raise EngineReject("not_your_turn", "it is not this enemy's turn")
    e = tx.char(cmd.enemy)
    if pt.turn.acted:
        raise EngineReject("turn_over", "the turn is already ending")
    if cmd.action == "end":
        tx.log("end_turn", "gm" if tx.is_secret_char(e) else "all", enemy=e.id)
        tx.request_end_turn(e.id)
    elif cmd.action == "move":
        if cmd.x is None or cmd.y is None:
            raise EngineReject("target_required", "choose a cell")
        enemy_ai.move_to(tx, e, (cmd.x, cmd.y))
    elif cmd.action == "attack":
        body = tx.ctx.catalog.get(e.ref)
        attacks = body.body.attacks if isinstance(body, (EnemyDef, NpcDef)) and body.body else []
        if cmd.attack >= len(attacks) or cmd.target is None:
            raise EngineReject("invalid_attack", "choose one of the enemy's attacks and a target")
        t = tx.char(cmd.target)
        if t.side != "hero" or not t.alive or not tx.in_scene(t) or sparring.watches(tx.pt, t.id):
            raise EngineReject("invalid_target", "enemies attack living heroes")
        atk = attacks[cmd.attack]
        if tx.distance(e.pos.cell(), t.pos.cell()) > atk.range:
            raise EngineReject("out_of_range", "the target is out of range")
        enemy_ai.do_attack(tx, e, t, atk)
    elif cmd.action == "ability":
        if cmd.ability is None:
            raise EngineReject("invalid_ability", "choose an ability")
        use_ability(tx, e, cmd.ability, cmd.target)


# ====================================================================== travel, pause, ack

def _transition_for(tx: Tx, tid: str) -> tuple[Transition, bool]:
    for t in tx.ctx.version.campaign.transitions:
        if t.id == tid:
            if t.from_scene == tx.pt.scene:
                return t, False
            if t.two_way and t.to_scene == tx.pt.scene:
                return t, True
    raise EngineReject("unknown_transition", "no such exit here")


def _point_cell(m: MapDef, point_id: str) -> tuple[int, int] | None:
    p = next((p for p in m.points if p.id == point_id), None)
    if p is None:
        raise EngineReject("bad_reference", f"unknown point {point_id}")
    return (p.cell.x, p.cell.y) if p.cell else None


def _h_travel(tx: Tx, cmd: TravelCmd) -> None:
    ch = _require_turn(tx, cmd.hero)
    t, reverse = _transition_for(tx, cmd.transition)
    _start_travel(tx, ch, t, reverse)


def _travel_from_object(tx: Tx, ch: Character, obj: ObjectState) -> None:
    m = tx.map()
    for t in tx.ctx.version.campaign.transitions:
        for reverse in (False, True):
            src_scene, src_point = (t.to_scene, t.to_point) if reverse else (t.from_scene, t.from_point)
            if src_scene != tx.pt.scene or (reverse and not t.two_way):
                continue
            c = _point_cell(m, src_point)
            if c is None or obj.x is None or tx.distance(c, (obj.x, obj.y)) <= 1:  # type: ignore[arg-type]
                _start_travel(tx, ch, t, reverse)
                return
    raise EngineReject("unknown_transition", "this does not lead anywhere")


def hero_at_point(tx: Tx, h: Character, c: tuple[int, int]) -> bool:
    """Audit-2 P3: on the point or one legal step from it on the current map (grid.at_point) — the one rule the
    view (party_near/party_far), the proposal and the final commit all use."""
    hc = h.pos.cell()
    if hc is None:
        return False
    sp = tx.space(h.id)
    if sp is None:
        return tx.distance(hc, c) <= 1
    return grid.at_point(sp, hc, c)


def party_at_exit(tx: Tx, t: Transition, reverse: bool) -> tuple[list[str], list[str]]:
    """(near, far) living heroes of the current scene relative to the exit point (same rule the view shows).
    Near = standing in the reachable exit area (hero_at_point): distance alone is not enough."""
    m = tx.map()
    c = _point_cell(m, t.to_point if reverse else t.from_point)
    near, far = [], []
    for h in tx.pt.hero_chars():
        if not h.alive:
            continue                        # a permanently dead hero is not a voter
        if not tx.in_scene(h):
            far.append(h.id)
            continue
        if c is None or hero_at_point(tx, h, c):
            near.append(h.id)
        else:
            far.append(h.id)
    return near, far


def _start_travel(tx: Tx, ch: Character, t: Transition, reverse: bool) -> None:
    """§1.2 / D09 / D37: a normal transition happens only when EVERY living hero stands at the exit and EVERY one
    explicitly agreed. Pressing the exit is the initiator's own consent; silence, a timeout, a disconnect or the
    end of a turn never count. The GM does not vote for the players."""
    pt = tx.pt
    if pt.combat:
        raise EngineReject("combat_in_progress", "you cannot leave during a fight")
    m = tx.map()
    src_point = t.to_point if reverse else t.from_point
    c = _point_cell(m, src_point)
    if c is not None and not hero_at_point(tx, ch, c):
        raise EngineReject("too_far", "go to the exit first")
    if not _condition_ok(tx, t.condition, ch):
        raise EngineReject("condition_unmet", "the way is closed")
    near, far = party_at_exit(tx, t, reverse)
    if far:
        names = ", ".join(pt.characters[h].name for h in far)
        raise EngineReject("party_not_gathered", f"everyone must gather at the exit first (still away: {names})")
    consented = [ch.id]
    if pt.mode in ("solo", "test"):
        # solo: one player controls every hero on one PC, the press is that player's explicit decision for all
        # of them; test: the editor's debug play. Never in a multi-device party (no_gm / gm).
        consented = list(near)
    awaiting = [h for h in near if h not in consented]
    pt.world.setdefault("travel", {"seq": 0})
    pt.world["travel"]["seq"] = int(pt.world["travel"].get("seq", 0)) + 1
    proposal = f"tr-{pt.world['travel']['seq']}"
    data = {"reverse": reverse, "by": ch.id, "proposal": proposal, "scene": pt.scene, "consented": consented,
            "required": list(near)}
    tx.log("transition_proposed", "all", transition=t.id, by=ch.id, proposal=proposal, awaiting=awaiting,
           consented=consented)
    if not awaiting:
        _commit_travel(tx, t.id, data)
        return
    pt.pause = Pause(kind="transition", id=t.id, awaiting=awaiting, data=data)


def _commit_travel(tx: Tx, tid: str, data: dict[str, Any]) -> None:
    """Re-check the whole group, the exit and the consents in one step, then move everyone exactly once."""
    pt = tx.pt
    t = next((x for x in tx.ctx.version.campaign.transitions if x.id == tid), None)
    reverse = bool(data.get("reverse"))
    reason = None
    if t is None or pt.scene != data.get("scene"):
        reason = "scene_changed"
    elif pt.combat:
        reason = "combat_in_progress"
    else:
        near, far = party_at_exit(tx, t, reverse)
        initiator = pt.characters.get(data.get("by", ""))
        if far or set(near) != set(data.get("required", [])):
            reason = "party_changed"
        elif not set(near) <= set(data.get("consented", [])):
            reason = "consent_missing"
        elif initiator is None or not _condition_ok(tx, t.condition, initiator if initiator.alive else None):
            reason = "condition_unmet"
    if reason is not None:
        tx.log("transition_cancelled", "all", transition=tid, proposal=data.get("proposal"), reason=reason)
        return
    _do_travel(tx, t, reverse)  # type: ignore[arg-type]


def _do_travel(tx: Tx, t: Transition, reverse: bool) -> None:
    dest, point = (t.from_scene, t.from_point) if reverse else (t.to_scene, t.to_point)
    tx.log("transition", "all", transition=t.id, to_scene=dest)
    _enter_scene(tx, dest, point)
    tx.pt.turn.movement_left = 0


def _resolve_transition(tx: Tx, pause: Pause, accepted: bool) -> None:
    if not accepted:
        tx.log("transition_declined", "all", transition=pause.id, proposal=pause.data.get("proposal"))
        return
    _commit_travel(tx, pause.id, pause.data)


def _h_ack(tx: Tx, cmd: AckCmd) -> None:
    pt = tx.pt
    if pt.pause is None:
        raise EngineReject("not_paused", "nothing to acknowledge")
    pause = pt.pause
    if cmd.pause is not None and cmd.pause != pause.id:
        raise EngineReject("stale_pause", "that pause is no longer open")
    if pause.kind == "transition":
        if cmd.proposal is None:
            raise EngineReject("proposal_required", "name the transition proposal you answer")
        if cmd.proposal != pause.data.get("proposal"):
            raise EngineReject("stale_proposal", "that transition proposal is no longer open")
        _ack_transition(tx, cmd, pause)
        return
    if cmd.hero is None:
        _require_gm(tx)
        who = "gm"
    else:
        _authorize_hero(tx, cmd.hero)
        who = cmd.hero
    if who not in pt.pause.awaiting:
        raise EngineReject("not_awaited", "no acknowledgement is expected from you")
    if not cmd.accept:
        pt.pause = None
        tx.log("pause_ended", "all", kind=pause.kind, id=pause.id, accepted=False, by=who)
        _resolve_pause(tx, pause, False)
        return
    pause.awaiting.remove(who)
    tx.log("ack", "all", kind=pause.kind, id=pause.id, by=who, awaiting=list(pause.awaiting))
    if not pause.awaiting:
        pt.pause = None
        tx.log("pause_ended", "all", kind=pause.kind, id=pause.id, accepted=True)
        _resolve_pause(tx, pause, True)


def _ack_transition(tx: Tx, cmd: AckCmd, pause: Pause) -> None:
    """Each awaited hero answers for itself (its own device). A refusal cancels the proposal; the initiator, the
    host or the GM may withdraw it (never accept it for somebody else)."""
    pt = tx.pt
    if cmd.hero is None:
        a = tx.ctx.actor
        if cmd.accept or not (a.role in ("system", "host") or (a.role == "gm" and pt.mode in ("gm", "test"))):
            raise EngineReject("forbidden", "only the heroes' own players answer a transition")
        who = "gm"
    else:
        _authorize_hero(tx, cmd.hero)
        who = cmd.hero
        if cmd.accept and who not in pause.awaiting:
            raise EngineReject("not_awaited", "no answer is expected from this hero")
        if not cmd.accept and who not in pause.awaiting and who != pause.data.get("by"):
            raise EngineReject("not_awaited", "no answer is expected from this hero")
    if not cmd.accept:
        pt.pause = None
        tx.log("pause_ended", "all", kind=pause.kind, id=pause.id, accepted=False, by=who)
        _resolve_transition(tx, pause, False)
        return
    pause.awaiting.remove(who)
    pause.data["consented"] = list(pause.data.get("consented", [])) + [who]
    tx.log("ack", "all", kind=pause.kind, id=pause.id, by=who, awaiting=list(pause.awaiting))
    if not pause.awaiting:
        pt.pause = None
        tx.log("pause_ended", "all", kind=pause.kind, id=pause.id, accepted=True)
        _resolve_transition(tx, pause, True)


def _resolve_pause(tx: Tx, pause: Pause, accepted: bool) -> None:
    fn = tx.ctx.hooks.pause_resolvers.get(pause.kind)
    if fn is not None:
        fn(tx, pause, accepted)
    elif pause.kind == "transition":
        _resolve_transition(tx, pause, accepted)


# ====================================================================== debug (editor test only)

def _h_debug_set_hp(tx: Tx, cmd: DebugSetHpCmd) -> None:
    if tx.ctx.actor.role == "player":
        raise EngineReject("forbidden", "debug commands need the editor")
    ch = tx.char(cmd.character)
    ch.hp = min(cmd.hp, ch.max_hp)
    tx.log("debug", "gm", op="set_hp", character=ch.id, hp=ch.hp)
    if ch.hp <= 0 and ch.alive:
        fx.kill(tx, ch, None)


def _h_debug_teleport(tx: Tx, cmd: DebugTeleportCmd) -> None:
    if tx.ctx.actor.role == "player":
        raise EngineReject("forbidden", "debug commands need the editor")
    ch = tx.char(cmd.character)
    sp = tx.space(ch.id)
    if sp is None or not sp.passable((cmd.x, cmd.y)):
        raise EngineReject("unreachable", "that cell is not free")
    ch.pos = Pos(scene=ch.pos.scene, x=cmd.x, y=cmd.y)
    if ch.side == "hero":
        tx.explore_around(ch)
    tx.log("debug", "gm", op="teleport", character=ch.id, x=cmd.x, y=cmd.y)


HANDLERS: dict[str, Callable[[Tx, Any], None]] = {
    "start": _h_start, "move": _h_move, "interact": _h_interact, "take_item": _h_take_item,
    "use_item": _h_use_item, "equip": _h_equip, "unequip": _h_unequip, "attack": _h_attack,
    "use_ability": _h_use_ability, "roll": _h_roll, "end_turn": _h_end_turn, "enemy_act": _h_enemy_act,
    "gm_set_enemy_control": _h_gm_set_enemy_control, "revive": _h_revive, "travel": _h_travel, "ack": _h_ack,
    "debug_set_hp": _h_debug_set_hp, "debug_teleport": _h_debug_teleport,
}


# ====================================================================== queries used by views / AI

def interaction_options(pt: Playthrough, ctx: EngineContext, hero_id: str, obj_id: str) -> list[dict[str, Any]]:
    """Actions of one scene object for one hero, judged by the same code as ``interact`` (read-only).

    Each entry: {action, kind: simple|check, stat, difficulty, key, available, reason}. ``key``: the action takes a
    key — "held" (this hero carries a matching one), "missing", or null when no key is involved. ``reason`` is the
    rejection code the engine would give now (not_your_turn, too_far, not_available, condition_unmet,
    needs_key, needs_tool, ...). Only states and requirements the hero could learn by trying are exposed:
    never which key, the condition's content or anything hidden."""
    sc = pt.scenes.get(pt.scene or "")
    obj = sc.objects.get(obj_id) if sc else None
    d = ctx.catalog.defs.get(obj.ref) if obj else None
    if (obj is None or visibility.object_secret(pt, obj) or not isinstance(d, WorldObjectDef)
            or hero_id not in pt.characters):
        return []      # F05: nothing is offered for an object the hero cannot see
    tx = Tx(pt, ctx)   # read-only use
    ch = pt.characters[hero_id]
    out: list[dict[str, Any]] = []
    for action in dict.fromkeys(it.action for it in d.interactions):
        first = next(it for it in d.interactions if it.action == action)
        it_shown, reason = first, None
        try:
            block = turn_block(pt, hero_id) or sparring.closed(pt)
            if block:
                raise EngineReject(block)
            if obj.x is not None and ch.pos.cell() is not None and tx.distance(ch.pos.cell(), (obj.x, obj.y)) > 1:
                raise EngineReject("too_far", "the object is not adjacent")
            _, it_shown = _select_interaction(tx, ch, obj, d, action)
        except EngineReject as e:
            reason = e.code
            if reason in ("busy", "dialogue_active", "dead", "not_your_turn", "turn_ending", "too_far", sparring.IN_THE_RING):
                try:      # still tell whether the action exists in this state (what a look would show)
                    _, it_shown = _select_interaction(tx, ch, obj, d, action)
                except EngineReject as e2:
                    if e2.code in ("not_available", "already_done"):
                        reason = e2.code
        chk = it_shown.check
        idx = d.interactions.index(it_shown)
        out.append({"action": action, "kind": "check" if chk else "simple",
                    "stat": chk.stat if chk else None, "difficulty": chk.difficulty if chk else None,
                    "key": (None if not (grp := _group_for(obj, d, it_shown))
                            else "held" if _held_from_group(tx, ch, grp) else "missing"),
                    "effects": _op_hints(it_shown.ops), "spent": bool(it_shown.ops) and idx in obj.used_ops,
                    "available": reason is None, "reason": reason,
                    # U07: what exactly is missing, in words the player may know (item / stat / known quest / not yet)
                    **({"reason_detail": _unmet(tx, it_shown.condition, ch)} if reason == "condition_unmet" else {})})
    return out


def _unmet(tx: Tx, cond: Condition, ch: Character) -> dict[str, Any] | None:
    from app.game.dialogue import unmet_reason
    return unmet_reason(tx, cond, ch)


def _op_hints(ops: list[Any]) -> list[dict[str, Any]]:
    """D24: a short, honest description of what an interaction does, from its ops — only what the table may know
    before trying (healing, a named effect, 'something is set in motion'); never flags, encounters or quests."""
    out: list[dict[str, Any]] = []
    for op in ops:
        kind = getattr(op, "op", None)
        if kind == "heal":
            out.append({"kind": "heal", "amount": op.amount, "target": op.target})
        elif kind == "apply_effect":
            out.append({"kind": "effect", "effect": op.effect, "target": op.target})
        elif kind in ("set_flag", "reveal_area") and not any(h["kind"] == "mechanism" for h in out):
            out.append({"kind": "mechanism"})
    return out


def turn_block(pt: Playthrough, hero_id: str) -> str | None:
    """Why this hero can do nothing on the map right now (the same order the gate and _require_turn check), or None.
    busy = the game waits for an acknowledgement/dice or is over; dialogue_active = a conversation holds the game."""
    ch = pt.characters.get(hero_id)
    if pt.outcome or pt.pause or pt.pending or not pt.started:
        return "busy"
    if dialogue_open(pt):
        return "dialogue_active"
    if ch is None or not ch.alive:
        return "dead"
    t = pt.turn
    if t.side != "heroes" or t.active != hero_id:
        return "not_your_turn"
    if t.acted:
        return "turn_ending"       # P8: a meaningful check was made this turn — no further action until the next
    return None


def hero_actions(pt: Playthrough, ctx: EngineContext, hero_id: str) -> dict[str, Any]:
    """D16/D17/D24/D25/D27/D29/D30: the one server-authoritative action set of a hero, judged by the same checks
    as the commands (read-only). The UI shows exactly these and never guesses from an object's category.

    {hero, blocked, objects: {object_id: {interactions: [...interaction_options], take: [{item, count, available,
    reason}], approach?|toward?}}, characters: {char_id: [{type: attack|unarmed|talk|revive, available, reason,
    approach?|toward?, ...}]}, exits: {transition_id: {approach|toward}}, abilities: {ability_id: {target_id:
    {available, reason, approach?|toward?}}}} (see ``reach``). U9: an ability aimed at an enemy is judged against each
    enemy like the plain attack, so its range is known before the tap. B5.2: one aimed at an ally is judged against each
    hero (oneself among them) by the same rule as ``_target_in_range``.
    One ``take`` entry per distinct item of one object (D16: never a generic take next to a per-item one); a closed
    container offers none (D07). Only what the hero can see is listed."""
    out: dict[str, Any] = {"hero": hero_id, "blocked": None, "objects": {}, "characters": {}, "exits": {}, "abilities": {}}
    ch = pt.characters.get(hero_id)
    sc = pt.scenes.get(pt.scene or "")
    if ch is None or sc is None or hero_id not in pt.heroes:
        return out
    tx = Tx(pt, ctx)   # read-only use
    block = turn_block(pt, hero_id)
    out["blocked"] = block
    shut = sparring.closed(pt)            # a training fight: the yard around the ring waits
    here = ch.pos.cell()

    def near(cell: tuple[int, int] | None, rng: int = 1) -> bool:
        return here is None or cell is None or tx.distance(here, cell) <= rng

    moves: list[tuple[int, int]] | None = None
    sp = tx.space(hero_id, include_hidden=False)

    def reach(fits: Callable[[tuple[int, int]], bool]) -> dict[str, list[int]]:
        """Night task §1.2 / playtest: where to go for a too-far target, so the UI offers it as ordinary moves and
        nothing is decided by the client. ``approach``: the closest legal destination this turn from which the
        target is in reach («go there and do it»). ``toward``: when no such cell is reachable this turn, the legal
        destination with the shortest remaining walk to one («walk towards it»; the next turns continue)."""
        nonlocal moves
        if here is None:
            return {}
        if moves is None:
            moves = legal_moves(pt, ctx, hero_id)
        if not moves:
            return {}
        ok = sorted((m for m in moves if fits(m)), key=lambda m: (tx.distance(here, m), m[1], m[0]))
        if ok:
            return {"approach": list(ok[0])}
        if sp is None:
            return {}
        goals = [c for c in sp.cells_within(here, max(sp.cols, sp.rows)) if fits(c) and (c == here or sp.passable(c))]
        field = grid.distances_to(sp, goals)
        best = sorted((m for m in moves if m in field), key=lambda m: (m in sp.avoid, field[m], tx.distance(here, m), m[1], m[0]))
        if best and field[best[0]] < field.get(here, field[best[0]] + 1):
            return {"toward": list(best[0])}
        return {}

    def approach(cell: tuple[int, int] | None, rng: int = 1) -> dict[str, list[int]]:
        if cell is None:
            return {}
        return reach(lambda m: tx.distance(m, cell) <= rng)

    for oid, obj in sc.objects.items():
        if tx.is_secret_obj(obj):
            continue        # F05: the same visibility as the view's objects (hidden, removed or under the fog)
        cell = (obj.x, obj.y) if obj.x is not None else None
        entry: dict[str, Any] = {"interactions": [], "take": []}
        d = ctx.catalog.defs.get(obj.ref)
        if obj.kind != "loose" and isinstance(d, WorldObjectDef):
            entry["interactions"] = interaction_options(pt, ctx, hero_id, oid)
        items: list[str] = []
        if obj.kind == "loose":
            items = [obj.ref]
        elif isinstance(d, WorldObjectDef) and _container_open(d, obj):
            items = list(obj.contents)
        reason = block or shut or (None if near(cell) else "too_far")
        for it, n in Counter(items).items():
            entry["take"].append({"item": it, "count": n, "available": reason is None, "reason": reason})
        if any(x.get("reason") == "too_far" for x in entry["interactions"] + entry["take"]):
            entry.update(approach(cell))
        if entry["interactions"] or entry["take"]:
            out["objects"][oid] = entry

    aimed = [o for o in ability_options(pt, ctx, hero_id) if o["target"] == "enemy" and o["context"] != "passive"]
    for cid, c in pt.characters.items():
        if cid == hero_id or not tx.in_scene(c) or tx.is_secret_char(c):
            continue
        acts: list[dict[str, Any]] = []
        cell = c.pos.cell()
        if c.alive and (c.side == "enemy" or sparring.rival(pt, ch, c)):
            for unarmed in (False, True):
                atk, origin = hero_attack(tx, ch, unarmed)
                if unarmed and origin == "unarmed" and acts and (acts[0]["weapon"] == "unarmed" or sparring.armed(pt, hero_id)):
                    break           # no weapon: one unarmed entry only; the training weapon: no fists beside it
                r = block or (None if near(cell, atk.range) else "out_of_range")
                acts.append({"type": "unarmed" if unarmed else "attack", "weapon": origin, "range": atk.range,
                             "accuracy": atk.accuracy, "available": r is None, "reason": r,
                             **(approach(cell, atk.range) if r == "out_of_range" else {})})
            for o in aimed:
                r = block or o["reason"] or (None if near(cell, o["range"]) else "out_of_range")
                out["abilities"].setdefault(o["id"], {})[cid] = {
                    "available": r is None, "reason": r, **(approach(cell, o["range"]) if r == "out_of_range" else {})}
        elif c.side == "npc" and c.alive:
            nd = ctx.catalog.defs.get(c.ref)
            if isinstance(nd, NpcDef) and nd.dialogues and npc_talks(pt, cid):
                r = block or shut or (None if near(cell) else "too_far")
                acts.append({"type": "talk", "available": r is None, "reason": r,
                             **(approach(cell) if r == "too_far" else {})})
        elif c.side == "hero" and not c.alive and pt.death_mode == "lenient":
            # F07: the one rule of ``revive_status`` (the same checks as the command), then this ally's turn/distance
            r = block or revive_status(pt, ctx, cid)["reason"]
            if r is None and not near(cell):
                r = "too_far"
            death = ctx.ruleset.death       # one attempt, spent whatever the result: the check is named before the tap
            acts.append({"type": "revive", "available": r is None, "reason": r,
                         "check": {"stat": death.revive_stat, "difficulty": death.revive_difficulty},
                         **(approach(cell) if r == "too_far" else {})})
        if acts:
            out["characters"][cid] = acts

    for o in ability_options(pt, ctx, hero_id):
        if o["target"] != "ally" or o["context"] == "passive":
            continue
        d = ctx.catalog.get(o["id"])
        assert isinstance(d, AbilityDef)
        for c in _helped(tx, ch):
            cid, rng = c.id, max(1, o["range"])
            r = (block or (o["reason"] if o["reason"] not in IDLE else None) or fx.idle(tx, list(d.ops), ch, c)
                 or (None if near(c.pos.cell(), rng) else "out_of_range"))
            out["abilities"].setdefault(o["id"], {})[cid] = {
                "available": r is None, "reason": r, **(approach(c.pos.cell(), rng) if r == "out_of_range" else {})}

    # exits: a hero travels from the exit area (hero_at_point); one the hero sees but stands away from gets the
    # same «go there» destinations as a too-far object
    if sp is not None and block is None and shut is None:
        m = tx.map()
        for t in ctx.version.campaign.transitions:
            if t.from_scene == pt.scene:
                pid = t.from_point
            elif t.two_way and t.to_scene == pt.scene:
                pid = t.to_point
            else:
                continue
            c = _point_cell(m, pid)
            if c is None or not visibility.cell_explored(pt, pt.scene, *c) or hero_at_point(tx, ch, c):
                continue
            if r := reach(lambda cell, c=c: grid.at_point(sp, cell, c)):
                out["exits"][t.id] = r
    return out


def legal_moves(pt: Playthrough, ctx: EngineContext, hero_id: str) -> list[tuple[int, int]]:
    """Cells the hero may end on now (empty when it is not their turn). Hidden things are ignored (no leaks)."""
    t = pt.turn
    if (not pt.started or pt.outcome or pt.pause or pt.pending or t.side != "heroes" or t.active != hero_id
            or t.acted or t.movement_left <= 0):
        return []
    tx = Tx(pt, ctx)   # read-only use
    ch = pt.characters[hero_id]
    sp = tx.space(hero_id, include_hidden=False)
    if sp is None or ch.pos.cell() is None:
        return []
    return grid.reachable(sp, ch.pos.cell(), t.movement_left)  # type: ignore[arg-type]
