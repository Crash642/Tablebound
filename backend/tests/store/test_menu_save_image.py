"""D0 book menu: the last save's picture is a real illustration the players have already seen.

The left page shows the picture of the scene the party stands in (only once that scene was entered), otherwise the
cover of the campaign's first scene, otherwise nothing (the menu draws its own fallback). Older saves written before
the field existed get it computed from their stored state and pinned version.
"""
import json
import uuid

import pytest

from app.store.db import PlaythroughSaveRow
from app.store.playthroughs import Actor, PlayCommand, Playthroughs, save_summary, scene_image

from .helpers import fake_init, fake_reducer


def _version(**images):
    maps = {f"m.{k}@1": {"id": f"m.{k}", "image": v} for k, v in images.items()}
    scenes = [{"id": k, "name": f"Сцена {k}", "map_id": f"m.{k}", "map_version": 1} for k in images]
    return {"campaign": {"name": "Поход", "scenes": scenes}, "maps": maps, "defs": {}}


def test_current_entered_scene_gives_its_picture():
    v = _version(a="img.a", b="img.b")
    state = {"scene": "b", "scenes": {"a": {"entered": True}, "b": {"entered": True}}, "heroes": []}
    assert scene_image(state, v) == "img.b"
    assert save_summary(state, v)["image"] == "img.b"


def test_an_unentered_scene_never_leaks_its_picture():
    v = _version(a="img.a", b="img.b")
    state = {"scene": "b", "scenes": {"a": {"entered": True}}, "heroes": []}
    assert scene_image(state, v) == "img.a"          # the campaign cover (first scene), not the unseen scene


def test_no_pictures_means_none():
    assert scene_image({"scene": "a", "scenes": {"a": {"entered": True}}}, _version(a=None)) is None
    assert scene_image({}, None) is None


@pytest.fixture
def plays(published):
    return Playthroughs(published, reducer=fake_reducer, initializer=fake_init)


def test_list_saves_fills_image_for_a_summary_written_before_the_field(plays, published):
    pid = plays.create("camp.one", 1, "gm")["id"]
    plays.apply(pid, PlayCommand(command_id=uuid.uuid4().hex, type="inc", expected_revision=0, payload={"by": 1}),
                Actor("gm"))
    plays.save_and_finish(pid)
    with published.sm() as db:                      # an older save: its summary has no "image" key
        row = db.get(PlaythroughSaveRow, pid)
        summary = json.loads(row.summary_json)
        summary.pop("image", None)
        row.summary_json = json.dumps(summary, ensure_ascii=False)
        db.commit()
        state, cid, ver = json.loads(row.state_json), row.campaign_id, row.campaign_version
    with published.sm() as db:
        version = plays._version(db, cid, ver)
    listed = next(s for s in plays.list_saves() if s["playthrough_id"] == pid)
    assert "image" in listed and listed["image"] == scene_image(state, version)
