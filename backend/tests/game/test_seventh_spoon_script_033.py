"""The seven corrections of the Seventh Spoon asked for after the owner's reading (0.3.3), played by ordinary commands."""
import pytest

from game.test_seventh_spoon import FLIGHT, FOREST, OPEN, RITUAL, Party, version  # noqa: F401

FRIENDLESS = FOREST.replace("grove:0 :2 :10", "grove:0 grove:3").replace("watch:0", "watch:2")      # the coat inside out: Leshy lets them by, no friend
QUIET = "box:3 door:1 slope fan:0 watch:2 braid:0 :1 hill dais:0 dais:1 "     # by air, and nobody raised the alarm
KEPT = OPEN.replace(" stove:1 cellar:1", " cellar:3")      # the bag of herbs is found and stays with the heroes
NEVER = KEPT.replace(" bed:0", "")                               # nobody looked under the pillow
ASLEEP = RITUAL.replace("girl:0 :10", "girl:1 :11")                                 # Fedor sees the rite in his sleep
WAY = {"o0", "o1", "o2", "o3", "o4"}                                  # Leshy, the whistle, a stone, the charm, a lie


class Heard(Party):
    """A party that also writes down every line of the conversations it has."""
    def __init__(self, *a, **k):
        self.lines = []
        super().__init__(*a, **k)

    def do(self, cmd):
        out = super().do(cmd)
        if (s := self.dialogue()) and s["render"]["text"] not in self.lines[-1:]:
            self.lines.append(s["render"]["text"])
        return out

    def told(self):
        texts = self.ctx.version.campaign.texts
        return [texts[e.data["text_id"]] for e in self.logged("narrative") if e.data.get("text_id") in texts]

    def open(self, hero, name):
        if self.dialogue():
            self.close_talk()
        target = self.contact(name)
        assert self.goto(hero, target.pos.cell(), near=True)
        self.act(hero, dict(type="dialogue_start", hero=hero, npc=target.id))
        return {o["id"] for o in self.dialogue()["render"]["options"] if o["available"]}


def where(lines, part):
    found = [i for i, text in enumerate(lines) if part in text]
    assert len(found) == 1, (part, found)
    return found[0]


@pytest.mark.parametrize("route,wheel", [(QUIET, False), (FRIENDLESS, False), (FRIENDLESS, True)])
def test_the_water_spirit_brings_up_the_ring_before_he_is_asked(version, route, wheel):
    p = Heard(version, 1)
    p.walk(OPEN + route + RITUAL + "road:0 well:3 :4 mill")
    if wheel:
        p.walk("gate:2 gate:4 gate:5" if p.owns("a", "sp.item.needle") else "gate:2 gate:3 gate:5")
    p.walk("pool:1" if wheel else "pool:3")
    asked = where(p.lines, "Нам бы петли с жернова снять")
    assert where(p.lines, "А четвёртый кому?") < asked < where(p.lines, "крюк-то в моём омуте") < where(
        p.lines, "Ты можешь снять клятву с Катруси?") < where(p.lines, "сниму клятву")
    assert p.dialogue()["node"] == "offer"


@pytest.mark.parametrize("first", ["", "cat:2 "])
def test_katrusya_explains_whom_the_oath_can_reach(version, first):
    p = Heard(version, 1)
    p.walk(OPEN + FOREST + RITUAL.replace(":5 ", ""))
    p.close_talk()
    if first:
        p.walk("cat:3")
        p.close_talk()
        p.walk("cat:4")
    else:
        p.walk("cat:5")
    assert where(p.lines, "Явдоха ослабила одну петлю") < where(p.lines, "Она ведь шестая за тем столом") < where(
        p.lines, "С чужих ей взять нечего") < where(p.lines, "если снять все семь")
    assert p.pt.flags["oath"]


