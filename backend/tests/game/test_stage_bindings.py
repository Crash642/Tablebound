"""What a line is bound to (``app.game.stage``): by the place it is said in, by its words and by the shape of the map —
never by the words alone, by a file name or by «the nearest» older recording. All bindings here are test fixtures."""
from __future__ import annotations

import json

import pytest

from app.game import builtin_campaigns, stage
from app.game.effects import apply_ops
from app.game.engine import Tx
from app.game.views import gm_view, hero_view, public_view
from game.spoon_party import CID, Party
from game.spoon_party import edition as published

YARD, MOM = "t:mill/yard1#0", "o:sp.dlg.m.mom#start/amb1#0"          # the same words, two different readings


@pytest.fixture(scope="module")
def version():
    return published()


@pytest.fixture(scope="module")
def edition(version):
    return json.loads(version.model_dump_json())


@pytest.fixture
def staged(tmp_path, monkeypatch):
    """Write a test stage.json (and looks.json) that takes the place of the shipped one."""
    monkeypatch.setenv(stage.ENV_DIR, str(tmp_path))
    (tmp_path / CID).mkdir()

    def write(name="stage", **body):
        head = {"schema": f"tablebound.{name}/1", "campaign": CID, **({"fixture": True} if name == "stage" else {})}
        (tmp_path / CID / f"{name}.json").write_text(json.dumps(head | body), encoding="utf-8")
        stage._packs.clear()
        return stage.pack(CID)

    yield write
    stage._packs.clear()


def drive(version, n=1):
    return Party(n, read=False)


def lines_of(edition):
    return {x.ref: x for x in stage.lines(edition).values()}


def ops_of(version, ref):
    """The ops a name of a line points into."""
    base = ref.split("#")[0] if ref[0] == "t" else ref.rsplit("#", 1)[0]
    if ref[0] == "t":
        sid, tid = base[2:].split("/")
        s = next(s for s in version.campaign.scenes if s.id == sid)
        return base, list(next(t for t in s.triggers if t.id == tid).ops)
    did, _, rest = base[2:].partition("#")
    node, _, opt = rest.partition("/")
    from app.game.engine import build_catalog
    d = build_catalog(version).defs[did]
    o = next(o for n in d.nodes if n.id == node for o in n.options if o.id == opt.rstrip("!"))
    return base, list(o.fail_ops if opt.endswith("!") else o.ops)


def bound(edition, **audio):
    """The bindings as a workshop writes them: everything `stage keys` prints of the line stands in them."""
    ls, p = lines_of(edition), stage.pack(CID)
    return {ref: {"audio": a, "sha": stage.sha(ls[ref].text), "role": stage.role_of(p, ls[ref]), "locale": "ru", "scope": "open"}
            for ref, a in audio.items()}


def told(ctx, pt, edition, have, role="public", live=True):
    v = {"public": public_view, "gm": gm_view}[role](pt, ctx) if role != "hero" else hero_view(pt, ctx, "a")
    return stage.dress(v, json.loads(pt.model_dump_json()), edition, role, have)


def test_the_same_words_in_two_places_keep_their_own_voices_while_both_wait(version, edition, staged):
    staged(voice=bound(edition, **{YARD: "sp.v.yard", MOM: "sp.v.mom"}))
    assert lines_of(edition)[YARD].text == lines_of(edition)[MOM].text
    d = drive(version)
    d.pt.pause, d.pt.world["narrative"] = None, {}
    tx = Tx(d.pt, d.ctx)
    for ref in (YARD, MOM):
        base, ops = ops_of(version, ref)
        apply_ops(tx, [o for o in ops if o.op == "narrate"], d.hero("a"), None, "test", say=base)
    heard = []
    while d.pt.pause:
        p = told(d.ctx, d.pt, edition, {"sp.v.yard", "sp.v.mom"}, "gm")["pause"]
        heard.append((d.pt.pause.data["ref"], p["audio"], p["play"]))
        d.do({"type": "ack", "hero": "a", "pause": d.pt.pause.id})
    assert [(r, a) for r, a, _ in heard if r in (YARD, MOM)] == [(YARD, "sp.v.yard"), (MOM, "sp.v.mom")]
    assert len({x for *_, x in heard}) == len(heard)


