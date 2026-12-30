"""Scripted playthrough driver for the built-in campaigns on the REAL engine (no mocks).

Drives ``app.game.engine.apply`` with the WORLD systems installed (``world_systems.install_all`` when the
module exists). High-level helpers walk heroes with legal moves only (the engine validates every step),
acknowledge narrative/transition pauses, fight any combat that starts on the way and answer dialogues.
Every command goes through the reducer; nothing in the state is edited by hand.
"""

from __future__ import annotations

import contextlib
from typing import Any, Callable, Iterable

from app.game import grid
from app.game.dice import CounterRng, RngSource
from app.game.engine import Actor, Outcome, Tx, apply, build_context, legal_moves, new_playthrough
from app.game.state import Character, Playthrough
from app.game.world import CampaignVersion

try:  # WORLD systems (narrative / triggers / quests / events / dialogue) — used when present
    from app.game.world_systems import install_all as _install_all
    INSTALLERS: tuple = (_install_all,)
except ImportError:  # pragma: no cover - only before the WORLD agent's modules exist
    INSTALLERS = ()

WORLD = bool(INSTALLERS)
SYSTEM = Actor("system")


class Stuck(AssertionError):
    pass


def template_hero(hid: str, template: str, name: str | None = None) -> dict:
    return {"id": hid, "name": name or hid.title(), "template_id": template}


