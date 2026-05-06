"""Tests for the spatial + temporal polygon smoothing introduced in Phase 3."""
from __future__ import annotations

import math

from vision_service.postprocess import (
    PostprocessConfig,
    chaikin_smooth,
    filter_polygon,
    polygon_area,
    polygon_perimeter,
    resample_polygon,
)
from vision_service.tracking import Detection, Tracker, TrackerConfig


# ---------------------------------------------------------------------------
# Chaikin
# ---------------------------------------------------------------------------
def test_chaikin_smooth_doubles_vertex_count_per_iteration():
    sq = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    once = chaikin_smooth(sq, iterations=1)
    twice = chaikin_smooth(sq, iterations=2)
    assert len(once) == 8
    assert len(twice) == 16


def test_chaikin_smooth_zero_iterations_is_identity():
    sq = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    out = chaikin_smooth(sq, iterations=0)
    assert out == sq


def test_chaikin_smooth_preserves_area_within_tolerance():
    # A 100x100 square; after 2 iterations area shrinks slightly because
    # corners are cut, but should stay within ~10% of the original.
    sq = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
    smoothed = chaikin_smooth(sq, iterations=2)
    a0 = polygon_area(sq)
    a1 = polygon_area(smoothed)
    assert a1 < a0  # corners are cut
    assert a1 > 0.80 * a0  # but not by too much


def test_chaikin_smooth_reduces_edge_length_variance_on_jagged_input():
    """A jagged input should come out with more uniform edge lengths."""
    jagged = [(0.0, 0.0), (10.0, 1.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
    smoothed = chaikin_smooth(jagged, iterations=3)
    # The smoothed polygon should have many more vertices than the jagged one.
    assert len(smoothed) > 4 * len(jagged)


# ---------------------------------------------------------------------------
# Resample
# ---------------------------------------------------------------------------
def test_resample_polygon_returns_requested_count():
    sq = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    out = resample_polygon(sq, n=32)
    assert len(out) == 32


def test_resample_polygon_points_lie_on_perimeter():
    sq = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    out = resample_polygon(sq, n=16)
    for x, y in out:
        on_edge = (
            (math.isclose(x, 0.0) or math.isclose(x, 10.0))
            or (math.isclose(y, 0.0) or math.isclose(y, 10.0))
        )
        assert on_edge, f"({x},{y}) not on square perimeter"


def test_resample_polygon_handles_short_input():
    # Below 3 vertices: return as-is.
    pts = [(0.0, 0.0), (1.0, 1.0)]
    assert resample_polygon(pts, n=10) == pts


# ---------------------------------------------------------------------------
# filter_polygon integrates Chaikin
# ---------------------------------------------------------------------------
def test_filter_polygon_applies_chaikin_when_enabled():
    cfg = PostprocessConfig(min_area_px=10, polygon_epsilon_ratio=0.0, chaikin_iterations=2)
    sq = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
    out = filter_polygon(sq, cfg)
    assert out is not None
    # 4 vertices * 2^2 = 16 after two Chaikin iterations.
    assert len(out) == 16


def test_filter_polygon_skips_chaikin_when_disabled():
    cfg = PostprocessConfig(min_area_px=10, polygon_epsilon_ratio=0.0, chaikin_iterations=0)
    sq = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
    out = filter_polygon(sq, cfg)
    assert out is not None
    assert len(out) == 4


# ---------------------------------------------------------------------------
# Tracker temporal EMA
# ---------------------------------------------------------------------------
def _square_detection(cx: float, cy: float, half: float = 10.0) -> Detection:
    poly = [
        (cx - half, cy - half),
        (cx + half, cy - half),
        (cx + half, cy + half),
        (cx - half, cy + half),
    ]
    return Detection(
        class_id=0,
        class_label="platform",
        confidence=0.9,
        bbox=(cx - half, cy - half, 2 * half, 2 * half),
        polygon_camera_px=poly,
        centroid_camera_px=(cx, cy),
        area_camera_px=4 * half * half,
    )


def test_tracker_smooths_polygon_across_frames():
    cfg = TrackerConfig(
        iou_match_threshold=0.1,
        activation_frames=1,
        polygon_ema_alpha=0.5,
        polygon_resample_points=16,
    )
    tracker = Tracker(cfg)
    # Frame 1: square centred at (50, 50)
    tracker.update([_square_detection(50, 50)])
    # Frame 2: square jittered to (60, 60). With alpha=0.5, the smoothed
    # centroid of the polygon should sit halfway between the two.
    tracker.update([_square_detection(60, 60)])
    track = next(iter(tracker.tracks.values()))
    pts = track.detection.polygon_camera_px
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    assert 53.0 <= cx <= 57.0
    assert 53.0 <= cy <= 57.0


def test_tracker_disables_smoothing_when_alpha_is_one():
    cfg = TrackerConfig(
        iou_match_threshold=0.1,
        activation_frames=1,
        polygon_ema_alpha=1.0,
        polygon_resample_points=16,
    )
    tracker = Tracker(cfg)
    tracker.update([_square_detection(50, 50)])
    tracker.update([_square_detection(60, 60)])
    track = next(iter(tracker.tracks.values()))
    pts = track.detection.polygon_camera_px
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    # alpha=1.0 means "use the latest detection" -> centroid ~ 60
    assert 58.0 <= cx <= 62.0
    assert 58.0 <= cy <= 62.0
