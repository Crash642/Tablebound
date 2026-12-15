"""M1 features through the public API: dice, fog, tokens, regions, scenes, assets, migrations."""

import io
import json
import sqlite3
from collections import Counter

import pytest
from PIL import Image

from app.domain import fog
from app.domain.dice import SIDES, RollRequest, roll_values, seeded_rng
from app.main import create_app
from app.services import assets as asset_svc
from tests.conftest import LoopbackClient, Api


# --- dice --------------------------------------------------------------------------------

@pytest.mark.parametrize("sides", SIDES)
def test_every_die_stays_in_range_and_hits_both_ends(sides):
    rng = seeded_rng(sides)
    vals = Counter()
    for _ in range(4000 if sides == 100 else 1000):
        vals.update(roll_values(RollRequest(sides=sides, count=1), rng))
    assert min(vals) == 1 and max(vals) == sides and set(vals) <= set(range(1, sides + 1))


def test_roll_total_includes_modifier_and_multiple_dice(api):
    r = api.ok("dice.roll", {"sides": 8, "count": 5, "modifier": -3, "label": "Урон"})["data"]["roll"]
    assert len(r["values"]) == 5 and r["total"] == sum(r["values"]) - 3 and r["source"] == "digital"
    assert r["initiator"] == "gm"


@pytest.mark.parametrize("bad", [
    {"sides": 7}, {"sides": 20, "count": 0}, {"sides": 20, "count": 21}, {"sides": 20, "modifier": 101},
    {"sides": 20, "visibility": "everyone"}, {"sides": 20, "label": "x" * 61}, {"sides": "20; drop"},
])
def test_invalid_rolls_rejected(api, bad):
    r = api.post("dice.roll", bad)
    assert r["status"] == "rejected" and r["error"]["code"] == "invalid_payload"


def test_manual_physical_dice(api):
    r = api.ok("dice.record_manual", {"sides": 6, "count": 3, "values": [6, 1, 4], "modifier": 2})["data"]["roll"]
    assert r["source"] == "manual" and r["total"] == 13
    for bad in ({"sides": 6, "count": 2, "values": [7, 1]}, {"sides": 6, "count": 2, "values": [3]},
                {"sides": 6, "count": 1, "values": [0]}):
        assert api.post("dice.record_manual", bad)["status"] == "rejected", bad


def test_dice_history_persists_and_is_ordered(data_dir):
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        ids = [a.ok("dice.roll", {"sides": 20})["data"]["roll"]["id"] for _ in range(3)]
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        hist = c.get(f"{a.base}/dice?limit=2").json()["rolls"]
        assert [h["id"] for h in hist] == ids[::-1][:2]


def test_dice_settings_validated(api):
    api.ok("dice.settings", {"animate": False, "duration_s": 4})
    assert api.public()["dice"] == {"animate": False, "duration_s": 4}
    assert api.post("dice.settings", {"animate": True, "duration_s": 0})["status"] == "rejected"


# --- fog ---------------------------------------------------------------------------------

def _alpha_at(client, base, scene_id, x_frac, y_frac):
    png = client.get(f"{base}/scenes/{scene_id}/fog.png").content
    img = Image.open(io.BytesIO(png))
    return img.getpixel((int(img.width * x_frac), int(img.height * y_frac)))[3]


def test_fog_reveal_hide_undo_reset(api):
    crypt = api.scene_by_name("Склеп")
    sid, w, h = crypt["id"], crypt["map_w_px"], crypt["map_h_px"]
    far = (0.97, 0.05)
    assert _alpha_at(api.c, api.base, sid, *far) == 255  # hidden by default
    api.ok("fog.paint", {"scene_id": sid, "mode": "reveal", "radius_map_px": 60,
                         "points": [{"x": w * 0.97, "y": h * 0.05}]})
    assert _alpha_at(api.c, api.base, sid, *far) == 0
    api.ok("fog.undo", {"scene_id": sid})
    assert _alpha_at(api.c, api.base, sid, *far) == 255
    api.ok("fog.reset", {"scene_id": sid, "revealed": True})
    assert _alpha_at(api.c, api.base, sid, 0.5, 0.5) == 0
    api.ok("fog.rect", {"scene_id": sid, "mode": "hide", "x_map_px": 0, "y_map_px": 0, "w_map_px": w, "h_map_px": h})
    assert _alpha_at(api.c, api.base, sid, 0.5, 0.5) == 255


