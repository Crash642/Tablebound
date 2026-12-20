"""0.3.2 §5 complaint «медиа прикреплено, но не видно», the export link of the chain: an image uploaded in the Workshop
(POST /api/assets) had no licence record, so every campaign export dropped it as `media_license_unknown` (the warning
went only into a response header the download link never shows) and the imported copy had no picture. The author can
now mark an upload as distributable (PUT /api/v2/assets/{id}/license, only distributable licences); the export then
packs it and the import restores the same file."""

import io
import zipfile

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from PIL import Image

from app.api.v2_extra import build_router
from app.services import assets as asset_svc
from app.store.campaigns import Campaigns
from app.store.db import open_store
from app.store.library import Library
from app.store.maps import Maps
from app.store.transfer import Exporter, Importer

from .helpers import a_campaign, a_map, item


class P:
    role, device_id = "gm", None


def resolver(request: Request):
    return P()


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def src(tmp_path):
    s = open_store(tmp_path / "src", seed=False)
    s.up = asset_svc.store(s.sm, s.assets_dir, "portrait.png", png()).id       # uploaded: no licence record
    Library(s).create(item("item.key", "Ржавый ключ", media={"icon": s.up}))
    Maps(s).create(a_map())
    Campaigns(s).create(a_campaign(placements=[{"id": "k", "ref": "item.key", "cell": {"x": 1, "y": 0}}]))
    yield s
    s.close()


def _client(store) -> TestClient:
    a = FastAPI()
    a.include_router(build_router(store, resolver, env={}))
    return TestClient(a)


def test_uploaded_image_is_dropped_from_export_until_marked_distributable(src, tmp_path):
    data, warnings = Exporter(src).export_campaign("camp.one")
    assert [w["code"] for w in warnings] == ["media_license_unknown"]           # the reproduction
    assert not any(src.up in n for n in zipfile.ZipFile(io.BytesIO(data)).namelist())

    c = _client(src)
    assert c.get(f"/api/v2/assets/{src.up}/license").json() == {"id": src.up, "license": None, "exportable": False}
    r = c.put(f"/api/v2/assets/{src.up}/license", json={"license": "cc-by-nc-4.0"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "license_not_distributable"
    r = c.put(f"/api/v2/assets/{src.up}/license", json={"license": "cc-by-4.0"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "attribution_required"
    r = c.put(f"/api/v2/assets/{'0' * 64}/license", json={"license": "original"})
    assert r.json()["error"]["code"] == "unknown_asset"
    r = c.put(f"/api/v2/assets/{src.up}/license", json={"license": "original", "author": "Автор кампании"})
    assert r.status_code == 200 and r.json()["exportable"] is True
    assert c.get(f"/api/v2/assets/{src.up}/license").json()["license"] == "original"

    data, warnings = Exporter(src).export_campaign("camp.one")
    assert warnings == []
    assert f"media/{src.up}.png" in zipfile.ZipFile(io.BytesIO(data)).namelist()
    dst = open_store(tmp_path / "dst", seed=False)
    try:
        Importer(dst).import_package(data)
        assert (dst.assets_dir / f"{src.up}.png").read_bytes() == (src.assets_dir / f"{src.up}.png").read_bytes()
        assert Library(dst).get("item.key")["definition"]["media"]["icon"] == src.up
    finally:
        dst.close()


def test_shipped_media_pack_ids_are_named_not_reported_missing(tmp_path):
    """The game's own media pack is on every install: an export names its ids without a «media_not_local» warning
    (that warning made every export of a campaign using core content look broken). An id neither uploaded nor in the
    pack is still reported."""
    s = open_store(tmp_path / "pack", seed=False)
    try:
        s._media_ids = frozenset({"icon.item.key"})          # what media.available_ids caches after a pack import
        Library(s).create(item("item.key", "Ключ", media={"icon": "icon.item.key", "image": "art.not.anywhere"}))
        Maps(s).create(a_map())
        Campaigns(s).create(a_campaign(placements=[{"id": "k", "ref": "item.key", "cell": {"x": 1, "y": 0}}]))
        _, warnings = Exporter(s).export_campaign("camp.one")
        assert [(w["code"], w["asset_id"]) for w in warnings] == [("media_not_local", "art.not.anywhere")]
    finally:
        s.close()
