"""All built-in campaigns: load, validate without errors, publish deterministically, unique names, and
install into a fresh temporary format-2 store through the store services (idempotent)."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import (CAMPAIGNS_DIR, builtin_ids, catalog_for, install_builtin, load_all, load_builtin,
                                        publish_builtin, validate_builtin)
from app.store.db import open_store

EXPECTED = {"black_tower", "key_and_door", "millers_letter", "arena_events", "fog_road", "free_table_roadside",
            "shadow_kingdom", "witches", "witches_spoon"}
SHIPPED = {"shadow_kingdom", "witches_spoon"}     # the product; the rest are test fixtures


def test_all_builtins_present_and_names_unique():
    assert set(builtin_ids()) == EXPECTED
    assert set(builtin_ids(CAMPAIGNS_DIR)) == SHIPPED           # old experiments are not shipped to players
    catalog_for(load_all())                                    # raises on any id / name collision


@pytest.mark.parametrize("cid", sorted(EXPECTED))
def test_each_builtin_validates_and_publishes_deterministically(cid):
    b = load_builtin(cid)
    assert not [i for i in validate_builtin(b) if i.level == "error"]
    assert publish_builtin(b).content_hash == publish_builtin(b).content_hash


def test_a_gift_of_furniture_is_refused():
    """give_item of a world object a hero cannot carry (a cart, a shelf) is an error: the shipped campaigns once
    did this, and a quest waiting for the 'item' could never be finished."""
    b = load_builtin("witches")
    cart = next(d for d in b.defs if d["id"] == "wt.obj.melon_cart")
    gift = next(op for it in cart["interactions"] for op in it["ops"] if op["op"] == "give_item")
    gift["item"], gift["group"] = "wt.obj.melon_cart", None
    codes = {i.code for i in validate_builtin(b) if i.level == "error"}
    assert "give_item_not_portable" in codes


def test_an_exit_too_narrow_for_the_whole_party_is_refused():
    """Audit C-STO-01: the street exit once sat at the end of a one-cell corridor — two cells to gather on, a party
    of three could never leave the first scene. The validator now counts the cells a party can stand on."""
    b = load_builtin("shadow_kingdom")
    street = next(m for m in b.maps.values() if m.id == "sk.map.street")
    exit_point = next(p for p in street.points if p.id == "to_garden")
    exit_point.cell.x, exit_point.cell.y = 1, 1
    errors = [i for i in validate_builtin(b) if i.level == "error"]
    assert [(i.code, i.ref) for i in errors] == [("exit_too_narrow", "street_to_garden")]


def test_a_fight_that_cannot_fit_its_scene_is_refused():
    """Audit C-STO-03: the bear's sabbath hunt once brought 4 enemies for a party of 2-3 to a mountain that allows
    3 — the engine refused it, the bear announced a hunt and nothing came."""
    b = load_builtin("witches")
    hunt = next(d for d in b.defs if d["id"] == "wt.enc.sabbath_hunt")
    hunt["members"][-1]["count"] = 2
    errors = [(i.code, i.scene) for i in validate_builtin(b) if i.level == "error"]
    assert ("encounter_too_big_for_scene", "mountain") in errors, errors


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


@pytest.mark.parametrize("cid", sorted(SHIPPED))
def test_shipped_media_installs_and_every_voice_speaks_the_current_text(tmp_path, cid):
    """§11/§12: the map art and the narration voice-over are imported with the campaign; a voice file is bound to
    the exact text of its point (sha256 in media/voice_index.json) — a changed text without a new recording fails
    here instead of reading an old sentence to the players."""
    import hashlib
    import json

    from app.game import stage
    from app.store.campaigns import voice_coverage
    from app.store.media import list_media

    b = load_builtin(cid)
    camp = json.loads((b.path / "campaign.json").read_text(encoding="utf-8"))
    idx = json.loads((b.path / "media" / "voice_index.json").read_text(encoding="utf-8"))
    points = [(s["id"], p) for s in camp["scenes"] for p in s.get("narrative", [])]
    if cid == "witches_spoon":
        points.extend((s["id"], op) for s in camp["scenes"] for t in s.get("triggers", [])
                      for op in t["ops"] if op.get("op") == "narrate" and op["text_id"].startswith("sp.c"))
    for sid, p in points:
        if p.get("audio"):
            rec = idx[p["audio"]]
            assert rec["text_sha"] == hashlib.sha256(camp["texts"][p["text_id"]].encode()).hexdigest(), (sid, p["id"])
            assert (b.path / "media" / rec["file"]).read_bytes()[:4] == b"OggS"
    edition = stage.read_edition(b.path)
    cov = voice_coverage(edition, set(idx))
    voiced_points = {p["audio"] for _, p in points if p.get("audio")}
    if stage.told(edition):
        # every place a line is spoken in counts, dialogues and choices included, and a missing file does not
        said = [x for x in stage.lines(edition).values() if x.text.strip()]
        assert len(points) < cov["points"] <= len(said) and cov["state"] == "partial"
        assert cov["voiced"] == sum(bool(x.audio) for x in said) and voice_coverage(edition, set())["state"] == "none"
    else:
        assert cov["points"] == len(points) and cov["voiced"] == sum(bool(p.get("audio")) for _, p in points) > 0
    # U10: the dialogue lines and the triggers' narration of a game without a GM — same rule, each bound file speaks
    # exactly the text it is bound to, and nothing in the index is left unbound
    defs = json.loads((b.path / "defs.json").read_text(encoding="utf-8"))["definitions"]
    if cid == "shadow_kingdom":
        assert all(n.get("audio") for d in defs if d.get("kind") == "dialogue" for n in d["nodes"])

    # The Spoon also narrates quest rewards and choices. A line can appear in multiple branches.
    def bindings(value):
        if isinstance(value, dict):
            if value.get("audio"):
                yield value["audio"], value.get("text") or camp["texts"][value["text_id"]]
            for child in value.values():
                yield from bindings(child)
        elif isinstance(value, list):
            for child in value:
                yield from bindings(child)

    spoken = set()
    for aid, text in bindings([camp, defs]):
        rec = idx[aid]
        # A hero's choice also appears in the narration with the speaker label.
        canonical = camp["texts"].get(aid.replace("sp.v.", "sp.", 1)) if aid.startswith("sp.v.") else None
        if canonical and canonical.endswith(" — " + text):
            text = canonical
        assert rec["text_sha"] == hashlib.sha256(text.encode()).hexdigest(), aid
        assert (b.path / "media" / rec["file"]).read_bytes()[:4] == b"OggS"
        spoken.add(aid)
    # the lines an earlier edition spoke stay for its saves, each of them named (0.3.3, media/previous_edition.json)
    earlier = b.path / "media" / "previous_edition.json"
    kept = set(json.loads(earlier.read_text(encoding="utf-8"))["media"]) & set(idx) if earlier.is_file() else set()
    assert voiced_points <= spoken and not spoken & kept and spoken | kept == set(idx)
    store = open_store(tmp_path / "data", seed=True)
    try:
        install_builtin(store)
        have = {m["id"]: m["kind"] for m in list_media(store)}
        for sid, p in points:
            if p.get("audio"):
                assert have.get(p["audio"]) == "voice"
        for aid in spoken:
            assert have.get(aid) == "voice", aid
        for m in json.loads((b.path / "media" / "asset_manifest.json").read_text(encoding="utf-8"))["assets"]:
            assert m["id"] in have, m["id"]
    finally:
        close = getattr(store, "close", None)
        if close:
            close()
