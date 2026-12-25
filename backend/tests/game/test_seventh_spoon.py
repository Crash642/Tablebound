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
    def __init__(self, version, size=1, mode=None, death="permadeath"):
        self.dice, self.lines = Dice(), []
        party = [template_hero("a", "hero_template.warrior.veteran"),
                 template_hero("b", "hero_template.ranger.pathfinder"),
                 template_hero("c", "hero_template.healer.field_medic")]
        super().__init__(version, party[:size], mode=mode or ("solo" if size == 1 else "no_gm"), death_mode=death, rng=self.dice)
        self.settle()

    def do(self, cmd):
        out = super().do(cmd)
        if (s := self.dialogue()) and s["render"]["text"] not in self.lines[-1:]:
            self.lines.append(s["render"]["text"])
        return out

    def told(self):
        texts = self.ctx.version.campaign.texts
        return [texts[e.data["text_id"]] for e in self.logged("narrative") if e.data.get("text_id") in texts]

    def settle(self):
        while self.pt.pause and not self.over:
            p = self.pt.pause
            who = p.awaiting[0]
            self.do(dict(type="ack", hero=None if who == "gm" else who, accept=True,
                         pause=p.id, **({"proposal": p.data["proposal"]} if p.kind == "transition" else {})))

    def reload(self):
        self.pt = type(self.pt).model_validate_json(self.pt.model_dump_json())

    def contact(self, name):
        return next(c for c in self.pt.characters.values() if c.pos.scene == self.pt.scene and c.placement == name)

    def choices(self):
        s = self.dialogue()
        return {o["id"] for o in s["render"]["options"] if o["available"]} if s else set()

    def forward(self):
        """Read on while the only answer is «Дальше»."""
        while len(ids := self.choices()) == 1 and (only := next(iter(ids))).startswith("n_"):
            self.select(only)

    def select(self, option):
        assert option in self.choices(), (option, self.choices())
        s = self.dialogue()
        self.do(dict(type="dialogue_choose", session=s["id"], step=s["step"], option=option))
        self.settle()

    def open(self, hero, name):
        if self.dialogue():
            self.close_talk()
        target = self.contact(name)
        assert self.goto(hero, target.pos.cell(), near=True)
        self.act(hero, dict(type="dialogue_start", hero=hero, npc=target.id))
        self.forward()
        return self.choices()

    def until(self, flag, turns=90):
        for _ in range(turns):
            self.settle()
            self.close_talk()
            if self.pt.flags.get(flag) or self.over:
                return
            self.do(dict(type="end_turn", hero=self.pt.turn.active))
        raise AssertionError(f"{flag} never came")

    def walk(self, steps, hero="a"):
        """[hero@]contact:answer, a transition by its target scene or id, or ~flag (let the time pass until it is set).
        An asterisk forces a failed roll."""
        for step in steps.split():
            who, _, step = step.rpartition("@")
            who = who or hero
            if step[0] == "~":
                self.until(step[1:])
            elif ":" not in step:
                t = next(t for t in self.ctx.version.campaign.transitions
                         if t.from_scene == self.pt.scene and step in (t.id, t.to_scene))
                m = self.ctx.map_for(self.ctx.scene_def(self.pt.scene))
                point = next(p.cell for p in m.points if p.id == t.from_point)
                self.travel(who if self.hero(who).alive else self.living()[0], t.id, (point.x, point.y))
            else:
                name, opt = step.split(":")
                if not (self.dialogue() and getattr(self, "talk_to", None) == (who, name) and opt.rstrip("*") in self.choices()):
                    self.talk_to = (who, name)
                    self.open(who, name)
                self.dice.low = opt.endswith("*")
                self.select(opt.rstrip("*"))
                self.dice.low = False
                if self.pt.combat:
                    self.fight()
                self.forward()
        return self


