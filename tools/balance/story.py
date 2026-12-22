"""Story player for dialogue-driven campaigns: a SEPARATE family of strategies, never pooled with ``agent.PartyAgent``.

Why it exists: the shipped agent reopens a conversation only when something it can see changes (a quest, an item, an
object, an exit). In «The Seventh Spoon» almost every step of the story is a world flag set by an answer, so the shipped
agent never returns to a contact that has just received a new answer and stops for lack of ideas. This player remembers
that «something happened» after every new answer and goes round the known contacts again, as a person at the table does.

What it may know (``observable``): each living hero's own ``hero_view`` and the conversation as rendered for the speaker
— nothing else. Answers are judged by the words on the button («• бой», «риск 2 ОЗ», «−3 ОЗ»), never by their hidden
consequences. ``POLICIES`` are labelled strategies; ``plan`` policies are ROUTES written by someone who knows the
scenario (knowledge label ``route``) and use ordinary dice like everyone else.

``Recorder`` only measures. It reads the engine's logs, flags and definitions; no decision reads the recorder.

The table of docs/BALANCE.md (every hero alone, every pair, twelve trios — the compositions and dice of matrix.py):

    python -X utf8 -m tools.balance.story --out DIR/spoon.json [--strategy story] [--workers 4]
    python -X utf8 -m tools.balance.story --table DIR/spoon.json
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any

from tools.balance.agent import FAR, Goal, PartyAgent, Unfinished
from app.game import grid
from app.game.engine import Tx, condition_ok

CANCEL = re.compile(r"^(К карте|Отложить|Убрать руку)")
FIGHT = re.compile(r"бой|сразиться|обнажить|ударить по|войти в логово|прорваться силой|сторожа", re.I)
ALARM = re.compile(r"тревог", re.I)
DECLARED = re.compile(r"риск|промах|−\s*\d|потеряет|разбить|потерять навсегда", re.I)
COST = re.compile(r"−\s*(\d+)\s*ОЗ|потеряет\s+(\d+)\s+ОЗ|риск\s+(\d+)\s+ОЗ")
HEAL = re.compile(r"\+\s*\d+\s*ОЗ")

# the contacts named by the goal line of a scene (what a player who reads the journal hint walks to first)
HINT = {
    "fair": ("fed", "table"), "house": ("cat", "stove", "cellar"), "below": ("door",), "wood": ("grove", "bird"),
    "slope": ("watch", "braid"), "hill": ("girl",), "court": ("blade", "cat", "well"), "mill": ("pool", "ring"),
}
MAIN_QUEST = {"fair": "sp.q.invite", **{s: f"sp.q.{s}" for s in
                                        ("house", "below", "wood", "slope", "hill", "court", "mill")}}


@dataclass(frozen=True)
class Policy:
    name: str
    order: str = "near"          # near | hint | all
    risk: str = "mixed"          # mixed | safe | bold | shown
    coop: str = "shared"         # shared | leader | solo_doer | split
    delegate: bool = True        # a check goes to the living hero with the better stat
    retry: bool = False          # a failed check is tried again by every other hero
    heal: bool = True
    combat: str = "normal"       # normal | choke | behind_tank
    linger: int = 8              # goal done: contacts never opened within N cells are still visited (99 = everything)
    plan: tuple = ()             # ((scene, "npc:oN npc:oN ..."), ...): a route written with the scenario open
    knowledge: str = "observable"
    ru: str = ""
    patient: bool = False        # out of steps next to unexplored floor: keep that edge for the next turn. The saved suites
    #                              were played without it (the edge was put off until the «second look»); see suite «patient»


P = Policy
POLICIES = {p.name: p for p in (
    P("story", ru="обычный любопытный стол: ближайшее незнакомое, ответы без системы, проверку делает лучший"),
    P("hint", order="hint", risk="safe", linger=0, ru="идёт по строке задания, выбирает тихие ответы, сразу уходит"),
    P("talk_all", order="all", linger=99, ru="поговорить со всеми и открыть всю карту, потом уходить"),
    P("no_risk", risk="safe", ru="отказ от каждого рискованного ответа, пока есть другой"),
    P("bold", risk="bold", ru="сначала драка и проверки"),
    P("one_hero", coop="solo_doer", ru="всё делает первый герой, остальные пропускают ходы"),
    P("leader", coop="leader", ru="действует первый герой, остальные идут рядом и дерутся"),
    P("split", coop="split", ru="отряд расходится по карте"),
    P("retry_all", retry=True, ru="проваленную проверку повторяет каждый герой"),
    P("no_delegate", delegate=False, ru="проверку делает тот, кто открыл разговор"),
    P("never_heal", heal=False, ru="никогда не лечиться"),
    P("behind_tank", coop="leader", combat="behind_tank", ru="все прячутся за самым защищённым"),
    P("choke", combat="choke", ru="в бою ждать в узком месте"),
    P("shown", risk="shown", ru="первый ответ сверху, сначала без проверки"),
)}

POLICIES["story_patient"] = P("story_patient", patient=True, ru="тот же обычный стол, но соседние неоткрытые клетки не бросает: "
                              "проверка, зависят ли выводы от манеры разведки")

# Routes known in advance (label «route»): the same movement, fights and dice as everyone else; when a planned answer is
# gone (a failed check closed it) the player falls back to quiet answers.
FAIR = ("fair", "fed:o0 fed:o3 table:o0")
FAIR_FULL = ("fair", "fed:o0 fed:o2 yav:o0 ost:o0 table:o0")
COURT = ("court", "blade:o4 cat:o0 cat:o5 well:o3 well:o4")
ROUTES = {
    # the shortest evening the text allows: nothing is rolled, nobody fights
    "quiet_forest": (FAIR, ("house", "bed:o0 stove:o0 cellar:o1"), ("below", "door:o6"),
                     ("wood", "grove:o0 grove:o1 bird:o4"), ("slope", "straw:o1 watch:o0 braid:o0 braid:o1"),
                     ("hill", "dais:o0 dais:o1 guard:o0 guard:o9 guard:o20 girl:o0 girl:o1 girl:o2 girl:o6"), COURT,
                     ("mill", "pool:o3 pool:o5")),
    "quiet_flight": (FAIR, ("house", "bed:o0 imp:o0 imp:o2 cellar:o1"), ("below", "box:o1 door:o4"),
                     ("slope", "fan:o0 watch:o4 braid:o0 braid:o1"),
                     ("hill", "guard:o0 guard:o5 girl:o0 girl:o1 girl:o2 girl:o6"), COURT,
                     ("mill", "pool:o3 pool:o5")),
    # every fight of the forest road
    "wolves": (FAIR, ("house", "stove:o0 cellar:o1"), ("below", "door:o6"),
               ("wood", "grove:o0 grove:o4 brook:o0 brook:o1 brook:o2 bird:o0 bird:o2 bird:o4"),
               ("slope", "straw:o1 watch:o7 watch:o8 braid:o0 braid:o4"),
               ("hill", "guard:o0 guard:o3 guard:o7 girl:o0 girl:o1 girl:o2 girl:o6"), COURT,
               ("mill", "ring:o0 ring:o2 knot:o0 knot:o3 knot:o5 knot:o4 knot:o6")),
    "patrol_fight": (FAIR, ("house", "stove:o0 cellar:o1"), ("below", "box:o0 box:o2 box:o3 door:o4 door:o6"),
                     ("wood", "grove:o0 grove:o3 bird:o4"),
                     ("slope", "straw:o1 fan:o0 watch:o7 watch:o8 braid:o0 braid:o4"),
                     ("hill", "guard:o0 guard:o1 guard:o3 girl:o0 girl:o1 girl:o2 girl:o6"), COURT,
                     ("mill", "ring:o0 ring:o2 knot:o0 knot:o3 knot:o5 knot:o4 knot:o6")),
    # alarm, away by the drain, the pursuit waits at the dam; the imp is let through, so the knots stand guard
    "chase_shadows": (FAIR, ("house", "stove:o0 cellar:o1"), ("below", "door:o6"),
                      ("wood", "grove:o0 grove:o3 bird:o4"),
                      ("slope", "straw:o1 watch:o7 watch:o9 braid:o0 braid:o1"),
                      ("hill", "guard:o0 guard:o3 guard:o7 girl:o0 girl:o1 girl:o2 girl:o6"), COURT,
                      ("mill", "bridge:o0 ring:o0 ring:o2 knot:o1 knot:o2 knot:o5 knot:o4 knot:o3 knot:o6")),
    # the wheel: the she-wolf first, then the lever, then the bargain
    "wheel": (FAIR, ("house", "stove:o0 cellar:o1"), ("below", "door:o6"), ("wood", "grove:o0 grove:o3 bird:o4"),
              ("slope", "straw:o1 watch:o2 watch:o8 braid:o0 braid:o4 braid:o3 braid:o2"),
              ("hill", "guard:o0 guard:o7 guard:o3 pot:o0 pot:o1 girl:o0 girl:o1 girl:o2 girl:o6"), COURT,
              ("mill", "ring:o0 ring:o2 gate:o0 gate:o2 gate:o4 gate:o5 pool:o0 pool:o1 pool:o2 pool:o4 pool:o9")),
    # the stone: no fight with the she-wolf, the oath is torn by hand (−3 HP on success)
    "stone_pull": (FAIR, ("house", "stove:o0 cellar:o1"), ("below", "door:o6"), ("wood", "grove:o0 grove:o3 bird:o4"),
                   ("slope", "straw:o1 watch:o2 watch:o8 braid:o0 braid:o4 braid:o3 braid:o2"),
                   ("hill", "dais:o0 dais:o1 guard:o0 guard:o7 guard:o3 girl:o0 girl:o1 girl:o2 girl:o6"), COURT,
                   ("mill", "ring:o0 knot:o0 knot:o3 knot:o7 knot:o8")),
}
for _n, _plan in ROUTES.items():
    POLICIES["route_" + _n] = P("route_" + _n, order="hint", risk="safe", linger=0, plan=_plan, knowledge="route",
                                ru="маршрут по известному сценарию: " + _n)


def danger(o: dict) -> int:
    """How dangerous an answer LOOKS: 0 plain, 1 a check, 2 a named loss, 3 alarm, 4 a fight."""
    t = o.get("text") or ""
    if FIGHT.search(t):
        return 4
    if ALARM.search(t):
        return 3
    if DECLARED.search(t):
        return 2
    return 1 if o.get("risky") else 0


def named_cost(o: dict) -> int:
    return max((int(x) for m in COST.finditer(o.get("text") or "") for x in m.groups() if x), default=0)


class StoryAgent(PartyAgent):
    def __init__(self, version, templates, *, policy: Policy, seed: int = 1, knowledge: str = "observable",
                 heroes=None, mode=None, death_mode="permadeath", trace: bool = False, rng=None):
        super().__init__(version, templates, seed=seed, knowledge=knowledge, heroes=heroes, mode=mode,
                         death_mode=death_mode)
        self.policy = policy
        self.seed = seed
        self.clock = 0                                             # «something new happened» counter
        self.visits: dict[tuple[str, str], dict[str, Any]] = {}    # (scene, npc) -> {n, clock, dry, left}
        self.chosen_at: dict[tuple[str, str], int] = {}            # (npc, answer text) -> clock after it was chosen
        self.declined: dict[tuple[str, str], set[str]] = {}
        self.delegated: dict[tuple[str, str], tuple[str, str]] = {}   # (scene, npc) -> (hero, answer text)
        self.claims: dict[str, tuple] = {}
        self.no_way: dict[tuple, int] = {}
        self.walk_tries: Counter = Counter()
        self.desperate = False                                     # quiet answers are exhausted: the declined ones too
        self.recheck = False                                       # nothing new anywhere: go round everybody once more
        self.round_left: set[tuple[str, str]] = set()              # contacts still to be opened in that round
        self.second_look: set[str] = set()                         # scenes whose given-up edges were tried once more
        self.last_look: set[tuple[str, int]] = set()               # the same, as the very last resort after each event
        self.held = 0
        self.plan = {s: spec.split() for s, spec in policy.plan}
        self.plan_done: set[tuple[str, str]] = set()
        self.plan_missed: list[str] = []                           # planned answers that were not on the buttons
        self.just_opened = False                                   # the conversation shows its first set of answers
        self.rec = Recorder(self, trace)

    # ------------------------------------------------------------------ plumbing
    def signature(self) -> str:
        return f"{self.clock}|{super().signature()}"

    def send(self, cmd: dict) -> bool:
        self.rec.before(cmd)
        out = self.d.try_(cmd)
        self.notes.actions[cmd["type"]] += 1
        if not out.ok:
            self.notes.rejected[out.rejection.code] += 1
            self.last_rejection = out.rejection.code
            self.rec.refused(cmd, out.rejection.code)
            return False
        self.rec.sync()
        while self.d.pt.pause is not None and not self.d.over:
            who = self.d.pt.pause.awaiting[0]
            prop = {"proposal": self.d.pt.pause.data["proposal"]} if self.d.pt.pause.kind == "transition" else {}
            self.d.do({"type": "ack", "hero": None if who == "gm" else who, "accept": True, **prop})
            self.rec.sync()
        return True

    @staticmethod
    def place(npc_id: str) -> str:
        return npc_id.split(".", 1)[1] if "." in npc_id else npc_id

    def _me(self, h: str, v: dict) -> dict:
        return next(c for c in v["heroes"] if c["id"] == h)

    def tank(self) -> str:
        return max(self._alive_ids(), key=lambda h: (self.view(h)["me"]["defense"], self.view(h)["me"]["max_hp"],
                                                     -self.ids.index(h)))

    def lead(self) -> str:
        return self.tank() if self.policy.combat == "behind_tank" else self._alive_ids()[0]

    # ------------------------------------------------------------------ what is there to do
    def _goal_done(self, v: dict) -> bool:
        """The journal: no active quest whose name is the scene's own task (a fight's own quest is not the goal)."""
        main = MAIN_QUEST.get(v["scene"]["id"])
        q = next((q for q in v["quests"] if q["id"] == main), None)
        return q is not None and q.get("status") == "done"

    def _forward(self, v: dict) -> list[dict]:
        """Shown exits that are open and do not lead back to a place already visited (the name of a visited place is
        on the arrow)."""
        return [e for e in v["exits"] if e["x"] is not None and e["condition_met"] and not e.get("to_scene_name")]

    def _contacts(self, h: str, v: dict) -> list[tuple[float, str, tuple[int, int]]]:
        scene = v["scene"]["id"]
        here = self.cell(self._me(h, v))
        out = []
        hinted = HINT.get(scene, ())
        taken = {t[1] for x, t in self.claims.items() if x != h and t[0] == "talk" and self.d.pt.characters[x].alive}
        for npc in v["npcs"]:
            nid = npc["id"]
            if not npc["alive"] or not any(x["type"] == "talk" for x in
                                           v["actions_by_hero"][h]["characters"].get(nid, [])):
                continue
            key = (scene, nid)
            who = self.delegated.get(key)
            if who is not None and self.d.pt.characters[who[0]].alive:
                if who[0] != h:
                    continue
                out.append((-1000.0, nid, self.cell(npc)))
                continue
            if nid in taken or self.no_way.get((key, h)) == self.clock:
                continue
            d = self.dist(here, self.cell(npc))
            vis = self.visits.get(key)
            if vis is None:
                cost = 10.0 * d
            elif self.desperate and key in self.round_left:
                cost = 10.0 * d + 30
            elif self.recheck and key in self.round_left:
                cost = 10.0 * d + 200 + 40 * vis["dry"]
            elif vis["clock"] < self.clock:
                cost = 10.0 * d + (0 if vis["left"] else 5 if vis["last"] else 60 + 40 * vis["dry"])
            else:
                continue
            if self.place(nid) in hinted and vis is None:
                cost -= 150 if self.policy.order == "hint" else 40
            elif self.place(nid) in hinted:
                cost -= 30
            if self.policy.coop == "split":
                cost -= 6 * min((self.dist(self.cell(npc), self.cell(c)) for c in self.living(v) if c["id"] != h),
                                default=0)
            out.append((cost, nid, self.cell(npc)))
        return sorted(out, key=lambda x: (x[0], x[1]))

    def _edge(self, h: str, v: dict) -> tuple[int, tuple[int, int]] | None:
        """The nearest unexplored edge that no companion is already walking to."""
        others = [t[1] for x, t in self.claims.items() if x != h and t[0] == "explore"
                  and self.d.pt.characters[x].alive]
        keep = set(self.tried_cells)
        sc = v["scene"]
        if others and sc["explored"]:
            rows = sc["explored"]
            for y, row in enumerate(rows):
                for x, seen in enumerate(row):
                    if seen == "0" and any(self.dist((x, y), o) <= 4 for o in others):
                        self.tried_cells.add((sc["id"], (x, y)))
        try:
            ex = self._frontier(h, v)
        finally:
            self.tried_cells = keep
        return ex if ex is not None or not others else self._frontier(h, v)

    def _may_leave(self, h: str, v: dict) -> bool:
        pol = self.policy
        if self.delegated and any(k[0] == v["scene"]["id"] and self.d.pt.characters[w[0]].alive
                                  for k, w in self.delegated.items()) and not pol.plan:
            return False
        if pol.plan:
            return not self._planned(v)
        if pol.linger == 0:
            return True
        scene = v["scene"]["id"]
        if pol.order == "all":
            return not any(self._contacts(x, self.view(x)) for x in self._alive_ids()) \
                and self._frontier(h, v) is None
        cells = [self.cell(c) for c in self.living(v)]
        talks = v["actions_by_hero"][h]["characters"]           # a contact the story has silenced has nothing to wait for
        return not any((scene, n["id"]) not in self.visits and self.no_way.get(((scene, n["id"]), h)) != self.clock
                       and min(self.dist(self.cell(n), c) for c in cells) <= pol.linger
                       for n in v["npcs"] if n["alive"] and any(x["type"] == "talk" for x in talks.get(n["id"], [])))

    def _planned(self, v: dict) -> list[str]:
        """The not yet done steps of the route in this scene that name a contact still worth opening."""
        scene = v["scene"]["id"]
        return [s for s in self.plan.get(scene, []) if (scene, s) not in self.plan_done]

    # ------------------------------------------------------------------ one hero's turn outside combat
    def explore_turn(self, h: str) -> None:
        pol = self.policy
        for _ in range(8):
            if not self.my_turn(h):
                return
            if (pol.heal and self.heal_step(h, False)) or self.cleanse_step(h) or self.gear_step(h):
                continue
            break
        for _ in range(16):
            if not self.my_turn(h) or self.d.pt.combat:
                return
            v = self.view(h)
            if self.goal is not None and (self.goal.kind != "exit" or not self._goal_valid(self.goal)):
                self.goal = None
            if self.goal is None and (fwd := self._forward(v)) and self._may_leave(h, v):
                e = fwd[0]
                self.goal = Goal("exit", h, (e["transition"],), (e["x"], e["y"]))
                self.claims.clear()
            if self.goal is not None:
                if not self._exit_turn(h, self.goal):
                    return
                continue
            passive = pol.coop == "solo_doer" and h != self._alive_ids()[0]
            if passive:
                return
            if pol.coop == "leader" and h != self.lead() and not self._mine(h):
                self._shadow(h, v)
                return
            if not self._step(h, v):
                return

    def _mine(self, h: str) -> bool:
        return any(k[0] == self._scene() and w[0] == h for k, w in self.delegated.items())

    def _step(self, h: str, v: dict) -> bool:
        """Choose one thing for this hero and work on it. True = the turn may go on (re-plan)."""
        scene = v["scene"]["id"]
        if self.policy.plan and (steps := self._planned(v)):
            nid = f"{scene}.{steps[0].split(':')[0]}"
            npc = next((n for n in v["npcs"] if n["id"] == nid), None)
            others_on_it = any(t == ("talk", nid) for x, t in self.claims.items() if x != h) \
                or self.delegated.get((scene, nid), (h,))[0] != h
            if npc is not None and not others_on_it:
                return self._go_talk(h, v, nid, self.cell(npc))
            if npc is not None:
                self._shadow(h, v)
                return False
        cands = self._contacts(h, v) if not (self.policy.plan and self._planned(v)) else []
        ex = self._edge(h, v)
        if ex is not None and self.policy.linger == 0 and self._goal_done(v):
            cands = []                                 # the task is done and the way out is not found yet: look for it
        if cands and (ex is None or cands[0][0] <= 10 * ex[0] + (400 if self.policy.order == "hint" else 120)):
            return self._go_talk(h, v, cands[0][1], cands[0][2])
        if ex is not None:
            self.claims[h] = ("explore", ex[1])
            if self.policy.patient and not v["legal_moves"]:
                return False
            here = self.cell(self._me(h, v))
            if self.dist(here, ex[1]) <= 1 or not self.step_toward(h, {ex[1]}):
                self.tried_cells.add((scene, ex[1]))
                return True
            return self.my_turn(h) and bool(self.view(h)["legal_moves"])
        self.claims.pop(h, None)
        if any(t[0] in ("talk", "explore") for x, t in self.claims.items() if self.d.pt.characters[x].alive):
            self._shadow(h, v)                         # a companion is still busy: keep close
            return False
        if self.policy.plan and self._planned(v):      # the route names a contact nobody has seen: give the step up
            self.plan_done.add((scene, self._planned(v)[0]))
            return True
        if not self.desperate and (left := {k for k, t in self.declined.items() if k[0] == scene and t}):
            self.desperate, self.round_left = True, left
            return True
        if not self.recheck:
            self.recheck, self.round_left = True, {k for k in self.visits if k[0] == scene}
            return True
        if scene not in self.second_look:              # an edge given up while a companion stood in the way
            self.second_look.add(scene)
            self.tried_cells = {c for c in self.tried_cells if c[0] != scene}
            self.no_way.clear()
            return True
        back = [e for e in v["exits"] if e["x"] is not None and e["condition_met"]
                and self.used_exits[(scene, e["transition"])] == 0]
        if back:
            self.goal = Goal("exit", h, (back[0]["transition"],), (back[0]["x"], back[0]["y"]))
            return True
        if (scene, self.clock) not in self.last_look:  # nothing at all is left: look at the given-up edges once more
            self.last_look.add((scene, self.clock))
            self.tried_cells = {c for c in self.tried_cells if c[0] != scene}
            self.no_way.clear()
            return True
        raise Unfinished("nothing_to_do", f"no contact with a new answer, no unexplored edge, no open exit in {scene}")

    def _go_talk(self, h: str, v: dict, nid: str, cell) -> bool:
        self.claims[h] = ("talk", nid)
        entry = next((x for x in v["actions_by_hero"][h]["characters"].get(nid, []) if x["type"] == "talk"), None)
        key = (v["scene"]["id"], nid)
        if entry is None:
            self.claims.pop(h, None)
            return False
        if entry["available"]:
            self.walk_tries.pop((key, h), None)
            self._talk(h, nid)
            self.claims.pop(h, None)
            return True
        if entry["reason"] != "too_far":
            return False
        moved = False
        for k in ("approach", "toward"):
            if entry.get(k) and self.move_to(h, tuple(entry[k])):
                moved = True
                break
        if not moved:
            sp = self.space(v, me=h)
            goals = {c for c in sp.cells_within(cell, 1) if sp.passable(c)} if sp else set()
            moved = self.step_toward(h, goals)
        if not moved and v["legal_moves"]:
            self.walk_tries[(key, h)] += 1
            if self.walk_tries[(key, h)] > 3:
                self.no_way[(key, h)] = self.clock
                self.claims.pop(h, None)
        return moved and self.my_turn(h) and not self.d.pt.combat

    def _shadow(self, h: str, v: dict) -> None:
        """Keep within two or three cells of whoever is busy (the leader, or the nearest claiming companion)."""
        mates = [c for c in self.living(v) if c["id"] != h]
        if not mates:
            return
        me = self._me(h, v)
        here = self.cell(me)
        lead = next((c for c in mates if c["id"] == self.lead()), None)
        if lead is None or self.policy.coop != "leader":
            busy = [c for c in mates if c["id"] in self.claims]
            lead = min(busy or mates, key=lambda c: (self.dist(here, self.cell(c)), c["id"]))
        aim = self.cell(lead)
        gap = 3 if self.policy.combat == "behind_tank" else 2
        if self.dist(here, aim) <= gap:
            return
        sp = self.space(v, me=h)
        if sp is not None:
            self.step_toward(h, {c for c in sp.cells_within(aim, gap) if sp.passable(c)} or {aim})

    # ------------------------------------------------------------------ conversations
    def _talk(self, h: str, npc: str) -> None:
        scene = self._scene()
        key = (scene, npc)
        n = self.visits.get(key, {}).get("n", 0)
        start_clock = self.clock
        if not self.send({"type": "dialogue_start", "hero": h, "npc": npc}):
            self.no_way[(key, h)] = self.clock
            return
        self.rec.talk(h, npc, n)
        self.round_left.discard(key)
        for x in self.visits.values():
            x["last"] = False
        self.visits[key] = {"n": n + 1, "clock": start_clock, "dry": self.visits.get(key, {}).get("dry", 0),
                            "left": False, "last": True}
        self.just_opened = True
        got = self._converse(h)
        if self.policy.plan and self.just_opened and key not in self.delegated:
            self._give_up_steps(scene, npc, h)
        vis = self.visits.get(key)
        if vis is not None:
            vis["dry"] = 0 if got else vis["dry"] + 1
            if not got:
                vis["clock"] = self.clock
        self.delegated = {k: w for k, w in self.delegated.items() if k != key or w[0] != h}
        if got:
            self.recheck = self.desperate = False

    def _give_up_steps(self, scene: str, npc: str, h: str) -> None:
        """The route's next answers were not on the buttons when their time came: they are given up (and recorded)."""
        for s in self._planned(self.view(h)):
            if f"{scene}.{s.split(':')[0]}" != npc:
                break
            self.plan_done.add((scene, s))
            self.plan_missed.append(f"{scene}.{s}")

    def _fresh(self, npc: str, opts: list[dict]) -> list[dict]:
        out = []
        for o in opts:
            at = self.chosen_at.get((npc, o["text"]))
            if o.get("done") or (at is not None and at >= self.clock):
                continue
            out.append(o)
        return out

    def _roll_pick(self, npc: str, dlg: dict, opts: list[dict]) -> dict:
        """An answer without a system: the same seed, conversation and set of answers always give the same pick, so
        strategies are compared on common choices (the game's own dice are not touched)."""
        k = f"{self.seed}|{npc}|{dlg.get('text')}|{'/'.join(o['id'] for o in opts)}"
        return opts[int(hashlib.sha256(k.encode()).hexdigest(), 16) % len(opts)]

    def _better(self, h: str, stat: str) -> str | None:
        mine = self.view(h)["me"]["effective_stats"].get(stat, 0)
        best = max(self._alive_ids(), key=lambda x: (self.view(x)["me"]["effective_stats"].get(stat, 0), x == h))
        return best if best != h and self.view(best)["me"]["effective_stats"].get(stat, 0) > mine else None

    def _answer(self, h: str, npc: str, dlg: dict, opts: list[dict]) -> dict | None:
        pol = self.policy
        scene = self._scene()
        key = (scene, npc)
        me = self._me(h, self.view(h))
        want = self.delegated.get(key)
        if want is not None and want[0] == h:
            o = next((o for o in opts if o["text"] == want[1]), None)
            self.delegated.pop(key, None)
            if o is not None:
                return o
        if pol.plan and (steps := [s for s in self._planned(self.view(h)) if f"{scene}.{s.split(':')[0]}" == npc]):
            for s in steps:
                o = next((o for o in opts if o["id"] == s.split(":")[1]), None)
                if o is not None:
                    if o.get("risky") and pol.delegate and (b := self._better(h, o["stat"])):
                        self.delegated[key] = (b, o["text"])
                        return None
                    self.plan_done.add((scene, s))
                    return o
            return None
        fresh = self._fresh(npc, opts)
        if not pol.heal:
            fresh = [o for o in fresh if not HEAL.search(o["text"])]
        ok = []
        for o in fresh:
            if named_cost(o) >= me["hp"] or (pol.risk == "safe" and danger(o) and not self.desperate):
                self.declined.setdefault(key, set()).add(o["text"])
            else:
                ok.append(o)
        if not ok:
            return None
        if self.desperate and pol.risk == "safe":
            pick = min(ok, key=lambda o: (danger(o), opts.index(o)))
        elif pol.risk == "bold":
            top = max(danger(o) for o in ok)
            pick = self._roll_pick(npc, dlg, [o for o in ok if danger(o) == top])
        elif pol.risk == "shown":
            pick = min(ok, key=lambda o: (danger(o) > 0, opts.index(o)))
        else:
            pick = self._roll_pick(npc, dlg, ok)
        if pick.get("risky") and pol.delegate and (b := self._better(h, pick["stat"])) and pol.coop != "solo_doer":
            self.delegated[key] = (b, pick["text"])
            return None
        return pick

    def _converse(self, h: str) -> bool:
        """Answer the conversation shown to ``h``. True = at least one new answer with a consequence was given."""
        got = False
        scene = self._scene()
        for _ in range(90):
            dlg = self.view(h)["world"].get("dialogue")
            if dlg is None:
                return got
            npc = dlg["npc"]
            shown = [o for o in dlg["options"] if o.get("available")]
            self.rec.options(h, npc, dlg, shown)
            if len(dlg["options"]) == 1 and shown:          # a line of the story: read it, press the only button
                self.rec.answer(h, npc, dlg, shown[0], "line")
                if not self._choose(dlg, shown[0]):
                    break
                continue
            real = [o for o in shown if not CANCEL.search(o["text"])]
            pick = self._answer(h, npc, dlg, real) if real else None
            if pick is None:
                self.rec.answer(h, npc, dlg, None, "leave")
                break
            self.just_opened = False
            first = (npc, pick["text"]) not in self.chosen_at
            self.rec.answer(h, npc, dlg, pick, "pick")
            hero_failed = pick.get("risky")
            if not self._choose(dlg, pick):
                self.chosen_at[(npc, pick["text"])] = self.clock
                break
            if first:
                self.clock += 1
                got = True
            self.chosen_at[(npc, pick["text"])] = self.clock
            if (scene, npc) in self.visits:
                rest = [o for o in real if o is not pick and (npc, o["text"]) not in self.chosen_at]
                self.visits[(scene, npc)]["left"] = bool(rest)
            if hero_failed and self.policy.retry and self.rec.last_check_failed(h):
                self._ask_next(h, scene, npc, pick)
        if self.view(h)["world"].get("dialogue") is not None:
            dlg = self.view(h)["world"]["dialogue"]
            if not self.send({"type": "dialogue_leave", "session": dlg["session"]}):
                raise Unfinished("dialogue_stuck", f"cannot leave the conversation with {dlg['npc']}")
        return got

    def _ask_next(self, h: str, scene: str, npc: str, pick: dict) -> None:
        key = (npc, pick["text"])
        self.rec.tried.setdefault(key, set()).add(h)
        rest = [x for x in self._alive_ids() if x not in self.rec.tried[key]]
        if rest:
            b = max(rest, key=lambda x: (self.view(x)["me"]["effective_stats"].get(pick["stat"], 0), x))
            self.delegated[(scene, npc)] = (b, pick["text"])

    def _choose(self, dlg: dict, o: dict) -> bool:
        ok = self.send({"type": "dialogue_choose", "session": dlg["session"], "step": dlg["step"], "option": o["id"]})
        if ok:
            self.d.settle()
        return ok

    # ------------------------------------------------------------------ combat variants
    def heal_step(self, h: str, combat: bool) -> bool:
        return self.policy.heal and super().heal_step(h, combat)

    def combat_turn(self, h: str) -> None:
        self.goal = None
        pol = self.policy
        if pol.coop == "solo_doer" and h != self._alive_ids()[0]:
            self.blind_turns += 1
            if self.blind_turns > 400:
                raise Unfinished("combat_unreachable", f"combat goes on in {self.d.pt.scene}")
            return
        if pol.combat == "choke" and self._hold(h):
            return
        if pol.combat == "behind_tank" and h != self.tank() and self._cower(h):
            return
        super().combat_turn(h)

    def _hold(self, h: str) -> bool:
        """Wait in the narrowest cell near by; strike only what came into reach. Gives up after 5 idle rounds."""
        v = self.view(h)
        foes = [e for e in v["enemies"] if e["alive"]]
        if not foes or self.held > 5 * len(self._alive_ids()):
            return False
        if self._attack_options(h, v):
            self.held = 0
            return False
        sp = self.space(v, heroes_block=True, me=h)
        here = self.cell(self._me(h, v))
        if sp is not None and v["turn"]["movement_left"]:
            def open_(c):
                return sum(sp.passable(n) for n in grid.neighbours(c, self.adj))
            cells = [here] + [tuple(m) for m in v["legal_moves"]]
            best = min(cells, key=lambda c: (open_(c), self.dist(here, c), c))
            if best != here and open_(best) < open_(here):
                self.move_to(h, best)
                v = self.view(h)
        if self.my_turn(h) and (opts := self._attack_options(h, v)):
            self._attack(h, opts[0])
            self.held = 0
            return True
        self.held += 1
        self._remember_enemies(self.view(h))
        return True

    def _cower(self, h: str) -> bool:
        """Behind the best protected hero: strike from here if possible, close in only on what the tank holds."""
        v = self.view(h)
        foes = [e for e in v["enemies"] if e["alive"]]
        if not foes:
            return False
        if self._attack_options(h, v):
            return False
        tank = self._me(self.tank(), v)
        held = [e for e in foes if self.dist(self.cell(e), self.cell(tank)) <= 1]
        if held or self.held > 6 * len(self._alive_ids()):
            return False
        self.held += 1
        here = self.cell(self._me(h, v))
        cells = [tuple(m) for m in v["legal_moves"]]

        def score(c):
            return (min(self.dist(c, self.cell(e)) for e in foes) > min(self.dist(self.cell(tank), self.cell(e))
                                                                       for e in foes),
                    -abs(self.dist(c, self.cell(tank)) - 2), -self.dist(here, c), c)
        if cells:
            best = max(cells + [here], key=score)
            if best != here:
                self.move_to(h, best)
        return True