def test_a_failed_answer_and_the_number_of_a_line_have_their_own_names(version, edition):
    fail = "o:sp.dlg.g.guard#start/bluff1!#1"
    base, ops = ops_of(version, fail)
    d = drive(version)
    d.pt.pause, d.pt.world["narrative"] = None, {}
    apply_ops(Tx(d.pt, d.ctx), [o for o in ops if o.op == "narrate"], d.hero("a"), None, "test", say=base)
    refs = []
    while d.pt.pause:
        refs.append(d.pt.pause.data["ref"])
        assert d.pt.pause.data["text"] == lines_of(edition)[refs[-1]].text
        d.do({"type": "ack", "hero": "a", "pause": d.pt.pause.id})
    assert refs[:2] == [fail[:-1] + "0", fail]


def test_every_line_of_the_campaign_has_one_name(edition):
    names = [x.ref for x in stage._walk(edition)]
    assert len(names) == len(set(names)) == len(stage.lines(edition))
    assert {r[0] for r in names} == set("adtoqew")


def test_a_recording_sounds_only_with_its_own_words_and_its_own_file(edition, staged):
    x = lines_of(edition)["d:sp.dlg.c1.fed#many"]                   # published with a recording of its own
    ref, own = x.ref, x.audio
    p = staged(voice=bound(edition, **{ref: "sp.v.new"}))
    assert stage.voice_of(p, x, {"sp.v.new", own}) == ("sp.v.new", "bound")
    assert stage.voice_of(p, x, {own}) == (None, "missing")          # the old one is not played instead
    y = x._replace(text=x.text + " Ещё слово.")
    assert stage.voice_of(p, y, {"sp.v.new", own}) == (None, "stale")
    assert stage.voice_of(p, y._replace(audio=None), {"sp.v.new", own}) == (None, "stale")
    # an older edition keeps its own words, and the recording that says exactly them
    old = staged(voice={ref: {"audio": "sp.v.new", "sha": "0" * 64}})
    assert stage.voice_of(old, x, {"sp.v.new", own}) == (own, "own")
    assert stage.voice_of(staged(text_only=[ref]), x, {own}) == (None, "text_only")


def test_a_line_said_again_is_silent_and_the_next_time_is_a_new_one(version, edition, staged):
    ref = "d:sp.dlg.c1.fed#start"
    staged(voice=bound(edition, **{ref: "sp.v.new"}), cues={ref: [{"id": "c", "sound": "sp.s.iron1"}]})
    d = drive(version)
    d.settle()
    fed = next(c for c in d.pt.characters.values() if c.ref == "sp.npc.c1.fed")
    d.goto("a", fed.pos.cell(), near=True)
    have = {"sp.v.new", "sp.s.iron1"}
    plays = []
    for _ in range(2):
        d.act("a", {"type": "dialogue_start", "hero": "a", "npc": fed.id})
        v = told(d.ctx, d.pt, edition, have)["world"]["dialogue"]
        assert v["audio"] == "sp.v.new" and [c["sound"] for c in v["cues"]] == ["sp.s.iron1"]
        assert told(d.ctx, d.pt, edition, have)["world"]["dialogue"]["play"] == v["play"]        # the same packet twice
        plays.append(v["play"])
        d.do({"type": "dialogue_leave", "session": d.dialogue()["id"]})
    assert plays[0] != plays[1]
    d.act("a", {"type": "dialogue_start", "hero": "a", "npc": fed.id})
    from app.game.dialogue import _go_on
    _go_on(Tx(d.pt, d.ctx), d.dialogue())
    v = told(d.ctx, d.pt, edition, have)["world"]["dialogue"]
    assert v["again"] and "audio" not in v and "cues" not in v and v["text"]


