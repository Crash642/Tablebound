"""Walks the Seventh Spoon from the wedding to an end of the story by the commands a player has, and nothing else: go
somewhere, speak, answer, strike, end the turn, leave the scene. No fact is written into the state by hand.

A route is a line of steps: ``npc:option`` speak and come to that answer (``option*`` = its check fails), ``+flag`` end
turns until this has come about, ``@x,y`` walk there, ``>scene`` leave together. The faces of the checks are given (high,
or low with ``*``): a route proves that a way exists, it says nothing about how often it succeeds. Fights are thrown
with ordinary dice of the seed."""
from __future__ import annotations

import copy
import dataclasses
import random
from collections import deque

from app.game.engine import _condition_ok, Tx
from game.spoon_party import Dice, Party


class Given(Dice):
    """Checks take the given faces; everything thrown in a fight is ordinary chance."""

    def __init__(self, seed=1):
        super().__init__()
        self.random, self.fair = random.Random(seed), False

    def draw(self, seed, cursor, lo, hi):
        return self.random.randint(lo, hi) if self.fair and not self.faces else super().draw(seed, cursor, lo, hi)


class Lost(AssertionError):
    pass


# ---------------------------------------------------------------------- the way of the story
# The wedding: nobody drinks, Fedir is heard out on the bench (or left alone there).
FEAST = "fed:knock fed:bread ost:hold +fedcalls fed2:evening dance:f_dance table:sit "
SOBER, DRUNK = "table:watch table:why ", "table:raise "
HEARD, ALONE = "fedb:sit fedb:home >house ", "fedb:home >house "
# The house: Katrusia confides, or the night passes without her word.
TRUST = "ser:whist ser:bowl bed:feel stove:near kat:win fed:boot kat:alone kat:a_whis fed:guard fed:conf fed:flygo fed:shake cellar:open >below "
COLD = "fed:boot fed:guard fed:cold fed:flygo fed:shake cellar:open >below "
# The cellar, the wood, the slope: the patrol is fought, the devil at the braids is passed unseen.
DOWN = "box:pry box:pot >wood "
WOOD = "grove:rid grove:a4 gap0:right root:{cord} >slope "
SLOPE = "p1:hit devil:sneak >hill "


def road(size=1, trust=True, drunk=False, slope=True):
    """From the first step at the wedding to the top of the hill."""
    return (FEAST + (DRUNK if drunk else SOBER) + (HEARD + TRUST if trust else ALONE + COLD) + DOWN
            + WOOD.format(cord="one" if size == 1 else "two") + (SLOPE if slope else ""))


RITE = "guard:hit guard:strike yav:hey pot:board +t4 pot:knock +t5 pot:find +t7 pot:call +lastring "
WASHED = "guard:hit guard:strike yav:hey pot:board bucket:take +t2 pot:wash +t4 pot:knock +t5 pot:find +t7 pot:call +lastring "
YARD = "guard:hit guard:strike yav:hey +lastring >court fed:take gate:outa cat:conf cat:towel bench:ok +yavcame cat:c_bind cat:c_give cat:c_mill "
WHEEL = "pool:t1 pool:p1 wheel:door lever:see lever:hook "
STONE = "pool:t2 pool:p2 mom:warn mom:push "


@dataclasses.dataclass(frozen=True)
class End:
    flag: str               # the fact the story ends with
    scene: str              # the last scene
    outcome: str
    trust: bool             # which of the two roads leads there
    way: str                # from the top of the hill to the last answer
    needs: tuple = ()       # facts that must stand before the last answer
    lacks: tuple = ()       # facts that must not


