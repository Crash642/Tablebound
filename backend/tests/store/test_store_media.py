"""Local media pack import (app.store.media, api/media.py): original tiny fixtures only, temporary folders."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import zlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import media as api_media
from app.store import media
from app.store.errors import Invalid, NotFound


def png(w: int = 4, h: int = 4, color: bytes = b"\x10\x20\x30") -> bytes:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + color * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


OGG = b"OggS" + b"\x00" * 60


def entry(aid: str, rel: str, data: bytes, kind: str = "icon", lic: str | None = "CC0-1.0", **kw) -> dict:
    e = {"id": aid, "kind": kind, "file": rel, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
         "author": "Test Author", "status": "selected", "tags": ["t"],
         "license": {"id": lic, "url": "https://example.invalid/l"} if lic else None,
         "attribution": "Test attribution", "source": {"title": "t", "url": "https://example.invalid/s"}}
    e.update(kw)
    return e


def make_pack(root, files: dict[str, bytes], entries: list[dict]) -> os.PathLike:
    root.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    m = root / "asset_manifest.json"
    m.write_text(json.dumps({"schema": media.MANIFEST_SCHEMA, "assets": entries}), encoding="utf-8")
    return m


def good_pack(tmp_path):
    a, b = png(), png(color=b"\xff\x00\x00")
    return make_pack(tmp_path / "pack", {"icons/a.png": a, "sfx/door.ogg": OGG, "icons/b.png": b}, [
        entry("icon.item.a", "icons/a.png", a),
        entry("sfx.door.open", "sfx/door.ogg", OGG, kind="sfx", lic="CC-BY-3.0"),
        entry("icon.item.b", "icons/b.png", b, status="unused"),
    ])


def test_import_selected_only_verified_and_idempotent(store, tmp_path):
    m = good_pack(tmp_path)
    rep = media.import_pack(store, m)
    assert rep["imported"] == 2 and rep["skipped_not_selected"] == 1 and rep["problems"] == []
    ids = {x["id"]: x for x in media.list_media(store)}
    assert set(ids) == {"icon.item.a", "sfx.door.open"}
    assert ids["icon.item.a"]["mime"] == "image/png" and ids["icon.item.a"]["width"] == 4
    assert ids["sfx.door.open"]["mime"] == "audio/ogg" and ids["sfx.door.open"]["license"] == "cc-by-3.0"
    # copied into the data folder by id, never by the manifest path
    assert sorted(p.name for p in (store.data_dir / "media").iterdir()) == ["icon.item.a.png", "sfx.door.open.ogg"]
    again = media.import_pack(store, m)
    assert again["imported"] == 0 and again["updated"] == 0 and again["unchanged"] == 2


def test_dry_run_writes_nothing(store, tmp_path):
    rep = media.import_pack(store, good_pack(tmp_path), dry_run=True)
    assert rep["imported"] == 2
    assert media.list_media(store) == [] and not (store.data_dir / "media").exists()


def test_hash_size_path_and_format_problems_are_skipped(store, tmp_path):
    a = png()
    outside = tmp_path / "secret.png"
    outside.write_bytes(a)
    m = make_pack(tmp_path / "pack", {"icons/a.png": a, "x.txt": b"hello", "icons/c.png": a}, [
        entry("icon.bad.hash", "icons/a.png", a, sha256="0" * 64),
        entry("icon.bad.size", "icons/a.png", a, bytes=1),
        entry("icon.bad.trav", "../secret.png", a),
        entry("icon.bad.abs", outside.as_posix(), a),
        entry("icon.bad.back", "icons\\a.png", a),
        entry("icon.bad.fmt", "x.txt", b"hello"),
        entry("icon.bad.missing", "icons/none.png", a),
        entry("Bad Id/..", "icons/a.png", a),
        entry("icon.bad.kind", "icons/a.png", a, kind="script"),
        entry("icon.ok", "icons/c.png", a),
        entry("icon.ok", "icons/c.png", a),
    ])
    rep = media.import_pack(store, m)
    codes = {p["id"]: p["code"] for p in rep["problems"]}
    assert codes["icon.bad.hash"] == "sha256_mismatch"
    assert codes["icon.bad.size"] == "size_mismatch"
    assert codes["icon.bad.trav"] == codes["icon.bad.abs"] == codes["icon.bad.back"] == "bad_path"
    assert codes["icon.bad.fmt"] == "unsupported_format"
    assert codes["icon.bad.missing"] == "missing_file"
    assert codes["Bad Id/.."] == "bad_id" and codes["icon.bad.kind"] == "unknown_kind"
    assert codes["icon.ok"] == "duplicate_id"
    assert [x["id"] for x in media.list_media(store)] == ["icon.ok"]


def test_symlink_refused(store, tmp_path):
    a = png()
    m = make_pack(tmp_path / "pack", {"real.png": a}, [entry("icon.link", "link.png", a)])
    try:
        os.symlink(tmp_path / "pack" / "real.png", tmp_path / "pack" / "link.png")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks need privileges on this system")
    rep = media.import_pack(store, m)
    assert rep["problems"] == [{"id": "icon.link", "code": "symlink"}]


def test_unknown_licence_imported_for_local_play_but_refused_for_export(store, tmp_path):
    a, b, c = png(), png(color=b"\x01\x02\x03"), png(color=b"\x09\x09\x09")
    m = make_pack(tmp_path / "pack", {"a.png": a, "b.png": b, "c.png": c}, [
        entry("icon.cc0", "a.png", a),
        entry("icon.nc", "b.png", b, lic="CC-BY-NC-4.0"),
        entry("icon.noattr", "c.png", c, lic="CC-BY-4.0", attribution=""),
        entry("icon.none", "a.png", a, lic=None),
    ])
    rep = media.import_pack(store, m)
    assert sorted(rep["not_exportable"]) == ["icon.nc", "icon.noattr", "icon.none"]
    chk = media.export_check(store, ["icon.cc0", "icon.nc", "icon.noattr", "icon.none", "icon.ghost"])
    assert chk["allowed"] == ["icon.cc0"]
    assert {r["id"]: r["code"] for r in chk["refused"]} == {
        "icon.nc": "license_not_distributable", "icon.noattr": "license_not_distributable",
        "icon.none": "license_not_distributable", "icon.ghost": "unknown_media"}
    assert {x["id"]: x["license"] for x in media.list_media(store)}["icon.none"] == "unknown"


def test_changed_file_updates_and_bad_manifest_refused(store, tmp_path):
    a = png()
    media.import_pack(store, make_pack(tmp_path / "p1", {"a.png": a}, [entry("icon.a", "a.png", a)]))
    b = png(color=b"\x44\x44\x44")
    rep = media.import_pack(store, make_pack(tmp_path / "p2", {"a.png": b}, [entry("icon.a", "a.png", b)]))
    assert rep["updated"] == 1
    path, _ = media.get_file(store, "icon.a")
    assert path.read_bytes() == b
    (tmp_path / "bad.json").write_text("{nope", encoding="utf-8")
    with pytest.raises(Invalid):
        media.import_pack(store, tmp_path / "bad.json")
    (tmp_path / "other.json").write_text(json.dumps({"schema": "x", "assets": []}), encoding="utf-8")
    with pytest.raises(Invalid):
        media.import_pack(store, tmp_path / "other.json")
    with pytest.raises(NotFound):
        media.import_pack(store, tmp_path / "absent.json")


def test_pixel_bomb_refused(store, tmp_path):
    big = png(13000, 1)  # wider than services.assets.MAX_SIDE
    m = make_pack(tmp_path / "pack", {"big.png": big}, [entry("icon.big", "big.png", big)])
    rep = media.import_pack(store, m)
    assert rep["problems"] == [{"id": "icon.big", "code": "too_many_pixels"}]


def _client(store, role="gm", lan=False, device=False):
    """``role``: what main.py's resolver says (the GM on this computer, never on the LAN); ``device``: the
    request carries a valid play device token (a paired phone)."""
    class P:
        def __init__(self, r):
            self.role, self.device_id = r, None

    app = FastAPI()
    app.include_router(api_media.build_router(store, lambda request: P(role) if role else None,
                                              play_principal=lambda request: P("hero") if device else None))
    if not lan:
        return TestClient(app)

    async def lan_app(scope, receive, send):  # what the LAN listener does: mark the scope
        scope["tabletop_lan"] = True
        await app(scope, receive, send)
    return TestClient(lan_app)


def test_api_without_pack_everything_is_empty_and_placeholder(store, monkeypatch, tmp_path):
    monkeypatch.setenv("TABLEBOUND_MEDIA_PACK", str(tmp_path / "nowhere" / "asset_manifest.json"))
    c = _client(store)
    assert c.get("/api/v2/media").json() == {"media": []}
    assert c.get("/api/v2/media/credits").json() == {"credits": []}
    assert c.get("/api/v2/media/icon.item.a").status_code == 404
    assert c.post("/api/v2/media/import").status_code == 404


def test_api_import_list_serve_and_credits(store, monkeypatch, tmp_path):
    monkeypatch.setenv("TABLEBOUND_MEDIA_PACK", str(good_pack(tmp_path)))
    c = _client(store)
    r = c.post("/api/v2/media/import", json={"dry_run": False})
    assert r.status_code == 200 and r.json()["imported"] == 2
    listing = c.get("/api/v2/media").json()["media"]
    assert {x["id"] for x in listing} == {"icon.item.a", "sfx.door.open"}
    assert all("path" not in x and "rel_path" not in x for x in listing)
    f = c.get("/api/v2/media/icon.item.a")
    assert f.status_code == 200 and f.headers["content-type"] == "image/png"
    assert f.headers["x-content-type-options"] == "nosniff" and f.content == png()
    assert c.get("/api/v2/media/sfx.door.open").headers["content-type"] == "audio/ogg"
    for bad in ("..%2Fsecret", "icon.item.a.png", "ICON.ITEM.A", "%2e%2e"):
        assert c.get(f"/api/v2/media/{bad}").status_code == 404
    cr = c.get("/api/v2/media/credits").json()["credits"]
    assert cr and all(set(g) == {"author", "license", "license_url", "count", "attributions"} for g in cr)
    # a deleted file answers 404 (placeholder), never a path
    (store.data_dir / "media" / "icon.item.a.png").unlink()
    r = c.get("/api/v2/media/icon.item.a")
    assert r.status_code == 404 and "media" not in json.dumps(r.json()["error"]["params"])


def test_api_listing_and_import_are_gm_on_this_computer_only(store, monkeypatch, tmp_path):
    monkeypatch.setenv("TABLEBOUND_MEDIA_PACK", str(good_pack(tmp_path)))
    _client(store).post("/api/v2/media/import")
    assert _client(store, role=None, device=True).get("/api/v2/media").status_code == 401   # a phone is no GM
    assert _client(store, role=None, device=True).post("/api/v2/media/import").status_code == 401
    assert _client(store, role=None).get("/api/v2/media").status_code == 401


def test_lan_files_need_a_paired_device_and_never_list(store, monkeypatch, tmp_path):
    monkeypatch.setenv("TABLEBOUND_MEDIA_PACK", str(good_pack(tmp_path)))
    _client(store).post("/api/v2/media/import")
    assert _client(store, role=None, lan=True).get("/api/v2/media/icon.item.a").status_code == 401
    assert _client(store, role=None, lan=True, device=True).get("/api/v2/media/icon.item.a").status_code == 200
    assert _client(store, role="gm", lan=True).get("/api/v2/media").status_code == 403
    assert _client(store, role="gm", lan=True).post("/api/v2/media/import").status_code == 403


def test_cli_import(store, tmp_path, capsys):
    m = good_pack(tmp_path)
    store.close()
    assert media.main(["import", str(m), "--data", str(store.data_dir)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["imported"] == 2
    assert media.main(["import", str(tmp_path / "absent.json"), "--data", str(store.data_dir)]) == 2
    capsys.readouterr()
    assert media.main(["list", "--data", str(store.data_dir)]) == 0
    assert {x["id"] for x in json.loads(capsys.readouterr().out)} == {"icon.item.a", "sfx.door.open"}


def test_a_view_names_only_icons_the_pack_really_has(store, tmp_path):
    """Night task §3: no pack -> no icon ids in the view (the client draws its built-in icons and never requests a
    missing file); after an import the imported ids appear, the others stay unnamed."""
    from app.store.playthroughs import Audience, Playthroughs

    def fake_viewer(state, version, aud):
        return {"names": {"a": {"name": "A", "icon": "icon.item.a"}, "m": {"name": "M", "icon": "icon.item.missing"},
                          "n": {"name": "N", "icon": None}}}

    plays = Playthroughs(store, viewer=fake_viewer)
    aud = Audience("public")
    before = plays.role_view({}, {}, aud)["names"]
    assert before["a"]["icon"] is None and before["m"]["icon"] is None and before["n"]["icon"] is None
    media.import_pack(store, good_pack(tmp_path))
    after = plays.role_view({}, {}, aud)["names"]
    assert after["a"]["icon"] == "icon.item.a" and after["m"]["icon"] is None



def test_c_srv_09_a_hero_phone_gets_map_art_only_for_entered_scenes(published, monkeypatch, tmp_path):
    """C-SRV-09: the background of a scene the playthrough never entered (or of another campaign's map) is not
    served to a hero's phone over the LAN; the scene it is in is; other kinds and the computer are unaffected."""
    from app.store.db import CampaignVersionRow, PlaythroughRow
    from app.store.playthroughs import Playthroughs

    from .helpers import fake_init, fake_reducer

    seen, unseen = png(), png(color=b"\x00\xff\x00")
    pack = make_pack(tmp_path / "pack", {"m/seen.png": seen, "m/unseen.png": unseen, "icons/a.png": png()}, [
        entry("map.hall.bg", "m/seen.png", seen, kind="map"), entry("map.cellar.bg", "m/unseen.png", unseen, kind="map"),
        entry("icon.item.a", "icons/a.png", png())])
    media.import_pack(published, pack)
    pid = Playthroughs(published, reducer=fake_reducer, initializer=fake_init).create("camp.one", 1, "gm")["id"]
    with published.sm() as db:                   # the version's scene s1 is drawn on map.hall with this background
        v = db.get(CampaignVersionRow, ("camp.one", 1))
        data = json.loads(v.data_json)
        for m in data["maps"].values():
            m["image"] = "map.hall.bg"
        data["campaign"]["scenes"].append({"id": "s2", "map_id": "map.cellar", "map_version": 1, "name": "Погреб"})
        data["maps"]["map.cellar@1"] = {"id": "map.cellar", "image": "map.cellar.bg"}
        v.data_json = json.dumps(data)
        db.commit()

    class Dev:
        kind, device_id, playthrough_id, role = "hero", "dev1", pid, None

    app = FastAPI()
    app.include_router(api_media.build_router(published, lambda request: None, play_principal=lambda request: Dev()))

    async def lan_app(scope, receive, send):
        scope["tabletop_lan"] = True
        await app(scope, receive, send)
    phone = TestClient(lan_app)
    assert phone.get("/api/v2/media/map.hall.bg").status_code == 200        # the scene it stands in
    assert phone.get("/api/v2/media/map.cellar.bg").status_code == 404      # never entered: same as unknown
    assert phone.get("/api/v2/media/icon.item.a").status_code == 200        # other kinds: unaffected
    with published.sm() as db:                   # the party enters s2: its art is served from then on
        r = db.get(PlaythroughRow, pid)
        st = json.loads(r.state_json)
        st["scenes"]["s2"] = {"entered": True}
        r.state_json = json.dumps(st)
        db.commit()
    assert phone.get("/api/v2/media/map.cellar.bg").status_code == 200
    Dev.kind = "gm_remote"
    assert media.scene_art_withheld(published, "no-such-playthrough", "map.cellar.bg")
    assert _client(published, role="gm").get("/api/v2/media/map.cellar.bg").status_code == 200   # the computer
