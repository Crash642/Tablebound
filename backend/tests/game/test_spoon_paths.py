"""The slope, the hill and the mill of the Seventh Spoon: what is told fits what has happened, in every combination the
players can reach, and nothing begins or ends by itself."""
from __future__ import annotations

import itertools

import pytest

from app.game import grid
from app.game.dialogue import close_fallen
from app.game.engine import Actor, Tx, apply, legal_moves
from game.spoon_party import Dice, Party, edition
from game.test_spoon_pilot import BEEN, look, people

UP = (*BEEN, "leshy", "forkdone")


def at(g, hero, cell):
    c = g.hero(hero)
    c.pos.x, c.pos.y = cell


def daylight(g):
    """The whole scene has been walked."""
    ss = g.pt.scenes[g.pt.scene]
    ss.explored = ["1" * len(r) for r in ss.explored]


def beside(g, cell):
    """A free cell next to ``cell``."""
    sp = g._space()
    return next(n for n in sorted(grid.neighbours(cell, sp.adjacency)) if sp.static_free(n) and n not in sp.occupied and n not in sp.blocked_objects)


def said(g, since):
    return " ".join(g.told()[since:])


# ------------------------------------------------------------------ the slope: the thread, the clapper and the watch

WATCH = {"both free": (), "Paraska pinned": ("pinp",), "Dunka pinned": ("pind",), "nobody free": ("pinp", "pind", "gate", "quiet"),
         "both gone": ("pout", "dout", "gate", "quiet")}
THREAD = (15, 11)


def on_thread(size, *flags):
    g = Party(size)
    g.jump("slope", *UP, "overheard", *flags)
    at(g, "a", beside(g, THREAD))
    n = len(g.told())
    g._ensure_turn("a")
    g.do({"type": "move", "hero": "a", "x": THREAD[0], "y": THREAD[1]})
    g.settle()
    return g, n


@pytest.mark.parametrize("size", [1, 2, 3])
@pytest.mark.parametrize("muted", [False, True])
@pytest.mark.parametrize("watch", WATCH)
def test_the_thread_tells_only_what_can_be_heard(watch, muted, size):
    g, n = on_thread(size, *WATCH[watch], *(["muted"] if muted else []))
    quiet = "quiet" in WATCH[watch]
    for _ in range(4 * size):
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.settle()
    told, f = said(g, n), g.pt.flags
    assert g.pt.flags["ringing"] and told.count("нить") >= 1
    rings = not muted and not quiet
    assert bool(f.get("rang")) == rings and ("Звон прошёл" in told) == rings and ("alend" in f) == rings, told
    if muted:
        assert "Таз промолчал" in told and "брякнула" not in told and "поползла" not in told
    if quiet and not muted:
        assert "Стеречь её больше некому" in told and "таз" not in told.lower() and "колотушк" not in told.lower()
    if rings:                                # only those who can walk go to the basin, and one lantern comes back as one
        one = watch != "both free"
        assert ("Обе идут на звук" in told) == (not one)
        assert ("Фонарь возвращается" in told, "Фонари возвращаются" in told) == (one, not one)
        assert ("Дунька идёт на звук" in told, "Параска идёт на звук" in told) == (watch == "Paraska pinned", watch == "Dunka pinned")
    assert not f.get("alarm") and not f.get("pfight")


@pytest.mark.parametrize("size", [1, 2])
@pytest.mark.parametrize("watch", [w for w in WATCH if "quiet" not in WATCH[w]])
def test_an_alarm_moves_only_those_who_can_walk(watch, size):
    g, _ = on_thread(size, *WATCH[watch])
    while not g.pt.flags.get("alarm"):
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.settle()
    here = set(people(g)) | {p.split(".")[1] for p, c in g.pt.characters.items() if c.pos.scene == "slope" and c.side == "npc"}
    assert ("pal" in here, "dal" in here) == (watch != "Paraska pinned", watch != "Dunka pinned")
    at(g, "a", beside(g, (12, 9)))
    g._ensure_turn("a")
    g.open("a", "lamp", read=False)
    assert g.node() == ("idle" if watch == "both free" else "stuck") and not {o for o in g.choices() if o != "leave_" + g.node()}


