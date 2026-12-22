"""A generic explorer that plays a published campaign on the REAL engine until it ends.

It knows nothing about the campaign's design, but it is NOT a player-observable agent (audit GPT-02 / C-ENG-06): it
reads the raw state — objects and NPCs under the fog, enemies that slipped out of sight, dialogue definitions (which
answer leads on, which needs an item) and world flags. Its results are «omniscient»; the player-observable agent and
the balance matrix live in tools/balance/agent.py and tools/balance/matrix.py. It tries the most promising thing
nearest to the hero:
take loose items, open/unlock/read/search/use objects, take container contents, talk to every NPC (choosing options
that start quests or pass checks first), fight what attacks, and leave through exits it has not used yet.
Every command goes through the reducer (campaign_driver.Driver); nothing is edited by hand.
"""

from __future__ import annotations

from collections import Counter

import sys
from dataclasses import dataclass, field
from pathlib import Path

from .config import BACKEND

if str(BACKEND / "tests") not in sys.path:
    sys.path.insert(0, str(BACKEND / "tests"))

from game.campaign_driver import Driver, Stuck, template_hero  # noqa: E402

from app.game.engine import interaction_options  # noqa: E402
from app.game.views import _exits  # noqa: E402
from app.game.world import CampaignVersion  # noqa: E402

ACTION_ORDER = ("take", "unlock", "open", "read", "search", "use", "pull", "pick_lock", "force", "disarm", "talk")
SKIP_REASONS = {"not_available", "already_done", "already_tried", "needs_key", "condition_unmet", "needs_tool"}


class GiveUp(Exception):
    """The explorer stops the run (an auto-player limit, not a verdict on the campaign); not caught by a step."""


@dataclass
class Report:
    outcome: str | None = None
    steps: list[str] = field(default_factory=list)
    scenes: list[str] = field(default_factory=list)
    quests: dict = field(default_factory=dict)
    commands: int = 0
    error: str | None = None

    def as_dict(self) -> dict:
        return {"outcome": self.outcome, "scenes": self.scenes, "quests": self.quests, "commands": self.commands,
                "steps": self.steps[-80:], "error": self.error}


