"""Mask cleanup, contour extraction, polygon simplification (ProjectDocument §9).

OpenCV is the natural choice for this module, but we keep its import lazy so
that the pure-NumPy parts (polygon simplification, area filtering) can be
unit-tested in environments without OpenCV.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

Point = tuple[float, float]
Polygon = list[Point]


@dataclass
class PostprocessConfig:
    min_area_px: int = 800
    polygon_epsilon_ratio: float = 0.01
    morph_kernel_px: int = 3


# ---------------------------------------------------------------------------
# Pure-NumPy helpers (covered by tests)
# ---------------------------------------------------------------------------
def polygon_area(points: Sequence[Point]) -> float:
    """Absolute area of a closed polygon via the shoelace formula."""
    if len(points) < 3:
        return 0.0
    pts = np.asarray(points, dtype=float)
    x = pts[:, 0]
    y = pts[:, 1]
    return float(0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def polygon_perimeter(points: Sequence[Point]) -> float:
    if len(points) < 2:
        return 0.0
    pts = np.asarray(points, dtype=float)
    diff = np.roll(pts, -1, axis=0) - pts
    return float(np.sum(np.hypot(diff[:, 0], diff[:, 1])))


def _perpendicular_distance(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    if np.allclose(a, b):
        return float(np.linalg.norm(p - a))
    num = abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1]))
    den = float(np.linalg.norm(b - a))
    return float(num / den)


def simplify_polygon(points: Sequence[Point], epsilon: float) -> Polygon:
    """Douglas-Peucker simplification.

    ``epsilon`` is in the same units as the input points (pixels). Returns at
    least three points when the input has three or more, otherwise returns the
    input unchanged.
    """
    if len(points) < 3 or epsilon <= 0:
        return [tuple(p) for p in points]

    pts = np.asarray(points, dtype=float)

    def _dp(start: int, end: int) -> list[int]:
        if end <= start + 1:
            return [start, end]
        a, b = pts[start], pts[end]
        max_dist = -1.0
        index = start
        for i in range(start + 1, end):
            d = _perpendicular_distance(pts[i], a, b)
            if d > max_dist:
                max_dist = d
                index = i
        if max_dist > epsilon:
            left = _dp(start, index)
            right = _dp(index, end)
            return left[:-1] + right
        return [start, end]

    keep = _dp(0, len(pts) - 1)
    simplified = [tuple(pts[i]) for i in keep]
    if len(simplified) < 3:
        # Fall back to the original to avoid degenerate output.
        return [tuple(p) for p in points]
    return simplified


def filter_polygon(
    points: Sequence[Point], cfg: PostprocessConfig
) -> Polygon | None:
    """Apply min-area + minimum-vertex rejection. Returns ``None`` if rejected."""
    if len(points) < 3:
        return None
    if polygon_area(points) < cfg.min_area_px:
        return None
    eps = cfg.polygon_epsilon_ratio * polygon_perimeter(points)
    return simplify_polygon(points, eps)


# ---------------------------------------------------------------------------
# OpenCV-backed mask -> contour extraction (lazy import)
# ---------------------------------------------------------------------------
def mask_to_polygon(mask: np.ndarray, cfg: PostprocessConfig) -> Polygon | None:
    """Clean a binary mask and return a single simplified polygon.

    Uses OpenCV; falls back to a pure-NumPy contour scan only if OpenCV is
    missing (kept simple — production runs always have OpenCV).
    """
    try:  # pragma: no cover - exercised only on hosts with cv2 installed
        import cv2  # type: ignore
    except Exception:
        return _mask_to_polygon_numpy(mask, cfg)

    binary = (mask > 0).astype(np.uint8) * 255
    if cfg.morph_kernel_px > 0:
        k = cfg.morph_kernel_px
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    points = [(float(p[0][0]), float(p[0][1])) for p in contour]
    return filter_polygon(points, cfg)


def _mask_to_polygon_numpy(mask: np.ndarray, cfg: PostprocessConfig) -> Polygon | None:
    """Very small fallback: bounding rectangle of non-zero pixels."""
    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        return None
    poly = [
        (float(xs.min()), float(ys.min())),
        (float(xs.max()), float(ys.min())),
        (float(xs.max()), float(ys.max())),
        (float(xs.min()), float(ys.max())),
    ]
    return filter_polygon(poly, cfg)
