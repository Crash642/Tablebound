"""Audit F05: one server visibility policy for a hero's data AND the actions offered to it AND its commands.

Before the fix the view's object list honoured the fog (views._obj_visible) while engine.hero_actions dropped only
hidden/removed objects: a hero's own view listed «open» and a «toward» step for a chest nobody had seen, and the
shipped campaigns showed the same for the barn, the bed, the panel, the passages' bodies/niche/patrol/spyhole/door…
Now app.game.visibility decides for every surface; the GM still sees everything.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Iterator

import pytest

from app.game import visibility as vis
from app.game.engine import hero_actions, interaction_options, legal_moves
from app.game.views import gm_view, hero_view, public_view

from .factory import hero, make_version, ok, rejected, start_game

# 10 x 6 hall (factory.MASK); the hero enters at (1,2) and sees 4 cells around it — x=9 stays under the fog
FAR = [
    {"id": "far_chest", "ref": "obj.chest", "cell": {"x": 9, "y": 0}, "contents": ["pot.heal"]},
    {"id": "near_chest", "ref": "obj.chest", "cell": {"x": 2, "y": 2}, "contents": ["key.iron"]},
    {"id": "far_npc_spot", "ref": "en.statue", "cell": {"x": 9, "y": 4}},
]


def _game():
    pt, ctx = start_game(make_version(FAR), [hero("ann")])
    assert not vis.cell_explored(pt, pt.scene, 9, 0), "the far chest must start under the fog"
    return pt, ctx


def _strings(o: Any) -> Iterator[str]:
    if isinstance(o, dict):
        for k, v in o.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)
    elif isinstance(o, str):
        yield o


def test_an_object_under_the_fog_is_absent_from_the_hero_data_and_actions():
    pt, ctx = _game()
    v = hero_view(pt, ctx, "ann")
    assert "far_chest" not in {o["id"] for o in v["objects"]}
    acts = v["actions_by_hero"]["ann"]["objects"]
    assert "far_chest" not in acts                          # no «open», no «toward» step to an unseen chest
    assert "near_chest" in acts                             # what the hero sees is still offered
    assert interaction_options(pt, ctx, "ann", "far_chest") == []
    assert hero_actions(pt, ctx, "ann")["objects"].get("far_chest") is None
    assert "far_chest" not in set(_strings({k: x for k, x in v.items() if k not in ("logs", "chronicle")}))
    assert "s1.far_npc_spot" not in set(_strings(v))        # an unseen enemy neither (the same policy)
    # the GM sees everything by design
    g = gm_view(pt, ctx)
    assert "far_chest" in {o["id"] for o in g["objects"]}
    assert "far_chest" not in {o["id"] for o in public_view(pt, ctx)["objects"]}


def test_a_command_on_an_unseen_object_is_refused_like_a_missing_one():
    pt, ctx = _game()
    # «unknown_object», not «too_far»: the refusal does not confirm that something is there
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "far_chest", "action": "open"}, "unknown_object")
    rejected(pt, ctx, {"type": "take_item", "hero": "ann", "object": "far_chest"}, "unknown_object")
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "nothing_here", "action": "open"}, "unknown_object")
    rejected(pt, ctx, {"type": "attack", "hero": "ann", "target": "s1.far_npc_spot"}, "unknown_target")
    # once seen, the same object is an ordinary far object (too far until the hero walks there)
    pt = pt.model_copy(deep=True)
    ss = pt.scenes[pt.scene]
    ss.explored = [r[:9] + "1" if y == 0 else r for y, r in enumerate(ss.explored)]
    assert vis.object_visible(pt, ss.objects["far_chest"])
    rejected(pt, ctx, {"type": "interact", "hero": "ann", "object": "far_chest", "action": "open"}, "too_far")
    assert "far_chest" in hero_actions(pt, ctx, "ann")["objects"]


def test_an_unseen_blocking_object_does_not_shape_the_legal_moves_and_is_bumped_into():
    """The planning space of a player holds only what it can see: a closed door under the fog is not a refused
    cell (that would show it); walking into it stops the hero in front of it, as a hidden blocker does."""
    pt, ctx = start_game(make_version([{"id": "door", "ref": "obj.door", "cell": {"x": 3, "y": 2}}]), [hero("ann")])
    pt = pt.model_copy(deep=True)
    ss = pt.scenes[pt.scene]
    # the hero has seen only its own surroundings (radius 1)
    ss.explored = ["".join("1" if abs(x - 1) <= 1 and abs(y - 2) <= 1 else "0" for x in range(len(r)))
                   for y, r in enumerate(ss.explored)]
    assert not vis.object_visible(pt, ss.objects["door"])
    assert (3, 2) in set(legal_moves(pt, ctx, "ann"))
    assert "door" not in hero_view(pt, ctx, "ann")["actions_by_hero"]["ann"]["objects"]
    pt, out = ok(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    moved = next(e for e in out.logs if e.kind == "moved")
    assert moved.data["stopped"] == "blocked" and pt.characters["ann"].pos.cell() == (2, 2)
    # now it is seen: offered, and a move onto it is refused for the visible reason
    assert vis.object_visible(pt, pt.scenes[pt.scene].objects["door"])
    assert "door" in hero_actions(pt, ctx, "ann")["objects"]


# ---------------------------------------------------------------------- the shipped campaigns

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _leaks(pt, ctx) -> list[tuple[str, str, str]]:
    """(hero, id, where) for every object/character id of the scene a hero cannot see that its view mentions."""
    sc = pt.scenes.get(pt.scene or "")
    if sc is None:
        return []
    secret = {oid for oid, o in sc.objects.items() if vis.object_secret(pt, o)}
    secret |= {cid for cid, c in pt.characters.items() if c.side != "hero" and not vis.character_visible(pt, c)}
    out = []
    for h in pt.heroes:
        v = hero_view(pt, ctx, h)
        for key, part in v.items():
            if key in ("logs", "chronicle", "names"):      # history and definition names: not map positions
                continue
            if key == "world" and (part or {}).get("dialogue"):
                # a dialogue option's own id is the author's answer key, not a map id (witches: «wheel»)
                part = dict(part, dialogue=dict(part["dialogue"], options=[
                    {k: x for k, x in o.items() if k != "id"} for o in part["dialogue"]["options"]]))
            for s in set(_strings(part)) & secret:
                out.append((h, s, key))
    return out


@pytest.mark.parametrize("cid,companion", [("witches", None), ("shadow_kingdom", None),
                                           ("witches", ["hero_template.healer.field_medic"])])
def test_the_hero_view_never_mentions_what_the_hero_cannot_see_in_the_shipped_campaigns(cid, companion):
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    from tools.llm import playtest

    e = playtest.Explorer(publish_builtin(load_builtin(cid)), "hero_template.warrior.veteran", seed=1,
                          companion=companion)
    d = e.d
    found: list[tuple[str, str, str, str]] = []
    checked = {"n": 0}
    real = d.try_

    def try_(cmd):
        out = real(cmd)
        if out.ok:
            checked["n"] += 1
            if checked["n"] % 3 == 0 or cmd.get("type") in ("travel", "move"):
                found.extend((d.pt.scene or "", *x) for x in _leaks(d.pt, d.ctx))
        return out

    d.try_ = try_                                    # type: ignore[method-assign]
    rep = e.play(1500)
    assert rep.outcome == "victory", (rep.error, rep.steps[-12:])
    assert checked["n"] > 100
    assert not found, sorted(set(found))[:20]