def test_a_talk_that_comes_back_to_other_first_words_says_them(version, edition, staged):
    """What the answer has done may change the first line: it has not been heard yet, so it is no repetition."""
    from app.game.dialogue import _go_on
    first, eve = "d:sp.dlg.c1.fed#start", "d:sp.dlg.c1.fed#eve"
    staged(voice=bound(edition, **{first: "sp.v.new", eve: "sp.v.eve"}), cues={eve: [{"id": "c", "sound": "sp.s.iron1"}]})
    d = drive(version)
    d.settle()
    fed = next(c for c in d.pt.characters.values() if c.ref == "sp.npc.c1.fed")
    d.goto("a", fed.pos.cell(), near=True)
    d.act("a", {"type": "dialogue_start", "hero": "a", "npc": fed.id})
    s = d.dialogue()
    assert s["node"] != "eve"
    talk = d.ctx.catalog.get("sp.dlg.c1.fed")
    d.pt.flags.update({f: True for f in next(x for x in talk.starts if x.node == "eve").condition.flags_all})
    have = {"sp.v.new", "sp.v.eve", "sp.s.iron1"}
    _go_on(Tx(d.pt, d.ctx), s)
    v = told(d.ctx, d.pt, edition, have)["world"]["dialogue"]
    assert s["node"] == "eve" and v["audio"] == "sp.v.eve" and [c["sound"] for c in v["cues"]] == ["sp.s.iron1"] and not v.get("again")
    _go_on(Tx(d.pt, d.ctx), s)
    v = told(d.ctx, d.pt, edition, have)["world"]["dialogue"]
    assert v["again"] and "audio" not in v and "cues" not in v


def test_after_a_loaded_save_the_same_moment_is_a_new_occurrence(version):
    d = drive(version)
    saved = d.pt.model_dump_json()
    plays = set()
    for command in ("one", "two"):
        pt = type(d.pt).model_validate_json(saved)
        from dataclasses import replace
        from app.game import engine
        out = engine.apply(pt, {"type": "ack", "hero": "a", "pause": pt.pause.id}, replace(d.ctx, command=command))
        plays.add(out.state.pause.data["play"])
    assert len(plays) == 2


def test_a_save_of_an_older_build_opens_and_speaks_only_what_it_can_prove(version, edition, staged):
    x = lines_of(edition)["d:sp.dlg.c1.fed#many"]
    staged()
    d = drive(version)
    d.pt.pause.data = {"key": "fair:sp.old", "scene": "fair", "text_id": "sp.old", "text": x.text, "audio": x.audio}
    d.pt.world["narrative"]["lines"] = {"fair:sp.old": x.audio, "fair:sp.n.next": None}
    d.pt.world["narrative"]["queue"] = ["fair:sp.n.next"]
    assert told(d.ctx, d.pt, edition, {x.audio})["pause"]["audio"] == x.audio
    d.pt.pause.data["text"] = "Другие слова."
    assert told(d.ctx, d.pt, edition, {x.audio})["pause"]["audio"] is None
    d.do({"type": "ack", "hero": "a", "pause": d.pt.pause.id})
    assert d.pt.pause.data["text_id"] == "sp.n.next" and d.pt.pause.data["ref"] is None
    assert "key" not in told(d.ctx, d.pt, edition, set())["pause"]


def test_players_see_no_name_of_a_line_an_answer_or_a_node(version, edition, staged):
    ref = "d:sp.dlg.c1.fed#start"
    staged(voice=bound(edition, **{ref: "sp.v.new"}))
    d = drive(version)
    d.settle()
    fed = next(c for c in d.pt.characters.values() if c.ref == "sp.npc.c1.fed")
    d.goto("a", fed.pos.cell(), near=True)
    d.act("a", {"type": "dialogue_start", "hero": "a", "npc": fed.id})
    names = {o["id"] for o in d.dialogue()["render"]["options"]}
    assert "knock" in names
    for role in ("public", "hero"):
        v = told(d.ctx, d.pt, edition, {"sp.v.new"}, role)
        assert {o["id"] for o in v["world"]["dialogue"]["options"]} == {f"~{i}" for i in range(1, len(names) + 1)}
        assert "ref" not in v["world"]["dialogue"]
        assert v["world"]["dialogue"]["key"].startswith("l.") and "knock" not in json.dumps(v)
    assert told(d.ctx, d.pt, edition, {"sp.v.new"}, "gm")["world"]["dialogue"]["ref"] == ref
    s, i = d.dialogue(), [o["id"] for o in d.dialogue()["render"]["options"]].index("knock") + 1
    d.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": f"~{i}"})     # and the answer works
    assert d.dialogue()["node"].startswith("knock_")
    raw = [e.model_dump(mode="json") for e in d.logs]
    shown = json.dumps(stage.dress_log([e for e in raw if e["audience"] == "all"], raw, {}, {}, edition, ["public"], set(), False))
    shown += json.dumps(told(d.ctx, d.pt, edition, set())["chronicle"])
    assert "dialogue_choice" in shown and "knock" not in shown and "o:sp.dlg" not in shown


