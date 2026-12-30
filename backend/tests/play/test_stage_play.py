"""The bound voices, sounds and looks as real screens get them: the shared table, a player's phone, the leading computer,
a solo game, the GM — over the views, the pushes and the journal, live and after a reconnect. Test bindings only."""
from __future__ import annotations

import json

import pytest

from app.game import builtin_campaigns, stage
from app.play.hub import PConn
from app.play.principal import PlayPrincipal
from app.store import media
from app.store.campaigns import Campaigns
from game import factory
from game.spoon_party import CID, edition

P = "/api/v2/play"
HAVE = frozenset({"sp.v.test", "sp.s.iron1", "sp.v.c1l34-r71355ee"})


@pytest.fixture
def spoon(env, tmp_path, monkeypatch):
    """The campaign in a temporary store; ``stage(**body)`` writes a test stage.json."""
    cv = json.loads(edition().model_dump_json())
    with env.svc.store.sm() as db:
        Campaigns(env.svc.store).store_version(db, cv)
        db.commit()
    monkeypatch.setattr(media, "available_ids", lambda store: HAVE)
    monkeypatch.setenv(stage.ENV_DIR, str(tmp_path / "stage"))
    (tmp_path / "stage" / CID).mkdir(parents=True)

    def write(fixture=True, **body):
        (tmp_path / "stage" / CID / "stage.json").write_text(json.dumps(
            {"schema": stage.STAGE_SCHEMA, "campaign": CID, "fixture": fixture} | body), encoding="utf-8")
        stage._packs.clear()

    env.cv, env.stage = cv, write
    yield env
    stage._packs.clear()


def begin(env, mode="no_gm", heroes=2):
    pid = env.lobby(mode, cid=CID, hero_count=heroes)
    devs = []
    if mode == "solo":
        for i in range(heroes):
            seat(env, pid, {}, f"h{i + 1}", env.pc)
    else:
        for i in range(heroes):
            h, d, _ = env.device(pid)
            devs.append((h, d))
            seat(env, pid, h, f"h{i + 1}", env.lan)
    env.start(pid)
    return pid, devs


def seat(env, pid, h, s, c):
    assert c.post(f"{P}/{pid}/seats/{s}/claim", headers=h).status_code == 200
    r = c.put(f"{P}/{pid}/seats/{s}/hero", headers=h, json={"template_id": "sp.hero.vityaz" if s == "h1" else "sp.hero.lovchiy", "name": s})
    assert r.status_code == 200, r.text
    assert c.post(f"{P}/{pid}/seats/{s}/ready", headers=h, json={"ready": True}).status_code == 200


def view(c, pid, h=None):
    r = c.get(f"{P}/{pid}/view", headers=h or {})
    assert r.status_code == 200, r.text
    return r.json()["view"]


class Socket:
    def __init__(self, env, pid, who, since=None):
        self.hub, self.msgs = env.svc.hub, []
        self.conn = PConn(who=who, pid=pid, loop=None, ready=False)           # type: ignore[arg-type]
        self.conn.push = self.msgs.append                                      # type: ignore[method-assign]
        self.hub.attach(self.conn)
        self.hub.resync(self.conn, since)

    def cues(self):
        return [e for m in self.msgs if m.get("type") == "view" for e in m["log"] if e["kind"] == "cue"]


PC = PlayPrincipal(kind="pc")


def said(cv, ref, audio, **other):
    """A binding as `stage keys` prints the line."""
    x = next(x for x in stage.lines(cv).values() if x.ref == ref)
    return {"audio": audio, "sha": stage.sha(x.text), "role": stage.role_of(stage.pack(CID), x), "locale": "ru", "scope": "open"} | other


def test_every_screen_gets_the_open_line_and_only_the_gm_its_name(spoon):
    ref = "t:fair/open#0"
    spoon.stage(voice={ref: said(spoon.cv, ref, "sp.v.test")}, cues={ref: [{"id": "a", "sound": "sp.s.iron1"}]})
    pid, devs = begin(spoon)
    for c, h in ((spoon.pc, None), (spoon.lan, devs[0][0]), (spoon.lan, devs[1][0])):
        v = view(c, pid, h)
        assert v["pause"]["audio"] == v["world"]["narrative"]["audio"] == "sp.v.test" and v["pause"]["cues"][0]["sound"] == "sp.s.iron1"
        assert v["pause"]["key"] == stage.line_key(CID, ref) and "ref" not in v["pause"] and "t:fair" not in json.dumps(v)
        assert v["pause"]["play"] == view(c, pid, h)["pause"]["play"]
    gm, _ = begin(spoon, "gm")
    assert view(spoon.pc, gm)["pause"]["ref"] == ref
    solo, _ = begin(spoon, "solo", 1)
    v = view(spoon.pc, solo)
    assert v["pause"]["audio"] == "sp.v.test" and "ref" not in v["pause"]