def test_fog_closed_rev_marks_every_change_that_may_hide(api):
    """A-06: clients may bridge a loading mask with an older one only after pure reveals."""
    sid = api.scene_by_name("Склеп")["id"]
    fog_of = lambda: api.state()["scenes"][sid]["fog"]  # noqa: E731
    rect = {"scene_id": sid, "x_map_px": 0, "y_map_px": 0, "w_map_px": 50, "h_map_px": 50}
    closed = fog_of()["closed_rev"]
    for mode, payload in [("fog.rect", rect | {"mode": "reveal"}), ("fog.reset", {"scene_id": sid, "revealed": True})]:
        api.ok(mode, payload)
        assert fog_of()["closed_rev"] == closed < fog_of()["rev"]  # reveals keep it
    for mode, payload in [("fog.rect", rect | {"mode": "hide"}), ("fog.undo", {"scene_id": sid}),
                          ("fog.reset", {"scene_id": sid, "revealed": False})]:
        api.ok(mode, payload)
        assert fog_of()["closed_rev"] == fog_of()["rev"], mode  # anything that may hide moves it


def test_fog_undo_history_is_bounded_and_eventually_empty(api):
    sid = api.scene_by_name("Руины")["id"]
    for i in range(3):
        api.ok("fog.paint", {"scene_id": sid, "mode": "reveal", "radius_map_px": 10, "points": [{"x": 10 + i, "y": 10}]})
    for _ in range(3):
        api.ok("fog.undo", {"scene_id": sid})
    # back at the demo's initial reveal (court region) — earlier history still available
    r = None
    for _ in range(60):
        r = api.post("fog.undo", {"scene_id": sid})
        if r["status"] == "rejected":
            break
    assert r["status"] == "rejected" and r["error"]["code"] == "nothing_to_undo"


def test_fog_payload_limits(api):
    sid = api.scene_by_name("Склеп")["id"]
    pts = [{"x": 1, "y": 1}] * 401
    assert api.post("fog.paint", {"scene_id": sid, "mode": "reveal", "radius_map_px": 5, "points": pts})["status"] == "rejected"
    assert api.post("fog.paint", {"scene_id": sid, "mode": "erase", "radius_map_px": 5, "points": pts[:1]})["status"] == "rejected"
    assert api.post("fog.paint", {"scene_id": "nope", "mode": "reveal", "radius_map_px": 5, "points": pts[:1]})["error"]["code"] == "unknown_scene"


def test_fog_mask_size_capped():
    png = fog.new_mask(20000, 10000)
    img = Image.open(io.BytesIO(png))
    assert max(img.size) == fog.MAX_MASK and img.mode == "L"
    assert not fog.revealed_at(png, 20000, 10000, 10000, 5000)
    png = fog.rect(png, 20000, 10000, "reveal", 9000, 4000, 2000, 2000)
    assert fog.revealed_at(png, 20000, 10000, 10000, 5000) and not fog.revealed_at(png, 20000, 10000, 100, 100)


def test_fog_disabled_scene_reports_flag(api):
    crypt = _publish(api)
    api.ok("fog.set_enabled", {"scene_id": crypt, "enabled": False})
    assert api.public()["scene"]["fog"]["enabled"] is False


# --- tokens, regions, scenes -------------------------------------------------------------

def _publish(api):
    crypt = api.scene_by_name("Склеп")["id"]
    api.ok("blackout.set", {"on": False})
    api.ok("scene.publish", {"scene_id": crypt})
    return crypt


def test_token_lifecycle(api):
    crypt = _publish(api)
    tid = api.ok("token.create", {"scene_id": crypt, "token": {"label": "Гоблин", "pos_map_px": {"x": 100, "y": 100}}})["data"]["token_id"]
    api.ok("token.update", {"scene_id": crypt, "token_id": tid, "patch": {"pos_map_px": {"x": 175, "y": 105}}})
    pub_tok = next(t for t in api.public()["scene"]["tokens"] if t["id"] == tid)
    assert pub_tok["pos_map_px"] == {"x": 175, "y": 105}
    for bad in ({"size_mm": 1}, {"color": "blue"}, {"pos_map_px": {"x": 1e9, "y": 0}}, {"id": "other"}):
        assert api.post("token.update", {"scene_id": crypt, "token_id": tid, "patch": bad})["status"] == "rejected", bad
    api.ok("token.delete", {"scene_id": crypt, "token_id": tid})
    assert tid not in {t["id"] for t in api.public()["scene"]["tokens"]}