FAIR = "fed:call fed:mother fed:take table:sit table:watch table:lips table:listen table:go house "
AWAKE = "cat:sew cat:sixth bed:feel bed:call stove:burn fed:wait fed:midnight fed:scrap below "
ASLEEP = "fed:wait fed:midnight below "
CHEST = "box:pick box:take "
FOREST = "door:rub wood grove:hello grove:riddle grove:oak root:who root:go slope straw:trace straw:short watch:leshy braid:spy braid:order hill "
FLIGHT = "door:fly slope fan:jam braid:spy braid:creep hill "
RITE = "six:ask six:plea ~knife girl:b_force court "
PEACE = "cat:oath cat:ask cat:stay "


@pytest.mark.parametrize("route,size,mode,last", [
    (FOREST, 2, "no_gm", "blade:heard cat:oath cat:ask cat:stay willow:cut mill gate:fork gate:pull pool:knock pool:wheel dawn"),
    (FLIGHT, 3, "gm", "blade:heard cat:oath cat:ask cat:ban willow:look court_to_shore pool:knock ring:look b@ring:rope2 knot:look knot:undo dawn"),
])
def test_party_reaches_only_its_ending(version, route, size, mode, last):
    p = Party(version, size, mode).walk(FAIR + AWAKE + CHEST + route + RITE + last)
    assert p.pt.outcome == "victory"
    assert p.pt.flags["burn"] and not p.owns("a", "sp.item.sleep")
    assert p.pt.flags["free"] and not p.logged("world_refused")
    heard = [(e.data.get("audio") or "").split("-r")[0] for e in p.logged("narrative")]
    assert all("0" not in row for row in p.pt.scenes["dawn"].explored)
    assert ("sp.v.c9l33stay" in heard) == (route == FOREST)
    assert ("sp.v.c9l33leave" in heard) == (route == FLIGHT)


@pytest.mark.parametrize("steps,scene,cause", [
    (FAIR + ASLEEP + "door:walk wood grove:hello grove:coat slope watch:lie hill ~sealed court cat:grab2 cat:oath cat:ask cat:stay mill ~late late", "late", "late"),
    (FAIR + ASLEEP + "door:walk wood grove:hello grove:coat slope watch:lie hill ~sealed court ~feddead after", "after", "feddead"),
])
def test_the_story_can_be_lost_for_good_while_every_hero_lives(version, steps, scene, cause):
    """Nobody stepped in at the seventh blow: the heroes are alive, the couple is not to be saved, the game ends as a defeat."""
    p = Party(version, 2).walk(steps)
    assert p.pt.outcome == "defeat" and p.pt.scene == scene and p.pt.flags[cause]
    assert len(p.living()) == 2 and not p.pt.flags.get("free")


def test_the_last_hero_falls_and_the_game_stops(version):
    p = Party(version).walk(FAIR + ASLEEP + "door:walk wood grove:hello grove:coat slope watch:lie hill " + RITE + "blade:knock "
                            + PEACE + "mill knot:look")
    p.hero("a").hp = 1            # fixture: a hero worn down by the night
    p.walk("knot:pa")
    assert p.pt.outcome == "defeat" and not p.living()


@pytest.mark.parametrize("fail", [False, True])
def test_carried_body_can_be_called_once_at_well(version, fail):
    p = Party(version, 2, "no_gm", "lenient").walk(FAIR + AWAKE + CHEST + FOREST + RITE.replace("court ", ""))
    p._ensure_turn("a")
    # Fixture a casualty before crossing. The engine has to carry the body into the next scene.
    fallen = p.hero("b")
    fallen.alive, fallen.hp = False, 0
    p.walk("court blade:heard")
    x, y = p.contact("well").pos.cell()
    bx, by = p.hero("b").pos.cell()
    assert max(abs(x-bx), abs(y-by)) <= 1
    assert p.goto("a", (bx, by), near=True)
    p.walk("well:call")
    p.close_talk()
    p.dice.low = fail
    p.act("a", dict(type="revive", hero="a", target="b"))
    p.settle()
    assert p.hero("b").alive != fail
    assert not p.pt.flags["revive_ready.scene.court"]
    assert p.pt.flags["called"]
    assert bool(p.pt.flags.get("sp_revived")) != fail