class Explorer:
    def __init__(self, version: CampaignVersion, template: str, *, seed: int = 1,
                 companion: str | list[str] | None = None):
        """``companion``: one or more hero templates that travel and fight alongside (a party, the no-GM mode);
        the explorer still decides only for ``hero``."""
        heroes = [template_hero("hero", template, "Странник")]
        mates = [companion] if isinstance(companion, str) else list(companion or [])
        for i, tpl in enumerate(mates):
            heroes.append(template_hero("mate" if i == 0 else f"mate{i + 1}", tpl, "Спутник" if i == 0 else f"Спутник {i + 1}"))
        self.d = Driver(version, heroes, mode="no_gm" if companion else "solo", seed=seed, abilities=True)
        self.tried: set[tuple] = set()
        self.refused: dict[tuple, str] = {}   # an action the engine refused, and the world it was refused in
        self.talked: dict[str, str] = {}          # npc -> world signature at the last talk (talk again when it changes)
        self.chosen: set[tuple[str, str, str]] = set()  # (dialogue, node, option) ever chosen
        self.used_exits: Counter[tuple[str, str]] = Counter()   # how often each exit was taken (round-robin)
        self.failed_gathers: Counter[str] = Counter()   # a party that could not gather at an exit, by transition
        # GPT-01: cells already walked to, per scene — the same (x, y) on another map is another place
        self.tried_cells: set[tuple[str, tuple[int, int]]] = set()
        self.rep = Report()
        self.me = "hero"        # the hero the explorer decides for; the companion takes over if «hero» falls

    # ------------------------------------------------------------------ helpers
    def _dist(self, cell) -> int:
        here = self.d.hero(self.me).pos.cell()
        if here is None or cell is None:
            return 0
        return max(abs(here[0] - cell[0]), abs(here[1] - cell[1]))

    def _note(self, s: str) -> None:
        self.rep.steps.append(f"[{self.d.pt.scene}] {s}")

    def _objects(self):
        sc = self.d.pt.scenes[self.d.pt.scene]
        return [o for o in sc.objects.values() if not o.hidden and not o.removed and o.kind == "world_object"]

    # ------------------------------------------------------------------ candidates
    def _object_moves(self) -> list[tuple[int, str, tuple]]:
        out = []
        for o in self._objects():
            opts = interaction_options(self.d.pt, self.d.ctx, self.me, o.id)
            for op in opts:
                key = (self.d.pt.scene, o.id, op["action"], o.state)
                if key in self.tried or op["action"] in ("close", "travel") or self.refused.get(key) == self._world():
                    continue
                if op.get("reason") in SKIP_REASONS or op.get("key") == "missing":
                    continue
                rank = ACTION_ORDER.index(op["action"]) if op["action"] in ACTION_ORDER else len(ACTION_ORDER)
                out.append((self._dist((o.x, o.y)) * 10 + rank, "interact", (o.id, op["action"], key)))
            if o.contents and not o.looted and ("take", o.id, o.state) not in self.tried:
                out.append((self._dist((o.x, o.y)) * 10, "loot", (o.id,)))
        return out

    def _explore_moves(self) -> list[tuple[int, str, tuple]]:
        """The nearest reachable floor cell nobody has seen yet (exits and objects there are still unknown)."""
        sc = self.d.pt.scenes[self.d.pt.scene]
        if not sc.explored:
            return []
        m = self.d.ctx.map_for(self.d.ctx.scene_def(self.d.pt.scene))
        here = self.d.hero(self.me).pos.cell()
        dist = self.d._dist_field({here}) if here else {}
        best = None
        for y, row in enumerate(sc.explored):
            for x, seen in enumerate(row):
                if seen == "0" and not m.is_blocked(x, y) and (x, y) in dist and (self.d.pt.scene, (x, y)) not in self.tried_cells:
                    if best is None or dist[(x, y)] < best[0]:
                        best = (dist[(x, y)], (x, y))
        return [(800 + best[0], "explore", (best[1],))] if best else []

    def _npc_moves(self) -> list[tuple[int, str, tuple]]:
        out = []
        for ch in self.d.pt.characters.values():
            if ch.side != "npc" or not ch.alive or self.talked.get(ch.id) == self._world() or ch.pos.scene != self.d.pt.scene:
                continue
            d = self.d.ctx.catalog.defs.get(ch.ref)
            if d is not None and getattr(d, "dialogues", None):
                out.append((self._dist(ch.pos.cell()) * 10 + 5, "talk", (ch.id,)))
        return out

    def _exit_moves(self) -> list[tuple[int, str, tuple]]:
        out = []
        # the whole party judges an exit's condition (the one who carries the key opens the way)
        for e in _exits(self.d.pt, self.d.ctx, f"hero:{self.me}" if len(self.d.living()) == 1 else "party"):
            if not e["condition_met"] or e["x"] is None:
                continue
            key = (self.d.pt.scene, e["transition"])
            out.append((1000 + 500 * self.used_exits[key] + self._dist((e["x"], e["y"])), "exit",
                        (e["transition"], (e["x"], e["y"]), key)))
        return out

    # ------------------------------------------------------------------ actions
    def _world(self) -> str:
        """What can change a conversation: flags, quests and what the party carries (the whole party: whoever
        talks — the hero or a companion — the same world must give the same signature, or a talk repeats forever)."""
        pt = self.d.pt
        return repr((sorted(k for k, v in pt.flags.items() if v), sorted((q, v.get("status")) for q, v in pt.quests.items()),
                     sorted(i for h in pt.heroes for i in self.d.hero(h).inventory)))

    def _speaker(self) -> str:
        """Who talks: the hero, unless a companion carries an item that some answer asks for (an armlet to show,
        a letter to hand over) — a player would let the one who holds it speak. The engine checks the speaker."""
        wanted: set[str] = set()
        for dd in self.d.ctx.catalog.defs.values():
            for n in getattr(dd, "nodes", None) or ():
                for o in n.options:
                    if o.condition is not None and o.condition.has_item:
                        wanted.add(o.condition.has_item)
        living = [self.me] + [h for h in self.d.living() if h != self.me]
        return max(living, key=lambda h: (len(wanted & set(self.d.hero(h).inventory)), h == self.me))

    def _talk(self, npc: str) -> None:
        self.talked[npc] = self._world()
        d = self.d
        ch = d.pt.characters[npc]
        who = self._speaker()
        d.goto(who, ch.pos.cell(), near=True)
        out = d.try_act(who, {"type": "dialogue_start", "hero": who, "npc": npc})
        if not out.ok:
            self._note(f"разговор с {npc} не начался: {out.rejection.code}")
            return
        chosen: set[str] = set()
        for _ in range(12):
            s = d.dialogue()
            if s is None:
                break
            ddef = d.ctx.catalog.defs[s["dialogue"]]
            node = next(n for n in ddef.nodes if n.id == s["node"])
            spec = {o.id: o for o in node.options}
            opts = [o for o in (s.get("render") or {}).get("options", []) if o.get("available") and not o.get("done")]
            if not opts:
                break

            def score(o):
                full = spec.get(o["id"])
                if full is None:            # the server's own «go on»: after what the branch itself still offers
                    return (False, False, False, False)
                return (o["id"] in chosen, (s["dialogue"], s["node"], o["id"]) in self.chosen,
                        not (full.ops or full.check or full.next), full.next is None)
            o = sorted(opts, key=score)[0]
            chosen.add(o["id"])
            self.chosen.add((s["dialogue"], s["node"], o["id"]))
            r = d.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": o["id"]})
            d.settle()
            self._note(f"говорит с {npc}: «{o.get('text', o['id'])[:50]}»" + ("" if r.ok else f" (отказ {r.rejection.code})"))
            if not r.ok:
                break
            if d.pt.pending is not None:          # a risky answer waits for the hero's dice
                d.settle()
        if d.dialogue() is not None:
            s = d.dialogue()
            d.try_({"type": "dialogue_leave", "session": s["id"]})
            d.settle()

    def step(self) -> bool:
        d = self.d
        d.settle()
        if d.over:
            return False
        if not d.hero(self.me).alive:
            rest = [h for h in d.living()]
            if not rest:
                return False
            self._note(f"{d.hero(self.me).name} пал — дальше ведёт {d.hero(rest[0]).name}")
            self.me = rest[0]
        if d.pt.combat:
            d.fight_step()
            return True
        if d.pt.scene not in self.rep.scenes:
            self.rep.scenes.append(d.pt.scene)
        moves = sorted(self._object_moves() + self._npc_moves() + self._explore_moves() + self._exit_moves(),
                       key=lambda m: m[0])
        if not moves:
            raise Stuck(f"nothing left to try in scene {d.pt.scene}")
        _, kind, arg = moves[0]
        try:
            self._do(kind, arg)
            self._follow()
        except Stuck as e:                      # the target is out of reach for now: try something else
            if not self._by_companion(kind, arg):
                self._note(f"недостижимо: {str(e)[:80]}")
        except AssertionError as e:             # the engine refused (a condition the hero cannot see yet)
            self._note(f"отказ движка: {str(e)[:100]}")
        return True

    def _by_companion(self, kind: str, arg: tuple) -> bool:
        """The hero cannot reach an object or a person (often because the companion stands on the only cell next
        to it): the companion, who is there, does it instead, as a player at the table would. True when done."""
        if kind not in ("interact", "loot", "talk") or not self._others():
            return False
        me = self.me
        for h in self._others():
            self.me = h
            try:
                self._do(kind, arg)
                self._note(f"это делает {self.d.hero(h).name}")
                return True
            except (Stuck, AssertionError):
                continue
            finally:
                self.me = me
        return False

    # ------------------------------------------------------------------ the companion (party of two)
    def _others(self) -> list[str]:
        d = self.d
        return [h for h in d.living() if h != self.me and d.hero(h).pos.scene == d.pt.scene]

    def _follow(self) -> None:
        """The companion keeps close (a story point «all heroes in the area» needs it there too) instead of
        standing in a doorway where it would wall the hero in."""
        here = self.d.hero(self.me).pos.cell()
        for h in self._others():
            c = self.d.hero(h).pos.cell()
            if here is None or c is None or max(abs(c[0] - here[0]), abs(c[1] - here[1])) <= 1:
                continue
            try:
                self.d.goto(h, here, near=True, max_turns=6)
            except Stuck:
                pass

    def _lead(self, cell) -> bool:
        """The hero is walled in (by the companion in a narrow way): the companion walks there first, then the
        hero tries again. True when the hero got there."""
        if not self._others():
            return False
        for h in self._others():
            try:
                self.d.goto(h, cell, near=True, max_turns=10)
            except Stuck:
                pass
        try:
            self.d.goto(self.me, cell, near=True, max_turns=15)
            return True
        except Stuck:
            return False

    def _do(self, kind: str, arg: tuple) -> None:
        d = self.d
        if kind == "interact":
            oid, action, key = arg
            self.tried.add(key)
            try:
                ok = d.interact(self.me, oid, action)
            except AssertionError:
                # refused (a condition not met yet: a password, a flag): worth another try once the world changes
                self.tried.discard(key)
                self.refused[key] = self._world()
                raise
            self._note(f"{action} {oid}: {'успех' if ok else 'не вышло'}")
        elif kind == "loot":
            oid = arg[0]
            self.tried.add(("take", oid, d.obj(oid).state))
            o = d.obj(oid)
            d.goto(self.me, (o.x, o.y), near=True)
            r = d.try_act(self.me, {"type": "take_item", "hero": self.me, "object": oid, "item": None})
            self._note(f"забирает из {oid}" + ("" if r.ok else f" — отказ {r.rejection.code}"))
        elif kind == "talk":
            self._talk(arg[0])
        elif kind == "explore":
            self.tried_cells.add((self.d.pt.scene, arg[0]))
            try:
                d.goto(self.me, arg[0], near=True, max_turns=15)
            except Stuck:
                if not self._lead(arg[0]):
                    self._note(f"не дошёл до {arg[0]}")
        else:
            tid, cell, key = arg
            self.used_exits[key] += 1
            before = d.pt.scene
            lead = self._opener(tid)
            try:
                d.travel(lead, tid, cell)
            except Stuck as e:
                # a party that cannot gather costs thousands of engine commands per try: after five the run ends as
                # unfinished (an auto-player limit, reported as such) instead of grinding the whole step budget.
                # A lone hero is only held up for a while (an NPC in the way) and keeps trying.
                if len(d.living()) > 1:
                    self.failed_gathers[tid] += 1
                    if self.failed_gathers[tid] >= 5:
                        raise GiveUp(f"the party could not gather at {tid} five times: {str(e)[:80]}") from None
                raise
            except AssertionError as e:
                self._note(f"переход {tid} отклонён: {str(e)[:80]}")
                return
            self._note(f"переход {tid}: {before} → {d.pt.scene} (HP {d.hero('hero').hp})")

    def _opener(self, tid: str) -> str:
        """Who presses the exit: the explorer's hero, or a companion for whom the way is open (it carries the key
        item, its stats pass) — at a real table the player whose hero holds the armlet steps forward."""
        from app.game.engine import Tx, condition_ok
        t = next(x for x in self.d.ctx.version.campaign.transitions if x.id == tid)
        tx = Tx(self.d.pt, self.d.ctx)
        for h in [self.me] + [x for x in self.d.living() if x != self.me]:
            if condition_ok(tx, t.condition, self.d.hero(h)):
                return h
        return self.me

    def play(self, budget: int = 400) -> Report:
        try:
            for _ in range(budget):
                if not self.step():
                    break
            else:
                self.rep.error = "step budget exhausted"
        except (Stuck, GiveUp) as e:
            self.rep.error = f"stuck: {e}"
        except AssertionError as e:
            self.rep.error = f"engine refused: {str(e)[:300]}"
        self.rep.outcome = self.d.pt.outcome
        self.rep.quests = {q: v.get("status") for q, v in self.d.pt.quests.items()}
        self.rep.commands = self.d.commands
        return self.rep


def play(version: CampaignVersion, template: str = "hero_template.warrior.veteran", seeds: range = range(1, 4)) -> list[dict]:
    out = []
    for s in seeds:
        out.append(Explorer(version, template, seed=s).play().as_dict() | {"seed": s, "template": template})
    return out


def play_builtin(cid: str, root: Path | None = None, **kw) -> list[dict]:
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    return play(publish_builtin(load_builtin(cid, root)), **kw)
