"""Library definitions for rules v2 (ADR-0012): one typed contract for every path.

Manual forms, the procedural corpus generator, AI preparation, import, the
validator and the engine all read/write these models. Mechanics come ONLY from
typed fields (ops, effects, interactions) — never from names, tags or text.

Levels (ADR-0012 §2): Definition (here) -> MapDef / Campaign (maps.py, campaign.py)
-> Playthrough state (state.py).
"""

from __future__ import annotations

import unicodedata
from typing import Annotated, ClassVar, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.game.rules import Difficulty, Stat

DEF_ID = r"^[a-z0-9][a-z0-9_.\-]{0,95}$"
ASSET_ID = r"^[a-z0-9][a-z0-9_.\-]{0,95}$"     # local media id from the asset manifest, never a path/URL


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def normalize_name(name: str) -> str:
    """Uniqueness key: NFKC, casefold, collapse whitespace, unify dashes/quotes/ё."""
    s = unicodedata.normalize("NFKC", name).casefold().replace("ё", "е")
    for ch in "‐‑‒–—―−":
        s = s.replace(ch, "-")
    s = " ".join(s.split())
    s = s.replace(" -", "-").replace("- ", "-")
    return s


Ref = Annotated[str, Field(pattern=DEF_ID)]


class Media(Strict):
    icon: str | None = Field(default=None, pattern=ASSET_ID)
    image: str | None = Field(default=None, pattern=ASSET_ID)
    sfx: dict[str, Annotated[str, Field(pattern=ASSET_ID)]] = Field(default_factory=dict)   # e.g. {"open": "sfx.door.open"}
    animation: dict[str, Annotated[str, Field(pattern=ASSET_ID)]] = Field(default_factory=dict)


# ---------------------------------------------------------------- effects & ops

Polarity = Literal["buff", "debuff", "neutral"]
Target = Literal["self", "ally", "enemy", "any_character", "area", "object", "party"]


class EffectDef_(Strict):
    """Body of an `effect` definition. A status = an effect with duration > 0."""
    canonical: str = Field(pattern=r"^[a-z][a-z0-9_]{0,40}$")   # stacking identity; names/icons never matter
    polarity: Polarity
    mode: Literal["instant", "modifier", "periodic", "control"]
    potency: int = Field(ge=0, le=20)              # comparison strength for replacement rules
    duration_turns: int = Field(ge=0, le=20)       # 0 = instant
    # instant / periodic
    damage: int = Field(default=0, ge=0, le=50)
    heal: int = Field(default=0, ge=0, le=50)
    # modifier
    stat_mods: dict[Stat, int] = Field(default_factory=dict)
    defense_mod: int = Field(default=0, ge=-10, le=10)
    movement_mod: int = Field(default=0, ge=-10, le=10)
    damage_mod: int = Field(default=0, ge=-10, le=10)
    # control
    control: Literal["none", "stun", "root", "silence"] = "none"
    exit_check: Difficulty | None = None           # stun-like: own-turn exit check, spends the turn
    cleanses: list[str] = Field(default_factory=list)   # canonical debuff types removed (instant)

    @model_validator(mode="after")
    def _shape(self) -> "EffectDef_":
        if self.mode == "instant" and self.duration_turns != 0:
            raise ValueError("instant effects have no duration")
        if self.mode != "instant" and self.duration_turns == 0:
            raise ValueError("lasting effects need duration_turns >= 1")
        if self.mode == "control" and self.control == "none":
            raise ValueError("control effect must name its control")
        if self.control == "stun" and self.exit_check is None:
            raise ValueError("stun needs an exit_check difficulty")
        return self


class OpDamage(Strict):
    op: Literal["damage"]
    amount: int = Field(ge=0, le=50)
    target: Target = "enemy"


class OpHeal(Strict):
    op: Literal["heal"]
    amount: int = Field(ge=0, le=50)
    target: Target = "self"


class OpApplyEffect(Strict):
    op: Literal["apply_effect"]
    effect: Ref
    target: Target = "enemy"


