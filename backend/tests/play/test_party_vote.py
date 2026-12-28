"""One decision for the whole party over the real server: every phone has its own list and gives one voice; the shared
screens and the chronicle do not know what was chosen until the matter is decided."""
from __future__ import annotations

import json

import pytest

from app.game.state import Playthrough
from app.play.principal import PlayPrincipal
from game.spoon_party import Party
from game.test_party_question import BIND, GIVE, MILL, NIGHT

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
    skip = {"talk": d["id"], "step": d["step"], "hero": "h2"}
    assert view(spoon.pc, pid)["world"]["dialogue"]["party"]["offline"] == ["h2"], "the computer names who is gone"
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


def phone(env, dev):
    return env.svc.pairing.resolve(dev[0]["Authorization"].split()[1], True)


def last(s, kind="view"):
    return next(m for m in reversed(s.msgs) if m.get("type") == kind)


def test_only_a_phone_that_is_gone_is_left_out_and_it_may_come_back(spoon):  # noqa: F811
    """Between the question «go on without them?» and «yes» the phone may return: the server looks again."""
    pid, devs = at_the_vote(spoon, heroes=3)
    table = Socket(spoon, pid, PC)
    on = [Socket(spoon, pid, phone(spoon, d)) for d in devs]
    assert answer(spoon, pid, devs[0], MILL).json()["status"] == "committed"
    d = talk(spoon, pid)
    skip = {"talk": d["id"], "step": d["step"], "hero": "h3"}
    assert "offline" not in last(table)["view"]["world"]["dialogue"]["party"]
    assert spoon.cmd(spoon.pc, pid, "dialogue_skip_wait", **skip).json()["error"]["code"] == "hero_back"

    spoon.svc.hub.detach(on[2].conn)                      # the third phone is out of reach …
    spoon.svc.lobby_changed(pid)
    assert last(table)["view"]["world"]["dialogue"]["party"]["offline"] == ["h3"], "… and the computer sees it at once"
    assert "offline" not in last(on[1])["view"]["world"]["dialogue"]["party"]
    back = Socket(spoon, pid, phone(spoon, devs[2]))      # … it returns while the computer is still asked «are you sure?»
    spoon.svc.lobby_changed(pid)
    assert "offline" not in last(table)["view"]["world"]["dialogue"]["party"]
    assert spoon.cmd(spoon.pc, pid, "dialogue_skip_wait", **skip).json()["error"]["code"] == "hero_back"

    spoon.svc.hub.detach(back.conn)
    assert spoon.cmd(spoon.pc, pid, "dialogue_skip_wait", **skip).json()["status"] == "committed"
    p = talk(spoon, pid)["party"]
    assert p["heroes"] == ["h1", "h2"] and set(p["votes"]) == {"h1"} and not spoon.state(pid)["flags"].get("gomill")
    late = Socket(spoon, pid, phone(spoon, devs[2]))
    mine = last(late)["view"]["world"]["dialogue"]["party"]
    assert mine["left_out"] == ["h3"] and mine["seats"][0]["options"]
    assert answer(spoon, pid, devs[2], BIND).json()["status"] == "committed" and talk(spoon, pid)["party"]["heroes"] == ["h1", "h2", "h3"]
    assert answer(spoon, pid, devs[1], MILL).json()["status"] == "committed"
    assert spoon.state(pid)["flags"]["gomill"] and [e["data"]["party"] for e in told(spoon, pid)] == ["majority"]


def test_an_answer_that_came_first_is_not_thrown_away(spoon):  # noqa: F811
    pid, devs = at_the_vote(spoon, heroes=3)
    assert answer(spoon, pid, devs[0], MILL).json()["status"] == "committed"
    d, seen = talk(spoon, pid), spoon.pc.get(f"{P}/{pid}/view").json()["revision"]
    assert answer(spoon, pid, devs[2], BIND).json()["status"] == "committed"
    skip = {"talk": d["id"], "step": d["step"], "hero": "h3"}
    assert spoon.cmd(spoon.pc, pid, "dialogue_skip_wait", rev=seen, **skip).status_code == 409, "asked about an older table"
    assert spoon.cmd(spoon.pc, pid, "dialogue_skip_wait", **skip).json()["error"]["code"] == "not_awaited"
    assert set(talk(spoon, pid)["party"]["votes"]) == {"h1", "h3"}


