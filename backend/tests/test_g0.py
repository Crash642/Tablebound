"""G0 technical base: settings (G0.2), hardware profiles + migration v3 (G0.3), campaign metadata
(G0.4), shared saves (G0.8). Criteria G0-06, G0-07, G0-08, G0-12, G0-13 in docs/ACCEPTANCE.md.
Every migration runs on a database made in tmp_path, never on the user's data."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from conftest import Api, LoopbackClient

from app.main import create_app
from app.storage import migrations  # backup is named after the target schema (v4 since the night library slice)

CUSTOM = {"id": "default", "name": "Стол", "table_w_mm": 1200, "table_h_mm": 700, "output_w_px": 1920,
          "output_h_px": 1080, "corners_px": [{"x": 10, "y": 5}, {"x": 1900, "y": 0}, {"x": 1920, "y": 1080},
                                              {"x": 0, "y": 1070}], "physically_verified": True}


def _make_v2(data_dir):
    """A schema-2 database as G1 wrote it: calibration inside snapshots, slots in adventure_saves."""
    with LoopbackClient(create_app(data_dir)) as c:
        demo = Api(c).sid
        adv = c.post("/api/campaigns", json={"name": "Башня", "template": "adventure"}).json()["id"]
        c.post(f"/api/campaigns/{adv}/activate")
        a = Api(c)
        a.ok("adv.save", {"slot": 2})
    db = data_dir / "tabletop.db"
    with sqlite3.connect(db) as conn:
        for sid, raw in conn.execute("SELECT id, state_json FROM sessions").fetchall():
            st = json.loads(raw)
            st["projection"] = CUSTOM if sid == adv else dict(CUSTOM, table_w_mm=900, table_h_mm=500,
                                                              corners_px=[{"x": 0, "y": 0}, {"x": 1920, "y": 0},
                                                                          {"x": 1920, "y": 1080}, {"x": 0, "y": 1080}],
                                                              physically_verified=False)
            conn.execute("UPDATE sessions SET state_json = ? WHERE id = ?", (json.dumps(st), sid))
        conn.execute("INSERT INTO adventure_saves (session_id, slot, label, state_json, fog_json, created_at) "
                     "SELECT session_id, slot, label, state_json, fog_json, created_at FROM saves")
        conn.execute("DROP TABLE saves")
        conn.execute("DROP TABLE campaign_meta")
        conn.execute("DELETE FROM projection_profiles")
        conn.execute("DELETE FROM app_settings WHERE key = 'settings'")
        conn.execute("UPDATE schema_version SET version = 2")
    return demo, adv


def test_migration_v3_moves_calibration_to_profiles(data_dir):
    demo, adv = _make_v2(data_dir)
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        assert a.sid == adv
        prof = a.state()["projection"]  # the active campaign's calibration, verified flag kept
        assert prof["table_w_mm"] == 1200 and prof["corners_px"][0] == {"x": 10, "y": 5}
        assert prof["physically_verified"] is True and prof["name"] == "Из кампании «Башня»"
        assert c.get("/api/settings").json()["hardware"]["default_profile_id"] == prof["id"]
        camps = {x["id"]: x for x in c.get("/api/campaigns").json()["campaigns"]}
        assert camps[adv]["projection_profile_id"] == prof["id"] and camps[adv]["mode"] == "adventure"
        assert camps[demo]["projection_profile_id"] == "default" and camps[demo]["mode"] == "table"
        assert c.get(f"/api/sessions/{adv}/adventure/saves").json()["slots"][1]["label"]  # G1 slot carried over
        a.ok("adv.load", {"slot": 2}, expected_revision=a.state()["revision"])
    db = data_dir / "tabletop.db"
    with sqlite3.connect(db) as conn:
        assert all("projection" not in json.loads(r[0]) for r in conn.execute("SELECT state_json FROM sessions"))
        profiles = conn.execute("SELECT COUNT(*) FROM projection_profiles").fetchone()[0]
    assert len(list((data_dir / "backups").glob(f"tabletop-*-before-v{migrations.LATEST}.db"))) == 1
    with LoopbackClient(create_app(data_dir)):  # second start: no re-migration, no new backup or profile
        pass
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM projection_profiles").fetchone()[0] == profiles


def test_migration_v3_rerun_is_idempotent(data_dir):
    from sqlalchemy import create_engine

    from app.storage.migrations import _m3

    _make_v2(data_dir)
    engine = create_engine(f"sqlite:///{data_dir / 'tabletop.db'}")
    _m3(engine)
    counts = lambda: [engine.connect().exec_driver_sql(f"SELECT COUNT(*) FROM {t}").scalar()  # noqa: E731
                      for t in ("projection_profiles", "campaign_meta", "saves")]
    first = counts()
    _m3(engine)  # e.g. a crash between the migration and the version stamp
    assert counts() == first
    engine.dispose()


def test_failed_upgrade_retried_in_the_same_second_keeps_the_original_backup(data_dir, monkeypatch):
    """v1 -> v3: step 2 commits, step 3 fails, the app is restarted within the same second. The second
    backup (of the half-migrated v2 database) must not replace the only copy of the original v1."""
    import pytest

    from app.storage import migrations

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 16, 9, 27, 33)

    def broken(engine):
        raise RuntimeError("simulated failure inside step 3")

    _make_v2(data_dir)
    with sqlite3.connect(data_dir / "tabletop.db") as conn:
        conn.execute("UPDATE schema_version SET version = 1")  # an M1 database: two steps to go
    monkeypatch.setattr(migrations, "datetime", Frozen)
    monkeypatch.setitem(migrations.MIGRATIONS, 3, broken)
    for _ in range(2):  # first start, then the restart in the same second
        with pytest.raises(RuntimeError, match="simulated"):
            create_app(data_dir)
    versions = []
    for f in sorted((data_dir / "backups").glob(f"tabletop-*-before-v{migrations.LATEST}*.db")):
        with sqlite3.connect(f) as conn:
            versions.append(conn.execute("SELECT version FROM schema_version").fetchone()[0])
    assert 1 in versions, f"the pre-upgrade backup was overwritten: {versions}"


def test_profile_priority_and_loading_a_save_keeps_hardware(api):
    """explicit choice -> campaign profile -> global default -> built-in (G0-13)."""
    c = api.c
    hall = api.ok("projection.save_profile", {"name": "Зал"})["data"]["profile_id"]  # explicit: active + linked
    other = c.post("/api/campaigns", json={"name": "Другая", "template": "empty"}).json()["id"]
    c.post(f"/api/campaigns/{other}/activate")
    assert Api(c).state()["projection"]["id"] == "default"  # no own profile, global default = built-in
    s = c.get("/api/settings").json()
    s["hardware"]["default_profile_id"] = hall
    assert c.put("/api/settings", json=s).status_code == 200
    c.post(f"/api/campaigns/{api.sid}/activate")
    c.post(f"/api/campaigns/{other}/activate")
    assert Api(c).state()["projection"]["id"] == hall  # global default
    assert c.put(f"/api/campaigns/{other}/profile", json={"profile_id": "default"}).status_code == 200
    c.post(f"/api/campaigns/{other}/activate")
    assert Api(c).state()["projection"]["id"] == "default"  # the campaign's own wins
    assert c.put(f"/api/campaigns/{other}/profile", json={"profile_id": "nope"}).status_code == 422

    # a save made under one profile and loaded under another keeps the active profile
    o = Api(c)
    sid = o.ok("save.write", {"kind": "quick"})["data"]["save"]["id"]
    o.ok("projection.load_profile", {"profile_id": hall})
    o.ok("save.load", {"save_id": sid}, expected_revision=o.state()["revision"])
    assert o.state()["projection"]["id"] == hall


def test_settings_validate_persist_and_reset_without_touching_campaigns(data_dir):
    with LoopbackClient(create_app(data_dir)) as c:
        s = c.get("/api/settings").json()
        assert s["schema"] == 1 and s["language"] == "ru"
        s["language"], s["audio"]["music"] = "en", 0.25
        assert c.put("/api/settings", json=s).json()["language"] == "en"
        bad = dict(s, ui_scale=9)
        r = c.put("/api/settings", json=bad)
        assert r.status_code == 422 and r.json()["error"] == {
            "code": "invalid_settings", "message": "Неверное значение настройки ui_scale", "params": {"field": "ui_scale"}}
        assert c.put("/api/settings", json=dict(s, unknown=1)).status_code == 422
        assert c.put("/api/settings", json=dict(s, schema=99)).status_code == 422
        n = len(c.get("/api/campaigns").json()["campaigns"])
    with LoopbackClient(create_app(data_dir)) as c:
        assert c.get("/api/settings").json()["audio"]["music"] == 0.25  # survives a restart
        assert c.post("/api/settings/reset").json()["language"] == "ru"
        assert len(c.get("/api/campaigns").json()["campaigns"]) == n


def test_settings_schema_upgrade_runs_on_read(monkeypatch):
    from app.services import settings as st

    monkeypatch.setattr(st, "SCHEMA", 2)

    def v2(d):  # an imagined v2 that renamed "lang" to "language"
        lang = d.pop("lang", "")
        return {**d, "language": "en" if lang == "english" else "ru"}

    monkeypatch.setitem(st.UPGRADES, 2, v2)
    assert st.upgrade({"schema": 1, "lang": "english"}) == {"schema": 2, "language": "en"}
    assert st.parse("{broken").language == "ru"  # an unreadable document never blocks the app


def test_copy_and_delete_campaign_keep_profiles_and_settings(api):
    c = api.c
    pid = api.ok("projection.save_profile", {"name": "Гостиная"})["data"]["profile_id"]
    api.ok("save.write", {"kind": "manual", "slot": 1})
    copy = c.post(f"/api/campaigns/{api.sid}/copy", json={}).json()["id"]
    camps = {x["id"]: x for x in c.get("/api/campaigns").json()["campaigns"]}
    assert camps[copy]["name"].endswith("(копия)") and camps[copy]["projection_profile_id"] == pid
    assert c.get(f"/api/sessions/{copy}/saves").json()["manual"][0]["id"]
    assert c.get(f"/api/sessions/{copy}/state").json()["scenes"].keys() == api.state()["scenes"].keys()

    r = c.delete(f"/api/campaigns/{api.sid}").json()  # the active one
    assert r["active"] != api.sid and c.get(f"/api/sessions/{api.sid}/state").status_code == 404
    assert c.get(f"/api/sessions/{api.sid}/saves").status_code == 404
    assert pid in {p["id"] for p in c.get("/api/projection-profiles").json()["profiles"]}
    assert c.get("/api/settings").status_code == 200


def test_generic_save_load_keeps_blackout_fog_order_and_active_campaign(api):
    """save.write / save.load for any campaign keep the contracts of adv.load (G1-02, G1-07)."""
    c = api.c
    crypt = api.scene_by_name("Склеп")["id"]
    api.ok("scene.publish", {"scene_id": crypt})
    api.ok("blackout.set", {"on": False})
    sid = api.ok("save.write", {"kind": "manual", "slot": 3, "label": "До вскрытия"})["data"]["save"]["id"]
    api.ok("fog.rect", {"scene_id": crypt, "mode": "reveal", "x_map_px": 0, "y_map_px": 0, "w_map_px": 400, "h_map_px": 400})
    api.ok("blackout.set", {"on": True})
    rev_before = api.state()["scenes"][crypt]["fog"]["rev"]
    r = api.post("save.load", {"save_id": sid})
    assert r["status"] == "rejected" and r["error"]["code"] == "revision_required"
    api.ok("save.load", {"save_id": sid}, expected_revision=api.state()["revision"])
    st = api.state()
    fog = st["scenes"][crypt]["fog"]
    assert st["blackout"] is True  # a load never lifts the blackout
    assert fog["rev"] > rev_before and fog["closed_rev"] == fog["rev"]  # restored mask counts as closing
    assert c.get("/api/active").json()["session_id"] == api.sid
    other = c.post("/api/campaigns", json={"name": "Чужая", "template": "empty"}).json()["id"]
    foreign = c.post(f"/api/sessions/{other}/commands", json={
        "command_id": "x" * 12, "type": "save.load", "payload": {"save_id": sid}, "expected_revision": 0}).json()
    assert foreign["error"]["code"] == "unknown_save"  # never another campaign's save
    saves = c.get(f"/api/sessions/{api.sid}/saves").json()
    assert saves["manual"][2]["label"] == "До вскрытия" and saves["manual"][0]["id"] is None


def test_autosave_ring_by_play_time(api):
    from app.services.saves import autosave_if_due

    sm = api.c.app.state.service._sm
    t0 = datetime.now(timezone.utc) + timedelta(hours=1)  # after the autosave the setup commands made
    ids = [autosave_if_due(sm, api.sid, t0 + timedelta(minutes=6 * i)) for i in range(7)]
    assert all(ids) and autosave_if_due(sm, api.sid, t0 + timedelta(minutes=37)) is None  # not due yet
    autos = api.c.get(f"{api.base}/saves").json()["auto"]
    assert [a["id"] for a in autos] == ids[::-1][:5]  # newest first, ring of 5 (default)
    s = api.c.get("/api/settings").json()
    s["saves"]["autosave_every_min"] = 0
    api.c.put("/api/settings", json=s)
    assert autosave_if_due(sm, api.sid, t0 + timedelta(days=1)) is None  # off

def test_two_migrators_in_the_same_second_never_share_a_backup(tmp_path, monkeypatch):
    """Two TABLEBOUND instances on one data folder (nothing prevents a second start) can name their
    backups in the same second. Both reach the "is this name free?" step before either file exists;
    each must still end up with its own copy - not one file written twice."""
    import threading
    from pathlib import Path

    from app.storage import migrations

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 16, 9, 27, 33)

    bdir = tmp_path / "backups"
    srcs = []
    for mark in ("A", "B"):
        src = tmp_path / f"{mark}.db"
        with sqlite3.connect(src) as conn:
            conn.execute("CREATE TABLE t (v TEXT)")
            conn.execute("INSERT INTO t VALUES (?)", (mark,))
        srcs.append(src)
    monkeypatch.setattr(migrations, "datetime", Frozen)
    both_checked = threading.Barrier(2)
    real_exists = Path.exists

    def exists_side_by_side(self, *a, **k):  # both look before either creates (the race window)
        r = real_exists(self, *a, **k)
        if self.parent == bdir and self.name.startswith("tabletop-"):
            try:
                both_checked.wait(timeout=2)
            except threading.BrokenBarrierError:
                pass
        return r

    monkeypatch.setattr(Path, "exists", exists_side_by_side)
    out: dict[str, Path] = {}
    threads = [threading.Thread(target=lambda s=s: out.__setitem__(s.stem, migrations.backup(s, bdir, "before-v3")))
               for s in srcs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert out["A"] != out["B"], f"both migrators wrote the same backup file: {out['A'].name}"
    for mark, f in out.items():
        with sqlite3.connect(f) as conn:
            assert conn.execute("SELECT v FROM t").fetchone()[0] == mark
