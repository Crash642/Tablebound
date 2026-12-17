"""D20/A5 (software part): two phone clients join a v2 playthrough through the REAL LAN listener socket
(bound to 127.0.0.1 so the test needs no network): LAN switched on from the app, invitation with the real
address and QR, pairing, seats, start, own view only, no command for another hero, LAN off cuts the phones,
LAN on again: the same token reconnects to the same hero. Physical phones are a separate hardware check."""

import socket
import uuid

import httpx
import pytest

from app.api.play import service_for
from app.main import create_app
from tests.play.conftest import LoopbackClient, P, factory, publish


def test_two_phones_over_the_real_lan_listener(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(tmp_path / "data", lan_host="127.0.0.1", lan_port=port)
    with LoopbackClient(app) as pc:
        publish(service_for(tmp_path / "data"))
        pid = pc.post(f"{P}/lobbies", json={"campaign_id": "camp.test", "version": 1, "mode": "no_gm"}).json()["playthrough_id"]
        cur = pc.get(f"{P}/{pid}/lobby").json()["settings"]
        assert pc.put(f"{P}/{pid}/lobby/settings", json=cur | {"hero_count": 2}).status_code == 200
        off = pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()
        assert off["lan_enabled"] is False and off["urls"] == [] and off["qr_svg"] is None
        assert pc.post("/api/lan", json={"enabled": True}).json()["enabled"] is True
        lan = f"http://127.0.0.1:{port}"
        tokens = []
        with httpx.Client(base_url=lan, timeout=10) as phone:
            for i, cls in enumerate(("cls.fighter", "cls.rogue")):
                inv = pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()
                assert inv["lan_enabled"] and inv["urls"][0].startswith(f"{lan}/play/join#pair=")
                assert inv["qr_svg"].startswith("<svg")
                tok = phone.post(f"{P}/pair", json={"code": inv["code"], "name": f"Телефон {i}"}).json()["token"]
                # a pairing code is single-use
                assert phone.post(f"{P}/pair", json={"code": inv["code"], "name": "Чужой"}).status_code in (400, 403, 404, 409, 410)
                h = {"Authorization": f"Bearer {tok}"}
                seat = f"h{i + 1}"
                assert phone.post(f"{P}/{pid}/seats/{seat}/claim", headers=h).status_code == 200
                assert phone.put(f"{P}/{pid}/seats/{seat}/hero", headers=h, json={
                    "class_id": cls, "name": seat.upper(), "description": "", "base_stats": dict(factory.STATS_OK)}).status_code == 200
                assert phone.post(f"{P}/{pid}/seats/{seat}/ready", headers=h, json={"ready": True}).status_code == 200
                tokens.append(h)
            # the LAN listener is never the GM: no lobby start, no workshop
            assert phone.post(f"{P}/{pid}/start", headers=tokens[0]).status_code in (401, 403)
            assert pc.post(f"{P}/{pid}/start").status_code == 200
            v1 = phone.get(f"{P}/{pid}/view", headers=tokens[0]).json()
            v2 = phone.get(f"{P}/{pid}/view", headers=tokens[1]).json()
            assert v1["view"]["viewer"] == "h1" and v2["view"]["viewer"] == "h2"
            assert "state" not in v1["view"] and "rng_seed" not in str(v1)
            rev = v1["revision"]
            r = phone.post(f"{P}/{pid}/commands", headers=tokens[1], json={
                "command_id": uuid.uuid4().hex, "type": "move", "expected_revision": rev, "payload": {"hero": "h1", "x": 2, "y": 2}})
            assert r.status_code == 403
            r = phone.post(f"{P}/{pid}/commands", headers=tokens[0], json={
                "command_id": uuid.uuid4().hex, "type": "move", "expected_revision": rev, "payload": {"hero": "h1", "x": 2, "y": 2}})
            assert r.status_code == 200 and r.json()["status"] == "committed", r.text
        # LAN off: the phones are cut off for real
        assert pc.post("/api/lan", json={"enabled": False}).json()["enabled"] is False
        with pytest.raises(httpx.TransportError):
            httpx.get(f"{lan}/api/health", timeout=2)
        # LAN on again: the same token is the same hero (pairing survives, seat kept)
        assert pc.post("/api/lan", json={"enabled": True}).json()["enabled"] is True
        with httpx.Client(base_url=lan, timeout=10) as again:
            assert again.get(f"{P}/{pid}/view", headers=tokens[0]).json()["view"]["viewer"] == "h1"
        pc.post("/api/lan", json={"enabled": False})
