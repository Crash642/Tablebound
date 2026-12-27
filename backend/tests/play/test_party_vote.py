"""One decision for the whole party over the real server: every phone has its own list and gives one voice; the shared
screens and the chronicle do not know what was chosen until the matter is decided."""
from __future__ import annotations

import json

import pytest

from app.game.state import Playthrough
from app.play.principal import PlayPrincipal
from game.spoon_party import Party
from game.test_party_question import BIND, MILL, NIGHT

from .conftest import P
from .test_stage_play import PC, Socket, begin, spoon, view  # noqa: F401


def at_the_vote(env, mode="no_gm", heroes=2):
    pid, devs = begin(env, mode, heroes)

    def lead(st):
        g = Party(heroes, mode=mode)
        g.pt = Playthrough.model_validate(st)
        g.settle()
        g.jump("court", *NIGHT)
        g.open("h1", "cat")
        g.select(next(o for o in g.choices() if o.startswith("decide")))
        g.select("c_all")
        assert g.node() == "vote"
        st.clear()
        st.update(json.loads(g.pt.model_dump_json()))
    env.write_state(pid, lead)
    return pid, devs


def talk(env, pid):
    return env.state(pid)["world"]["dialogue"]["active"]


def answer(env, pid, dev, option, **more):
    """The player of this phone chooses by the words on their own screen."""
    d = view(env.lan, pid, dev[0])["world"]["dialogue"]
    seat, = d["party"]["seats"]
    texts = {o["text"]: o["id"] for o in seat["options"]}
    raw = next(o for o in talk(env, pid)["party"]["ballots"][seat["hero"]] if o["id"] == option)
    return env.cmd(env.lan, pid, "dialogue_choose", headers=dev[0], **({"session": d["session"], "step": d["step"], "option": texts[raw["text"]]} | more))


def told(env, pid):
    return [e for e in env.svc.plays.log_window(pid, 0, 10**6)[0] if e["kind"] == "dialogue_choice" and e["data"].get("node") == "vote"]


def test_each_phone_has_its_list_and_the_table_knows_only_who_has_answered(spoon):  # noqa: F811
    pid, devs = at_the_vote(spoon)
    table, phone = Socket(spoon, pid, PC), Socket(spoon, pid, spoon.svc.pairing.resolve(devs[1][0]["Authorization"].split()[1], True))
    r = answer(spoon, pid, devs[0], MILL).json()
    assert r["status"] == "committed", r
    words = {o["text"] for o in talk(spoon, pid)["party"]["ballots"]["h1"]}
    for v in (view(spoon.pc, pid), view(spoon.lan, pid, devs[1][0])):
        p = v["world"]["dialogue"]["party"]
        assert p["mode"] == "vote" and p["voted"] == ["h1"] and p["heroes"] == ["h1", "h2"]
        assert not any(s["hero"] == "h1" for s in p["seats"])
    mine = view(spoon.lan, pid, devs[0][0])["world"]["dialogue"]["party"]["seats"][0]
    assert mine["vote"] in {o["id"] for o in mine["options"]}, "a player sees the own voice"
    public = view(spoon.pc, pid)
    assert public["world"]["dialogue"]["options"] == [] and not any(w in json.dumps(public, ensure_ascii=False) for w in words)
    for s in (table, phone):
        logs = [e for m in s.msgs if m.get("type") == "view" for e in m["log"]]
        assert not any(e["kind"] in ("dialogue_vote", "dialogue_choice") for e in logs)
    assert not told(spoon, pid)
    assert answer(spoon, pid, devs[1], MILL).json()["status"] == "committed"
    done, = told(spoon, pid)
    assert done["data"]["party"] == "agreed" and spoon.state(pid)["flags"]["gomill"]


