"""P0 (manual test round 2): ready-made heroes of built-in campaigns on a store created by an EARLIER build.

The earlier build seeded the corpus revision-1 hero templates (e.g. «Берсерк-соплеменник»: intellect 0 with the
berserker's -1) and published every built-in campaign against them; a newer build fixed the templates (corpus
revision 2) but only a NEW data folder got them, so on the owner's existing store 252 of 300 campaign x template
launches were refused. The store now upgrades built-in content on start (app.store.content_upgrade) and the
lobby never offers a template its own rules refuse. The stat validation itself is unchanged.
"""

from __future__ import annotations

import json
import shutil

import pytest

from app.game.builtin_campaigns import EXTRA_CORE_DIRS, builtin_ids, install_builtin
from app.game.world import CampaignVersion
from app.play.lobby import allowed_templates, template_problem
from app.store.campaigns import Campaigns
from app.store.content_upgrade import META_STAMP, upgrade_builtin_content
from app.store.db import StoreMeta, open_store
from app.store.library import CORE_DIR, Library

from game.campaign_driver import Driver, template_hero  # tests/game (on sys.path like game.factory)

TRIBAL = "hero_template.berserker.tribal"
OLD_TRIBAL = {"dexterity": 1, "endurance": 3, "intellect": 0, "luck": 0, "perception": 2, "strength": 4}


def _old_store(tmp_path):
    """A store as the earlier build left it: tribal at corpus revision 1, Black Tower published against it,
    no record of managed content (legacy)."""
    core = tmp_path / "old_core"
    shutil.copytree(CORE_DIR, core)
    for extra in EXTRA_CORE_DIRS:                 # the earlier build shipped the legacy templates in its core too
        for f in extra.glob("*.json"):
            if f.name == "manifest.json":
                continue
            mine = json.loads((core / f.name).read_text(encoding="utf-8")) if (core / f.name).exists() else []
            (core / f.name).write_text(json.dumps(mine + json.loads(f.read_text(encoding="utf-8")), ensure_ascii=False), encoding="utf-8")
    p = core / "hero_template.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    for t in data:
        if t["id"] == TRIBAL:
            t.update(version=1, base_stats=dict(OLD_TRIBAL))
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    store = open_store(tmp_path / "data", seed=False)
    Library(store).seed_core(core)
    rep = install_builtin(store, ids=["black_tower"])["campaigns"]["black_tower"]
    assert rep["published"]["version"] == 1, rep
    return store


def _version(store, cid, v):
    return Campaigns(store).get_version(cid, v)


def _start(version: dict, template: str):
    return Driver(CampaignVersion.model_validate(version), [template_hero("a", template)])


def test_old_store_gets_the_corrected_templates_in_a_new_version(tmp_path):
    store = _old_store(tmp_path)
    v1 = _version(store, "black_tower", 1)
    assert v1["defs"][TRIBAL]["base_stats"] == OLD_TRIBAL
    # the earlier publication: the engine still refuses the template (validation is not weakened) and the lobby
    # no longer offers it, with the reason
    with pytest.raises(AssertionError):
        _start(v1, TRIBAL)
    assert TRIBAL not in {t["id"] for t in allowed_templates(v1)}
    assert template_problem(v1, TRIBAL)["code"] == "stat_below_class_penalty"

    rep = upgrade_builtin_content(store, ids=["black_tower"])
    assert rep["changed"] and rep["backup"] and (store.data_dir / "backups" / rep["backup"]).is_file()
    assert rep["core"]["upgraded"] == 1 and rep["core"]["imported"] == 0
    bt = rep["campaigns"]["black_tower"]
    assert "error" not in bt and bt["published"]["version"] == 2, bt

    v2 = _version(store, "black_tower", 2)
    assert v2["defs"][TRIBAL]["base_stats"]["intellect"] == 1
    assert TRIBAL in {t["id"] for t in allowed_templates(v2)}
    _start(v2, TRIBAL)                                                      # no rejection
    # the published version 1 is immutable: playthroughs that pinned it keep exactly what they had
    assert _version(store, "black_tower", 1) == v1
    assert Campaigns(store).launch_catalog()[0]["versions"] == 2           # new games take the new version

    again = upgrade_builtin_content(store, ids=["black_tower"])
    assert again == {"changed": False, "backup": None, "core": None, "campaigns": {}}