@pytest.mark.parametrize("pinned,foe,left", [("pinp", "dun", "p1"), ("pind", "para", "d1")])
def test_a_fight_with_the_free_one_leaves_the_pinned_one_in_her_place(pinned, foe, left):
    g = Party(1)
    g.jump("slope", *UP, "overheard", pinned)
    daylight(g)
    n = len(g.told())
    g._ensure_turn("a")
    walks = next(p for p in g.here() if p[0] == ("d" if foe == "dun" else "p") and p[1:].isdigit())       # she goes her round
    at(g, "a", beside(g, g.contact(walks).pos.cell()))
    g.open("a", walks)
    g.select("hit")
    assert {c.ref for c in g.pt.characters.values() if c.side == "enemy" and c.alive} == {"sp.enemy." + foe}
    assert sum("Чужие" in x or "чужие" in x for x in g.told()[n:]) == 1, "the fight is called once"
    g.fight()
    g.settle()
    told = said(g, n)
    assert g.pt.flags["gate"] and "У ворот никого" not in told and "Вторая так и стоит" in told and left in people(g)


def test_the_two_of_the_watch_are_never_both_pinned_and_gone():
    """The states that would call one fight twice or none at all cannot come together."""
    ctx = Party(1).ctx
    defs, slope = ctx.catalog.defs, ctx.scene_def("slope")
    sets = []
    for d in defs.values():
        for n in getattr(d, "nodes", None) or ():
            for o in n.options:
                for ops in (o.ops, o.fail_ops):
                    sets.append((o.condition, {x.flag for x in ops if x.op == "set_flag" and x.value}))
    sets += [(t.condition, {x.flag for x in t.ops if x.op == "set_flag" and x.value}) for t in slope.triggers]
    for a, b in (("pinp", "pout"), ("pind", "dout")):
        for x, y in ((a, b), (b, a)):
            givers = [c for c, got in sets if x in got]
            assert givers and all(y in c.flags_none for c in givers), (x, y)


# ------------------------------------------------------------------ the hill: Cherny stops everybody at the entrance

def on_hill(size, *flags, gear=None, heroes=("vityaz", "lovchiy", "znahar")):
    g = Party(size, heroes=heroes)
    for h, items in (gear or {}).items():
        g.hero(h).inventory += ["sp.item." + i for i in items]
    g.jump("hill", *UP, "gate", "devpass", "seefire", *flags)
    return g


def say(g, hero, option):
    s = g.dialogue()
    g.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": option, "hero": hero})


def lists(g, hero):
    v = look(g, hero)["world"]["dialogue"]
    return {o["text"] for o in v["options"]}


@pytest.mark.parametrize("size", [1, 2, 3])
def test_the_bear_asks_at_the_entrance_and_nobody_goes_round(size):
    g = on_hill(size)
    s = g.dialogue()
    assert s["npc"] == "hill.guard" and s["forced"] and g.node() == "start" and not g.pt.combat
    told = " ".join(g.told())
    assert told.index("оттягивает рукав") < told.index("подошёл к вам вплотную"), "his own one first, then the guests"
    h = g.pt.turn.active or "a"
    assert g.try_({"type": "dialogue_leave", "session": s["id"]}).rejection.code == "answer_needed"
    for cmd in ({"type": "move", "hero": h, "x": g.hero(h).pos.x, "y": g.hero(h).pos.y - 1}, {"type": "end_turn", "hero": h}):
        assert g.try_(cmd).rejection.code == "dialogue_active"
    g.reload()
    assert g.dialogue()["id"] == s["id"]
    # the line of the bear and the poles has no gap while he stands there
    sp = g._space()
    way = grid.distances_to(sp, [c for c in ((7, 6), (6, 6), (8, 5)) if sp.static_free(c)])
    assert way and g.hero("a").pos.cell() not in way


@pytest.mark.parametrize("item", ["pot", "rag"])
@pytest.mark.parametrize("holder", ["a", "b"])
def test_the_ointment_of_a_friend_helps_wherever_the_friend_stands(item, holder):
    g = on_hill(2, "crowgone", gear={holder: [item]})
    other = "b" if holder == "a" else "a"
    assert "Пока он занят, пустить мазь по рукам" in lists(g, holder) and "Пока он занят, пустить мазь по рукам" not in lists(g, other)
    assert not look(g)["world"]["dialogue"]["options"], "the shared screen hints at nobody's things"
    before = (g.pt.turn.active, g.pt.turn.acted)
    say(g, holder, "oint_" + item + "a")
    g.settle()
    assert g.pt.flags["bear"] and not g.pt.combat and "sp.item." + item not in g.hero(holder).inventory
    assert (g.pt.turn.active, g.pt.turn.acted) == before and g.dialogue() is None and "guard" not in g.here()


