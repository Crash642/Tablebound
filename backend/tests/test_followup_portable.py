"""Follow-up E2: portable map / scenario bundle (experimental directory format, CLI/API-level).

Computer A (the GM's) exports; computer B is a SEPARATE fresh data dir with no packs at all.
E-PORT-01 map, E-PORT-02 scenario bundle played to an ending on B (A unchanged), E-PORT-03 invalid
bundles refused with nothing left behind, E-PORT-04 blind import / exclusions / licence.
"""

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from conftest import Api, LoopbackClient
from app.content.samples import cellar_doc
from app.library import portable
from app.main import create_app

FV = "demo.fantasy_village"


def sha_tree(d: Path) -> dict:
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(d.rglob("*")) if p.is_file() and "backups" not in p.parts and p.suffix not in (".db-wal", ".db-shm")}


def db_counts(db: Path) -> dict:
    with sqlite3.connect(db) as c:
        return {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                for t in ("packs", "library_assets", "scenario_drafts", "scenario_versions", "sessions")}


@pytest.fixture
def a(night_app):
    with LoopbackClient(night_app) as client:
        yield night_app, client


def computer_b(tmp_path):
    app = create_app(tmp_path / "B")
    return app, LoopbackClient(app)


def published(c) -> str:
    d = c.post("/api/authoring/scenarios", json={"doc": cellar_doc()}).json()
    return c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()["scenario_id"]


def test_e_port_01_map_travels_with_geometry(a, tmp_path):
    app_a, ca = a
    lib = app_a.state.library
    src = lib.get(f"{FV}:map.square")
    out = tmp_path / "export_map"
    new_ref = portable.export_map(lib, f"{FV}:map.square", out)
    files = {p.name for p in out.rglob("*") if p.is_file()}
    assert files == {"manifest.json", Path(src.path).name}
    app_b, cb = computer_b(tmp_path)
    with cb:
        res = portable.import_bundle(app_b.state.library, out)
        assert res["kind"] == "pack" and res["new"] is True
        b = app_b.state.library.get(new_ref)
        assert b.sha256 == src.sha256 and b.meta["map"] == src.meta["map"]  # size, cell, origin
        assert b.path.read_bytes() == src.path.read_bytes()
        # the map is usable and served on B: a set campaign on it shows the very same file
        s = cb.post("/api/tablesets", json={"doc": {"format": "tb.tableset@1", "title": "Перенос",
                                                    "context": "fantasy.kingdom.village", "maps": [new_ref],
                                                    "entities": []}}).json()
        assert s["problems"] == [], s
        assert cb.post(f"/api/tablesets/{s['id']}/publish").status_code == 200
        sid = cb.post(f"/api/tablesets/{s['id']}/start", json={"name": "B", "version": 1}).json()["id"]
        scene = next(iter(cb.get(f"/api/sessions/{sid}/state").json()["scenes"].values()))
        assert scene["library_ref"] == new_ref and scene["map_url"].endswith(src.sha256)
        assert cb.get(scene["map_url"]).content == src.path.read_bytes()
        assert portable.import_bundle(app_b.state.library, out)["new"] is False  # repeat = no-op


def test_e_port_02_scenario_bundle_plays_on_a_fresh_computer(a, tmp_path):
    app_a, ca = a
    scn = published(ca)
    a_db = Path(app_a.state.library.data_dir if hasattr(app_a.state.library, "data_dir") else
                app_a.state.library.packs_dir.parent) / "tabletop.db"
    before_a = (db_counts(a_db), sha_tree(app_a.state.library.packs_dir))
    out = tmp_path / "bundle"
    res = portable.export_scenario(app_a.state.library, scn, out)
    assert res["packs"] >= 1
    names = [p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()]
    assert "bundle.json" in names and not any(n.endswith((".db", ".db-wal", ".json.tmp")) for n in names)
    text = (out / "bundle.json").read_text(encoding="utf-8")
    assert ":\\\\" not in text and "Users" not in text  # no absolute paths
    assert (db_counts(a_db), sha_tree(app_a.state.library.packs_dir)) == before_a  # A unchanged
    app_b, cb = computer_b(tmp_path)
    with cb:
        assert [x["id"] for x in cb.get("/api/library/packs").json()["packs"] if x["id"] != "tb.core"] == []
        r = portable.import_bundle(app_b.state.library, out)
        assert r["kind"] == "scenario" and r["packs_added"]
        camp = cb.post("/api/campaigns", json={"name": "Погреб на B", "template": "adventure",
                                               "scenario": r["scenario_id"], "mode": "free"})
        assert camp.status_code == 200, camp.text
        from tests.test_night_generator import play_to_end
        api = Api.__new__(Api)
        cid = camp.json()["id"]
        api.c, api.sid, api.base = cb, cid, f"/api/sessions/{cid}"
        assert play_to_end(api)["ending"]


def _bundle(a, tmp_path) -> Path:
    app_a, ca = a
    out = tmp_path / "bundle"
    portable.export_scenario(app_a.state.library, published(ca), out)
    return out


def _bad(tmp_path, src: Path, name: str, mutate) -> Path:
    d = tmp_path / name
    shutil.copytree(src, d)
    mutate(d)
    return d