@pytest.mark.parametrize("moved", [False, True], ids=["from_the_computer", "phone_given_up_after_the_answer"])
def test_the_voice_of_a_hero_of_the_computer_is_nobodys_business(spoon, moved):  # noqa: F811
    """One hero is played from the computer, two from phones: views, pushes, journal, answers to commands, the projector."""
    pid, devs = at_the_vote(spoon, heroes=3)
    screens = [Socket(spoon, pid, PC), Socket(spoon, pid, PlayPrincipal("display", False)), Socket(spoon, pid, phone(spoon, devs[1]))]
    raw = [dict(o) for o in talk(spoon, pid)["party"]["ballots"]["h1"]]
    if moved:
        assert answer(spoon, pid, devs[0], MILL).json()["status"] == "committed"
        assert spoon.pc.delete(f"{P}/{pid}/devices/{devs[0][1]}").status_code == 200
        r = {}
    else:
        assert spoon.pc.delete(f"{P}/{pid}/devices/{devs[0][1]}").status_code == 200
        d = view(spoon.pc, pid)["world"]["dialogue"]
        o = next(o for o in d["party"]["seats"][0]["options"] if "мельницу" in o["text"])
        one = {"session": d["session"], "step": d["step"], "option": o["id"], "hero": "h1"}
        rev = spoon.pc.get(f"{P}/{pid}/view").json()["revision"]
        assert last(screens[1])["view"]["world"]["dialogue"]["party"]["seats"] == [], "the projector answers nothing"
        r = spoon.cmd(spoon.pc, pid, "dialogue_choose", command_id="from-the-pc", **one).json()
        assert r["status"] == "committed"
        again = spoon.cmd(spoon.pc, pid, "dialogue_choose", command_id="from-the-pc", rev=rev, **one).json()
        assert again["replayed"] and not again.get("log"), "the same packet twice tells no more"
        for x in d["party"]["seats"][0]["options"]:
            no = spoon.cmd(spoon.pc, pid, "dialogue_choose", **one | {"option": x["id"]}).json()
            assert no["error"]["code"] == "already_voted"
    assert talk(spoon, pid)["party"]["votes"] == {"h1": MILL}
    texts = {o["text"] for o in raw}
    for v in [view(spoon.pc, pid), *(last(s)["view"] for s in screens)]:
        p = v["world"]["dialogue"]["party"]
        assert p["voted"] == ["h1"] and not any(s["hero"] == "h1" for s in p["seats"])
    for v in (view(spoon.pc, pid), last(screens[0])["view"], last(screens[1])["view"], r):
        assert not any(t in json.dumps(v, ensure_ascii=False) for t in texts)
    for s in screens:
        assert not any(e["kind"] in ("dialogue_vote", "dialogue_choice") for m in s.msgs if m.get("type") == "view" for e in m["log"])
    assert all("option" not in e["data"] for e in spoon.svc.plays.log_window(pid, 0, 10**6)[0] if e["kind"] == "dialogue_vote")
    for dev in devs[1:]:
        assert answer(spoon, pid, dev, MILL).json()["status"] == "committed"
    assert spoon.state(pid)["flags"]["gomill"] and len(told(spoon, pid)) == 1


def test_the_second_question_belongs_to_every_phone_too(spoon):  # noqa: F811
    """Fyodor wavers after the common decision: both answers on every phone, one voice each, one end."""
    pid, devs = at_the_vote(spoon, heroes=3)
    for dev, o in zip(devs, (GIVE, GIVE, MILL)):
        assert answer(spoon, pid, dev, o).json()["status"] == "committed"
    while (d := talk(spoon, pid))["node"] != "waver":
        only, = [o["text"] for o in d["render"]["options"]]
        who = devs[int(d["hero"][1:]) - 1]
        v = view(spoon.lan, pid, who[0])["world"]["dialogue"]
        assert only == "Дальше" and spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=who[0], session=v["session"], step=v["step"], option=v["options"][0]["id"]).json()["status"] == "committed"
    lists = [{o["text"] for o in view(spoon.lan, pid, dev[0])["world"]["dialogue"]["party"]["seats"][0]["options"] if o["available"]} for dev in devs]
    assert len(lists[0]) == 2 and lists[0] == lists[1] == lists[2]
    d = view(spoon.lan, pid, devs[2][0])["world"]["dialogue"]
    away = next(o["id"] for o in d["options"] if o["text"].startswith("Высвободить"))
    one = {"session": d["session"], "step": d["step"], "option": away}
    rev = spoon.pc.get(f"{P}/{pid}/view").json()["revision"]
    first = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[2][0], command_id="let-them-go", **one)
    again = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[2][0], command_id="let-them-go", rev=rev, **one)
    assert first.json()["status"] == "committed" and again.json().get("replayed")
    assert talk(spoon, pid)["party"]["votes"] == {"h3": "go"} and not spoon.state(pid)["flags"].get("fin5")
    assert spoon.cmd(spoon.lan, pid, "dialogue_leave", headers=devs[0][0], session=d["session"]).json()["status"] == "rejected"
    for v in (view(spoon.pc, pid), view(spoon.lan, pid, devs[0][0])):
        q = v["world"]["dialogue"]["party"]
        assert q["voted"] == ["h3"] and not any(s["hero"] == "h3" or s["vote"] for s in q["seats"])
    assert "Высвободить" not in json.dumps(view(spoon.pc, pid), ensure_ascii=False)
    assert not [e for e in spoon.svc.plays.log_window(pid, 0, 10**6)[0] if e["kind"] == "dialogue_choice" and e["data"].get("node") == "waver"]
    assert spoon.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    assert spoon.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert talk(spoon, pid)["party"]["votes"] == {"h3": "go"}
    for dev in devs[:2]:
        assert answer(spoon, pid, dev, "stop").json()["status"] == "committed"
    late = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[2][0], **one).json()
    st = spoon.state(pid)
    assert late["status"] == "rejected" and st["flags"]["stopped"] and not st["flags"].get("fin5")
    done = [e["data"] for e in spoon.svc.plays.log_window(pid, 0, 10**6)[0] if e["kind"] == "dialogue_choice" and e["data"].get("node") == "waver"]
    assert [(e["option"], e["party"]) for e in done] == [("stop", "majority")]


def test_an_older_game_plays_on_as_it_was(spoon):  # noqa: F811
    """A conversation opened by the previous engine has no word about the party: its one hero answers as before."""
    pid, devs = at_the_vote(spoon)
    spoon.write_state(pid, lambda st: st["world"]["dialogue"]["active"].pop("party"))
    d = view(spoon.lan, pid, devs[0][0])["world"]["dialogue"]
    assert "party" not in d and d["options"]
    o = next(o for o in d["options"] if "мельницу" in o["text"])
    r = spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[0][0], session=d["session"], step=d["step"], option=o["id"]).json()
    assert r["status"] == "committed" and spoon.state(pid)["flags"]["gomill"]
