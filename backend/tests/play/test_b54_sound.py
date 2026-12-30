"""B5.4: the finished sound of the campaign. One voice of a role: a line sounds out of the set that is on or stays text, whatever
older recording there is. One window of this computer sounds, what was said is not said again, a paired device and a talk closed from
the room get nothing of it. The sets here are made in the test; the real one is looked at by ``tools/scene/witches_audio.py check``."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import struct
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import config
from app.game import builtin_campaigns, soundpack, stage
from app.game.engine import Tx
from app.game.effects import apply_ops
from app.game.views import hero_view, public_view
from app.play.principal import PlayPrincipal
from app.store import media
from game.spoon_party import CID, Party
from game.spoon_party import edition as published
from play.test_stage_play import P, PC, Socket, begin, spoon, view  # noqa: F401

OWN = ("d:sp.dlg.c1.fed#many", "d:sp.dlg.c1.fed#hands_0", "d:sp.dlg.c1.fed#hands2_0", "d:sp.dlg.c7.well#call_0")     # the edition carries recordings of these
OPEN = "t:fair/open#0"
YARD, MOM = "t:mill/yard1#0", "o:sp.dlg.m.mom#start/amb1#0"
YARD2, YARD3, MOM2 = "t:mill/yard2#0", "t:mill/yard3#0", "o:sp.dlg.m.mom#start/amb2#0"
TEXT_ONLY = "a:sp.pr.w.wolves"


def wav(n: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(struct.pack("<240h", *((n * 37 + i * 91) % 9000 - 4500 for i in range(240))))
    return out.getvalue()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.fixture
def sets(tmp_path, monkeypatch):
    """``make(name, refs, change=…)`` writes a version, ``on(name)`` switches it on. ``refs``: {line: number of its sound}."""
    cv = json.loads(published().model_dump_json())
    ls = {x.ref: x for x in stage.lines(cv).values()}
    root = tmp_path / "audio"

    def make(name, refs, change=None, edition=None, sums=None):
        home = root / "packs" / name
        (home / "files").mkdir(parents=True)
        p, files, voice = stage.pack(CID), {}, {}

        def take(n):
            b = wav(n)
            (home / "files" / f"{_sha(b)}.wav").write_bytes(b)
            files["sx." + _sha(b)[:16]] = {"sha": _sha(b)}
            return "sx." + _sha(b)[:16], _sha(b)

        for ref, n in refs.items():
            a, h = take(n)
            voice[ref] = {"audio": a, "sha": stage.sha(ls[ref].text), "role": stage.role_of(p, ls[ref]), "locale": "ru", "scope": "open",
                          "audio_sha": h, "gain_db": 1.5, "seconds": 0.01, "closed_talk": True} | (change or {}).get(ref, {})
        hit, bed, tune = take(900)[0], take(901)[0], take(902)[0]
        d = {"schema": soundpack.SCHEMA, "id": name, "campaign": CID, "edition": edition or cv["content_hash"], "files": files, "voice": voice,
             "sfx": {"hit": {"audio": hit, "onset_ms": 4, "seconds": 0.01}},
             "beds": {"wind": {"audio": bed, "seconds": 0.01, "fade_out_ms": 200, "loop": True, "end": 240}},
             "music": {"tune": {"audio": tune, "seconds": 0.01, "fade_out_ms": 300, "loop": False}},
             "codes": {"fair.x": {"phases": {"hit": {"layers": [{"bus": "sfx", "key": "hit", "use": ["hit"], "delay_ms": 0, "gain_db": -3}]}, "still": {"layers": []}}},
                       "skill.y": {"phases": {"cast": {"layers": [{"bus": "sfx", "key": "hit", "use": ["hit"], "delay_ms": 0, "gain_db": 0}]}}}},
             "rules": {"controls": {}, "ritual": {"chant_gain_db": {"1": 0}}}, "duck": {}, "output": {}}
        (home / "pack.json").write_text(json.dumps(d), encoding="utf-8")
        return home

    def on(name, **more):
        root.mkdir(exist_ok=True)
        (root / "active.json").write_text(json.dumps({"schema": soundpack.POINTER, "pack": name} | more), encoding="utf-8")

    def restart():
        soundpack._pins.clear(), soundpack._packs.clear()

    monkeypatch.setenv(soundpack.ENV, str(root))
    restart()
    yield SimpleNamespace(make=make, on=on, restart=restart, root=root, cv=cv, lines=ls)
    restart()


def heard(s, ref, have=None):
    p = soundpack.active(CID)
    return stage.pack_voice(stage.pack(CID), s.lines[ref], p)


# ------------------------------------------------------------------ one voice of a role

@pytest.mark.parametrize("ref", OWN)
def test_a_line_with_an_embedded_recording_sounds_out_of_the_set_or_not_at_all(sets, ref):
    """The reproduction of the kit's stage-probe on the real edition: without a set the old recording is heard, with one never."""
    x, p = sets.lines[ref], stage.pack(CID)
    assert x.audio and stage.voice_of(p, x, {x.audio}) == (x.audio, "own")
    sets.make("whole", {ref: 1}), sets.on("whole")
    assert heard(sets, ref) == ("sx." + _sha(wav(1))[:16], "pack")
    for n, (change, why) in enumerate([({"role": "dun"}, "other_role"), ({"sha": "0" * 64}, "stale"), ({"locale": "en"}, "other_locale"), ({"scope": "personal"}, "scope")]):
        sets.make(f"bad{n}", {ref: 1}, {ref: change}), sets.on(f"bad{n}")
        assert heard(sets, ref) == (None, why)
    sets.make("without", {OPEN: 2}), sets.on("without")
    assert heard(sets, ref) == (None, "none")