def test_the_raven_gives_the_party_away_and_the_fight_opens_the_way():
    g = on_hill(2, gear={"b": ["pot"]})
    say(g, "b", "oint_potb")
    g.settle()
    assert g.pt.combat and g.pt.flags["bearfight"] and not g.pt.flags.get("bear")
    assert "Я их у ворот видел" in " ".join(g.told())
    g.fight()
    g.settle()
    assert g.pt.flags["bear"] and not {p for p in g.here() if p.startswith("pole")}


@pytest.mark.parametrize("low", [False, True])
def test_a_lie_told_by_the_one_whose_turn_it_is_not(low):
    g = on_hill(2, "crowgone", heroes=("volhv", "volhv"))
    other = "b" if g.pt.turn.active == "a" else "a"
    g.dice.low = low
    before = g.pt.turn.active
    say(g, other, "bluff3")
    g.dice.low = False
    g.settle()
    assert g.pt.combat == low and bool(g.pt.flags.get("bear")) == (not low)
    if not low:
        assert g.pt.turn.active == before and not g.pt.turn.acted


def test_what_the_bear_mutters_is_understood_by_one_and_helps_all():
    g = on_hill(2, "crowgone", gear={"a": ["gift"]})
    assert "Прислушаться, что он ворчит" in lists(g, "a") and "Прислушаться, что он ворчит" not in lists(g, "b")
    say(g, "a", "hear")
    assert "Чьи вы" in look(g, "a")["world"]["dialogue"]["aside"] and "aside" not in look(g, "b")["world"]["dialogue"]
    assert "Чьи вы" not in look(g)["world"]["dialogue"]["text"]
    g.forward()
    assert g.node() == "start" and all("bluff1" in {o["id"] for o in b} for b in g.dialogue()["party"]["ballots"].values())


@pytest.mark.parametrize("how", ["oint_pota", "oint_potb", "bluff1", "hit"])
@pytest.mark.parametrize("size", [1, 2, 3])
def test_the_bear_is_answered_to_the_end_also_after_listening(size, how):
    """The one who understands him listens first: the page between two questions is no way out, for nobody."""
    holder = "abc"[size - 1]                          # the ointment is carried by a friend when there is one
    g = on_hill(size, *(["crowgone"] if how in ("oint_pota", "bluff1") else []), gear={"a": ["gift"], holder: ["gift", "pot"]})
    began = g.dialogue()["id"]

    def no_way_out():
        s = g.dialogue()
        assert s["id"] == began and look(g)["world"]["dialogue"]["forced"]
        assert g.try_({"type": "dialogue_leave", "session": s["id"]}).rejection.code == "answer_needed"
        for h in g.pt.heroes:
            leave = apply(g.pt, {"type": "dialogue_leave", "session": s["id"]}, g.ctx.as_actor(Actor("player", heroes=frozenset({h}))))
            assert not leave.ok
            assert g.try_({"type": "end_turn", "hero": h}).rejection

    no_way_out()
    say(g, "a", "hear")
    assert g.node() == "hear_0"
    no_way_out()
    page = look(g, "a")["world"]["dialogue"]
    g.reload()                                       # a load, a phone that comes back: the same page with the same words
    assert look(g, "a")["world"]["dialogue"] == page
    no_way_out()
    say(g, "a", "n_hear_0")
    assert g.node() == "start" and "hear" not in {o["id"] for o in g.dialogue()["render"]["options"]}
    no_way_out()
    say(g, holder if how.startswith("oint") else "a", how)
    if how == "hit":                                 # the first blow is asked for once more, and that line is no way out either
        assert g.node() == "dare"
        no_way_out()
        say(g, "a", "strike")
    g.settle()
    fought = how in ("oint_potb", "hit")
    assert g.pt.combat is fought and bool(g.pt.flags.get("bear")) is (not fought)
    if fought:
        g.fight()
        g.settle()
    assert g.pt.flags["bear"] and g.dialogue() is None and "guard" not in g.here()
    ends = [e.data["reason"] for e in g.logged("dialogue_ended") if e.data["session"] == began]
    assert ends == ["finished"], "the talk ends once and by its own answer"


