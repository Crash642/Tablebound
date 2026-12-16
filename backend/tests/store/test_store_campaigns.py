"""Maps / campaigns: versions, pinning (A05), publish gating, launch catalog without spoilers."""

import json
import sys

import pytest
from .helpers import a_campaign, a_map, door

from app.store.campaigns import Campaigns
from app.store.errors import Conflict, Gated, Invalid
from app.store.library import Library
from app.store.maps import Maps


def test_map_versions_unique_names_and_delete_in_use(store):
    maps = Maps(store)
    maps.create(a_map())
    with pytest.raises(Conflict):
        maps.create(a_map("map.other", "  ЗАЛ "))
    m2 = maps.update("map.hall", dict(a_map(), description="v2"), expected_version=1)
    assert m2["version"] == 2 and maps.get("map.hall", 1)["superseded"] is True
    with pytest.raises(Conflict):
        maps.update("map.hall", a_map(), expected_version=1)
    with pytest.raises(Invalid):
        maps.create({"id": "map.bad", "name": "Плохая", "grid": {"cols": 2, "rows": 2, "cell_px": 10},
                     "blocked": ["..", "x."]})
    Campaigns(store).create(a_campaign())
    with pytest.raises(Conflict) as e:
        maps.delete("map.hall")
    assert e.value.params["used_by"]["campaigns"][0]["id"] == "camp.one"


def test_campaign_draft_crud_and_names(store):
    camps = Campaigns(store)
    c = camps.create(a_campaign())
    assert c["rev"] == 1 and c["missing_maps"] == ["map.hall@1"]
    with pytest.raises(Conflict):
        camps.create(a_campaign("camp.two", "башня"))
    c = camps.update("camp.one", dict(a_campaign(), premise="новое"), expected_rev=1)
    assert c["rev"] == 2
    with pytest.raises(Conflict):
        camps.update("camp.one", a_campaign(), expected_rev=1)
    camps.delete("camp.one")
    assert camps.list() == []


def test_publish_gated_without_module(store, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.game.publish", None)   # import -> ImportError
    monkeypatch.setitem(sys.modules, "app.game.validate", None)
    Maps(store).create(a_map())
    Campaigns(store).create(a_campaign())
    with pytest.raises(Gated) as e:
        Campaigns(store).publish("camp.one")
    assert e.value.status == 501
    with pytest.raises(Gated):
        Campaigns(store).validate("camp.one")


def test_publish_refused_keeps_nothing(store, publish_module):
    def boom(*a):
        err = ValueError("door without key")
        err.issues = [{"level": "error", "code": "unreachable", "message": "нет ключа"}]
        raise err
    publish_module.publish = boom
    Maps(store).create(a_map())
    Campaigns(store).create(a_campaign())
    with pytest.raises(Invalid) as e:
        Campaigns(store).publish("camp.one")
    assert e.value.code == "publish_refused" and e.value.params["issues"][0]["code"] == "unreachable"
    assert Campaigns(store).versions("camp.one") == []


def test_published_version_pinned_against_library_and_map_edits(published):
    store = published
    lib, maps, camps = Library(store), Maps(store), Campaigns(store)
    v1 = camps.get_version("camp.one", 1)
    assert set(v1["defs"]) == {"obj.door", "group.keys", "item.key"}
    assert v1["content_hash"] and len(v1["content_hash"]) == 64
    # edit the library and the map after publication
    lib.rename("item.key", "Золотой ключ")
    lib.update("obj.door", dict(door("obj.door", "Дверь подвала", "group.keys"), description="изменено"))
    maps.update("map.hall", dict(a_map(objects=[]), description="без двери"))
    again = camps.get_version("camp.one", 1)
    assert again == v1                                   # byte-for-byte the same stored version
    assert again["defs"]["item.key"]["name"] == "Ржавый ключ"
    # a new publication is a deliberate new version; the old one stays
    camps.publish("camp.one")
    v2 = camps.get_version("camp.one", 2)
    assert v2["defs"]["item.key"]["name"] == "Золотой ключ" and camps.get_version("camp.one", 1) == v1
    assert [v["version"] for v in camps.versions("camp.one")] == [1, 2]
    with pytest.raises(Conflict):
        camps.delete("camp.one")                         # published versions protect the draft


def test_same_map_in_two_campaigns(published, publish_module):
    camps = Campaigns(published)
    camps.create(a_campaign("camp.two", "Руины"))
    camps.publish("camp.two")
    a, b = camps.get_version("camp.one", 1), camps.get_version("camp.two", 1)
    assert a["maps"]["map.hall@1"] == b["maps"]["map.hall@1"]
    assert a["campaign_id"] != b["campaign_id"]


def test_launch_catalog_has_no_spoilers(published):
    cards = Campaigns(published).launch_catalog()
    assert len(cards) == 1
    c = cards[0]
    assert c["name"] == "Башня" and c["premise"] == "Открытое начало" and c["players"] == {"min": 1, "max": 2}
    assert c["completion"] == "not_started"
    raw = json.dumps(cards, ensure_ascii=False)
    for spoiler in ("СЕКРЕТ", "дракон", "Финал-спойлер", "Подвал", "obj.door", "item.key"):
        assert spoiler not in raw
