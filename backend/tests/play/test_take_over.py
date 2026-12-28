"""A phone is gone in the middle of the game: the computer takes its hero by name and plays on — steps, blows, talks,
votes, real dice — without ending the evening. One hero has one owner at every moment. Real server, ordinary requests."""
from __future__ import annotations

import json

import pytest

from app.game.state import Playthrough
from app.play.principal import PlayPrincipal
from game.spoon_party import Party
from game.test_party_question import MILL
from game.test_spoon_paths import UP

from .conftest import P
from .test_party_vote import answer, at_the_vote, last, phone, talk
from .test_stage_play import PC, Socket, begin, seat, spoon, view  # noqa: F401


def put(env, pid, heroes, prepare, **kw):
    """The game stands where the party of the engine tests stands after ``prepare``; the phones keep their heroes."""
    def write(st):
        g = Party(heroes, mode="no_gm")
        g.pt = Playthrough.model_validate(st)
        g.settle()
        prepare(g)
        st.clear()
        st.update(json.loads(g.pt.model_dump_json()))
    env.write_state(pid, write)


def hill(*flags, gear=(), dice="digital"):
    def prepare(g):
        g.pt.dice_mode = dice
        g.hero("h1").inventory += ["sp.item." + i for i in gear]
        g.jump("hill", *UP, "gate", "devpass", "seefire", *flags)
    return prepare


def bear_fight(dice="digital"):
    def prepare(g):
        hill()(g)
        for o in ("hit", "strike"):
            s = g.dialogue()
            g.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": o, "hero": "h1"})
        g.settle()
        assert g.pt.combat
        while g.pt.turn.active != "h1":
            g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.pt.dice_mode = dice
    return prepare


def take(env, pid, hero, client=None, **kw):
    return (client or env.pc).post(f"{P}/{pid}/heroes/{hero}/take-over", json={}, **kw)


def owners(env, pid):
    st = env.state(pid)
    return {h: st["characters"][h]["controller"] for h in st["heroes"]}


def on(env, pid, dev):
    return Socket(env, pid, phone(env, dev))


def off(env, pid, s):
    env.svc.hub.detach(s.conn)
    env.svc.lobby_changed(pid)


def ok(r):
    assert r.status_code == 200 and r.json()["status"] == "committed", r.text
    return r.json()


def test_only_the_named_hero_of_a_phone_that_is_gone_is_taken(spoon):  # noqa: F811
    pid, devs = begin(spoon, heroes=3)
    table, projector = Socket(spoon, pid, PC), Socket(spoon, pid, PlayPrincipal("display", False))
    lines = [on(spoon, pid, d) for d in devs]
    assert take(spoon, pid, "h1").json()["error"]["code"] == "hero_back", "a quiet player who is there stays in the game"
    off(spoon, pid, lines[0])
    seats = {s["seat"]: s["connected"] for s in last(table, "lobby")["lobby"]["seats"]}
    assert seats == {"h1": False, "h2": True, "h3": True}, "the computer sees at once whose phone is gone"
    lines[0] = on(spoon, pid, devs[0])                              # back while the computer is still asked «are you sure?»
    assert take(spoon, pid, "h1").status_code == 409 and owners(spoon, pid)["h1"] == f"device:{devs[0][1]}"
    off(spoon, pid, lines[0])
    assert take(spoon, pid, "h1", spoon.lan, headers=devs[1][0]).status_code == 403, "no guest takes a hero"
    assert take(spoon, pid, "h9").status_code == 404
    r = take(spoon, pid, "h1")
    assert r.status_code == 200 and set(r.json()["view"]["hand"]["mine"]) == {"h1"}
    assert owners(spoon, pid) == {"h1": "pc", "h2": f"device:{devs[1][1]}", "h3": f"device:{devs[2][1]}"}
    rev = r.json()["revision"]
    assert take(spoon, pid, "h1").json()["revision"] == rev, "asked twice, done once"
    assert "hand" in last(table)["view"] and "hand" not in last(projector)["view"] and "hand" not in last(lines[1])["view"]
    solo, _ = begin(spoon, "solo", 1)
    assert take(spoon, solo, "h1").status_code == 409


