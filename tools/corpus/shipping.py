"""What the shipped core leaves out (U33, corpus cleanup of the 0.3.0 rework).

The generator still builds the whole corpus (same ids, seeds and bytes); this module only decides which records
are NOT shipped in ``backend/content/library/core``. They move to the fixture library
(``backend/tests/fixtures/library/core``) next to the legacy story templates: the regression suite, the e2e servers
and the balance/perf tools keep reading them there, nothing is deleted from history, and a store that an earlier
build seeded keeps every entry it has (the content upgrade never removes library entries; a published campaign
version pins its own definition snapshots).

Kept on purpose (not "unused"): everything the shipped campaigns, the free table and the procedural generator
reach (directly or through groups, rewards, contents, encounters, effects, abilities and the lobby's classes and
ready heroes) — and the Workshop's authoring kit: every class, ability and ready hero, every enemy and encounter,
every world object (doors, keys, traps, levers, containers, obstacles, transitions), every effect tier, every
consumable, every item and every distinct tool, plus every group that an author can pick (fill, loot, reward, open,
tool, encounter, quest-target and the theme event pools that remain).

Left out, by rule (``retired(records)`` returns id -> reason key; the reasons are written to the fixture manifest):
- ``unsupported``: records whose status is not ``supported`` (tools waiting for a mechanic, research candidates):
  the game cannot play them;
- ``modifier_variant``: the type x property matrix of weapons and of armour/shields. Every base type stays, and
  one exemplar per property (``WEAPON_EXEMPLARS`` / ``GEAR_EXEMPLARS``) shows the property; an author derives
  any other combination from them in the Workshop (copy + edit);
- ``theme_duplicate``: copies of a random event family for the road and ruins contexts, which no shipped
  campaign, the free table or the procedural generator uses, when the same family stays in a used context
  (village, forest, dungeon, crypt);
- ``unused_context``: the few road/ruins events whose family has no copy elsewhere (one "healer" event): left
  alone it would make a one-event pool, and no shipped set draws from that context;
- ``legacy_story``: the generic "story" beats of the first corpus (and their pools): they only set story flags
  that the archived quest templates read;
- ``tool_duplicate``: a tool mechanically identical to a kept tool of the same tool group (``TOOL_DUPLICATES``);
- ``emptied_group``: a group (without a query) whose every member left — computed by the split, never listed.
"""

from __future__ import annotations

REASONS = {
    "unsupported": "статус не supported (ждёт механику / кандидат исследования): в игре не работает",
    "modifier_variant": "вариант матрицы «тип × свойство» оружия/доспехов: базовый тип и один образец свойства "
                        "остаются, остальное автор собирает в Мастерской копированием",
    "theme_duplicate": "копия семейства случайных событий для контекста дороги/руин, который не используют ни кампании, "
                       "ни свободный стол, ни генератор; то же семейство остаётся в используемом контексте",
    "unused_context": "событие контекста дороги/руин без копий в используемых контекстах: одно в своём пуле, "
                      "поставляемые наборы этот контекст не используют",
    "legacy_story": "общий «сюжетный» шаблон первого корпуса: ставит флаги, которые читают только архивные шаблоны заданий",
    "tool_duplicate": "механически тот же инструмент той же группы, что и оставленный",
    "emptied_group": "группа без запроса, все участники которой ушли из поставки",
}

WEAPON_EXEMPLARS = {
    "flaming": "weapon.sword.flaming",
    "frost": "weapon.staff.frost",          # also the mage's ready hero's weapon
    "heavy": "weapon.crossbow.heavy",
    "hexing": "weapon.grimoire.hexing",
    "long": "weapon.shortbow.long",
    "poisoned": "weapon.dagger.poisoned",
    "precise": "weapon.rapier.precise",
    "serrated": "weapon.axe.serrated",
    "stunning": "weapon.mace.stunning",
}
GEAR_EXEMPLARS = {
    "blackened": "gear.leather.blackened",
    "fireproof": "gear.chain.fireproof",
    "insulated": "gear.padded.insulated",
    "light": "gear.tower.light",
    "mirrored": "gear.buckler.mirrored",
    "reinforced": "gear.round.reinforced",
    "soaked": "gear.leather.soaked",
    "warded": "gear.robe.warded",
}
# retired -> the kept tool it duplicates (generate.py checks that both have the same mechanical signature)
TOOL_DUPLICATES = {
    "tool.climb.ladder": "tool.climb.rope",
    "tool.cut.sickle": "tool.cut.machete",
    "tool.dig.trowel": "tool.dig.shovel",
    "tool.holy.prayer_beads": "tool.holy.symbol",
    "tool.lockpick.hairpin": "tool.lockpick.wire",
    "tool.trap.probe": "tool.trap.pliers",
}
USED_CONTEXTS = frozenset({"village", "forest", "dungeon", "crypt"})
UNUSED_CONTEXTS = frozenset({"road", "ruins"})


def _variant(rec: dict, exemplars: dict[str, str], ids: set[str]) -> bool:
    _kind, typ, prop = rec["id"].split(".")
    return (prop != "base" and f"{rec['kind']}.{typ}.base" in ids and prop in exemplars
            and exemplars[prop] != rec["id"])


def retired(records: dict[str, dict]) -> dict[str, str]:
    """id -> reason key for every shipped-core record that leaves the shipped package (see the module docstring)."""
    ids = set(records)
    for exemplar in (*WEAPON_EXEMPLARS.values(), *GEAR_EXEMPLARS.values(), *TOOL_DUPLICATES.values()):
        if exemplar not in ids:
            raise ValueError(f"kept exemplar {exemplar} is not in the corpus")
    used_families = {r["family"] for r in records.values()
                     if r["kind"] == "event" and USED_CONTEXTS & set(r.get("contexts", []))}
    out: dict[str, str] = {}
    for rid in sorted(records):
        rec = records[rid]
        kind = rec["kind"]
        if rec["status"] != "supported":
            out[rid] = "unsupported"
        elif kind == "weapon" and _variant(rec, WEAPON_EXEMPLARS, ids):
            out[rid] = "modifier_variant"
        elif kind == "gear" and _variant(rec, GEAR_EXEMPLARS, ids):
            out[rid] = "modifier_variant"
        elif kind == "event" and rec.get("category") == "story":
            out[rid] = "legacy_story"
        elif kind == "group" and rec.get("purpose") == "event_pool" and "story" in (rec.get("query") or {}).get("tags_all", []):
            out[rid] = "legacy_story"
        elif kind == "event" and rec.get("contexts") and set(rec["contexts"]) <= UNUSED_CONTEXTS:
            out[rid] = "theme_duplicate" if rec["family"] in used_families else "unused_context"
        elif rid in TOOL_DUPLICATES:
            out[rid] = "tool_duplicate"
    return out
