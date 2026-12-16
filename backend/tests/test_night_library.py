"""A1 content library (night slice N1): NC-101…NC-109.

Every case uses procedural fixture packs (app.library.fixtures) in a temp data dir, the real
importer (separate decoder process) and the real HTTP surface. No user data is touched.
"""

import hashlib
import json
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import LoopbackClient
from app.adventure.scenario import CURRENT_LOCK, MapDef, map_geometry
from app.demo import DEMO_MAPS
from app.library import importer
from app.library.fixtures import build_pack, rehash
from app.main import create_app
from app.services.lan import mark_lan
from app.storage.db import PackImportRow, PackRow

FV = "demo.fantasy_village"
SS = "demo.scifi_station"


@pytest.fixture
def lib(app, client):
    return app.state.library


def installed(lib):
    with lib.sm() as db:
        return {(p.id, p.version) for p in db.query(PackRow).all()}


def no_leftovers(lib):
    """Failed import = nothing installed, no staging, no half-copied pack directory."""
    assert installed(lib) == set()
    assert not (lib.packs_dir / ".staging").exists() or not any((lib.packs_dir / ".staging").iterdir())
    assert not lib.packs_dir.exists() or [d.name for d in lib.packs_dir.iterdir() if d.name != ".staging"] == []


def refuse(lib, src, code):
    with pytest.raises(importer.ImportError_) as e:
        importer.import_pack(lib, src)
    codes = [p.code for p in e.value.problems]
    assert code in codes, e.value.problems
    assert all(p.path for p in e.value.problems)  # every problem names the field
    return e.value.problems


# --- NC-101 ---------------------------------------------------------------------------------

def test_nc101_import_index_resolve_and_serve(lib, client, tmp_path):
    src = build_pack(tmp_path / "src", "fantasy")
    assert importer.import_pack(lib, src) == (FV, "1.0.0", True)
    a = lib.get(f"{FV}:map.square")
    assert a.category == "map" and a.meta["map"]["cell_px"] == 100 and a.version == "1.0.0"
    want = hashlib.sha256((src / "maps/map.square.png").read_bytes()).hexdigest()
    assert a.sha256 == want
    r = client.get("/api/library/search", params={"category": "map", "context": "fantasy.kingdom.village"})
    refs = [x["ref"] for x in r.json()["assets"]]
    assert refs == [f"{FV}:map.cellar", f"{FV}:map.forest", f"{FV}:map.square"]
    assert "maps/" not in r.text and "file" not in r.json()["assets"][0] and str(lib.packs_dir) not in r.text
    meta = client.get(f"/api/library/assets/{FV}:map.square").json()
    assert meta["sha256"] == want and meta["license"]["spdx"] == "MIT" and meta["provenance"]["method"] == "procedural"
    blob = client.get(f"/api/library/blob/{want}")
    assert blob.status_code == 200 and blob.headers["content-type"] == "image/png"
    assert hashlib.sha256(blob.content).hexdigest() == want
    packs = client.get("/api/library/packs").json()["packs"]
    assert [p["id"] for p in packs] == ["tb.core", FV]


# --- NC-102 ---------------------------------------------------------------------------------

def _set(path, value):
    def m(man, root):
        cur = man
        for k in path[:-1]:
            cur = cur[k]
        cur[path[-1]] = value
    return m


