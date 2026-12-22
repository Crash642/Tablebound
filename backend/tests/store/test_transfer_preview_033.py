"""0.3.3 E3: what a package leaves behind is told BEFORE it is downloaded and again before it is imported.

The author used to learn that a map's background stayed at home only from a list of hashes after the download (and from
two of the three export buttons not at all); the receiving side was not told anything. The preview names every file, the
map / card / scene it is seen on and the reason; the import looks at what is really missing on THIS computer, not at
what the sender wrote. Packing rules themselves are unchanged: only a file with a distributable licence travels."""

import io
import json
import zipfile

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from PIL import Image

from app.api.v2_extra import build_router as extra_router
from app.services import assets as asset_svc
from app.store.campaigns import Campaigns
from app.store.db import open_store
from app.store.library import Library
from app.store.maps import Maps
from app.store.transfer import Exporter, Importer

from .helpers import a_campaign, a_map, item


class P:
    role, device_id = "gm", None


def png(rgb) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 24), rgb).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def src(tmp_path):
    s = open_store(tmp_path / "src", seed=False)
    s.bg = asset_svc.store(s.sm, s.assets_dir, "склеп.png", png((70, 110, 90))).id
    s.icon = asset_svc.store(s.sm, s.assets_dir, "ключ.png", png((10, 120, 200))).id
    Library(s).create(item("item.key", "Ржавый ключ", media={"icon": s.icon}))
    Maps(s).create(a_map(name="Склеп", image=s.bg))
    Campaigns(s).create(a_campaign(placements=[{"id": "k", "ref": "item.key", "cell": {"x": 1, "y": 0}}]))
    yield s
    s.close()


@pytest.fixture
def dst(tmp_path):
    s = open_store(tmp_path / "dst", seed=False)
    yield s
    s.close()


def own(store, aid: str) -> None:
    a = FastAPI()
    a.include_router(extra_router(store, lambda request: P(), env={}))
    assert TestClient(a).put(f"/api/v2/assets/{aid}/license", json={"license": "original"}).status_code == 200


def test_the_preview_names_the_file_the_reason_and_where_it_is_seen(src):
    p = Exporter(src).preview_campaign("camp.one")
    assert (p["kind"], p["name"], p["maps"], p["definitions"], p["media"]) == ("campaign", "Башня", 1, 1, 0)
    assert p["bytes"] > 0
    left = {w["asset_id"]: w for w in p["warnings"]}
    assert set(left) == {src.bg, src.icon}
    assert left[src.bg]["code"] == left[src.icon]["code"] == "media_license_unknown"
    assert left[src.bg]["file"] == "склеп.png"
    assert left[src.bg]["used_in"] == [{"use": "background", "name": "Склеп"}]
    assert left[src.icon]["used_in"] == [{"use": "card", "name": "Ржавый ключ"}]


def test_the_preview_promises_exactly_what_the_package_carries(src):
    own(src, src.bg)
    p = Exporter(src).preview_campaign("camp.one")
    data, warnings = Exporter(src).export_campaign("camp.one")
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert p["media"] == 1 and f"media/{src.bg}.png" in names                     # the confirmed background travels
    assert [w["asset_id"] for w in p["warnings"]] == [w["asset_id"] for w in warnings] == [src.icon]
    assert not any(src.icon in n for n in names)                                  # the unconfirmed one does not
    assert "ключ.png" not in zipfile.ZipFile(io.BytesIO(data)).read("manifest.json").decode()   # a local file name stays here
    m = Exporter(src).preview_map("map.hall")
    assert (m["kind"], m["maps"], m["media"], m["warnings"]) == ("map", 1, 1, [])


