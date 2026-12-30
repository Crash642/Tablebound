"""The phone is gone in the middle of a secret risky answer that real dice were already asked for. The computer throws
them once, with the right dice of any rules, and learns nothing else: neither how hard it was nor what it was for nor what
the hero got. Through the real service; what its screen makes of it is ``frontend/tests/private-roll.test.ts``."""
from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import pytest

from app.api.play import PlayService
from app.game.rules import DiceSpec, load, ruleset_hash
from app.play.principal import PlayPrincipal
from app.store.db import CampaignVersionRow, PlaythroughRow, open_store, utcnow
from app.store.playthroughs import PlayCommand
from game.test_stab_privacy import ANN, DEFS, leaks
from game.world_factory import hero, make_world, must, scene, start

PC, SCREEN = PlayPrincipal("pc"), PlayPrincipal("display")
ITEM = "pot.heal"
DICE = {"2d6": (2, 6), "3d6": (3, 6), "d20": (1, 20)}
SEEN = Path(__file__).resolve().parents[3] / "shared/fixtures/private_roll.json"


class Table:
    """Ann whispers the password from her phone, the real dice are asked for, and the phone is gone."""

    def __init__(self, store, family="2d6", mode="no_gm", bag=(), whisper=True, hurt=0):
        n, sides = DICE[family]
        self.svc = PlayService(store, lambda _: None)
        rules = load("candidate-1").model_copy(update={"dice": DiceSpec(family=family, count=n, sides=sides)})
        v = make_world([scene(placements=[{"id": "g", "ref": "npc.guard", "cell": {"x": 2, "y": 2}}])], extra_defs=DEFS,
                       quests=[{"quest": "q.privatemotive", "assigned_to": "hero_slot", "hero_slot": 0}])
        v = v.model_copy(update={"ruleset_snapshot": rules.model_dump(mode="json"), "ruleset_hash": ruleset_hash(rules)})
        pt, ctx, _ = start(v, [hero("ann"), hero("bob")], dice_mode="physical", ruleset=rules, mode=mode)
        self.pid, self.phone = pt.id, {}
        for h in pt.heroes:
            code, _ = self.svc.pairing.create_invite(pt.id, "hero")
            dev = self.svc.pairing.pair(code, h)
            pt.characters[h].controller = "device:" + dev["device_id"]
            self.phone[h] = dev
        pt.characters["ann"].inventory += list(bag)
        pt.characters["ann"].hp -= hurt
        if whisper:
            for c in ({"type": "dialogue_start", "hero": "ann", "npc": "s1.g"},
                      {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "sly"}):
                pt, _ = must(pt, ctx, c, ANN)
        self.check = pt.pending.id if pt.pending else None
        with store.sm() as db:
            db.add(CampaignVersionRow(campaign_id=v.campaign_id, version=v.version, name="Test", card_json="{}",
                                      content_hash=v.content_hash, created_at=utcnow(), data_json=v.model_dump_json()))
            db.add(PlaythroughRow(id=self.pid, campaign_id=v.campaign_id, campaign_version=v.version, mode=mode,
                                  status="active", state_json=pt.model_dump_json(), created_at=utcnow(), updated_at=utcnow()))
            db.commit()

    def view(self, who=PC):
        return self.svc.view(self.pid, who)["view"]

    def state(self):
        return self.svc.plays.load(self.pid)[1]

    def bag(self):
        return self.state()["characters"]["ann"]["inventory"]

    def send(self, kind, who=PC, command_id=None, **payload):
        rev = self.svc.plays.load(self.pid)[0]["revision"]
        return self.svc.command(self.pid, PlayCommand(type=kind, command_id=command_id or uuid4().hex, expected_revision=rev, payload=payload), who)

    def roll(self, faces, **more):
        return self.send("roll", hero="ann", check_id=self.check, faces=faces, **more)


@pytest.fixture
def table(tmp_path):
    with closing(open_store(tmp_path, seed=False)) as store:
        yield lambda *a, **kw: Table(store, *a, **kw)