class OpRemoveEffect(Strict):
    op: Literal["remove_effect"]
    canonical: str
    target: Target = "self"


class OpGiveItem(Strict):
    op: Literal["give_item"]
    item: Ref | None = None        # concrete definition
    group: Ref | None = None       # or resolved from a fill/reward group at preparation time
    count: int = Field(default=1, ge=1, le=20)


class OpRemoveItem(Strict):
    # F03: takes items away — the typed «hand over / give away» (a «show» is only a ``has_item`` condition).
    # ``from``: "actor" — the hero whose dialogue answer / interaction / trigger ran the op (owner check);
    # "party" — the actor first, then the other living heroes in party order, combined to reach ``count``.
    # Atomic: an op list whose removals cannot all be covered applies NOTHING (dialogue answers and interactions
    # are unavailable, a world system skips the whole list with a GM log, any other path refuses the command).
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True, serialize_by_alias=True)
    op: Literal["remove_item"]
    item: Ref
    count: int = Field(default=1, ge=1, le=20)
    from_: Literal["actor", "party"] = Field(default="actor", alias="from")


class OpSpawnEncounter(Strict):
    op: Literal["spawn_encounter"]
    encounter: Ref


class OpSetFlag(Strict):
    op: Literal["set_flag"]
    flag: str = Field(pattern=r"^[a-z0-9_.\-]{1,64}$")
    value: bool = True


class OpStartQuest(Strict):
    op: Literal["start_quest"]
    quest: Ref


class OpNarrate(Strict):
    op: Literal["narrate"]
    text_id: str = Field(pattern=r"^[a-z0-9_.\-]{1,96}$")   # campaign text table key
    audio: str | None = Field(default=None, pattern=ASSET_ID)   # U10: its voice-over (games without a GM only)


class OpRevealArea(Strict):
    op: Literal["reveal_area"]
    area: str = Field(pattern=r"^[a-z0-9_.\-]{1,64}$")


class OpAtmosphere(Strict):
    op: Literal["atmosphere"]
    asset: str = Field(pattern=ASSET_ID)


class OpNpcState(Strict):
    """0.3.3: an NPC placed by the author leaves, comes back or stops talking when the story says so.

    ``npc`` is the placement id on ``scene`` (default: the current one, or the scenes it is placed on when it is not
    here; another scene may be named before the party has entered it). ``gone`` — not on the map any more: no figure, no actions, no blocked cell; ``silent`` — stays on
    the map, offers no conversation; ``active`` — back at its place. ``icon`` replaces its picture from now on."""
    op: Literal["npc_state"]
    npc: str = Field(pattern=r"^[a-z0-9][a-z0-9_.\-]{0,63}$")
    state: Literal["active", "silent", "gone"]
    scene: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_.\-]{0,63}$")
    icon: str | None = Field(default=None, pattern=ASSET_ID)


class OpTalk(Strict):
    """An event that speaks to the party: the conversation with the NPC ``npc`` (a placement of the current scene) opens
    by itself, wherever the heroes stand. Nobody has to look for the partner, and nobody walks away before an answer."""
    op: Literal["talk"]
    npc: str = Field(pattern=r"^[a-z0-9][a-z0-9_.\-]{0,63}$")


class OpSpar(Strict):
    """A training fight of the heroes who are here (``app.game.sparring``): with each other, the odd one with the
    trainer (the one member of ``encounter``; ``npc`` — the placement that steps into the ring for that time).
    ``weapon``: what everybody fights with in the ring instead of the own weapon. Nobody dies in it; ``flag`` is set
    when it is over."""
    op: Literal["spar"]
    encounter: Ref
    weapon: Ref | None = Field(default=None, exclude_if=lambda v: v is None)
    npc: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_.\-]{0,63}$")
    flag: str = Field(pattern=r"^[a-z0-9_.\-]{1,58}$")
    value: ClassVar[bool] = True


# the ops after which a flag stands (``op.flag`` with ``op.value``): a training fight sets its own when it is over
FLAG_OPS = ("set_flag", "spar")