def test_the_bear_waits_for_the_others_when_the_one_who_listened_falls():
    g = on_hill(2, gear={"a": ["gift"]})
    say(g, "a", "hear")
    g.hero("a").alive, g.hero("a").hp = False, 0
    tx = Tx(g.pt, g.ctx)
    close_fallen(tx)
    s = g.dialogue()
    assert s and s["hero"] == "b" and s["forced"] and not g.pt.flags.get("bear")
    # b does not understand the bear: nothing of what a heard, not now, not in the journal, not after a load
    heard = "Чьи вы, я и сам унюхаю"
    for _ in range(2):
        assert "aside" not in s["render"] and all(heard not in str(look(g, h)) for h in ("b", None))
        assert not [e for e in (*g.logs, *tx.logs) if heard in str(e.data)]
        g.reload()
        s = g.dialogue()
    g.forward()
    assert g.node() == "start" and g.pt.flags["bearheard"] and "bluff2" in g.choices(), "what it gave to all is not lost"
    assert "Прислушаться, что он ворчит" not in lists(g, "b")


def fall(g, hero):
    """The boundary case: this hero is out at this very moment (the bear himself touches nobody while he is asked)."""
    g.hero(hero).alive, g.hero(hero).hp = False, 0
    tx = Tx(g.pt, g.ctx)
    close_fallen(tx)
    g.logs.extend(tx.logs)


def calm(g):
    """All that an unconfirmed blow must not touch."""
    pt = g.pt
    return ({c.id: (c.pos.model_dump(), c.hp, c.alive, sorted(c.inventory), dict(c.equipped)) for c in pt.characters.values()},
            sorted(g.here()), pt.turn.model_dump(), pt.combat, dict(pt.flags), sorted(legal_moves(pt, g.ctx, "a")))


@pytest.mark.parametrize("size", [1, 2, 3])
def test_the_first_blow_is_confirmed_by_the_one_who_wants_it(size):
    who = "abc"[size - 1]
    g = on_hill(size, gear={who: ["gift"], "a": ["gift", "pot"]})
    say(g, who, "hear")
    g.forward()
    before, began, open_ = calm(g), g.dialogue()["id"], {h: lists(g, h) for h in g.pt.heroes}
    for _ in range(2):                                   # think better of it, as often as one likes
        old = g.dialogue()
        say(g, who, "hit")
        s = g.dialogue()
        assert g.node() == "dare" and s["hero"] == who and "party" not in s and calm(g) == before
        assert lists(g, who) == {"Ударить", "Опустить оружие"}
        late = {"type": "dialogue_choose", "session": s["id"], "step": old["step"], "option": "hit", "hero": who}
        assert g.try_(late).rejection.code == "stale_choice", "the same packet again is no second word"
        for h in g.pt.heroes:
            mine = {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "strike", "hero": h}
            if h != who:
                assert apply(g.pt, mine, g.ctx.as_actor(Actor("player", heroes=frozenset({h})))).rejection.code == "forbidden"
        g.reload()
        assert g.node() == "dare" and calm(g) == before and g.dialogue()["hero"] == who
        say(g, who, "lower")
        assert g.node() == "start" and calm(g) == before and {h: lists(g, h) for h in g.pt.heroes} == open_
        assert "Прислушаться, что он ворчит" not in lists(g, who)
    say(g, who, "hit")
    s = g.dialogue()
    say(g, who, "strike")
    again = g.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "strike", "hero": who})
    assert again.rejection
    g.settle()
    assert g.pt.combat and len([c for c in g.pt.enemies() if c.alive]) == 1 and g.pt.flags["bearfight"]
    assert [e.data["reason"] for e in g.logged("dialogue_ended") if e.data["session"] == began] == ["finished"]


