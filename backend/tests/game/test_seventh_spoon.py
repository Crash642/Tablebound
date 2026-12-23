"""Seventh Spoon regressions through the ordinary commands, including actual board movement."""
import pytest

from app.game.builtin_campaigns import load_builtin, publish_builtin
from app.game.views import hero_view, public_view
from game.campaign_driver import Driver, template_hero


@pytest.fixture(scope="module")
def version():
    return publish_builtin(load_builtin("witches_spoon"))


class Dice:
    low = False

    def draw(self, seed, cursor, lo, hi):
        return lo if self.low else hi


class Party(Driver):
    def __init__(self, version, size=1, mode="solo", death="permadeath"):
        self.dice = Dice()
        party = [template_hero("a", "hero_template.warrior.veteran"),
                 template_hero("b", "hero_template.guardian.bulwark"),
                 template_hero("c", "hero_template.paladin.crusader")]
        super().__init__(version, party[:size], mode=mode, death_mode=death, rng=self.dice)
        self.settle()

    def settle(self):
        while self.pt.pause:
            p = self.pt.pause
            if self.pt.scene == "dawn":
                assert not self.over
            who = p.awaiting[0]
            self.do(dict(type="ack", hero=None if who == "gm" else who, accept=True,
                         pause=p.id, **({"proposal": p.data["proposal"]} if p.kind == "transition" else {})))

    def contact(self, name):
        return next(c for c in self.pt.characters.values() if c.pos.scene == self.pt.scene and c.placement == name)

    def select(self, option):
        s = self.dialogue()
        assert any(o["id"] == option and o["available"] for o in s["render"]["options"])
        self.do(dict(type="dialogue_choose", session=s["id"], step=s["step"], option=option))
        self.settle()

    def walk(self, steps, hero="a"):
        """Destination, contact:option or :option within a conversation. An asterisk forces a failed roll."""
        for step in steps.split():
            if ":" not in step:
                t = next(t for t in self.ctx.version.campaign.transitions
                         if t.from_scene == self.pt.scene and t.to_scene == step)
                m = self.ctx.map_for(self.ctx.scene_def(self.pt.scene))
                point = next(p.cell for p in m.points if p.id == t.from_point)
                self.travel(hero, t.id, (point.x, point.y))
                continue
            name, opt = step.split(":")
            if name:
                if self.dialogue():
                    self.do(dict(type="dialogue_leave", session=self.dialogue()["id"]))
                if name == "watch" and self.pt.flags.get("walk") and not self.pt.flags.get("signal"):
                    assert self.goto(hero, (7, 9))  # skirt the tripwire to the west
                target = self.contact(name)
                assert self.goto(hero, target.pos.cell(), near=True)
                self.act(hero, dict(type="dialogue_start", hero=hero, npc=target.id))
            self.dice.low = opt.endswith("*")
            self.select("o" + opt.rstrip("*"))
            self.dice.low = False
            while (s := self.dialogue()) and s["node"].startswith("l") and s["node"][1].isdigit():
                self.select(s["render"]["options"][0]["id"])
            if self.pt.combat:
                self.fight()


OPEN = "fed:0 :2 table:0 house stove:0 bed:0 stove:1 cellar:1 below box:0 box:2* "
FOREST = "box:3* door:3 wood grove:0 :2 :10 leaves:1 leaves:2 bird:4 slope straw:1 watch:0 braid:0 :1 hill dais:0 dais:1 "
FLIGHT = "box:3 door:1 slope fan:0 watch:2* outcry:1 braid:0 :1 hill guard:0 :1 guest:0 dais:2 "
RITUAL = "pot:0 pot:1 girl:0 :10 :2 :6 court blade:0 cat:0 :5 "


