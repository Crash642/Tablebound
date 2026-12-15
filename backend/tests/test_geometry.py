import json
import math
from pathlib import Path

import pytest

from app.domain.geometry import QuadError, apply, homography, invert, projection_matrix, validate_quad

FIXTURE = json.loads(
    (Path(__file__).resolve().parents[2] / "shared" / "fixtures" / "geometry_cases.json").read_text(encoding="utf-8")
)


def pts(seq):
    return [(p["x"], p["y"]) for p in seq]


@pytest.mark.parametrize("case", FIXTURE["projection_valid"], ids=lambda c: c["name"])
def test_projection_valid(case):
    H = projection_matrix(case["table_w_mm"], case["table_h_mm"], case["output_w_px"], case["output_h_px"],
                          pts(case["corners_px"]))
    Hi = invert(H)
    for p in case["points"]:
        t = (p["table"]["x"], p["table"]["y"])
        u, v = apply(H, t)
        assert u == pytest.approx(p["px"]["x"], abs=1e-6)
        assert v == pytest.approx(p["px"]["y"], abs=1e-6)
        bx, by = apply(Hi, (u, v))
        assert math.hypot(bx - t[0], by - t[1]) < 1e-6


@pytest.mark.parametrize("case", FIXTURE["projection_invalid"], ids=lambda c: c["name"])
def test_projection_invalid(case):
    with pytest.raises(QuadError) as exc:
        projection_matrix(900, 500, 1920, 1080, pts(case["corners_px"]))
    assert exc.value.code == case["error"]


def test_non_finite_rejected():
    with pytest.raises(QuadError) as exc:
        validate_quad([(0, 0), (float("nan"), 0), (1920, 1080), (0, 1080)], 1920, 1080)
    assert exc.value.code == "non_finite"


def test_singular_homography_returns_none():
    assert homography([(0, 0)] * 4, [(0, 0), (1, 0), (1, 1), (0, 1)]) is None


def test_true_scale_five_inch_cells():
    """AC-04 math part: 5 cells × 25.4 mm span 127 mm in table space → px given by the profile."""
    H = projection_matrix(900, 500, 1920, 1080, [(0, 0), (1920, 0), (1920, 1080), (0, 1080)])
    x0, _ = apply(H, (100, 100))
    x1, _ = apply(H, (100 + 5 * 25.4, 100))
    assert x1 - x0 == pytest.approx(127 * 1920 / 900)
