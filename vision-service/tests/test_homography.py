"""Tests for calibration / coordinate transforms."""
from __future__ import annotations

import numpy as np
import pytest

from vision_service.calibration import (
    Calibration,
    camera_pixel_to_normalized_playfield,
    camera_pixel_to_projector_pixel,
    compute_homography,
    normalized_playfield_to_unity_world,
    projector_pixel_to_camera_pixel,
    reprojection_errors,
)


def _identity_calib() -> Calibration:
    H = np.eye(3)
    return Calibration(
        calibration_id="test",
        camera_size=(1280, 720),
        projector_size=(1920, 1080),
        playfield_polygon_projector_px=[(0, 0), (1920, 0), (1920, 1080), (0, 1080)],
        H_camera_to_projector=H,
        H_projector_to_camera=np.linalg.inv(H),
    )


def test_identity_homography_round_trip():
    c = _identity_calib()
    pt = (640.0, 360.0)
    assert camera_pixel_to_projector_pixel(c, pt) == pytest.approx(pt)
    assert projector_pixel_to_camera_pixel(c, pt) == pytest.approx(pt)


def test_normalized_playfield_corners():
    c = _identity_calib()
    assert camera_pixel_to_normalized_playfield(c, (0, 0)) == pytest.approx((0.0, 0.0))
    assert camera_pixel_to_normalized_playfield(c, (1920, 1080)) == pytest.approx((1.0, 1.0))
    assert camera_pixel_to_normalized_playfield(c, (960, 540)) == pytest.approx((0.5, 0.5))


def test_normalized_to_unity_flips_y():
    # top-left in playfield should map to top of Unity rectangle (y == size_y)
    out = normalized_playfield_to_unity_world((0.0, 0.0), world_size=(10.0, 5.0))
    assert out == pytest.approx((0.0, 5.0))
    out = normalized_playfield_to_unity_world((1.0, 1.0), world_size=(10.0, 5.0))
    assert out == pytest.approx((10.0, 0.0))


def test_compute_homography_recovers_known_transform():
    src = [(0, 0), (100, 0), (100, 100), (0, 100)]
    # A non-identity affine: scale + translate
    dst = [(10, 20), (210, 20), (210, 220), (10, 220)]
    H = compute_homography(src, dst)
    errs = reprojection_errors(H, src, dst)
    assert max(errs) < 1e-6


def test_compute_homography_requires_four_points():
    with pytest.raises(ValueError):
        compute_homography([(0, 0)], [(0, 0)])