@pytest.mark.parametrize("route,size,mode,last", [
    (FOREST, 2, "no_gm", "well:3 :4 mill pool:3 :7 dawn"),
    (FLIGHT, 3, "gm", "road:1 well:3 :5 mill bridge:1 pool:3 :8 gate:2 gate:4 gate:5 pool:4 :9 dawn"),
])
def test_party_reaches_only_its_ending(version, route, size, mode, last):
    p = Party(version, size, mode)
    p.walk(OPEN + route + RITUAL + last)
    assert p.pt.outcome == "victory"
    assert p.pt.flags["burn"] and not p.owns("a", "sp.item.sleep")
    assert p.pt.flags["free"] and not p.logged("world_refused")
    heard = [(e.data.get("audio") or "").split("-r")[0] for e in p.logged("narrative")]
    assert heard.count("sp.v.c8l1543") == heard.count("sp.v.c8l33exit") == 1
    assert all("0" not in row for row in p.pt.scenes["dawn"].explored)
    assert ("sp.v.c9l33stay" in heard) == (route == FOREST)
    assert ("sp.v.c9l33leave" in heard) == (route == FLIGHT)


@pytest.mark.parametrize("fail", [False, True])
def test_carried_body_can_be_called_once_at_well(version, fail):
    p = Party(version, 2, "no_gm", "lenient")
    p.walk(OPEN + FOREST + RITUAL.split("court")[0])
    # Fixture a casualty before crossing. The engine has to carry the body into the next scene.
    fallen = p.hero("b")
    fallen.alive, fallen.hp = False, 0
    p.walk("court blade:0")
    x, y = p.contact("well").pos.cell()
    bx, by = p.hero("b").pos.cell()
    assert max(abs(x-bx), abs(y-by)) <= 1
    assert p.goto("a", (bx, by))
    p.walk("well:2")
    p.dice.low = fail
    p.act("a", dict(type="revive", hero="a", target="b"))
    p.settle()
    assert p.hero("b").alive != fail
    assert not p.pt.flags["revive_ready.scene.court"]
    assert p.pt.flags["called"]
    assert bool(p.pt.flags.get("sp_revived")) != fail


def test_public_and_private_contacts(version):
    p = Party(version, 2, "no_gm")
    p.walk("fed:0 :2")
    assert p.owns("a", "sp.item.bread") and not p.owns("b", "sp.item.bread")
    assert "sp.item.bread" in hero_view(p.pt, p.ctx, "a")["names"]
    for v in [public_view(p.pt, p.ctx), hero_view(p.pt, p.ctx, "b")]:
        assert "sp.item.bread" not in v["names"]
        assert "sp.npc.c8.ring" not in v["names"]
    p.act("a", dict(type="dialogue_start", hero="a", npc=p.contact("fed").id))
    assert all(o["id"].startswith("leave") for o in p.dialogue()["render"]["options"])


def test_bear_does_not_vouch_for_visitors(version):
    p = Party(version)
    p.walk(OPEN + FLIGHT.split("guest")[0])
    assert p.pt.flags["edge"] and not p.pt.flags.get("access")
    p.walk("guest:1 dais:0 six:6")
    assert p.pt.flags["access"] and p.pt.flags["marked"]


@pytest.mark.parametrize("reverse", [False, True])
def test_two_hands_at_drum_and_stone(version, reverse):
    p = Party(version, 2, "no_gm")
    p.walk(OPEN + FOREST.split("straw")[0])
    if reverse:
        p.walk("watch:10", "b")
        p.walk("outcry:3")
    else:
        p.walk("straw:0 straw:2" if p.pt.flags.get("knack") else "straw:0 straw:3")
        p.walk("watch:5", "b")
    assert p.pt.flags["passed"] and not p.pt.flags.get("alarm")
    p.walk("braid:0 :4 hill guest:0" if reverse else "braid:0 :2 hill guest:0")
    p.walk("dais:2", "b")
    p.walk(RITUAL + "well:3 :4 mill")
    if reverse:
        p.walk("knot:0 knot:3", "b")
    p.walk("ring:0 ring:2")
    assert p.pt.flags["dead"] and not p.pt.flags.get("free")
    if not reverse:
        p.walk("knot:0 knot:5", "b")
    p.walk("knot:6", "b")
    assert p.pt.flags["manual"] and not p.pt.flags.get("boat")
    assert p.pt.scenes["mill"].explored[3][25] == "1"
    p.walk("dawn")
    assert p.pt.outcome == "victory"
    assert not p.logged("world_refused")