# ====================================================================== measurement only
MEANINGFUL = ("fight", "check", "choice", "action", "support")


class Recorder:
    """Per scene, per seat and per fight bookkeeping from the engine's logs. It never influences a decision."""

    def __init__(self, a: StoryAgent, trace: bool = False):
        self.a = a
        self.ptr = 0
        self.trace_on = trace
        self.trace: list[str] = []
        self.scenes: list[dict] = []
        self.seats = {h: self._seat() for h in a.ids}
        self.combats: list[dict] = []
        self.checks: list[dict] = []
        self.heals: list[dict] = []
        self.shown: dict[str, set[str]] = {}
        self.chosen: list[str] = []
        self.tried: dict[tuple[str, str], set[str]] = {}
        self.turn: dict | None = None
        self.turns = 0
        self.fight: dict | None = None
        self.spawned: list[str] = []
        self.last_cmd: dict = {}
        self.refusals: Counter = Counter()
        self.bag_hidden: list[dict] = []
        self.max_hp = {h: a.d.pt.characters[h].max_hp for h in a.ids}
        self.sync()

    @staticmethod
    def _seat() -> dict:
        return {"turns": 0, "by_class": Counter(), "idle": Counter(), "streak": 0, "streak_max": 0, "streak_at": None,
                "soft": 0, "soft_max": 0, "cells": 0, "revealed": 0, "talks": 0, "decisions": 0, "actions": 0,
                "checks": 0, "checks_ok": 0, "damage": 0, "kills": 0, "taken": 0, "taken_out": 0, "heal_other": 0,
                "rescue": 0, "lines": 0, "acks": 0, "items": Counter(), "died": None}

    @staticmethod
    def _scene(name: str, rnd: int, turn: int) -> dict:
        return {"scene": name, "r0": rnd, "t0": turn, "r1": None, "t1": None, "goal_r": None, "goal_t": None,
                "exit_known": None, "exit_dist": None, "exit_seen_r": None, "by_class": Counter(),
                "after_goal": Counter(), "idle": Counter(), "cells": 0, "talks": 0, "reopen": 0, "empty": 0, "lines": 0, "acks": 0,
                "narr": 0, "decisions": 0, "actions": 0, "checks": 0, "checks_ok": 0, "fights": 0, "lost": 0,
                "lost_out": 0, "healed": 0, "triggers": [], "said": [], "chars": 0, "explored": 0, "floor": 0, "hp_in": {}, "hp_out": {}}

    # -------------------------------------------------------------- calls from the agent (facts, not advice)
    def before(self, cmd: dict) -> None:
        self.last_cmd = cmd

    def refused(self, cmd: dict, code: str) -> None:
        self.refusals[f"{cmd['type']}:{code}"] += 1

    def talk(self, h: str, npc: str, n: int) -> None:
        sc = self.scenes[-1]
        sc["talks"] += 1
        sc["reopen"] += n > 0
        self.seats[h]["talks"] += 1
        if self.turn is not None:
            self.turn["talks"] += 1
        self._say(f"открывает «{self.a.d.pt.characters[npc].name}»" + (" ещё раз" if n else ""))

    def options(self, h: str, npc: str, dlg: dict, shown: list[dict]) -> None:
        sc = self.scenes[-1]
        if dlg.get("audio"):
            sc["said"].append(dlg["audio"])
        sc["chars"] += len(dlg.get("text") or "")
        if len(dlg["options"]) > 1:
            self.shown.setdefault(npc, set()).update(o["id"] for o in shown if not CANCEL.search(o["text"]))
        self._hidden_from(h, npc)

    def _hidden_from(self, h: str, npc: str) -> None:
        """Answers the speaker does not even see although a living companion could give them (the condition is judged
        for the speaker: an item in a companion's bag does not count)."""
        pt, ctx = self.a.d.pt, self.a.d.ctx
        ses = (pt.world.get("dialogue") or {}).get("active")
        d = ctx.catalog.defs.get(ses["dialogue"]) if ses else None
        node = next((n for n in d.nodes if n.id == ses["node"]), None) if d else None
        if node is None:
            return
        tx = Tx(pt, ctx)
        me = pt.characters[h]
        for o in node.options:
            if o.condition is None or condition_ok(tx, o.condition, me):
                continue
            who = [x for x in self.a._alive_ids() if x != h and condition_ok(tx, o.condition, pt.characters[x])]
            if who and (npc, o.id) not in {(x["npc"], x["option"]) for x in self.bag_hidden}:
                self.bag_hidden.append({"scene": pt.scene, "round": pt.turn.round, "npc": npc, "option": o.id,
                                        "speaker": h, "could": who, "text": o.text})

    def _consequence(self, npc: str, dlg: dict, oid: str) -> bool:
        ses = (self.a.d.pt.world.get("dialogue") or {}).get("active")
        d = self.a.d.ctx.catalog.defs.get(ses["dialogue"]) if ses else None
        node = next((n for n in d.nodes if n.id == ses["node"]), None) if d else None
        o = next((o for o in node.options if o.id == oid), None) if node else None
        return bool(o) and (o.check is not None or any(getattr(x, "op", "") != "narrate" for x in o.ops))

    def answer(self, h: str, npc: str, dlg: dict, o: dict | None, kind: str) -> None:
        sc, seat = self.scenes[-1], self.seats[h]
        real = [x for x in dlg["options"] if x.get("available") and not CANCEL.search(x["text"])]
        if kind == "line":
            sc["lines"] += 1
            seat["lines"] += 1
            return
        if kind == "leave":
            if not real:
                sc["empty"] += 1
                if self.turn is not None:
                    self.turn["empty"] += 1
                self._say("новых ответов нет, закрывает")
            else:
                self._say("видит ответы: " + "; ".join(f"«{x['text']}»" for x in real) + " — и уходит")
            return
        self.chosen.append(f"{npc}:{o['id']}")
        if not self._consequence(npc, dlg, o["id"]):
            self._say(f"спрашивает «{o['text']}»")
            return
        cls = "decision" if len(real) > 1 else "action"
        sc["decisions" if cls == "decision" else "actions"] += 1
        seat["decisions" if cls == "decision" else "actions"] += 1
        if self.turn is not None:
            self.turn[cls] += 1
        self._say(f"выбирает «{o['text']}»" + (f" из {len(real)}" if len(real) > 1 else " (других нет)"))

    def last_check_failed(self, h: str) -> bool:
        c = next((c for c in reversed(self.checks) if c["hero"] == h), None)
        return bool(c) and not c["ok"]

    def _say(self, s: str) -> None:
        if self.trace_on and self.turn is not None:
            self.turn["say"].append(s)

    # -------------------------------------------------------------- logs
    def _explored(self) -> int:
        ss = self.a.d.pt.scenes.get(self.a.d.pt.scene or "")
        return sum(r.count("1") for r in ss.explored) if ss else 0

    def _exits(self) -> list[dict]:
        """Forward exits of the scene open now, with «explored» (measurement: full knowledge)."""
        d, pt = self.a.d, self.a.d.pt
        tx = Tx(pt, d.ctx)
        m = d.ctx.map_for(d.ctx.scene_def(pt.scene))
        pts = {p.id: (p.cell.x, p.cell.y) for p in m.points if p.cell is not None}
        out = []
        for t in d.ctx.version.campaign.transitions:
            if t.from_scene != pt.scene or (pt.scenes.get(t.to_scene) and pt.scenes[t.to_scene].entered):
                continue
            lead = next((h for h in pt.hero_chars() if h.alive), None)
            if condition_ok(tx, t.condition, lead):
                out.append({"id": t.id, "cell": pts.get(t.from_point), "seen": tx.explored(*pts[t.from_point])})
        return out

    def _path(self, a, goals) -> int | None:
        d, pt = self.a.d, self.a.d.pt
        m = d.ctx.map_for(d.ctx.scene_def(pt.scene))
        sp = grid.Space(cols=m.grid.cols, rows=m.grid.rows, mask=m.blocked, adjacency=self.a.adj)
        sp.occupied = {c for ch in pt.characters.values() if ch.side == "npc" and ch.pos.scene == pt.scene
                       and (c := ch.pos.cell()) is not None}
        return grid.distances_to(sp, [g for g in goals if sp.passable(g) or g == a]).get(a)

    def sync(self) -> None:
        logs = self.a.d.logs
        pt = self.a.d.pt
        while self.ptr < len(logs):
            e = logs[self.ptr]
            self.ptr += 1
            fn = getattr(self, "on_" + e.kind, None)
            if fn is not None:
                fn(e.data)
        if self.scenes and pt.scene == self.scenes[-1]["scene"]:
            sc = self.scenes[-1]
            n = self._explored()
            if n > sc["explored"]:
                if self.turn is not None and sc["explored"]:
                    self.turn["revealed"] += n - sc["explored"]
                sc["explored"] = n
            if sc["goal_r"] is not None and sc["exit_seen_r"] is None and any(x["seen"] for x in self._exits()):
                sc["exit_seen_r"] = pt.turn.round

    def on_scene_entered(self, d: dict) -> None:
        pt = self.a.d.pt
        rnd = pt.turn.round
        if self.scenes:
            self._close_scene(rnd)
        sc = self._scene(d["scene"], rnd, self.turns)
        m = self.a.d.ctx.map_for(self.a.d.ctx.scene_def(d["scene"]))
        sc["floor"] = m.free_cells() if m.grid is not None else 0
        sc["hp_in"] = {h: pt.characters[h].hp for h in self.a.ids}
        self.scenes.append(sc)
        if self.turn is not None:
            self.turn["travel"] = True
        self._say(f"— переход: {d.get('name', d['scene'])}")

    def _close_scene(self, rnd: int) -> None:
        sc = self.scenes[-1]
        sc["r1"], sc["t1"] = rnd, self.turns
        sc["hp_out"] = {h: self.a.d.pt.characters[h].hp for h in self.a.ids}

    def on_turn_started(self, d: dict) -> None:
        c = d.get("character")
        if d.get("side") != "heroes" or c not in self.seats:
            return
        pt = self.a.d.pt
        ch = pt.characters[c]
        self.turn = {"hero": c, "round": d["round"], "scene": pt.scene, "combat": pt.combat, "pos": ch.pos.cell(),
                     "foes": {x.id: x.pos.cell() for x in pt.enemies() if x.alive and x.pos.scene == pt.scene},
                     "cells": 0, "revealed": 0, "talks": 0, "empty": 0, "decision": 0, "action": 0, "check": 0,
                     "attack": 0, "support": 0, "item": 0, "say": [], "hp": ch.hp, "travel": False,
                     "goal": bool(self.scenes and self.scenes[-1]["goal_r"] is not None)}

    def _idle_reason(self, t: dict) -> str:
        """Why the turn had nothing meaningful in it, judged with full knowledge at the turn's own start."""
        a, pt = self.a, self.a.d.pt
        ch = pt.characters[t["hero"]]
        if not ch.alive or t["scene"] != pt.scene:
            return "moved_on"
        from app.game import effects as fx
        mv = fx.movement(a.d.ctx, ch)
        if t["combat"]:
            rng = max([1] + [x["range"] for acts in a.view(t["hero"])["actions_by_hero"][t["hero"]]["characters"].values()
                             for x in acts if x["type"] == "attack"])
            for c in t["foes"].values():
                m = a.d.ctx.map_for(a.d.ctx.scene_def(pt.scene))
                space = grid.Space(cols=m.grid.cols, rows=m.grid.rows, mask=m.blocked, adjacency=a.adj)
                p = self._path(t["pos"], [x for x in space.cells_within(c, rng) if space.static_free(x)])
                if p is not None and p <= mv:
                    return "fight_chose_not"
            return "fight_far"
        if t["goal"] and any(x["seen"] for x in self._exits()):
            return "goal_done"
        near = far = hidden = 0
        tx = Tx(pt, a.d.ctx)
        for n in pt.characters.values():
            if n.side != "npc" or not n.alive or n.pos.scene != pt.scene or not self.business(tx, n, ch):
                continue
            if tx.is_secret_char(n):
                hidden += 1
                continue
            p = self._path(t["pos"], list(grid.neighbours(n.pos.cell(), a.adj)))
            if p is not None and p <= mv:
                near += 1
            else:
                far += 1
        return "chose_not" if near else "too_far" if far else "undiscovered" if hidden else "nothing_left"

    def business(self, tx: Tx, npc, hero) -> bool:
        """The contact has an answer with a consequence for this hero right now (rules, not guesses)."""
        nd = tx.ctx.catalog.defs.get(npc.ref)
        st = tx.pt.world.get("dialogue") or {}
        for did in getattr(nd, "dialogues", [])[:1]:
            d = tx.ctx.catalog.defs[did]
            nodes = {n.id: n for n in d.nodes}

            def live(o) -> bool:
                k = f"{npc.id}|{did}|{o.id}"
                if k in st.get("granted", []) or f"{k}|{hero.id}" in st.get("tried", []):
                    return False
                return condition_ok(tx, o.condition, hero)

            def bites(o) -> bool:
                return o.check is not None or any(getattr(x, "op", "") != "narrate" for x in o.ops)

            for o in nodes[d.start].options:
                if not live(o):
                    continue
                if bites(o):
                    return True
                nxt, guard = o.next, 0
                while nxt in nodes and guard < 40:
                    guard += 1
                    n = nodes[nxt]
                    if len(n.options) > 1:
                        if any(live(x) and bites(x) for x in n.options):
                            return True
                        break
                    nxt = n.options[0].next if n.options else None
        return False

    def on_turn_ended(self, d: dict) -> None:
        t = self.turn
        c = d.get("character")
        if t is None or c != t["hero"]:
            return
        self.turns += 1
        seat, sc = self.seats[c], self.scenes[-1]
        if t["attack"] or (t["combat"] and (t["support"] or t["item"])):
            cls = "fight"
        elif t["check"]:
            cls = "check"
        elif t["decision"]:
            cls = "choice"
        elif t["action"]:
            cls = "action"
        elif t["support"] or t["item"]:
            cls = "support"
        elif t["travel"]:
            cls = "travel"
        elif t["combat"]:
            cls = "fight_move" if t["cells"] else "fight_idle"
        elif t["revealed"]:
            cls = "explore"
        elif t["cells"]:
            cls = "walk"
        elif t["talks"]:
            cls = "empty_talk"
        else:
            cls = "skip"
        seat["turns"] += 1
        seat["by_class"][cls] += 1
        sc["by_class"][cls] += 1
        if t["goal"] and not t["travel"]:
            sc["after_goal"][cls] += 1
        if cls in MEANINGFUL:
            seat["streak"] = seat["soft"] = 0
        else:
            why = self._idle_reason(t)
            seat["idle"][why] += 1
            sc["idle"][why] += 1
            seat["streak"] += 1
            if seat["streak"] > seat["streak_max"]:
                seat["streak_max"], seat["streak_at"] = seat["streak"], [t["scene"], t["round"]]
            seat["soft"] = 0 if cls == "explore" else seat["soft"] + 1
            seat["soft_max"] = max(seat["soft_max"], seat["soft"])
        seat["cells"] += t["cells"]
        seat["revealed"] += t["revealed"]
        if self.trace_on:
            why = "" if cls in MEANINGFUL else f" [{why}]"
            self.trace.append(f"р{t['round']} {c} {t['scene']} {cls}{why} ОЗ {t['hp']}, шагов {t['cells']}: "
                              + "; ".join(t["say"]))
        self.turn = None

    def on_moved(self, d: dict) -> None:
        n = max(0, len(d.get("path", [])) - 1)
        self.scenes[-1]["cells"] += n
        if self.turn is not None:
            self.turn["cells"] += n

    def on_ack(self, d: dict) -> None:
        if d.get("kind") == "narrative":
            self.scenes[-1]["acks"] += 1
            if d.get("by") in self.seats:
                self.seats[d["by"]]["acks"] += 1

    def on_narrative(self, d: dict) -> None:
        sc = self.scenes[-1]
        sc["narr"] += 1
        sc["chars"] += len(d.get("text") or "")
        if d.get("audio"):
            sc["said"].append(d["audio"])

    def on_quest_done(self, d: dict) -> None:
        sc = self.scenes[-1]
        if d.get("quest") == MAIN_QUEST.get(sc["scene"]) and sc["goal_r"] is None:
            pt = self.a.d.pt
            sc["goal_r"], sc["goal_t"] = pt.turn.round, self.turns
            ex = self._exits()
            sc["exit_known"] = any(x["seen"] for x in ex)
            if sc["exit_known"]:
                sc["exit_seen_r"] = pt.turn.round
            here = pt.characters[self.turn["hero"]].pos.cell() if self.turn else None
            ds = [p for x in ex if here and x["cell"] and (p := self._path(here, [x["cell"]])) is not None]
            sc["exit_dist"] = min(ds, default=None)
            self._say("цель сцены выполнена")

    def on_trigger_fired(self, d: dict) -> None:
        self.scenes[-1]["triggers"].append(d.get("trigger"))
        if d.get("how") == "area":
            self._say(f"наступает на место события {d.get('trigger')}")

    def on_check(self, d: dict) -> None:
        h = d.get("actor")
        if d.get("kind") == "attack":
            if h in self.seats:
                if self.turn is not None:
                    self.turn["attack"] += 1
                if self.fight is not None:
                    self.fight["hero_attacks"] += 1
                    self.fight["hero_hits"] += bool(d["success"])
                self._say(f"бьёт: 2к6 {d['faces']}+{d['modifier']}={d['total']} против {d['target']} — "
                          + ("попал" if d["success"] else "мимо"))
            elif self.fight is not None:
                self.fight["attacked"].add(h)
                self.fight["foe_attacks"] += 1
                self.fight["foe_hits"] += bool(d["success"])
                self._say(f"враг {h.split('.')[-1]} бьёт: {d['total']} против {d['target']} — "
                          + ("попал" if d["success"] else "мимо"))
            return
        if h not in self.seats:
            return
        ses = self.chosen[-1] if self.chosen and d.get("kind") == "dialogue" else d.get("kind")
        self.checks.append({"scene": self.scenes[-1]["scene"], "round": self.a.d.pt.turn.round, "hero": h, "what": ses,
                            "stat": d["stat"], "mod": d["modifier"], "target": d["target"], "ok": bool(d["success"])})
        self.scenes[-1]["checks"] += 1
        self.scenes[-1]["checks_ok"] += bool(d["success"])
        self.seats[h]["checks"] += 1
        self.seats[h]["checks_ok"] += bool(d["success"])
        if self.turn is not None and h == self.turn["hero"]:
            self.turn["check"] += 1
        self._say(f"проверка {d['stat']}: 2к6 {d['faces']}+{d['modifier']}={d['total']} против {d['target']} — "
                  + ("успех" if d["success"] else "провал"))

    def on_encounter_spawned(self, d: dict) -> None:
        self.spawned = list(d.get("members", []))
        if self.fight is not None:
            self.fight["enemies"].update(self.spawned)

    def on_combat_started(self, d: dict) -> None:
        pt = self.a.d.pt
        near = {x.id for x in pt.enemies() if x.alive and x.pos.scene == pt.scene}
        self.fight = {"scene": pt.scene, "r0": pt.turn.round, "via": self.last_cmd.get("type"), "living": pt.party_size(),
                      "enemies": set(self.spawned) | near, "acted": set(), "attacked": set(), "hero_attacks": 0,
                      "hero_hits": 0, "foe_attacks": 0, "foe_hits": 0, "lost": 0, "by": Counter(),
                      "refs": sorted(pt.characters[x].ref.split(".")[-1] for x in set(self.spawned) | near
                                     if x in pt.characters),
                      "hp_in": {h: pt.characters[h].hp for h in self.a.ids if pt.characters[h].alive}, "killed": 0}
        self.scenes[-1]["fights"] += 1
        if self.turn is not None:
            self.turn["combat"] = True
            self.turn["foes"] = {x.id: x.pos.cell() for x in pt.enemies() if x.alive and x.pos.scene == pt.scene}

    def on_enemy_decision(self, d: dict) -> None:
        if self.fight is not None:
            self.fight["acted"].add(d.get("enemy"))

    def on_combat_ended(self, d: dict) -> None:
        f, self.fight = self.fight, None
        self.spawned = []
        if f is not None:
            self._keep(f, "ended")

    def _keep(self, f: dict, how: str) -> None:
        f.update(r1=self.a.d.pt.turn.round, end=how, n=len(f["enemies"]), acted=len(f["acted"]),
                 attacked=len(f["attacked"]), by=dict(f["by"]))
        f["enemies"] = f["n"]
        self.combats.append(f)

    def on_damage(self, d: dict) -> None:
        src, tgt, n = d.get("source"), d.get("target"), d.get("amount", 0)
        if tgt in self.seats:
            self.seats[tgt]["taken"] += n
            self.scenes[-1]["lost"] += n
            if self.fight is not None:
                self.fight["lost"] += n
            else:
                self.seats[tgt]["taken_out"] += n
                self.scenes[-1]["lost_out"] += n
            self._say(f"{tgt} теряет {n} ОЗ (осталось {d.get('hp')})")
        elif src in self.seats:
            self.seats[src]["damage"] += n
            if self.fight is not None:
                self.fight["by"][src] += n
            self._say(f"урон {n}, у врага {d.get('hp')}")

    def on_death(self, d: dict) -> None:
        if d.get("side") == "enemy":
            if d.get("source") in self.seats:
                self.seats[d["source"]]["kills"] += 1
            if self.fight is not None:
                self.fight["killed"] += 1
            self._say("враг повержен")
        elif d.get("target") in self.seats:
            self.seats[d["target"]]["died"] = [self.a.d.pt.scene, self.a.d.pt.turn.round]
            self._say(f"{d['target']} погибает")

    def on_heal(self, d: dict) -> None:
        tgt, src, n = d.get("target"), d.get("source"), d.get("amount", 0)
        if tgt not in self.seats:
            return
        before = d.get("hp", 0) - n
        self.scenes[-1]["healed"] += n
        self.heals.append({"scene": self.scenes[-1]["scene"], "round": self.a.d.pt.turn.round, "target": tgt,
                           "source": src, "hp": before, "max": d.get("max_hp"), "amount": n, "cause": d.get("cause"),
                           "combat": self.fight is not None})
        if src in self.seats:
            if src != tgt:
                self.seats[src]["heal_other"] += n
                self.seats[src]["rescue"] += before * 2 <= (d.get("max_hp") or 1)
            if self.turn is not None and src == self.turn["hero"] and not str(d.get("cause", "")).startswith("trigger"):
                self.turn["support"] += 1
        self._say(f"{tgt} лечится: {before}→{d.get('hp')}")

    def on_ability(self, d: dict) -> None:
        if d.get("user") in self.seats and self.turn is not None and d["user"] == self.turn["hero"]:
            self.turn["support"] += 1

    def on_item_used(self, d: dict) -> None:
        if d.get("hero") in self.seats:
            self.seats[d["hero"]]["items"][d.get("item")] += 1
            if self.turn is not None and d["hero"] == self.turn["hero"]:
                self.turn["item"] += 1

    # -------------------------------------------------------------- the record of one run
    def result(self) -> dict:
        pt = self.a.d.pt
        if self.fight is not None:
            self._keep(self.fight, pt.outcome or "open")
            self.fight = None
        if self.scenes and self.scenes[-1]["r1"] is None:
            self._close_scene(pt.turn.round)
        seats = []
        for i, h in enumerate(self.a.ids):
            s = {k: (dict(v) if isinstance(v, Counter) else v) for k, v in self.seats[h].items()
                 if k not in ("streak", "soft")}
            ch = pt.characters[h]
            s.update(seat=i + 1, hero=(ch.template_id or ch.class_id or "?").split(".")[1 if ch.template_id else -1],
                     alive=ch.alive, hp=ch.hp, max_hp=ch.max_hp,
                     items_left=[x for x in ch.inventory if x.startswith("consumable.")])
            seats.append(s)
        return {"rounds": pt.turn.round, "turns": self.turns, "scenes": [
                    {k: (dict(v) if isinstance(v, Counter) else v) for k, v in s.items()} for s in self.scenes],
                "seats": seats, "combats": self.combats, "checks": self.checks, "heals": self.heals,
                "shown": {k: sorted(v) for k, v in self.shown.items()}, "chosen": self.chosen,
                "flags": sorted(k for k, v in pt.flags.items() if v), "refusals": dict(self.refusals),
                "plan_missed": self.a.plan_missed,
                "bag_hidden": self.bag_hidden,
                **({"trace": self.trace} if self.trace_on else {})}