@pytest.mark.parametrize("ref", OWN)
def test_a_lost_a_spoilt_and_a_replaced_file_is_silence(sets, ref):
    home = sets.make("whole", {ref: 1, OPEN: 2})
    sets.on("whole")
    f = home / "files" / f"{_sha(wav(1))}.wav"
    aid = heard(sets, ref)[0]
    assert soundpack.find(aid) == wav(1)
    f.write_bytes(wav(7))                                  # another sound under the old name, while the game runs
    assert soundpack.find(aid) is None and heard(sets, ref) == (None, "missing") and heard(sets, OPEN)[1] == "pack"
    sets.restart()
    assert heard(sets, ref) == (None, "missing") and heard(sets, OPEN)[1] == "pack"
    f.write_bytes(wav(1)[:100])
    sets.restart()
    assert heard(sets, ref) == (None, "missing")
    f.unlink()
    sets.restart()
    assert heard(sets, ref) == (None, "missing")


def test_a_set_of_another_edition_or_an_unreadable_one_leaves_the_text_and_no_older_voice(sets, spoon, monkeypatch):
    x = sets.lines[OWN[0]]
    monkeypatch.setattr(media, "available_ids", lambda store: frozenset({x.audio}))
    sets.make("other", {OPEN: 1}, edition="f" * 64), sets.on("other")
    pid, _ = begin(spoon, "solo", 1)
    v = view(spoon.pc, pid)
    assert v["sound"] == {"pack": "other", "silent": True} and v["pause"]["audio"] is None and v["pause"]["text"]
    assert stage.coverage(sets.cv, {x.audio})["voiced"] == 0


def test_the_desktop_build_finds_the_scenes_and_the_sound_it_brings(sets, spoon, monkeypatch, tmp_path):
    """Nobody names a folder there: what lies beside the program is taken, and a named one still goes first."""
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    home = tmp_path / "program"
    shutil.copytree(sets.root, home / "sound")
    (home / "stage" / CID).mkdir(parents=True)
    (home / "stage" / CID / "sounds.json").write_text(json.dumps({"schema": stage.SOUNDS_SCHEMA, "campaign": CID, "fights": {"sp.enemy.wolves": "pack"}}), encoding="utf-8")
    monkeypatch.delenv(stage.ENV_DIR, raising=False), monkeypatch.delenv(soundpack.ENV)
    monkeypatch.setattr(config, "REPO_ROOT", home)
    stage._packs.clear()
    assert soundpack.active(CID) is None and not stage.pack(CID).fights                   # the sources: nobody has named anything
    monkeypatch.setattr(config, "FROZEN", True)
    assert soundpack.active(CID).id == "whole" and soundpack.root_now() == home / "sound" and stage.pack(CID).fights
    monkeypatch.setenv(soundpack.ENV, str(sets.root))
    assert soundpack.root_now() == sets.root


