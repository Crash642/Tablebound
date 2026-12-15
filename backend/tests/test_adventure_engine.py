"""G1.1–G1.3: pure adventure rules, scenario validation and content reachability (no DB)."""

from __future__ import annotations

import copy
import json
import random
from collections import deque

import pytest

from app.adventure import engine
from app.adventure.engine import EngineError
from app.adventure.scenario import SCENARIO_DIR, ScenarioError, load_scenario, parse_scenario

SCN = load_scenario("black_tower")
RAW = json.loads((SCENARIO_DIR / "black_tower.json").read_text(encoding="utf-8"))


def fixed(*rolls):
    """Roller returning the given pairs in order (and recording labels/modifiers)."""
    seq = deque(rolls)
    calls = []

    def roll(label, mod):
        calls.append((label, mod))
        return list(seq.popleft()), f"r{len(calls)}"
    roll.calls = calls
    return roll


def seeded(seed):
    rnd = random.Random(seed)
    return lambda label, mod: ([rnd.randint(1, 6), rnd.randint(1, 6)], "r")


def new(mode="turns"):
    st, out = engine.start(SCN, mode)
    return st, out


# --- rules -------------------------------------------------------------------------------------

@pytest.mark.parametrize("values,bonus,dc,ok", [
    ([4, 4], 1, 9, True),     # exactly the difficulty: success
    ([4, 3], 1, 9, False),    # one short
    ([6, 6], 0, 13, True),    # double six always succeeds, even below the difficulty
    ([1, 1], 3, 5, False),    # double one always fails, even above
    ([1, 2], 3, 7, False),
    ([2, 2], 3, 7, True),
])
def test_resolve_boundaries(values, bonus, dc, ok):
    assert engine.resolve(values, bonus, dc)[1] is ok
    assert engine.resolve(values, bonus, dc)[0] == sum(values) + bonus


def test_bonus_includes_gear_and_is_capped():
    st, _ = new()
    assert engine.check_bonus(SCN, st, "tarn", "sila") == 3 + 1  # shield
    assert engine.check_bonus(SCN, st, "mira", "razum") == 3 + 1  # toolkit
    st.heroes["tarn"].items += ["toolkit", "gloves"]
    assert engine.check_bonus(SCN, st, "tarn", "razum") == 1 + 1
    # synthetic stacking beyond the cap
    raw = copy.deepcopy(RAW)
    raw["items"].append({"id": "ring", "name": "Кольцо", "desc": "-", "kind": "gear", "bonus": {"stat": "sila", "value": 2}})
    scn2 = parse_scenario(raw)
    st2, _ = engine.start(scn2, "turns")
    st2.heroes["tarn"].items.append("ring")
    assert engine.check_bonus(scn2, st2, "tarn", "sila") == 3 + engine.BONUS_CAP


def test_start_state():
    st, out = new()
    assert st.node_id == "yard" and st.checkpoint == "yard" and st.status == "playing"
    assert st.heroes["tarn"].hp == 10 and st.heroes["mira"].hp == 8
    assert ("action", out.ops[0][1]) == out.ops[0] and out.ops[0][1].scene_id == "ruins"


def test_turns_mode_alternates_and_rejects_wrong_hero():
    st, _ = new("turns")
    with pytest.raises(EngineError) as e:
        engine.choose(SCN, st, "campfire", "mira", fixed())
    assert e.value.code == "not_your_turn"
    engine.choose(SCN, st, "campfire", "tarn", fixed())
    assert st.active == "mira"
    assert "tonic" in st.heroes["tarn"].items


def test_free_mode_any_hero_acts():
    st, _ = new("free")
    engine.choose(SCN, st, "campfire", "mira", fixed())
    engine.choose(SCN, st, "to_door", "mira", fixed())
    assert st.node_id == "door"


def test_once_choice_disappears_and_requires_hide():
    st, _ = new("free")
    ids = [c.id for c in engine.available(SCN, st)]
    assert "campfire" in ids
    engine.choose(SCN, st, "campfire", "tarn", fixed())
    assert "campfire" not in [c.id for c in engine.available(SCN, st)]
    with pytest.raises(EngineError) as e:
        engine.choose(SCN, st, "campfire", "tarn", fixed())
    assert e.value.code == "unknown_choice"
    engine.choose(SCN, st, "to_door", "tarn", fixed())
    assert "ask_raven" not in [c.id for c in engine.available(SCN, st)]  # needs the mechanical raven


def test_check_success_and_failure_paths_and_roll_modifier():
    st, _ = new("free")
    roll = fixed([6, 6])
    engine.choose(SCN, st, "raven", "mira", roll)
    assert st.flags.get("raven_mechanical") is True
    assert roll.calls[0][1] == 3 + 1  # razum + toolkit goes to the table animation as modifier
    st2, _ = new("free")
    engine.choose(SCN, st2, "raven", "tarn", fixed([1, 1]))
    assert "raven_mechanical" not in st2.flags and st2.heroes["tarn"].hp == 9
    last = [e for e in st2.log if e.kind == "check"][-1]
    assert last.roll.values == [1, 1] and last.roll.success is False