def test_a_changed_text_or_a_lost_file_is_silent_everywhere(spoon):
    ref = "t:fair/open#0"
    pid, devs = None, None
    for body in (said(spoon.cv, ref, "sp.v.test", sha="0" * 64), said(spoon.cv, ref, "sp.v.gone"), said(spoon.cv, ref, "sp.v.test", role="dun"),
                 said(spoon.cv, ref, "sp.v.test", locale="en"), said(spoon.cv, ref, "sp.v.test", scope="personal")):
        spoon.stage(voice={ref: body})
        if pid is None:
            pid, devs = begin(spoon)
        for v in (view(spoon.pc, pid), view(spoon.lan, pid, devs[0][0])):
            assert v["pause"]["audio"] is None and v["world"]["narrative"]["audio"] is None and v["pause"]["text"]
            assert "sp.v." not in json.dumps(v)


def test_a_moment_without_words_sounds_once_live_and_never_after_a_reconnect(spoon):
    spoon.stage(cues={"t:fair/sk_0": [{"id": "run", "sound": "sp.s.iron1"}]})
    pid, _ = begin(spoon, "solo", 1)
    near, late = Socket(spoon, pid, PC), None
    hero = next(iter(spoon.state(pid)["heroes"]))
    while spoon.state(pid)["pause"]:
        spoon.cmd(spoon.pc, pid, "ack", hero=hero, pause=spoon.state(pid)["pause"]["id"])
    spoon.write_state(pid, lambda s: s["flags"].update(sk0=True, met=True, serko=True))             # the dog is already about
    cursor = near.conn.log_cursor
    spoon.cmd(spoon.pc, pid, "end_turn", hero=hero, command_id="turn-one")
    raw = [e for e in spoon.svc.plays.log_window(pid, 0, 10**6)[0] if e["kind"] == "moment"]
    assert any(e["data"]["ref"] == "t:fair/sk_0" for e in raw)
    got = near.cues()
    assert len(got) == 1 and got[0]["data"]["cues"][0]["sound"] == "sp.s.iron1" and "ref" not in got[0]["data"]
    assert not any(e["kind"] == "moment" for m in near.msgs if m["type"] == "view" for e in m["log"])
    late = Socket(spoon, pid, PC, since=cursor)                                # the window was opened anew
    assert late.msgs[0]["log"] and late.cues() == []
    again = spoon.cmd(spoon.pc, pid, "end_turn", hero=hero, command_id="turn-one", rev=0).json()
    assert again.get("replayed") and not [e for e in again["log"] if e["kind"] == "cue"]


def test_a_line_of_a_talk_has_its_own_channel_and_a_loaded_game_brings_the_same_occurrence(spoon):
    """What is told comes in ``pause.cues``, what is said in ``world.dialogue.cues``. A saved and loaded game shows the
    open line under the same ``play`` (nothing sounds twice), the same talk opened anew has another one."""
    told, said = "t:fair/open#0", "d:sp.dlg.c1.fed#start"
    spoon.stage(cues={told: [{"id": "a", "fx": "x.told", "params": {"n": 7}}], said: [{"id": "b", "fx": "x.said", "params": {"thread": "loop"}}]})
    pid, devs = begin(spoon)
    screens = ((spoon.pc, None), (spoon.lan, devs[0][0]), (spoon.lan, devs[1][0]))

    def channels():
        out = []
        for c, h in screens:
            v = view(c, pid, h)
            out.append(tuple((x["key"], x["play"], [(q["fx"], q["params"]) for q in x.get("cues", [])]) if x else None
                             for x in (v["pause"], v["world"]["dialogue"])))
        assert out[0] == out[1] == out[2]
        return out[0]

    pause, talk = channels()
    assert pause[2] == [("x.told", {"n": 7})] and talk is None
    while (p := spoon.state(pid)["pause"]):
        h = p["awaiting"][0]
        assert spoon.cmd(spoon.lan, pid, "ack", headers=devs[int(h[1]) - 1][0], hero=h, pause=p["id"]).json()["status"] == "committed"
    me = spoon.state(pid)["turn"]["active"]
    phone = devs[int(me[1]) - 1][0]
    fed = next(c for c in spoon.state(pid)["characters"].values() if c["ref"] == "sp.npc.c1.fed")
    spoon.write_state(pid, lambda s: s["characters"][me]["pos"].update(x=fed["pos"]["x"], y=fed["pos"]["y"] + 1))

    def speak():
        r = spoon.cmd(spoon.lan, pid, "dialogue_start", headers=phone, hero=me, npc=fed["id"]).json()
        assert r["status"] == "committed", r
        return channels()

    pause, first = speak()
    assert pause is None and first[2] == [("x.said", {"thread": "loop"})]
    assert spoon.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    assert spoon.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert channels() == (None, first)
    d = spoon.state(pid)["world"]["dialogue"]["active"]
    assert spoon.cmd(spoon.lan, pid, "dialogue_leave", headers=phone, session=d["id"]).json()["status"] == "committed"
    _, second = speak()
    assert second[0] == first[0] and second[1] != first[1] and second[2] == first[2]