def test_a_game_keeps_its_set_until_it_is_taken_back(sets, spoon):
    sets.make("one", {OPEN: 1}), sets.make("two", {OPEN: 2}), sets.on("one")
    a, b = ("sx." + _sha(wav(n))[:16] for n in (1, 2))
    old, _ = begin(spoon, "solo", 1)
    assert view(spoon.pc, old)["pause"]["audio"] == a
    sets.on("two")
    new, _ = begin(spoon, "solo", 1)
    for _ in range(2):                                     # now and after a restart
        assert view(spoon.pc, old)["pause"]["audio"] == a and view(spoon.pc, new)["pause"]["audio"] == b
        assert spoon.pc.get(f"/api/v2/media/{a}").content == wav(1) and spoon.pc.get(f"/api/v2/media/{b}").content == wav(2)
        sets.restart()
    view(spoon.pc, new), sets.on("one", withdrawn=["two"])
    assert view(spoon.pc, new)["pause"]["audio"] == b      # not in the middle of an evening
    sets.restart()
    assert view(spoon.pc, new)["pause"]["audio"] == view(spoon.pc, old)["pause"]["audio"] == a
    sets.on(None, withdrawn=["one", "two"]), sets.restart()
    v = view(spoon.pc, old)
    assert "sound" not in v and v["pause"]["audio"] is None
    shutil.rmtree(sets.root / "packs" / "one")             # gone from the disk: whole over to the one that is on
    sets.on("two"), sets.restart()
    assert view(spoon.pc, old)["pause"]["audio"] == b


# ------------------------------------------------------------------ who gets it

def test_only_a_screen_of_this_computer_gets_a_sound(sets, spoon):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    pid, devs = begin(spoon)
    v = view(spoon.pc, pid)
    aid = v["pause"]["audio"]
    assert v["pause"]["say"] == {"gain": 1.5, "s": 0.01} and v["sound"]["silent"] is False
    phone = view(spoon.lan, pid, devs[0][0])
    assert "sound" not in phone and phone["pause"]["audio"] is None and "sx." not in json.dumps(phone) and phone["pause"]["text"] == v["pause"]["text"]
    assert spoon.pc.get(f"/api/v2/media/{aid}").headers["content-type"] == "audio/wav"
    for h in ({}, devs[0][0]):
        assert spoon.lan.get(f"/api/v2/media/{aid}", headers=h).status_code in (401, 403, 404)
        assert spoon.lan.get(f"{P}/{pid}/sound", headers=h).status_code in (401, 403)
    common = spoon.pc.get(f"{P}/{pid}/sound").json()
    assert set(common["codes"]) == {"skill.y"} and "fair.x" not in json.dumps(common)       # the story is not told ahead


def dressed(sets, g, private=None, role="public"):
    v = {"public": public_view, "hero": lambda pt, c: hero_view(pt, c, "a")}[role](g.pt, g.ctx)
    return stage.dress(v, json.loads(g.pt.model_dump_json()), sets.cv, role, None, soundpack.active(CID), True)


@pytest.mark.parametrize("told, talk, n", [((YARD,), MOM, 1), ((YARD2, YARD3), MOM2, 2)])
def test_one_recording_of_two_places_asks_each_place_anew(sets, told, talk, n):
    """The same words stand in an open story and in a talk that may be closed: a fingerprint known already is no leave to sound."""
    sets.make("whole", {r: n for r in (*told, talk)}), sets.on("whole")
    aid = "sx." + _sha(wav(n))[:16]
    g = Party(2, read=False)
    g.pt.pause, g.pt.world["narrative"] = None, {}
    for ref in told:
        base = ref.split("#")[0]
        sid, tid = base[2:].split("/")
        ops = next(t for s in g.ctx.version.campaign.scenes if s.id == sid for t in s.triggers if t.id == tid).ops
        tx = Tx(g.pt, g.ctx)
        apply_ops(tx, [o for o in ops if o.op == "narrate"][:1], g.hero("a"), None, "test", say=base)
        assert dressed(sets, g)["pause"]["audio"] == aid
        g.pt.pause, g.pt.world["narrative"] = None, {}
    g.jump("mill", "sk0")
    node = {"id": "d.1", "dialogue": "sp.dlg.m.mom", "node": "start", "hero": "a", "npc": "x", "step": 1, "play": "p.1", "private": True, "again": False}
    v, state = {"world": {"dialogue": {"text": "…", "private": True}}}, json.loads(g.pt.model_dump_json())
    state["world"]["dialogue"] = {"active": node}
    stage.dress(v, state, sets.cv, "hero", None, soundpack.active(CID), True)
    assert "audio" not in v["world"]["dialogue"] and "sounds" not in v["world"]["dialogue"] and aid not in json.dumps(v)
    e = {"kind": "narrate", "seq": 5, "audience": "hero:a", "data": {"key": stage.line_key(CID, talk), "text": "…"}}
    kept = lambda who: stage.dress_log([dict(e, audience=who)], [], {}, state, sets.cv, ["public"], None, True, soundpack.active(CID), True)[0]["data"]  # noqa: E731
    assert "audio" not in kept("hero:a") and kept("all")["audio"] == aid


