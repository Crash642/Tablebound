"""spec-validate#4: a hidden key in a mandatory chain (audit probe ``probe_hidden_softlock``, rewritten).

Engine rule: a hidden placement cannot be taken or used until a ``reveal_area`` op covers its cell (it acts on the
current scene's map) or a hero bumps into it while it blocks movement. The validator models this instead of
treating every hidden placement as undecided:

* nothing can reveal it -> it is proven never obtainable (a mandatory chain through it is an ERROR naming the
  scene and the door/transition; the placement itself gets a warning);
* only this scene's triggers / interactions / dialogues reveal it -> the search follows the reveal exactly;
* a random event, an item, an ability or a quest reward may reveal it -> undecided, and a dead end that exists only
  in the optimistic run is reported as a WARNING instead of being dropped silently.
"""

from __future__ import annotations

import pytest

from app.game.catalog import Catalog, Condition, EventDef, GroupDef
from app.game.publish import PublishRefused, publish_campaign
from app.game.validate import validate_campaign
from app.game.world import Trigger

from .maps_factory import TWO_ROOMS, ascii_map, campaign, cat, codes, maps_of, pl, region, scene, terminal_room, tr

KEY_CELL = (3, 1)        # 'k' of TWO_ROOMS (west room, before the doorway 'd')
DOOR_CELL = (4, 2)


def _rooms(*, nook: bool = True):
    regions = [region("nook", 3, 1, 1, 1, purpose="area")] if nook else []
    return ascii_map("m.rooms", TWO_ROOMS, regions=regions)[0]


def _reveal(tid: str = "glint", area: str = "nook", source: str = "scene_enter") -> Trigger:
    return Trigger(id=tid, source=source, ops=[{"op": "reveal_area", "area": area}])


def _catalog(*extra) -> Catalog:
    defs = dict(cat().defs)
    for d in extra:
        defs[d.id] = d
    return Catalog(defs=defs)


def _probe(hidden: bool, *, triggers=(), pit_triggers=(), catalog: Catalog | None = None, scene_pool=None):
    """The audit probe: hall -> vault (ending, one-way); hall -> pit (dead end, one-way) needs the red key."""
    m = _rooms()
    v = terminal_room()
    pit, _ = ascii_map("m.pit", ["#####", "#E..#", "#####"])
    hall = scene("hall", m, [pl("key1", "key.red", KEY_CELL, hidden=hidden)], triggers=list(triggers),
                 **({"event_pool": scene_pool} if scene_pool else {}))
    c = campaign([hall, scene("vault", v, role="terminal", outcome="victory"), scene("pit", pit, triggers=list(pit_triggers))],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False),
                  tr("t2", "hall", "entry", "pit", "entry", two_way=False, condition=Condition(has_item="key.red"))])
    return c, maps_of(m, v, pit), catalog or cat()


def _errors(issues) -> list[tuple[str, str | None, str | None]]:
    return sorted((i.code, i.scene, i.ref) for i in issues if i.level == "error")


def test_probe_visible_key_soft_lock_is_refused():
    c, maps, catalog = _probe(False)
    iss = validate_campaign(c, maps, catalog)
    assert "soft_lock" in codes(iss, "error")
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps, catalog)


def test_probe_hidden_key_revealed_by_a_scene_trigger_is_a_proven_soft_lock():
    # before the fix the hidden key was "undecided": the pessimistic run saw no dead end, the optimistic dead end was
    # dropped, and the campaign was published although the trigger reveals the key and the pit traps the party
    c, maps, catalog = _probe(True, triggers=[_reveal()])
    iss = validate_campaign(c, maps, catalog)
    assert "soft_lock" in codes(iss, "error"), [(i.level, i.code, i.message) for i in iss]
    assert "analysis_limit" not in codes(iss)
    with pytest.raises(PublishRefused) as e:
        publish_campaign(c, maps, catalog)
    assert "soft_lock" in {i.code for i in e.value.issues if i.level == "error"}


def test_probe_hidden_key_nothing_reveals_is_never_obtainable_and_named():
    # nothing reveals the key: the engine never lets anyone take it, so the pit is unreachable and the campaign is
    # completable — but the author is told that this key is dead content (scene + placement)
    c, maps, catalog = _probe(True)
    iss = validate_campaign(c, maps, catalog)
    assert not _errors(iss)
    assert {"no_soft_lock", "dependency_search", "terminal_reachable"} <= codes(iss, "ok")
    warn = [i for i in iss if i.code == "hidden_never_revealed"]
    assert [(w.level, w.scene, w.ref) for w in warn] == [("warning", "hall", "key1")]
    publish_campaign(c, maps, catalog)