ENDS = {
    "1": End("fin1", "dawn", "victory", True, RITE, ("trust", "board", "knocked", "found", "t7"), ("ate",)),
    "2": End("fin2", "late", "neutral", False, RITE, ("board", "knocked", "found", "t7"), ("ate", "trust")),
    "3": End("fin3", "late", "neutral", True, YARD + "cat:yes", ("seventh", "yavcame", "heardbind", "heardgive", "heardmill")),
    "4": End("fin4", "late", "neutral", True, YARD + "cat:yes1", ("seventh", "yavcame", "remorse", "support", "resolve")),
    "5": End("fin5", "after", "defeat", False, YARD + "cat:yes2 cat:go", ("seventh", "yavcame", "wavered"), ("resolve", "stopped")),
    "6a": End("fin6a", "dawn", "victory", True, YARD + "cat:go1 >mill pool:hail pool:deal " + WHEEL + "wheel:calm lever:turn pool:pay",
              ("gomill", "repair", "drained", "cleared", "wheel"), ("jammed",)),
    "6b": End("fin6b", "dawn", "victory", True, YARD + "cat:go1 >mill pool:hail pool:deal " + STONE + "stone:good",
              ("gomill", "stonepath", "momdead")),
    "7": End("fin7", "late", "neutral", False, YARD + "cat:go2 >mill pool:hail pool:deal " + WHEEL + "wheel:calm*",
             ("gomill", "repair", "drained"), ("resolve", "cleared")),
    "8": End("fin8", "late", "neutral", True, YARD + "cat:go1 >mill pool:hail pool:deal pool:terms " + WHEEL + "wheel:calm*",
             ("gomill", "repair", "drained", "resolve", "asked_terms"), ("cleared",)),
    "9": End("fin9", "late", "neutral", True, YARD + "cat:go1 >mill pool:hail pool:deal " + WHEEL + "wheel:calm*",
             ("gomill", "repair", "drained", "resolve"), ("asked_terms", "cleared")),
    "10": End("fin10", "after", "defeat", True, YARD + "cat:go1 >mill pool:hail pool:deal " + STONE + "stone:ill",
              ("gomill", "stonepath", "momdead")),
}
FINS = frozenset(e.flag for e in ENDS.values())