def test_the_lobby_tells_no_part_and_all_of_the_voices_apart(spoon, monkeypatch):
    refs = [x for x in stage.lines(spoon.cv).values() if x.text.strip()]
    pid = spoon.lobby("solo", cid=CID, hero_count=1)
    note = lambda: spoon.pc.get(f"{P}/{pid}/lobby").json()["campaign"]["voice"]  # noqa: E731
    card = lambda: next(x for x in Campaigns(spoon.svc.store).launch_catalog() if x["campaign_id"] == CID)["voice"]  # noqa: E731
    spoon.stage()
    assert note()["state"] == "partial" and note()["voiced"] == 1 and note() == card()
    monkeypatch.setattr(media, "available_ids", lambda store: frozenset())
    assert note()["state"] == "none" and note()["voiced"] == 0 and note() == card()
    monkeypatch.setattr(media, "available_ids", lambda store: HAVE)
    p = stage.pack(CID)
    every = {x.ref: {"audio": "sp.v.test", "sha": stage.sha(x.text), "role": stage.role_of(p, x), "locale": "ru", "scope": "open"} for x in refs}
    spoon.stage(voice=every)
    assert note()["state"] == "none" and note()["voiced"] == 0 and note()["fixture"]         # test voices are not a voice-over
    spoon.stage(fixture=False, voice=every)
    assert note()["state"] == "full" and note()["voiced"] == note()["points"] == card()["points"] > 1300
    r = spoon.pc.put(f"{P}/{pid}/lobby/settings", json=spoon.pc.get(f"{P}/{pid}/lobby").json()["settings"] | {"voice": "text"})
    assert r.status_code == 200 and spoon.pc.get(f"{P}/{pid}/lobby").json()["settings"]["voice"] == "text"    # the choice stays


# ------------------------------------------------------------------ two personal goals in one public world

def _talk(who, quest):
    return {"id": f"dlg.{who}", "kind": "dialogue", "name": who, "universal": True, "start": "a", "nodes": [
        {"id": "a", "speaker": "Гость", "text": "Добрый вечер.", "options": [
            {"id": "bye", "text": "Пойду."},
            {"id": f"deed_{who}", "text": f"Тайное дело {who}", "condition": {"quest_active": quest}, "next": "b",
             "ops": [{"op": "set_flag", "flag": f"did_{who}"}, {"op": "narrate", "text_id": f"story.{who}"}]}]},
        {"id": "b", "speaker": "Гость", "text": f"Шёпот для {who}.", "options": [{"id": "ok", "text": "Понятно."}]}]}


