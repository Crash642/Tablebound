"""Hand-built campaign versions for the WORLD systems tests (built on the CORE test factory defs/map)."""

from __future__ import annotations

import copy
from typing import Any

from app.game.dice import RngSource, ScriptedRng
from app.game.engine import Actor, EngineContext, apply, build_context, new_playthrough
from app.game.rules import BUILTIN, Ruleset
from app.game.state import Playthrough
from app.game.world import CampaignVersion
from app.game.world_systems import install_all

from .factory import MASK, base_defs, hero  # noqa: F401  (hero re-exported for tests)

SYSTEM = Actor("system")
GM = Actor("gm")
HOST = Actor("host")


def event(id_, category, impact=1.0, ops=None, repeatable=False, scope="any", contexts=None) -> dict[str, Any]:
    return {"id": id_, "kind": "event", "name": id_, "category": category, "impact": impact, "scope": scope,
            "ops": ops if ops is not None else [{"op": "set_flag", "flag": f"ev.{id_}"}],
            "repeatable": repeatable, "contexts": contexts or []}


def quest(id_, otype, *, target=None, group=None, count=1, area=None, flag=None, activation="trigger",
          rewards=None, secret=False, optional=True, instruction="") -> dict[str, Any]:
    obj: dict[str, Any] = {"type": otype, "count": count}
    for k, v in (("target", target), ("group", group), ("area", area), ("flag", flag)):
        if v is not None:
            obj[k] = v
    if instruction:
        obj["instruction"] = instruction
    return {"id": id_, "kind": "quest", "name": id_, "activation": activation, "objective": obj,
            "rewards": rewards or [], "secret": secret, "optional": optional}


def npc(id_, dialogues, campaign_bound=False) -> dict[str, Any]:
    return {"id": id_, "kind": "npc", "name": id_, "role": "villager", "dialogues": dialogues,
            "campaign_bound": campaign_bound}


def map_def(id_="map.hall", mask=None, tags=None, regions=None, points=None) -> dict[str, Any]:
    m = mask or MASK
    return {"id": id_, "name": id_, "grid": {"cols": len(m[0]), "rows": len(m), "cell_px": 64}, "blocked": m,
            "points": points or [{"id": "in", "kind": "entry", "cell": {"x": 1, "y": 2}},
                                 {"id": "out", "kind": "exit", "cell": {"x": len(m[0]) - 1, "y": 2}}],
            "regions": regions or [], "tags": tags or []}


def scene(id_="s1", map_id="map.hall", **kw) -> dict[str, Any]:
    return {"id": id_, "map_id": map_id, "map_version": 1, "name": id_, **kw}


def make_world(scenes: list[dict] | None = None, *, extra_defs: list[dict] | None = None,
               maps: list[dict] | None = None, quests: list[dict] | None = None,
               global_events: dict | None = None, texts: dict | None = None, transitions: list[dict] | None = None,
               party: dict | None = None, tags: list[str] | None = None) -> CampaignVersion:
    d = copy.deepcopy(base_defs())
    for x in extra_defs or []:
        d[x["id"]] = x
    ms = maps or [map_def()]
    sc = scenes or [scene()]
    camp = {"id": "camp.world", "name": "World", "scenes": sc, "start_scene": sc[0]["id"],
            "party": {"min_heroes": 1, "max_heroes": 4, **(party or {})}, "transitions": transitions or [],
            "quests": quests or [], "texts": texts or {}, "tags": tags or []}
    if global_events is not None:
        camp["global_events"] = global_events
    return CampaignVersion.model_validate({
        "campaign_id": "camp.world", "version": 1, "campaign": camp, "maps": {f"{m['id']}@1": m for m in ms},
        "defs": d, "ruleset": "candidate-1", "ruleset_version": 1, "seed": 1, "content_hash": "x"})


def world_ctx(version: CampaignVersion, rng: RngSource | None = None, actor: Actor = SYSTEM,
              ruleset: Ruleset = BUILTIN) -> EngineContext:
    return build_context(version, actor, rng=rng or ScriptedRng(), ruleset=ruleset, installers=[install_all])


def start(version: CampaignVersion, heroes: list[dict] | None = None, *, mode="no_gm", dice_mode="digital",
          seed=7, rng: RngSource | None = None, ruleset: Ruleset = BUILTIN):
    ctx = world_ctx(version, rng, SYSTEM, ruleset)
    pt = new_playthrough(ctx, "pt-w", mode, seed=seed)
    out = apply(pt, {"type": "start", "heroes": heroes or [hero("ann")], "dice_mode": dice_mode}, ctx)
    assert out.ok, out.rejection
    return out.state, ctx, out


def act(pt: Playthrough, ctx: EngineContext, actor: Actor, cmd: dict[str, Any]):
    return apply(pt, cmd, ctx.as_actor(actor))


def must(pt: Playthrough, ctx: EngineContext, cmd: dict[str, Any], actor: Actor | None = None):
    out = apply(pt, cmd, ctx if actor is None else ctx.as_actor(actor))
    assert out.ok, (cmd, out.rejection)
    return out.state, out


def refuse(pt: Playthrough, ctx: EngineContext, cmd: dict[str, Any], code: str | None = None,
           actor: Actor | None = None):
    out = apply(pt, cmd, ctx if actor is None else ctx.as_actor(actor))
    assert not out.ok, f"expected rejection for {cmd}"
    assert out.state is pt
    if code is not None:
        assert out.rejection.code == code, out.rejection
    return out


def kinds(out) -> list[str]:
    return [e.kind for e in out.logs]


def wilson(hits: int, n: int, z: float = 3.29) -> tuple[float, float]:
    """Wilson score interval (default z=3.29 ~ 99.9%)."""
    if n == 0:
        return 0.0, 1.0
    p = hits / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / den
    return centre - half, centre + half


def gather(pt: Playthrough, ctx: EngineContext, transition: str, heroes: list[str] | None = None) -> Playthrough:
    """Test setup: put the living heroes on free cells next to the exit point of ``transition`` (§1.2 needs the
    whole group there). Mutates a copy of the state only (fixture), never through a game command."""
    from app.game import grid
    from app.game.engine import Tx, _point_cell
    from app.game.state import Pos
    pt = pt.model_copy(deep=True)
    t = next(x for x in ctx.version.campaign.transitions if x.id == transition)
    point = t.from_point if t.from_scene == pt.scene else t.to_point
    tx = Tx(pt, ctx)
    c = _point_cell(tx.map(), point)
    ids = [h for h in (heroes or pt.heroes) if pt.characters[h].alive]
    for h in ids:
        ch = pt.characters[h]
        if ch.pos.cell() is not None and tx.distance(ch.pos.cell(), c) <= 1:
            continue
        sp = tx.space(h)
        spot = next(s for s in grid.free_cells_near(sp, c, 9) if tx.distance(s, c) <= 1)
        ch.pos = Pos(scene=pt.scene, x=spot[0], y=spot[1])
    return pt