def test_deterministic_with_seed():
    def play(seed):
        st, _ = new("free")
        for cid in ["campfire", "raven", "to_door", "lock", "lock", "lock", "lock"]:
            if cid not in [c.id for c in engine.available(SCN, st)]:
                break
            engine.choose(SCN, st, cid, "mira", seeded(seed))
        return st.model_dump()
    assert play(7) == play(7)
    assert play(7) != play(8) or play(7) == play(9)  # different seeds may (and usually do) diverge


def test_downed_hero_skipped_and_defeat_recovery():
    st, _ = new("turns")
    engine.choose(SCN, st, "to_door", "tarn", fixed())
    st.heroes["mira"].hp = 1
    engine.choose(SCN, st, "force", "mira", fixed([1, 1]))  # -2 -> 0
    assert st.heroes["mira"].hp == 0 and st.active == "tarn"
    engine.choose(SCN, st, "force", "tarn", fixed([1, 2]))
    assert st.active == "tarn"  # mira is down: the turn comes back
    with pytest.raises(EngineError) as e:
        engine.choose(SCN, st, "lock", "mira", fixed())
    assert e.value.code in ("hero_down", "not_your_turn")
    st.heroes["tarn"].hp = 2
    engine.choose(SCN, st, "force", "tarn", fixed([1, 1]))
    assert st.status == "defeated" and engine.available(SCN, st) == []
    with pytest.raises(EngineError):
        engine.choose(SCN, st, "lock", "tarn", fixed())
    out = engine.recover(SCN, st)
    assert st.status == "playing" and st.node_id == "yard" and st.defeats == 1
    # audit G1-03: recovery gives half HP even at a rest node (the full heal is for reaching it)
    assert st.heroes["tarn"].hp == 5 and st.heroes["mira"].hp == 4
    # ...and puts both heroes back on the checkpoint's starting places
    spawn = SCN.map["ruins"].tokens
    placed = {op.token: (op.x, op.y) for kind, op in out.ops if kind == "place"}
    assert placed == {h: (spawn[h].x, spawn[h].y) for h in ("tarn", "mira")}


def test_recover_half_hp_rounded_up_at_non_rest_checkpoint():
    st, _ = new("free")
    st.checkpoint = "door"  # synthetic: a checkpoint without rest
    st.status = "defeated"
    for h in st.heroes.values():
        h.hp = 0
    engine.recover(SCN, st)
    assert st.heroes["tarn"].hp == 5 and st.heroes["mira"].hp == 4


def test_items_use_and_give():
    st, _ = new("free")
    st.heroes["tarn"].hp = 3
    engine.give(SCN, st, "mira", "salve", "tarn")  # free action
    assert "salve" in st.heroes["tarn"].items
    engine.use_item(SCN, st, "tarn", "salve", None)
    assert st.heroes["tarn"].hp == 7 and "salve" not in st.heroes["tarn"].items
    with pytest.raises(EngineError) as e:
        engine.use_item(SCN, st, "tarn", "shield", None)
    assert e.value.code == "not_usable"
    st.heroes["mira"].items.append("tonic")
    engine.use_item(SCN, st, "mira", "tonic", "tarn")
    assert st.heroes["tarn"].hp == 10  # capped at max


def test_turns_mode_give_does_not_pass_turn():
    st, _ = new("turns")
    engine.give(SCN, st, "mira", "salve", "tarn")
    assert st.active == "tarn"


# --- scenario validation (G1.2) ----------------------------------------------------------------

def _broken(mutate):
    raw = copy.deepcopy(RAW)
    mutate(raw)
    with pytest.raises(ScenarioError) as e:
        parse_scenario(raw)
    return str(e.value)


def node(raw, nid):
    return next(n for n in raw["nodes"] if n["id"] == nid)


def test_broken_goto_names_the_path():
    msg = _broken(lambda r: node(r, "yard")["choices"][2]["effects"][-1].update(node="doorr"))
    assert "nodes[yard].choices[to_door].effects[3]" in msg and "doorr" in msg


@pytest.mark.parametrize("mutate,needle", [
    (lambda r: node(r, "yard")["choices"][0]["effects"][1].update(item="nope"), "предмет «nope»"),
    (lambda r: node(r, "door")["choices"][2]["requires"][0].update(flag="typo_flag"), "флаг «typo_flag»"),
    (lambda r: node(r, "hall")["on_enter"][0]["action"].update(region_id="attic"), "область «attic»"),
    (lambda r: node(r, "hall")["on_enter"][2].update(token="ghost"), "маркер «ghost»"),
    (lambda r: node(r, "hall").update(map="moon"), "карта «moon»"),
    (lambda r: r.update(start="nowhere"), "start"),
    (lambda r: r["maps"][0].update(image="missing"), "встроенная карта"),
    (lambda r: node(r, "door").update(choices=[]), "тупик"),
    (lambda r: [n.pop("ending", None) for n in r["nodes"]] and [n.setdefault("choices", [
        {"id": "x", "label": "x", "kind": "move", "effects": [{"do": "goto", "node": "yard"}]}]) for n in r["nodes"]],
     "концовки"),
    (lambda r: node(r, "hall")["on_enter"].append({"do": "map", "action": {"type": "blackout.on"}}), "blackout.on"),
    (lambda r: node(r, "yard")["choices"][2]["effects"].append({"do": "text", "text": "x"}), "последним"),
    (lambda r: r["nodes"].append(copy.deepcopy(node(r, "yard"))), "повторяющийся id"),
])
def test_broken_links_rejected(mutate, needle):
    assert needle in _broken(mutate)