def test_the_import_tells_what_will_be_missing_here_and_where(src, dst):
    own(src, src.icon)
    data, _ = Exporter(src).export_campaign("camp.one")
    dry = Importer(dst).import_package(data, dry_run=True)
    assert dry["left_out"] == [{"code": "media_license_unknown", "asset_id": src.bg,
                                "used_in": [{"use": "background", "name": "Склеп"}]}]
    done = Importer(dst).import_package(data)
    assert done["left_out"] == dry["left_out"]
    assert Maps(dst).get("map.hall")["map"]["image"] == src.bg                    # the link stays: the file may follow


def test_a_picture_the_receiver_already_has_is_not_called_missing(src, dst):
    data, _ = Exporter(src).export_campaign("camp.one")
    asset_svc.store(dst.sm, dst.assets_dir, "тот же.png", png((70, 110, 90)))     # the same file, uploaded here before
    dry = Importer(dst).import_package(data, dry_run=True)
    assert [w["asset_id"] for w in dry["left_out"]] == [src.icon]


def test_an_older_package_and_a_strange_one_are_described_from_their_own_documents(src, dst):
    """A package of an earlier version names only the reason and the hash; a hand-made one may name nothing or nonsense.
    What is missing is worked out from the documents, the words of the manifest are only a hint."""
    data, _ = Exporter(src).export_campaign("camp.one")

    def rewrite(warnings) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, "w") as w:
            for n in z.namelist():
                blob = z.read(n)
                if n == "manifest.json":
                    blob = json.dumps(json.loads(blob) | {"warnings": warnings}).encode()
                w.writestr(n, blob)
        return out.getvalue()

    old = Importer(dst).import_package(rewrite([{"code": "media_license_unknown", "asset_id": src.bg, "message": "…"}]), dry_run=True)
    assert {w["asset_id"]: w["code"] for w in old["left_out"]} == {src.bg: "media_license_unknown", src.icon: "media_not_packed"}
    assert all(w["used_in"] for w in old["left_out"])
    odd = Importer(dst).import_package(rewrite([{"asset_id": 7}, {"code": ["x"], "asset_id": src.bg}]), dry_run=True)
    assert {w["code"] for w in odd["left_out"]} == {"media_not_packed"} and len(odd["left_out"]) == 2


def test_the_icons_of_the_games_own_cards_are_nobodys_loss(src, dst):
    """Every install has the same shipped card and draws the same icon for it: neither side is bothered with it. The
    same id on the author's own card is still named."""
    from app.game.builtin_campaigns import core_definitions

    sword = next(d for d in core_definitions() if (d.get("media") or {}).get("icon") == "icon.item.sword")
    Library(src).create(sword)
    Campaigns(src).create(a_campaign("camp.two", "Меч и ключ", placements=[
        {"id": "k", "ref": sword["id"], "cell": {"x": 1, "y": 0}}]))
    assert [w["asset_id"] for w in Exporter(src).preview_campaign("camp.two")["warnings"]] == [src.bg]
    data, _ = Exporter(src).export_campaign("camp.two")
    assert [w["asset_id"] for w in Importer(dst).import_package(data, dry_run=True)["left_out"]] == [src.bg]
    Library(src).create(item("item.mine", "Мой меч", media={"icon": "icon.item.sword"}))
    Campaigns(src).create(a_campaign("camp.three", "Мой меч", placements=[
        {"id": "k", "ref": sword["id"], "cell": {"x": 1, "y": 0}}, {"id": "m", "ref": "item.mine", "cell": {"x": 2, "y": 0}}]))
    assert {w["asset_id"] for w in Exporter(src).preview_campaign("camp.three")["warnings"]} == {src.bg, "icon.item.sword"}


