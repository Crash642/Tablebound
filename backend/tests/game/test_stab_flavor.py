"""D28: players read an atmospheric line, the Workshop keeps the technical reference.

Every supported player-facing definition of the core library (weapons, gear, consumables, tools, ordinary items,
world objects) and every such definition of the built-in campaigns has a `flavor`; no flavour carries numbers,
mechanics vocabulary or the technical description; the player view's names carry the flavour and never the
description. The ballad sheet that read like a database note is the regression case."""

import re
import types

import pytest

from app.game.builtin_campaigns import builtin_ids, core_definitions, load_builtin
from app.game.views import _names

PLAYER_KINDS = {"weapon", "gear", "consumable", "tool", "item", "world_object", "ability"}
TECHNICAL = re.compile(r"\d|\+|−|проверк|сложност|урон|бонус|группа|групп[ыу]|наполнени|без игровых свойств|"
                       r"механик[аи] |модификатор|перезарядк|слот|ОЗ\b|используется в заданиях", re.I)


def _player_defs():
    out = [d for d in core_definitions() if d["kind"] in PLAYER_KINDS and d.get("status", "supported") == "supported"]
    for cid in builtin_ids():
        out += [d for d in load_builtin(cid).defs if d["kind"] in PLAYER_KINDS]
    return out


DEFS = _player_defs()


def test_every_player_facing_definition_has_flavor():
    missing = [d["id"] for d in DEFS if not d.get("flavor")]
    assert len(DEFS) > 400 and missing == []


@pytest.mark.parametrize("d", DEFS, ids=[d["id"] for d in DEFS])
def test_flavor_is_not_technical(d):
    f = d["flavor"]
    assert len(f) <= 400 and not TECHNICAL.search(f), f
    if d.get("origin") != "builtin" or d["id"].startswith("item."):
        assert f != d.get("description"), "the technical reference must not double as the player text"


def test_ballad_sheet_reads_like_a_thing_not_a_database_note():
    song = next(d for d in core_definitions() if d["id"] == "item.document.song")
    assert "Без игровых свойств" in song["description"]          # the Workshop reference keeps the mechanics
    assert "баллад" in song["flavor"] and "свойств" not in song["flavor"]


def test_view_names_carry_flavor_never_description():
    from app.game.builtin_campaigns import core_catalog
    cat = core_catalog()
    ctx = types.SimpleNamespace(catalog=cat)
    view = {"me": {"inventory": ["item.document.song", "weapon.axe.flaming"]},
            "objects": [{"ref": "world_object.container.cupboard", "contents": []}]}
    names = _names(ctx, view)
    for ref in ("item.document.song", "weapon.axe.flaming", "world_object.container.cupboard"):
        assert names[ref]["flavor"] == cat.defs[ref].flavor
        assert "description" not in names[ref]
        assert cat.defs[ref].description not in str(names)


def test_an_existing_library_gets_the_flavor_and_keeps_owner_edits(tmp_path):
    """A library seeded before D28 (version 1, no flavor) is upgraded by the normal start-up seeding: untouched
    entries get the new text, an entry the owner edited keeps the owner's version."""
    import json

    from app.store.db import open_store
    from app.store.library import CORE_DIR, Library

    old = tmp_path / "old_core"
    old.mkdir()
    for f in CORE_DIR.glob("*.json"):
        if f.name == "manifest.json":
            continue
        raw = json.loads(f.read_text(encoding="utf-8"))
        defs = raw["definitions"] if isinstance(raw, dict) and "definitions" in raw else raw
        for d in defs:
            if d.pop("flavor", None) is not None:
                d["version"] = 1
        (old / f.name).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    s = open_store(tmp_path / "data", seed=False)
    try:
        lib = Library(s)
        lib.seed_core(old)
        cur = lib.get("item.document.recipe")["definition"]
        lib.update("item.document.recipe", dict(cur, description="Бабушкин рецепт — моя правка"), expected_version=1)
        r = lib.seed_core()
        assert "item.document.song" in r["upgraded"] and "item.document.recipe" not in r["upgraded"]
        assert lib.get("item.document.song")["definition"]["flavor"].startswith("Пожелтевший листок")
        assert lib.get("item.document.recipe")["definition"]["description"] == "Бабушкин рецепт — моя правка"
    finally:
        s.close()
