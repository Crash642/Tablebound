"""0.3.3 W15 — an enemy's ``loot_group`` and an encounter's ``reward_group`` give the heroes nothing, so the check must
not count them as a way to get a key."""

from __future__ import annotations

import pytest

from app.game.catalog import EncounterDef, EncounterMember, EnemyDef, GroupDef, WorldObjectDef
from app.game.validate import has_errors, validate_campaign

from .maps_factory import campaign, maps_of, pl, scene, terminal_room, tr, two_rooms
from .sandbox_033 import Game, hero, open_field, sandbox, stats
from .test_maps_validate_chains import _catalog, _chain_door

LOOT = GroupDef(id="group.boss.loot", kind="group", name="Добыча главаря", purpose="loot", members=["key.red"])
BOSS = EnemyDef(id="enemy.boss", kind="enemy", subtype="beast", role="minion", name="Главарь", loot_group=LOOT.id,
                behaviour={"profile": "aggressive", "weights": {"attack": 1, "advance": 1}},
                body={"stats": {"strength": 1}, "hp": 1, "attacks": [{"name": "Нож", "stat": "strength", "range": 1, "damage": 1}]})
MEETING = EncounterDef(id="enc.boss", kind="encounter", name="Засада главаря", reward_group=LOOT.id, min_cells=1,
                       members=[EncounterMember(ref="enemy.plain", count=1)])
BOX = WorldObjectDef(id="obj.box", kind="world_object", subtype="container", name="Сундук", states=["locked", "open"], initial_state="locked",
                     interactions=[{"action": "open", "from_states": ["locked"], "to_state": "open", "open_group": "open.red"}])
ALTAR = WorldObjectDef(id="obj.altar", kind="world_object", subtype="environment", name="Алтарь", interactions=[
    {"action": "use", "ops": [{"op": "remove_item", "item": "key.red", "count": 1}, {"op": "set_flag", "flag": "given"}]}])
PLAIN = BOSS.model_copy(update={"id": "enemy.plain", "name": "Подручный", "loot_group": None})


def _story(where: str) -> tuple:
    """A locked door between the entry and the exit; ``where`` its only key is."""
    m, k = two_rooms()
    v = terminal_room()
    ps = [pl("door1", "door.chain", k["d"]), pl("box", BOX.id, (2, 3), contents=["gem.ruby"]), pl("altar", ALTAR.id, (1, 3))]
    ps += {"map": [pl("key1", "key.red", k["k"])], "enemy": [pl("foe", BOSS.id, k["k"])], "encounter": [pl("foe", MEETING.id, k["k"])],
           "nowhere": []}[where]
    c = campaign([scene("hall", m, ps), scene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False)])
    return c, maps_of(m, v), _catalog(_chain_door("door.chain", force=False), LOOT, BOSS, PLAIN, MEETING, BOX, ALTAR)


def _said(where: str) -> set:
    return {(i.level, i.code, i.ref) for i in validate_campaign(*_story(where))}


def test_a_key_that_lies_on_the_map_is_a_way_through():
    assert not has_errors(validate_campaign(*_story("map")))
    assert not {c for _, c, _ in _said("map")} & {"container_never_opens", "remove_item_never_obtainable"}


@pytest.mark.parametrize("where", ["enemy", "encounter"])
def test_a_key_in_a_loot_or_reward_group_is_no_key(where):
    said = _said(where)
    assert ("error", "key_missing", "door1") in said
    assert ("warning", "container_never_opens", "box") in said          # the chest was called reachable before
    # an action that takes such a thing is told about, but an older story with it can still be published
    assert ("warning", "remove_item_never_obtainable", "obj.altar") in said
    assert ("error", "remove_item_never_obtainable", "obj.altar") in _said("nowhere")


def test_a_defeated_enemy_drops_nothing():
    """The ground for the rule above: the same enemy, beaten in a real game."""
    key = {"id": "key.red", "kind": "world_object", "subtype": "key", "name": "Ключ", "portable": True}
    g = Game(sandbox(open_field(6, 4), [{"id": "foe", "ref": BOSS.id, "cell": (2, 2)}], entry=(1, 2),
                     extra_defs=[key, *(d.model_dump(mode="json") for d in (LOOT, BOSS))]),
             [hero("a", "warrior", stats(STR=4, END=2, PER=1, INT=1, LUCK=1, DEX=1))], seed=3)
    for _ in range(40):
        if g.pt.pause:
            g.pass_pauses()
        elif not (foes := [c for c in g.pt.enemies() if c.alive]):
            break
        elif not g.try_({"type": "attack", "hero": "a", "target": foes[0].id}).ok:
            g.end("a")
    assert g.ch("a").alive and not [c for c in g.pt.enemies() if c.alive]
    assert "key.red" not in g.pt.model_dump_json()
