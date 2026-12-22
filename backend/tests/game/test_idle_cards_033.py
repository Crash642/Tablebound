"""0.3.3 W03 / W09 / W10 — three cards the Workshop saved without a word and the table then showed as decoration:
a trap without an action, a door that is closed and stops nobody, an enemy that never uses its own ability."""

from __future__ import annotations

from app.game import issue_texts
from app.game.catalog import AbilityDef, Catalog, EnemyDef, WorldObjectDef
from app.game.validate import idle_card, validate_campaign

from .maps_factory import campaign, cat, codes, maps_of, pl, scene, terminal_room, tr, two_rooms

NEW = {"trap_without_effect", "door_never_blocks", "enemy_ability_never_used"}
HIT = [{"op": "damage", "amount": 3, "target": "self"}]


def _trap(**kw):
    return WorldObjectDef(id="obj.trap", kind="world_object", subtype="trap", name="Обвал соли", **kw)


def _door(**kw):
    return WorldObjectDef(id="obj.door", kind="world_object", subtype="door", name="Дверь штольни", states=["closed", "open"], initial_state="closed",
                          interactions=[{"action": "open", "from_states": ["closed"], "to_state": "open"}], **kw)


def _enemy(weights, abilities=("ab.spit",)):
    return EnemyDef(id="enemy.rat", kind="enemy", subtype="beast", role="minion", name="Соляная крыса",
                    body={"stats": {"strength": 2, "dexterity": 3}, "hp": 6, "abilities": list(abilities),
                          "attacks": [{"name": "Зубы", "stat": "strength", "range": 1, "damage": 2}]},
                    behaviour={"profile": "aggressive", "weights": {"attack": 1, "advance": 1, **weights}})


SPIT = AbilityDef(id="ab.spit", kind="ability", name="Соляной плевок", target="enemy", range=3, ops=[{"op": "damage", "amount": 2, "target": "enemy"}])
MEND = AbilityDef(id="ab.mend", kind="ability", name="Зализать раны", target="self", range=0, ops=[{"op": "heal", "amount": 2, "target": "self"}])
HIDE = AbilityDef(id="ab.hide", kind="ability", name="Толстая шкура", target="self", range=0, passive=True)


def _catalog(*own):
    return Catalog(defs={**cat().defs, **{d.id: d for d in (SPIT, MEND, HIDE, *own)}})


def _check(d):
    m, marks = two_rooms()
    v = terminal_room()
    c = campaign([scene("hall", m, [pl("p1", d.id, marks["k"])]), scene("won", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "won", "entry", two_way=False)])
    issues = validate_campaign(c, maps_of(m, v), _catalog(d))
    assert "p1" not in {i.ref for i in issues if i.code in NEW}          # the card is wrong, not the place it stands in
    return {(i.level, i.code, i.ref) for i in issues if i.code in NEW}


def test_a_trap_without_an_action():
    assert _check(_trap()) == {("warning", "trap_without_effect", "obj.trap")}
    assert _check(_trap(trap=HIT)) == set()


def test_a_door_that_stops_nobody():
    assert _check(_door()) == {("warning", "door_never_blocks", "obj.door")}
    assert _check(_door(blocks_movement={"closed": True, "open": False})) == set()


def test_an_enemy_that_never_uses_its_ability():
    assert _check(_enemy({"ability": 0})) == {("warning", "enemy_ability_never_used", "enemy.rat")}
    assert _check(_enemy({})) == {("warning", "enemy_ability_never_used", "enemy.rat")}
    assert _check(_enemy({"ability": 1})) == set()
    # what heals or strengthens is a matter of «support», a passive ability works by itself
    assert _check(_enemy({"ability": 1}, ["ab.mend"])) == {("warning", "enemy_ability_never_used", "enemy.rat")}
    assert _check(_enemy({"support": 1}, ["ab.mend"])) == set()
    assert _check(_enemy({}, ["ab.hide"])) == set() and _check(_enemy({}, [])) == set()


def test_the_card_itself_says_so_before_any_campaign(client):
    own = {"name": "Пустая ловушка", "kind": "world_object", "id": "world_object.trap.idle", "subtype": "trap"}
    r = client.post("/api/v2/library/validate", json={"definition": own}, headers={"accept-language": "ru"}).json()
    told = [i for i in r["issues"] if i["code"] == "trap_without_effect"]
    assert len(told) == 1 and told[0]["level"] == "warning" and "Срабатывание ловушки" in told[0]["text"]
    assert r["ok"]                                                       # a hint, not a refusal: a draft can be stored
    r = client.post("/api/v2/library/validate", json={"definition": {**own, "trap": HIT}}, headers={"accept-language": "ru"}).json()
    assert not codes_of(r) & NEW


def codes_of(report):
    return {i["code"] for i in report["issues"]}


def test_texts_and_the_card_function():
    for code in NEW:
        text = issue_texts.localize({"level": "warning", "code": code, "message": "x", "ref": "r"}, "ru")["text"]
        assert "карточк" in text
    assert idle_card(_trap(), _catalog())[0] == "trap_without_effect" and idle_card(SPIT, _catalog()) is None
    assert codes([]) == set()