@pytest.mark.parametrize("node,option", [("dare", "hit"), ("hear_0", "hear")])
def test_nobody_inherits_the_word_of_the_one_who_fell(node, option):
    g = on_hill(3, gear={"a": ["gift"], "c": ["pot"]})
    say(g, "a", option)
    assert g.node() == node
    fall(g, "a")
    s = g.dialogue()
    assert s["forced"] and not g.pt.combat and not g.pt.flags.get("bearfight")
    if node == "dare":                                   # b never said they would strike: the bear asks everybody again
        assert g.node() == "start" and sorted(s["party"]["ballots"]) == ["b", "c"]
    else:
        g.forward()
    g.reload()
    assert g.node() == "start" and not g.pt.flags.get("bearfight")
    assert g.try_({"type": "dialogue_leave", "session": s["id"]}).rejection.code == "answer_needed"
    assert "Пока он занят, пустить мазь по рукам" in lists(g, "c") and "Пока он занят, пустить мазь по рукам" not in lists(g, "b")
    say(g, "b", "hit")
    assert g.node() == "dare" and g.dialogue()["hero"] == "b"
    say(g, "b", "lower")
    say(g, "c", "oint_pota" if g.pt.flags.get("crowgone") else "oint_potb")
    g.settle()
    assert g.pt.flags.get("bear") or g.pt.combat


@pytest.mark.parametrize("size", [1, 3])
def test_an_attack_is_a_choice_and_ends_at_the_open_way(size):
    g = on_hill(size)
    say(g, "a", "hit")
    say(g, "a", "strike")
    g.settle()
    assert g.pt.combat
    g.fight()
    g.settle()
    assert g.pt.flags["bear"] and g.dialogue() is None


# ------------------------------------------------------------------ the rite begins with Yavdokha and counts by itself

STRIKES = ["Первый удар", "Второй удар", "Третий удар", "Четвёртый удар", "Пятый удар", "Шестой удар"]


@pytest.mark.parametrize("size", [1, 2, 3])
def test_the_rite_waits_for_yavdokha_and_no_empty_turn_breaks_it(size):
    g = on_hill(size, "crowgone", gear={"a": ["pot"]})
    say(g, "a", "oint_pota")
    g.settle()
    n = len(g.told())
    for _ in range(3 * size):
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.settle()
    assert not g.pt.flags.get("ritual") and not any(f"t{i}" in g.pt.flags for i in range(1, 9)) and "удар" not in said(g, n)
    g.open("a", "yav", read=False)
    assert not g.pt.flags.get("ritual"), "standing before her is not yet the beginning"
    g.select("hey")
    assert g.pt.flags["ritual"] and look(g)["scene"].get("score") != "quiet"
    n = len(g.told())
    rounds = 0
    while not g.pt.flags.get("resolved"):
        g.leave()
        assert rounds < 12 * size
        rounds += 1
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.settle()
    told = g.told()[n:]
    order = [next(i for i, x in enumerate(told) if x.startswith(s)) for s in STRIKES]
    assert order == sorted(order) and all(sum(x.startswith(s) for x in told) == 1 for s in STRIKES)
    assert sum("Седьмой удар" in x for x in told) == 1 and next(i for i, x in enumerate(told) if "Седьмой удар" in x) > order[-1]
    assert g.pt.flags["seventh"] and not g.pt.combat and g.pt.outcome is None


# ------------------------------------------------------------------ the mill: who stands where when the story speaks of them

MILL = (*BEEN, "towel", "handfree", "broke", "confess", "yavcame", "gomill", "chosen7")


def seen(g):
    from app.game import visibility
    return {c.placement for c in g.pt.characters.values()
            if c.side == "npc" and c.pos.scene == g.pt.scene and not visibility.character_secret(g.pt, c)}


def to_the_pier(g):
    g._ensure_turn("a")
    assert g.goto("a", g.contact("pool").pos.cell(), near=True)


def ask_the_river(g, *answers):
    to_the_pier(g)
    g.open("a", "pool")
    for o in ("hail", "deal", *answers):
        g.select(o)
        g.forward()


