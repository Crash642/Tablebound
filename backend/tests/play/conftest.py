"""Fixtures of the play layer: a real app on a temporary data folder, a published hand-built campaign
(tests/game/factory.py), LAN clients and paired hero / gm_remote devices."""

from __future__ import annotations

import json
import shutil
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.play import service_for
from app.main import create_app
from app.services.lan import mark_lan
from app.store.campaigns import Campaigns

factory = pytest.importorskip("game.factory")

P = "/api/v2/play"
ROOM = [
    {"id": "chest", "ref": "obj.chest", "cell": {"x": 3, "y": 2}, "contents": ["pot.heal"]},
    {"id": "door", "ref": "obj.door", "cell": {"x": 6, "y": 2}},
    {"id": "secretlurker", "ref": "en.statue", "cell": {"x": 9, "y": 5}, "hidden": True},
]


class LoopbackClient(TestClient):
    """A browser on this computer (Host 127.0.0.1), also for WebSockets."""

    def __init__(self, app, **kw):
        super().__init__(app, base_url="http://127.0.0.1", **kw)

    def websocket_connect(self, url, *args, **kw):
        if url.startswith("/"):
            url = "ws://127.0.0.1" + url
        return super().websocket_connect(url, *args, **kw)


def publish(svc, placements=None, party=None, cid="camp.test", extra_defs=None):
    cv = json.loads(factory.make_version(placements if placements is not None else ROOM,
                                         party=party, extra_defs=extra_defs).model_dump_json())
    cv["campaign_id"] = cid
    with svc.store.sm() as db:
        Campaigns(svc.store).store_version(db, cv)
        db.commit()
    return cv


class Env:
    def __init__(self, app, pc: TestClient, lan: TestClient):
        self.app, self.pc, self.lan = app, pc, lan
        self.svc = None

    def cmd(self, client, pid, type_, rev=None, headers=None, command_id=None, **payload):
        if rev is None:
            rev = self.pc.get(f"{P}/{pid}/view").json()["revision"]
        return client.post(f"{P}/{pid}/commands", headers=headers or {}, json={
            "command_id": command_id or uuid.uuid4().hex, "type": type_, "expected_revision": rev,
            "payload": payload})

    def lobby(self, mode="no_gm", version=1, cid="camp.test", **settings):
        r = self.pc.post(f"{P}/lobbies", json={"campaign_id": cid, "version": version, "mode": mode})
        assert r.status_code == 201, r.text
        pid = r.json()["playthrough_id"]
        if settings:
            cur = r.json()["settings"] | settings
            s = self.pc.put(f"{P}/{pid}/lobby/settings", json=cur)
            assert s.status_code == 200, s.text
        return pid

    def device(self, pid, role="hero", name="Телефон"):
        r = self.pc.post(f"{P}/{pid}/invitations", json={"role": role})
        assert r.status_code == 200, r.text
        p = self.lan.post(f"{P}/pair", json={"code": r.json()["code"], "name": name})
        assert p.status_code == 200, p.text
        b = p.json()
        return {"Authorization": f"Bearer {b['token']}"}, b["device_id"], b["token"]

    def seat(self, pid, headers, seat, cls="cls.fighter", name=None, stats=None, client=None):
        c = client or self.lan
        r = c.post(f"{P}/{pid}/seats/{seat}/claim", headers=headers)
        assert r.status_code == 200, r.text
        r = c.put(f"{P}/{pid}/seats/{seat}/hero", headers=headers, json={
            "class_id": cls, "name": name or seat.upper(), "description": "Публичное описание",
            "base_stats": stats or dict(factory.STATS_OK)})
        assert r.status_code == 200, r.text
        r = c.post(f"{P}/{pid}/seats/{seat}/ready", headers=headers, json={"ready": True})
        assert r.status_code == 200, r.text

    def group(self, mode="no_gm", heroes=2, **settings):
        """Lobby with `heroes` phone heroes seated + ready (not started)."""
        pid = self.lobby(mode, hero_count=heroes, **settings)
        devs = []
        for i in range(heroes):
            h, d, t = self.device(pid)
            self.seat(pid, h, f"h{i + 1}", cls="cls.fighter" if i % 2 == 0 else "cls.rogue")
            devs.append((h, d, t))
        return pid, devs

    def start(self, pid):
        r = self.pc.post(f"{P}/{pid}/start")
        assert r.status_code == 200, r.text
        return r.json()

    def state(self, pid):
        info, st = self.svc.plays.load(pid)
        return st

    def write_state(self, pid, mutate):
        from app.store.db import PlaythroughRow
        with self.svc.store.lock, self.svc.store.sm() as db:
            r = db.get(PlaythroughRow, pid)
            st = json.loads(r.state_json)
            mutate(st)
            r.state_json = json.dumps(st)
            db.commit()


@pytest.fixture
def env(tmp_path, installed):
    shutil.copytree(installed, tmp_path / "data")
    app = create_app(tmp_path / "data")
    with LoopbackClient(app) as pc, TestClient(mark_lan(app)) as lan:
        e = Env(app, pc, lan)
        e.svc = service_for(tmp_path / "data")
        assert e.svc is not None
        publish(e.svc)
        yield e