def test_a_cue_comes_only_with_a_source_the_viewer_sees(version, edition, staged):
    ref = "t:fair/open#0"
    geo = stage.pack(CID).looks["fair"].geometry
    cues = [{"id": "seen", "fx": "x", "at": "fair/fed"}, {"id": "hidden", "sound": "sp.s.iron1", "fx": "x", "at": "fair/ser1"},
            {"id": "heard", "sound": "sp.s.iron1", "fx": "x", "at": "fair/ser1", "heard": True},
            {"id": "far", "fx": "x", "cell": [0, 0]}, {"id": "other", "sound": "sp.s.iron1", "at": "wood/owl"}]
    staged(cues={ref: cues}, scenes={"fair": {"geometry": geo}})
    d = drive(version)
    sc = d.pt.scenes["fair"]
    sc.explored[0] = "0" * len(sc.explored[0])
    ids = {c["id"]: c for c in told(d.ctx, d.pt, edition, {"sp.s.iron1"})["pause"]["cues"]}
    assert set(ids) == {"seen", "heard"}
    assert ids["seen"]["at"] == "fair.fed" and "x" not in ids["heard"] and "fx" not in ids["heard"] and "at" not in ids["heard"]


def test_a_look_follows_the_flags_and_the_shape_of_the_map(version, edition, staged):
    geo = stage.pack(CID).looks["fair"].geometry
    lamp = {"art": "sp.art.dish", "cells": [[11, 2]]}
    body = {"geometry": geo, "base": {"light": "day", "music": "sp.s.fair", "image": "sp.art.bg", "pieces": {
        "lamp": lamp, "barrel": {"art": "sp.art.dish", "at": "fed", "ref": "sp.npc.c1.fed"},
        "ghost": {"art": "sp.art.dish", "at": "fed", "ref": "sp.npc.c1.ost"}}},
        "looks": {"evening": {"light": "dusk", "fade_ms": 900, "music": "sp.s.none", "pieces": {"lamp": None}}}}
    staged(scenes={"fair": body})
    d = drive(version)
    have = {"sp.art.dish", "sp.s.fair", "sp.art.bg"}
    assert {p["id"] for p in told(d.ctx, d.pt, edition, have)["scene"]["stage"]["pieces"]} == {"barrel"}      # not seen yet
    d.pt.scenes["fair"].explored = ["1" * len(r) for r in d.pt.scenes["fair"].explored]
    sc = told(d.ctx, d.pt, edition, have)["scene"]
    assert sc["look"] == [] and sc["stage"]["light"] == "day" and sc["image"] == "sp.art.bg"
    assert {p["id"] for p in sc["stage"]["pieces"]} == {"lamp", "barrel"}
    d.pt.flags["evening"] = True
    sc = told(d.ctx, d.pt, edition, have)["scene"]
    assert sc["look"] == ["evening"] and (sc["stage"]["light"], sc["stage"]["fade_ms"]) == ("dusk", 900)
    assert sc["stage"]["music"] == "sp.s.fair"                 # the file of the evening is not there: the day's goes on
    assert {p["id"] for p in sc["stage"]["pieces"]} == {"barrel"}
    body["geometry"] = "0" * 12                                # drawn for another map: nothing lies on wrong cells
    staged(scenes={"fair": body})
    d.pt.flags["evening"] = False
    sc = told(d.ctx, d.pt, edition, have)["scene"]
    assert sc["image"] != "sp.art.bg" and {p["id"] for p in sc["stage"]["pieces"]} == {"barrel"} and sc["stage"]["light"] == "day"