def test_pressure_board_can_be_secured_at_first_inspection(version):
    p = Party(version)
    p.walk(OPEN.split("box:")[0])
    shelf = p.contact("shelf")
    assert p.goto("a", shelf.pos.cell(), near=True)
    p.act("a", dict(type="dialogue_start", hero="a", npc=shelf.id))
    p.select("o0")
    p.select("nl0_t0")
    p.select("o3")
    assert p.pt.flags["board"] and p.owns("a", "sp.item.medal")


def test_a_silenced_bell_does_not_teach_the_stitch(version):
    p = Party(version, 2, "no_gm")
    p.walk(OPEN + FOREST.split("straw")[0])
    p.walk("outcry:2", "b")
    p.walk("watch:10 watch:11 braid:0")
    assert p.pt.flags["passed"] and p.pt.flags["clamped"]
    choices = {o["id"] for o in p.dialogue()["render"]["options"] if o["available"]}
    assert {"o1", "o4"} <= choices
    assert not {"o2", "o3", "o5"} & choices


def test_two_readers_and_one_revelation(version):
    p = Party(version, 2, "no_gm")
    p.walk(OPEN + FOREST + "pot:0 pot:2 girl:0 :14 :8")
    p.walk("dais:4", "b")
    assert p.pt.flags["assisted"] and p.pt.flags["reflected"]
    p.walk("girl:2 :6 court blade:6 cat:0 :5 well:3 :4 mill ring:0 ring:2")
    audio = [(e.data.get("audio") or "").split("-r")[0] for e in p.logged("narrative")]
    assert audio.count("sp.v.c6l33read") == 1
    assert audio.index("sp.v.c8l1365") < audio.index("sp.v.c8l1367") < audio.index("sp.v.c8l33chain")
    assert not p.pt.flags.get("free")


def test_wheel_can_be_operated_in_one_conversation(version):
    p = Party(version)
    p.walk(OPEN.split("box:")[0] + "shelf:0 shelf:1 box:0 box:4 door:1 slope fan:0 "
           "watch:3 braid:0 :1 hill guard:0 :5 guest:0 dais:2 " + RITUAL + "road:0 well:3 :4 mill")
    gate = p.contact("gate")
    assert p.goto("a", gate.pos.cell(), near=True)
    p.act("a", dict(type="dialogue_start", hero="a", npc=gate.id))
    for choice in ("o2", "nl2_t0", "nl2_t1", "nl2_t2", "o4", "nl4_t0", "o5"):
        p.select(choice)
    assert not p.owns("a", "sp.item.needle")
    assert p.pt.flags["wheel"] and not p.pt.flags.get("free")


def test_return_to_empty_table_and_missing_bride_survive_reload(version):
    p = Party(version)
    p.walk("fed:0 :2")
    assert any(n["id"] == "fair.fed" for n in hero_view(p.pt, p.ctx, "a")["npcs"])
    p.walk("table:0")
    p.close_talk()
    p.pt = type(p.pt).model_validate_json(p.pt.model_dump_json())
    assert {n["id"] for n in hero_view(p.pt, p.ctx, "a")["npcs"]} == {"fair.table"}
    p.act("a", dict(type="dialogue_start", hero="a", npc="fair.table"))
    assert p.dialogue()["render"]["audio"].split("-r")[0] == "sp.v.c1l33seated"
    p.close_talk()
    p.walk("house stove:0 cellar:3")
    p.close_talk()
    p.pt = type(p.pt).model_validate_json(p.pt.model_dump_json())
    views = (hero_view(p.pt, p.ctx, "a"), public_view(p.pt, p.ctx))
    for view in views:
        assert "house.cat" not in {n["id"] for n in view["npcs"]}
    p.walk("below shelf:0 shelf:1 box:0 box:4")
    p.close_talk()
    p.pt = type(p.pt).model_validate_json(p.pt.model_dump_json())
    p.act("a", dict(type="dialogue_start", hero="a", npc="below.box"))
    assert p.dialogue()["render"]["audio"].split("-r")[0] == "sp.v.c3l33empty"
    assert [o["id"] for o in p.dialogue()["render"]["options"]] == ["leave_opened"]


