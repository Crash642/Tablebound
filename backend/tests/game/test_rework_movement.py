"""0.3.0 rework U13: the same hero with the same movement left walks the same number of steps on an open map and in a
narrow corridor. A corridor only offers fewer directions (and a corner may not be cut between two walls); the step
budget itself never depends on the shape of the map."""

from app.game import grid


def _space(rows: list[str]) -> grid.Space:
    return grid.Space(cols=len(rows[0]), rows=len(rows), mask=rows, adjacency="chebyshev")


def test_open_map_reach_is_the_chebyshev_square():
    sp = _space(["." * 11] * 11)
    cells = grid.reachable(sp, (5, 5), 4)
    assert len(cells) == 9 * 9 - 1
    assert max(grid.distance((5, 5), c, "chebyshev") for c in cells) == 4


def test_straight_corridor_reaches_exactly_the_budget():
    rows = ["#" * 11, "." * 11, "#" * 11]
    cells = grid.reachable(_space(rows), (0, 1), 4)
    assert cells == [(1, 1), (2, 1), (3, 1), (4, 1)]


def test_corridor_with_a_turn_counts_route_length_not_a_penalty():
    rows = ["#.#####",
            "#.#####",
            "#.....#",
            "#######"]
    sp = _space(rows)
    # from the top of the vertical arm: down 2, the turn is a diagonal step (one side is free, so no corner cut)
    path = grid.find_path(sp, (1, 0), (3, 2), 4)
    assert path is not None and len(path) == 3
    far = grid.reachable(sp, (1, 0), 4)
    assert (4, 2) in far and (5, 2) not in far   # 4 steps: (1,1) (2,2)… route length, nothing hidden


def test_no_corner_cutting_between_two_walls_only():
    rows = ["..#",
            ".#.",
            "..."]
    sp = _space(rows)
    # (0,0)->(1,1) is a wall; (1,0)->(2,1): orthogonal cells (2,0) wall and (1,1) wall -> cut refused
    assert grid.corner_ok(sp, (1, 0), (2, 1)) is False
    # (0,1)->(1,2): (1,1) wall but (0,2) free -> allowed
    assert grid.corner_ok(sp, (0, 1), (1, 2)) is True
