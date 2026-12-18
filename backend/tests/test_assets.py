"""Uploaded map assets on the format-2 store (ported from the M1 feature tests): dedupe by sha256,
format/size/pixel limits, opaque ids only; on the LAN only a paired device gets the picture."""

import io

import pytest
from PIL import Image

from app.services import assets as asset_svc


def _png(w=64, h=48, color=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def test_asset_upload_dedupe_and_serve(api, lan_client):
    data = _png()
    r1 = api.c.post("/api/assets", files={"file": ("map.png", data, "image/png")}).json()
    r2 = api.c.post("/api/assets", files={"file": ("again.png", data, "image/png")}).json()
    assert r1["id"] == r2["id"] and (r1["width"], r1["height"]) == (64, 48)
    assert len(api.c.get("/api/assets").json()["assets"]) == 1
    got = api.c.get(f"/api/assets/{r1['id']}")
    assert got.status_code == 200 and got.content == data and got.headers["content-type"] == "image/png"
    assert lan_client.get(f"/api/assets/{r1['id']}").status_code == 401  # an anonymous LAN client gets nothing


@pytest.mark.parametrize("name,data,code", [
    ("e.png", b"", "empty"),
    ("bad.png", b"\x89PNG\r\n\x1a\n" + b"garbage" * 50, "corrupt"),
    ("x.gif", "GIF", "unsupported_type"),
    ("x.bmp", "BMP", "unsupported_type"),
    ("x.txt", b"hello world", "corrupt"),
])
def test_asset_upload_rejections(api, name, data, code):
    if isinstance(data, str):  # a real, valid image in a format we do not accept
        buf = io.BytesIO()
        Image.new("RGB", (8, 8)).save(buf, data)
        data = buf.getvalue()
    r = api.c.post("/api/assets", files={"file": (name, data, "application/octet-stream")})
    assert r.status_code == 400 and r.json()["error"]["code"] == code
    assert api.c.get("/api/assets").json()["assets"] == []


def test_asset_too_large(api, monkeypatch):
    monkeypatch.setattr(asset_svc, "MAX_BYTES", 1000)
    r = api.c.post("/api/assets", files={"file": ("big.png", _png(400, 400, (1, 2, 3)) + b"\0" * 2000, "image/png")})
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"


def test_asset_oversized_dimensions(api, monkeypatch):
    monkeypatch.setattr(asset_svc, "MAX_SIDE", 50)
    r = api.c.post("/api/assets", files={"file": ("wide.png", _png(60, 10), "image/png")})
    assert r.status_code == 400 and r.json()["error"]["code"] == "too_many_pixels"


def test_asset_get_rejects_bad_ids(api):
    for bad in ("..%2F..%2Ftablebound2.db", "0" * 64, "ZZ"):
        assert api.c.get(f"/api/assets/{bad}").status_code == 404
