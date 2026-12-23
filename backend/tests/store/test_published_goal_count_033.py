"""0.3.3 A14 — «visit it twice» can never be finished and a draft with it is refused now. A version published before that keeps
opening, starting and going on by its own rules; the draft says what to change and is published after the change."""

from __future__ import annotations

import shutil

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v2 import build_router
from app.game import publish
from app.store.db import open_store
from app.store.playthroughs import Playthroughs


class Master:
    role, device_id = "gm", None


def test_an_old_version_plays_on_and_its_draft_is_put_right(installed, tmp_path, monkeypatch):
    shutil.copytree(installed, tmp_path / "data")
    store = open_store(tmp_path / "data")
    app = FastAPI()
    app.include_router(build_router(store, lambda request: Master(), playthroughs=Playthroughs(store)))
    c = TestClient(app)

    def post(url, body=None, status=201):
        r = c.post(f"/api/v2/{url}", json=body or {})
        assert r.status_code == status, r.text
        return r.json()
    goal = {"id": "quest.old_well", "kind": "quest", "name": "Дважды к колодцу", "activation": "initial", "optional": False,
            "objective": {"type": "visit", "count": 2}}
    post("library/definitions", {"definition": goal})
    post("maps", {"map": {"id": "map.old_yard", "name": "Старый двор", "grid": {"cols": 5, "rows": 3, "cell_px": 64}, "blocked": ["....."] * 3,
                          "points": [{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}}, {"id": "out", "kind": "exit", "cell": {"x": 4, "y": 2}}]}})
    scenes = [{"id": "s1", "map_id": "map.old_yard", "map_version": 1, "name": "Двор", "role": "start"},
              {"id": "s2", "map_id": "map.old_yard", "map_version": 1, "name": "Рассвет", "role": "terminal", "outcome": "victory"}]
    post("campaigns", {"campaign": {"id": "camp.old_well", "name": "Старый колодец", "premise": "Колодец.", "scenes": scenes,
                                    "start_scene": "s1", "start_point": "in", "quests": [{"quest": goal["id"], "scene": "s1"}],
                                    "transitions": [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]}})
    with monkeypatch.context() as m:                      # the check of an earlier version let it through
        m.setattr(publish, "validate_campaign", lambda *a, **k: [])
        assert post("campaigns/camp.old_well/publish")["version"] == 1
    store.close()

    store = open_store(tmp_path / "data")                 # the new program on the same folder
    app = FastAPI()
    app.include_router(build_router(store, lambda request: Master(), playthroughs=Playthroughs(store)))
    c = TestClient(app)
    p = post("playthroughs", {"campaign_id": "camp.old_well", "version": 1, "mode": "solo", "setup": {}})
    out = post(f"playthroughs/{p['id']}/commands", {"command_id": "old-well-start", "type": "start", "expected_revision": 0, "payload": {
        "heroes": [{"id": "h1", "name": "Анна", "template_id": "hero_template.guardian.bulwark"}]}}, 200)
    assert out["status"] == "committed", out

    report = post("campaigns/camp.old_well/validate", status=200)
    assert [(i["code"], i["ref"]) for i in report["issues"] if i["level"] == "error"] == [("quest_count_too_high", goal["id"])]
    r = c.post("/api/v2/campaigns/camp.old_well/publish", json={})
    assert r.status_code == 422 and "quest_count_too_high" in r.text
    d = c.get(f"/api/v2/library/definitions/{goal['id']}").json()
    r = c.put(f"/api/v2/library/definitions/{goal['id']}", json={"definition": {**goal, "objective": {"type": "visit", "count": 1}},
                                                     "expected_version": d.get("version", 1)})
    assert r.status_code == 200, r.text
    assert post("campaigns/camp.old_well/publish")["version"] == 2
    store.close()