def play(version, party: list[str], seed: int, policy: str | Policy, *, knowledge: str | None = None,
         heroes: list[dict] | None = None, mode: str | None = None, death_mode: str = "permadeath",
         budget: int = 1500, trace: bool = False) -> dict:
    pol = POLICIES[policy] if isinstance(policy, str) else policy
    a = StoryAgent(version, party, policy=pol, seed=seed, heroes=heroes, mode=mode, death_mode=death_mode, trace=trace,
                   knowledge="omniscient" if knowledge == "omniscient" else "observable")
    r = a.play(budget)
    return {"strategy": pol.name, "knowledge": knowledge or pol.knowledge, "outcome": r["outcome"],
            "stopped": r["unfinished"], "detail": r["detail"], "last_scene": a.d.pt.scene, "commands": a.d.commands,
            **a.rec.result()}


# ---------------------------------------------------------------------------------------- the table of docs/BALANCE.md

def _job(j: tuple[str, str, tuple[str, ...], int, str]) -> dict:
    from tools.balance import matrix as m
    cid, kind, party, seed, strategy = j
    r = play(m._version(cid), list(party), seed, strategy)
    return {"campaign": cid, "kind": kind, "party": [m.SHORT[h] for h in party], "seed": seed, "strategy": r["strategy"],
            "outcome": r["outcome"], "stopped": r["stopped"], "last_scene": r["last_scene"], "rounds": r["rounds"],
            "commands": r["commands"], "alive": [s["alive"] for s in r["seats"]]}