class OpEndTurn(Strict):
    op: Literal["end_turn"]        # explicit interrupt (trap, event); never implied


Op = Annotated[Union[OpDamage, OpHeal, OpApplyEffect, OpRemoveEffect, OpGiveItem, OpRemoveItem, OpSpawnEncounter,
                     OpSetFlag, OpStartQuest, OpNarrate, OpRevealArea, OpAtmosphere, OpNpcState, OpTalk, OpSpar,
                     OpEndTurn],
               Field(discriminator="op")]


class Condition(Strict):
    """All listed requirements must hold (AND). Empty = always."""
    has_item: Ref | None = None
    has_item_in_group: Ref | None = None
    stat_at_least: dict[Stat, int] = Field(default_factory=dict)
    flag: str | None = None
    flag_absent: str | None = None
    # Omit empty extensions so old campaign snapshots and content hashes remain stable.
    flags_all: list[str] = Field(default_factory=list, max_length=32, exclude_if=lambda v: not v)
    flags_none: list[str] = Field(default_factory=list, max_length=32, exclude_if=lambda v: not v)
    quest_active: Ref | None = None
    quest_done: Ref | None = None


class CheckSpec(Strict):
    """A meaningful check: hero dice + effective stat (+bonuses) vs the ruleset target of `difficulty`."""
    stat: Stat
    difficulty: Difficulty
    tool_group: Ref | None = None    # owning an item of this group grants the ruleset tool bonus / is required
    tool_required: bool = False


# ---------------------------------------------------------------- definitions

Status = Literal["supported", "research_candidate", "needs_mechanic", "invalid"]
Origin = Literal["manual", "procedural", "ai", "builtin"]


class DefBase(Strict):
    id: Ref
    version: int = Field(default=1, ge=1)
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)      # Workshop reference: mechanics, groups (never in play)
    flavor: str = Field(default="", max_length=400)            # D28: what a player reads — atmosphere, no numbers/secrets
    setting: str = Field(default="fantasy", pattern=r"^[a-z0-9_\-]{1,32}$")
    tags: list[str] = Field(default_factory=list, max_length=16)        # organisation only, never mechanics
    sets: list[str] = Field(default_factory=list, max_length=16)        # thematic collections
    media: Media = Field(default_factory=Media)
    status: Status = "supported"
    origin: Origin = "manual"
    seed: int | None = None
    family: str | None = Field(default=None, max_length=64)             # archetype id for diversity stats


class ClassDef(DefBase):
    kind: Literal["class"]
    stat_mods: dict[Stat, int] = Field(default_factory=dict)
    abilities: list[Ref] = Field(default_factory=list)
    weapon_categories: list[Literal["melee", "ranged", "magic"]] = Field(default_factory=lambda: ["melee", "ranged", "magic"])
    starting_items: list[Ref] = Field(default_factory=list)
    hp_bonus: int = Field(default=0, ge=-5, le=10)
    free_points: int = Field(default=0, ge=0, le=2)   # generalist: extra stat points the player places in the lobby


class HeroTemplateDef(DefBase):
    kind: Literal["hero_template"]
    class_id: Ref
    base_stats: dict[Stat, int]
    items: list[Ref] = Field(default_factory=list)      # the hero's whole starting kit: it replaces the class kit
    equipped: list[Ref] = Field(default_factory=list)


class Attack(Strict):
    """An active attack always needs a check (hero dice / enemy system roll) vs target defense."""
    name: str = Field(min_length=1, max_length=60)
    stat: Stat
    range: int = Field(ge=1, le=12)        # cells; 1 = adjacent
    damage: int = Field(ge=0, le=30)
    accuracy: int = Field(default=0, ge=-4, le=4)
    on_hit: list[Op] = Field(default_factory=list)


class Behaviour(Strict):
    """Relative weights over LEGAL actions; illegal ones are filtered first."""
    profile: Literal["aggressive", "defensive", "cautious", "support", "boss"]
    weights: dict[Literal["attack", "advance", "retreat", "hold", "ability", "support"], float]