def test_the_computer_steps_strikes_and_ends_the_turn_in_a_fight(spoon):  # noqa: F811
    pid, devs = begin(spoon)
    put(spoon, pid, 2, bear_fight())
    assert "hand" not in view(spoon.pc, pid) and spoon.cmd(spoon.pc, pid, "end_turn", hero="h1").json()["status"] == "rejected"
    v = take(spoon, pid, "h1").json()["view"]
    hand = v["hand"]
    foe = next(e for e in v["enemies"] if e["alive"])
    act = next(a for a in hand["actions_by_hero"]["h1"]["characters"][foe["id"]] if a["type"] == "attack")
    where = act.get("approach") or act.get("toward")
    if where:
        assert where in hand["legal_moves_by_hero"]["h1"]
        ok(spoon.cmd(spoon.pc, pid, "move", hero="h1", x=where[0], y=where[1]))
        pos = spoon.state(pid)["characters"]["h1"]["pos"]
        assert [pos["x"], pos["y"]] == where
    acts = view(spoon.pc, pid)["hand"]["actions_by_hero"]["h1"]["characters"][foe["id"]]
    if next(a for a in acts if a["type"] == "attack")["available"]:
        log = ok(spoon.cmd(spoon.pc, pid, "attack", hero="h1", target=foe["id"]))["log"]
        assert any(e["kind"] == "attack" for e in log)
    else:
        ok(spoon.cmd(spoon.pc, pid, "end_turn", hero="h1"))
    st = spoon.state(pid)
    assert st["turn"]["active"] == "h2" and st["pending"] is None, "the turn went on to the one with a phone"
    assert spoon.cmd(spoon.pc, pid, "end_turn", hero="h2").json()["error"]["code"] in ("forbidden", "not_your_hero")
    ok(spoon.cmd(spoon.lan, pid, "end_turn", headers=devs[1][0], hero="h2"))


@pytest.mark.parametrize("when", ["before_the_command", "right_after_it"])
def test_the_old_phone_is_out_for_good_and_moves_nothing_twice(spoon, when):  # noqa: F811
    pid, devs = begin(spoon)
    put(spoon, pid, 2, lambda g: g.jump("wood", *UP[:-2]))
    spoon.write_state(pid, lambda st: st["turn"].update(side="heroes", active="h1", acted=False, movement_left=3))
    line = on(spoon, pid, devs[0])
    rev = spoon.pc.get(f"{P}/{pid}/view").json()["revision"]
    x, y = view(spoon.lan, pid, devs[0][0])["legal_moves"][0]
    packet = {"command_id": "one-single-step", "rev": rev, "hero": "h1", "x": x, "y": y}
    before = dict(spoon.state(pid)["characters"]["h1"]["pos"])
    if when == "right_after_it":
        ok(spoon.cmd(spoon.lan, pid, "move", headers=devs[0][0], **packet))       # accepted; the answer never arrives
    off(spoon, pid, line)
    assert take(spoon, pid, "h1").status_code == 200
    now = dict(spoon.state(pid)["characters"]["h1"]["pos"])
    assert (now != before) is (when == "right_after_it")
    again = spoon.lan.post(f"{P}/{pid}/commands", headers=devs[0][0], json={
        "command_id": "one-single-step", "type": "move", "expected_revision": rev, "payload": {"hero": "h1", "x": x, "y": y}})
    assert again.status_code == 401 and spoon.svc.pairing.resolve(devs[0][0]["Authorization"].split()[1], True) is None
    assert dict(spoon.state(pid)["characters"]["h1"]["pos"]) == now and owners(spoon, pid)["h1"] == "pc"
    left = view(spoon.pc, pid)["hand"]["legal_moves_by_hero"]["h1"]
    assert left, "the computer goes on from where the hero stands"
    ok(spoon.cmd(spoon.pc, pid, "move", hero="h1", x=left[0][0], y=left[0][1]))


def test_no_guest_takes_over_the_hero(spoon):  # noqa: F811
    pid, devs = begin(spoon)
    assert take(spoon, pid, "h1").status_code == 200
    stranger, d, _ = spoon.device(pid, name="somebody else")
    assert spoon.lan.post(f"{P}/{pid}/seats/h1/claim", headers=stranger).status_code == 409
    for h in (stranger, devs[1][0]):
        r = spoon.cmd(spoon.lan, pid, "end_turn", headers=h, hero="h1")
        assert r.status_code == 403, r.text
    assert "hand" not in view(spoon.lan, pid, stranger) and owners(spoon, pid)["h1"] == "pc"