BAD_MANIFESTS = {
    "bad_version": (_set(["version"], "1.0"), "schema"),
    "unknown_manifest_version": (_set(["manifest_version"], 2), "schema"),
    "incompatible_app": (_set(["requires", "tablebound"], ">=9"), "incompatible_app"),
    "missing_dependency": (_set(["requires", "packs"], {"demo.absent": ">=1"}), "missing_dependency"),
    "license_nc": (_set(["license_default", "spdx"], "CC-BY-NC-4.0"), "license_nc_nd"),
    "license_unknown": (_set(["license_default", "spdx"], "Proprietary"), "license_not_allowed"),
    "third_party_no_source": (_set(["license_default", "original"], False), "third_party_metadata"),
    "map_without_geometry": (lambda m, r: m["assets"][0].pop("map"), "map_meta"),
    "type_mismatch_mime": (_set(["assets", 0, "mime"], "image/jpeg"), "bad_mime"),
    "fallback_cycle": (lambda m, r: (m["assets"][3].update(fallback=f"{FV}:{m['assets'][4]['id']}"),
                                     m["assets"][4].update(fallback=f"{FV}:{m['assets'][3]['id']}")), "fallback_cycle"),
    "fallback_other_category": (_set(["assets", 3, "fallback"], "tb.core:fallback.map"), "fallback_category"),
    "duplicate_id": (lambda m, r: m["assets"][1].update(id=m["assets"][0]["id"]), "duplicate_id"),
    "entity_media_wrong_category": (lambda m, r: m["entities"][0]["media"].update(icon=f"{FV}:map.square"),
                                    "wrong_category"),
    "entity_unknown_mechanic": (lambda m, r: m["entities"][0].update(use={"op": "teleport"}), "unsupported_mechanic"),
    "entity_bad_params": (lambda m, r: m["entities"][0].update(use={"op": "heal", "amount": 99}), "bad_params"),
    "entity_unknown_kind": (lambda m, r: m["entities"].append({"kind": "spell", "id": "x"}), "unsupported_entity"),
    "reserved_core_id": (_set(["id"], "tb.core"), "reserved"),
}


@pytest.mark.parametrize("case", sorted(BAD_MANIFESTS))
def test_nc102_invalid_packs_refused_without_partial_install(lib, tmp_path, case):
    mutate, code = BAD_MANIFESTS[case]
    if case == "reserved_core_id":  # fallbacks of the pack point into itself: retarget them first
        def mutate(m, r, _f=mutate):  # noqa: E306
            for a in m["assets"]:
                a.pop("fallback", None)
            m["entities"] = []
            _f(m, r)
    src = build_pack(tmp_path / "src", "fantasy", mutate=mutate)
    refuse(lib, src, code)
    no_leftovers(lib)
    with lib.sm() as db:
        assert db.query(PackImportRow).one().status == "failed"


# --- NC-103 ---------------------------------------------------------------------------------

def test_nc103_repeat_and_changed_content(lib, tmp_path):
    src = build_pack(tmp_path / "src", "fantasy")
    assert importer.import_pack(lib, src)[2] is True
    assert importer.import_pack(lib, src)[2] is False  # same id@version, same manifest: no-op
    changed = build_pack(tmp_path / "src2", "fantasy", mutate=_set(["style"], "other"))
    refuse(lib, changed, "version_exists")
    assert installed(lib) == {(FV, "1.0.0")}
    with lib.sm() as db:
        assert db.execute(db.query(PackRow).statement).all().__len__() == 1


def test_nc103_concurrent_import_installs_once(lib, tmp_path):
    src = build_pack(tmp_path / "src", "scifi")
    results, errors = [], []

    def run():
        try:
            results.append(importer.import_pack(lib, src))
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)
    ts = [threading.Thread(target=run) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    assert sorted(r[2] for r in results) == [False, False, True]
    assert installed(lib) == {(SS, "1.0.0")}
    assert sorted(d.name for d in lib.packs_dir.iterdir() if d.name != ".staging") == [f"{SS}@1.0.0"]


def test_nc103_crash_mid_import_then_recovery(data_dir, tmp_path, monkeypatch):
    src = build_pack(tmp_path / "src", "fantasy")
    app = create_app(data_dir)
    with LoopbackClient(app):
        lib = app.state.library

        class Crash(BaseException):  # not an Exception: the importer's cleanup does not run, like a power cut
            pass

        def boom(*a, **k):
            raise Crash()
        monkeypatch.setattr(importer, "LibraryAssetRow", boom)  # after the atomic rename, before the index
        with pytest.raises(Crash):
            importer.import_pack(lib, src)
        assert (lib.packs_dir / f"{FV}@1.0.0").is_dir()  # half-done state exists on disk…
        assert installed(lib) == set()
        monkeypatch.undo()
    app2 = create_app(data_dir)  # …and is rolled back at the next start
    with LoopbackClient(app2) as c:
        lib2 = app2.state.library
        no_leftovers(lib2)
        with lib2.sm() as db:
            rows = db.query(PackImportRow).all()
            assert [r.status for r in rows] == ["failed"] and "interrupted" in rows[0].reason
        assert c.get("/api/library/search", params={"category": "map"}).json()["assets"][0]["pack"] == "tb.core"
        assert importer.import_pack(lib2, src)[2] is True  # a clean re-import works


def test_nc103_crash_before_rename_leaves_only_staging(lib, tmp_path, monkeypatch):
    src = build_pack(tmp_path / "src", "scifi")

    class Crash(BaseException):
        pass

    def boom(*a, **k):
        raise Crash()
    monkeypatch.setattr(importer, "_check_media", boom)
    with pytest.raises(Crash):
        importer.import_pack(lib, src)
    assert any((lib.packs_dir / ".staging").iterdir())
    monkeypatch.undo()
    assert importer.recover(lib)
    no_leftovers(lib)


# --- NC-104 ---------------------------------------------------------------------------------

def _replace_file(asset_index, writer, keep_hash=False):
    def m(man, root):
        a = man["assets"][asset_index]
        writer(root / a["file"])
        if not keep_hash:
            rehash(man, root, a["id"])
    return m


def test_nc104_content_does_not_match_extension(lib, tmp_path):
    def jpeg(p):
        Image.new("RGB", (1200, 800), (9, 9, 9)).save(p, format="JPEG")
    refuse(lib, build_pack(tmp_path / "s", "fantasy", mutate=_replace_file(0, jpeg)), "content_mismatch")
    no_leftovers(lib)


def test_nc104_undecodable_and_truncated(lib, tmp_path):
    def junk(p):
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 200)
    refuse(lib, build_pack(tmp_path / "s", "fantasy", mutate=_replace_file(0, junk)), "undecodable")
    no_leftovers(lib)