def test_what_stays_text_is_never_in_a_set_nor_heard(sets):
    ref = next(r for r in sets.lines if r[:2] == "a:")
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    s = soundpack.active(CID)
    s.voice[ref] = s.voice[OPEN]                           # even if somebody put it there
    assert stage.pack_voice(stage.pack(CID), sets.lines[ref], s) == (None, "text_only")


# ------------------------------------------------------------------ what belongs to a line and to a place

@pytest.fixture
def notes(tmp_path):
    def write(**d):
        (tmp_path / "stage" / CID / "sounds.json").write_text(json.dumps({"schema": stage.SOUNDS_SCHEMA, "campaign": CID} | d), encoding="utf-8")
        stage._packs.clear()
        return stage.pack(CID)
    return write


def test_the_sounds_of_a_line_come_with_the_line_and_those_of_a_state_when_it_holds(sets, spoon, notes):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    p = notes(lines={OPEN: [{"code": "fair.x", "phase": "hit", "at": 460, "from": "show", "cue": "a", "contact": True}, {"code": "fair.x", "phase": "still"},
                            {"music": "tune", "from": "after"}, {"code": "nobody.knows", "phase": "it"}]},
              air=[{"scene": "fair", "beds": ["wind"], "music": "tune"}],
              states=[{"scene": "fair", "when": {"all": ["serko"]}, "code": "fair.x", "phase": "hit", "does": "loop"}])
    assert not p.problems
    pid, devs = begin(spoon)
    v = view(spoon.pc, pid)
    a, still, tune = v["pause"]["sounds"]
    assert a["name"] == "fair.x/hit" and a["at"] == 460 and a["from"] == "show" and a["contact"] and a["layers"][0]["use"][0]["on"] == 4
    assert still["layers"] == [] and tune["music"]["key"] == "tune" and tune["from"] == "after"
    assert v["sound"]["beds"][0]["end"] == 240 and v["sound"]["music"]["of"] == "fair.0"
    assert v["sound"]["states"] == []                      # nobody is told that such a state can be
    assert "sounds" not in view(spoon.lan, pid, devs[0][0])["pause"]
    hero = next(iter(spoon.state(pid)["heroes"]))
    spoon.write_state(pid, lambda s: s["flags"].update(serko=True))
    assert hero and view(spoon.pc, pid)["sound"]["states"][0]["does"] == "loop"


def test_a_line_left_as_text_has_only_the_sound_of_its_picture(sets, spoon, notes):
    """The parts of the model are told in silence, yet everybody sees the wooden piece fall into its place; the answer of a hero and a
    sound that is not of the picture stay out."""
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    part, mine = "d:sp.dlg.b.model#pc", next(r for r in sets.lines if r[:2] == "a:")
    row = {"code": "fair.x", "phase": "hit", "at": 720, "from": "show", "cue": "b5.0"}
    p = notes(lines={part: [row, {"code": "fair.x", "phase": "hit"}], mine: [row]})
    s = soundpack.active(CID)
    got = stage._sounds(p, sets.lines[part], s, {}, {})
    assert [x["at"] for x in got] == [720] and got[0]["cue"] == "b5.0"
    assert stage._sounds(p, sets.lines[mine], s, {}, {}) == []


