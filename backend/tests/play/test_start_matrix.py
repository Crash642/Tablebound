"""Start matrix: every built-in campaign × every ready-made hero it lists starts through the real lobby (the same
calls a phone and the computer make) and opens a playable first scene. No template is silently dropped from the
offer, so the number of starts is the full list. The first edition of «Ведьмы» leaves the launch list as soon as its
successor is published (0.3.2): only its saves go on, so it is checked for exactly that."""

from __future__ import annotations

import json

import pytest

from app.game.builtin_campaigns import builtin_ids, load_builtin

from .conftest import P

SUPERSEDED = "witches"
CAMPAIGNS = [c for c in builtin_ids() if c != SUPERSEDED]


def _listed(cid: str) -> list[str]:
    return json.loads((load_builtin(cid).path / "campaign.json").read_text(encoding="utf-8"))["party"]["hero_templates"]


def test_a_superseded_edition_is_kept_but_not_offered(env):
    assert SUPERSEDED not in {c["campaign_id"] for c in env.pc.get("/api/v2/catalog").json()}
    assert env.svc.plays.create(SUPERSEDED, 1, "solo")["campaign_version"] == 1


@pytest.mark.parametrize("cid", CAMPAIGNS)
def test_every_listed_hero_starts_every_campaign(env, cid):
    listed = _listed(cid)
    version = next(c["version"] for c in env.pc.get("/api/v2/catalog").json() if c["campaign_id"] == cid)
    first = env.pc.post(f"{P}/lobbies", json={"campaign_id": cid, "version": version, "mode": "solo"})
    assert first.status_code == 201, first.text
    offered = [t["id"] for t in env.pc.get(f"{P}/{first.json()['playthrough_id']}/lobby").json()["templates"]]
    assert sorted(offered) == sorted(listed) and len(listed) >= 10, set(listed) ^ set(offered)
    for tid in listed:
        r = env.pc.post(f"{P}/lobbies", json={"campaign_id": cid, "version": version, "mode": "solo"})
        assert r.status_code == 201, r.text
        pid = r.json()["playthrough_id"]
        assert env.pc.post(f"{P}/{pid}/seats/h1/claim").status_code == 200, tid
        h = env.pc.put(f"{P}/{pid}/seats/h1/hero", json={"template_id": tid, "name": "Герой"})
        assert h.status_code == 200, (tid, h.text)
        assert env.pc.post(f"{P}/{pid}/seats/h1/ready", json={"ready": True}).status_code == 200, tid
        env.start(pid)
        view = env.pc.get(f"{P}/{pid}/view")
        assert view.status_code == 200, (tid, view.text)
        heroes = view.json()["view"]["heroes"]
        assert len(heroes) == 1 and heroes[0]["hp"] > 0, (tid, heroes)