def test_the_bear_is_answered_from_the_computer_and_nobody_strikes_by_accident(spoon):  # noqa: F811
    """The phone is lost on the very question «strike or not»: nothing has happened, the hero's new owner says it."""
    pid, devs = begin(spoon)
    put(spoon, pid, 2, hill(gear=["gift"]))

    def choose(client, words, h=None, **more):
        d = view(client, pid, h)["world"]["dialogue"]
        lists = d["party"]["seats"][0]["options"] if "party" in d else d["options"]
        o = next(o for o in lists if o["text"].startswith(words))
        return spoon.cmd(client, pid, "dialogue_choose", headers=h or {}, session=d["session"], step=d["step"], option=o["id"], **more)

    ok(choose(spoon.lan, "Прислушаться", devs[0][0]))
    assert "aside" in view(spoon.lan, pid, devs[0][0])["world"]["dialogue"]
    assert take(spoon, pid, "h1").status_code == 200
    seen = json.dumps(view(spoon.pc, pid), ensure_ascii=False)
    assert "унюхаю" not in seen and "aside" not in seen, "what only the hero understood is not told on the shared screen"
    ok(choose(spoon.pc, "Дальше"))
    ok(choose(spoon.pc, "Напасть", hero="h1"))
    st = spoon.state(pid)
    assert talk(spoon, pid)["node"] == "dare" and talk(spoon, pid)["hero"] == "h1" and not st["combat"]
    assert choose(spoon.lan, "Ударить", devs[1][0]).status_code in (200, 403) and not spoon.state(pid)["combat"]
    ok(choose(spoon.pc, "Опустить"))
    assert talk(spoon, pid)["node"] == "start"
    ok(choose(spoon.pc, "Напасть", hero="h1"))
    ok(choose(spoon.pc, "Ударить"))
    assert spoon.state(pid)["flags"]["bearfight"]


def test_a_vote_goes_on_and_the_given_voice_stays_unknown(spoon):  # noqa: F811
    pid, devs = at_the_vote(spoon, heroes=3)
    assert answer(spoon, pid, devs[0], MILL).json()["status"] == "committed"
    for h in ("h1", "h2"):
        assert take(spoon, pid, h).status_code == 200
    v = view(spoon.pc, pid)
    p = v["world"]["dialogue"]["party"]
    assert p["voted"] == ["h1"] and [s["hero"] for s in p["seats"]] == ["h2"] and p["seats"][0]["vote"] is None
    given = next(o["text"] for o in talk(spoon, pid)["party"]["ballots"]["h1"] if o["id"] == MILL)
    assert "votes" not in json.dumps(v["world"]) and given not in json.dumps({k: x for k, x in v.items() if k != "world"}, ensure_ascii=False)
    o = next(o for o in p["seats"][0]["options"] if o["text"] == given)
    ok(spoon.cmd(spoon.pc, pid, "dialogue_choose", session=v["world"]["dialogue"]["session"], step=v["world"]["dialogue"]["step"], option=o["id"], hero="h2"))
    assert answer(spoon, pid, devs[2], MILL).json()["status"] == "committed" and spoon.state(pid)["flags"]["gomill"]


def test_real_dice_already_asked_for_are_entered_once(spoon):  # noqa: F811
    pid, devs = begin(spoon)
    put(spoon, pid, 2, bear_fight("physical"))
    v = view(spoon.lan, pid, devs[0][0])
    foe = next(e["id"] for e in v["enemies"] if e["alive"])
    act = next(a for a in v["actions_by_hero"]["h1"]["characters"][foe] if a["type"] == "attack")
    if act.get("approach"):
        ok(spoon.cmd(spoon.lan, pid, "move", headers=devs[0][0], hero="h1", x=act["approach"][0], y=act["approach"][1]))
    ok(spoon.cmd(spoon.lan, pid, "attack", headers=devs[0][0], hero="h1", target=foe))
    asked = spoon.state(pid)["pending"]
    assert asked["hero"] == "h1"
    assert spoon.cmd(spoon.pc, pid, "roll", hero="h1", check_id=asked["id"], faces=[3, 4]).status_code == 403, "not while the phone owns the hero"
    assert take(spoon, pid, "h1").status_code == 200
    st = spoon.state(pid)
    assert st["pending"] == asked and st["dice_mode"] == "physical", "the same roll waits; no other dice step in"
    assert view(spoon.pc, pid)["pending"]["hero"] == "h1"
    assert spoon.cmd(spoon.lan, pid, "roll", headers=devs[1][0], hero="h1", check_id=asked["id"], faces=[6, 6]).status_code == 403
    done = ok(spoon.cmd(spoon.pc, pid, "roll", hero="h1", check_id=asked["id"], faces=[3, 4]))
    check, = [e for e in done["log"] if e["kind"] == "check"]
    assert check["data"]["faces"] == [3, 4]
    assert spoon.cmd(spoon.pc, pid, "roll", hero="h1", check_id=asked["id"], faces=[6, 6]).json()["status"] == "rejected"
    st = spoon.state(pid)
    assert st["pending"] is None or st["pending"]["id"] != asked["id"]
    assert st["dice_mode"] == "physical"