def test_a_recording_that_would_tell_what_is_not_so_gives_way_to_the_text(sets, spoon, notes):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    p, x, s = notes(text={OPEN: {"all": ["pout"]}}, lines={OPEN: [{"code": "fair.x", "phase": "hit"}]}), sets.lines[OPEN], soundpack.active(CID)
    for flags, voiced in (({}, True), ({"pout": True}, False)):
        d = {}
        stage._voice(d, p, x, None, stage.Ears(s, flags), {})
        assert ("audio" in d) is voiced and len(d["sounds"]) == 1


def test_a_beat_and_a_sign_are_named_only_while_they_are_to_be_seen(sets, spoon, notes):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    p = notes(states=[{"scene": "wood", "when": {"all": ["wheel"]}, "but": ["d:x#*"], "code": "fair.x", "phase": "hit", "does": "loop", "every": 549.2, "shift": 10, "gain": -9}],
              signs=[{"scene": "wood", "ref": "sp.obj.pit", "state": "triggered", "code": "fair.x", "phase": "hit"}, {"scene": "wood", "ref": "sp.npc.dun", "code": "fair.x", "phase": "hit"}])
    assert not p.problems
    s = soundpack.active(CID)
    state = {"scene": "wood", "flags": {"wheel": True}, "world": {"dialogue": {"active": None}}}
    pit = {"ref": "sp.obj.pit", "x": 6, "y": 10, "state": "armed"}
    view = {"objects": [pit], "npcs": [{"ref": "sp.npc.dun", "hidden": True, "pos": {"x": 1, "y": 1}}], "enemies": []}
    got = stage._place(view, state, p, s, True)
    assert got["signs"] == [] and got["states"][0]["every"] == 549.2 and got["states"][0]["gain"] == -9
    pit["state"], view["npcs"][0]["hidden"] = "triggered", False
    assert [x["id"] for x in stage._place(view, state, p, s, True)["signs"]] == ["0:6,10", "1:1,1"]
    state["world"]["dialogue"]["active"], view["world"] = {"dialogue": "x", "node": "a"}, {"dialogue": {}}
    assert stage._place(view, state, p, s, True)["states"] == []


def test_the_ground_is_told_of_the_cell_a_figure_in_sight_stands_on_and_of_no_other(sets, spoon, notes):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    p = notes(ground={"wood": {"base": "forest", "areas": [[0, 0, 3, 2, "wet"]]}}, lines={OPEN: [{"code": "fair.x", "phase": "hit", "from": "after", "stay": True}]})
    assert not p.problems and p.heard[OPEN][0].stay
    at = lambda x, y, scene="wood": {"scene": scene, "x": x, "y": y}
    view = {"heroes": [{"id": "h1", "pos": at(2, 1)}, {"id": "h2", "pos": at(3, 1)}, {"id": "h3", "pos": at(1, 1, "fair")}],
            "enemies": [{"id": "e1", "hidden": True, "pos": at(1, 1)}, {"id": "e2", "pos": at(None, None)}]}
    got = stage._place(view, {"scene": "wood", "flags": {}, "world": {}}, p, soundpack.active(CID), False)
    assert got["ground"] == {"h1": "wet", "h2": "forest"}


@pytest.mark.parametrize("view, spar, kind", [
    ({"heroes": []}, {"foe": None}, "training"), ({"enemies": [{"ref": "sp.enemy.mate"}]}, {"foe": "x"}, "training"),
    ({"enemies": [{"ref": "sp.enemy.wolves"}]}, None, "pack"), ({"heroes": []}, None, "combat"),
])
def test_two_heroes_in_the_ring_are_at_a_training_too_though_there_is_no_enemy(sets, spoon, notes, view, spar, kind):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    p = notes(fights={"sp.enemy.mate": "training", "sp.enemy.wolves": "pack"})
    world = {"spar": spar} if spar else {}
    got = stage._place(view | {"combat": True, "world": world}, {"scene": "fair", "flags": {}, "world": world}, p, soundpack.active(CID), False)
    assert got["fight"] == kind