class Driver:
    def __init__(self, version: CampaignVersion, heroes: list[dict], *, mode: str = "solo", seed: int = 1,
                 rng: RngSource | None = None, death_mode: str = "permadeath", world: bool = True,
                 abilities: bool = False):
        """``abilities``: the hero also uses its class abilities in combat (an enemy ability in reach before the
        weapon, a healing one when low) — the balance matrix plays like that; the route tests keep weapons only."""
        self.abilities = abilities
        self.ctx = build_context(version, SYSTEM, rng=rng or CounterRng(), installers=INSTALLERS if world else ())
        self.pt: Playthrough = new_playthrough(self.ctx, "pt-demo", mode, seed=seed)
        self.logs: list[Any] = []
        self.commands = 0
        self.do({"type": "start", "heroes": heroes, "dice_mode": "digital", "death_mode": death_mode})

    # ------------------------------------------------------------------ raw commands
    def try_(self, cmd: dict) -> Outcome:
        out = apply(self.pt, cmd, self.ctx)
        self.commands += 1
        if out.ok:
            self.pt = out.state
            self.logs.extend(out.logs)
        return out

    def do(self, cmd: dict) -> Outcome:
        out = self.try_(cmd)
        assert out.ok, (cmd, out.rejection)
        return out

    def kinds(self) -> list[str]:
        return [e.kind for e in self.logs]

    def logged(self, kind: str, **match: Any) -> list[Any]:
        return [e for e in self.logs if e.kind == kind and all(e.data.get(k) == v for k, v in match.items())]

    # ------------------------------------------------------------------ state helpers
    @property
    def over(self) -> bool:
        return self.pt.outcome is not None

    def hero(self, hid: str) -> Character:
        return self.pt.characters[hid]

    def living(self) -> list[str]:
        return [h for h in self.pt.heroes if self.pt.characters[h].alive]

    def obj(self, oid: str, scene: str | None = None):
        return self.pt.scenes[scene or self.pt.scene].objects[oid]

    def owns(self, hid: str, item: str) -> bool:
        h = self.hero(hid)
        return item in h.inventory or item in h.equipped.values()

    def dialogue(self) -> dict | None:
        return (self.pt.world.get("dialogue") or {}).get("active")

    # ------------------------------------------------------------------ pauses and turns
    def settle(self) -> None:
        """Acknowledge every open pause (narration, transition) on behalf of whoever is awaited."""
        guard = 0
        while self.pt.pause is not None and not self.over:
            guard += 1
            assert guard < 50, f"pause does not close: {self.pt.pause}"
            who = self.pt.pause.awaiting[0]
            prop = {"proposal": self.pt.pause.data["proposal"]} if self.pt.pause.kind == "transition" else {}
            self.do({"type": "ack", "hero": None if who == "gm" else who, "accept": True, **prop})

    def close_talk(self) -> None:
        """A conversation that is still open after its answer (U1) is left before anything else is done."""
        s = self.dialogue()
        if s is not None and not s["awaiting_check"]:
            self.do({"type": "dialogue_leave", "session": s["id"]})
            self.settle()

    def _ensure_turn(self, hid: str, budget: int = 40) -> None:
        for _ in range(budget):
            self.settle()
            if self.over:
                return
            if self.pt.combat:
                self.fight_step()
                continue
            act = self.pt.turn.active
            if act == hid and not self.pt.turn.acted:
                return
            assert act is not None, "no active character outside combat"
            self.close_talk()
            self.do({"type": "end_turn", "hero": act})
        raise Stuck(f"{hid} never got a turn")

    def act(self, hid: str, cmd: dict) -> Outcome:
        """Run one hero command on that hero's own turn (other heroes pass, combat is fought first)."""
        self._ensure_turn(hid)
        if self.over:
            raise Stuck("the game ended before the command")
        out = self.do(cmd)
        self.settle()
        return out

    def try_act(self, hid: str, cmd: dict) -> Outcome:
        self._ensure_turn(hid)
        out = self.try_(cmd)
        self.settle()
        return out

    # ------------------------------------------------------------------ movement
    def _space(self) -> grid.Space:
        """What blocks a walk, as ``legal_moves`` sees it, minus the heroes (they step aside; a corridor full of
        companions is handled by the callers). Visible NPCs and enemies stay obstacles: a field that walked through
        a pinned NPC promised a way ``legal_moves`` never offers, and the hero was reported «unreachable»."""
        tx = Tx(self.pt, self.ctx)
        sp = tx.space(None, include_hidden=False)
        assert sp is not None, "no grid on this scene"
        sp.occupied -= {c for h in self.pt.heroes if (c := self.pt.characters[h].pos.cell()) is not None}
        return sp

    def _dist_field(self, goals: Iterable[tuple[int, int]], avoid: Iterable[tuple[int, int]] = ()) -> dict[tuple[int, int], int]:
        sp = self._space()
        sp.blocked_objects |= set(avoid)
        return grid.distances_to(sp, [g for g in goals if sp.static_free(g) and g not in sp.blocked_objects])

    def near_cells(self, cell: tuple[int, int]) -> set[tuple[int, int]]:
        sp = self._space()
        return {n for n in grid.neighbours(cell, sp.adjacency) if sp.passable(n)} | (
            {cell} if sp.passable(cell) else set())

    def goto(self, hid: str, target: tuple[int, int], *, near: bool = False, max_turns: int = 40,
             stop: Callable[["Driver"], bool] | None = None) -> bool:
        """Walk ``hid`` to ``target`` (or next to it). Fights any combat that starts. False = stopped/ended."""
        for _ in range(max_turns * 4):
            self.settle()
            self.close_talk()
            if self.over or not self.hero(hid).alive:
                return False
            if stop is not None and stop(self):
                return False
            if self.pt.combat:
                self.fight_step()
                continue
            goals = self.near_cells(target) if near else {target}
            here = self.hero(hid).pos.cell()
            if here in goals or (near and here is not None and max(abs(here[0] - target[0]), abs(here[1] - target[1])) <= 1):
                return True
            self._ensure_turn(hid)
            if self.over or self.pt.combat:
                continue
            dist = self._dist_field(goals)
            moves = legal_moves(self.pt, self.ctx, hid)
            here_d = dist.get(here, 10 ** 6)
            best = min(moves, key=lambda c: (dist.get(c, 10 ** 6), c), default=None)
            if best is None or dist.get(best, 10 ** 6) >= here_d:
                # the short way runs through a companion who stands still (a corridor): walk around the party
                mates = {c for h in self.living() if h != hid and (c := self.hero(h).pos.cell()) is not None}
                dist = self._dist_field(goals, avoid=mates)
                here_d = dist.get(here, 10 ** 6)
                best = min(moves, key=lambda c: (dist.get(c, 10 ** 6), c), default=None)
            if best is None or dist.get(best, 10 ** 6) >= here_d:
                self.do({"type": "end_turn", "hero": hid})
                continue
            self.do({"type": "move", "hero": hid, "x": best[0], "y": best[1]})
        raise Stuck(f"{hid} could not reach {target} in scene {self.pt.scene}")

    def gather(self, target: tuple[int, int]) -> None:
        """Bring every living hero to ``target`` or next to it (used before a transition in group modes; the engine
        accepts the point itself and one legal step from it). The hero nearest the point steps ONTO it, the others
        next to it — in a dead-end corridor two heroes both aiming «next to» block each other for good. If someone
        still cannot get through, the others go first (the reversed order)."""
        def far(h: str) -> int:
            c = self.hero(h).pos.cell()
            return 10 ** 6 if c is None else max(abs(c[0] - target[0]), abs(c[1] - target[1]))

        order = sorted(self.living(), key=far)
        if self._gather_deep_first(target, order):
            return
        for attempt in range(2):
            try:
                for i, h in enumerate(order):
                    if i == 0:
                        try:
                            self.goto(h, target)
                            continue
                        except Stuck:
                            pass                    # the point itself is taken / blocked: next to it will do
                    self.goto(h, target, near=True)
                return
            except Stuck:
                if attempt:
                    break
                order.reverse()
        self._gather_in_turns(target, order)

    def _gather_in_turns(self, target: tuple[int, int], order: list[str], rounds: int = 12) -> None:
        """Last resort: two heroes in a one-cell corridor each wait for the other to move first. Every hero walks
        a few turns in turn, round after round, until the whole party stands where the engine accepts the exit
        (the point or one legal step from it); Stuck when a whole round changes nothing."""
        def placed(h: str) -> bool:
            c = self.hero(h).pos.cell()
            return c is not None and grid.at_point(self._space(), c, target)

        for _ in range(rounds):
            before = {h: self.hero(h).pos.cell() for h in self.living()}
            for h in self.living():
                if self.over:
                    return
                if not placed(h):
                    with contextlib.suppress(Stuck):
                        self.goto(h, target, near=True, max_turns=3)
            if all(placed(h) for h in self.living()):
                return
            if {h: self.hero(h).pos.cell() for h in self.living()} == before:
                break
        raise Stuck(f"the party could not gather at {target} in scene {self.pt.scene}")

    def _gather_deep_first(self, target: tuple[int, int], order: list[str]) -> bool:
        """A party of three in a one-cell corridor that ends at the exit: whoever comes first must walk to the
        deepest gathering cell, or the next ones cannot pass. The cells the engine accepts (the point and its legal
        one-step neighbours) are filled from the one farthest from the party, the nearest hero first. False when
        that does not work out (the caller falls back to the simple order)."""
        if len(order) < 3:
            return False
        sp = self._space()
        cells = [c for c in sp.cells_within(target, 1)
                 if sp.static_free(c) and c not in sp.blocked_objects and grid.at_point(sp, c, target)]
        start = self.hero(order[0]).pos.cell()
        if start is None or len(cells) < len(order):
            return False
        field = grid.distances_to(sp, [start])
        cells.sort(key=lambda c: -field.get(c, -1))
        try:
            taken = {self.hero(h).pos.cell() for h in order} & set(cells)
            todo = [h for h in order if self.hero(h).pos.cell() not in cells]     # already standing there: stay
            for h, c in zip(todo, [c for c in cells if c not in taken]):
                self.goto(h, c)
            return True
        except Stuck:
            return False

    # ------------------------------------------------------------------ world actions
    def interact(self, hid: str, obj: str, action: str, *, retries: int = 12) -> bool:
        """Use an object (walks next to it). True on success; a failed check is NOT retried by the same hero (D34)."""
        o = self.obj(obj)
        for _ in range(retries):
            if not self.goto(hid, (o.x, o.y), near=True):
                return False
            before = (self.obj(obj).state, self.obj(obj).removed)
            out = self.try_act(hid, {"type": "interact", "hero": hid, "object": obj, "action": action})
            if not out.ok and out.rejection.code == "already_tried":
                return False          # D34: a failed risky try is not repeated under the same conditions
            assert out.ok, (action, obj, out.rejection)
            if any(e.kind == "interacted" and e.data.get("object") == obj for e in out.logs):
                return True
            assert (self.obj(obj).state, self.obj(obj).removed) == before
        return False

    def take(self, hid: str, obj: str, item: str | None = None) -> None:
        o = self.obj(obj)
        self.goto(hid, (o.x, o.y), near=True)
        self.act(hid, {"type": "take_item", "hero": hid, "object": obj, "item": item})

    def travel(self, hid: str, transition: str, point_cell: tuple[int, int]) -> None:
        if self.pt.mode not in ("solo", "test"):
            self.gather(point_cell)
        else:
            self.goto(hid, point_cell, near=True)
        self.close_talk()
        self.act(hid, {"type": "travel", "hero": hid, "transition": transition})
        self.settle()

    def talk(self, hid: str, npc: str, options: list[str]) -> None:
        ch = self.pt.characters[npc]
        self.goto(hid, ch.pos.cell(), near=True)
        self.act(hid, {"type": "dialogue_start", "hero": hid, "npc": npc})
        for opt in options:
            s = self.dialogue()
            assert s is not None, f"dialogue ended before option {opt}"
            self.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": opt})
            self.settle()
        if self.dialogue() is not None:
            s = self.dialogue()
            self.do({"type": "dialogue_leave", "session": s["id"]})

    # ------------------------------------------------------------------ combat
    def _enemies(self, visible: bool = True) -> list[Character]:
        """Engaged living enemies of the scene; ``visible=False`` also lists those that slipped out of sight
        (a player keeps searching for them — combat lasts while they are engaged)."""
        tx = Tx(self.pt, self.ctx)
        return [e for e in self.pt.enemies() if e.alive and e.engaged and tx.in_scene(e)
                and (not visible or not tx.is_secret_char(e))]

    def fight_step(self) -> None:
        """One hero decision in combat: heal when low, attack the nearest enemy in reach, else close in."""
        self.settle()
        if self.over or not self.pt.combat:
            return
        hid = self.pt.turn.active
        assert hid in self.pt.heroes, f"combat waits for a non-hero: {hid}"
        h = self.hero(hid)
        tx = Tx(self.pt, self.ctx)
        if h.hp * 3 <= h.max_hp:
            potion = next((i for i in h.inventory if i.startswith(("consumable.healing_potion", "consumable.herb.healing"))), None)
            if potion:
                self.do({"type": "use_item", "hero": hid, "item": potion, "target": hid})   # ally-target herbs need one
                self.settle()
                if self.over or not self.pt.combat or self.pt.turn.active != hid:
                    return
        from app.game.engine import hero_attack
        atk, _ = hero_attack(tx, h)
        foes = sorted(self._enemies(), key=lambda e: (tx.distance(h.pos.cell(), e.pos.cell()), e.hp, e.id))
        if self.abilities and self._ability_step(hid, foes):
            return
        for e in foes:
            if tx.distance(h.pos.cell(), e.pos.cell()) <= atk.range:
                self.do({"type": "attack", "hero": hid, "target": e.id})
                return
        hunt = foes or sorted(self._enemies(visible=False), key=lambda e: (tx.distance(h.pos.cell(), e.pos.cell()), e.id))
        if not hunt:
            self.do({"type": "end_turn", "hero": hid})
            return
        target = hunt[0].pos.cell()
        if self.pt.turn.movement_left > 0:
            goals = {c for c in self._space().cells_within(target, atk.range) if self._space().static_free(c)}
            dist = self._dist_field(goals)
            moves = legal_moves(self.pt, self.ctx, hid)
            here_d = dist.get(h.pos.cell(), 10 ** 6)
            best = min(moves, key=lambda c: (dist.get(c, 10 ** 6), c), default=None)
            if best is not None and dist.get(best, 10 ** 6) < here_d:
                self.do({"type": "move", "hero": hid, "x": best[0], "y": best[1]})
                self.settle()                       # a narrative point / trigger may pause the scene
                if self.over or not self.pt.combat or self.pt.turn.active != hid:
                    return
                h = self.hero(hid)
                tx = Tx(self.pt, self.ctx)
                for e in sorted(self._enemies(), key=lambda e: (tx.distance(h.pos.cell(), e.pos.cell()), e.hp, e.id)):
                    if tx.distance(h.pos.cell(), e.pos.cell()) <= atk.range:
                        self.do({"type": "attack", "hero": hid, "target": e.id})
                        return
        self.settle()
        if self.pt.combat and self.pt.turn.active == hid and not self.over:
            self.do({"type": "end_turn", "hero": hid})

    def _ability_step(self, hid: str, foes: list[Character]) -> bool:
        """A usable combat ability: heal/protect the hero when at half health or less, else the longest-reaching
        enemy ability that reaches the nearest foe. True when an ability was used (the turn goes on as the engine
        says)."""
        from app.game.engine import ability_options
        h = self.hero(hid)
        tx = Tx(self.pt, self.ctx)
        opts = [a for a in ability_options(self.pt, self.ctx, hid) if a["usable"]]
        if h.hp * 2 <= h.max_hp:
            for a in opts:
                if a["target"] in ("self", "ally", "party") and self._heals(a["id"]):
                    out = self.try_({"type": "use_ability", "hero": hid, "ability": a["id"],
                                     **({"target": hid} if a["target"] == "ally" else {})})
                    if out.ok:
                        self.settle()
                        return True
        for a in sorted((a for a in opts if a["target"] == "enemy"), key=lambda a: -(a["range"] or 0)):
            for e in foes:
                if tx.distance(h.pos.cell(), e.pos.cell()) <= (a["range"] or 1):
                    out = self.try_({"type": "use_ability", "hero": hid, "ability": a["id"], "target": e.id})
                    if out.ok:
                        self.settle()
                        return True
        return False

    def _heals(self, ability: str) -> bool:
        """Healing said outright, or by an effect that heals (the healer's prayer is ``apply_effect`` of ``effect.heal.std``)."""
        from app.game.catalog import AbilityDef, EffectDef, OpApplyEffect, OpHeal
        defs = self.ctx.catalog.defs
        d = defs.get(ability)
        return isinstance(d, AbilityDef) and any(
            isinstance(op, OpHeal) or isinstance(op, OpApplyEffect) and isinstance(e := defs.get(op.effect), EffectDef) and e.effect.heal > 0
            for op in d.ops)

    def fight(self, max_steps: int = 400) -> None:
        for _ in range(max_steps):
            self.settle()
            if self.over or not self.pt.combat:
                return
            self.fight_step()
        raise Stuck("combat did not finish")
