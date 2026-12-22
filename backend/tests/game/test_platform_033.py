"""0.3.3 platform slice for story authors: a conversation that goes on in the same window (U1), NPCs that leave or
fall silent (op ``npc_state``), a visible goal and exit after a flag (K8) and an ending without fog (K9)."""

import json

from app.game.dice import ScriptedRng
from app.game.engine import Actor, Tx, build_catalog
from app.game.state import Playthrough
from app.game.validate import validate_campaign
from app.game.views import hero_view, public_view
from app.game.world import Campaign
from app.game.world_systems import world_view_fragments

from .world_factory import gather, hero, kinds, make_world, map_def, must, npc, quest, refuse, scene, start

ANN, BOB = Actor.player("ann"), Actor.player("bob")


def opt(id_, **kw):
    return {"id": id_, "text": id_, **kw}


def flag(f):
    return {"op": "set_flag", "flag": f}


# look (free) -> force (a check) and turn (free, needs the look); every outcome has only «to the map»
CHEST = {"id": "dlg.chest", "kind": "dialogue", "name": "Chest", "universal": False, "start": "s", "nodes": [
    {"id": "s", "speaker": "Chest", "text": "A chest.", "audio": "snd.chest", "options": [
        opt("look", condition={"flag_absent": "seen"}, ops=[flag("seen")], next="seen"),
        opt("force", condition={"flag": "seen", "flag_absent": "open"}, check={"stat": "strength", "difficulty": "normal"},
            ops=[flag("open"), {"op": "give_item", "item": "pot.heal"}], next="won", fail_next="lost"),
        opt("turn", condition={"flag": "seen", "flag_absent": "turned"}, ops=[flag("turned")]),
        opt("wake", condition={"flag": "turned", "flag_absent": "awake"},
            ops=[flag("awake"), {"op": "spawn_encounter", "encounter": "enc.pair"}]),
        opt("map")]},
    {"id": "seen", "speaker": "Teller", "text": "Sharp teeth.", "options": [opt("map")]},
    {"id": "won", "speaker": "Teller", "text": "Open.", "options": [opt("map")]},
    {"id": "lost", "speaker": "Teller", "text": "Stuck.", "options": [opt("map")]}]}
PAIR = {"id": "enc.pair", "kind": "encounter", "name": "Pair", "members": [{"ref": "en.goblin", "count": 1}], "min_cells": 1}
BOX = {"id": "box", "ref": "npc.chest", "cell": {"x": 2, "y": 2}}


def chest_game(mode="solo", heroes=("ann",), rng=None, triggers=(), **kw):
    v = make_world([scene(placements=[BOX], triggers=list(triggers))],
                   extra_defs=[CHEST, PAIR, npc("npc.chest", ["dlg.chest"])], **kw)
    return start(v, [hero(h) for h in heroes], mode=mode, rng=rng)[:2]


def talk(pt, ctx, who="ann", **kw):
    return must(pt, ctx, {"type": "dialogue_start", "hero": who, "npc": "s1.box", **kw})[0]


def pick(pt, ctx, option, actor=None):
    s = pt.world["dialogue"]["active"]
    return must(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": option}, actor)


def shown(pt, who="ann"):
    d = world_view_fragments(pt, "hero", who)["dialogue"]
    return d and [o["id"] for o in d["options"] if o["available"]]


# ------------------------------------------------------------------ U1

def test_the_talk_goes_on_in_the_same_window_after_an_outcome():
    pt, ctx = chest_game()
    pt = talk(pt, ctx)
    first = pt.world["dialogue"]["active"]["id"]
    pt, _ = pick(pt, ctx, "look")
    assert shown(pt) == ["map", "@more"]                       # go on, or close it — the player decides
    pt, out = pick(pt, ctx, "@more")
    s = pt.world["dialogue"]["active"]
    assert s["id"] == first and s["node"] == "s" and shown(pt) == ["force", "turn", "map"]
    assert "audio" not in world_view_fragments(pt, "hero", "ann")["dialogue"]     # its first line is not spoken again
    pt, _ = pick(pt, ctx, "turn")                              # an answer without its own outcome text
    assert pt.flags["turned"] and shown(pt) == ["force", "wake", "map"]
    pt, _ = pick(pt, ctx, "map")
    assert pt.world["dialogue"]["active"] is None and not pt.turn.acted


def test_closing_after_the_outcome_is_still_the_players_right():
    pt, ctx = chest_game()
    pt = talk(pt, ctx)
    pt, _ = pick(pt, ctx, "look")
    pt, out = pick(pt, ctx, "map")
    assert pt.world["dialogue"]["active"] is None
    refuse(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 1, "option": "@more"}, "stale_choice")


