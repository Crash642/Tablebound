"""U33 (0.3.0 rework §10): the shipped core leaves out records no shipped set uses and that are no useful
authoring template (tools/corpus/shipping.py); they live on in the fixture library.

Checked here on the real store services:
- everything the shipped campaigns, the free table and the procedural generator reach is still shipped;
- a profile an earlier build seeded with the 947-record core keeps every entry and every save: a published
  version that pinned a now-retired weapon/tool/event pool, a saved playthrough of it, resume, the role view and
  the campaign export/import into a profile created by the new build;
- a profile created by the new build gets none of the retired records.
"""

from __future__ import annotations

import json
import shutil
import sys
import uuid
from pathlib import Path

import pytest

from app.game import procedural
from app.game.builtin_campaigns import (_DEF, CAMPAIGNS_DIR, EXTRA_CORE_DIRS, catalog_for, core_files, install_builtin,
                                        load_builtin)
from app.game.catalog import Catalog
from app.game.validate import _walk_refs, referenced_defs
from app.store.campaigns import Campaigns
from app.store.content_upgrade import record_fresh_install, upgrade_builtin_content
from app.store.db import open_store
from app.store.library import CORE_DIR, Library
from app.store.playthroughs import Actor, PlayCommand, Playthroughs
from app.store.transfer import Exporter, Importer

REPO = Path(__file__).resolve().parents[3]
RETIRED_WEAPON = "weapon.sword.serrated"       # modifier_variant
RETIRED_TOOL = "tool.climb.ladder"             # tool_duplicate
RETIRED_POOL = "group.events.negative_road"    # theme_duplicate pool (its events retire with it)
HERO = "hero_template.warrior.veteran"


def _fixture_manifest() -> dict:
    return json.loads(next(d for d in EXTRA_CORE_DIRS if (d / "manifest.json").is_file()).joinpath("manifest.json")
                      .read_text(encoding="utf-8"))


def _retired() -> dict[str, str]:
    return {rid: why for why, entry in _fixture_manifest()["retired_from_shipping"].items() for rid in entry["ids"]}


def _shipped_core() -> dict[str, dict]:
    out = {}
    for p in core_files(CORE_DIR, extras=False):
        for e in json.loads(p.read_text(encoding="utf-8")):
            out[e["id"]] = e
    return out


def test_retired_records_are_named_with_reasons_and_not_shipped():
    retired, shipped = _retired(), _shipped_core()
    assert retired and not set(retired) & set(shipped)
    assert {RETIRED_WEAPON, RETIRED_TOOL, RETIRED_POOL} <= set(retired)
    reasons = _fixture_manifest()["retired_from_shipping"]
    assert all(entry["reason"] for entry in reasons.values())
    assert all(d.get("status", "supported") == "supported" for d in shipped.values())
    # the authoring kit stays: every class and ready hero, every base weapon/armour type, one exemplar per property
    kinds = {k: [d for d in shipped.values() if d["kind"] == k] for k in ("class", "hero_template", "weapon", "gear")}
    assert len(kinds["class"]) == 12 and len(kinds["hero_template"]) == 10
    bases = {d["id"].split(".")[1] for d in kinds["weapon"] if d["id"].endswith(".base")}
    assert bases == {d["id"].split(".")[1] for d in kinds["weapon"]}
    if str(REPO) not in sys.path:                        # the generator's rules (test_corpus imports it the same way)
        sys.path.insert(0, str(REPO))
    from tools.corpus import shipping
    assert set(shipping.WEAPON_EXEMPLARS.values()) | set(shipping.GEAR_EXEMPLARS.values()) <= set(shipped)


def test_everything_the_shipped_sets_reach_is_still_shipped():
    shipped = _shipped_core()
    base = Catalog(defs={k: _DEF.validate_python(v) for k, v in shipped.items()})
    bs = [load_builtin(p.name, CAMPAIGNS_DIR) for p in sorted(CAMPAIGNS_DIR.iterdir()) if (p / "campaign.json").is_file()]
    assert {b.id for b in bs} >= {"witches", "shadow_kingdom", "free_table_roadside"}
    cat = procedural.catalog_with_templates(catalog_for(bs, base))
    retired = set(_retired())
    for b in bs:
        found, missing = referenced_defs(b.campaign, b.maps, cat)
        assert not missing, (b.id, sorted(missing))
        assert not found & retired, (b.id, sorted(found & retired))
    roots = {g for t in procedural.THEMES.values() for g in (t.encounters, *t.events, *t.key_groups)}
    seen: set[str] = set()
    todo = sorted(roots)
    while todo:
        r = todo.pop()
        if r in seen:
            continue
        assert r in cat.defs, r
        seen.add(r)
        dump = cat.defs[r].model_dump(mode="json")
        nxt: set[str] = set(cat.group_members(r)) if dump["kind"] == "group" else set()
        dump.pop("members", None)
        _walk_refs(dump, nxt)
        todo.extend(sorted(nxt - seen))
    assert not seen & retired


