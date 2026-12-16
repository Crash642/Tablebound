"""Follow-up E1 / E-AI-05: AI-filled blind adventure (fake provider; a real-model run is in the
evidence folder). Public parameters in, campaign id out; the same compiler/validator; play without
the runtime; refusals and disabled AI leave nothing behind; the author view stays closed until the
explicit reveal; a failure after publication removes the draft and version (no ghost)."""

import json

import pytest
from sqlalchemy import func, select

from conftest import LoopbackClient, cmd
from app.content import ai
from app.storage.db import ScenarioDraftRow, ScenarioVersionRow, SessionRow
from test_followup_ai import FIX, cleaned_run8
from test_followup_blind import play, raw

REQ = {**FIX["run8"]["request"], "wish": "про старый погреб"}


@pytest.fixture
def c(night_app, monkeypatch):
    monkeypatch.delenv("TABLEBOUND_AI_URL", raising=False)
    monkeypatch.delenv("TABLEBOUND_AI_MODEL", raising=False)
    with LoopbackClient(night_app) as client:
        yield client


def counts(app):
    with app.state.library.sm() as db:
        return tuple(db.scalar(select(func.count()).select_from(t)) for t in (ScenarioDraftRow, ScenarioVersionRow, SessionRow))


def test_e_ai_05_blind_start_is_spoiler_free_and_plays_without_runtime(c, night_app):
    night_app.state.ai_provider = ai.FakeProvider([cleaned_run8()])
    r = c.post("/api/ai/blind", json={"doc": REQ})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"campaign_id", "draft_id", "public"}
    assert body["public"] == {"context": REQ["context"], "length": 4, "difficulty": "normal", "no_damage": False}
    plan = json.loads(cleaned_run8())
    for secret in (plan["title"], plan["steps"][1]["title"], plan["endings"]["good_title"], "m2", "n3"):
        assert secret not in r.text
    sid = body["campaign_id"]
    view = c.get(f"/api/sessions/{sid}/state").json()
    assert view["blind"] is True and list(view["scenes"]) == [view["published_scene_id"]]
    assert plan["endings"]["good_title"] not in json.dumps(view, ensure_ascii=False)
    assert c.get(f"/api/authoring/scenarios/{body['draft_id']}").status_code == 403
    listing = c.get("/api/authoring/scenarios").json()["drafts"]
    assert next(d for d in listing if d["id"] == body["draft_id"])["title"] == "Приключение-сюрприз"
    # a direct GM command cannot open the next map (T1 protection applies)
    hidden = [k for k in raw(night_app, sid).scenes if k != view["published_scene_id"]]
    if hidden:
        r2 = c.post(f"/api/sessions/{sid}/commands", json=cmd("scene.publish", {"scene_id": hidden[0]})).json()
        assert r2["error"]["code"] == "unknown_scene"
    # the runtime is gone: playing to the end does not need it
    night_app.state.ai_provider = None
    end = play(c, sid)
    assert end["status"] == "ended"
    # explicit author reveal opens the document
    rv = c.post(f"/api/authoring/scenarios/{body['draft_id']}/reveal", json={"confirm": True})
    assert rv.status_code == 200 and rv.json()["doc"]["title"] == plan["title"]


def test_e_ai_05_refused_plan_leaves_nothing_and_quotes_nothing(c, night_app):
    before = counts(night_app)
    night_app.state.ai_provider = ai.FakeProvider([FIX["run8"]["raw"]] * 3)
    r = c.post("/api/ai/blind", json={"doc": REQ})
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "ai_refused" and "problems" not in body
    assert [a["stage"] for a in body["attempts"]] == ["rules"] * 3
    assert "demo.fantasy_village" not in r.text and "Староста" not in r.text
    assert counts(night_app) == before


def test_e_ai_05_disabled_ai_and_bad_request_leave_nothing(c, night_app):
    before = counts(night_app)
    r = c.post("/api/ai/blind", json={"doc": REQ})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ai_disabled"
    night_app.state.ai_provider = ai.FakeProvider([cleaned_run8()])
    r = c.post("/api/ai/blind", json={"doc": {**REQ, "context": "../etc"}})
    assert r.status_code == 422
    assert counts(night_app) == before


def test_e_ai_05_failure_after_publication_leaves_no_ghost(c, night_app, monkeypatch):
    before = counts(night_app)
    night_app.state.ai_provider = ai.FakeProvider([cleaned_run8()])
    from app.content import authoring
    real = authoring.publish_draft

    def publish_then_fail(lib, draft_id, *, blind_path=False):
        real(lib, draft_id, blind_path=blind_path)  # the version IS written ...
        raise RuntimeError("disk full (test)")      # ... then the campaign step fails

    monkeypatch.setattr(authoring, "publish_draft", publish_then_fail)
    r = c.post("/api/ai/blind", json={"doc": REQ})
    assert r.status_code == 500 and r.json()["error"]["code"] == "blind_publish_failed"
    assert "disk full" not in r.text
    assert counts(night_app) == before


def test_e_ai_05_lan_and_remote_cannot_start_it(night_app, lan_client_for):
    lan, headers = lan_client_for(night_app)
    assert lan.post("/api/ai/blind", json={"doc": REQ}, headers=headers).status_code in (401, 403)
