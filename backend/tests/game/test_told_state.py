"""The hill and the mill on the shared table: what a screen shows never runs ahead of the line being told, every stroke
and every end has one source, and a game loaded in the middle shows what it showed before."""
from __future__ import annotations

import json
from functools import lru_cache

import pytest

from app.game import stage
from app.game.narrative import told
from app.game.state import Playthrough
from app.game.views import gm_view, public_view
from game.spoon_party import CID, Party
from game.spoon_table import UP, WAYS, Table, body, shown, way

STROKES = [f"t:hill/t{n}#0" for n in range(2, 8)]
WITCHES = {"bucket", "pot", "w1", "w2", "w3", "w4", "w5"}


@lru_cache(maxsize=None)
def walked(name):
    return way(name)


def seventh(name):
    """The game at the very stroke that ends the rite: its first line is open, nothing of the end is read."""
    p = way(name, halt="lastring")
    while p.ref() not in ("t:hill/done7#0", "t:hill/brokea#0"):
        p.read()
    return p


# ------------------------------------------------------------------ the hill
def test_the_count_begins_with_the_call_and_the_first_round_has_no_stroke():
    p = walked("seven")
    assert p.at("o:sp.dlg.g.yav#start/hey#5")["look"] == () and p.at("o:sp.dlg.g.yav#start/hey#5")["score"] is None
    assert p.at("o:sp.dlg.g.yav#start/hey#6")["look"] == ("ritual",)
    assert p.at("t:hill/t1#0")["look"] == ("ritual",)
    assert [p.at(r)["look"] for r in STROKES] == [("ritual", f"struck{n}") for n in range(1, 7)]


@pytest.mark.parametrize("name, seventh", [("seven", "t:hill/done7#0"), ("stay", "t:hill/brokea#0"), ("leave", "t:hill/brokea#0"),
                                           ("washed", "t:hill/brokeb#0"), ("jerk", "t:hill/done7#0")])
def test_six_strokes_and_one_seventh_whatever_the_end(name, seventh):
    p = walked(name)
    lines = [r for r in p.heard("t:hill/") if r.endswith("#0") and r[7:].split("#")[0] in
             {f"t{n}" for n in range(1, 9)} | {"done7", "brokea", "brokeb"}]
    assert lines == ["t:hill/t1#0", *STROKES, seventh]
    assert p.heard(seventh) == [seventh]


def test_the_last_ring_and_the_jerk_of_the_thread_are_no_strokes():
    p = walked("jerk")
    assert p.heard("t:hill/t8") == [] and p.heard("t:hill/pulled1") == ["t:hill/pulled1#0"]
    assert p.at("t:hill/pulled1#0")["look"] == ("ritual", "struck6", "gold")        # six have sounded, the thread still holds
    order = p.heard("t:hill/")
    assert order.index("t:hill/pulled1#0") + 1 == order.index("t:hill/done7#0")


def test_the_thread_comes_after_the_first_stroke_and_goes_when_it_is_washed():
    p = walked("washed")
    order = p.heard()
    assert order.index("t:hill/gold#0") == order.index("t:hill/t2#0") + 1
    assert p.at("t:hill/t2#0")["look"] == ("ritual", "struck1") and p.at("t:hill/gold#0")["look"] == ("ritual", "struck1", "gold")
    assert p.at("o:sp.dlg.g.pot#on/wash#0")["look"] == ("ritual", "struck1")
    assert all("gold" not in f["now"]["look"] for f in walked("seven").frames)


def test_who_leaves_the_hill_and_where_the_way_opens_is_seen_when_it_is_told():
    p = walked("seven")
    for n in range(5):
        now = p.at(f"t:hill/done7#{n}")
        assert now["exits"] == frozenset() and {"kat", "mom", "yav"} <= now["who"], n
    assert p.now["who"] == WITCHES and p.now["exits"] == {"exit"} and p.now["look"] == ("over",)
    for name, last, who in (("stay", "t:hill/end1#1", {"kat", "mom", "yav"}), ("leave", "t:hill/end2#2", {"mom", "yav"})):
        p = walked(name)
        assert p.at("t:hill/brokea#2")["look"] == ("over",) and p.at("t:hill/brokea#3")["look"] == ("over", "fallen")
        assert p.at("t:hill/brokea#4")["exits"] == frozenset() and "kat" in p.at("t:hill/brokea#4")["who"]
        assert p.at(last) == p.now and p.now["who"] == WITCHES | who and p.now["exits"] == {"end"}


