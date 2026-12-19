"""Story points of a library map (D4 v3 «точка рассказа») and the Workshop catalogue cards.

A reusable map may carry optional story points (own name, text, area, 1/N/all, voice). They are stored with the
map version; a map without them serializes exactly as before the field existed (old saves, stored versions and
published hashes stay the same). The catalogue lists give the tile fields (description, counts, cover)."""

import json

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api.v2 import build_router
from app.game.world import MapDef
from app.store.playthroughs import Playthroughs

from .helpers import fake_init, fake_reducer


class P:
    def __init__(self, role):
        self.role, self.device_id = role, None


@pytest.fixture
def c(published):
    a = FastAPI()
    a.include_router(build_router(published, lambda request: P("gm"), playthroughs=Playthroughs(
        published, reducer=fake_reducer, initializer=fake_init, viewer=lambda s, v, aud: s)))
    return TestClient(a)


def a_map(**extra) -> dict:
    return {"id": "map.glade", "name": "Поляна", "description": "Тихая поляна", "grid": {"cols": 6, "rows": 4, "cell_px": 64},
            "blocked": ["......", "..#...", "......", "......"],
            "points": [{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}}], **extra}


POINT = {"id": "pt1", "name": "Старый дуб", "text": "Под дубом кто-то оставил ленту.",
         "area": [{"x": 3, "y": 2, "w": 1, "h": 1}], "who": "n", "n": 2, "repeat": False}


def test_a_map_without_story_points_serializes_as_before():
    d = json.loads(MapDef.model_validate(a_map()).model_dump_json())
    assert "story_points" not in d
    assert "story_points" not in MapDef.model_validate(a_map()).model_dump(mode="json")


def test_story_points_are_stored_with_the_map_and_listed(c):
    r = c.post("/api/v2/maps", json={"map": a_map(story_points=[POINT])})
    assert r.status_code == 201, r.text
    got = c.get("/api/v2/maps/map.glade").json()["map"]
    assert got["story_points"][0]["name"] == "Старый дуб" and got["story_points"][0]["who"] == "n"
    card = next(m for m in c.get("/api/v2/maps").json() if m["id"] == "map.glade")
    assert card["story_points"] == 1 and card["description"] == "Тихая поляна"
    assert card["free_cells"] == 23 and card["objects"] == 0


@pytest.mark.parametrize("bad", [
    {**POINT, "area": [{"x": 5, "y": 3, "w": 2, "h": 1}]},     # outside the grid
    {**POINT, "id": "Bad Id"},
])
def test_invalid_story_points_are_refused(c, bad):
    assert c.post("/api/v2/maps", json={"map": a_map(story_points=[bad])}).status_code == 422


def test_duplicate_story_point_ids_are_refused(c):
    assert c.post("/api/v2/maps", json={"map": a_map(story_points=[POINT, POINT])}).status_code == 422


def test_campaign_list_carries_the_catalogue_card(c):
    assert c.post("/api/v2/maps", json={"map": a_map(image=None)}).status_code == 201
    camp = {"id": "campaign.glade", "name": "Поляна теней", "description": "Описание", "premise": "Завязка",
            "duration": "medium", "party": {"min_heroes": 1, "max_heroes": 3}, "tags": ["лес"],
            "scenes": [{"id": "s1", "map_id": "map.glade", "map_version": 1, "name": "Поляна"}]}
    assert c.post("/api/v2/campaigns", json={"campaign": camp}).status_code == 201
    card = next(x for x in c.get("/api/v2/campaigns").json() if x["id"] == "campaign.glade")
    assert card["scenes"] == 1 and card["players"] == {"min": 1, "max": 3}
    assert card["duration"] == "medium" and card["description"] == "Описание" and card["tags"] == ["лес"]
    assert "cover" in card