def code(res):
    return (res.get("error") or {}).get("code") or res["status"]


@pytest.mark.parametrize("family", DICE)
def test_the_right_dice_are_thrown_once_and_nothing_is_told(table, family):
    n, sides = DICE[family]
    g = table(family)
    assert "hand" not in g.view()
    g.svc.take_over(g.pid, "ann")
    v = g.view()
    assert v["pending"] == {"check": g.check, "hero": "ann", "private": True}
    assert v["hand"]["my_pending"] == {"check": g.check, "dice_count": n, "dice_sides": sides}
    assert not leaks(v) and "my_pending" not in json.dumps(g.view(SCREEN))
    before = g.state()
    assert code(g.send("dialogue_leave", session="dlg-1")) == "check_pending"
    for wrong in ([sides] * (n + 1), [sides + 1] * n, [0] * n, []):
        assert code(g.roll(wrong)) in ("invalid_faces", "invalid_command")
    assert g.state() == before, "a mistake costs nothing: the same roll still waits"
    done = g.roll([sides] * n, command_id="thrown-by-hand")
    assert done["status"] == "committed" and not leaks(done.get("log"))
    assert g.bag().count(ITEM) == 1 and g.state()["pending"] is None and g.state()["dice_mode"] == "physical"
    after = g.state()
    assert g.roll([sides] * n, command_id="thrown-by-hand")["status"] == "committed"        # the same packet again
    assert code(g.roll([1] * n)) == "stale_check", "the same roll is never thrown twice"
    assert g.state() == after
    for who in (PC, SCREEN):
        assert not leaks(g.view(who)), who
    assert "my_pending" not in g.view()["hand"]
    assert code(g.send("dialogue_leave", session="dlg-1")) in ("committed", "stale_choice")
    assert not leaks(g.view()) and "private_talk" not in g.view()["hand"]


def test_the_ordinary_flask_is_offered_the_secret_one_is_not(table):
    g = table(bag=[ITEM], hurt=1)                             # B5.3: the whole have nothing to heal
    g.svc.take_over(g.pid, "ann")
    g.roll([6, 6])
    g.send("dialogue_leave", session="dlg-1")
    assert g.bag().count(ITEM) == 2, "the hero owns both"
    card = g.view()["hand"]["mine"]["ann"]
    assert card["inventory"].count(ITEM) == 1 and [e["count"] for e in card["item_options"]["carried"] if e["item"] == ITEM] == [1]
    assert ITEM in g.view()["hand"]["names"] and not [x for x in leaks(g.view()) if x != ITEM]
    while g.state()["turn"]["active"] != "ann":
        assert g.state()["turn"]["active"] == "bob"
        rev = g.svc.plays.load(g.pid)[0]["revision"]
        g.svc.plays.apply(g.pid, PlayCommand(type="end_turn", command_id=uuid4().hex, expected_revision=rev, payload={"hero": "bob"}),
                          g.svc.pairing.resolve(g.phone["bob"]["token"], True).store_actor())
    assert g.send("use_item", hero="ann", item=ITEM, target="ann")["status"] == "committed"
    assert g.bag().count(ITEM) == 1 and not leaks(g.view()["hand"]), "the one that is left is nobody else's business"


def test_the_owner_sees_the_thing_again_on_a_phone(table):
    g = table()
    g.svc.take_over(g.pid, "ann")
    g.roll([6, 6])
    g.send("dialogue_leave", session="dlg-1")
    code_, _ = g.svc.pairing.create_invite(g.pid, "hero")
    dev = g.svc.pairing.pair(code_, "ann again")
    with g.svc.store.sm() as db:                              # what the ordinary way back (save, hand out anew) writes
        row = db.get(PlaythroughRow, g.pid)
        st = json.loads(row.state_json)
        st["characters"]["ann"]["controller"] = "device:" + dev["device_id"]
        row.state_json = json.dumps(st)
        db.commit()
    v = g.view(g.svc.pairing.resolve(dev["token"], True))
    assert ITEM in v["me"]["inventory"] and any(e["item"] == ITEM and e["actions"] for e in v["me"]["item_options"]["carried"])
    assert "hand" not in g.view() and not leaks(g.view()) and not leaks(g.view(SCREEN))


