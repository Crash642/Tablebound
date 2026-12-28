"""A line that is the hero's own word (``own``: «strike or lower the weapon»): only the one who plays that hero gives
it. The Game Master speaks for a hero of a phone everywhere else, here only after the hero was handed over by name."""
from __future__ import annotations

import pytest

from app.game.catalog import DialogueDef

from .test_party_vote import talk
from .test_stage_play import begin, spoon, view  # noqa: F401
from .test_take_over import hill, off, ok, on, owners, put, take

WORDS = {"strike": "Ударить", "lower": "Опустить"}


def at_the_bear(env, mode, size=2):
    pid, devs = begin(env, mode, size)
    put(env, pid, size, hill(gear=["gift"]))
    lines = [on(env, pid, d) for d in devs]
    return pid, devs, lines


def say(env, pid, words, h=None, **more):
    """An answer by its words, as a screen gives it; None: this screen has no such button to press."""
    client = env.lan if h else env.pc
    d = view(client, pid, h)["world"]["dialogue"]
    opts = d["party"]["seats"][0]["options"] if "party" in d else d["options"]
    o = next((o for o in opts if o["text"].startswith(words)), None)
    return o and env.cmd(client, pid, "dialogue_choose", headers=h or {}, session=d["session"], step=d["step"], option=o["id"], **more)


def bare(env, pid, option, h=None, **more):
    """The same command sent past the screen, with the author's own name of the answer."""
    s = talk(env, pid)
    return env.cmd(env.lan if h else env.pc, pid, "dialogue_choose", headers=h or {}, session=s["id"], step=s["step"], option=option, **more)


def quiet(env, pid):
    """Nothing has begun: the poles, the guard, the turn, the bags, the fight."""
    st = env.state(pid)
    return ({k: st[k] for k in ("flags", "combat", "turn", "pending", "enemy_order", "rng_cursor")}, talk(env, pid)["step"], talk(env, pid)["node"],
            {k: (c["pos"], c["hp"], c["inventory"], c["alive"]) for k, c in st["characters"].items()})


@pytest.mark.parametrize("mode", ["gm", "no_gm"])
@pytest.mark.parametrize("option", ["strike", "lower"])
def test_only_the_one_who_wanted_to_strike_strikes_or_lowers_the_weapon(spoon, mode, option):  # noqa: F811
    pid, devs, _ = at_the_bear(spoon, mode, 3)
    others = [d[0] for d in (devs[0], devs[2])]
    if mode == "gm":
        others.append(spoon.device(pid, role="gm_remote")[0])
    ok(say(spoon, pid, "Напасть", devs[1][0]))
    before = quiet(spoon, pid)
    assert before[2] == "dare" and talk(spoon, pid)["hero"] == "h2"
    assert view(spoon.pc, pid)["world"]["dialogue"]["own"] is True, "every screen is told whose word it is"
    for h in (None, *others):
        for more in ({}, {"hero": "h2"}, {"hero": "h1"}):
            r = bare(spoon, pid, option, h, **more)
            assert r.status_code == 403 or r.json()["error"]["code"] in ("forbidden", "unknown_option"), r.text
        r = say(spoon, pid, WORDS[option], h)
        assert r is None or r.json()["error"]["code"] == "forbidden", r.text
    assert quiet(spoon, pid) == before
    ok(say(spoon, pid, WORDS[option], devs[1][0]))
    st = spoon.state(pid)
    assert bool(st["flags"].get("bearfight")) is (option == "strike") and bool(st["combat"]) is (option == "strike")
    assert option == "strike" or talk(spoon, pid)["node"] == "start"


@pytest.mark.parametrize("mode", ["gm", "no_gm"])
@pytest.mark.parametrize("option", ["strike", "lower"])
def test_the_phone_is_lost_on_the_very_question(spoon, mode, option):  # noqa: F811
    pid, devs, lines = at_the_bear(spoon, mode)
    ok(say(spoon, pid, "Напасть", devs[0][0]))
    asked = dict(talk(spoon, pid))
    off(spoon, pid, lines[0])
    before = quiet(spoon, pid)
    assert bare(spoon, pid, option).json()["error"]["code"] == "forbidden", "a lost phone is not yet a hand-over"
    assert quiet(spoon, pid) == before
    lines[0] = on(spoon, pid, devs[0])
    assert take(spoon, pid, "h1").json()["error"]["code"] == "hero_back" and owners(spoon, pid)["h1"].startswith("device:")
    off(spoon, pid, lines[0])
    assert take(spoon, pid, "h1").status_code == 200 and owners(spoon, pid)["h1"] == "pc"
    assert quiet(spoon, pid) == before, "the hand-over itself decides nothing"
    late = {"session": asked["id"], "step": asked["step"], "option": option}
    assert spoon.cmd(spoon.lan, pid, "dialogue_choose", headers=devs[0][0], **late).status_code == 401
    assert bare(spoon, pid, option, devs[1][0]).status_code == 403 or not spoon.state(pid)["combat"]
    ok(say(spoon, pid, WORDS[option]))
    st = spoon.state(pid)
    assert bool(st["flags"].get("bearfight")) is (option == "strike")
    assert sum(c["side"] == "enemy" for c in st["characters"].values()) == (option == "strike"), "one fight, one bear"
    assert spoon.cmd(spoon.pc, pid, "dialogue_choose", **late).json()["error"]["code"] in ("stale_choice", "dialogue_active", "paused")


def test_everywhere_else_the_game_master_speaks_as_before(spoon):  # noqa: F811
    pid, devs, _ = at_the_bear(spoon, "gm")
    ok(say(spoon, pid, "Прислушаться", devs[0][0]))
    s = talk(spoon, pid)
    assert s["hero"] == "h1" and "own" not in view(spoon.pc, pid)["world"]["dialogue"]
    ok(say(spoon, pid, "Дальше"))
    assert talk(spoon, pid)["node"] == "start"


def test_a_question_to_everybody_is_nobodys_own_word():
    node = {"id": "n", "speaker": "S", "text": "T", "options": [{"id": "o", "text": "O"}]}
    talk_of = lambda **kw: {"id": "dlg.x", "kind": "dialogue", "name": "X", "start": "n", "nodes": [node | kw]}      # noqa: E731
    assert "own" not in DialogueDef.model_validate(talk_of()).model_dump()["nodes"][0], "stored talks keep their hashes"
    assert DialogueDef.model_validate(talk_of(own=True)).nodes[0].own
    with pytest.raises(ValueError, match="own word"):
        DialogueDef.model_validate(talk_of(own=True, party="any"))