class Walk(Party):
    def __init__(self, size=1, seed=1, mode="solo", dice=None, **kw):
        self.steps, self.last, self.turned, self.still = [], None, None, False
        super().__init__(size, mode=mode, dice=dice or Given(seed), **kw)

    # ------------------------------------------------------------------ fights with ordinary dice
    def do(self, cmd):
        if hasattr(self.dice, "fair"):
            self.dice.fair = self.pt.combat or cmd["type"] in ("move", "end_turn", "ack")
        try:
            return super().do(cmd)
        finally:
            if hasattr(self.dice, "fair"):
                self.dice.fair = False

    # ------------------------------------------------------------------ conversations
    def person(self, name):
        """The placement this name stands for now: those who wander have one for every place (``kat`` = kat1, kat2)."""
        here = self.here()
        return name if name in here else next((p for p in sorted(here) if p.rstrip("0123456789") == name.rstrip("0123456789")), name)

    def meet(self, hero, name):
        """Come up and speak; the one who walks about is followed."""
        for _ in range(30):
            who = self.person(name)
            c = self.contact(who)
            if who not in self.here():
                self._ensure_turn(hero)
                self.do({"type": "end_turn", "hero": hero})
                self.after()
                continue
            self.leave()
            self.goto(hero, c.pos.cell(), near=True, stop=lambda g: self.person(name) != who)
            self.leave()
            self._ensure_turn(hero)
            if self.person(name) == who and not self.over:
                out = self.try_({"type": "dialogue_start", "hero": hero, "npc": c.id})
                self.settle()
                if out.ok:
                    self.forward()
                    return
        raise Lost(f"{name} cannot be met; here are {sorted(self.here())}")

    def _talk(self, name):
        d = self.ctx.catalog.defs[self.contact(name).ref]
        return self.ctx.catalog.defs[d.dialogues[0]]

    def _field(self, talk, wanted):
        """How many answers separate every node of this conversation from the wanted one."""
        nodes = {n.id: n for n in talk.nodes}
        far = {n.id: 0 for n in talk.nodes if any(o.id in wanted for o in n.options)}
        q = deque(far)
        back = {}
        for n in nodes.values():
            for o in n.options:
                if o.next:
                    back.setdefault(o.next, []).append(n.id)
        while q:
            cur = q.popleft()
            for p in back.get(cur, []):
                if p not in far:
                    far[p] = far[cur] + 1
                    q.append(p)
        return nodes, far

    def say(self, hero, name, wanted, low=False):
        """Come to one of the ``wanted`` answers of this partner by the shortest talk and give it."""
        talk = self._talk(self.person(name))
        nodes, far = self._field(talk, wanted)
        s = self.dialogue()
        if not (s and s["npc"] == self.contact(self.person(name)).id):
            self.meet(hero, name)
        for _ in range(60):
            if self.dialogue() is None:
                raise Lost(f"{name}:{wanted}: the talk is over; {sorted(f for f in self.pt.flags if self.pt.flags[f])[-12:]}")
            offered = self.choices()
            option = next((o.id for o in nodes[self.node()].options if o.id in wanted and o.id in offered), None)
            if option:
                self.last = (name, self.node(), option, next(o.text for o in nodes[self.node()].options if o.id == option))
                self.dice.low = low
                self.select(option)
                self.dice.low = False
                self.after()
                return
            ways = [(far[o.next], o.id) for o in nodes[self.node()].options if o.id in offered and o.next in far]
            if not ways and "@more" not in offered:
                raise Lost(f"{name}:{wanted} from {self.node()}: {offered}")
            self.select(min(ways)[1] if ways else "@more")
        raise Lost(f"{name}:{wanted}")

    def after(self):
        """What an answer has led to: a fight is fought, a told line is read to its end."""
        self.settle()
        if self.pt.combat:
            (self.perish if self.still else self.fight)()
        if self.dialogue():
            self.forward()

    # ------------------------------------------------------------------ the route
    def branch(self):
        """The same game going on apart from here: the state is replaced by every command, never changed in place."""
        twin = copy.copy(self)
        twin.dice, twin.logs, twin.steps = copy.deepcopy(self.dice), list(self.logs), list(self.steps)
        twin.ctx = dataclasses.replace(self.ctx, rng=twin.dice)
        return twin

    def step(self, word):
        """One step; ``turned`` keeps the step that brought an end of the story and the facts that stood before it."""
        before = self.true()
        self._step(word)
        if self.turned is None and FINS & self.true():
            self.turned = (word, before)

    def _step(self, word):
        self.steps.append(word)
        if self.over:
            raise Lost(f"the game is over before {word}")
        if word.startswith("+"):
            for _ in range(20 * len(self.pt.heroes)):
                self.settle()
                if self.pt.flags.get(word[1:]):
                    return
                if self.pt.combat:
                    self.fight()
                    continue
                self.close_talk()
                self.do({"type": "end_turn", "hero": self.pt.turn.active})
            raise Lost(f"{word} never comes")
        if word.startswith("@"):
            x, y = map(int, word[1:].split(","))
            self.goto(self.living()[0], (x, y))
            return self.after()
        if word.startswith(">"):
            return self.leave_for(word[1:])
        who, _, rest = word.rpartition("@")
        name, _, option = rest.partition(":")
        talk = self._talk(self.person(name))
        options = [o.id for n in talk.nodes for o in n.options]
        low, option = option.endswith("*"), option.rstrip("*")
        tx = Tx(self.pt, self.ctx)
        hero = self.hero(who or self.living()[0])
        fits = [o.id for n in talk.nodes for o in n.options if o.id.rstrip("0123456789") == option.rstrip("0123456789")
                and (o.id == option or option not in options) and _condition_ok(tx, o.condition, hero)] or [option]
        self.say(hero.id, name, fits, low)

    def leave_for(self, scene):
        self.settle()
        self.close_talk()
        tx = Tx(self.pt, self.ctx)
        ways = [t for t in self.ctx.version.campaign.transitions if t.from_scene == self.pt.scene and t.to_scene == scene
                and _condition_ok(tx, t.condition, None)]
        if not ways:
            raise Lost(f"no way from {self.pt.scene} to {scene}")
        points = {p.id: (p.cell.x, p.cell.y) for p in self.ctx.map_for(self.ctx.scene_def(self.pt.scene)).points if p.cell}
        self.last = ("exit", self.pt.scene, ways[0].id, scene)
        self.gather(points[ways[0].from_point])
        self.close_talk()
        first = self.living()[0]
        self.act(first, {"type": "travel", "hero": first, "transition": ways[0].id})
        assert self.pt.scene == scene or self.over, (self.pt.scene, scene)
        self.after()

    def walk(self, route):
        for word in route.split():
            self.step(word)
        return self

    def finish(self, end):
        """From the top of the hill to the last scene of this end."""
        self.walk(end.way)
        self.leave_for(end.scene)
        return self

    def perish(self):
        """The fight is on and nobody lifts a hand until it is over."""
        assert self.pt.combat
        for _ in range(400):
            self.settle()
            if self.over or not self.pt.combat:
                return self
            self.do({"type": "end_turn", "hero": self.pt.turn.active})
        raise Lost("nobody has won")

    def true(self):
        return {f for f, v in self.pt.flags.items() if v}