def test_a_secret_that_is_gone_or_worn_hides_nothing_later():
    """Used up, handed over or put on before everybody's eyes: the same thing got later is an ordinary one."""
    from app.game.engine import Tx, secret_items
    from game.test_stab_privacy import game
    pt, ctx = game()
    ann = pt.characters["ann"]
    known = lambda: dict(secret_items(pt.world, "ann", ann.inventory))      # noqa: E731
    tx = Tx(pt, ctx)
    own = ann.equipped["weapon"]
    ann.equipped["weapon"] = None
    with tx.private("ann"):
        tx.give_item(ann, ITEM, "test")
        tx.give_item(ann, own, "test")
    assert known() == {ITEM: 1, own: 1}
    ann.inventory.remove(ITEM)
    assert known() == {own: 1}
    tx.give_item(ann, ITEM, "test")
    assert known() == {own: 1} and pt.world["secret_items"] == {"ann": [own]}, "bought in the open: anybody may know"
    turn = pt.turn.active
    assert turn == "ann"
    pt, _ = must(pt, ctx, {"type": "equip", "hero": "ann", "item": own}, ANN)
    pt, _ = must(pt, ctx, {"type": "unequip", "hero": "ann", "slot": "weapon"}, ANN)
    assert own in pt.characters["ann"].inventory and "secret_items" not in pt.world, "everybody has seen it on the hero"


def test_one_screen_with_two_heroes_knows_the_dice_of_the_second_ones_private_roll():
    """A lone player leads both; the second hero talks in private and takes a risk there."""
    from app.game.engine import Actor
    from app.game.views import hero_view, public_view
    from game.test_stab_privacy import CHAT
    chat = json.loads(json.dumps(CHAT))
    next(o for o in chat["nodes"][0]["options"] if o["id"] == "sly").pop("condition")
    v = make_world([scene(placements=[{"id": "g", "ref": "npc.guard", "cell": {"x": 2, "y": 2}}])], extra_defs=[chat, *DEFS[1:]])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], dice_mode="physical", mode="solo")
    both = Actor("player", heroes=frozenset({"ann", "bob"}))
    for c in ({"type": "end_turn", "hero": "ann"}, {"type": "dialogue_start", "hero": "bob", "npc": "s1.g", "private": True},
              {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "sly"}):
        pt, _ = must(pt, ctx, c, both)
    mine = hero_view(pt, ctx, "ann", controlled=["ann", "bob"])
    assert mine["pending"]["private"] and mine["my_pending"]["dice_count"] == 2 and mine["my_pending"]["dice_sides"] == 6
    assert hero_view(pt, ctx, "ann", controlled=["ann"])["my_pending"] is None and "my_pending" not in public_view(pt, ctx)


def sample(folder: Path) -> dict:
    """What the computer is sent before and after the throw, under each kind of dice, cut to what the form and the bag read."""
    def cut(v):
        hand = v["hand"]
        return {k: v[k] for k in ("pending", "names", "heroes", "enemies", "npcs")} | {"hand": {
            **{k: hand[k] for k in ("names", "private_talk", "my_pending") if k in hand},
            "mine": {h: {k: c[k] for k in ("inventory", "item_options")} for h, c in hand["mine"].items()}}}
    out = {}
    for family, (n, sides) in DICE.items():
        with closing(open_store(folder / family, seed=False)) as store:
            g = Table(store, family, bag=[ITEM])
            g.svc.take_over(g.pid, "ann")
            asked = g.view()
            g.roll([sides] * n)
            out[family] = [cut(asked), cut(g.view())]
    return json.loads(json.dumps(out))


def test_the_client_is_tested_with_what_the_service_really_sends(tmp_path):
    """The sample that ``private-roll.test.ts`` draws. When this fails, look at the client first, then write it anew."""
    assert json.loads(SEEN.read_text(encoding="utf-8")) == sample(tmp_path)