def test_a_strike_is_told_after_the_last_blow_too_and_a_scene_may_have_its_own(version, edition, staged):
    geo = stage.pack(CID).looks["fair"].geometry
    common = {"hit": [{"id": "h", "fx": "spark"}], "miss": [{"id": "m", "sound": "sp.s.iron1"}]}
    staged(events=common)
    d = drive(version)
    assert not d.pt.combat                       # the blow that ends a fight comes with a view without the fight
    sc = told(d.ctx, d.pt, edition, {"sp.s.iron1"})["scene"]["stage"]
    assert (sc["events"]["hit"][0]["fx"], sc["events"]["miss"][0]["sound"], sc["pieces"]) == ("spark", "sp.s.iron1", [])
    staged(events=common, scenes={"fair": {"geometry": geo, "events": {"hit": [{"id": "h", "fx": "wood_clack"}]}}})
    sc = told(d.ctx, d.pt, edition, {"sp.s.iron1"})["scene"]["stage"]
    assert sc["events"]["hit"][0]["fx"] == "wood_clack" and "miss" in sc["events"]


def test_without_the_files_of_the_stage_the_game_is_as_it_was(version, edition, staged, monkeypatch):
    staged("looks", scenes={}, text_only=[])
    d = drive(version)
    plain = public_view(d.pt, d.ctx)
    v = told(d.ctx, d.pt, edition, set())
    assert {k: x for k, x in v["scene"].items()} == plain["scene"]
    assert v["pause"]["text"] == plain["pause"]["text"] and v["pause"]["audio"] is None


def test_a_broken_entry_is_dropped_alone_and_a_foreign_schema_whole(edition, staged):
    good = bound(edition, **{"d:sp.dlg.c1.fed#start": "sp.v.new"})
    p = staged(voice=good | {"d:x#y": {"audio": "НЕТ", "sha": "1"}}, cues={"t:fair/open": [{"id": "a"}, {"id": "a"}, {"id": 5}]},
               scenes={"fair": {"base": {"light": "day", "ambience": ["lava"], "fade_ms": -1}}}, extra=1)
    assert set(p.voice) == set(good) and len(p.cues["t:fair/open"]) == 1
    assert p.scenes["fair"].base.light == "day" and p.scenes["fair"].base.ambience is None
    assert len(p.problems) == 6
    p = staged(schema="tablebound.stage/2", voice=good)
    assert not p.voice and "ignored" in p.problems[0]


def test_the_count_of_the_voices_is_of_lines_that_can_be_heard(edition, staged):
    ls = lines_of(edition)
    own = {x.audio for x in ls.values() if x.audio}
    c = stage.coverage(edition, own)
    said = [r for r, x in ls.items() if x.text.strip() and r not in stage.pack(CID).text_only and r[0] != "a"]
    assert c == {"voiced": sum(1 for r in said if ls[r].audio), "points": len(said), "state": "partial"} and c["voiced"] > 0
    assert any(r.startswith("t:") for r in said) and any(r.startswith("q:") for r in said) and any(r.startswith("e:") for r in said)
    assert stage.coverage(edition, set())["state"] == "none"                    # named, but the files are not there
    everything = bound(edition, **dict.fromkeys(said, "sp.v.all"))
    assert stage.coverage(edition, {"sp.v.all"})["state"] == "none"
    staged(voice=everything)
    assert stage.coverage(edition, {"sp.v.all"}) == {"voiced": 0, "points": len(said), "state": "none", "fixture": True}
    staged(voice=everything, fixture=False)
    assert stage.coverage(edition, {"sp.v.all"}) == {"voiced": len(said), "points": len(said), "state": "full"}


def test_the_shipped_files_agree_with_the_campaign():
    r = stage.verify(builtin_campaigns.CAMPAIGNS_DIR / CID)
    assert r["ok"], {k: v for k, v in r.items() if k not in ("coverage", "campaign")}


# ------------------------------------------------------------------ what cannot be proven stays silent

