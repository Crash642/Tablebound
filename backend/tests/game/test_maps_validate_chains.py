"""Validator/engine alignment (batch 3): state chains, routes, defeat sources, hidden decor, blind fill issues."""

from __future__ import annotations

import pytest

from app.game.catalog import (
    Catalog,
    CheckSpec,
    Condition,
    EncounterDef,
    EncounterMember,
    GroupDef,
    Interaction,
    Objective,
    QuestDef,
    WorldObjectDef,
)
from app.game.fill import fill_campaign
from app.game.publish import PublishRefused, publish_campaign
from app.game.validate import has_errors, validate_campaign
from app.game.world import Trigger

from .maps_factory import campaign, cat, codes, maps_of, pl, scene, terminal_room, tr, two_rooms

FORCE = Interaction(action="force", from_states=["locked", "closed"], to_state="broken",
                    check=CheckSpec(stat="strength", difficulty="hard"))


def _chain_door(did: str, *, force: bool, group: str = "open.red") -> WorldObjectDef:
    its = [Interaction(action="unlock", from_states=["locked"], to_state="closed", open_group=group),
           Interaction(action="open", from_states=["closed"], to_state="open"),
           Interaction(action="close", from_states=["open"], to_state="closed")]
    if force:
        its.append(FORCE)
    return WorldObjectDef(id=did, name=f"Chain door {did}", kind="world_object", subtype="door",
                          states=["locked", "closed", "open", "broken"], initial_state="locked",
                          blocks_movement={"locked": True, "closed": True}, interactions=its)


def _catalog(*extra) -> Catalog:
    defs = dict(cat().defs)
    for d in extra:
        defs[d.id] = d
    return Catalog(defs=defs)


def _hall(door_ref: str, key_cell=None, *, extra=(), triggers=(), quests=()):
    m, k = two_rooms()
    v = terminal_room()
    ps = [pl("door1", door_ref, k["d"])] + ([pl("key1", "key.red", k[key_cell])] if key_cell else []) + list(extra)
    c = campaign([scene("hall", m, ps, triggers=list(triggers)), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False)], quests=list(quests))
    return c, maps_of(m, v), k


def test_unlock_then_open_chain_is_proved_by_the_key():
    catalog = _catalog(_chain_door("door.chain", force=False))
    c, maps, _ = _hall("door.chain", "k")
    iss = validate_campaign(c, maps, catalog)
    assert not has_errors(iss), [i for i in iss if i.level == "error"]
    route = [i for i in iss if i.code == "door_route"]
    assert route and "a key" in route[0].message and route[0].ref == "door1"
    c, maps, _ = _hall("door.chain", "q")
    assert "key_behind_own_door" in codes(validate_campaign(c, maps, catalog), "error")


def test_force_is_a_valid_alternative_and_the_route_is_reported():
    catalog = _catalog(_chain_door("door.chainf", force=True))
    c, maps, _ = _hall("door.chainf")                     # no key at all
    iss = validate_campaign(c, maps, catalog)
    route = next(i for i in iss if i.code == "door_route")
    assert "a check only" in route.message                 # proved by force; the key route was not
    # audit-2 P4: the only way to the ending is a one-try risky check -> a failed party is stuck: refused
    assert "ending_needs_check" in codes(iss, "error")
    c, maps, _ = _hall("door.chainf", "k")
    route = next(i for i in validate_campaign(c, maps, catalog) if i.code == "door_route")
    assert route.message.endswith("via a key")              # key routes are tried before checks


def test_reservation_places_the_key_even_when_force_could_open_the_door():
    catalog = _catalog(_chain_door("door.chainf", force=True))
    c, maps, k = _hall("door.chainf")
    res = fill_campaign(c, maps, catalog, seed=2)
    keys = [p for p in res.campaign.scenes[0].placements if p.ref == "key.red"]
    assert len(keys) == 1 and keys[0].cell.x < k["d"][0]
    route = next(i for i in validate_campaign(res.campaign, maps, catalog) if i.code == "door_route")
    assert "a key" in route.message


def test_unplaceable_key_with_a_force_route_is_a_fill_warning_and_a_publication_error():
    lever_group = GroupDef(id="open.lever", name="Lever opens", kind="group", purpose="open", members=["lever.gate"])
    catalog = _catalog(lever_group, _chain_door("door.odd", force=True, group="open.lever"))
    c, maps, _ = _hall("door.odd")
    res = fill_campaign(c, maps, catalog, seed=0)
    assert not has_errors(res.issues), res.issues
    assert "key_not_reserved" in codes(res.issues, "warning")
    # the filled draft is not blocked by the fill step; publication refuses it (audit-2 P4): force is the only way
    assert codes(validate_campaign(res.campaign, maps, catalog), "error") == {"ending_needs_check"}
    # without the force route the same door is a real error
    catalog2 = _catalog(lever_group, _chain_door("door.odd", force=False, group="open.lever"))
    res2 = fill_campaign(c, maps, catalog2, seed=0)
    assert has_errors(res2.issues)