def test_public_and_private_contacts(version):
    p = Party(version, 2).walk("fed:call fed:hands fed:take")
    assert p.owns("a", "sp.item.bread") and not p.owns("b", "sp.item.bread")
    assert "sp.item.bread" in hero_view(p.pt, p.ctx, "a")["names"]
    for v in [public_view(p.pt, p.ctx), hero_view(p.pt, p.ctx, "b")]:
        assert "sp.item.bread" not in v["names"]
        assert "sp.npc.c8.ring" not in v["names"]
    assert all(o.startswith("leave") for o in p.open("a", "fed"))


def test_bear_does_not_vouch_for_visitors(version):
    p = Party(version).walk(FAIR + AWAKE + CHEST + FLIGHT)
    p.goto("a", (6, 5))
    assert p.pt.flags["edge"] and not p.pt.flags.get("access")
    assert all(o.startswith("leave") for o in p.open("a", "girl"))
    p.walk("six:ask six:plea")
    assert p.pt.flags["access"] and p.pt.flags["pledge"]


@pytest.mark.parametrize("first,second", [("a", "b"), ("b", "a")])
def test_two_hands_at_the_two_voices_in_either_order(version, first, second):
    """One listens at one voice, the other asks at the other; the first may start at the root or at the fire."""
    p = Party(version, 2).walk(FAIR + ASLEEP + "door:walk wood grove:hello grove:coat")
    here, there = ("root", "ash") if first == "a" else ("ash", "root")
    p.walk(f"{first}@{here}:who {first}@{here}:listen")
    assert "compare" not in p.open(first, here)            # one pair of ears is not two
    p.walk(f"{second}@{there}:who {second}@{there}:compare")
    assert p.pt.flags["unmasked"] and not p.pt.flags.get("settled")
    p.walk("a@root:together")
    assert p.pt.flags["saved"] and p.owns("a", "sp.item.whistle")


def test_a_lone_hero_is_never_offered_a_companions_hands(version):
    p = Party(version).walk(FAIR + ASLEEP + "box:teeth")
    assert not {"hold", "rip2"} & p.choices()
    p.walk("door:walk wood grove:hello grove:coat root:who")
    assert not {"listen", "together"} & p.choices() and "lift" in p.choices()


def test_a_fallen_companion_no_longer_holds_the_pot(version):
    p = Party(version, 2).walk(FAIR + ASLEEP + "b@box:teeth b@box:hold")
    assert "rip2" in p.open("a", "box")
    p.close_talk()
    p.hero("b").alive, p.hero("b").hp = False, 0          # fixture
    assert "rip2" not in p.open("a", "box") and "alone" in p.choices()


def test_pressure_board_can_be_secured_at_first_inspection(version):
    p = Party(version).walk(FAIR + ASLEEP)
    p.open("a", "shelf")
    p.select("under")
    p.forward()
    p.select("prop")
    assert p.pt.flags["board"] and p.owns("a", "sp.item.medal")


def test_a_silenced_bell_does_not_teach_the_stitch(version):
    p = Party(version, 2).walk(FAIR + ASLEEP + "door:walk wood grove:hello grove:coat slope b@outcry:clamp watch:through braid:spy")
    assert p.pt.flags["passed"] and p.pt.flags["clamped"]
    assert {"creep", "attack"} <= p.choices() and "order" not in p.choices()


def test_two_listeners_and_one_revelation(version):
    p = Party(version, 2).walk(FAIR + AWAKE + CHEST + FOREST + "six:ask six:plea dais:wax girl:father2")
    assert p.pt.flags["truth"]
    assert not {"father", "father2"} & p.open("b", "girl")
    assert sum("Под утро я убила его" in t for t in p.lines) == 1


def test_wheel_can_be_operated_in_one_conversation(version):
    p = Party(version).walk(FAIR + AWAKE + CHEST + FOREST + "six:ask six:plea pot:look pot:needle ~knife girl:b_force court blade:heard "
                            + PEACE + "mill")
    p.open("a", "gate")
    for choice in ("needle", "pull"):
        p.select(choice)
        p.forward()
    assert not p.owns("a", "sp.item.needle")
    assert p.pt.flags["wheel"] and not p.pt.flags.get("free")