class CharacterBody(Strict):
    stats: dict[Stat, int]
    hp: int | None = Field(default=None, ge=1, le=200)   # None = derived from ruleset
    attacks: list[Attack] = Field(default_factory=list)
    abilities: list[Ref] = Field(default_factory=list)


class NpcDef(DefBase):
    kind: Literal["npc"]
    role: Literal["villager", "guard", "traveler", "quest_giver", "sage", "companion", "story"]
    body: CharacterBody | None = None    # an ordinary NPC needs no combat stats
    dialogues: list[Ref] = Field(default_factory=list)
    campaign_bound: bool = False         # story NPC: never in universal pools


class EnemyDef(DefBase):
    kind: Literal["enemy"]
    subtype: str = Field(pattern=r"^[a-z_]{1,32}$")      # skeleton, goblin, orc, undead, beast, bandit, mage, ...
    role: Literal["minion", "brute", "skirmisher", "archer", "caster", "support", "elite", "boss"]
    body: CharacterBody
    behaviour: Behaviour
    loot_group: Ref | None = None
    campaign_bound: bool = False         # boss / unique: never in universal pools
    threat: float | None = Field(default=None, ge=0)     # filled by autobalance


class WeaponDef(DefBase):
    kind: Literal["weapon"]
    category: Literal["melee", "ranged", "magic"]
    attack: Attack
    two_handed: bool = False
    movement_mod: int = Field(default=0, ge=-3, le=0)    # heavy weapon counterweight while equipped
    # a training weapon: every hit takes the same, neither strength nor magic adds to it
    flat: bool = Field(default=False, exclude_if=lambda v: not v)


class GearDef(DefBase):
    kind: Literal["gear"]
    slot: Literal["armor", "shield", "accessory"]
    defense: int = Field(default=0, ge=-3, le=6)
    stat_mods: dict[Stat, int] = Field(default_factory=dict)
    movement_mod: int = Field(default=0, ge=-3, le=2)
    resist: list[str] = Field(default_factory=list)       # canonical debuff types this gear prevents


class ConsumableDef(DefBase):
    kind: Literal["consumable"]
    target: Target = "self"
    range: int = Field(default=0, ge=0, le=8)
    ops: list[Op]
    attack: Attack | None = None          # offensive consumables are active attacks: always a check
    risk: list[Op] = Field(default_factory=list)          # applied on a failed risk check (counterweight)
    risk_check: CheckSpec | None = None


class ToolDef(DefBase):
    kind: Literal["tool"]
    bonus: int = Field(default=1, ge=0, le=3)
    consumed_on_use: bool = False


class ItemDef(DefBase):
    kind: Literal["item"]
    material: str = Field(default="", max_length=40)      # flavour only


class Interaction(Strict):
    """What a hero can do with a world object. `check` None = simple action (no roll)."""
    action: Literal["open", "close", "unlock", "pick_lock", "force", "search", "disarm", "use",
                    "pull", "read", "take", "talk", "travel"]
    condition: Condition = Field(default_factory=Condition)
    from_states: list[str] = Field(default_factory=list)   # object states in which the action is offered (empty = any)
    open_group: Ref | None = None          # holding any item of this group allows the action
    check: CheckSpec | None = None
    consumes_key: bool = False
    to_state: str | None = None
    ops: list[Op] = Field(default_factory=list)
    # 0.3.0 rework (U06/U15): what the hero reads, finds or notices when the action succeeds / a check fails —
    # player-facing, shown as the result of the action (an inscription for «read», a find for «search»)
    text: str = Field(default="", max_length=1200)
    fail_text: str = Field(default="", max_length=600)


