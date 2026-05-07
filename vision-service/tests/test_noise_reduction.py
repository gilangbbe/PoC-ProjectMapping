"""Tests for the temporal mask voting in BackgroundSubtractionDetector and
the stability gate in the tracker (Phase 4 noise-reduction work)."""
from __future__ import annotations

import numpy as np
import pytest

from vision_service.inference import (
    BackgroundSubtractionConfig,
    BackgroundSubtractionDetector,
)
from vision_service.tracking import Detection, Tracker, TrackerConfig


def _flat_bg(h: int = 120, w: int = 160) -> np.ndarray:
    return np.full((h, w, 3), 80, dtype=np.uint8)


def _with_rect(img: np.ndarray, x0: int, y0: int, x1: int, y1: int, value: int = 220) -> np.ndarray:
    out = img.copy()
    out[y0:y1, x0:x1] = value
    return out


def test_temporal_voting_suppresses_single_frame_flicker():
    """A foreground blob present in only 1 of the last 5 frames should NOT
    survive a 3-of-5 vote — i.e. the detector emits nothing for it."""
    bg = _flat_bg()
    cfg = BackgroundSubtractionConfig(
        fg_threshold=20,
        morph_kernel_px=0,
        blur_kernel_px=0,
        temporal_window=5,
        temporal_min_votes=3,
        min_area_ratio=0.001,
    )
    det = BackgroundSubtractionDetector(bg, cfg)
    # Four clean frames (no foreground) followed by one frame with a big rect.
    for _ in range(4):
        det.detect(bg)
    flicker = _with_rect(bg, 30, 30, 90, 90)
    out = det.detect(flicker)
    assert out == [], "single-frame flicker must be voted out"


def test_temporal_voting_keeps_persistent_object():
    """A blob present in all 5 recent frames passes the 3-of-5 vote."""
    bg = _flat_bg()
    cfg = BackgroundSubtractionConfig(
        fg_threshold=20,
        morph_kernel_px=0,
        blur_kernel_px=0,
        temporal_window=5,
        temporal_min_votes=3,
        min_area_ratio=0.001,
    )
    det = BackgroundSubtractionDetector(bg, cfg)
    persistent = _with_rect(bg, 30, 30, 90, 90)
    out = []
    for _ in range(5):
        out = det.detect(persistent)
    assert len(out) == 1
    assert out[0].class_label == "platform"


def test_temporal_voting_disabled_when_window_one():
    bg = _flat_bg()
    cfg = BackgroundSubtractionConfig(
        fg_threshold=20,
        morph_kernel_px=0,
        blur_kernel_px=0,
        temporal_window=1,
        temporal_min_votes=1,
        min_area_ratio=0.001,
    )
    det = BackgroundSubtractionDetector(bg, cfg)
    rect = _with_rect(bg, 30, 30, 90, 90)
    out = det.detect(rect)
    assert len(out) == 1, "single-frame detection must work when voting is off"


# ---------------------------------------------------------------------------
# Stability gate in the tracker
# ---------------------------------------------------------------------------
def _square_detection(cx: float, cy: float, side: float = 20.0) -> Detection:
    half = side / 2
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
        polygon_camera_px=poly,
        bbox=(cx - half, cy - half, side, side),
        centroid_camera_px=(cx, cy),
        area_camera_px=side * side,
    )


def test_stability_gate_dampens_alpha_when_object_is_stationary():
    """When successive detections look identical (small centroid jump,
    similar area), the EMA alpha should be scaled down so the smoothed
    polygon barely moves — that is what the operator perceives as a
    "stable shape"."""
    cfg = TrackerConfig(
        activation_frames=1,
        polygon_ema_alpha=0.5,
        polygon_resample_points=8,
        stability_centroid_px=10.0,
        stability_area_ratio=0.20,
        stability_quiet_alpha_scale=0.0,  # extreme: freeze when stationary
    )
    tracker = Tracker(cfg)
    # Frame 1: establishes the track.
    tracker.update([_square_detection(50, 50)])
    track = next(iter(tracker.tracks.values()))
    initial_poly = list(track.detection.polygon_camera_px)
    # Frame 2: a tiny noisy nudge that satisfies the stability gate.
    tracker.update([_square_detection(51, 50, side=20.5)])
    quiet_poly = next(iter(tracker.tracks.values())).detection.polygon_camera_px
    # With quiet_alpha_scale=0 the polygon must NOT move.
    for (a, b) in zip(initial_poly, quiet_poly):
        assert pytest.approx(a[0], abs=1e-6) == b[0]
        assert pytest.approx(a[1], abs=1e-6) == b[1]


def test_stability_gate_passes_through_when_object_moves():
    """A real motion (centroid jump > stability_centroid_px) must NOT
    trigger the dampener — the smoothed polygon should track."""
    cfg = TrackerConfig(
        iou_match_threshold=0.0,  # any overlap is enough; we want match
        activation_frames=1,
        polygon_ema_alpha=1.0,  # no smoothing => raw detection wins
        polygon_resample_points=8,
        stability_centroid_px=5.0,
        stability_area_ratio=0.10,
        stability_quiet_alpha_scale=0.0,
    )
    tracker = Tracker(cfg)
    tracker.update([_square_detection(50, 50)])
    tracker.update([_square_detection(56, 50)])  # 6 px jump > gate
    track = next(iter(tracker.tracks.values()))
    poly = track.detection.polygon_camera_px
    # Centroid of the smoothed poly should track to ~56, not stay at 50.
    cx = sum(p[0] for p in poly) / len(poly)
    assert cx > 54.0