@pytest.mark.parametrize("size,reply", [(1, "4"), (2, "2"), (3, "3")])
def test_wedding_guest_returns_after_the_embrace(version, size, reply):
    p = Party(version, size, "solo" if size == 1 else "no_gm")
    p.walk("fed:0")
    assert "бочку" in p.dialogue()["render"]["text"]
    assert {o["id"] for o in p.dialogue()["render"]["options"]} >= {"o2", "o3", "o4"}
    p.close_talk()
    p.pt = type(p.pt).model_validate_json(p.pt.model_dump_json())
    assert hero_view(p.pt, p.ctx, "a")["names"]["sp.npc.c1.fed"]["icon"] == "sp.art.pawn-fed"
    p.walk("fed:" + reply)
    assert p.owns("a", "sp.item.bread") and p.pt.flags["invite"]
    p.close_talk()
    p.act("a", dict(type="dialogue_start", hero="a", npc=p.contact("fed").id))
    assert p.dialogue()["node"] == "waiting"


def test_barn_discovery_outlives_first_visitors_departure(version):
    p = Party(version, 2, "no_gm")
    p.walk("fed:0 :4", "b")
    p.walk("hor:0 :2")
    p.pt = type(p.pt).model_validate_json(p.pt.model_dump_json())
    p.walk("hor:1", "b")
    assert p.pt.flags["cow"] and not p.owns("b", "sp.item.bread")
    assert "sp.item.bread" not in hero_view(p.pt, p.ctx, "a")["names"]


@pytest.mark.parametrize("private", [True, False])
def test_ritual_signature_must_be_read_aloud_to_count(version, private):
    p = Party(version, 2, "no_gm")
    p.walk(OPEN + FOREST.split("dais:")[0].replace("straw:1 watch:0", "straw:0 straw:3 watch:5")
           + "six:1 :4 pot:0 pot:2 girl:0 :14 :8")
    assert not p.pt.flags.get("law")
    p.close_talk()
    dais = p.contact("dais")
    assert p.goto("b", dais.pos.cell(), near=True)
    p.act("b", dict(type="dialogue_start", hero="b", npc=dais.id, private=private))
    p.select("o4")
    assert p.pt.flags["assisted"] and not p.pt.flags.get("sealshown")
    p.close_talk()
    p.pt = type(p.pt).model_validate_json(p.pt.model_dump_json())
    p.walk("girl:2 :6 court blade:3")
    assert p.pt.flags["sealshown"] and p.pt.flags["calm"]


def test_dead_operator_cannot_hold_the_survivors_turn(version):
    p = Party(version, 2, "no_gm")
    p.walk(OPEN + FOREST + RITUAL + "road:0 well:3 :4 mill gate:2")
    p.hero("a").hp = 1
    p.walk("gate:3*")
    assert not p.hero("a").alive and not p.dialogue() and not p.pt.pause
    p.act("b", dict(type="end_turn", hero="b"))
    p.walk("pool:13 gate:6 gate:5 pool:1 :9 dawn", "b")
    assert p.pt.outcome == "victory" and p.pt.flags["sp_missing"]
    assert not p.pt.flags.get("sacrifice")
