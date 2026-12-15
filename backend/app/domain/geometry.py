"""Projection geometry — server-side mirror of frontend/src/calibration/geometry.ts.

Used to validate projection profiles before they are persisted (a bad quad must
never overwrite a working profile). Both implementations are checked against
shared/fixtures/geometry_cases.json.

Units: table space in mm (origin = top-left of measured rectangle),
projector space in output device pixels. Corners are ordered TL, TR, BR, BL.
"""

from __future__ import annotations

import math
from typing import Sequence

Point = tuple[float, float]
Mat3 = tuple[float, float, float, float, float, float, float, float, float]


class QuadError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def det(m: Mat3) -> float:
    a, b, c, d, e, f, g, h, i = m
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)


def invert(m: Mat3) -> Mat3 | None:
    a, b, c, d, e, f, g, h, i = m
    D = det(m)
    if not math.isfinite(D) or abs(D) < 1e-12:
        return None
    inv = (
        e * i - f * h, c * h - b * i, b * f - c * e,
        f * g - d * i, a * i - c * g, c * d - a * f,
        d * h - e * g, b * g - a * h, a * e - b * d,
    )
    out = tuple(v / D for v in inv)
    return out if all(math.isfinite(v) for v in out) else None  # type: ignore[return-value]


def apply(m: Mat3, p: Point) -> Point:
    x, y = p
    w = m[6] * x + m[7] * y + m[8]
    return ((m[0] * x + m[1] * y + m[2]) / w, (m[3] * x + m[4] * y + m[5]) / w)


def homography(src: Sequence[Point], dst: Sequence[Point]) -> Mat3 | None:
    if len(src) != 4 or len(dst) != 4:
        return None
    A: list[list[float]] = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    n = 8
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[piv][col]) < 1e-12:
            return None
        A[col], A[piv] = A[piv], A[col]
        for r in range(n):
            if r == col:
                continue
            f = A[r][col] / A[col][col]
            for c in range(col, n + 1):
                A[r][c] -= f * A[col][c]
    h = [A[i][n] / A[i][i] for i in range(n)] + [1.0]
    return tuple(h) if all(math.isfinite(v) for v in h) else None  # type: ignore[return-value]


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _segments_intersect(p1: Point, p2: Point, p3: Point, p4: Point) -> bool:
    d1, d2 = _cross(p3, p4, p1), _cross(p3, p4, p2)
    d3, d4 = _cross(p1, p2, p3), _cross(p1, p2, p4)
    return d1 * d2 < 0 and d3 * d4 < 0


def _sign(v: float) -> int:
    return (v > 0) - (v < 0)


def validate_quad(q: Sequence[Point], w: float, h: float, min_area: float = 100) -> None:
    """Raise QuadError with the same codes as the TS validateQuad()."""
    if len(q) != 4:
        raise QuadError("not_four_points")
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in q):
        raise QuadError("non_finite")
    mx, my = w * 2, h * 2
    if not all(-mx <= x <= w + mx and -my <= y <= h + my for x, y in q):
        raise QuadError("out_of_range")
    # Self-intersection first: a symmetric "bow tie" has zero signed area.
    if _segments_intersect(q[0], q[1], q[2], q[3]) or _segments_intersect(q[1], q[2], q[3], q[0]):
        raise QuadError("self_intersecting")
    area2 = sum(q[i][0] * q[(i + 1) % 4][1] - q[(i + 1) % 4][0] * q[i][1] for i in range(4))
    if abs(area2 / 2) < min_area:
        raise QuadError("degenerate")
    signs = [_sign(_cross(q[i], q[(i + 1) % 4], q[(i + 2) % 4])) for i in range(4)]
    if 0 in signs or len(set(signs)) != 1:
        raise QuadError("not_convex")
    if signs[0] < 0:
        raise QuadError("wrong_order")


def table_corners(w_mm: float, h_mm: float) -> list[Point]:
    return [(0, 0), (w_mm, 0), (w_mm, h_mm), (0, h_mm)]


def projection_matrix(table_w_mm: float, table_h_mm: float, output_w_px: float, output_h_px: float,
                      corners_px: Sequence[Point]) -> Mat3:
    """Validated table(mm) → projector(px) homography. Raises QuadError."""
    if not (table_w_mm > 0 and table_h_mm > 0 and output_w_px > 0 and output_h_px > 0):
        raise QuadError("out_of_range")
    validate_quad(corners_px, output_w_px, output_h_px)
    H = homography(table_corners(table_w_mm, table_h_mm), corners_px)
    if H is None or invert(H) is None:
        raise QuadError("singular")
    return H