def test_unknown_scenario():
    with pytest.raises(ScenarioError):
        load_scenario("../etc")


# --- content: reachability (G1.3) ----------------------------------------------------------------
# Exhaustive search over full states does not fit (one-time choices x flags x visited nodes
# explode combinatorially), so content is checked three complementary ways.

def _edges():
    from app.adventure.scenario import EGoto
    out = {}
    for n in SCN.nodes:
        out[n.id] = {e.node for c in n.choices for _, eff in c.branches() for e in eff if isinstance(e, EGoto)}
    return out


def test_graph_every_node_reachable_and_every_node_can_reach_an_ending():
    edges = _edges()
    seen, todo = {SCN.start}, [SCN.start]
    while todo:
        for m in edges[todo.pop()] - seen:
            seen.add(m)
            todo.append(m)
    assert seen == set(edges)
    ends = {n.id for n in SCN.nodes if n.ending}
    assert ends == {"end_light", "end_dark"}
    for nid in edges:
        reach, todo = {nid}, [nid]
        while todo:
            for m in edges[todo.pop()] - reach:
                reach.add(m)
                todo.append(m)
        assert reach & ends, f"{nid}: no ending reachable"


def _walk(steps, mode="free"):
    st, _ = engine.start(SCN, mode)
    for hero, cid, dice in steps:
        engine.choose(SCN, st, cid, hero, fixed(*dice))
    return st


WIN = [("mira", "to_door", []), ("mira", "lock", [[5, 5]]), ("mira", "down", []),
       ("mira", "shelves", [[4, 4]]), ("mira", "lamp", []), ("mira", "ask", []),
       ("mira", "show_chart", []), ("mira", "back", []), ("mira", "up", []), ("mira", "crank", []),
       ("tarn", "brace", [[4, 4]]), ("mira", "align", [[4, 4]]), ("mira", "signal", [])]


def test_scripted_good_ending():
    st = _walk(WIN)
    assert st.status == "ended" and st.ending == "end_light"


def test_scripted_bitter_ending_via_forced_door_and_stolen_crank():
    st = _walk([("tarn", "to_door", []), ("tarn", "force", [[6, 6]]), ("tarn", "hold", [[6, 5]]),
                ("mira", "down", []), ("mira", "lamp", []), ("mira", "steal", [[6, 5]]),
                ("mira", "back", []), ("mira", "up", []), ("mira", "crank", []),
                ("tarn", "brace", [[6, 5]]), ("mira", "douse", [])])
    assert st.ending == "end_dark"
    assert "velm_trust" not in st.flags


def test_turns_mode_walkthrough_alternates_heroes():
    order = ["tarn", "mira"]
    steps = [(order[i % 2], cid, dice) for i, (_, cid, dice) in enumerate(WIN)]
    st = _walk(steps, mode="turns")
    assert st.ending == "end_light"


@pytest.mark.parametrize("mode", ["turns", "free"])
def test_random_playthroughs_never_dead_end_and_cover_everything(mode):
    rnd = random.Random(20261215 if mode == "turns" else 1215)
    nodes, endings, defeats = set(), set(), 0
    for _ in range(600):
        st, _ = engine.start(SCN, mode)
        for _step in range(400):
            nodes.add(st.node_id)
            if st.status == "ended":
                endings.add(st.ending)
                break
            if st.status == "defeated":
                defeats += 1
                engine.recover(SCN, st)
                continue
            choices = engine.available(SCN, st)
            assert choices, f"dead end at {st.node_id}"
            able = [h for h, hs in st.heroes.items() if hs.hp > 0]
            hero = st.active if mode == "turns" else rnd.choice(able)
            assert hero in able
            engine.choose(SCN, st, rnd.choice(choices).id, hero,
                          lambda label, mod: ([rnd.randint(1, 6), rnd.randint(1, 6)], "r"))
    assert nodes == {n.id for n in SCN.nodes}
    assert endings == {"end_light", "end_dark"}
    assert defeats > 0  # the defeat -> recovery path is exercised too


# --- privacy of the player view ------------------------------------------------------------------

def test_view_leaks_no_future_nodes():
    st, _ = new()
    v = engine.view(SCN, st, 1).model_dump_json()
    for n in SCN.nodes:
        if n.id != "yard":
            assert n.text not in v and n.id not in json.loads(v)["node_title"]
            assert f'"{n.id}"' not in v
    # goto targets and flags never appear in a view
    assert "goto" not in v and "flags" not in v
    assert "raven_mechanical" not in v