def test_the_two_ends_of_the_rite_look_alike_until_they_are_described():
    """The seventh stroke itself: the same picture, music, people, tasks and ways, whichever words come next."""
    a, b = walked("seven").at("t:hill/done7#0"), walked("stay").at("t:hill/brokea#0")
    assert a == b
    for name, first in (("seven", "t:hill/done7#0"), ("stay", "t:hill/brokea#0")):
        p = seventh(name)
        assert p.ref() == first
        view = shown(p.pt, p.ctx)
        news = [e.model_dump(mode="json") for e in p.logs if e.audience == "all"]
        sent = json.dumps([view["pause"], view["scene"], view["npcs"], view["exits"], view["quests"], news], ensure_ascii=False)
        coming = [x.text for x in stage.lines(body()).values() if x.ref.startswith(("t:hill/done7#", "t:hill/brokea#", "t:hill/end")) and x.ref != first]
        assert coming and not [t for t in coming if t in sent]
        assert not [f for f in ("seventh", "broken", "motherdead", "fin1", "fin2") if f in sent]


@pytest.mark.parametrize("stop, look", [("+t4", ("ritual",)), ("pot:knock", ("ritual", "struck3")), ("pot:call", ("ritual", "struck6"))])
def test_the_count_stands_after_a_load_in_the_middle(stop, look):
    p = way("stay", stop)
    before = shown(p.pt, p.ctx)
    assert tuple(before["scene"]["look"]) == look
    p.reload()
    assert shown(p.pt, p.ctx) == before
    done = walked("stay")
    rest = WAYS["stay"][2].split()
    p.walk(" ".join(rest[rest.index(stop):]))
    assert p.now == done.now and [r for r in p.heard("t:hill/t")] == [r for r in done.heard("t:hill/t")]


def test_a_load_between_two_lines_keeps_what_is_not_told_yet():
    p = seventh("leave")
    assert p.pt.pause is not None
    while p.pt.pause:
        before = shown(p.pt, p.ctx)
        p.reload()
        assert shown(p.pt, p.ctx) == before
        ref = p.ref()
        p.read()
        if ref == "t:hill/brokea#0":
            assert p.pt.flags["broken"] and p.pt.world["narrative"]["later"]            # the rules know, the table does not
    assert "later" not in p.pt.world["narrative"]
    assert p.now["exits"] == {"end"} and "kat" not in p.now["who"]


# ------------------------------------------------------------------ the mill
@pytest.mark.parametrize("flags, pair", [((), {"cat0", "fed0"}), (("catahead",), {"cat", "fed"})])
def test_the_pair_stands_in_one_place_from_the_first_line(flags, pair):
    p = Table("mill", *flags, everything=False)
    couples = [f["now"]["who"] & {"cat", "fed", "cat0", "fed0"} for f in p.frames]
    assert couples and all(c == pair for c in couples)
    assert p.now["who"] == pair | {"pool"}                      # the rest of the yard is still dark


def test_water_trunk_and_wheel_are_three_different_things():
    p = walked("bypass")
    assert p.at("o:sp.dlg.m.lever#start/hook#0")["look"] == ("drained",)
    assert p.at("o:sp.dlg.c8.gate#quiet/calm#0")["look"] == ("drained", "clear")         # the trunk is out, nothing turns
    assert p.at("o:sp.dlg.c8.gate#quiet/calm#0")["score"] is None
    assert p.at("t:mill/spin#0")["look"] == ("wheel",) and p.at("t:mill/spin#0")["score"] == "turning"
    q = walked("force")
    assert q.at("o:sp.dlg.c8.gate#work/force#0")["look"] == ("clear",) and q.at("t:mill/spin#0")["look"] == ("wheel",)
    for w in (p, q):
        assert w.at("t:mill/pay#4")["look"] == ("wheel",) and not w.at("t:mill/pay#4")["exits"]
        assert w.now["look"] == ("wheel", "free", "calm") and w.now["exits"] == {"end", "end2"} and {"mom", "cat", "fed"} <= w.now["who"]


