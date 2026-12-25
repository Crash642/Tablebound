"""The corrections of the Seventh Spoon asked for after the owner's reading (0.3.3), played by ordinary commands."""
import pytest

from game.test_seventh_spoon import ASLEEP, AWAKE, CHEST, FAIR, FOREST, PEACE, RITE, Party, version  # noqa: F401

START = FAIR + AWAKE + CHEST + FOREST
FRIENDLESS = FAIR + ASLEEP + "door:walk wood grove:hello grove:coat slope watch:lie hill "      # the coat inside out: Leshy lets them by, no friend
KEPT = "bed:feel bed:steal " + ASLEEP                                # the bag of herbs is found and stays with the heroes


def where(lines, part):
    found = [i for i, text in enumerate(lines) if part in text]
    assert len(found) == 1, (part, found)
    return found[0]


@pytest.mark.parametrize("wheel", [False, True])
def test_the_water_spirit_names_his_price_before_any_bargain(version, wheel):
    p = Party(version).walk(FRIENDLESS + RITE + "blade:knock " + PEACE + "mill")
    if wheel:
        p.walk("gate:yank gate:pull")
    assert p.open("a", "pool") - {"leave_start"} == {"knock"}
    p.select("knock")
    p.forward()
    assert where(p.lines, "Засыпал я под стук колеса") < where(p.lines, "красный от бессонницы глаз")
    assert ("wheel" in p.choices()) == wheel and "lie" not in p.choices()
    if not wheel:                                                    # the trick needs the custom he grumbles about
        p.select("share")
        p.forward()
        assert where(p.lines, "А четвёртый кому?") and "lie" in p.choices()


def test_katrusya_explains_whom_the_oath_can_reach(version):
    p = Party(version).walk(START + RITE + "blade:heard cat:oath")
    assert where(p.lines, "Явдоха ослабила одну петлю") < where(p.lines, "С чужих ей взять нечего")
    assert p.pt.flags["oath"] and "ask" in p.choices()


@pytest.mark.parametrize("house,said", [(AWAKE, False), (KEPT, True), (ASLEEP, False)])
def test_fedor_is_told_of_the_bag_only_by_those_who_kept_it(version, house, said):
    p = Party(version).walk(FAIR + house + CHEST + FOREST + RITE + "blade:knock")
    assert p.owns("a", "sp.item.sleep") == said
    assert ("bag" in p.open("a", "fedb")) == said


@pytest.mark.parametrize("fair,has,lacks", [("", None, {"dogherb", "dogyav"}), ("yav:buy yav:under ", "dogyav", {"dogherb"})])
def test_nobody_knows_of_the_herbs_without_the_fair(version, fair, has, lacks):
    p = Party(version).walk(fair + FAIR + "dog:bowl")
    ids = p.open("a", "cat")
    assert (has in ids) if has else ("dogname" in ids)
    assert not lacks & ids


def test_the_riddle_of_leshy_has_no_hint(version):
    p = Party(version).walk(FAIR + ASLEEP + "door:walk wood grove:hello grove:riddle")
    assert p.dialogue()["node"] == "trees"
    assert p.choices() == {"oak", "alder", "pine"}


@pytest.mark.parametrize("state", ["fresh", "talking", "muted"])
@pytest.mark.parametrize("reload", [False, True])
def test_the_watch_offers_the_same_ways_when_a_companion_comes_back_to_it(version, state, reload):
    """Whoever comes to the gate uses what they carry, and nobody is told who carries the rest."""
    p = Party(version, 2).walk(FAIR + ASLEEP + "door:walk wood grove:hello grove:coat slope")
    p.hero("b").inventory.extend(["sp.item.whistle", "sp.item.medal"])          # fixture
    p.walk({"fresh": "", "talking": "a@watch:chat", "muted": "a@outcry:clamp"}[state])
    if p.dialogue():
        p.close_talk()
    if reload:
        p.reload()
    more = {"fresh": {"chat"}, "talking": set(), "muted": {"through"}}[state] | {"lie", "rock", "spy"}
    assert {o for o in p.open("b", "watch") if not o.startswith("leave")} == more | {"amulet", "hawk"}
    assert {o for o in p.open("a", "watch") if not o.startswith("leave")} == more
    p.walk("b@watch:amulet")
    assert p.pt.flags["passed"] and not p.pt.flags.get("alarm")
    assert p.owns("b", "sp.item.whistle") and p.owns("b", "sp.item.medal")


def test_the_towel_is_untied_before_fedor_runs(version):
    p = Party(version).walk(START + RITE + "blade:heard " + PEACE + "mill gate:yank gate:pull pool:knock pool:wheel dawn")
    line = p.told()[where(p.told(), "залаял Серко")]
    assert line.index("развязала рушник") < line.index("рванулся")
