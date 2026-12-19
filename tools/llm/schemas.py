"""JSON schemas for constrained generation, derived from the engine's own Pydantic models.

The engine schema says what is STRUCTURALLY valid. For generation it is narrowed:
  * every reference field becomes an enum of ids that really exist (library + campaign registry + ids planned in
    the same request), so a model cannot invent ``effect: "stun"``;
  * service fields (origin, status, version, seed, media, …) are removed — the pipeline sets them;
  * the definition id must start with the campaign prefix.
The narrowed schema goes to llama.cpp as a grammar; the result is then re-validated by the real models.
"""

from __future__ import annotations

import copy
from typing import Annotated, Iterable, Union

from pydantic import Field, TypeAdapter

from . import config  # noqa: F401
from app.game import catalog as cat

CLASSES = {
    "class": cat.ClassDef, "hero_template": cat.HeroTemplateDef, "npc": cat.NpcDef, "enemy": cat.EnemyDef,
    "weapon": cat.WeaponDef, "gear": cat.GearDef, "consumable": cat.ConsumableDef, "tool": cat.ToolDef,
    "item": cat.ItemDef, "world_object": cat.WorldObjectDef, "effect": cat.EffectDef, "ability": cat.AbilityDef,
    "event": cat.EventDef, "encounter": cat.EncounterDef, "quest": cat.QuestDef, "dialogue": cat.DialogueDef,
    "group": cat.GroupDef,
}
ITEMISH = ("weapon", "gear", "consumable", "tool", "item", "world_object")
ANY = tuple(CLASSES)

# (schema $def / model title, field) -> kinds the reference may point to
REFS: dict[tuple[str, str], tuple[str, ...]] = {
    ("OpApplyEffect", "effect"): ("effect",),
    ("OpGiveItem", "item"): ITEMISH,
    ("OpGiveItem", "group"): ("group",),
    ("OpRemoveItem", "item"): ITEMISH,
    ("OpSpawnEncounter", "encounter"): ("encounter",),
    ("OpStartQuest", "quest"): ("quest",),
    ("Condition", "has_item"): ITEMISH,
    ("Condition", "has_item_in_group"): ("group",),
    ("Condition", "quest_active"): ("quest",),
    ("Condition", "quest_done"): ("quest",),
    ("CheckSpec", "tool_group"): ("group",),
    ("ClassDef", "abilities"): ("ability",),
    ("ClassDef", "starting_items"): ITEMISH,
    ("HeroTemplateDef", "class_id"): ("class",),
    ("HeroTemplateDef", "items"): ITEMISH,
    ("HeroTemplateDef", "equipped"): ITEMISH,
    ("CharacterBody", "abilities"): ("ability",),
    ("NpcDef", "dialogues"): ("dialogue",),
    ("EnemyDef", "loot_group"): ("group",),
    ("Interaction", "open_group"): ("group",),
    ("WorldObjectDef", "fill_group"): ("group",),
    ("EncounterMember", "ref"): ("enemy",),
    ("EncounterDef", "reward_group"): ("group",),
    ("Objective", "target"): ANY,
    ("Objective", "group"): ("group",),
    ("GroupDef", "members"): ANY,
}
SERVICE = ("origin", "status", "version", "seed", "family", "sets", "media", "setting", "tags")


def _enum_node(node: dict, values: list[str]) -> dict:
    """Replace the string part of a (possibly nullable / array) reference node by an enum of `values`."""
    if not values:
        return node
    if node.get("type") == "array":
        node = dict(node)
        node["items"] = {"enum": sorted(set(values)), "type": "string"}
        return node
    if "anyOf" in node:
        node = dict(node)
        node["anyOf"] = [({"enum": sorted(set(values)), "type": "string"} if a.get("type") == "string" else a)
                         for a in node["anyOf"]]
        return node
    if node.get("type") == "string":
        return {k: v for k, v in node.items() if k != "pattern"} | {"enum": sorted(set(values))}
    return node


def _narrow(obj: dict, title: str, known: dict[str, list[str]], prefix: str | None, top: bool) -> None:
    props = obj.get("properties")
    if not isinstance(props, dict):
        return
    for f in [f for f in props if f in SERVICE] if top else []:
        props.pop(f)
        if f in obj.get("required", []):
            obj["required"].remove(f)
    for f in list(props):
        kinds = REFS.get((title, f))
        if kinds:
            props[f] = _enum_node(props[f], [i for k in kinds for i in known.get(k, [])])
    if top and prefix and "id" in props:
        esc = prefix.replace(".", r"\.")
        props["id"] = {"type": "string", "pattern": f"^{esc}[a-z0-9_.-]{{1,60}}$"}
    if top:
        obj["required"] = sorted(set(obj.get("required", [])) | {"id", "name", "kind"} | ({"flavor"} if "flavor" in props else set()))


def definition_schema(kinds: Iterable[str], known: dict[str, list[str]], *, prefix: str | None = None,
                      min_items: int = 1, max_items: int = 12) -> dict:
    """Schema of {"definitions": [...]} with definitions of the given kinds only."""
    kinds = list(kinds)
    models = [CLASSES[k] for k in kinds]
    if len(models) == 1:
        sch = copy.deepcopy(TypeAdapter(models[0]).json_schema())
        defs = sch.pop("$defs", {})
        _narrow(sch, models[0].__name__, known, prefix, top=True)
        item = sch
    else:
        union = Annotated[Union[tuple(models)], Field(discriminator="kind")]
        sch = copy.deepcopy(TypeAdapter(union).json_schema())
        defs = sch.pop("$defs", {})
        for m in models:
            _narrow(defs[m.__name__], m.__name__, known, prefix, top=True)
        sch.pop("discriminator", None)
        item = sch
    top_names = {m.__name__ for m in models}
    for name, d in defs.items():
        if name not in top_names:
            _narrow(d, name, known, prefix, top=False)
    return {"type": "object", "additionalProperties": False, "required": ["definitions"],
            "properties": {"definitions": {"type": "array", "items": item, "minItems": min_items, "maxItems": max_items}},
            "$defs": defs}


def object_schema(properties: dict, required: list[str] | None = None) -> dict:
    """A small hand-written object schema for analysis / planning stages."""
    return {"type": "object", "additionalProperties": False, "properties": properties,
            "required": required if required is not None else list(properties)}


STR = {"type": "string"}


def str_list(min_items: int = 0, max_items: int = 30) -> dict:
    return {"type": "array", "items": STR, "minItems": min_items, "maxItems": max_items}