def test_token_used_by_event_cannot_be_deleted(api):
    crypt = api.scene_by_name("Склеп")
    keeper = next(t for t in crypt["tokens"].values() if t["label"] == "Хранитель")
    assert api.post("token.delete", {"scene_id": crypt["id"], "token_id": keeper["id"]})["status"] == "rejected"


def test_scene_delete_rules(api):
    crypt, ruins = api.scene_by_name("Склеп")["id"], api.scene_by_name("Руины")["id"]
    api.ok("scene.publish", {"scene_id": crypt})
    assert api.post("scene.delete", {"scene_id": crypt})["status"] == "rejected"  # published
    assert api.post("scene.delete", {"scene_id": ruins})["status"] == "rejected"  # used by ev-surface
    new = api.ok("scene.create", {"name": "Пустырь", "demo": "ruins"})["data"]["scene_id"]
    api.ok("scene.delete", {"scene_id": new})
    assert new not in api.state()["scenes"]


def test_scene_create_validation(api):
    assert api.post("scene.create", {"name": "X"})["status"] == "rejected"
    assert api.post("scene.create", {"name": "X", "demo": "crypt", "asset_id": "a" * 64})["status"] == "rejected"
    assert api.post("scene.create", {"name": "X", "asset_id": "a" * 64})["error"]["code"] == "unknown_asset"
    assert api.post("scene.create", {"name": "X", "demo": "../../etc"})["error"]["code"] == "unknown_demo"


# --- assets ------------------------------------------------------------------------------