def test_probe_hidden_key_revealed_by_a_random_event_is_a_warning_not_silence():
    ev = EventDef(id="event.glint", name="A glint in the dust", kind="event", category="neutral", impact=0.5,
                  ops=[{"op": "reveal_area", "area": "nook"}])
    catalog = _catalog(ev)
    from app.game.world import EventPool
    c, maps, _ = _probe(True, catalog=catalog, scene_pool=EventPool(id="dust", events=["event.glint"]))
    iss = validate_campaign(c, maps, catalog)
    soft = [i for i in iss if i.code == "soft_lock"]
    assert [s.level for s in soft] == ["warning"] and "hidden placement" in soft[0].message
    assert not _errors(iss)


def test_probe_reveal_in_an_unreachable_scene_does_not_count():
    # the reveal trigger stands in the pit, i.e. behind the transition that needs the key: never fires first
    c, maps, catalog = _probe(True, pit_triggers=[_reveal("far")])
    iss = validate_campaign(c, maps, catalog)
    assert not _errors(iss) and "hidden_never_revealed" in codes(iss, "warning")


# ---------------------------------------------------------------- the key of a mandatory door / transition

def _door_chain(*, hidden: bool, triggers=(), key_cell=KEY_CELL, extra=()):
    m = _rooms()
    v = terminal_room()
    ps = [pl("door1", "door.red", DOOR_CELL), pl("key1", "key.red", key_cell, hidden=hidden), *extra]
    c = campaign([scene("hall", m, ps, triggers=list(triggers)), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    return c, maps_of(m, v)


def test_hidden_only_key_of_the_mandatory_door_refuses_publication_and_names_door_and_key():
    c, maps = _door_chain(hidden=True)
    iss = validate_campaign(c, maps, cat())
    errs = _errors(iss)
    assert ("key_hidden", "hall", "door1") in errs and ("no_terminal_reachable", "hall", None) in errs, errs
    msg = next(i.message for i in iss if i.code == "key_hidden")
    assert "key1" in msg and "hall" in msg
    assert ("hidden_never_revealed", "hall", "key1") in {(i.code, i.scene, i.ref) for i in iss if i.level == "warning"}
    with pytest.raises(PublishRefused) as e:
        publish_campaign(c, maps, cat())
    assert "key_hidden" in {i.code for i in e.value.issues if i.level == "error"}


def test_hidden_key_revealed_on_entering_the_scene_is_proven_fine():
    c, maps = _door_chain(hidden=True, triggers=[_reveal()])
    iss = validate_campaign(c, maps, cat())
    assert not _errors(iss)
    assert {"terminal_reachable", "dependency_search"} <= codes(iss, "ok")
    assert "hidden_never_revealed" not in codes(iss)
    publish_campaign(c, maps, cat())


def test_hidden_key_revealed_only_behind_its_own_door_is_refused():
    # the reveal area trigger lies in the east room, behind the door the key opens
    behind = Trigger(id="east", source="area", area=[{"x": 6, "y": 2, "w": 1, "h": 1}],
                     ops=[{"op": "reveal_area", "area": "nook"}])
    c, maps = _door_chain(hidden=True, triggers=[behind])
    iss = validate_campaign(c, maps, cat())
    errs = _errors(iss)
    assert ("no_terminal_reachable", "hall", None) in errs and any(e[0].startswith("key_") and e[2] == "door1" for e in errs), errs
    assert "hidden_never_revealed" not in codes(iss)       # something does reveal it, just never in time


def test_hidden_key_of_a_mandatory_conditional_transition_is_named():
    m = _rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("key1", "key.red", KEY_CELL, hidden=True)]),
                  scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False, condition=Condition(has_item="key.red"))])
    iss = validate_campaign(c, maps_of(m, v), cat())
    errs = _errors(iss)
    assert ("key_hidden", "hall", "t1") in errs and ("no_terminal_reachable", "hall", None) in errs, errs
    with pytest.raises(PublishRefused):
        publish_campaign(c, maps_of(m, v), cat())


def test_hidden_closed_door_is_found_by_bumping_into_it():
    # a hidden door that blocks the way is revealed when a hero walks into it (engine._reveal_blocker)
    c, maps = _door_chain(hidden=False, extra=())
    c = c.model_copy(update={"scenes": [c.scenes[0].model_copy(update={"placements": [
        p.model_copy(update={"hidden": p.id == "door1"}) for p in c.scenes[0].placements]}), c.scenes[1]]})
    iss = validate_campaign(c, maps, cat())
    assert not _errors(iss) and "terminal_reachable" in codes(iss, "ok")
    assert "analysis_limit" not in codes(iss)


def test_group_key_hidden_with_a_visible_alternative_is_fine():
    alt = GroupDef(id="open.red", name="Opens red", kind="group", purpose="open", members=["key.red", "key.blue"])
    catalog = _catalog(alt)
    c, maps = _door_chain(hidden=True, extra=[pl("key2", "key.blue", (1, 2))])
    iss = validate_campaign(c, maps, catalog)
    assert not _errors(iss) and "terminal_reachable" in codes(iss, "ok")
    assert ("hidden_never_revealed", "hall", "key1") in {(i.code, i.scene, i.ref) for i in iss}