def test_interaction_into_the_current_state_is_not_offered():
    # 'use' leads to the state the object is already in: the engine never offers it, so its gift never happens
    stub = WorldObjectDef(id="stone.stub", name="Stubborn stone", kind="world_object", subtype="mechanism",
                          states=["default", "moved"], initial_state="default",
                          interactions=[Interaction(action="use", to_state="default",
                                                    ops=[{"op": "give_item", "item": "key.red"}])])
    catalog = _catalog(stub)
    c, maps, _ = _hall("door.red", extra=[pl("stone", "stone.stub", (2, 2))])
    assert "no_terminal_reachable" in codes(validate_campaign(c, maps, catalog), "error")
    fixed = stub.model_copy(update={"interactions": [stub.interactions[0].model_copy(update={"to_state": "moved"})]})
    assert not has_errors(validate_campaign(c, maps, _catalog(fixed)))


def _defeat_quest(count: int) -> QuestDef:
    return QuestDef(id="quest.goblins", name="Rout the goblins", kind="quest", activation="initial", optional=False,
                    objective=Objective(type="defeat", target="goblin.scout", count=count))


ENC = EncounterDef(id="enc.goblin_pack", name="Goblin pack", kind="encounter",
                   members=[EncounterMember(ref="goblin.scout", count=3)])


def test_defeat_counts_encounter_members_and_spawned_encounters():
    catalog = _catalog(ENC, _defeat_quest(3))
    q = [{"quest": "quest.goblins"}]
    c, maps, _ = _hall("door.red", "k", extra=[pl("pack", "enc.goblin_pack", (2, 3))], quests=q)
    iss = validate_campaign(c, maps, catalog)
    assert "quest_reachable" in codes(iss, "ok"), [i for i in iss if "quest" in i.code]
    spawn = Trigger(id="ambush", source="scene_enter", ops=[{"op": "spawn_encounter", "encounter": "enc.goblin_pack"}])
    c, maps, _ = _hall("door.red", "k", triggers=[spawn], quests=q)
    assert "quest_reachable" in codes(validate_campaign(c, maps, catalog), "ok")
    # one goblin placement cannot satisfy "defeat 3"
    c, maps, _ = _hall("door.red", "k", extra=[pl("gob", "goblin.scout", (2, 3))], quests=q)
    assert "quest_unreachable" in codes(validate_campaign(c, maps, catalog), "error")


def test_hidden_trap_that_blocks_nothing_does_not_degrade_the_analysis():
    trap = WorldObjectDef(id="trap.spikes", name="Spike trap", kind="world_object", subtype="trap",
                          trap=[{"op": "damage", "amount": 1, "target": "self"}],
                          interactions=[Interaction(action="disarm", check=CheckSpec(stat="dexterity", difficulty="normal"))])
    catalog = _catalog(trap)
    c, maps, _ = _hall("door.red", "k", extra=[pl("spikes", "trap.spikes", (2, 2), hidden=True)])
    iss = validate_campaign(c, maps, catalog)
    assert {"no_soft_lock", "dependency_search", "terminal_reachable"} <= codes(iss, "ok")
    assert "analysis_limit" not in codes(iss)
    # a hidden KEY still matters: nothing reveals it, so it is never obtainable -> the mandatory door is an ERROR
    # (spec-validate#4; reveal sources are covered by test_validate_hidden_key.py), never a false OK
    c, maps, k = _hall("door.red", extra=[pl("key1", "key.red", k_cell := (2, 1), hidden=True)])
    iss = validate_campaign(c, maps, catalog)
    assert {"key_hidden", "no_terminal_reachable"} <= codes(iss, "error") and "terminal_reachable" not in codes(iss, "ok")
    assert k_cell


def test_blind_publication_anonymises_fill_issues():
    m, k = two_rooms()
    c = campaign([scene("hall", m, [pl("odd_chest", "chest.empty_pool", k["k"])])], kind="free_table")
    with pytest.raises(PublishRefused) as e:
        publish_campaign(c, maps_of(m), cat(), blind=True)
    pool = [i for i in e.value.issues if i.code == "empty_pool"]
    assert pool
    for i in e.value.issues:
        assert "odd_chest" not in i.message and "scifi" not in i.message and i.ref is None
        assert i.scene in (None, "scene-1")
