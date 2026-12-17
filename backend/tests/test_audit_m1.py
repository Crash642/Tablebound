"""Regression tests for the external M1 audit (2026-12-15), defects А-01…А-10.

Each test reproduces the audited scenario; they failed on revision 2879351 and pass after the fixes. Since
ADR-0012 they run on the projection table session (format-2 store) and the play-layer phone pairing; the
story/event (А-02) and fog (А-07) defects went away with those prototype features, the projection-remote
revocation (А-03) and foreign-initiator replay (А-05) with the projection remote itself (phones pair and are
revoked through /api/v2/play, tests/play). Frontend-only defects (А-01, А-04, А-06, А-10) are covered in
frontend/tests/audit.test.ts and e2e.
"""

import hashlib
import io
import json
import threading

import pytest
from PIL import Image

from app.main import create_app
from app.services import assets
from app.storage.db import AssetRow, CommandRow
from conftest import LoopbackClient, cmd


# --- А-05: a stored result is never handed out without its hash / initiator ------------------


def test_legacy_command_without_hash_is_not_replayed(app, api):
    """M0 rows carry no payload hash/initiator: their stored result is never handed out."""
    base = f"/api/sessions/{api.sid}"
    c = cmd("blackout.set", {"on": True})
    with app.state.service._sm() as db:
        db.add(CommandRow(session_id=api.sid, command_id=c["command_id"], type="blackout.set", revision=1,
                          result_json=json.dumps({"command_id": c["command_id"], "status": "committed", "revision": 1,
                                                  "data": {"secret": "old"}}),
                          created_at="2026-01-01T00:00:00", payload_hash=None, initiator=None))
        db.commit()
    r = api.c.post(f"{base}/commands", json=c).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "command_id_reused" and "old" not in json.dumps(r)


# --- А-08: one-time pairing codes under concurrency ---------------------------------------


# --- А-08: one-time pairing codes under concurrency (the play-layer phone pairing) -----------

@pytest.mark.parametrize("n", [2, 10, 24])
def test_pairing_code_consumed_exactly_once_under_concurrency(data_dir, n):
    from app.api.play import service_for
    from app.play.db import DeviceRow

    with LoopbackClient(create_app(data_dir)):
        pairing = service_for(data_dir).pairing
        code, _ = pairing.create_invite("p-1", "hero")
        barrier = threading.Barrier(n)
        results, errors = [], []

        def worker():
            barrier.wait()
            try:
                results.append(pairing.pair(code, "Телефон"))
            except Exception as e:  # a 500 in the HTTP route
                errors.append(repr(e))

        threads = [threading.Thread(target=worker) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
        assert sum(r is not None for r in results) == 1
        with pairing.store.sm() as db:
            assert db.query(DeviceRow).count() == 1


def test_expired_or_used_code_never_pairs(data_dir, monkeypatch):
    from app.api.play import service_for
    from app.play import principal

    with LoopbackClient(create_app(data_dir)):
        pairing = service_for(data_dir).pairing
        code, _ = pairing.create_invite("p-1", "hero")
        assert pairing.pair(code, "a") is not None
        assert pairing.pair(code, "b") is None
        monkeypatch.setattr(principal, "PAIR_TTL", -1)
        code2, _ = pairing.create_invite("p-1", "hero")
        assert pairing.pair(code2, "c") is None


# --- А-09: concurrent upload of the same map ------------------------------------------------

def _png_bytes(w=64, h=48):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (90, 30, 20)).save(buf, format="PNG")
    return buf.getvalue()


def test_concurrent_store_of_same_file(app, tmp_path):
    data = _png_bytes()
    sha = hashlib.sha256(data).hexdigest()
    adir = tmp_path / "assets-race"
    sm = app.state.service._sm
    n = 16
    barrier = threading.Barrier(n)
    ids, errors = [], []

    def worker():
        barrier.wait()
        try:
            ids.append(assets.store(sm, adir, "map.png", data).id)
        except Exception as e:
            errors.append(repr(e))

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and set(ids) == {sha}
    files = sorted(p.name for p in adir.iterdir())
    assert files == [f"{sha}.png"]  # one file, no temp leftovers
    assert hashlib.sha256((adir / files[0]).read_bytes()).hexdigest() == sha
    with sm() as db:
        assert db.query(AssetRow).filter(AssetRow.id == sha).count() == 1


def test_store_repairs_missing_file_for_existing_row(app, tmp_path):
    data = _png_bytes(10, 10)
    adir = tmp_path / "assets-repair"
    sm = app.state.service._sm
    row = assets.store(sm, adir, "a.png", data)
    (adir / row.rel_path).unlink()  # e.g. a crash after the metadata insert
    again = assets.store(sm, adir, "a.png", data)
    assert again.id == row.id and (adir / row.rel_path).read_bytes() == data