def test_the_same_packet_twice_a_late_one_and_a_changed_mind(spoon):  # noqa: F811
    pid, devs = at_the_vote(spoon, heroes=3)
    first = answer(spoon, pid, devs[0], MILL)
    rev = spoon.pc.get(f"{P}/{pid}/view").json()["revision"]
    d = view(spoon.lan, pid, devs[0][0])["world"]["dialogue"]
    one = {"session": d["session"], "step": d["step"], "option": d["party"]["seats"][0]["vote"]}
    a = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[1][0], command_id="twice-sent", **one)
    b = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[1][0], command_id="twice-sent", rev=rev, **one)
    assert first.json()["status"] == a.json()["status"] == "committed" and b.json().get("replayed")
    assert set(talk(spoon, pid)["party"]["votes"]) == {"h1", "h2"}
    other = answer(spoon, pid, devs[1], BIND).json()
    assert other["status"] == "rejected" and other["error"]["code"] == "already_voted"
    stale = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[2][0], rev=rev, **one)
    assert stale.status_code == 409 and "h3" not in talk(spoon, pid)["party"]["votes"], "sent before the news came: asked again, nothing lost"
    assert answer(spoon, pid, devs[2], BIND).json()["status"] == "committed"
    late = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[2][0], **one).json()
    assert late["status"] == "rejected" and len(told(spoon, pid)) == 1 and told(spoon, pid)[0]["data"]["party"] == "majority"


def test_a_phone_that_comes_back_finds_the_question_and_its_own_voice(spoon):  # noqa: F811
    pid, devs = at_the_vote(spoon)
    assert answer(spoon, pid, devs[0], MILL).json()["status"] == "committed"
    who: PlayPrincipal = spoon.svc.pairing.resolve(devs[0][0]["Authorization"].split()[1], True)
    back = Socket(spoon, pid, who)                       # the page was opened anew
    d = next(m for m in back.msgs if m.get("type") == "view")["view"]["world"]["dialogue"]
    assert d["party"]["seats"][0]["vote"] and d["party"]["voted"] == ["h1"]
    assert spoon.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    assert spoon.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert view(spoon.lan, pid, devs[1][0])["world"]["dialogue"]["party"]["voted"] == ["h1"], "a saved game remembers"
    assert answer(spoon, pid, devs[1], MILL).json()["status"] == "committed" and spoon.state(pid)["flags"]["gomill"]


@pytest.mark.parametrize("way", ["skip", "answer"])
def test_a_lost_phone_does_not_stop_the_game(spoon, way):  # noqa: F811
    """The computer goes on without the missing voice, or gives the phone up and answers for its hero."""
    pid, devs = at_the_vote(spoon)
    assert answer(spoon, pid, devs[0], MILL).json()["status"] == "committed"
    d = talk(spoon, pid)
    skip = {"talk": d["id"], "step": d["step"]}
    r = spoon.cmd(spoon.lan, pid, "dialogue_skip_wait", headers=devs[0][0], **skip)
    assert r.status_code == 403 or r.json()["status"] == "rejected", "a phone hurries nobody"
    if way == "skip":
        assert spoon.cmd(spoon.pc, pid, "dialogue_skip_wait", **skip).json()["status"] == "committed"
    else:
        assert spoon.pc.delete(f"{P}/{pid}/devices/{devs[1][1]}").status_code == 200
        seats = view(spoon.pc, pid)["world"]["dialogue"]["party"]["seats"]
        assert [s["hero"] for s in seats] == ["h2"] and seats[0]["options"], "the computer now speaks for the second hero"
        o = next(o for o in seats[0]["options"] if "мельницу" in o["text"])
        assert spoon.cmd(spoon.pc, pid, "dialogue_choose", session=d["id"], step=d["step"], option=o["id"], hero="h2").json()["status"] == "committed"
    assert spoon.state(pid)["flags"]["gomill"] and len(told(spoon, pid)) == 1


def test_an_older_game_plays_on_as_it_was(spoon):  # noqa: F811
    """A conversation opened by the previous engine has no word about the party: its one hero answers as before."""
    pid, devs = at_the_vote(spoon)
    spoon.write_state(pid, lambda st: st["world"]["dialogue"]["active"].pop("party"))
    d = view(spoon.lan, pid, devs[0][0])["world"]["dialogue"]
    assert "party" not in d and d["options"]
    o = next(o for o in d["options"] if "мельницу" in o["text"])
    r = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[0][0], session=d["session"], step=d["step"], option=o["id"]).json()
    assert r["status"] == "committed" and spoon.state(pid)["flags"]["gomill"]