def test_owner_edits_and_deletions_are_kept(tmp_path):
    store = _old_store(tmp_path)
    lib, camps = Library(store), Campaigns(store)
    mine = dict(lib.get(TRIBAL)["definition"], description="Мой собственный берсерк")
    lib.update(TRIBAL, mine)                                                # the owner's own version 2
    gone = next(i for i in sorted(lib.all_current()) if i.startswith("tool.") and not lib.where_used(i)["in_use"])
    lib.delete(gone)                                                        # the owner removed a core entry
    draft = camps.get("black_tower")
    camps.update("black_tower", dict(draft["campaign"], description="Моя версия башни"), expected_rev=draft["rev"])

    rep = upgrade_builtin_content(store, ids=["black_tower"])
    assert lib.get(TRIBAL)["definition"]["description"] == "Мой собственный берсерк"
    assert gone not in lib.all_current()
    bt = rep["campaigns"]["black_tower"]
    assert bt["draft"] == "owner_edited" and bt["published"] == "kept"
    assert [v["version"] for v in camps.versions("black_tower")] == [1]


def test_fresh_store_records_its_content_and_the_next_start_changes_nothing(tmp_path):
    first = open_store(tmp_path / "data", builtin=True)
    assert set(first.builtin_report["campaigns"]) == set(builtin_ids())
    with first.sm() as db:
        assert db.get(StoreMeta, META_STAMP) is not None
    second = open_store(tmp_path / "data", builtin=True)
    assert second.builtin_report == {"changed": False, "backup": None, "core": None, "campaigns": {}}
    assert not (tmp_path / "data" / "backups").exists() or not any((tmp_path / "data" / "backups").iterdir())


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    return open_store(tmp_path_factory.mktemp("fresh") / "data", builtin=True)


@pytest.mark.parametrize("cid", sorted(builtin_ids()))
def test_every_supported_ready_made_hero_starts_every_builtin_campaign(fresh, cid):
    camps = Campaigns(fresh)
    v = camps.get_version(cid, camps.versions(cid)[-1]["version"])
    supported = sorted(k for k, d in v["defs"].items() if d.get("kind") == "hero_template"
                       and d.get("status", "supported") == "supported")
    offered = [t["id"] for t in allowed_templates(v)]
    assert sorted(offered) == supported and len(offered) >= 10       # the recommended ones first (test_lobby)
    for tid in offered:
        d = _start(v, tid)
        assert d.pt.started and d.pt.characters["a"].template_id == tid


def test_the_content_stamp_ignores_line_endings(tmp_path):
    """The same shipped content checked out with CRLF (Windows, autocrlf) or LF is the same content: no upgrade
    and no backup only because a different checkout built the app."""
    from app.store.content_upgrade import content_stamp
    lf, crlf = tmp_path / "lf", tmp_path / "crlf"
    for d, eol in ((lf, b"\n"), (crlf, b"\r\n")):
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "a.json").write_bytes(b'{' + eol + b'  "id": "x"' + eol + b'}' + eol)
    empty = tmp_path / "none"
    assert content_stamp(lf, empty) == content_stamp(crlf, empty)
    (crlf / "sub" / "a.json").write_bytes(b'{\r\n  "id": "y"\r\n}\r\n')
    assert content_stamp(lf, empty) != content_stamp(crlf, empty)