class WorldObjectDef(DefBase):
    kind: Literal["world_object"]
    subtype: Literal["container", "door", "obstacle", "mechanism", "trap", "transition", "story_object",
                     "environment", "key"]
    portable: bool = False                 # keys / story items can live in inventory
    states: list[str] = Field(default_factory=lambda: ["default"])
    initial_state: str = "default"
    blocks_movement: dict[str, bool] = Field(default_factory=dict)   # per state, e.g. {"closed": True}
    interactions: list[Interaction] = Field(default_factory=list)
    fill_group: Ref | None = None          # container contents are resolved from this group at preparation
    fill_count: int = Field(default=0, ge=0, le=10)
    trap: list[Op] = Field(default_factory=list)                     # fires on entering the cell (trap subtype)
    trap_detect: CheckSpec | None = None
    trap_save: CheckSpec | None = None     # system-digital save of the character who triggers it: success skips harm
    campaign_bound: bool = False

    @model_validator(mode="after")
    def _states(self) -> "WorldObjectDef":
        if self.initial_state not in self.states:
            raise ValueError("initial_state must be one of states")
        bad = [s for s in self.blocks_movement if s not in self.states]
        if bad:
            raise ValueError(f"blocks_movement names unknown states {bad}")
        for it in self.interactions:
            unknown = [s for s in [*it.from_states, *([it.to_state] if it.to_state else [])] if s not in self.states]
            if unknown:
                raise ValueError(f"interaction {it.action} names unknown states {unknown}")
        return self


class EffectDef(DefBase):
    kind: Literal["effect"]
    effect: EffectDef_


class AbilityDef(DefBase):
    kind: Literal["ability"]
    target: Target
    range: int = Field(ge=0, le=12)
    attack: Attack | None = None           # offensive ability -> check vs defense
    check: CheckSpec | None = None         # non-attack risky ability
    ops: list[Op] = Field(default_factory=list)
    cooldown_turns: int = Field(default=0, ge=0, le=10)
    passive: bool = False                  # permanent class/equipment property: never uses the buff slot
    # D15: where the ability may be used. None = derived from its structure (ability_context), never from its name:
    # passive -> "passive"; an attack or only combat modifiers (damage/defense) -> "combat"; otherwise "any".
    context: Literal["combat", "exploration", "any", "passive"] | None = None

    @model_validator(mode="after")
    def _context_shape(self) -> "AbilityDef":
        if (self.context == "passive") != self.passive and self.context is not None:
            raise ValueError("context 'passive' and passive: true go together")
        return self


ABILITY_CONTEXTS = ("combat", "exploration", "any", "passive")


def ability_context(d: "AbilityDef", catalog: "Catalog | None" = None) -> str:
    """D15: the explicit context, or the structural default (no localized-name guessing)."""
    if d.context is not None:
        return d.context
    if d.passive:
        return "passive"
    if d.attack is not None:
        return "combat"
    effects = []
    for op in d.ops:
        ref = getattr(op, "effect", None)
        e = catalog.defs.get(ref) if catalog is not None and ref else None
        if getattr(op, "op", None) != "apply_effect" or e is None or not isinstance(e, EffectDef):
            return "any"
        effects.append(e.effect)
    if effects and all(x.mode == "modifier" and not x.stat_mods and not x.movement_mod
                       and (x.damage_mod or x.defense_mod) for x in effects):
        return "combat"
    return "any"


class EventDef(DefBase):
    kind: Literal["event"]
    category: Literal["positive", "negative", "neutral", "story"]
    scope: Literal["global", "local", "any"] = "any"
    impact: float = Field(ge=0, le=10)     # filled/checked by autobalance from ops; drives stage-1 probability
    ops: list[Op]
    save: CheckSpec | None = None          # per affected hero, system-digital: success skips harmful ops for that hero
    repeatable: bool = False
    contexts: list[str] = Field(default_factory=list)


class EncounterMember(Strict):
    ref: Ref
    count: int = Field(ge=1, le=8)
    # balance §4: this line joins only a party of at least this many heroes (a fight written for two is not
    # the same fight for one hero alone)
    min_heroes: int = Field(default=1, ge=1, le=8)


