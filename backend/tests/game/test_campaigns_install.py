"""All built-in campaigns: load, validate without errors, publish deterministically, unique names, and
install into a fresh temporary format-2 store through the store services (idempotent)."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import (CAMPAIGNS_DIR, builtin_ids, catalog_for, install_builtin, load_all, load_builtin,
                                        publish_builtin, validate_builtin)
from app.store.db import open_store

EXPECTED = {"black_tower", "key_and_door", "millers_letter", "arena_events", "fog_road", "free_table_roadside",
            "shadow_kingdom", "witches"}
SHIPPED = {"free_table_roadside", "shadow_kingdom", "witches"}     # the product; the rest are test fixtures


def test_all_builtins_present_and_names_unique():
    assert set(builtin_ids()) == EXPECTED
    assert set(builtin_ids(CAMPAIGNS_DIR)) == SHIPPED           # old experiments are not shipped to players
    catalog_for(load_all())                                    # raises on any id / name collision


@pytest.mark.parametrize("cid", sorted(EXPECTED))
def test_each_builtin_validates_and_publishes_deterministically(cid):
    b = load_builtin(cid)
    assert not [i for i in validate_builtin(b) if i.level == "error"]
    assert publish_builtin(b).content_hash == publish_builtin(b).content_hash


def test_install_into_temporary_store_is_idempotent(tmp_path):
    store = open_store(tmp_path / "data", seed=True)
    try:
        first = install_builtin(store)["campaigns"]
        assert set(first) == EXPECTED
        for cid, e in first.items():
            assert "error" not in e, (cid, e)
            assert e["draft"] == "created" and e["published"]["version"] == 1
            assert e["published"]["content_hash"] == publish_builtin(load_builtin(cid)).content_hash
        second = install_builtin(store)["campaigns"]
        for e in second.values():
            media = e.pop("media", None)        # a campaign with a media pack: the second import changes nothing
            assert media is None or (media["imported"] == 0 and not media["problems"]), media
            assert e == {"defs_imported": 0, "maps_created": 0, "draft": "kept", "published": "kept"}
    finally:
        close = getattr(store, "close", None)
        if close:
            close()