def test_a_check_spends_the_turn_and_says_that_more_is_left():
    rng = ScriptedRng()
    pt, ctx = chest_game("no_gm", ("ann", "bob"), rng)
    pt = talk(pt, ctx)
    pt, _ = pick(pt, ctx, "look")
    pt, _ = pick(pt, ctx, "@more")
    rng.push(6, 6)
    pt, _ = pick(pt, ctx, "force")
    frag = world_view_fragments(pt, "hero", "ann")["dialogue"]
    assert frag["later"] and shown(pt) == ["map"]              # «turn» is open, but this turn is spent
    refuse(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 3, "option": "@more"}, "unknown_option")
    pt, out = pick(pt, ctx, "map")
    assert pt.turn.active == "bob" and pt.characters["ann"].inventory.count("pot.heal") == 1
    assert next(e for e in out.logs if e.kind == "dialogue_ended").data["later"]
    pt = pt.model_copy(deep=True)                              # the next visit: no second reward
    pt.turn.active = "ann"
    pt = talk(pt, ctx)
    assert shown(pt) == ["turn", "map"]


def test_more_belongs_to_the_speaker_and_to_nobody_else():
    pt, ctx = chest_game("no_gm", ("ann", "bob"))
    pt = talk(pt, ctx)
    pt, _ = pick(pt, ctx, "look", ANN)
    s = pt.world["dialogue"]["active"]
    refuse(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "@more"}, "forbidden", BOB)
    pt, _ = pick(pt, ctx, "@more", ANN)
    refuse(pt, ctx, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "@more"}, "stale_choice", ANN)


def test_a_started_fight_closes_the_conversation():
    pt, ctx = chest_game()
    pt = talk(pt, ctx)
    for o in ("look", "@more", "turn", "wake"):
        pt, _ = pick(pt, ctx, o)
    assert pt.world["dialogue"]["active"] is None and pt.combat


def test_a_private_talk_stays_private_when_it_goes_on():
    pt, ctx = chest_game("no_gm", ("ann", "bob"))
    pt = talk(pt, ctx, private=True)
    pt, _ = pick(pt, ctx, "look")
    pt, out = pick(pt, ctx, "@more")
    assert world_view_fragments(pt, "hero", "bob")["dialogue"] is None
    assert world_view_fragments(pt, "public")["dialogue"] is None
    assert all(e.audience == "hero:ann" for e in out.logs if e.kind.startswith("dialogue"))


def test_the_chronicle_keeps_the_words_of_the_answer():
    pt, ctx = chest_game()
    pt = talk(pt, ctx)
    pt, out = pick(pt, ctx, "look")
    assert next(e for e in out.logs if e.kind == "dialogue_choice").data["text"] == "look"
    assert next(c for c in pt.chronicle if c["kind"] == "dialogue_choice")["data"]["text"] == "look"


def test_a_later_visit_opens_with_another_line():
    later = {**CHEST, "id": "dlg.chest", "starts": [{"node": "won", "condition": {"flag": "turned"}},
                                                    {"node": "again", "condition": {"flag": "seen"}}],
             "nodes": [*CHEST["nodes"], {"id": "again", "speaker": "Chest", "text": "The teeth again.", "options": [
                 opt("turn", condition={"flag_absent": "turned"}, ops=[flag("turned")]), opt("map")]}]}
    v = make_world([scene(placements=[BOX])], extra_defs=[later, PAIR, npc("npc.chest", ["dlg.chest"])])
    pt, ctx = start(v, [hero("ann")], mode="solo")[:2]
    pt = talk(pt, ctx)
    assert pt.world["dialogue"]["active"]["node"] == "s"
    pt, _ = pick(pt, ctx, "look")
    pt, _ = pick(pt, ctx, "@more")                             # going on leads to the line that is right now
    assert pt.world["dialogue"]["active"]["node"] == "again" and shown(pt) == ["turn", "map"]
    pt, _ = pick(pt, ctx, "turn")
    assert pt.world["dialogue"]["active"] is None              # nothing further here
    pt = talk(pt, ctx)
    assert pt.world["dialogue"]["active"]["node"] == "won"
    codes = {i.code for i in validate_campaign(v.campaign, v.maps, build_catalog(v))}
    assert "dialogue_node_unreachable" not in codes