def table(runs: list[dict]) -> str:
    """Wins of the finished games by party size and by hero; an unfinished game is neither a win nor a loss."""
    from tools.balance.matrix import SHORT, wilson

    def cell(rs: list[dict]) -> str:
        fin = [r for r in rs if r["outcome"]]
        w = sum(r["outcome"] == "victory" for r in fin)
        lo, hi = wilson(w, len(fin))
        rest = f", недоиграно {len(rs) - len(fin)}" if len(fin) < len(rs) else ""
        return f"{w}/{len(fin)} ({100 * lo:.0f}–{100 * hi:.0f}%{rest})"
    by = {k: [r for r in runs if r["kind"] == k] for k in ("solo", "pair", "trio")}
    out = ["| Отряд | Победы (95% интервал) | Раундов в медиане | Дожили все |", "|---|---|---|---|"]
    for k, name in (("solo", "Один"), ("pair", "Двое"), ("trio", "Трое")):
        if by[k]:
            rounds = sorted(r["rounds"] for r in by[k])
            out.append(f"| {name} | {cell(by[k])} | {rounds[len(rounds) // 2]} | {sum(all(r['alive']) for r in by[k])} из {len(by[k])} |")
    out += ["", "| Герой | Один | В паре | Где проигрывает |", "|---|---|---|---|"]
    for h in SHORT.values():
        lost = Counter(r["last_scene"] for r in runs if h in r["party"] and r["outcome"] == "defeat")
        solo, pair = ([r for r in by[k] if h in r["party"]] for k in ("solo", "pair"))
        out.append(f"| {h} | {cell(solo) if solo else '—'} | {cell(pair) if pair else '—'} | "
                   f"{', '.join(f'{s} ×{n}' for s, n in lost.most_common(3)) or '—'} |")
    return "\n".join(out)


