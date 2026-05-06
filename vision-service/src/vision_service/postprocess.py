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
    # Number of Chaikin corner-cutting iterations applied after simplification.
    # 0 = off; 2 is a good default (smooths visible jaggies without losing
    # shape). Each iteration replaces every vertex with two new ones at 1/4
    # and 3/4 along the adjacent edges, so the vertex count grows ~2x per
    # iteration — keep this low (1-3) for cheap, stable polygons.
    chaikin_iterations: int = 2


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


def chaikin_smooth(points: Sequence[Point], iterations: int = 2) -> Polygon:
    """Chaikin's corner-cutting algorithm for closed polygons.

    Each iteration replaces every edge ``A -> B`` with two new vertices at
    ``0.75*A + 0.25*B`` and ``0.25*A + 0.75*B``. The resulting curve
    converges to a quadratic B-spline. We treat the polygon as closed so
    the contour stays a loop.
    """
    if iterations <= 0 or len(points) < 3:
        return [tuple(p) for p in points]
    pts = np.asarray(points, dtype=float)
    for _ in range(iterations):
        nxt = np.roll(pts, -1, axis=0)
        q = 0.75 * pts + 0.25 * nxt
        r = 0.25 * pts + 0.75 * nxt
        # interleave q and r: [q0, r0, q1, r1, ...]
        out = np.empty((pts.shape[0] * 2, 2), dtype=float)
        out[0::2] = q
        out[1::2] = r
        pts = out
    return [(float(p[0]), float(p[1])) for p in pts]


def resample_polygon(points: Sequence[Point], n: int) -> Polygon:
    """Resample a closed polygon to exactly ``n`` points evenly spaced along
    its perimeter. Used for temporal smoothing where two snapshots of the
    same object may have different vertex counts."""
    if n < 3 or len(points) < 3:
        return [tuple(p) for p in points]
    pts = np.asarray(points, dtype=float)
    closed = np.vstack([pts, pts[:1]])
    seg = np.diff(closed, axis=0)
    seg_len = np.hypot(seg[:, 0], seg[:, 1])
    total = float(seg_len.sum())
    if total <= 0:
        return [tuple(p) for p in points]
    cum = np.concatenate([[0.0], np.cumsum(seg_len)])
    targets = np.linspace(0.0, total, n, endpoint=False)
    out: list[Point] = []
    j = 0
    for t in targets:
        while j < len(seg_len) and cum[j + 1] < t:
            j += 1
        if j >= len(seg_len):
            out.append((float(closed[-1, 0]), float(closed[-1, 1])))
            continue
        span = max(seg_len[j], 1e-9)
        alpha = (t - cum[j]) / span
        p = closed[j] * (1 - alpha) + closed[j + 1] * alpha
        out.append((float(p[0]), float(p[1])))
    return out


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
    """Apply min-area + minimum-vertex rejection then DP-simplify and Chaikin-smooth.
    Returns ``None`` if rejected."""
    if len(points) < 3:
        return None
    if polygon_area(points) < cfg.min_area_px:
        return None
    eps = cfg.polygon_epsilon_ratio * polygon_perimeter(points)
    simplified = simplify_polygon(points, eps)
    if cfg.chaikin_iterations > 0 and len(simplified) >= 3:
        simplified = chaikin_smooth(simplified, cfg.chaikin_iterations)
    return simplified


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
