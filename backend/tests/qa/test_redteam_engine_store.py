"""QA red team: garbage commands never become server errors, determinism by seed, store negative paths."""

from __future__ import annotations

import copy
import hashlib
import json
import random
import uuid

import pytest

from app.game.dice import CounterRng
from app.game.engine import apply

from .conftest import P, factory, publish

TYPES = ["start", "move", "interact", "take_item", "use_item", "equip", "unequip", "attack", "use_ability", "roll",
         "end_turn", "enemy_act", "gm_set_enemy_control", "revive", "travel", "ack", "debug_set_hp", "debug_teleport",
         "challenge_vote", "challenge_refuse", "challenge_close", "dialogue_start", "dialogue_choose",
         "dialogue_leave", "quest_deliver", "quest_abandon", "gm_quest_fail", "narrative_skip_wait",
         "gm_trigger_event", "gm_fire_trigger", "no_such_command"]
KEYS = ["hero", "x", "y", "object", "action", "item", "target", "slot", "ability", "check_id", "faces", "enemy",
        "attack", "mode", "transition", "accept", "character", "hp", "challenge", "judge", "verdict", "npc",
        "dialogue", "private", "session", "step", "option", "quest", "heroes", "event", "trigger", "unarmed"]
VALS = [None, -1, 0, 1, 10 ** 30, -10 ** 30, 1.5, "", "h1", "t1", "t2", "../../etc/passwd", "x" * 5000, [],
        [1, 2, 3], [10 ** 9] * 4, {}, {"a": 1}, True, "s1.gob", "chest", "door", "open", "pot.heal", "out"]
FIGHT = [{"id": "gob", "ref": "en.goblin", "cell": {"x": 4, "y": 2}},
         {"id": "chest", "ref": "obj.chest", "cell": {"x": 3, "y": 2}, "contents": ["pot.heal"]},
         {"id": "door", "ref": "obj.door", "cell": {"x": 6, "y": 2}}]


def _fuzz(env, client, pid, headers, n, seed):
    """Random garbage payloads (non-hashable 'hero' is QA-001 and excluded here). Returns server errors."""
    rnd = random.Random(seed)
    bad = []
    for _ in range(n):
        t = rnd.choice(TYPES)
        payload = {k: rnd.choice(VALS) for k in rnd.sample(KEYS, rnd.randint(0, 6))}
        if isinstance(payload.get("hero"), (list, dict)):
            payload["hero"] = "h1"
        rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
        try:
            r = client.post(f"{P}/{pid}/commands", headers=headers, json={
                "command_id": uuid.uuid4().hex, "type": t, "expected_revision": rev, "payload": payload})
        except Exception as e:  # TestClient re-raises server exceptions
            bad.append((t, payload, repr(e)[:200]))
            continue
        if r.status_code not in (200, 403, 409, 422):
            bad.append((t, payload, r.status_code))
        elif r.status_code == 200:
            assert r.json()["status"] in ("committed", "rejected")
    return bad


def test_garbage_commands_in_editor_test_never_500(env):
    publish(env.svc, placements=FIGHT, cid="camp.qa")
    r = env.pc.post(f"{P}/test", json={"campaign_id": "camp.qa", "version": 1, "heroes": [{}, {}]})
    assert r.status_code == 201, r.text
    assert _fuzz(env, env.pc, r.json()["id"], {}, 500, 1) == []


def test_garbage_commands_from_every_role_never_500(env):
    publish(env.svc, placements=FIGHT, cid="camp.qa")
    pid = env.lobby("gm", cid="camp.qa", hero_count=2)
    devs = [env.device(pid) for _ in range(2)]
    for i, (h, _, _) in enumerate(devs):
        env.seat(pid, h, f"h{i + 1}")
    env.start(pid)
    rem, _, _ = env.device(pid, role="gm_remote")
    bad = _fuzz(env, env.lan, pid, devs[0][0], 250, 2) + _fuzz(env, env.lan, pid, rem, 120, 3) \
        + _fuzz(env, env.pc, pid, {}, 250, 4)
    assert bad == []


