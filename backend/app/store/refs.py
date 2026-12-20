"""Reference extraction for "where used" and package dependency closure.

References are typed by field name in the contracts (catalog.py / world.py); a value only counts when it
is also an existing id of the namespace being checked, so a free-text value never creates a link.
"""

from __future__ import annotations

from typing import Any, Iterable

DEF_SCALAR_KEYS = frozenset({
    "effect", "item", "group", "encounter", "quest", "class_id", "loot_group", "has_item", "has_item_in_group",
    "quest_active", "quest_done", "tool_group", "open_group", "fill_group", "ref", "target", "reward_group",
})
DEF_LIST_KEYS = frozenset({
    "abilities", "starting_items", "items", "equipped", "dialogues", "members", "events", "groups",
    "hero_templates", "allowed_classes", "contents",
})
DEF_DICT_KEY_KEYS = frozenset({"class_limits"})        # dict whose KEYS are definition ids
# `target` is a Ref in Objective but a Target literal in ops: these values are never references.
TARGET_LITERALS = frozenset({"self", "ally", "enemy", "any_character", "area", "object", "party"})


def candidate_def_refs(data: Any) -> set[str]:
    """Every string sitting in a reference-typed field anywhere in a JSON document."""
    out: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in DEF_SCALAR_KEYS and isinstance(v, str):
                    out.add(v)
                elif k in DEF_LIST_KEYS and isinstance(v, list):
                    out.update(x for x in v if isinstance(x, str))
                elif k in DEF_DICT_KEY_KEYS and isinstance(v, dict):
                    out.update(x for x in v if isinstance(x, str))
                walk(v)
        elif isinstance(node, list):
            for x in node:
                walk(x)

    walk(data)
    return out


def def_refs(data: Any, known: Iterable[str] | set[str], self_id: str | None = None) -> set[str]:
    known = known if isinstance(known, (set, frozenset)) else set(known)
    return {r for r in candidate_def_refs(data) if r in known and r != self_id}


def map_refs(campaign: dict) -> set[tuple[str, int]]:
    """(map_id, map_version) of every scene of a campaign document."""
    out = set()
    for s in campaign.get("scenes", []) or []:
        if isinstance(s, dict) and isinstance(s.get("map_id"), str):
            out.add((s["map_id"], int(s.get("map_version") or 1)))
    return out


def media_refs(data: Any) -> set[str]:
    """Asset ids referenced by media / image / atmosphere / audio / sfx / animation fields."""
    out: set[str] = set()

    def walk(node: Any, key: str | None = None) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("icon", "image", "audio", "asset", "cover", "illustration") and isinstance(v, str):
                    out.add(v)
                elif k in ("sfx", "animation") and isinstance(v, dict):
                    out.update(x for x in v.values() if isinstance(x, str))
                elif k == "atmosphere" and isinstance(v, list):
                    out.update(x for x in v if isinstance(x, str))
                walk(v, k)
        elif isinstance(node, list):
            for x in node:
                walk(x, key)

    walk(data)
    return out