def _old_core(tmp_path):
    """The core an earlier build shipped: today's shipped core plus every retired record (947 entries)."""
    core = tmp_path / "old_core"
    shutil.copytree(CORE_DIR, core)
    retired = set(_retired())
    for extra in EXTRA_CORE_DIRS:
        for f in extra.glob("*.json"):
            if f.name == "manifest.json":
                continue
            back = [e for e in json.loads(f.read_text(encoding="utf-8")) if e["id"] in retired]
            if back:
                mine = json.loads((core / f.name).read_text(encoding="utf-8")) if (core / f.name).exists() else []
                (core / f.name).write_text(json.dumps(mine + back, ensure_ascii=False), encoding="utf-8")
    return core


def _cmd(t: str, rev: int, **payload) -> PlayCommand:
    return PlayCommand(command_id=uuid.uuid4().hex, type=t, expected_revision=rev, payload=payload)


@pytest.fixture
def old_profile(tmp_path):
    """A profile the earlier build created and the owner played: a campaign of their own (a copy of the free table)
    whose chest holds a retired weapon and tool and whose inn draws from a retired event pool; published, played
    and saved."""
    core = _old_core(tmp_path)
    store = open_store(tmp_path / "data", seed=False)
    Library(store).seed_core(core)
    install_builtin(store, ids=["free_table_roadside"])
    record_fresh_install(store, core_dir=core)
    assert {RETIRED_WEAPON, RETIRED_TOOL, RETIRED_POOL} <= set(Library(store).all_current())

    camps = Campaigns(store)
    mine = json.loads(json.dumps(camps.get("free_table_roadside")["campaign"]))
    mine.update(id="my_roadside", name="Мой придорожный тракт", tags=["mine"])
    inn = mine["scenes"][0]
    cart = next(p for p in inn["placements"] if p["ref"] == "world_object.container.crate")
    cart.update(contents=[RETIRED_WEAPON, RETIRED_TOOL], pinned=True)
    inn["event_pool"]["groups"] = [RETIRED_POOL]
    camps.create(mine)
    pub = camps.publish("my_roadside")
    v1 = camps.get_version("my_roadside", pub["version"])
    assert {RETIRED_WEAPON, RETIRED_TOOL, RETIRED_POOL} <= set(v1["defs"])

    plays = Playthroughs(store)
    pid = plays.create("my_roadside", 1, "gm")["id"]
    r = plays.apply(pid, _cmd("start", 0, heroes=[{"id": "a", "name": "А", "template_id": HERO}],
                              dice_mode="digital", death_mode="permadeath"), Actor("gm"))
    assert r["status"] == "committed", r
    plays.save_and_finish(pid)
    yield store, core, pid, v1
    store.close()


def test_an_old_profile_keeps_its_entries_versions_and_saves_after_the_library_shrinks(old_profile, tmp_path):
    store, _old, pid, v1 = old_profile
    rep = upgrade_builtin_content(store, core_dir=CORE_DIR, ids=["free_table_roadside"])
    assert rep["changed"] and rep["backup"] and "error" not in rep["campaigns"]["free_table_roadside"], rep
    lib, camps, plays = Library(store), Campaigns(store), Playthroughs(store)
    # nothing is removed from the owner's library: retired is "not shipped", never "deleted"
    assert set(_retired()) <= set(lib.all_current())
    assert lib.where_used(RETIRED_WEAPON)["in_use"]
    # the published version is immutable and still backs the save
    assert camps.get_version("my_roadside", 1) == v1
    assert [s["playthrough_id"] for s in plays.list_saves()] == [pid]
    info = plays.resume(pid)
    assert info["campaign_version"] == 1 and info["state"]["started"]
    loaded_info, state = plays.load(pid)
    assert plays.view(loaded_info, state, Actor("gm"), lan=False)
    r = plays.apply(pid, _cmd("end_turn", info["revision"]), Actor("gm"))
    assert r["status"] in ("committed", "rejected")          # the engine runs on the pinned definitions
    # the owner's campaign can still be published again from their library
    assert camps.publish("my_roadside", only_if_changed=True)


def test_an_old_campaign_exported_from_an_old_profile_imports_into_a_new_one(old_profile, tmp_path):
    store, _old, _pid, _v1 = old_profile
    blob, warnings = Exporter(store).export_campaign("my_roadside")
    assert not [w for w in warnings if not w["code"].startswith("media_")], warnings     # icons are not local here
    fresh = open_store(tmp_path / "fresh", seed=False)        # the new build seeds the shrunk core
    try:
        Library(fresh).seed_core(CORE_DIR)
        have = set(Library(fresh).all_current())
        assert not have & set(_retired())
        rep = Importer(fresh).import_package(blob)
        assert {RETIRED_WEAPON, RETIRED_TOOL, RETIRED_POOL} <= set(rep["definitions"]), rep
        assert rep["campaign"] == "my_roadside"
        assert Campaigns(fresh).publish("my_roadside")["version"] == 1
    finally:
        fresh.close()