def main() -> None:
    import argparse
    import json
    from concurrent.futures import ProcessPoolExecutor
    from pathlib import Path

    from tools.balance import matrix as m
    ap = argparse.ArgumentParser(description="The balance table of a dialogue-driven campaign (docs/BALANCE.md)")
    ap.add_argument("--out", help="where to save the runs (json)")
    ap.add_argument("--table", help="print the table of saved runs")
    ap.add_argument("--campaign", default="witches_spoon")
    ap.add_argument("--strategy", default="story", choices=sorted(POLICIES))
    ap.add_argument("--solo-seeds", type=int, default=8)
    ap.add_argument("--pair-seeds", type=int, default=4)
    ap.add_argument("--trio-seeds", type=int, default=4)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.table:
        print(table(json.loads(Path(a.table).read_text(encoding="utf-8"))["runs"]))
        return
    jobs = [(a.campaign, kind, party, seed, a.strategy)
            for kind, party, seed in m.compositions(a.solo_seeds, a.pair_seeds, a.trio_seeds)]
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        runs = list(ex.map(_job, jobs, chunksize=2))
    if a.out:
        v = m._version(a.campaign)
        meta = {"campaign": a.campaign, "strategy": a.strategy, "git_sha": m._git("rev-parse", "HEAD"),
                "content_hash": v.content_hash, "ruleset_hash": v.ruleset_hash, "runs": len(runs)}
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps({"meta": meta, "runs": runs}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(table(runs))


__all__ = ["POLICIES", "Policy", "StoryAgent", "play", "replace", "FAR"]

if __name__ == "__main__":
    main()