class EncounterDef(DefBase):
    kind: Literal["encounter"]
    members: list[EncounterMember] = Field(min_length=1)
    difficulty: Difficulty = "normal"
    min_cells: int = Field(default=9, ge=1, le=400)
    reward_group: Ref | None = None

    @model_validator(mode="after")
    def _someone_for_one_hero(self) -> "EncounterDef":
        if not any(m.min_heroes == 1 for m in self.members):
            raise ValueError("an encounter needs at least one member line for a party of one (min_heroes 1)")
        return self

    def members_for(self, heroes: int) -> list[EncounterMember]:
        """The member lines that join a party of ``heroes`` (never empty: see the validator)."""
        return [m for m in self.members if heroes >= m.min_heroes]


class Objective(Strict):
    type: Literal["collect", "deliver", "use_item", "defeat", "visit", "interact", "dialogue", "event",
                  "flag", "quest", "real_world"]
    target: Ref | None = None              # concrete definition
    group: Ref | None = None               # or any member of a group
    count: int = Field(default=1, ge=1, le=50)
    area: str | None = None
    flag: str | None = None
    instruction: str = Field(default="", max_length=400)   # real-world challenge text (safe, voluntary)
    # real_world only: a lone hero without a GM may confirm the challenge themself (otherwise judges are needed)
    self_confirm: bool = False


class QuestDef(DefBase):
    kind: Literal["quest"]
    activation: Literal["initial", "trigger"] = "trigger"
    objective: Objective
    rewards: list[Op] = Field(default_factory=list)
    secret: bool = False                   # hidden personal motive
    optional: bool = True
    # 0.3.0 rework (U08): the journal — the quest's player-facing description is ``flavor``; ``hint`` says where to
    # look / what to try next (no spoilers), ``done_text`` what the completion changed
    hint: str = Field(default="", max_length=400)
    done_text: str = Field(default="", max_length=600)


class DialogueOption(Strict):
    id: str = Field(pattern=r"^[a-z0-9_\-]{1,32}$")
    text: str = Field(min_length=1, max_length=300)
    condition: Condition = Field(default_factory=Condition)
    check: CheckSpec | None = None
    ops: list[Op] = Field(default_factory=list)
    fail_ops: list[Op] = Field(default_factory=list)
    next: str | None = None                # node id, None = end
    fail_next: str | None = None           # U32: node after a failed check (the NPC's reaction); None = the talk ends
    # only turns the page: what its ops do is told by the next line and is not the player's decision (left out of the
    # dump when false: stored definitions and published hashes stay the same)
    page: bool = Field(default=False, exclude_if=lambda v: not v)


class DialogueAside(Strict):
    """What only the speaking hero understands of a line everybody hears (``condition``: when it does)."""
    text: str = Field(min_length=1, max_length=600)
    condition: Condition = Field(default_factory=Condition)


class DialogueNode(Strict):
    id: str = Field(pattern=r"^[a-z0-9_\-]{1,32}$")
    speaker: str = Field(max_length=60)
    text: str = Field(min_length=1, max_length=1200)
    options: list[DialogueOption] = Field(default_factory=list)
    audio: str | None = Field(default=None, pattern=ASSET_ID)   # U10: the line spoken (games without a GM only)
    aside: DialogueAside | None = Field(default=None, exclude_if=lambda v: v is None)
    # who answers this line when several heroes stand there: None — the speaking hero; ``any`` — whoever answers first,
    # each from their own list; ``vote`` — everybody once, one decision for all (``app.game.party``)
    party: Literal["any", "vote"] | None = Field(default=None, exclude_if=lambda v: v is None)
    # the answer is the speaking hero's own word («shall I strike?»): only who plays that hero gives it, so the GM does
    # not say it for a player with a phone (everywhere else in an open talk the GM may)
    own: bool = Field(default=False, exclude_if=lambda v: not v)


class DialogueStart(Strict):
    """Another first node for a later visit (0.3.3): taken when ``condition`` holds for the speaking hero."""
    node: str
    condition: Condition