def test_nc104_pixel_bomb_refused_by_decoder_process(lib, tmp_path):
    def bomb(p):
        Image.new("1", (9000, 9000)).save(p, format="PNG")  # ~10 KB file, 81 Mpx

    def m(man, root):
        _replace_file(0, bomb)(man, root)
        man["assets"][0]["map"].update(width_px=9000, height_px=9000)
    refuse(lib, build_pack(tmp_path / "s", "fantasy", mutate=m), "too_many_pixels")
    no_leftovers(lib)


def test_nc104_hash_and_size_checked_on_copy(lib, tmp_path):
    refuse(lib, build_pack(tmp_path / "a", "fantasy", mutate=_set(["assets", 0, "sha256"], "0" * 64)), "hash_mismatch")
    refuse(lib, build_pack(tmp_path / "b", "fantasy", mutate=lambda m, r: m["assets"][0].update(bytes=5)),
           "size_mismatch")
    no_leftovers(lib)


@pytest.mark.parametrize("bad", ["../evil.png", "/abs.png", "C:/x.png", "maps\\x.png", "maps/../../x.png", ".hidden.png"])
def test_nc104_path_traversal_refused_before_any_copy(lib, tmp_path, bad):
    refuse(lib, build_pack(tmp_path / "s", "fantasy", mutate=_set(["assets", 0, "file"], bad)), "unsafe_path")
    no_leftovers(lib)