# ------------------------------------------------------------------ npc_state

def npc_trigger(f, state, **kw):
    return {"id": f"t.{f}", "source": "flag", "condition": {"flag": f}, "ops": [{"op": "npc_state", "npc": "box", "state": state, **kw}]}


def test_an_npc_leaves_falls_silent_and_returns():
    pt, ctx = chest_game(triggers=[npc_trigger("seen", "gone"), npc_trigger("back", "silent", icon="art.sleeping"),
                                   npc_trigger("up", "active")])
    pt = talk(pt, ctx)
    pt, _ = pick(pt, ctx, "look")
    assert shown(pt) == ["map"]                                # the partner has left: the outcome is read, nothing more
    pt, _ = pick(pt, ctx, "map")
    view = hero_view(pt, ctx, "ann")
    assert not view["npcs"] and not view["actions_by_hero"]["ann"]["characters"] and [2, 2] in view["legal_moves"]
    refuse(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.box"}, "unknown_target")
    pt = Playthrough.model_validate_json(pt.model_dump_json())           # a save keeps it

    def set_flag(pt, f):
        pt = pt.model_copy(deep=True)
        tx = Tx(pt, ctx)
        pt.flags[f] = True
        tx.emit("flag_set", flag=f, value=True)
        return pt
    pt = set_flag(pt, "back")
    view = hero_view(pt, ctx, "ann")
    assert [n["id"] for n in view["npcs"]] == ["s1.box"] and not view["actions_by_hero"]["ann"]["characters"]
    assert view["names"]["npc.chest"]["icon"] == "art.sleeping"
    refuse(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.box"}, "no_dialogue")
    pt = set_flag(pt, "up")
    assert talk(pt, ctx).world["dialogue"]["active"]


def test_an_npc_of_a_scene_not_yet_entered_is_gone_on_arrival():
    v = make_world([scene(placements=[BOX], triggers=[npc_trigger("seen", "gone", scene="s2")]),
                    scene("s2", placements=[{**BOX, "cell": {"x": 3, "y": 2}}])],
                   extra_defs=[CHEST, PAIR, npc("npc.chest", ["dlg.chest"])],
                   transitions=[{"id": "go", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}])
    pt, ctx = start(v, [hero("ann")], mode="solo")[:2]
    pt = talk(pt, ctx)
    for o in ("look", "map"):
        pt, _ = pick(pt, ctx, o)
    assert hero_view(pt, ctx, "ann")["npcs"]
    pt, _ = must(gather(pt, ctx, "go"), ctx, {"type": "travel", "hero": "ann", "transition": "go"})
    while pt.pause:
        pt, _ = must(pt, ctx, {"type": "ack", "hero": "ann", "pause": pt.pause.id, "proposal": pt.pause.data.get("proposal")})
    assert pt.scene == "s2" and not hero_view(pt, ctx, "ann")["npcs"]


def test_the_editor_reports_an_npc_that_is_not_there():
    v = make_world([scene(placements=[BOX], triggers=[npc_trigger("seen", "gone")])],
                   extra_defs=[CHEST, PAIR, npc("npc.chest", ["dlg.chest"])])

    def codes(camp):
        return {i.code for i in validate_campaign(Campaign.model_validate(camp), v.maps, build_catalog(v))}
    camp = json.loads(v.campaign.model_dump_json())
    assert "npc_state_target_missing" not in codes(camp)
    camp["scenes"][0]["triggers"][0]["ops"][0]["npc"] = "nobody"
    assert "npc_state_target_missing" in codes(camp)


# ------------------------------------------------------------------ K8 / K9 on the format that already exists

WIDE = ["." * 24] * 9
FULL = {"id": "all", "purpose": "area", "rects": [{"x": 0, "y": 0, "w": 24, "h": 9}]}


def far_exit_game():
    field = map_def("map.field", mask=WIDE, regions=[{"id": "way", "purpose": "area", "rects": [{"x": 18, "y": 0, "w": 6, "h": 5}]}])
    dawn = map_def("map.dawn", mask=WIDE, regions=[FULL])
    go = quest("q.gather", "visit", target=None, area="dawn", activation="trigger")
    go["objective"] = {"type": "visit", "area": "dawn", "count": 1}
    go["hint"] = "All to the north-east gate."
    v = make_world(
        [scene(map_id="map.field", placements=[BOX], triggers=[
            {"id": "t.way", "source": "flag", "condition": {"flag": "seen"},
             "ops": [{"op": "start_quest", "quest": "q.gather"}, {"op": "reveal_area", "area": "way"}]}]),
         scene("dawn", map_id="map.dawn", role="terminal", outcome="victory", placements=[{**BOX, "cell": {"x": 22, "y": 7}}],
               triggers=[{"id": "t.light", "source": "scene_enter", "ops": [{"op": "reveal_area", "area": "all"}]}])],
        extra_defs=[CHEST, PAIR, npc("npc.chest", ["dlg.chest"]), go], maps=[field, dawn],
        transitions=[{"id": "go", "from_scene": "s1", "from_point": "out", "to_scene": "dawn", "to_point": "in",
                      "condition": {"flag": "seen"}, "two_way": False}])
    return start(v, [hero("ann")], mode="solo")[:2]


def test_k8_the_goal_and_the_opened_exit_are_visible_from_afar():
    pt, ctx = far_exit_game()
    assert not hero_view(pt, ctx, "ann")["exits"]
    pt = talk(pt, ctx)
    pt, _ = pick(pt, ctx, "look")
    pt, _ = pick(pt, ctx, "map")
    view = hero_view(pt, ctx, "ann")
    q = next(q for q in view["quests"] if q["id"] == "q.gather")
    assert q["status"] == "active" and q["hint"] == "All to the north-east gate."
    e = next(e for e in view["exits"] if e["transition"] == "go")
    assert e["condition_met"] and (e["x"], e["y"]) == (23, 2) and view["actions_by_hero"]["ann"]["exits"]["go"]


def test_k9_the_ending_is_open_to_everybody_without_a_step():
    pt, ctx = far_exit_game()
    pt = talk(pt, ctx)
    pt, _ = pick(pt, ctx, "look")
    pt, _ = pick(pt, ctx, "map")
    pt, _ = must(gather(pt, ctx, "go"), ctx, {"type": "travel", "hero": "ann", "transition": "go"})
    while pt.pause:
        pt, _ = must(pt, ctx, {"type": "ack", "hero": "ann", "pause": pt.pause.id, "proposal": pt.pause.data.get("proposal")})
    assert pt.outcome == "victory" and pt.quests["q.gather"]["status"] == "done"
    view = public_view(pt, ctx)
    assert all(set(r) == {"1"} for r in view["scene"]["explored"]) and [n["id"] for n in view["npcs"]] == ["dawn.box"]


# ------------------------------------------------------------------ the score of the Seventh Spoon's new staging

def test_the_new_staging_has_its_own_score_and_the_first_edition_keeps_the_old_one():
    def score(sid, mid, **flags):
        v = make_world([scene(sid, mid)], maps=[map_def(mid)])
        pt, ctx = start(v, [hero("ann")], mode="solo")[:2]
        pt.campaign_id = "witches_spoon"
        pt.flags.update(flags)
        return public_view(pt, ctx)["scene"].get("score")

    new, old = "sp.map.hill.n33", "sp.map.hill"
    assert score("hill", new) is None and score("hill", new, alarm=True) == "alarm"
    assert score("hill", new, alarm=True, ritual=True) == "ritual"
    assert score("hill", new, alarm=True, access=True, ritual=True, resolved=True) is None
    assert score("hill", old, alarm=True, ritual=True) == "alarm"
    assert score("mill", "sp.map.mill.n33", wheel=True) == "turning"
    assert score("mill", "sp.map.mill.n33", wheel=True, free=True) == "quiet"
    assert score("mill", "sp.map.mill", wheel=True, free=True) is None