def test_e_port_03_invalid_bundles_refused_without_leftovers(a, tmp_path):
    src = _bundle(a, tmp_path)
    pack_dir = next((src / "packs").iterdir())
    png = next(p for p in pack_dir.rglob("*.png"))

    def tamper(d):  # a changed image: hash mismatch inside the importer
        f = d / png.relative_to(src)
        f.write_bytes(f.read_bytes()[:-8] + b"\0" * 8)

    def wrong_manifest_sha(d):
        b = json.loads((d / "bundle.json").read_text(encoding="utf-8"))
        b["packs"][0]["manifest_sha256"] = "0" * 64
        (d / "bundle.json").write_text(json.dumps(b), encoding="utf-8")

    def extra_dir(d):
        (d / "packs" / "evil.pack@1.0.0").mkdir()

    def bad_format(d):
        b = json.loads((d / "bundle.json").read_text(encoding="utf-8"))
        b["format"] = "tb.bundle@9"
        (d / "bundle.json").write_text(json.dumps(b), encoding="utf-8")

    def broken_doc(d):  # the scenario itself fails the normal validator: packs are rolled back
        b = json.loads((d / "bundle.json").read_text(encoding="utf-8"))
        b["doc"]["start"] = "no_such_node"
        (d / "bundle.json").write_text(json.dumps(b), encoding="utf-8")

    cases = {"tamper": tamper, "manifest": wrong_manifest_sha, "extra": extra_dir, "format": bad_format,
             "doc": broken_doc}
    bads = {k: _bad(tmp_path, src, k, f) for k, f in cases.items()}
    app_b, cb = computer_b(tmp_path)
    with cb:
        db = tmp_path / "B" / "tabletop.db"
        before = db_counts(db)
        for k, d in bads.items():
            with pytest.raises(Exception) as e:
                portable.import_bundle(app_b.state.library, d)
            assert db_counts(db) == before, k
            # no installed pack dir and no partial file; the importer's own empty work dir may stay
            left = sorted(x.relative_to(tmp_path / "B").as_posix() for x in (tmp_path / "B" / "packs").rglob("*")
                          if x.name != ".staging") if (tmp_path / "B" / "packs").exists() else []
            assert left == [], (k, left)
            assert e.type.__name__ in ("PortableError", "CompileError"), (k, e.type)
        assert src.exists() and (src / "bundle.json").is_file()  # the source is never changed


def test_e_port_03_same_version_different_content_is_a_conflict(a, tmp_path):
    src = _bundle(a, tmp_path)
    app_b, cb = computer_b(tmp_path)
    with cb:
        from app.library import importer
        from app.library.fixtures import build_pack

        def other(m, root):  # same id and version, different title -> different manifest
            m["title"] = {"ru": "Другая деревня"}
        importer.import_pack(app_b.state.library, build_pack(tmp_path / "other", "fantasy", mutate=other))
        before = db_counts(tmp_path / "B" / "tabletop.db")
        with pytest.raises(portable.PortableError) as e:
            portable.import_bundle(app_b.state.library, src)
        assert e.value.problems[0].code in ("version_exists", "hash_mismatch")
        assert db_counts(tmp_path / "B" / "tabletop.db") == before


def test_e_port_04_blind_import_and_exclusions(a, tmp_path):
    app_a, ca = a
    # a blind draft is not exportable before the explicit reveal
    r = ca.post("/api/generator/blind", json={"doc": {"context": "fantasy.kingdom.village", "seed": 11}}).json()
    from app.storage.db import ScenarioVersionRow
    from sqlalchemy import select
    with app_a.state.library.sm() as s:
        blind_scn = s.scalars(select(ScenarioVersionRow).where(ScenarioVersionRow.draft_id == r["draft_id"])).one().scenario_id
    with pytest.raises(portable.PortableError) as e:
        portable.export_scenario(app_a.state.library, blind_scn, tmp_path / "blind_out")
    assert e.value.problems[0].code == "blind"
    src = _bundle(a, tmp_path)
    app_b, cb = computer_b(tmp_path)
    with cb:
        res = portable.import_bundle(app_b.state.library, src, blind=True)
        assert "title" not in res
        assert cb.get(f"/api/authoring/scenarios/{res['draft_id']}").status_code == 403
        cid = cb.post("/api/campaigns", json={"name": "Сюрприз", "template": "adventure",
                                              "scenario": res["scenario_id"], "mode": "free"}).json()["id"]
        view = cb.get(f"/api/sessions/{cid}/state").json()
        assert view["blind"] is True and list(view["scenes"]) == [view["published_scene_id"]]
        assert "Погреб" not in json.dumps(view["scenes"], ensure_ascii=False)


def test_e_port_04_licence_blocks_export(night_app, tmp_path):
    from app.library import importer
    from app.library.fixtures import build_pack

    def closed(m, root):
        m["version"] = "9.0.0"  # same pack id (its item refs stay valid), a separate version
        # importable ("own, do not distribute", the user-upload licence) but never redistributable
        m["license_default"] = {"spdx": "LicenseRef-user-local", "author": "Студия", "original": False,
                                "source_url": "https://example.invalid/shop", "retrieved": "2026-12-16"}
        for x in m["assets"]:
            x.pop("license", None)
    with LoopbackClient(night_app):
        lib = night_app.state.library
        pid, ver, _ = importer.import_pack(lib, build_pack(tmp_path / "closed", "fantasy", mutate=closed))
        with pytest.raises(portable.PortableError) as e:
            portable.export_pack(lib, pid, ver, tmp_path / "out")
        assert e.value.problems[0].code == "licence_blocks_export"
        assert not (tmp_path / "out").exists() or not any((tmp_path / "out").iterdir())
