"""The one server visibility policy (audit F05): what a player may know is on the map of the current scene.

Every player-facing surface uses these functions — the role views (``app.game.views``: objects, enemies, NPCs,
exits, the pending check's subject, the combat order) AND the offered actions (``engine.hero_actions``,
``engine.interaction_options``, the approach/toward destinations, the planning space of ``legal_moves``) AND the
command checks (``interact``/``take_item`` refuse an object the hero cannot see with the same ``unknown_object`` as
a missing one; attacks/abilities/talk refuse an unseen character with ``unknown_target``). The GM view sees
everything by design and does not call them.

* a cell is known when the scene has no grid, or the fog mask marks it explored;
* an object is visible when it is in the current scene, not author-hidden, not removed and on a known cell
  (an object without a cell — a no-grid scene — is visible unless hidden/removed);
* a hero is always visible; another character is visible when it is in the current scene, not hidden and on a
  known cell.

Bumping into an unseen blocker, walking onto a hidden trap and being ambushed stay engine mechanics: they work on
the full state and reveal what they hit (``engine._reveal_blocker``, ``_fire_trap``, ``explore_around``).
"""

from __future__ import annotations

from app.game.state import Character, ObjectState, Playthrough


def cell_explored(pt: Playthrough, scene: str | None, x: int | None, y: int | None) -> bool:
    """A position without a cell (no-grid scene) is always known; an unknown scene state is not."""
    if scene is None or x is None or y is None:
        return True
    ss = pt.scenes.get(scene)
    if ss is None:
        return False
    if not ss.explored:
        return True        # no-grid scene
    if y < 0 or y >= len(ss.explored) or x < 0 or x >= len(ss.explored[y]):
        return False
    return ss.explored[y][x] == "1"


def object_secret(pt: Playthrough, obj: ObjectState) -> bool:
    """An object of the CURRENT scene the players do not know about (hidden, removed or under the fog)."""
    if obj.hidden or obj.removed:
        return True
    return obj.x is not None and obj.y is not None and not cell_explored(pt, pt.scene, obj.x, obj.y)


def object_visible(pt: Playthrough, obj: ObjectState) -> bool:
    return not object_secret(pt, obj)


def character_secret(pt: Playthrough, ch: Character) -> bool:
    """A non-hero the players do not know about where it stands (hidden or on an unexplored cell of its scene)."""
    if ch.side == "hero":
        return False
    if ch.hidden:
        return True
    c = ch.pos.cell()
    return c is not None and not cell_explored(pt, ch.pos.scene, c[0], c[1])


def character_visible(pt: Playthrough, ch: Character) -> bool:
    """On the current scene's map for a player: heroes always, others when not secret."""
    return ch.pos.scene == pt.scene and not character_secret(pt, ch)
