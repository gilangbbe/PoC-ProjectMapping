"""Camera/projector calibration (ProjectDocument §10).

The implementation depends only on NumPy so it is unit-testable without OpenCV.
``compute_homography`` provides a minimal least-squares solver for the
camera→projector homography.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import yaml


Point = tuple[float, float]


@dataclass(frozen=True)
class Calibration:
    """In-memory representation of ``calibration.yaml``."""

    calibration_id: str
    camera_size: tuple[int, int]            # (width, height)
    projector_size: tuple[int, int]
    playfield_polygon_projector_px: list[tuple[float, float]]
    H_camera_to_projector: np.ndarray       # 3x3
    H_projector_to_camera: np.ndarray       # 3x3, derived

    @property
    def is_identity_default(self) -> bool:
        return self.calibration_id == "identity_default"


# ---------------------------------------------------------------------------
# Coordinate transforms
# ---------------------------------------------------------------------------
def _apply_homography(H: np.ndarray, point: Point) -> Point:
    x, y = point
    vec = H @ np.array([x, y, 1.0])
    if vec[2] == 0:
        raise ValueError("homography produced a point at infinity")
    return float(vec[0] / vec[2]), float(vec[1] / vec[2])


def camera_pixel_to_projector_pixel(calib: Calibration, point: Point) -> Point:
    return _apply_homography(calib.H_camera_to_projector, point)


def projector_pixel_to_camera_pixel(calib: Calibration, point: Point) -> Point:
    return _apply_homography(calib.H_projector_to_camera, point)


def projector_pixel_to_normalized_playfield(calib: Calibration, point: Point) -> Point:
    """Map a projector-pixel point into [0, 1] x [0, 1] over the playfield bbox."""
    poly = np.asarray(calib.playfield_polygon_projector_px)
    min_xy = poly.min(axis=0)
    max_xy = poly.max(axis=0)
    span = max_xy - min_xy
    if (span <= 0).any():
        raise ValueError("playfield polygon has zero extent")
    nx = (point[0] - min_xy[0]) / span[0]
    ny = (point[1] - min_xy[1]) / span[1]
    return float(nx), float(ny)


def camera_pixel_to_normalized_playfield(calib: Calibration, point: Point) -> Point:
    return projector_pixel_to_normalized_playfield(
        calib, camera_pixel_to_projector_pixel(calib, point)
    )


def normalized_playfield_to_unity_world(
    point: Point,
    world_origin: Point = (0.0, 0.0),
    world_size: Point = (1.0, 1.0),
) -> Point:
    """Map normalized playfield coords (top-left origin, Y down) into Unity 2D
    world coords (Y up). The default rectangle is the unit square."""
    x = world_origin[0] + point[0] * world_size[0]
    y = world_origin[1] + (1.0 - point[1]) * world_size[1]
    return float(x), float(y)


def camera_polygon_to_normalized_playfield(
    calib: Calibration, polygon: Iterable[Point]
) -> list[list[float]]:
    return [list(camera_pixel_to_normalized_playfield(calib, p)) for p in polygon]


# ---------------------------------------------------------------------------
# Homography solving
# ---------------------------------------------------------------------------
def compute_homography(src: Sequence[Point], dst: Sequence[Point]) -> np.ndarray:
    """Direct linear transform (DLT) solver for a 3x3 homography.

    ``src`` is camera pixels, ``dst`` is projector pixels. At least 4 point
    correspondences are required.
    """
    if len(src) != len(dst) or len(src) < 4:
        raise ValueError("need at least 4 matched point pairs")
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([-x, -y, -1, 0, 0, 0, x * u, y * u, u])
        A.append([0, 0, 0, -x, -y, -1, x * v, y * v, v])
    _, _, vh = np.linalg.svd(np.asarray(A, dtype=float))
    H = vh[-1].reshape(3, 3)
    return H / H[2, 2]


def reprojection_errors(
    H: np.ndarray, src: Sequence[Point], dst: Sequence[Point]
) -> list[float]:
    errors: list[float] = []
    for s, d in zip(src, dst):
        proj = _apply_homography(H, s)
        errors.append(float(np.hypot(proj[0] - d[0], proj[1] - d[1])))
    return errors


# ---------------------------------------------------------------------------
# YAML persistence
# ---------------------------------------------------------------------------
def load(path: str | Path) -> Calibration:
    data = yaml.safe_load(Path(path).read_text())
    H = np.asarray(data["homography"]["camera_to_projector"], dtype=float)
    if H.shape != (3, 3):
        raise ValueError(f"homography must be 3x3, got {H.shape}")
    H_inv = np.linalg.inv(H)
    poly = [tuple(map(float, p)) for p in data["playfield"]["polygon_projector_px"]]
    return Calibration(
        calibration_id=str(data.get("calibration_id", "unknown")),
        camera_size=(int(data["camera"]["width"]), int(data["camera"]["height"])),
        projector_size=(int(data["projector"]["width"]), int(data["projector"]["height"])),
        playfield_polygon_projector_px=poly,
        H_camera_to_projector=H,
        H_projector_to_camera=H_inv,
    )


def save(
    path: str | Path,
    *,
    calibration_id: str,
    camera_size: tuple[int, int],
    projector_size: tuple[int, int],
    playfield_polygon_projector_px: Sequence[Point],
    H_camera_to_projector: np.ndarray,
    quality: dict | None = None,
) -> None:
    payload = {
        "version": 1,
        "calibration_id": calibration_id,
        "camera": {"width": camera_size[0], "height": camera_size[1],
                   "lens_distortion_enabled": False,
                   "camera_matrix": None, "distortion_coefficients": None},
        "projector": {"width": projector_size[0], "height": projector_size[1]},
        "playfield": {
            "units": "normalized",
            "origin": "top_left",
            "polygon_projector_px": [list(map(float, p))
                                     for p in playfield_polygon_projector_px],
        },
        "homography": {
            "camera_to_projector": H_camera_to_projector.tolist(),
        },
        "quality": quality or {},
    }
    Path(path).write_text(yaml.safe_dump(payload, sort_keys=False))