def test_the_sounds_that_go_with_the_game_name_only_what_the_campaign_has(sets):
    """``tools/scene/stage``: every line, picture, place and fact the table of the sounds speaks of is there."""
    folder = Path(__file__).resolve().parents[3] / "tools" / "scene" / "stage" / CID
    r = stage.verify(builtin_campaigns.CAMPAIGNS_DIR / CID, folder)
    assert not [x for x in (*r["problems"], *r["unknown"]) if x.startswith("sounds")]
    p = stage.read_pack(CID, folder, builtin_campaigns.CAMPAIGNS_DIR / CID)
    assert len(p.heard) > 500 and p.air and p.signs
    seven = [(r, x.phase) for r, xs in p.heard.items() for x in xs if x.code == "hill.strike"]
    assert sorted(ph for r, ph in seven if r != "t:hill/brokea#0" and r != "t:hill/brokeb#0") == [f"strike{n}" for n in range(1, 8)]
    assert all(x.contact and x.cue for xs in p.heard.values() for x in xs if x.code == "hill.strike")


# ------------------------------------------------------------------ one source, one time

LAN = PlayPrincipal(kind="display", lan=True)
SCREEN = PlayPrincipal(kind="display")


def last(s):
    return next(m for m in reversed(s.msgs) if m.get("type") == "sound")


def test_one_window_sounds_and_what_was_said_is_not_said_again(sets, spoon):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    pid, _ = begin(spoon)
    hub = spoon.svc.hub
    pc, wall, far = Socket(spoon, pid, PC), Socket(spoon, pid, SCREEN), Socket(spoon, pid, LAN)
    hub.sound(wall.conn, True), hub.sound(far.conn, True)
    assert last(wall)["mine"] and not any(m.get("type") == "sound" for m in far.msgs)
    hub.sound(pc.conn, True)
    assert not last(pc)["mine"] and last(pc)["taken"] and last(wall)["mine"]        # no change in the middle of a word
    hub.sound(pc.conn, True, True)
    assert last(pc)["mine"] and not last(wall)["mine"]
    hub.said(wall.conn, "stale"), hub.said(pc.conn, "p.1"), hub.said(pc.conn, "p.1"), hub.said(pc.conn, 5), hub.said(pc.conn, "x" * 500)
    hub.detach(pc.conn)                                                              # its window is closed
    assert last(wall) == {"type": "sound", "mine": True, "taken": False, "said": ["p.1"]}
    again = Socket(spoon, pid, PC)
    hub.sound(again.conn, True)
    assert last(again) == {"type": "sound", "mine": False, "taken": True, "said": ["p.1"]}
    hub.sound(wall.conn, False)
    assert last(again)["mine"]
    other, _ = begin(spoon, "solo", 1)
    x = Socket(spoon, other, PC)
    hub.sound(x.conn, True)
    assert last(x) == {"type": "sound", "mine": True, "taken": False, "said": []}   # another game knows nothing of it


def test_a_loaded_save_has_told_only_what_stands_on_the_screen(sets, spoon):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    pid, _ = begin(spoon, "solo", 1)
    play = view(spoon.pc, pid)["pause"]["play"]
    pc = Socket(spoon, pid, PC)
    hub = spoon.svc.hub
    hub.sound(pc.conn, True), hub.said(pc.conn, play), hub.said(pc.conn, "later.9")
    rev = spoon.pc.get(f"{P}/{pid}/view").json()["revision"]
    assert spoon.pc.post(f"{P}/{pid}/save-and-finish", json={"expected_revision": rev}).status_code == 200
    r = spoon.pc.post(f"{P}/{pid}/resume", json={"discard_unsaved": True})
    assert r.status_code == 200, r.text
    assert last(pc)["said"] == [play]                      # what is told after it sounds anew, whatever was told before the load
    assert r.json()["view"]["pause"]["play"] == play and r.json()["view"]["sound"]["pack"] == "whole"


def test_the_common_socket_speaks_it(sets, spoon):
    sets.make("whole", {OPEN: 1}), sets.on("whole")
    pid, _ = begin(spoon, "solo", 1)
    with spoon.pc.websocket_connect(f"/ws/v2/playthroughs/{pid}") as ws:
        def until(kind):
            for _ in range(12):
                m = ws.receive_json()
                if m["type"] == kind:
                    return m
            raise AssertionError(kind)
        ws.send_json({"type": "auth"})
        until("view")
        ws.send_json({"type": "sound", "can": True})
        assert until("sound")["mine"]
        ws.send_json({"type": "said", "play": "p.7"})
        ws.send_json({"type": "sound", "can": True})
        assert until("sound")["said"] == ["p.7"]