def test_rejected_commands_leave_state_and_revision_untouched(env):
    pid, devs = env.group("no_gm", heroes=2)
    env.start(pid)
    h1 = devs[0][0]
    before = env.state(pid)
    rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    for t, pl in [("move", {"hero": "h1", "x": -1, "y": 0}), ("move", {"hero": "h1", "x": 10 ** 9, "y": 0}),
                  ("move", {"hero": "h1", "x": "a", "y": 0}), ("attack", {"hero": "h1", "target": "nobody"}),
                  ("use_item", {"hero": "h1", "item": "pot.none"}), ("equip", {"hero": "h1", "item": 5}),
                  ("roll", {"hero": "h1", "check_id": "none", "faces": [1]}), ("travel", {"hero": "h1",
                                                                                         "transition": "nope"})]:
        r = env.cmd(env.lan, pid, t, headers=h1, rev=rev, **pl)
        assert r.status_code == 200 and r.json()["status"] == "rejected", (t, r.text)
    assert env.state(pid) == before
    assert env.pc.get(f"{P}/{pid}/view").json()["revision"] == rev
    # the retry of a rejected command answers the same rejection, a reused id with another payload is refused
    cid = "qa-reused-0001"
    a = env.cmd(env.lan, pid, "move", headers=h1, rev=rev, command_id=cid, hero="h1", x=-1, y=0).json()
    b = env.cmd(env.lan, pid, "move", headers=h1, rev=rev, command_id=cid, hero="h1", x=-1, y=0).json()
    c = env.cmd(env.lan, pid, "end_turn", headers=h1, rev=rev, command_id=cid, hero="h1").json()
    assert a["error"] == b["error"] and b.get("replayed") is True
    assert c["status"] == "rejected" and c["error"]["code"] == "command_id_reused"


def _script(pt, ctx, rnd):
    """A deterministic sequence of plausible hero commands (moves toward the goblin, attacks, end turns)."""
    out = []
    for _ in range(60):
        if pt.outcome is not None:
            break
        act = pt.turn.active
        if act is None or act not in pt.heroes:
            break
        ch = pt.characters[act]
        enemies = [c for c in pt.characters.values() if c.side == "enemy" and c.alive]
        cmd = {"type": "end_turn", "hero": act}
        if pt.pending is not None and pt.pending.hero == act:
            cmd = {"type": "roll", "hero": act, "check_id": pt.pending.id, "faces": [1]}
        elif enemies and rnd.random() < 0.6:
            cmd = {"type": "attack", "hero": act, "target": enemies[0].id}
        elif rnd.random() < 0.5:
            cmd = {"type": "move", "hero": act, "x": min(ch.pos.x + 1, 9), "y": ch.pos.y}
        o = apply(pt, cmd, ctx)
        out.append((cmd["type"], o.rejection.code if o.rejection else None))
        pt = o.state
    return pt, out


def test_same_seed_and_commands_give_the_same_state():
    v = factory.make_version([{"id": "gob", "ref": "en.goblin", "cell": {"x": 4, "y": 2}}])
    finals = []
    for _ in range(2):
        pt, ctx = factory.start_game(v, [factory.hero("ann"), factory.hero("bob", cls="cls.rogue")], mode="no_gm",
                                     seed=123456789, rng=CounterRng(),
                                     actor=__import__("app.game.engine", fromlist=["Actor"]).Actor("system"))
        pt, trace = _script(pt, ctx, random.Random(7))
        finals.append((pt.model_dump(mode="json"), trace))
    assert finals[0] == finals[1]
    assert any(t == "attack" and r is None for t, r in finals[0][1])      # real dice were drawn
    # another seed draws other dice (the seed is really used)
    pt, ctx = factory.start_game(v, [factory.hero("ann"), factory.hero("bob", cls="cls.rogue")], mode="no_gm",
                                 seed=987654321, rng=CounterRng(),
                                 actor=__import__("app.game.engine", fromlist=["Actor"]).Actor("system"))
    pt2, _ = _script(pt, ctx, random.Random(7))
    assert pt2.model_dump(mode="json") != finals[0][0]


# ---------------------------------------------------------------------------------------------- store