@pytest.fixture
def home(tmp_path, monkeypatch):
    """The campaign's own folder with another index of the recordings: a dict, a broken text or None (lost)."""
    real = builtin_campaigns.CAMPAIGNS_DIR / CID
    index = json.loads((real / "media" / "voice_index.json").read_text(encoding="utf-8"))

    def write(kind):
        at = tmp_path / f"home-{kind}" / CID
        (at / "media").mkdir(parents=True)
        for f in ("campaign.json", "looks.json", "roles.json"):
            (at / f).write_bytes((real / f).read_bytes())
        body = {"whole": json.dumps(index), "broken": '{"sp.v.', "list": "[]", "lost": None,
                "holes": json.dumps({k: None for k in index})}[kind]
        if body is not None:
            (at / "media" / "voice_index.json").write_text(body, encoding="utf-8")
        monkeypatch.setattr(builtin_campaigns, "CAMPAIGNS_DIR", at.parent)
        stage._packs.clear()
        return stage.pack(CID)

    yield write
    stage._packs.clear()


@pytest.mark.parametrize("kind", ["whole", "lost", "broken", "list", "holes"])
def test_a_recording_of_the_edition_sounds_only_while_the_index_proves_its_words(edition, home, kind):
    p, x = home(kind), lines_of(edition)["d:sp.dlg.c1.fed#many"]
    same, changed, gone = (stage.voice_of(p, y, have) for y, have in (
        (x, {x.audio}), (x._replace(text=x.text + " Ещё слово."), {x.audio}), (x, set())))
    assert changed[0] is None and gone[0] is None
    assert same == ((x.audio, "own") if kind == "whole" else (None, "stale" if kind == "holes" else "unproven"))
    # a binding of stage.json carries the fingerprint itself and needs no index
    p.voice[x.ref] = stage.Voice(**bound(edition, **{x.ref: "sp.v.new"})[x.ref])
    assert stage.voice_of(p, x, {"sp.v.new"}) == ("sp.v.new", "bound")


@pytest.mark.parametrize("kind", ["whole", "lost", "broken"])
def test_a_party_goes_on_as_text_when_the_index_is_lost(version, edition, home, kind):
    home(kind)
    x = lines_of(edition)["d:sp.dlg.c1.fed#many"]                   # published with a recording of its own
    d = drive(version)
    base = {"key": "k", "scene": "fair", "text_id": "sp.old", "text": x.text, "audio": x.audio}
    for data in (base | {"ref": x.ref, "play": "n1"}, base):        # opened now, and saved by an older build
        d.pt.pause.data = data
        v = told(d.ctx, d.pt, edition, {x.audio})
        assert v["pause"]["text"] == x.text and v["pause"]["audio"] == (x.audio if kind == "whole" else None)
    assert stage.coverage(edition, {x.audio})["voiced"] == (1 if kind == "whole" else 0)


@pytest.mark.parametrize("scope", ["common", "scene"])
def test_the_events_of_a_scene_are_checked_like_the_common_ones(edition, tmp_path, scope):
    folder = builtin_campaigns.CAMPAIGNS_DIR / CID
    have = json.loads((folder / "media" / "asset_manifest.json").read_text(encoding="utf-8"))["assets"]
    sound = next(a["id"] for a in have if a["id"].startswith("sp.s."))
    shape = stage.geometry(stage._scene_map(edition, "fair")[1])
    spot = next(p["id"] for p in stage._scene_map(edition, "fair")[0]["placements"])

    def check(**cue):
        ev = {"hit": [{"id": "probe", **cue}]}
        body = {"events": ev} if scope == "common" else {"scenes": {"fair": {"geometry": shape, "events": ev}}}
        (tmp_path / "stage.json").write_text(json.dumps({"schema": stage.STAGE_SCHEMA, "campaign": CID, **body}), encoding="utf-8")
        return stage.verify(folder, tmp_path)

    where = "event hit/probe" if scope == "common" else "scene fair event hit/probe"
    good = check(sound=sound, at=f"fair/{spot}")
    assert good["ok"], good
    bad = check(sound="sp.s.never", at="fair/nowhere")
    assert not bad["ok"] and bad["missing_assets"] == ["sp.s.never"] and bad["missing_at"] == {"sp.s.never": [where]}
    assert bad["places"] == [f"{where}: no placement fair/nowhere"]
    if scope == "scene":                          # a place of another scene is never seen from this one
        other = next(p["id"] for p in stage._scene_map(edition, "wood")[0]["placements"])
        assert check(sound=sound, at=f"wood/{other}")["places"] == [f"{where}: wood/{other} is not in this scene"]