def test_the_party_goes_on_to_the_next_place_with_a_hero_of_the_computer(spoon):  # noqa: F811
    """A passage needs everybody's yes: the hero without a phone says it at the computer."""
    pid, devs = begin(spoon)
    put(spoon, pid, 2, lambda g: g.jump("wood", *UP[:-2]))
    assert take(spoon, pid, "h1").status_code == 200
    way = next(t for t in spoon.cv["campaign"]["transitions"] if t["from_scene"] == "wood")
    spoon.write_state(pid, lambda st: st.update(pause={"kind": "transition", "id": way["id"], "awaiting": ["h1", "h2"],
                                                       "data": {"transition": way["id"], "by": "h2", "proposal": "one", "to_scene": way["to_scene"]}}))
    assert set(view(spoon.pc, pid)["pause"]["awaiting"]) == {"h1", "h2"}
    ok(spoon.cmd(spoon.pc, pid, "ack", hero="h1", accept=True, pause=way["id"], proposal="one"))
    assert spoon.state(pid)["pause"]["awaiting"] == ["h2"], "it speaks for its own hero alone"


def test_the_shared_screen_names_no_thing_of_the_story(spoon):  # noqa: F811
    pid, devs = begin(spoon)
    put(spoon, pid, 2, hill(gear=["gift", "pot", "key", "wrap"]))
    own = view(spoon.lan, pid, devs[0][0])
    assert "sp.item.gift" in own["me"]["inventory"]
    assert take(spoon, pid, "h1").status_code == 200
    v = view(spoon.pc, pid)
    said = json.dumps(v, ensure_ascii=False)
    assert v["hand"]["mine"]["h1"]["inventory"].count("sp.item.wrap") == 1 and v["hand"]["mine"]["h1"]["equipped"] == own["me"]["equipped"]
    for word in ("sp.item.gift", "sp.item.pot", "sp.item.key", "Золотая чешуйка", "Полный горшок", "Маленький ключ"):
        assert word not in said, word
    assert not any(f'"{k}"' in json.dumps(v["hand"]) for k in ("key", "can_pass"))
    assert spoon.state(pid)["characters"]["h1"]["inventory"].count("sp.item.gift") == 1, "the hero still has it"


def test_a_private_talk_stays_on_the_phone_and_does_not_hold_the_party(env):
    from .test_gm_private_talk_033 import private_talk
    pid, phones, s = private_talk(env, "no_gm")
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert "hand" not in view(env.pc, pid)
    assert take(env, pid, "h1").status_code == 200
    v = view(env.pc, pid)
    assert v["hand"]["private_talk"] == {"session": s["id"], "hero": "h1"} and v["world"]["dialogue"] is None
    assert s["render"]["text"] not in json.dumps(v, ensure_ascii=False)
    ok(env.cmd(env.pc, pid, "dialogue_leave", session=s["id"]))
    ok(env.cmd(env.pc, pid, "end_turn", hero="h1"))


def test_the_hero_goes_back_to_a_phone_the_ordinary_way(spoon):  # noqa: F811
    pid, devs = begin(spoon)
    put(spoon, pid, 2, lambda g: g.jump("wood", *UP[:-2]))
    assert take(spoon, pid, "h1").status_code == 200
    r = spoon.pc.post(f"{P}/{pid}/control", json={"control": "phones"})
    assert r.status_code == 409, "never in a running game"
    assert spoon.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    kept = {h: (c["pos"], c["hp"], sorted(c["inventory"])) for h, c in spoon.state(pid)["characters"].items() if h in ("h1", "h2")}
    assert spoon.pc.post(f"{P}/{pid}/control", json={"control": "phones"}).json()["lobby_status"] == "handover"
    new = []
    for s in ("h1", "h2"):
        h, d, _ = spoon.device(pid, name=s)
        assert spoon.lan.post(f"{P}/{pid}/seats/{s}/claim", headers=h).status_code == 200
        assert spoon.lan.post(f"{P}/{pid}/seats/{s}/ready", headers=h, json={"ready": True}).status_code == 200
        new.append((h, d))
    assert spoon.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert owners(spoon, pid) == {"h1": f"device:{new[0][1]}", "h2": f"device:{new[1][1]}"}
    assert kept == {h: (c["pos"], c["hp"], sorted(c["inventory"])) for h, c in spoon.state(pid)["characters"].items() if h in ("h1", "h2")}
    assert "hand" not in view(spoon.pc, pid), "one owner: the computer lets go"
    active = spoon.state(pid)["turn"]["active"]
    assert spoon.cmd(spoon.pc, pid, "end_turn", hero=active).json()["status"] == "rejected"
    ok(spoon.cmd(spoon.lan, pid, "end_turn", headers=new[("h1", "h2").index(active)][0], hero=active))