@pytest.mark.parametrize("ahead", [False, True])
@pytest.mark.parametrize("size", [1, 2, 3])
def test_the_first_look_at_the_mill_shows_what_the_story_says(ahead, size):
    g = Party(size)
    n = len(g.told())
    g.jump("mill", *MILL, *(("catahead",) if ahead else ("remorse",)))
    told, near = said(g, n), [g.hero(h).pos.cell() for h in "abc"[:size]]
    assert "зелёная рука" in told and "pier" in " ".join(g.pt.quests)
    couple = {"fed", "cat"} if ahead else {"fed0", "cat0"}
    assert seen(g) == {"pool"} | couple, "the river and the couple are in sight, the rest is still in the dark"
    for p in couple:
        x, y = g.contact(p).pos.cell()
        far = min(max(abs(x - a), abs(y - b)) for a, b in near)
        assert (far > 5) is ahead, (p, far)
    assert ("Катруся уже на пристани" in told) is ahead and ("Фёдор берёт жену за руку" in told) is not ahead
    to_the_pier(g)
    assert {"fed", "cat"} <= seen(g) and not {"fed0", "cat0"} & g.here(), "they come to the water with the heroes"


@pytest.mark.parametrize("ahead", [False, True])
def test_the_mother_first_is_no_dead_end(ahead):
    g = Party(1)
    g.jump("mill", *MILL, *(("catahead",) if ahead else ("remorse",)))
    daylight(g)
    assert g.open("a", "mom") - {"leave_start"} == {"three", "warn"}, "no fight before the party has chosen"
    g.select("warn")
    g.leave()
    ask_the_river(g, "t2", "p2")
    g.leave()
    assert g.pt.flags.get("stonepath") and "push" in g.open("a", "mom")


@pytest.mark.parametrize("ahead", [False, True])
def test_nothing_is_repaired_before_the_bargain_and_a_failed_repair_goes_on(ahead):
    g = Party(1)
    g.jump("mill", *MILL, *(("catahead",) if ahead else ("remorse",)))
    daylight(g)
    assert not {"force", "calm"} & g.open("a", "wheel") and "hook" not in g.open("a", "lever")
    g.leave()
    ask_the_river(g, "t1", "p1")
    g.leave()
    g.dice.low = True
    assert "force" in g.open("a", "wheel")
    n = len(g.told())
    g.select("force")
    g.settle()
    told = said(g, n)
    assert g.pt.flags["jammed"] and "Багор соскальзывает" in told and "Слово даёшь?" in told
    assert sum(bool(g.pt.flags.get(f)) for f in ("fin7", "fin8", "fin9")) == 1, "the story goes on to an end of its own"


# ------------------------------------------------------------------ the mill: the repair is decided once
# The validator warns that ``repairend`` is set by two triggers (``spin`` on ``wheel``, ``jam`` on ``jammed``). The two
# tests below show why both can never happen in one party: over the conditions of the edition, and with the rules at work.

WHEEL = ("cleared", "jammed", "drained", "wheel")


def _writers():
    """Every answer of the campaign that changes the wheel: (name, needs, forbids, what it sets) by its real conditions."""
    from app.game.engine import build_catalog
    for did, d in build_catalog(edition()).defs.items():
        for n in getattr(d, "nodes", None) or ():
            for o in n.options:
                for tail, ops in (("", o.ops), ("!", o.fail_ops)):
                    sets = {x.flag for x in ops or () if x.op == "set_flag"} & set(WHEEL)
                    if sets:
                        c = o.condition
                        yield f"{did}#{n.id}/{o.id}{tail}", set(c.flags_all) & set(WHEEL), set(c.flags_none) & set(WHEEL), sets


def test_the_wheel_never_both_turns_and_jams():
    ways = list(_writers())
    assert sorted(w for w, *_ in ways) == ["sp.dlg.c8.gate#quiet/calm", "sp.dlg.c8.gate#quiet/calm!", "sp.dlg.c8.gate#work/force",
                                           "sp.dlg.c8.gate#work/force!", "sp.dlg.m.lever#ready/turn", "sp.dlg.m.lever#start/hook"]
    raw = edition().model_dump_json()
    assert sum(raw.count(f'"op":"set_flag","flag":"{f}"') for f in WHEEL) == sum(len(x) for *_, x in ways), "and nothing else sets them"
    met, todo = {frozenset()}, [frozenset()]
    while todo:
        now = todo.pop()
        for _, needs, forbids, sets in ways:
            if needs <= now and not forbids & now and (new := now | sets) not in met:
                met.add(new)
                todo.append(new)
    assert not [s for s in met if {"wheel", "jammed"} <= s] and not [s for s in met if {"cleared", "jammed"} <= s]
    assert {frozenset({"cleared", "wheel"}), frozenset({"cleared", "drained", "wheel"}), frozenset({"jammed"}),
            frozenset({"drained", "jammed"})} <= met, "all four ends are there"


