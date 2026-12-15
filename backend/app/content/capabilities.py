"""Catalog of what the engine really executes, per rule profile (N2, night slice).

The catalog is DERIVED from the executable code, not a parallel wish list:
  - `g1.v1` effects = the members of `app.adventure.scenario.Effect` (run by adventure.engine._run);
    map actions = `scenario.MAP_ACTIONS` (run by services.handlers.apply_actions);
    conditions = the fields of `scenario.Cond`; checks = `scenario.Check` (2d6 + stat vs dc);
    item uses = the three ItemDef kinds the engine knows (consumable heal, gear bonus, key).
  - `m1.v1` event actions = the members of `domain.state.Action`; GM commands = HANDLERS keys.
tests/test_night_content.py executes every advertised key through the real engine/handlers, so a
key without an executor fails the build. Product families from the spec that have no executor
are listed in FAMILIES with their honest status and are never offered as available.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from app.adventure import scenario as g1
from app.adventure.model import Stat
from app.domain import state as m1


class _U(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class UseHeal(_U):
    op: Literal["heal"]
    amount: int = Field(ge=1, le=20)


class UseStatBonus(_U):
    op: Literal["stat_bonus"]
    stat: Stat
    value: int = Field(ge=1, le=2)


class UseKey(_U):
    op: Literal["key"]


ITEM_USES: dict[str, type[_U]] = {"heal": UseHeal, "stat_bonus": UseStatBonus, "key": UseKey}


def compile_item_use(use: _U) -> dict[str, Any]:
    """Item use -> the G1 ItemDef fields the engine executes (no new mechanic)."""
    if isinstance(use, UseHeal):
        return {"kind": "consumable", "heal": use.amount}
    if isinstance(use, UseStatBonus):
        return {"kind": "gear", "bonus": {"stat": use.stat, "value": use.value}}
    return {"kind": "key"}


@dataclass(frozen=True)
class Capability:
    key: str
    kind: Literal["effect", "map_action", "condition", "check", "item_use", "choice_kind", "event_action",
                  "gm_command"]
    params: dict[str, Any]  # JSON schema of the parameters
    executor: str  # where the server executes it
    targets: tuple[str, ...] = ()
    visibility: str = "players see the result in the log/table"


def _effects() -> list[Capability]:
    out = []
    union = get_args(get_args(g1.Effect)[0])
    for cls in union:
        for do in get_args(cls.model_fields["do"].annotation):
            out.append(Capability(key=f"effect.{do}", kind="effect", params=cls.model_json_schema(),
                                  executor="app.adventure.engine._run",
                                  targets=("actor", "all", "<hero>") if "to" in cls.model_fields else ()))
    return out


def _g1() -> dict[str, Capability]:
    caps = _effects()
    caps += [Capability(key=f"map.{a}", kind="map_action", params={}, executor="app.services.handlers.apply_actions",
                        visibility="projector/table") for a in g1.MAP_ACTIONS]
    caps += [Capability(key=f"condition.{f}", kind="condition", params={}, executor="app.adventure.engine.cond_ok")
             for f in ("flag", "no_flag", "item", "no_item")]
    caps.append(Capability(key="check.stat", kind="check", params=g1.Check.model_json_schema(),
                           executor="app.adventure.engine.choose (2d6 + stat bonus vs dc, server RNG)"))
    caps += [Capability(key=f"item_use.{k}", kind="item_use", params=v.model_json_schema(),
                        executor="app.adventure.engine.use_item" if k == "heal" else
                        ("app.adventure.engine.check_bonus" if k == "stat_bonus" else "app.adventure.engine.cond_ok"))
             for k, v in ITEM_USES.items()]
    caps += [Capability(key=f"choice.{k}", kind="choice_kind", params={}, executor="app.adventure.engine.choose")
             for k in get_args(g1.Choice.model_fields["kind"].annotation)]
    return {c.key: c for c in caps}


def _m1() -> dict[str, Capability]:
    from app.services.handlers import HANDLERS
    caps = []
    for cls in get_args(get_args(m1.Action)[0]):
        for t in get_args(cls.model_fields["type"].annotation):
            caps.append(Capability(key=f"event.{t}", kind="event_action", params=cls.model_json_schema(),
                                   executor="app.services.handlers.apply_actions (event.trigger / story beat on_enter)"))
    caps += [Capability(key=f"command.{k}", kind="gm_command", params=spec.payload.model_json_schema(),
                        executor=f"app.services.handlers.{spec.fn.__name__}") for k, spec in HANDLERS.items()]
    return {c.key: c for c in caps}


PROFILES = ("g1.v1", "m1.v1")


def catalog(profile: str) -> dict[str, Capability]:
    if profile == "g1.v1":
        return _g1()
    if profile == "m1.v1":
        return _m1()
    raise KeyError(profile)


def public_catalog(profile: str) -> list[dict[str, Any]]:
    return [{"key": c.key, "kind": c.kind, "executor": c.executor, "targets": list(c.targets),
             "visibility": c.visibility} for c in catalog(profile).values()]


# Product families from the spec (02 §3.1) and what the engine really does with them today.
FAMILIES: dict[str, dict[str, str]] = {
    "character.hero": {"status": "executable", "how": "G1 HeroDef: 3 stats, hp, items; exactly 2 heroes"},
    "character.npc": {"status": "metadata_only", "how": "name/description/portrait; no behaviour"},
    "character.enemy": {"status": "metadata_only", "how": "no combat in the engine"},
    "item": {"status": "executable", "how": "heal (consumable), stat_bonus (gear), key (condition)"},
    "ability": {"status": "not_supported", "how": "no ability mechanic"},
    "condition_status": {"status": "not_supported", "how": "buffs/debuffs: ADR-0011 plan only"},
    "environment_object": {"status": "partial", "how": "map tokens show/hide; no states, no destruction"},
    "dialogue": {"status": "partial", "how": "talk choices with conditions/effects; no dialogue trees as a type"},
    "quest": {"status": "partial", "how": "a chain of nodes and flags; no quest system"},
    "event": {"status": "executable", "how": "G1 effects; M1 event actions via event.trigger / beat on_enter"},
    "map": {"status": "executable", "how": "library map ref or tb.core demo key; regions in cells"},
    "template": {"status": "executable", "how": "app.content.templates (structural, versioned)"},
    "combat": {"status": "not_supported", "how": "only checks and damage effects"},
}
