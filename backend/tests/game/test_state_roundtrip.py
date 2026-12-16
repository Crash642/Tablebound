"""State persistence shape (JSON round-trip mid-check) and no-grid scenes."""

import json

from app.game.state import Playthrough

from .factory import hero, make_version, ok, rejected, start_game

DOOR = [{"id": "door", "ref": "obj.door", "cell": {"x": 2, "y": 2}},
        {"id": "g", "ref": "en.goblin", "cell": {"x": 8, "y": 4}, "hidden": True}]


def test_json_roundtrip_with_pending_check_and_resume():
    pt, ctx = start_game(make_version(DOOR), [hero("ann"), hero("bob")], dice_mode="physical")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "pick_lock"})
    raw = json.dumps(pt.model_dump(mode="json"))
    restored = Playthrough.model_validate(json.loads(raw))
    assert restored == pt and restored.format == 2
    a, _ = ok(pt, ctx, {"type": "roll", "hero": "ann", "check_id": pt.pending.id, "faces": [5, 5]})
    b, _ = ok(restored, ctx, {"type": "roll", "hero": "ann", "check_id": pt.pending.id, "faces": [5, 5]})
    assert a.model_dump() == b.model_dump()


def test_unknown_fields_and_wrong_format_rejected():
    pt, _ = start_game(make_version(DOOR), [hero("ann")])
    data = pt.model_dump(mode="json")
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Playthrough.model_validate({**data, "extra": 1})
    with pytest.raises(ValidationError):
        Playthrough.model_validate({**data, "format": 1})


NOGRID = {"id": "map.camp", "name": "Camp"}


def nogrid_version(placements):
    scenes = [{"id": "c", "map_id": "map.camp", "map_version": 1, "name": "Camp", "placements": placements}]
    return make_version(scenes=scenes, maps={"map.camp@1": NOGRID})


def test_no_grid_scene_has_no_coordinates_or_movement_but_plays():
    v = nogrid_version([{"id": "chest", "ref": "obj.chest", "contents": ["pot.heal"]},
                        {"id": "g", "ref": "en.statue"}])
    pt, ctx = start_game(v, [hero("ann")])
    ann = pt.characters["ann"]
    assert ann.pos.x is None and pt.scenes["c"].explored == [] and pt.combat
    rejected(pt, ctx, {"type": "move", "hero": "ann", "x": 0, "y": 0}, "no_grid")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"})
    pt, _ = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"})
    ctx.rng.push(6, 6)
    pt, _ = ok(pt, ctx, {"type": "attack", "hero": "ann", "target": "c.g"})
    assert pt.characters["c.g"].hp < pt.characters["c.g"].max_hp