def test_nc104_unlisted_missing_and_unsupported(lib, tmp_path):
    def extra(m, root):
        (root / "notes.txt").write_text("x")
    refuse(lib, build_pack(tmp_path / "a", "fantasy", mutate=extra), "unlisted_file")

    def missing(m, root):
        (root / m["assets"][1]["file"]).unlink()
    refuse(lib, build_pack(tmp_path / "b", "fantasy", mutate=missing), "missing_file")

    def audio(m, root):
        (root / "sfx.ogg").write_bytes(b"OggS" + b"\x00" * 60)
        data = (root / "sfx.ogg").read_bytes()
        m["assets"].append({"id": "sfx.bell", "category": "sfx", "file": "sfx.ogg", "mime": "audio/ogg",
                            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    refuse(lib, build_pack(tmp_path / "c", "fantasy", mutate=audio), "unsupported_media")

    def opaque_token(m, root):
        i = next(i for i, a in enumerate(m["assets"]) if a["category"] == "token")
        _replace_file(i, lambda p: Image.new("RGB", (128, 128)).save(p, format="PNG"))(m, root)
    refuse(lib, build_pack(tmp_path / "d", "fantasy", mutate=opaque_token), "alpha_required")

    def wrong_size(m, root):
        m["assets"][0]["map"].update(width_px=1000)
    refuse(lib, build_pack(tmp_path / "e", "fantasy", mutate=wrong_size), "geometry_mismatch")
    no_leftovers(lib)


def test_nc104_archive_and_limits(lib, tmp_path, monkeypatch):
    z = tmp_path / "pack.zip"
    z.write_bytes(b"PK\x03\x04")
    refuse(lib, z, "not_a_directory")  # archives are not accepted in this slice (documented)
    monkeypatch.setattr(importer, "MAX_TOTAL_BYTES", 1000)
    refuse(lib, build_pack(tmp_path / "s", "fantasy"), "too_large")
    monkeypatch.setattr(importer, "MAX_MANIFEST_BYTES", 10)
    refuse(lib, build_pack(tmp_path / "t", "scifi"), "no_manifest")
    no_leftovers(lib)


def test_nc104_symlink_refused(lib, tmp_path):
    src = build_pack(tmp_path / "s", "fantasy")
    target = tmp_path / "outside.png"
    target.write_bytes((src / "maps/map.square.png").read_bytes())
    (src / "maps/map.square.png").unlink()
    try:
        (src / "maps/map.square.png").symlink_to(target)
    except OSError:
        pytest.skip("symlinks need developer mode/admin on this Windows host")
    refuse(lib, src, "unsafe_path")
    no_leftovers(lib)


# --- NC-105 ---------------------------------------------------------------------------------

def test_nc105_contexts_never_mix_without_explicit_allow(lib, client, tmp_path):
    for w in ("fantasy", "scifi"):
        importer.import_pack(lib, build_pack(tmp_path / "src", w))
    sci = client.get("/api/library/search", params={"category": "map", "context": "scifi.orbit.station"}).json()
    assert {a["pack"] for a in sci["assets"]} == {SS}
    village = [a.ref for a in lib.search(category="map", context="fantasy.kingdom.village")]
    assert all(r.startswith(FV) for r in village) and len(village) == 3
    wider = [a.ref for a in lib.search(category="map", context="fantasy")]  # the whole fantasy branch
    assert set(village) <= set(wider) and not any(r.startswith(SS) for r in wider)
    p = lib.check_ref(f"{SS}:map.lab", category="map", context="fantasy.kingdom.village")
    assert p.code == "out_of_context"
    assert lib.check_ref(f"{SS}:map.lab", category="map", context="fantasy.kingdom.village",
                         allow=(f"{SS}:map.lab",)) is None  # one explicit, per-ref entry
    assert lib.check_ref(f"{SS}:map.dock", category="map", context="fantasy.kingdom.village",
                         allow=(f"{SS}:map.lab",)).code == "out_of_context"  # not a blanket permission
    allowed = lib.search(category="map", context="fantasy.kingdom.village", allow=(f"{SS}:map.lab",))
    assert [a.ref for a in allowed if a.pack == SS] == [f"{SS}:map.lab"]


# --- NC-106 ---------------------------------------------------------------------------------

def test_nc106_guessed_hidden_or_lan_requests_reveal_nothing(app, lib, client, lan_client, tmp_path):
    def spoil(m, r):
        m["assets"][2]["spoiler"] = True
    importer.import_pack(lib, build_pack(tmp_path / "src", "fantasy", mutate=spoil))
    hidden = f"{FV}:map.forest"
    refs = [a["ref"] for a in client.get("/api/library/search", params={"category": "map"}).json()["assets"]]
    assert hidden not in refs  # spoilers are not listed
    for url in (f"/api/library/blob/{'ab' * 32}", "/api/library/blob/../../tabletop.db", f"/api/library/assets/{FV}:nope",
                "/api/library/assets/..%2F..%2Ftabletop.db", f"/api/library/assets/{FV}:..%2Fmanifest.json"):
        r = client.get(url)
        assert r.status_code in (404, 422), (url, r.status_code)
        assert str(lib.packs_dir) not in r.text and "manifest.json" not in r.text.replace(url, "")
    sha = lib.get(f"{FV}:map.square").sha256
    for url in ("/api/library/search", f"/api/library/blob/{sha}", "/api/library/packs",
                f"/api/library/assets/{FV}:map.square"):
        assert lan_client.get(url).status_code in (401, 403), url  # LAN devices get no library at all
    code, _ = app.state.auth.create_pairing("remote")
    tok = lan_client.post("/api/remote/pair", json={"code": code, "name": "t"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert lan_client.get(f"/api/library/blob/{sha}", headers=h).status_code == 403
    assert lan_client.get("/api/library/search", headers=h).status_code == 403


# --- NC-107 ---------------------------------------------------------------------------------

def _changed_map(m, root):
    p = root / m["assets"][0]["file"]
    Image.new("RGB", (1200, 800), (200, 10, 10)).save(p, format="PNG")
    rehash(m, root, m["assets"][0]["id"])


def test_nc107_lock_pins_version_update_and_remove(app, lib, client, tmp_path):
    importer.import_pack(lib, build_pack(tmp_path / "v1", "fantasy"))
    ref = f"{FV}:map.square"
    lock = lib.make_lock("test", [ref], [ref], [])
    v1_sha = lock.assets[ref].sha256
    importer.import_pack(lib, build_pack(tmp_path / "v2", "fantasy", version="1.1.0", mutate=_changed_map))
    assert lib.get(ref).version == "1.1.0" and lib.get(ref).sha256 != v1_sha  # new work sees the update
    pinned = lib.locked(lock, ref)
    assert pinned.version == "1.0.0" and pinned.sha256 == v1_sha  # the old lock does not drift
    tok = CURRENT_LOCK.set(lock)
    try:
        assert map_geometry(MapDef(id="m", name="t", asset=ref))[0].url == f"/api/library/blob/{v1_sha}"
        g, err = map_geometry(MapDef(id="m", name="t", asset=f"{FV}:map.cellar"))
        assert g is None and "не входит" in err  # installed, but not in this lock
    finally:
        CURRENT_LOCK.reset(tok)
    # a campaign whose saved state pins 1.0.0 keeps it installed
    sid = client.get("/api/active").json()["session_id"]
    db = tmp_path / "tabletop.db"
    with sqlite3.connect(db) as conn:
        raw = json.loads(conn.execute("SELECT state_json FROM sessions WHERE id=?", (sid,)).fetchone()[0])
        raw["content_lock"] = lock.model_dump(mode="json")
        conn.execute("UPDATE sessions SET state_json=? WHERE id=?", (json.dumps(raw), sid))
    r = client.delete(f"/api/library/packs/{FV}/1.0.0")
    assert r.status_code == 409 and r.json()["error"]["code"] == "in_use"
    assert client.delete(f"/api/library/packs/{FV}/1.1.0").status_code == 200  # unused version: removable
    assert lib.locked(lock, ref).version == "1.0.0"
    with sqlite3.connect(db) as conn:  # once nothing pins it, removal is allowed and the lock fails loudly
        raw.pop("content_lock")
        conn.execute("UPDATE sessions SET state_json=? WHERE id=?", (json.dumps(raw), sid))
    assert client.delete(f"/api/library/packs/{FV}/1.0.0").status_code == 200
    assert lib.locked(lock, ref) is None  # never a silent substitute
    tok = CURRENT_LOCK.set(lock)
    try:
        g, err = map_geometry(MapDef(id="m", name="t", asset=ref))
        assert g is None and "больше не установлена" in err
    finally:
        CURRENT_LOCK.reset(tok)
    assert not (lib.packs_dir / f"{FV}@1.0.0").exists()


# --- NC-108 ---------------------------------------------------------------------------------

def test_nc108_legacy_maps_core_refs_and_fallbacks(app, lib, client, tmp_path):
    for key, d in DEMO_MAPS.items():  # old G1 image keys and tb.core refs give the same geometry
        g_old = map_geometry(MapDef(id="m", name="t", image=key))[0]
        g_core = map_geometry(MapDef(id="m", name="t", asset=f"tb.core:map.{key}"))[0]
        assert (g_old.w, g_old.h, g_old.cell, g_old.url) == (g_core.w, g_core.h, g_core.cell, g_core.url) == \
               (d.w, d.h, d.cell, d.url)
    assert lib.check_ref("tb.core:fallback.map", category="map").code == "fallback_only"
    assert map_geometry(MapDef(id="m", name="t", asset="tb.core:fallback.map"))[0] is None  # never a map
    importer.import_pack(lib, build_pack(tmp_path / "src", "fantasy"))
    g, err = map_geometry(MapDef(id="m", name="t", asset=f"{FV}:map.square"))
    assert g is None and "lock" in err  # an installed but unpinned library map is not usable implicitly
    from conftest import Api
    api = Api(client)
    r = api.post("scene.create", {"name": "x", "library_ref": f"{FV}:map.square"})
    assert r["status"] == "rejected" and r["error"]["code"] == "library_requires_lock"
    assert lib.search(category="token", context="fantasy.kingdom.village")  # tokens exist…
    assert all(not a.meta.get("fallback_only") for a in lib.search(category="map"))  # …fallbacks never listed


# --- NC-109 ---------------------------------------------------------------------------------

def test_nc109_licence_provenance_and_bad_refs(lib, client, tmp_path):
    def ai_asset(m, r):
        m["assets"][0]["provenance"] = {"original": True, "method": "ai"}
    refuse(lib, build_pack(tmp_path / "a", "fantasy", mutate=ai_asset), "provenance")

    def third_party(m, r):
        m["assets"][0]["license"] = {"spdx": "CC-BY-4.0", "author": "Someone", "original": False,
                                     "source_url": "ftp://x", "retrieved": "2026-12-01", "attribution": "by S"}
    refuse(lib, build_pack(tmp_path / "b", "fantasy", mutate=third_party), "bad_url")
    importer.import_pack(lib, build_pack(tmp_path / "c", "fantasy"))
    meta = client.get(f"/api/library/assets/{FV}:token.ranger").json()
    assert meta["license"] == {"spdx": "MIT", "author": "Tablebound contributors", "original": True,
                               "source_url": None, "attribution": None, "retrieved": None}
    assert meta["provenance"]["tool"] == "app.library.fixtures" and meta["fallback"] == "tb.core:fallback.token"
    for bad in ("C:/Users/x.png", "../maps/a.png", "https://example.com/a.png", "map.square", f"{FV}:", 42, None):
        assert lib.check_ref(bad, category="map").code == "bad_ref"  # any source (author/template/AI)
    assert lib.check_ref(f"{FV}:token.ranger", category="map").code == "wrong_category"
    assert lib.check_ref(f"{FV}:map.missing", category="map").code == "unknown_asset"


def test_nc104_directory_junction_refused(lib, tmp_path):
    """Windows reparse point (no admin needed): a junction inside the pack to a folder outside."""
    import subprocess
    import sys
    if sys.platform != "win32":
        pytest.skip("junctions are Windows-only")
    src = build_pack(tmp_path / "s", "fantasy")
    outside = tmp_path / "outside"
    outside.mkdir()
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(src / "linked"), str(outside)], capture_output=True)
    assert r.returncode == 0, r.stderr
    refuse(lib, src, "unsafe_path")
    no_leftovers(lib)
    assert outside.is_dir()  # the target was never touched


def test_control_frozen_build_starts_the_decoder_in_its_own_mode(tmp_path, monkeypatch, capsys):
    """Control fix (A1 in a PyInstaller build): sys.executable is the app there and refused `-I -c`
    (argparse exit 2 -> every asset 'decoder_crashed'). Frozen: `<exe> --tb-decode <file>`, cwd = the
    bundle, never the pack dir; the child keeps the full decode and the pixel limit."""
    import sys

    from app.library import decode as dec

    png = tmp_path / "pack" / "a.png"
    png.parent.mkdir()
    Image.new("RGBA", (40, 30)).save(png)
    exe = tmp_path / "bundle" / "Tablebound.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    argv, cwd = dec.child_command(png)
    assert argv == [str(exe), dec.CHILD_FLAG, str(png)] and "-c" not in argv
    assert cwd == str(exe.resolve().parent) and cwd != str(png.parent)
    # the decoder mode itself (what the launcher calls before anything else)
    assert dec.child_main(argv) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out == {"ok": True, "mime": "image/png", "format": "PNG", "width": 40, "height": 30, "alpha": True}
    bomb = tmp_path / "pack" / "b.png"
    Image.new("1", (9000, 9000)).save(bomb, format="PNG")
    dec.child_main([str(exe), dec.CHILD_FLAG, str(bomb)])
    assert json.loads(capsys.readouterr().out.strip())["code"] == "too_many_pixels"
    assert dec.child_main([str(exe), "--selftest"]) is None and dec.child_main([str(exe)]) is None