def test_a_ready_hero_the_campaign_does_not_name_is_told_before_the_export(src, dst):
    """An empty list means «every suitable hero on this computer»: the author plays with their own hero and the
    receiver never sees it. The preview says so, by name, until the campaign names the hero; heroes that the campaign
    cannot offer, and the shipped ones, are not mentioned, and the manifest never tells what stayed at home."""
    from app.game.builtin_campaigns import core_definitions

    core = {d["id"]: d for d in core_definitions()}
    shipped = next(d for d in core.values() if d["kind"] == "hero_template")
    klass, foreign = (core[i] for i in sorted(i for i, d in core.items() if d["kind"] == "class")[:2])
    Library(src).create(klass), Library(src).create(foreign)
    mine = {**shipped, "id": "hero_template.mine", "name": "Сборщик долгов", "class_id": klass["id"], "origin": "manual", "version": 1}
    Library(src).create(mine)
    Library(src).create({**mine, "id": "hero_template.other", "name": "Чужой класс", "class_id": foreign["id"]})
    if shipped["class_id"] in (klass["id"], foreign["id"]):
        Library(src).create(shipped)
    doc = a_campaign()
    doc["party"]["allowed_classes"] = [klass["id"]]
    Campaigns(src).update("camp.one", doc)
    told = [w for w in Exporter(src).preview_campaign("camp.one")["warnings"] if "ref" in w]
    assert [(w["code"], w["ref"], w["used_in"]) for w in told] == [
        ("hero_not_listed", "hero_template.mine", [{"use": "card", "name": "Сборщик долгов"}])]
    data, _ = Exporter(src).export_campaign("camp.one")
    assert "Сборщик" not in json.dumps(json.loads(zipfile.ZipFile(io.BytesIO(data)).read("manifest.json")), ensure_ascii=False)

    doc["party"]["allowed_classes"] = []
    Campaigns(src).update("camp.one", doc)                     # no class named either: both heroes, still no shipped card
    told = [w for w in Exporter(src).preview_campaign("camp.one")["warnings"] if "ref" in w]
    assert {w["ref"] for w in told} == {"hero_template.mine", "hero_template.other"}

    doc["party"]["hero_templates"] = ["hero_template.mine"]
    Campaigns(src).update("camp.one", doc)
    assert not [w for w in Exporter(src).preview_campaign("camp.one")["warnings"] if "ref" in w]
    data, _ = Exporter(src).export_campaign("camp.one")
    Importer(dst).import_package(data)
    assert Library(dst).get("hero_template.mine")["name"] == "Сборщик долгов"


def test_a_scene_without_its_map_is_told_as_a_package_nobody_can_open(src, dst):
    from app.storage.db import AssetRow  # noqa: F401  (the store's tables are ready)
    from app.store.db import MapRow
    from app.store.errors import Invalid

    with src.sm() as db:
        db.delete(db.get(MapRow, ("map.hall", 1)))
        db.commit()
    p = Exporter(src).preview_campaign("camp.one")
    assert [(w["code"], w["used_in"]) for w in p["warnings"] if w["code"] == "map_missing"] == [
        ("map_missing", [{"use": "scene", "name": "Подвал дракона"}])]
    data, _ = Exporter(src).export_campaign("camp.one")
    with pytest.raises(Invalid) as e:
        Importer(dst).import_package(data, dry_run=True)
    assert e.value.code == "missing_maps"


def test_the_preview_is_for_the_author_only(tmp_path):
    from app.api.v2 import build_router

    s = open_store(tmp_path / "api", seed=False)
    try:
        Maps(s).create(a_map())
        Campaigns(s).create(a_campaign())

        class Player:
            role, device_id = "player", "phone"

        for who, status in ((P(), 200), (Player(), 403)):
            a = FastAPI()
            a.include_router(build_router(s, lambda request, w=who: w))
            c = TestClient(a)
            assert c.get("/api/v2/campaigns/camp.one/export/preview").status_code == status
            assert c.get("/api/v2/maps/map.hall/export/preview").status_code == status
            if status == 200:
                assert c.get("/api/v2/campaigns/camp.one/export/preview").json()["maps"] == 1
                assert c.get("/api/v2/campaigns/camp.nope/export/preview").status_code == 404
    finally:
        s.close()
