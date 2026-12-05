"""The Section 7 transform as one affine map, not only a function of one point.

`printing.calibration.matrix` exists so a backend can apply the transform to everything
it emits after layout rather than to one point at a time (`CS-113`). It therefore has to
be the same map `apply_transform` evaluates, which is what these tests check: the cases
below are each field on its own, the origin only a rotation uses, and all of them at once.
"""

from __future__ import annotations

import pytest

from printing import calibration

TRANSFORMS = [
    {},
    {"offset": {"x": 2.5, "y": -3.0}},
    {"scale": {"x": 1.02, "y": 0.98}},
    {"scale": {"uniform": 0.995}},
    {"rotation": {"angle": 90.0}},
    {"rotation": {"angle": -1.5, "origin": {"x": 100.0, "y": 50.0}}},
    {
        "offset": {"x": -1.0, "y": 4.0},
        "scale": {"uniform": 1.01},
        "rotation": {"angle": 2.5, "origin": {"x": 12.0, "y": 7.5}},
    },
]
POINTS = [(0.0, 0.0), (10.0, 5.0), (-3.5, 12.25), (100.0, 50.0)]


@pytest.mark.parametrize("transform", TRANSFORMS)
def test_the_map_reaches_every_point_the_transform_does(transform: dict) -> None:
    a, b, c, d, e, f = calibration.matrix(transform)

    for x, y in POINTS:
        mapped = (a * x + c * y + e, b * x + d * y + f)
        assert mapped == pytest.approx(calibration.apply_transform((x, y), transform))


def test_no_transform_is_the_identity_map() -> None:
    assert calibration.matrix() == (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
