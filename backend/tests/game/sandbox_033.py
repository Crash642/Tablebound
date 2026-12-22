"""One small room over the whole core library, played by ordinary commands (used by the 0.3.3 rule tests).

Nothing here edits a playthrough by hand: a sandbox is an ordinary campaign version (one map, one scene, placements), and
``story``/``publish`` go through the product's own validator and publisher, as an author does in the Workshop.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Iterable

from app.game import effects as fx
from app.game.builtin_campaigns import core_definitions
from app.game.catalog import Catalog
from app.game.dice import CounterRng, ScriptedRng
from app.game.engine import Actor, Outcome, apply, build_context, legal_moves, new_playthrough
from app.game.publish import publish_campaign
from app.game.rules import load as load_ruleset
from app.game.validate import validate_campaign
from app.game.world import Campaign, CampaignVersion, MapDef
from app.game.world_systems import install_all

RULES = load_ruleset("candidate-1")
SYSTEM = Actor("system")
SHORT = {"STR": "strength", "DEX": "dexterity", "INT": "intellect", "END": "endurance", "PER": "perception",
         "LUCK": "luck"}


@lru_cache(maxsize=1)
def core_defs() -> dict[str, dict]:
    return {d["id"]: d for d in core_definitions()}


def stats(**kw: int) -> dict[str, int]:
    """stats(STR=4, END=4) -> a full six-stat dictionary."""
    return {**dict.fromkeys(SHORT.values(), 0), **{SHORT[k]: v for k, v in kw.items()}}


def hero(hid: str, cls: str | None = None, base: dict[str, int] | None = None, *, template: str | None = None,
         bonus: dict[str, int] | None = None) -> dict[str, Any]:
    h: dict[str, Any] = {"id": hid, "name": hid.title()}
    if template:
        h["template_id"] = f"hero_template.{template}"
    else:
        h.update(class_id=f"class.class.{cls}", base_stats=base)
    return {**h, "bonus": bonus} if bonus else h


def open_field(cols: int, rows: int) -> list[str]:
    return ["." * cols for _ in range(rows)]


def sandbox(mask: list[str], placements: Iterable[dict] = (), *, entry: tuple[int, int] = (0, 0),
            extra_defs: Iterable[dict] = (), event_pool: dict | None = None, tags: Iterable[str] = ()) -> CampaignVersion:
    """One hand-built scene. ``placements``: {"id", "ref", "cell": (x, y), ...}."""
    pls = [{**p, "cell": {"x": p["cell"][0], "y": p["cell"][1]}} for p in placements]
    sc: dict[str, Any] = {"id": "s1", "map_id": "map.sandbox", "map_version": 1, "name": "sandbox", "placements": pls}
    if event_pool:
        sc["event_pool"] = event_pool
    m = {"id": "map.sandbox", "name": "sandbox", "blocked": mask, "tags": list(tags),
         "grid": {"cols": len(mask[0]), "rows": len(mask), "cell_px": 64},
         "points": [{"id": "in", "kind": "entry", "cell": {"x": entry[0], "y": entry[1]}}]}
    return CampaignVersion.model_validate({
        "campaign_id": "camp.sandbox", "version": 1, "maps": {"map.sandbox@1": m},
        "defs": {**core_defs(), **{d["id"]: d for d in extra_defs}},
        "campaign": {"id": "camp.sandbox", "name": "Sandbox", "scenes": [sc], "start_scene": "s1",
                     "party": {"min_heroes": 1, "max_heroes": 3}},
        "ruleset": RULES.id, "ruleset_version": RULES.version, "seed": 1, "content_hash": "x"})


class Game:
    """A playthrough driven by ordinary commands; keeps the whole log."""

    def __init__(self, version: CampaignVersion, heroes: list[dict], *, seed: int = 1, dice: list[int] | None = None,
                 mode: str = "no_gm", dice_mode: str = "digital"):
        self.rng: Any = ScriptedRng(dice) if dice is not None else CounterRng()
        self.ctx = build_context(version, SYSTEM, rng=self.rng, installers=[install_all])
        self.pt = new_playthrough(self.ctx, "pt-x", mode, seed=seed)
        self.logs: list[Any] = []
        self.do({"type": "start", "heroes": heroes, "dice_mode": dice_mode, "death_mode": "permadeath"})

    def try_(self, cmd: dict) -> Outcome:
        out = apply(self.pt, cmd, self.ctx)
        if out.ok:
            self.pt = out.state
            self.logs.extend(out.logs)
        return out

    def do(self, cmd: dict, *dice: int) -> Outcome:
        """Send a command that must be accepted; ``dice`` are queued for the scripted source first."""
        if dice:
            self.rng.push(*dice)
        out = self.try_(cmd)
        assert out.ok, (cmd, out.rejection)
        return out

    def end(self, hid: str, *dice: int) -> Outcome:
        return self.do({"type": "end_turn", "hero": hid}, *dice)

    def move(self, hid: str, x: int, y: int) -> Outcome:
        return self.do({"type": "move", "hero": hid, "x": x, "y": y})

    def attack(self, hid: str, target: str, *dice: int) -> Outcome:
        return self.do({"type": "attack", "hero": hid, "target": target}, *dice)

    def ability(self, hid: str, ab: str, target: str | None = None, *dice: int) -> Outcome:
        return self.do({"type": "use_ability", "hero": hid, "ability": ab, "target": target}, *dice)

    def use(self, hid: str, item: str, target: str | None = None, *dice: int) -> Outcome:
        return self.do({"type": "use_item", "hero": hid, "item": item, "target": target}, *dice)

    def ch(self, cid: str):
        return self.pt.characters[cid]

    def eff(self, cid: str) -> dict[str, int]:
        return fx.effective_stats(self.ctx, self.ch(cid))

    def reach(self, hid: str) -> list[tuple[int, int]]:
        return legal_moves(self.pt, self.ctx, hid)

    def logged(self, kind: str, /, **match: Any) -> list[Any]:
        return [e for e in self.logs if e.kind == kind and all(e.data.get(k) == v for k, v in match.items())]

    def pass_foes(self) -> None:
        """The GM lets every enemy stand still (the enemies must be under the GM's control)."""
        while self.pt.turn.side == "enemies":
            self.do({"type": "enemy_act", "enemy": self.pt.turn.active, "action": "end"})

    def pass_pauses(self) -> None:
        for _ in range(60):
            p = self.pt.pause
            if p is None or self.pt.outcome is not None:
                return
            extra = {"proposal": p.data["proposal"]} if p.kind == "transition" else {}
            who = p.awaiting[0]
            self.do({"type": "ack", "hero": None if who == "gm" else who, "accept": True, **extra})

    def walk(self, hid: str, goal: tuple[int, int], turns: int = 8) -> None:
        """A lone hero walks over an open map by ordinary moves."""
        for _ in range(turns):
            if self.ch(hid).pos.cell() == goal:
                return
            cells = self.reach(hid)
            self.move(hid, *(goal if goal in cells else min(cells, key=lambda c: (abs(c[0] - goal[0]) + abs(c[1] - goal[1]), c))))
            if self.ch(hid).pos.cell() != goal:
                self.end(hid)


def duel(*heroes: dict, foe: str = "enemy.goblin.boss", placements: Iterable[dict] = (), foe_at: tuple[int, int] = (9, 6)) -> Game:
    """Heroes against one enemy in an open field; the GM moves the enemy, every die is given by the test."""
    g = Game(sandbox(open_field(12, 8), [{"id": "foe", "ref": foe, "cell": foe_at}, *placements], entry=(1, 1)),
             list(heroes), dice=[], mode="gm")
    if g.pt.turn.side == "heroes":
        g.do({"type": "gm_set_enemy_control", "mode": "manual"})
    return g


# ---------------------------------------------------------------- [an optional first room ->] one room -> victory

def map_of(mid: str, rows: list[str], entry: tuple[int, int], exit_: tuple[int, int] | None = None,
           regions: Iterable[dict] = ()) -> MapDef:
    pts = [{"id": "in", "kind": "entry", "cell": {"x": entry[0], "y": entry[1]}}]
    if exit_:
        pts.append({"id": "out", "kind": "exit", "cell": {"x": exit_[0], "y": exit_[1]}})
    return MapDef.model_validate({"id": mid, "name": mid, "blocked": rows, "points": pts, "regions": list(regions),
                                  "grid": {"cols": len(rows[0]), "rows": len(rows), "cell_px": 64}})


def story(rows: list[str], entry, exit_, placements=(), *, extra=(), quests=(), first: MapDef | None = None):
    """Returns (campaign, maps, catalog)."""
    maps = {"map.room@1": map_of("map.room", rows, entry, exit_), "map.end@1": map_of("map.end", open_field(4, 3), (0, 1))}
    scenes = [{"id": "room", "map_id": "map.room", "map_version": 1, "name": "Room",
               "role": "free" if first else "start", "placements": list(placements)},
              {"id": "end", "map_id": "map.end", "map_version": 1, "name": "End", "role": "terminal", "outcome": "victory"}]
    ways = [{"id": "leave", "from_scene": "room", "from_point": "out", "to_scene": "end", "to_point": "in"}]
    if first:
        maps["map.first@1"] = first
        scenes.insert(0, {"id": "first", "map_id": "map.first", "map_version": 1, "name": "First", "role": "start"})
        ways.insert(0, {"id": "go", "from_scene": "first", "from_point": "out", "to_scene": "room", "to_point": "in"})
    camp = Campaign.model_validate({
        "id": "camp.mini", "name": "Mini", "premise": "p", "start_scene": scenes[0]["id"], "start_point": "in",
        "party": {"min_heroes": 1, "max_heroes": 2, "death_modes": ["permadeath", "lenient"]},
        "scenes": scenes, "transitions": ways, "quests": list(quests)})
    return camp, maps, Catalog.model_validate({"defs": {**core_defs(), **{d["id"]: d for d in extra}}})


def publish(camp, maps, cat) -> CampaignVersion:
    return publish_campaign(camp, maps, cat, version=1, ruleset=RULES)


def issues(camp, maps, cat, level: str = "error") -> list[str]:
    return [i.code for i in validate_campaign(camp, maps, cat, RULES) if i.level == level]