@pytest.mark.parametrize("lucky", [True, False])
def test_the_words_at_the_wheel_are_of_the_water_that_is_there(lucky):
    """B5.3 §2: with the water led away the trunk is not held by its pressure any more. Both heroes read the same, after a turn and
    after a loaded save too; what is asked, how hard it is and how many tries there are has not changed."""
    def reads(who, name="wheel"):
        g.open(who, name)
        r = g.dialogue()["render"]
        out = g.node(), r["text"], {o["id"]: (o.get("check") or {}).get("difficulty") for o in r["options"]}
        g.leave()
        return out

    g = Party(2)
    g.jump("mill", *MILL, "remorse")
    daylight(g)
    ask_the_river(g, "t1", "p1")
    g.leave()
    pressed = reads("a")
    assert pressed == reads("b") and pressed[0] == "work" and pressed[1].startswith("Ствол держит напором") and set(pressed[2]) == {"force", "leave_work"}
    g.open("b", "lever")
    g.select("see")
    g.forward()
    g.select("hook")
    g.leave()
    quiet = reads("a")
    assert quiet == reads("b") and quiet[0] == "quiet" and set(quiet[2]) == {"calm", "leave_quiet"}
    assert "напор" not in quiet[1] and quiet[1].startswith("Под колесом тихо.") and quiet[1].endswith(pressed[1][pressed[1].index("Попытка одна"):])
    g.reload()
    assert reads("b") == quiet == reads("a")
    checks = {o.id: (o.check.stat, o.check.difficulty) for n in g.ctx.catalog.get("sp.dlg.c8.gate").nodes for o in n.options if o.check}
    assert checks == {"force": ("strength", "hard"), "calm": ("strength", "normal")}
    g.dice.low = not lucky
    g.open("a", "wheel")
    g.select("calm")
    g.leave()
    g.dice.low = False
    if not lucky:                                        # broken: neither the water nor a second try is spoken of
        for h in "ab" if not g.over else "":
            assert reads(h)[0] == reads(h, "lever")[0] == "jam"
        return
    assert reads("b")[:2] == ("clear", "Под колесом чисто. Не хватает только воды.") and reads("a", "lever")[0] == "ready"
    g.reload()
    g.open("b", "lever")
    g.select("turn")
    g.leave()
    assert reads("a")[0] == reads("b", "lever")[0] == "go"


@pytest.mark.parametrize("size", [1, 2])
@pytest.mark.parametrize("lucky", [True, False])
@pytest.mark.parametrize("drain", [False, True])
def test_the_repair_ends_once_by_the_wheel_or_by_the_jam(drain, lucky, size):
    g = Party(size)
    g.jump("mill", *MILL, "remorse")
    daylight(g)
    ask_the_river(g, "t1", "p1")
    g.leave()
    if drain:
        assert "hook" not in g.open("a", "lever")
        g.select("see")
        g.forward()
        g.select("hook")
    who = "ab"[size - 1]
    way = "calm" if drain else "force"
    assert way in g.open(who, "wheel") and len({"calm", "force"} & g.choices()) == 1, "one way to try, by where the water runs"
    g.dice.low = not lucky
    g.select(way)
    g.leave()
    g.dice.low = False
    if drain and lucky:
        assert not g.pt.flags.get("repairend") and not {"calm", "force"} & g.open("a", "wheel"), "the water is not back yet"
        assert "turn" in g.open("a", "lever")
        g.select("turn")
        g.leave()
    assert bool(g.pt.flags.get("wheel")) is lucky and bool(g.pt.flags.get("jammed")) is not lucky
    if not g.over:                                       # nothing at the wheel or the lever can decide it again
        for h in "ab"[:size]:
            for name in ("wheel", "lever"):
                assert not {"force", "calm", "turn", "hook"} & g.open(h, name)
                s = g.dialogue()
                for o in ("force", "calm", "turn", "hook"):
                    assert g.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": o}).rejection
                g.leave()
    ends = [e for e in g.logged("quest_done") if "repair" in str(e.data)]
    assert len(ends) == 1, [e.data for e in ends]
    assert not (g.pt.flags.get("wheel") and g.pt.flags.get("jammed"))