@pytest.mark.parametrize("start,rite,says,never", [
    (OPEN, RITUAL, "Я слышал, что она отказалась", "мешочек тот где"),
    (KEPT, ASLEEP, "А мешочек тот где? Я же просил вас его сжечь", "Почему же я всё время засыпаю"),
    (NEVER, ASLEEP, "Почему же я всё время засыпаю", "мешочек тот где"),
])
def test_fedor_remembers_the_bag_he_asked_to_burn(version, start, rite, says, never):
    p = Heard(version, 1)
    p.walk(start + (FOREST if start == OPEN else FOREST.replace("door:3", "door:6")) + rite.split("court")[0] + "court")
    told = p.told()
    assert where(told, says) and not [t for t in told if never in t]
    kept = p.owns("a", "sp.item.sleep")
    assert kept == (start == KEPT) == any("Не сожгли, Федя" in t for t in told) == any("сморило" in t for t in told)


@pytest.mark.parametrize("fair,has,lacks", [("", "o15", "o4"), ("yav:0 ", "o4", "o15")])
def test_nobody_knows_of_the_mothers_herbs_without_the_fair(version, fair, has, lacks):
    p = Heard(version, 1)
    p.walk(fair + OPEN + FOREST + "pot:0 pot:1 girl:0 :10 :2")
    choices = {o["id"] for o in p.dialogue()["render"]["options"]}
    assert has in choices and lacks not in choices
    p.walk(":" + has[1:])
    assert any("Чтоб" in t and "на гору не увязался" in t for t in p.told())
    assert not {"o4", "o15"} & {o["id"] for o in p.dialogue()["render"]["options"]}


def test_the_riddle_of_leshy_has_no_hint(version):
    p = Party(version, 1)
    p.walk(OPEN + "box:3* door:3 wood grove:0 :2")
    assert p.dialogue()["node"] == "riddle"
    assert {o["id"] for o in p.dialogue()["render"]["options"] if not o["id"].startswith("leave")} == {"o10", "o11", "o12"}


@pytest.mark.parametrize("state", ["moss", "busy", "both", "ready"])
@pytest.mark.parametrize("reload", [False, True])
def test_the_watch_offers_the_same_ways_when_a_companion_comes_back_to_it(version, state, reload):
    """The thread is off, the raven is busy, the first hero steps back: whoever comes next uses what they carry."""
    p = Heard(version, 2, "no_gm")
    p.walk(OPEN + FOREST.split("straw")[0])
    for h in ("a", "b"):
        for item in ("sp.item.whistle", "sp.item.medal"):
            if p.owns(h, item):
                p.hero(h).inventory.remove(item)
    p.hero("b").inventory.extend(["sp.item.whistle", "sp.item.medal"])
    p.walk({"moss": "straw:0 straw:3", "both": "straw:0 straw:3 watch:10", "busy": "straw:1 watch:10",
            "ready": "straw:1 outcry:2 watch:10"}[state])
    if p.dialogue():
        p.close_talk()
    p.act("a", dict(type="end_turn", hero="a"))
    if reload:
        p.pt = type(p.pt).model_validate_json(p.pt.model_dump_json())
    more = {"moss": {"o5", "o10"}, "busy": {"o6"}, "both": {"o5"}, "ready": {"o6", "o11"}}[state] | {"o7"}
    seen = p.open("b", "watch")
    assert p.dialogue()["node"] == state
    assert {o for o in seen if not o.startswith("leave")} == WAY | more
    # the other one is offered everything but the things that are not theirs, and is not told whose they are
    mine = p.open("a", "watch")
    assert {o for o in mine if not o.startswith("leave")} == (WAY - {"o1", "o3"}) | more
    p.close_talk()
    p.open("b", "watch")
    p.walk(":1" if state in ("both", "moss") else ":3", "b")
    assert p.pt.flags["passed"] and not p.pt.flags.get("alarm")
    assert p.owns("b", "sp.item.whistle") == (state not in ("both", "moss")) and p.owns("b", "sp.item.medal")


def test_the_towel_is_untied_before_fedor_runs(version):
    p = Heard(version, 1)
    p.walk(OPEN + FOREST + RITUAL + "well:3 :4 mill pool:3 :7 dawn")
    line = p.told()[where(p.told(), "залаял Серко")]
    assert line.index("развязала рушник") < line.index("рванулся")