class DialogueDef(DefBase):
    kind: Literal["dialogue"]
    universal: bool = True                 # False = story dialogue bound to a campaign
    start: str
    # the first entry whose condition holds opens the conversation instead of ``start`` (left out of the dump when
    # empty: stored definitions and published hashes from before the field stay the same)
    starts: list[DialogueStart] = Field(default_factory=list, max_length=16, exclude_if=lambda v: not v)
    nodes: list[DialogueNode] = Field(min_length=1)

    @model_validator(mode="after")
    def _graph(self) -> "DialogueDef":
        ids = {n.id for n in self.nodes}
        if self.start not in ids:
            raise ValueError("dialogue start node missing")
        for s in self.starts:
            if s.node not in ids:
                raise ValueError(f"starts: unknown node {s.node}")
        for n in self.nodes:
            if n.party == "vote" and any(o.check is not None for o in n.options):
                raise ValueError(f"node {n.id}: a decision of the whole party has no check of one hero")
            if n.party is not None and n.own:
                raise ValueError(f"node {n.id}: a question to the whole party is not one hero's own word")
            for o in n.options:
                if o.next is not None and o.next not in ids:
                    raise ValueError(f"option {o.id} points to unknown node {o.next}")
                if o.fail_next is not None and o.fail_next not in ids:
                    raise ValueError(f"option {o.id} points to unknown node {o.fail_next}")
                if o.fail_next is not None and o.check is None:
                    raise ValueError(f"option {o.id}: fail_next needs a check")
        return self


class GroupQuery(Strict):
    kinds: list[str] = Field(default_factory=list)
    subtypes: list[str] = Field(default_factory=list)
    tags_all: list[str] = Field(default_factory=list)
    setting: str | None = None


class GroupDef(DefBase):
    """Typed link: the purpose says what membership means; tags alone never open a door."""
    kind: Literal["group"]
    purpose: Literal["open", "fill", "encounter", "event_pool", "dialogue_pool", "reward", "quest_target",
                     "loot", "tool"]
    members: list[Ref] = Field(default_factory=list)
    query: GroupQuery | None = None
    combine: Literal["any"] = "any"        # holding ANY member satisfies an open group (no implicit AND)

    @model_validator(mode="after")
    def _non_empty(self) -> "GroupDef":
        if not self.members and self.query is None:
            raise ValueError("group needs explicit members or a query")
        return self


Definition = Annotated[Union[ClassDef, HeroTemplateDef, NpcDef, EnemyDef, WeaponDef, GearDef, ConsumableDef,
                             ToolDef, ItemDef, WorldObjectDef, EffectDef, AbilityDef, EventDef, EncounterDef,
                             QuestDef, DialogueDef, GroupDef],
                       Field(discriminator="kind")]

KINDS: tuple[str, ...] = ("class", "hero_template", "npc", "enemy", "weapon", "gear", "consumable", "tool", "item",
                          "world_object", "effect", "ability", "event", "encounter", "quest", "dialogue", "group")


class Catalog(Strict):
    """An in-memory resolved set of definitions (one version per id)."""
    defs: dict[str, Definition] = Field(default_factory=dict)

    def get(self, ref: str) -> Definition:
        return self.defs[ref]

    def of(self, kind: str) -> list[Definition]:
        return [d for d in self.defs.values() if d.kind == kind]

    def group_members(self, group_id: str) -> list[str]:
        g = self.defs[group_id]
        assert isinstance(g, GroupDef)
        out = list(g.members)
        if g.query is not None:
            q = g.query
            for d in sorted(self.defs.values(), key=lambda x: x.id):
                if q.kinds and d.kind not in q.kinds:
                    continue
                if q.subtypes and getattr(d, "subtype", None) not in q.subtypes:
                    continue
                if q.tags_all and not set(q.tags_all) <= set(d.tags):
                    continue
                if q.setting and d.setting != q.setting:
                    continue
                if getattr(d, "campaign_bound", False):
                    continue
                if d.status != "supported":
                    continue
                if d.id not in out:
                    out.append(d.id)
        return out
