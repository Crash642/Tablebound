"""The finished check the product ships for its own campaigns (``app.game.proven``) says what the full check says."""

import json
from dataclasses import replace

import pytest

from app.game import proven, validate
from app.game.builtin_campaigns import CAMPAIGNS_DIR, builtin_ids, load_builtin, publish_builtin
from app.game.publish import story_hash

SHIPPED = builtin_ids(CAMPAIGNS_DIR)


@pytest.fixture(scope="module")
def held() -> dict:
    return json.loads(proven.FILE.read_text(encoding="utf-8"))


def test_the_proof_is_of_this_checker_and_of_every_shipped_campaign(held):
    assert held["checker"] == proven.checker_hash(), "the checker has changed: from backend/ run python -m app.game.proven"
    assert sorted(held["campaigns"]) == sorted(SHIPPED)
    assert not [i for c in held["campaigns"].values() for i in c["issues"] if i["level"] == "error"]


@pytest.mark.parametrize("cid", SHIPPED)
def test_the_full_check_says_the_same(cid, held):
    v = publish_builtin(load_builtin(cid, CAMPAIGNS_DIR), proven=False)
    assert held["campaigns"][cid] == {"content_hash": v.content_hash, "story": story_hash(json.loads(v.model_dump_json())), "issues": [i.model_dump(mode="json") for i in v.issues]}


def test_a_shipped_campaign_is_published_without_the_search_and_a_changed_one_with_it(monkeypatch):
    calls = []
    monkeypatch.setattr(validate, "_reachability", lambda *a, **k: calls.append(1))
    b = load_builtin(SHIPPED[-1], CAMPAIGNS_DIR)
    v = publish_builtin(b)
    assert not calls and v.issues
    publish_builtin(replace(b, campaign=b.campaign.model_copy(update={"name": b.campaign.name + " (другая)"})))
    assert calls == [1]


def test_a_changed_checker_takes_no_old_proof(monkeypatch):
    h = json.loads(proven.FILE.read_text(encoding="utf-8"))["campaigns"][SHIPPED[0]]["content_hash"]
    try:
        proven._held.cache_clear()
        assert proven.issues_of(h) is not None
        monkeypatch.setattr(proven, "checker_hash", lambda: "другой")
        proven._held.cache_clear()
        assert proven.issues_of(h) is None
    finally:
        proven._held.cache_clear()