def _png(w=64, h=48, color=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def test_asset_upload_dedupe_and_scene(api):
    data = _png()
    r1 = api.c.post("/api/assets", files={"file": ("map.png", data, "image/png")}).json()
    r2 = api.c.post("/api/assets", files={"file": ("again.png", data, "image/png")}).json()
    assert r1["id"] == r2["id"] and (r1["width"], r1["height"]) == (64, 48)
    assert len(api.c.get("/api/assets").json()["assets"]) == 1
    sid = api.ok("scene.create", {"name": "Своя", "asset_id": r1["id"], "map_cell_px": 16})["data"]["scene_id"]
    sc = api.state()["scenes"][sid]
    assert sc["map_url"] == f"/api/assets/{r1['id']}" and sc["grid"]["map_cell_px"] == 16
    got = api.c.get(sc["map_url"])
    assert got.status_code == 200 and got.content == data and got.headers["content-type"] == "image/png"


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
    for bad in ("..%2F..%2Ftabletop.db", "0" * 64, "ZZ"):
        assert api.c.get(f"/api/assets/{bad}").status_code == 404


# --- migrations ---------------------------------------------------------------------------

M0_STATE = {
    "revision": 7, "blackout": False, "test_pattern": False,
    "projection": {"id": "default", "name": "Стол", "table_w_mm": 900, "table_h_mm": 500, "output_w_px": 1920,
                   "output_h_px": 1080, "corners_px": [{"x": 0, "y": 0}, {"x": 1920, "y": 0}, {"x": 1920, "y": 1080},
                                                       {"x": 0, "y": 1080}], "physically_verified": False},
    "scenes": {"demo-crypt": {"id": "demo-crypt", "name": "Демо: склеп", "map_url": "/assets/demo/crypt.png",
                              "map_w_px": 2100, "map_h_px": 1400,
                              "grid": {"kind": "square", "map_cell_px": 70, "origin_map_px": {"x": 0, "y": 0}, "opacity": 0.5},
                              "placement": {"scale_mode": "true", "cell_mm": 25.4, "rotation": 0,
                                            "center_mm": {"x": 450, "y": 250}, "anchor_map_px": {"x": 1050, "y": 700}}}},
    "working_scene_id": "demo-crypt", "published_scene_id": "demo-crypt",
}


def _make_m0_db(path):
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE sessions (id VARCHAR(64) PRIMARY KEY, revision INTEGER NOT NULL, state_json TEXT NOT NULL)")
        c.execute("CREATE TABLE commands (session_id VARCHAR(64), command_id VARCHAR(64), type VARCHAR(64) NOT NULL, "
                  "revision INTEGER NOT NULL, result_json TEXT NOT NULL, created_at VARCHAR(32) NOT NULL, "
                  "PRIMARY KEY (session_id, command_id))")
        c.execute("INSERT INTO sessions VALUES ('main', 7, ?)", (json.dumps(M0_STATE),))
        c.execute("INSERT INTO commands VALUES ('main', 'old-command-0001', 'blackout.set', 7, "
                  "'{\"command_id\":\"old-command-0001\",\"status\":\"committed\",\"revision\":7}', '2026-01-01T00:00:00')")


def test_migration_from_m0_keeps_data_and_backs_up(data_dir):
    _make_m0_db(data_dir / "tabletop.db")
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        assert a.sid == "main"  # the M0 session becomes the active campaign, no demo duplicate
        s = a.state()
        assert s["revision"] == 7 and s["published_scene_id"] == "demo-crypt"
        assert s["scenes"]["demo-crypt"]["fog"]["enabled"] is False  # M0 maps stay visible
        assert a.public()["scene"]["id"] == "demo-crypt"
        # old idempotency record still honoured (payload hash unknown -> replay)
        old = c.post(f"{a.base}/commands", json={"command_id": "old-command-0001", "type": "blackout.set", "payload": {"on": True}}).json()
        assert old["revision"] == 7 and a.state()["blackout"] is False
        a.ok("token.create", {"scene_id": "demo-crypt", "token": {"pos_map_px": {"x": 1, "y": 1}}})
    backups = list((data_dir / "backups").glob("tabletop-*-before-v*.db"))  # named after the target version
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as b:
        assert b.execute("SELECT revision FROM sessions").fetchone() == (7,)
    with LoopbackClient(create_app(data_dir)) as c:  # second start: no new backup, no re-migration
        assert Api(c).state()["revision"] == 8
    assert len(list((data_dir / "backups").glob("*.db"))) == 1


def test_newer_database_refused(data_dir):
    with LoopbackClient(create_app(data_dir)):
        pass
    with sqlite3.connect(data_dir / "tabletop.db") as c:
        c.execute("UPDATE schema_version SET version = 99")
    with pytest.raises(RuntimeError, match="новее"):
        create_app(data_dir)


def test_fog_rev_is_monotonic_even_when_undo_reuses_versions(api):
    """Clients order fog masks by `rev`; `version` goes back on undo and is reused afterwards."""
    sid = api.scene_by_name("Склеп")["id"]
    fogs = []
    paint = {"scene_id": sid, "mode": "reveal", "radius_map_px": 30, "points": [{"x": 50, "y": 50}]}
    api.ok("fog.paint", paint)
    fogs.append(api.state()["scenes"][sid]["fog"])
    api.ok("fog.undo", {"scene_id": sid})
    fogs.append(api.state()["scenes"][sid]["fog"])
    api.ok("fog.paint", dict(paint, points=[{"x": 900, "y": 900}]))
    fogs.append(api.state()["scenes"][sid]["fog"])
    assert fogs[1]["version"] < fogs[0]["version"] and fogs[2]["version"] == fogs[0]["version"]  # reused
    assert fogs[0]["rev"] < fogs[1]["rev"] < fogs[2]["rev"]


def test_migration_v1_to_v2_adds_save_slots_and_backs_up(data_dir):
    """An M1 database (schema 1, no adventure_saves) upgrades in place with a backup (G1)."""
    import sqlite3

    from sqlalchemy import create_engine, inspect

    from app.storage.migrations import LATEST

    with LoopbackClient(create_app(data_dir)) as c:
        sid = Api(c).sid
    db = data_dir / "tabletop.db"
    with sqlite3.connect(db) as conn:  # roll the file back to what M1 wrote
        conn.execute("DROP TABLE adventure_saves")
        conn.execute("DROP TABLE saves")
        conn.execute("DROP TABLE campaign_meta")
        conn.execute("UPDATE schema_version SET version = 1")
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        assert a.sid == sid and a.state()["adventure"] is None  # old snapshots load unchanged
    assert "adventure_saves" in inspect(create_engine(f"sqlite:///{db}")).get_table_names()
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT version FROM schema_version").fetchone()[0] == LATEST
    assert len(list((data_dir / "backups").glob(f"tabletop-*-before-v{LATEST}.db"))) == 1
