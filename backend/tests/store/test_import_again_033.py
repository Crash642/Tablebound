"""0.3.3 W11 — a friend sends the corrected campaign a week later. Every way out the import window offered was closed: a new
name did not free the campaign's id, a changed card could only stay as it was, a corrected map could not come in at all.
W29 — a campaign whose scenes stand on two versions of one map could not be imported even on an empty computer."""

import pytest

from app.store.campaigns import Campaigns
from app.store.db import open_store
from app.store.errors import Conflict
from app.store.library import Library
from app.store.maps import Maps
from app.store.transfer import Exporter, Importer

from .helpers import a_campaign, a_map, item


@pytest.fixture
def src(tmp_path):
    s = open_store(tmp_path / "src", seed=False)
    Library(s).create(item("item.key", "Ржавый ключ"))
    Maps(s).create(a_map())
    Campaigns(s).create(a_campaign(placements=[{"id": "k", "ref": "item.key", "cell": {"x": 1, "y": 0}}]))
    yield s
    s.close()


@pytest.fixture
def dst(tmp_path):
    s = open_store(tmp_path / "dst", seed=False)
    yield s
    s.close()


def hall(description):
    return a_map() | {"description": description}


def _package(store):
    return Exporter(store).export_campaign("camp.one")[0]


def _conflicts(store, data, res=None):
    with pytest.raises(Conflict) as e:
        Importer(store).import_package(data, resolutions=res)
    return {c["entry"]: c["resolutions"] for c in e.value.params["conflicts"]}


def test_the_same_package_comes_in_again_as_a_copy_when_it_gets_a_new_name(src, dst):
    data = _package(src)
    Importer(dst).import_package(data)
    assert _conflicts(dst, data) == {"campaign:camp.one": ["new_id"]}
    # the window sends a name and nothing else: the id is the program's business
    r = Importer(dst).import_package(data, resolutions={"campaign:camp.one": {"action": "new_id", "name": "Копия друга"}})
    assert r["campaign"] not in (None, "camp.one") and r["definitions"] == [] and r["maps"] == []
    assert {c["name"] for c in Campaigns(dst).list()} == {"Копия друга", Campaigns(dst).get("camp.one")["name"]}


def test_the_corrected_campaign_comes_in_beside_the_earlier_one(src, dst):
    Importer(dst).import_package(_package(src))
    Library(src).update("item.key", item("item.key", "Ржавый ключ", description="с биркой"), 1)
    Maps(src).update("map.hall", hall("без лишней стены"), 1)
    c = Campaigns(src).get("camp.one")
    draft = c["campaign"]
    draft["scenes"][0]["map_version"] = 2
    Campaigns(src).update("camp.one", draft, c["rev"])
    data = _package(src)
    assert _conflicts(dst, data) == {"definition:item.key": ["use_existing", "take"], "map:map.hall": ["take"], "campaign:camp.one": ["new_id"]}
    res = {"definition:item.key": {"action": "take"}, "map:map.hall": {"action": "take"}, "campaign:camp.one": {"action": "new_id", "name": "Исправленная"}}
    r = Importer(dst).import_package(data, resolutions=res)
    assert Library(dst).get("item.key")["version"] == 2 and Library(dst).get("item.key")["definition"]["description"] == "с биркой"
    assert Maps(dst).get("map.hall", 2)["map"]["description"] == "без лишней стены" and Maps(dst).get("map.hall")["version"] == 2
    assert Maps(dst).get("map.hall", 1)["map"]["description"] == ""                       # the earlier campaign keeps its map
    assert Campaigns(dst).get("camp.one")["campaign"]["scenes"][0]["map_version"] == 1
    assert Campaigns(dst).get(r["campaign"])["campaign"]["scenes"][0]["map_version"] == 2


def test_two_people_changed_the_same_map_the_taken_one_gets_its_own_number(src, dst):
    Importer(dst).import_package(_package(src))
    Maps(dst).update("map.hall", hall("моя правка"), 1)
    Maps(src).update("map.hall", hall("правка друга"), 1)
    c = Campaigns(src).get("camp.one")
    c["campaign"]["scenes"][0]["map_version"] = 2
    Campaigns(src).update("camp.one", c["campaign"], c["rev"])
    data = _package(src)
    assert _conflicts(dst, data)["map:map.hall"] == ["use_existing", "take"]
    r = Importer(dst).import_package(data, resolutions={"map:map.hall": {"action": "take"}, "campaign:camp.one": {"action": "new_id", "name": "От друга"}})
    assert Maps(dst).get("map.hall", 2)["map"]["description"] == "моя правка"             # nothing of mine is replaced
    assert Maps(dst).get("map.hall", 3)["map"]["description"] == "правка друга"
    assert Campaigns(dst).get(r["campaign"])["campaign"]["scenes"][0]["map_version"] == 3


def test_a_campaign_on_two_versions_of_one_map_goes_to_an_empty_computer(src, dst):
    Maps(src).update("map.hall", hall("исправлена"), 1)
    c = Campaigns(src).get("camp.one")
    first = c["campaign"]["scenes"][0]
    c["campaign"]["scenes"].append(dict(first, id="again", name="Снова зал", role="free", map_version=2, placements=[]))
    Campaigns(src).update("camp.one", c["campaign"], c["rev"])
    r = Importer(dst).import_package(_package(src))
    assert r["maps"] == ["map.hall@1", "map.hall@2"]
    assert Maps(dst).get("map.hall")["version"] == 2 and Maps(dst).get("map.hall", 1)["map"]["description"] == ""


def test_a_card_of_the_program_is_never_replaced_by_the_one_in_a_package(tmp_path, dst):
    card = "consumable.healing_potion.minor"
    s = open_store(tmp_path / "other", seed=False)
    Library(s).create(item(card, "Зелье", description="как у друга"))
    Maps(s).create(a_map())
    Campaigns(s).create(a_campaign(placements=[{"id": "k", "ref": card, "cell": {"x": 1, "y": 0}}]))
    Library(dst).create(item(card, "Зелье", description="из комплекта"))
    data = _package(s)
    s.close()
    entry = f"definition:{card}"
    assert _conflicts(dst, data)[entry] == ["use_existing"]
    assert _conflicts(dst, data, {entry: {"action": "take"}})[entry] == ["use_existing"]
    Importer(dst).import_package(data, resolutions={entry: {"action": "use_existing"}})
    assert Library(dst).get(card)["definition"]["description"] == "из комплекта"
