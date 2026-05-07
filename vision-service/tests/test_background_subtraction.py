"""Tests for the BackgroundSubtractionDetector default backend."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from vision_service.inference import (
    BackgroundSubtractionConfig,
    BackgroundSubtractionDetector,
    InferenceConfig,
    PLATFORM_LABEL,
    build_detector,
    load_reference_image,
)


def _empty_background(h: int = 120, w: int = 160) -> np.ndarray:
    """A flat mid-grey background plate."""
    img = np.full((h, w, 3), 80, dtype=np.uint8)
    return img


def _add_rectangle(img: np.ndarray, x0: int, y0: int, x1: int, y1: int, value: int = 220) -> np.ndarray:
    out = img.copy()
    out[y0:y1, x0:x1] = value
    return out


def test_no_difference_yields_no_detections():
    bg = _empty_background()
    det = BackgroundSubtractionDetector(
        bg, BackgroundSubtractionConfig(fg_threshold=20, morph_kernel_px=0, blur_kernel_px=0)
    )
    assert det.detect(bg) == []


def test_single_foreground_rectangle_is_detected():
    bg = _empty_background()
    live = _add_rectangle(bg, 40, 30, 100, 90)  # 60x60 = 3600 px
    det = BackgroundSubtractionDetector(
        bg,
        BackgroundSubtractionConfig(
            fg_threshold=20, morph_kernel_px=0, blur_kernel_px=0, min_area_ratio=0.01,
            temporal_window=1, temporal_min_votes=1,
        ),
    )
    detections = det.detect(live)
    assert len(detections) == 1
    d = detections[0]
    assert d.class_label == PLATFORM_LABEL
    assert d.class_id == 0
    # bbox in (x, y, w, h)
    x, y, w, h = d.bbox
    assert 35 <= x <= 45
    assert 25 <= y <= 35
    assert 50 <= w <= 70
    assert 50 <= h <= 70
    assert d.area_camera_px > 1500


def test_two_separate_objects_yield_two_detections():
    bg = _empty_background()
    live = _add_rectangle(bg, 10, 10, 50, 50)
    live = _add_rectangle(live, 100, 70, 150, 110)
    det = BackgroundSubtractionDetector(
        bg,
        BackgroundSubtractionConfig(
            fg_threshold=20, morph_kernel_px=0, blur_kernel_px=0, min_area_ratio=0.005,
            temporal_window=1, temporal_min_votes=1,
        ),
    )
    detections = det.detect(live)
    assert len(detections) == 2


def test_below_threshold_difference_is_ignored():
    bg = _empty_background()
    # Only a tiny brightness bump — below fg_threshold
    live = _add_rectangle(bg, 40, 30, 100, 90, value=85)
    det = BackgroundSubtractionDetector(
        bg, BackgroundSubtractionConfig(fg_threshold=20, morph_kernel_px=0, blur_kernel_px=0)
    )
    assert det.detect(live) == []


def test_resolution_mismatch_returns_empty(caplog):
    bg = _empty_background(120, 160)
    other = _empty_background(60, 80)
    det = BackgroundSubtractionDetector(
        bg, BackgroundSubtractionConfig(fg_threshold=20, morph_kernel_px=0, blur_kernel_px=0)
    )
    assert det.detect(other) == []


def test_load_reference_image_from_npy(tmp_path: Path):
    arr = _empty_background()
    p = tmp_path / "ref.npy"
    np.save(p, arr)
    loaded = load_reference_image(p)
    assert loaded.shape == arr.shape
    assert loaded.dtype == np.uint8


def test_build_detector_falls_back_when_reference_missing(caplog):
    cfg = InferenceConfig(
        enabled=True,
        backend="background_subtraction",
        background_subtraction=BackgroundSubtractionConfig(reference_path="/nonexistent/path.png"),
    )
    detector = build_detector(cfg, frame_size=(160, 120))
    assert detector.name == "mock"


def test_build_detector_uses_background_subtraction_when_reference_exists(tmp_path: Path):
    arr = _empty_background()
    p = tmp_path / "ref.npy"
    np.save(p, arr)
    cfg = InferenceConfig(
        enabled=True,
        backend="background_subtraction",
        background_subtraction=BackgroundSubtractionConfig(
            reference_path=str(p),
            fg_threshold=20,
            morph_kernel_px=0,
            blur_kernel_px=0,
        ),
    )
    detector = build_detector(cfg, frame_size=arr.shape[:2][::-1])
    assert detector.name == "background_subtraction"


def test_build_detector_explicit_mock_backend():
    cfg = InferenceConfig(enabled=True, backend="mock")
    detector = build_detector(cfg, frame_size=(160, 120))
    assert detector.name == "mock"