@pytest.mark.parametrize("name, look, gone, last", [
    ("serve_k", ("jammed",), {"cat"}, "t:mill/e7#3"), ("serve_f", ("drained", "jammed"), {"fed"}, "t:mill/e8#9"),
    ("serve_both", ("jammed",), {"cat", "fed"}, "t:mill/e9#11")])
def test_a_jammed_wheel_does_not_say_who_will_stay(name, look, gone, last):
    p = walked(name)
    assert p.at("t:mill/jam#0")["look"] == look and p.at("t:mill/jam#5")["look"] == look
    for ref in p.heard("t:mill/"):
        if ref != last:
            assert not p.at(ref)["exits"], ref
        if ref.startswith(("t:mill/jam", "t:mill/e")) and ref != last:
            assert {"cat", "fed", "mom"} <= p.at(ref)["who"], ref
    assert p.now["look"] == (*look, "free") and p.now["who"] & {"cat", "fed", "mom"} == {"cat", "fed", "mom"} - gone
    assert p.now["exits"] == {"end", "end2"}


def test_the_mother_is_one_figure_and_the_lid_opens_with_its_line():
    p = walked("loop")
    push = "o:sp.dlg.m.mom#start/push#0"
    assert all(("mom" in f["now"]["who"]) != (f["now"]["foes"] > 0) for f in p.frames
               if f["ref"] is None or f["ref"] == push or not f["ref"].startswith(("q:", "o:", "d:")) if "fallen" not in f["now"]["look"])
    assert p.at(push)["foes"] == 1 and "mom" not in p.at(push)["who"]
    assert [p.at(f"q:sp.q.wolf#{n}")["look"] for n in range(4)] == [(), (), (), ("fallen",)]


def test_a_freed_thread_alone_does_not_name_the_end():
    ends = {n: walked(n).now for n in ("bypass", "force", "serve_k", "serve_f", "serve_both", "loop", "hair")}
    assert ends["loop"]["look"] == ("fallen", "free", "easing") and ends["loop"]["exits"] == {"end2"}
    assert ends["hair"]["look"] == ("fallen", "undone") and ends["hair"]["exits"] == {"end", "end2"}
    assert "cat" in ends["loop"]["who"] and "cat" not in ends["hair"]["who"]
    pictures = [(e["look"], e["who"]) for n, e in ends.items() if n != "force"]
    assert len(set(pictures)) == len(pictures)
    assert sum("free" in e["look"] for e in ends.values()) == 6


# ------------------------------------------------------------------ one source, one start
def test_every_moment_starts_once_and_a_load_starts_nothing(tmp_path, monkeypatch):
    """Effects bound to the call, the round, the strokes and the ends: one start for each play of a line, none from the
    inner step ``t8``, none in the journal beside the line, none again after a load."""
    refs = ["o:sp.dlg.g.yav#start/hey#6", "t:hill/t1#0", *STROKES, "t:hill/done7#0", "t:hill/brokea#0", "t:hill/brokeb#0", "t:hill/gold#0",
            "t:hill/pulled1#0", "o:sp.dlg.g.pot#on/wash#0"]
    (tmp_path / CID).mkdir()
    (tmp_path / CID / "stage.json").write_text(json.dumps(
        {"schema": stage.STAGE_SCHEMA, "campaign": CID, "fixture": True,
         "cues": {r: [{"id": "go", "fx": "x", "at": "hill/pot"}] for r in refs}}), encoding="utf-8")
    monkeypatch.setenv(stage.ENV_DIR, str(tmp_path))
    stage._packs.clear()
    try:
        p = way("jerk")
        starts = {}
        for f in p.frames:
            if (f["view"]["pause"] or {}).get("cues"):
                starts.setdefault(f["ref"], set()).add(f["play"])
        assert {r: len(s) for r, s in starts.items()} == {r: 1 for r in p.heard() if r in refs}
        assert len([r for r in starts if r in STROKES or r == "t:hill/done7#0"]) == 7
        raw = [e.model_dump(mode="json") for e in p.logs]
        out = stage.dress_log([], raw, shown(p.pt, p.ctx), json.loads(p.pt.model_dump_json()), body(), ["public"], None)
        assert not [e for e in out if e["kind"] == "cue"]
        p = way("jerk", "pot:knock")
        play = p.frames[-1]["play"]
        p.reload()
        assert play is None and not (shown(p.pt, p.ctx)["pause"] or {}).get("cues")
    finally:
        stage._packs.clear()