def test_a_builtin_no_longer_shipped_leaves_the_new_game_catalog_but_keeps_its_versions(tmp_path):
    """An existing profile from a build that shipped Black Tower: after the update it is not offered for a new
    game, its published version stays (a save pinned to it keeps working), the new campaigns appear."""
    from app.store.content_upgrade import record_fresh_install, retired_campaigns
    store = open_store(tmp_path / "data")
    install_builtin(store, ids=["black_tower", "free_table_roadside"])
    record_fresh_install(store)                                    # «black_tower» is a managed built-in now
    camps = Campaigns(store)
    assert "black_tower" in {c["campaign_id"] for c in camps.launch_catalog()}
    rep = upgrade_builtin_content(store, ids=["free_table_roadside", "witches", "shadow_kingdom"], force=True)
    assert rep["retired"] == ["black_tower"]
    offered = {c["campaign_id"] for c in camps.launch_catalog()}
    assert "black_tower" not in offered and {"witches", "shadow_kingdom", "free_table_roadside"} <= offered
    assert camps.get_version("black_tower", 1)["campaign_id"] == "black_tower"     # pinned saves keep working
    assert retired_campaigns(store) == {"black_tower"}
    store.close()


def test_a_taken_name_never_keeps_the_new_content_away(tmp_path):
    """0.3.3: a build ships a map under a new id and the title of the map it replaces, and a new definition the
    owner already has something called like. Both used to stop the whole campaign at its old version."""
    from app.game.builtin_campaigns import EXTRA_DIRS

    src = next(d / "key_and_door" for d in EXTRA_DIRS if (d / "key_and_door").is_dir())
    old, new = tmp_path / "old", tmp_path / "new"
    shutil.copytree(src, old / "key_and_door")
    shutil.copytree(src, new / "key_and_door")
    store = open_store(tmp_path / "data", seed=False)
    lib, camps = Library(store), Campaigns(store)
    lib.seed_core()
    assert install_builtin(store, root=old)["campaigns"]["key_and_door"]["published"]["version"] == 1
    v1 = camps.get_version("key_and_door", 1)

    def edit(rel, fn):
        p = new / "key_and_door" / rel
        data = json.loads(p.read_text(encoding="utf-8"))
        p.write_text(json.dumps(fn(data) or data, ensure_ascii=False), encoding="utf-8")

    edit("maps/kd.map.yard.json", lambda m: m.update(id="kd.map.yard.next", description="Двор после дождя"))
    (new / "key_and_door/campaign.json").write_text(
        (new / "key_and_door/campaign.json").read_text(encoding="utf-8").replace("kd.map.yard", "kd.map.yard.next"),
        encoding="utf-8")
    chest = next(d for d in json.loads((src / "defs.json").read_text(encoding="utf-8"))["definitions"]
                 if d["id"] == "kd.chest.pantry")
    # the chest gets a new title, and a new entry takes the old one: no conflict once the first is upgraded
    edit("defs.json", lambda f: f.update(definitions=[
        dict(d, name="Сундук старого охотника") if d["id"] == "kd.chest.pantry" else d for d in f["definitions"]
    ] + [dict(chest, id="kd.chest.second"), dict(chest, id="kd.chest.mine", name="Мой сундук")]))
    lib.create(dict(chest, id="own.chest", name="Мой сундук", version=1))        # the owner's own entry

    rep = upgrade_builtin_content(store, campaigns_dir=new, ids=["key_and_door"])["campaigns"]["key_and_door"]
    assert "error" not in rep and rep["published"]["version"] == 2, rep
    assert sorted(rep["renamed"]) == ["kd.chest.mine", "kd.map.yard.next"]
    names = {i: d["name"] for i, d in lib.all_current().items() if "chest" in i and i.startswith(("kd.", "own."))}
    assert names == {"kd.chest.pantry": "Сундук старого охотника", "kd.chest.second": chest["name"],
                     "own.chest": "Мой сундук", "kd.chest.mine": "Мой сундук (новая)"}
    v2 = camps.get_version("key_and_door", 2)
    assert "kd.map.yard.next@1" in v2["maps"] and camps.get_version("key_and_door", 1) == v1

    # the next content change does not upgrade the renamed entries again
    edit("campaign.json", lambda c: c.update(description="Новое описание"))
    rep = upgrade_builtin_content(store, campaigns_dir=new, ids=["key_and_door"])["campaigns"]["key_and_door"]
    assert rep["defs_upgraded"] == rep["defs_imported"] == rep["maps_created"] == 0 and "maps_differ" not in rep, rep
    assert rep["published"]["version"] == 3