@pytest.fixture
def secrets(tmp_path, monkeypatch):
    from game.world_factory import hero, make_world, npc, quest, scene, start
    v = make_world([scene(placements=[{"id": "g", "ref": "npc.ann", "cell": {"x": 2, "y": 2}}, {"id": "k", "ref": "npc.bob", "cell": {"x": 1, "y": 3}}])],
                   extra_defs=[_talk("ann", "q.ann"), _talk("bob", "q.bob"), npc("npc.ann", ["dlg.ann"]), npc("npc.bob", ["dlg.bob"]),
                               quest("q.ann", "flag", flag="did_ann", secret=True, activation="initial"),
                               quest("q.bob", "flag", flag="did_bob", secret=True, activation="initial")],
                   quests=[{"quest": "q.ann", "assigned_to": "hero_slot", "hero_slot": 0}, {"quest": "q.bob", "assigned_to": "hero_slot", "hero_slot": 1}],
                   texts={"story.ann": "Рассказ для ann.", "story.bob": "Рассказ для bob."})
    home = tmp_path / "camps" / v.campaign.id
    home.mkdir(parents=True)
    (home / "campaign.json").write_text("{}", encoding="utf-8")
    d = json.loads(v.model_dump_json())
    refs = {x.ref: x for x in stage.lines(d).values()}
    said = {r: {"audio": "sp.v." + r.split("#")[0].split(".")[-1] + ("n" if r[0] == "o" else "b"), "sha": stage.sha(x.text),
                "role": "guest" if x.speaker else "story", "locale": "ru", "scope": "open"} for r, x in refs.items() if r.startswith("o:") or r.endswith("#b")}
    cues = {r: [{"id": "c", "sound": b["audio"].replace("sp.v", "sp.s")}] for r, b in said.items()}
    cues |= {r.rsplit("#", 1)[0]: [{"id": "m", "sound": "sp.s.moment"}] for r in said if r[0] == "o"}
    (home / "roles.json").write_text(json.dumps({"schema": "tablebound.roles/1", "campaign": v.campaign.id, "locale": "ru", "narrator": "story", "names": {"Гость": "guest"}}), encoding="utf-8")
    (home / "stage.json").write_text(json.dumps({"schema": stage.STAGE_SCHEMA, "campaign": v.campaign.id, "voice": said, "cues": cues}), encoding="utf-8")
    monkeypatch.setattr(builtin_campaigns, "EXTRA_DIRS", [tmp_path / "camps"])
    stage._packs.clear()
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")])
    yield v, d, pt, ctx, {b["audio"] for b in said.values()} | {c[0]["sound"] for c in cues.values()}
    stage._packs.clear()


def test_two_personal_goals_leave_the_public_world_the_same(secrets):
    """The same public steps with one hero's goal or the other's: what the table and the companion receive tells no
    goal, no line, no sound and no name — in the view, in the journal and after a reconnect."""
    from app.game.engine import Actor
    from app.game.views import gm_view, hero_view, public_view
    from app.store.playthroughs import Audience, _viewers, visible_log
    from game.world_factory import must
    v, d, pt0, ctx, have = secrets
    seen = {}
    for who, other, npc in (("ann", "bob", "s1.g"), ("bob", "ann", "s1.k")):
        pt = pt0.model_copy(deep=True)
        pt.turn.active = who
        pt.characters[who].pos = pt.characters[npc].pos.model_copy(update={"y": pt.characters[npc].pos.y - 1})
        me = Actor.player(who)
        logs = []
        for cmd in ({"type": "dialogue_start", "hero": who, "npc": npc}, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": f"deed_{who}"}):
            pt, out = must(pt, ctx, cmd, me)
            logs += [e.model_dump(mode="json") for e in out.logs]
        state = json.loads(pt.model_dump_json())
        assert pt.quests[f"q.{who}"]["status"] == "done"

        def show(aud, live):
            view = (public_view(pt, ctx) if aud.kind == "public" else gm_view(pt, ctx) if aud.kind == "gm" else hero_view(pt, ctx, aud.heroes[0]))
            stage.dress(view, state, d, {"heroes": "hero"}.get(aud.kind, aud.kind), have)
            return view, stage.dress_log(visible_log(logs, aud), logs, view, state, d, _viewers(aud), have, live)

        for live in (True, False):
            for aud in (Audience("public"), Audience("heroes", (other,))):
                view, log = show(aud, live)
                mine = {"q." + other, "did_" + other} if aud.kind == "heroes" else set()
                blob = json.dumps([{k: x for k, x in view.items() if k not in ("quests",)}, log], ensure_ascii=False)
                for s in (f"q.{who}", f"did_{who}", f"deed_{who}", "Шёпот", "Рассказ", "Тайное", "sp.v.", "sp.s.", "\"key\"", "\"cues\"", "moment"):
                    assert s not in blob, (aud, live, s)
                assert "ref" not in json.dumps([view["world"], log])
                assert not [q for q in view["quests"] if q["id"] not in mine]
        own, log = show(Audience("heroes", (who,)), True)
        assert own["world"]["dialogue"]["audio"] == f"sp.v.{who}b" and own["world"]["dialogue"]["cues"]
        assert [e["data"]["audio"] for e in log if e["kind"] == "narrate"] == [f"sp.v.{who}n"]
        assert [e["data"]["cues"][0]["sound"] for e in log if e["kind"] == "cue"] == ["sp.s.moment"]
        assert "ref" not in json.dumps(own["world"])
        pub = show(Audience("public"), True)[1]
        seen[who] = [(e["kind"], sorted(e["data"])) for e in pub]
    assert seen["ann"] == seen["bob"]