def test_the_effect_of_a_leaving_figure_still_has_its_place(tmp_path, monkeypatch):
    """The one who goes is on the table while the line tells of it: an effect bound to that figure is not lost."""
    (tmp_path / CID).mkdir()
    (tmp_path / CID / "stage.json").write_text(json.dumps(
        {"schema": stage.STAGE_SCHEMA, "campaign": CID, "fixture": True,
         "cues": {"t:hill/done7#1": [{"id": "go", "fx": "x", "at": "hill/mom"}]}}), encoding="utf-8")
    monkeypatch.setenv(stage.ENV_DIR, str(tmp_path))
    stage._packs.clear()
    try:
        p = way("seven")
        assert [f["view"]["pause"]["cues"] for f in p.frames if f["ref"] == "t:hill/done7#1"] == [
            [{"id": "go", "at": "hill.mom", "x": 7, "y": 2, "fx": "x", "delay_ms": 0, "volume": 1.0}]]
    finally:
        stage._packs.clear()


# ------------------------------------------------------------------ the projection itself
def test_the_rules_the_gm_and_old_saves_keep_the_real_state():
    p = seventh("seven")
    assert p.pt.flags["seventh"] and p.contact("kat") is not None and p.contact("kat").pos.scene != "hill"
    gm = gm_view(p.pt, p.ctx)
    assert "hill.kat" not in {c["id"] for c in gm["npcs"]} and any(e["condition_met"] for e in gm["exits"])
    seen = told(p.pt)
    assert seen is not p.pt and not seen.flags.get("seventh") and p.pt.flags["seventh"]
    old = json.loads(p.pt.model_dump_json())
    old["world"]["narrative"].pop("later")                      # a game saved by the build before
    old = Playthrough.model_validate(old)
    assert told(old) is old and "hill.kat" not in {c["id"] for c in public_view(old, p.ctx)["npcs"]}
    while p.pt.pause:
        p.read()
    assert told(p.pt) is p.pt


def test_the_journal_does_not_run_ahead_either():
    """«A new task: the dawn» says that the story is over: it is written when the last line opens, and never where from."""
    for name, last in (("stay", "t:hill/end1#1"), ("leave", "t:hill/end2#2"), ("loop", "o:sp.dlg.c8.knot#open/good#4"), ("serve_k", "t:mill/e7#3")):
        p = walked(name)
        line = next(e.seq for e in p.logs if e.kind == "narrative" and e.data.get("key") == stage.line_key(CID, last))
        dawn = next(e.seq for e in p.logs if e.kind == "quest_started" and e.data["quest"] == "sp.q.dawnway")
        assert dawn > line, name
        told_ = [e for e in shown(p.pt, p.ctx)["chronicle"] if e["kind"] == "quest_started"]
        assert told_ and all("origin" not in e["data"] for e in told_)


def test_the_sound_of_a_step_waits_for_its_line():
    """The jerk of the thread is read first; what is bound to the step with the seventh stroke does not sound over it."""
    p = walked("jerk")
    seq = {(e.kind, e.data.get("ref") or e.data.get("key")): e.seq for e in p.logs if e.kind in ("moment", "narrative")}
    line = seq["narrative", stage.line_key(CID, "t:hill/done7#0")]
    assert seq["narrative", stage.line_key(CID, "t:hill/pulled1#0")] < line < seq["moment", "t:hill/done7"]
    assert seq["moment", "t:hill/done7"] < seq["narrative", stage.line_key(CID, "t:hill/done7#1")]


def test_nothing_is_kept_while_nobody_waits_for_a_line():
    p = Party(1)
    assert told(p.pt) is p.pt and "later" not in (p.pt.world.get("narrative") or {})


def test_the_bear_is_one_figure_when_the_talk_fails():
    """Two lines, then the guard gives way to the enemy: until the second one is told he still sits in the passage."""
    p = Table("hill", *UP, "bearheard", "crowgone")
    p.step("guard:bluff1*")
    twice = [f["ref"] for f in p.frames if "guard" in f["now"]["who"] and f["now"]["foes"]]
    assert not twice and any(f["now"]["foes"] for f in p.frames)