def test_store_garbage_bodies_never_500(env):
    rnd = random.Random(11)
    vals = [None, 0, -1, 10 ** 40, 1.5, "", "x" * 300, [], [None], {}, {"a": {"b": []}}, True, "../x", "Ａ"]
    keys = ["id", "name", "kind", "subtype", "states", "initial_state", "interactions", "scenes", "maps", "grid",
            "blocked", "points", "placements", "party", "transitions", "start_scene", "version", "members", "ops"]

    def junk():
        return {k: rnd.choice(vals) for k in rnd.sample(keys, rnd.randint(0, 8))}

    for _ in range(120):
        for path, body in (("/api/v2/library/definitions", {"definition": junk()}),
                           ("/api/v2/maps", {"map": junk()}), ("/api/v2/campaigns", {"campaign": junk()}),
                           ("/api/v2/library/import", {"definitions": [junk(), junk()]})):
            r = env.pc.post(path, json=body)
            assert r.status_code < 500, (path, body, r.status_code)


def test_campaign_revision_conflict_and_unknown_references(env):
    c = env.pc
    cur = c.get("/api/v2/campaigns/key_and_door").json()
    data, rev = cur["campaign"], cur["rev"]
    ok = c.put("/api/v2/campaigns/key_and_door", json={"campaign": data, "expected_rev": rev})
    assert ok.status_code == 200, ok.text
    stale = c.put("/api/v2/campaigns/key_and_door", json={"campaign": data, "expected_rev": rev})
    assert stale.status_code == 409
    # a placement of a definition that does not exist cannot be published, the draft stays editable
    bad = copy.deepcopy(data)
    bad["scenes"][0]["placements"][0]["ref"] = "qa.does_not_exist"
    rev = c.get("/api/v2/campaigns/key_and_door").json()["rev"]
    put = c.put("/api/v2/campaigns/key_and_door", json={"campaign": bad, "expected_rev": rev})
    if put.status_code == 200:
        n_before = len(c.get("/api/v2/campaigns/key_and_door/versions").json())
        pub = c.post("/api/v2/campaigns/key_and_door/publish")
        assert pub.status_code in (409, 422), pub.text
        assert len(c.get("/api/v2/campaigns/key_and_door/versions").json()) == n_before
    else:
        assert put.status_code in (409, 422)


def test_builtin_campaigns_installed_once_and_foreign_db_untouched(tmp_path):
    from app.store.db import StoreFormatError, open_store
    from app.store.db import CampaignVersionRow
    d = tmp_path / "data"
    s1 = open_store(d, builtin=True)
    with s1.sm() as db:
        n1 = db.query(CampaignVersionRow).count()
    s1.close()
    s2 = open_store(d, builtin=True)
    with s2.sm() as db:
        n2 = db.query(CampaignVersionRow).count()
    s2.close()
    assert n1 == n2 and n1 > 0
    other = tmp_path / "foreign"
    other.mkdir()
    (other / "tablebound2.db").write_bytes(b"not a sqlite file at all" * 10)
    digest = hashlib.sha256((other / "tablebound2.db").read_bytes()).hexdigest()
    with pytest.raises(StoreFormatError):
        open_store(other, builtin=True)
    assert hashlib.sha256((other / "tablebound2.db").read_bytes()).hexdigest() == digest


@pytest.mark.xfail(strict=True, reason="QA-006: revision checks are optional on library/map/campaign updates: a PUT "
                                       "without expected_version/expected_rev silently overwrites a newer version "
                                       "(lost update); the frontend sends null when it has no version")
def test_qa006_update_without_expected_version_is_refused(env):
    c = env.pc
    cur = c.get("/api/v2/campaigns/key_and_door").json()
    data = cur["campaign"]
    first = copy.deepcopy(data)
    first["description"] = "QA edit A"
    assert c.put("/api/v2/campaigns/key_and_door", json={"campaign": first, "expected_rev": cur["rev"]}
                 ).status_code == 200
    blind = copy.deepcopy(data)
    blind["description"] = "QA edit B (based on the old revision)"
    r = c.put("/api/v2/campaigns/key_and_door", json={"campaign": blind})
    assert r.status_code in (409, 422), r.status_code
