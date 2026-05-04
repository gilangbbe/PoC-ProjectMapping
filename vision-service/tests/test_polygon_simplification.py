from __future__ import annotations

from vision_service.postprocess import (
    PostprocessConfig,
    filter_polygon,
    polygon_area,
    polygon_perimeter,
    simplify_polygon,
)


def test_polygon_area_unit_square():
    sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
    assert polygon_area(sq) == 1.0


def test_polygon_perimeter_unit_square():
    sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
    assert polygon_perimeter(sq) == 4.0


def test_simplify_polygon_collapses_collinear_points():
    line = [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (0, 1)]
    simplified = simplify_polygon(line, epsilon=0.01)
    # Collinear top-edge vertices should collapse into the two endpoints.
    assert (1, 0) not in [tuple(p) for p in simplified]
    assert (2, 0) not in [tuple(p) for p in simplified]
    assert len(simplified) <= 4


def test_simplify_polygon_keeps_corners_when_epsilon_is_small():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    out = simplify_polygon(sq, epsilon=0.001)
    assert len(out) == 4


def test_filter_polygon_rejects_below_min_area():
    cfg = PostprocessConfig(min_area_px=100, polygon_epsilon_ratio=0.0)
    tiny = [(0, 0), (1, 0), (1, 1), (0, 1)]
    assert filter_polygon(tiny, cfg) is None


def test_filter_polygon_accepts_large_polygon():
    cfg = PostprocessConfig(min_area_px=10, polygon_epsilon_ratio=0.0)
    sq = [(0, 0), (20, 0), (20, 20), (0, 20)]
    out = filter_polygon(sq, cfg)
    assert out is not None
    assert len(out) >= 3