def test_gone_contacts_survive_reload(version):
    p = Party(version).walk("fed:call fed:mother fed:take")
    assert any(n["id"] == "fair.fed" for n in hero_view(p.pt, p.ctx, "a")["npcs"])
    p.walk("table:sit")
    p.close_talk()
    p.reload()
    assert {n["id"] for n in hero_view(p.pt, p.ctx, "a")["npcs"]} == {"fair.table"}
    p.walk("table:watch table:lips table:listen table:go house " + ASLEEP.replace("below ", ""))
    p.close_talk()
    p.reload()
    for view in (hero_view(p.pt, p.ctx, "a"), public_view(p.pt, p.ctx)):
        assert "house.cat" not in {n["id"] for n in view["npcs"]}
    p.walk("below shelf:under shelf:prop " + CHEST)
    p.close_talk()
    p.reload()
    assert p.open("a", "box") == {"leave_empty"}


@pytest.mark.parametrize("size,reply", [(1, "alone"), (2, "mother"), (3, "hands")])
def test_wedding_guest_returns_after_the_embrace(version, size, reply):
    p = Party(version, size).walk("fed:call")
    assert "бочку" in p.dialogue()["render"]["text"]
    assert {"alone", "mother", "hands"} <= p.choices()
    p.close_talk()
    p.reload()
    assert hero_view(p.pt, p.ctx, "a")["names"]["sp.npc.c1.fed"]["icon"] == "sp.art.pawn-fed"
    p.walk("fed:" + reply + " fed:take")
    assert p.owns("a", "sp.item.bread") and p.pt.flags["invite"]
    p.close_talk()
    p.open("a", "fed")
    assert p.dialogue()["node"] == "waiting"


def test_barn_discovery_outlives_first_visitors_departure(version):
    p = Party(version, 2).walk("b@fed:call b@fed:mother b@fed:take hor:look")
    p.reload()
    p.walk("b@hor:feed")
    assert p.pt.flags["cow"] and not p.owns("b", "sp.item.bread")
    assert "sp.item.bread" not in hero_view(p.pt, p.ctx, "a")["names"]


@pytest.mark.parametrize("read", [False, True])
def test_the_signature_counts_only_for_those_who_wiped_the_wax(version, read):
    p = Party(version, 2).walk(FAIR + AWAKE + CHEST + FOREST + "six:ask six:plea " + ("b@dais:wax " if read else ""))
    p.reload()
    p.walk("~knife girl:b_force court")
    assert ("sign" in p.open("a", "blade")) == read


def test_dead_operator_cannot_hold_the_survivors_turn(version):
    p = Party(version, 2).walk(FAIR + AWAKE + CHEST + FOREST + RITE + "blade:heard " + PEACE + "mill")
    p.hero("a").hp = 1
    p.walk("gate:yank*")
    assert not p.hero("a").alive and not p.dialogue() and not p.pt.pause
    p.act("b", dict(type="end_turn", hero="b"))
    p.walk("pool:knock ring:look ring:rope knot:look knot:undo dawn", "b")
    assert p.pt.outcome == "victory" and p.pt.flags["sp_missing"]
    assert not p.pt.flags.get("sacrifice")


@pytest.mark.parametrize("way,wet", [("court_to_mill", False), ("willow:look court_to_shore", False), ("court_to_shore", True)])
def test_the_two_ways_out_of_the_yard_arrive_differently(version, way, wet):
    """The bridge meets the watch that ran after the heroes; the stones lead round it to the boat; the unseen path costs time."""
    p = Party(version, 2).walk(FAIR + ASLEEP + "door:walk wood grove:hello grove:coat slope watch:lie* watch:drain hill " + RITE
                               + "blade:knock " + PEACE + way)
    assert p.pt.flags["chase"] and bool(p.pt.flags.get("wet")) == wet and bool(p.pt.flags.get("m3")) == wet
    assert (p.hero("a").pos.cell()[0] < 12) == ("shore" in way)
    p.goto("a", (12, 13)) if "shore" not in way else p.walk("pool:knock")
    assert bool(p.pt.flags.get("fought")) == ("shore" not in way)
