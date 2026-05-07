"""Detection/segmentation backends (ProjectDocument §4.2.2 + §8).

Backends shipped:

- ``UltralyticsYOLODetector`` (default): runs YOLOv8-seg as a class-agnostic
  foreground segmenter. Every detected mask is collapsed to the single
  ``platform`` class so Memory Drop works on any surface the model can
  segment (books, hands, blocks, clutter — the game does not care what the
  object *is*, only where its outline is). Lazy-imports ``ultralytics``.
- ``BackgroundSubtractionDetector``: fallback / debugging backend. Diffs
  every frame against a pinned reference image of the empty playfield and
  emits one ``platform`` detection per surviving foreground component.
  Useful when there is no GPU/MPS, no model weights, or for unit tests.
- ``MockDetector`` returns a synthetic bouncing rectangle labelled
  ``platform``; used for tests and for running the WebSocket loop without
  any camera / reference image.

All three implement the ``Detector`` protocol so the orchestrator does not
care which one is active. ``build_detector`` picks the backend from
``runtime.yaml`` and falls back to ``MockDetector`` whenever the requested
backend is unavailable (missing model, missing reference image, ultralytics
or OpenCV not installed, etc.).
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from .postprocess import PostprocessConfig, filter_polygon, polygon_area
from .tracking import Detection

logger = logging.getLogger(__name__)


# Single canonical class for the Memory Drop game. Kept as a module-level
# constant so the schema and mapper can refer to it without magic strings.
PLATFORM_LABEL = "platform"
PLATFORM_CLASS_ID = 0


@dataclass
class BackgroundSubtractionConfig:
    reference_path: str = ""
    fg_threshold: int = 25
    morph_kernel_px: int = 5
    blur_kernel_px: int = 5
    # Anything below this fraction of the frame is rejected before contour
    # extraction. Mirrors `postprocess.min_area_px` but expressed as a ratio
    # so it tracks the input resolution.
    min_area_ratio: float = 0.002
    # ---- temporal noise reduction (Phase 4) -----------------------------
    # Number of recent binary masks kept in a ring buffer. A pixel is only
    # considered foreground if it crosses the threshold in at least
    # ``temporal_min_votes`` of the last ``temporal_window`` frames. This is
    # the single most effective knob for killing per-frame mask flicker
    # without paying for a full statistical background model. Set window=1
    # to disable.
    temporal_window: int = 5
    temporal_min_votes: int = 3
    # Optional dilation applied after morphological cleanup. Helps glue
    # together fragments of a single object that the diff barely missed.
    dilate_kernel_px: int = 0


@dataclass
class InferenceConfig:
    enabled: bool = True
    backend: str = "yolo"
    device: str = "mps"
    input_size: int = 640
    confidence_threshold: float = 0.35
    iou_threshold: float = 0.5
    model_path: str = ""
    background_subtraction: BackgroundSubtractionConfig = field(
        default_factory=BackgroundSubtractionConfig
    )


class Detector(Protocol):
    name: str

    def detect(self, frame: np.ndarray) -> list[Detection]: ...


# ---------------------------------------------------------------------------
# Mock detector
# ---------------------------------------------------------------------------
class MockDetector:
    """Deterministic synthetic detector for development without a camera.

    Emits a single ``platform`` rectangle so the rest of the Memory Drop
    pipeline (tracker → mapper → Unity) sees the same shape of payload it
    would in production.
    """

    name = "mock"

    def __init__(self, width: int = 1280, height: int = 720, postprocess: PostprocessConfig | None = None) -> None:
        self.width = width
        self.height = height
        self._t0 = time.perf_counter()
        self._postprocess = postprocess or PostprocessConfig(min_area_px=400)

    def detect(self, frame: np.ndarray) -> list[Detection]:
        # Use the actual frame size if provided, otherwise the configured size.
        h, w = frame.shape[:2] if frame is not None and frame.ndim >= 2 else (self.height, self.width)
        t = time.perf_counter() - self._t0
        cx = w * (0.5 + 0.3 * math.sin(t))
        cy = h * (0.5 + 0.2 * math.cos(t * 0.7))
        bw, bh = w * 0.18, h * 0.22
        polygon = [
            (cx - bw / 2, cy - bh / 2),
            (cx + bw / 2, cy - bh / 2),
            (cx + bw / 2, cy + bh / 2),
            (cx - bw / 2, cy + bh / 2),
        ]
        polygon = filter_polygon(polygon, self._postprocess) or polygon
        return [
            Detection(
                class_id=PLATFORM_CLASS_ID,
                class_label=PLATFORM_LABEL,
                confidence=0.95,
                bbox=(cx - bw / 2, cy - bh / 2, bw, bh),
                polygon_camera_px=polygon,
                centroid_camera_px=(cx, cy),
                mask_quality=1.0,
                area_camera_px=polygon_area(polygon),
            )
        ]


# ---------------------------------------------------------------------------
# Background-subtraction detector (default backend for Memory Drop)
# ---------------------------------------------------------------------------
class BackgroundSubtractionDetector:
    """Foreground/background segmentation against a pinned reference frame.

    Algorithm:

    1. Convert both reference and live frame to grayscale.
    2. Optionally blur both with a (k, k) box blur to suppress sensor noise.
    3. Compute ``|live - reference|`` and threshold at ``fg_threshold``.
    4. Morphological close → open with ``morph_kernel_px`` to fill projector
       flicker and remove speckle.
    5. Extract external contours, drop those below ``min_area_ratio * H * W``,
       and emit one ``platform`` detection per surviving contour.

    The implementation degrades gracefully when OpenCV is missing: it falls
    back to a NumPy-only path that still produces correct output for
    contiguous rectangular foreground regions (sufficient for tests).
    """

    name = "background_subtraction"

    def __init__(
        self,
        reference: np.ndarray,
        config: BackgroundSubtractionConfig | None = None,
        postprocess: PostprocessConfig | None = None,
    ) -> None:
        if reference is None or reference.size == 0:
            raise ValueError("reference frame must be a non-empty array")
        self.config = config or BackgroundSubtractionConfig()
        self._postprocess = postprocess or PostprocessConfig(
            min_area_px=int(self.config.min_area_ratio * reference.shape[0] * reference.shape[1])
        )
        self._reference_gray = self._to_gray(reference)
        self._reference_gray = self._blur(self._reference_gray)
        self._typical_area = max(self._postprocess.min_area_px * 4, 1)
        # Ring buffer of recent binary masks for temporal voting.
        self._mask_history: list[np.ndarray] = []
        self._history_max = max(1, int(self.config.temporal_window))
        self._min_votes = max(1, min(int(self.config.temporal_min_votes), self._history_max))

    # ---- helpers ---------------------------------------------------------
    @staticmethod
    def _to_gray(frame: np.ndarray) -> np.ndarray:
        if frame.ndim == 2:
            return frame.astype(np.uint8)
        try:  # pragma: no cover - exercised only on hosts with cv2 installed
            import cv2  # type: ignore
            return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        except Exception:
            # Luma approximation; matches Rec. 601 well enough for diff masks.
            arr = frame.astype(np.float32)
            return (0.114 * arr[..., 0] + 0.587 * arr[..., 1] + 0.299 * arr[..., 2]).astype(np.uint8)

    def _blur(self, gray: np.ndarray) -> np.ndarray:
        k = self.config.blur_kernel_px
        if k <= 1:
            return gray
        try:  # pragma: no cover
            import cv2  # type: ignore
            return cv2.blur(gray, (k, k))
        except Exception:
            return gray

    def _morph(self, mask: np.ndarray) -> np.ndarray:
        k = self.config.morph_kernel_px
        d = self.config.dilate_kernel_px
        if k <= 1 and d <= 1:
            return mask
        try:  # pragma: no cover
            import cv2  # type: ignore
            if k > 1:
                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
                mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
                mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
            if d > 1:
                dk = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))
                mask = cv2.dilate(mask, dk)
            return mask
        except Exception:
            return mask

    def _temporal_vote(self, mask: np.ndarray) -> np.ndarray:
        """Append the new binary mask to the ring buffer and return a stable
        mask where each pixel is on iff it was on in at least
        ``temporal_min_votes`` of the last ``temporal_window`` frames.

        With window=1 this is the identity (voting disabled). With
        window=5/min=3 it eliminates blobs that flicker on for 1–2 frames
        — the dominant source of “chaotic each frame” shapes.
        """
        bin_mask = (mask > 0).astype(np.uint8)
        self._mask_history.append(bin_mask)
        if len(self._mask_history) > self._history_max:
            self._mask_history.pop(0)
        if self._history_max <= 1 or self._min_votes <= 1:
            return (bin_mask * 255).astype(np.uint8)
        # Sum the ring buffer pixel-wise (cheap: at most window frames).
        votes = np.zeros_like(bin_mask, dtype=np.uint8)
        for m in self._mask_history:
            votes += m
        stable = (votes >= self._min_votes).astype(np.uint8) * 255
        return stable

    # ---- public API ------------------------------------------------------
    def detect(self, frame: np.ndarray) -> list[Detection]:
        gray = self._to_gray(frame)
        if gray.shape != self._reference_gray.shape:
            # Mismatched resolutions break the diff; log once and bail.
            logger.warning(
                "background reference shape %s != frame shape %s; skipping detection",
                self._reference_gray.shape, gray.shape,
            )
            return []
        gray = self._blur(gray)
        diff = np.abs(gray.astype(np.int16) - self._reference_gray.astype(np.int16)).astype(np.uint8)
        mask = (diff >= self.config.fg_threshold).astype(np.uint8) * 255
        mask = self._morph(mask)
        # Temporal voting kills per-frame flicker that morphology alone
        # cannot — a pixel is only declared foreground if it survived in
        # several recent frames.
        mask = self._temporal_vote(mask)
        return self._mask_to_detections(mask)

    # ---- contour extraction ---------------------------------------------
    def _mask_to_detections(self, mask: np.ndarray) -> list[Detection]:
        try:  # pragma: no cover - exercised on hosts with cv2 installed
            import cv2  # type: ignore
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            polys = [
                [(float(p[0][0]), float(p[0][1])) for p in c]
                for c in contours
            ]
        except Exception:
            polys = _numpy_external_contours(mask)

        out: list[Detection] = []
        for poly in polys:
            simplified = filter_polygon(poly, self._postprocess)
            if not simplified:
                continue
            area = polygon_area(simplified)
            xs = [p[0] for p in simplified]
            ys = [p[1] for p in simplified]
            x_min, y_min = min(xs), min(ys)
            x_max, y_max = max(xs), max(ys)
            cx = sum(xs) / len(xs)
            cy = sum(ys) / len(ys)
            confidence = float(min(area / self._typical_area, 1.0))
            out.append(
                Detection(
                    class_id=PLATFORM_CLASS_ID,
                    class_label=PLATFORM_LABEL,
                    confidence=confidence,
                    bbox=(x_min, y_min, x_max - x_min, y_max - y_min),
                    polygon_camera_px=list(simplified),
                    centroid_camera_px=(cx, cy),
                    mask_quality=confidence,
                    area_camera_px=area,
                )
            )
        return out


def _numpy_external_contours(mask: np.ndarray) -> list[list[tuple[float, float]]]:
    """Crude per-component bounding rectangles. Used only when OpenCV is
    unavailable (test environments). Does not handle complex shapes — but
    is enough for the rectangular fixtures used by the test suite.
    """
    polys: list[list[tuple[float, float]]] = []
    visited = np.zeros_like(mask, dtype=bool)
    h, w = mask.shape
    for y in range(h):
        for x in range(w):
            if mask[y, x] == 0 or visited[y, x]:
                continue
            # BFS flood fill
            stack = [(y, x)]
            ys: list[int] = []
            xs: list[int] = []
            while stack:
                cy, cx = stack.pop()
                if cy < 0 or cx < 0 or cy >= h or cx >= w:
                    continue
                if visited[cy, cx] or mask[cy, cx] == 0:
                    continue
                visited[cy, cx] = True
                ys.append(cy)
                xs.append(cx)
                stack.extend([(cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)])
            if not xs:
                continue
            x_min, x_max = min(xs), max(xs)
            y_min, y_max = min(ys), max(ys)
            polys.append([
                (float(x_min), float(y_min)),
                (float(x_max), float(y_min)),
                (float(x_max), float(y_max)),
                (float(x_min), float(y_max)),
            ])
    return polys


def load_reference_image(path: str | Path) -> np.ndarray:
    """Load a reference image as a uint8 array. PNG via OpenCV when available,
    otherwise via NumPy ``.npy`` if the path ends in ``.npy``."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"background reference not found at {p}")
    if p.suffix.lower() == ".npy":
        return np.load(p).astype(np.uint8)
    try:
        import cv2  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "OpenCV is required to load image references; install with "
            "`pip install -e '.[cv]'`"
        ) from exc
    img = cv2.imread(str(p), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"failed to read background reference at {p}")
    return img


# ---------------------------------------------------------------------------
# Ultralytics YOLO backend (lazy)
# ---------------------------------------------------------------------------
class UltralyticsYOLODetector:
    """Default backend. Runs YOLOv8-seg as a class-agnostic foreground
    segmenter: every detected mask is remapped to the single ``platform``
    class so Memory Drop works on any surface the model can segment without
    needing a per-class lookup."""

    name = "ultralytics-yolo"

    def __init__(self, config: InferenceConfig, label_map: dict[int, str] | None = None, postprocess: PostprocessConfig | None = None):
        try:
            from ultralytics import YOLO  # type: ignore
        except Exception as exc:  # pragma: no cover - optional dep
            raise RuntimeError(
                "ultralytics is not installed. `pip install -e '.[yolo]'`"
            ) from exc

        path = Path(config.model_path)
        if not path.exists():
            raise FileNotFoundError(f"model not found at {path}")

        self._YOLO = YOLO
        self.model = YOLO(str(path))
        self.config = config
        self.label_map = label_map or {}
        self._postprocess = postprocess or PostprocessConfig()

    def detect(self, frame: np.ndarray) -> list[Detection]:  # pragma: no cover - GPU/CPU heavy
        results = self.model.predict(
            frame,
            imgsz=self.config.input_size,
            conf=self.config.confidence_threshold,
            iou=self.config.iou_threshold,
            device=self.config.device,
            verbose=False,
        )
        out: list[Detection] = []
        for r in results:
            if r.masks is None:
                continue
            polys = r.masks.xy or []
            boxes = r.boxes
            for i, poly in enumerate(polys):
                conf = float(boxes.conf[i].item())
                xyxy = boxes.xyxy[i].cpu().numpy()
                x1, y1, x2, y2 = map(float, xyxy)
                bbox = (x1, y1, x2 - x1, y2 - y1)
                points: Sequence[tuple[float, float]] = [(float(p[0]), float(p[1])) for p in poly]
                simplified = filter_polygon(points, self._postprocess)
                if not simplified:
                    continue
                area = polygon_area(simplified)
                cx = sum(p[0] for p in simplified) / len(simplified)
                cy = sum(p[1] for p in simplified) / len(simplified)
                # Memory Drop only uses the platform role; collapse all classes.
                out.append(
                    Detection(
                        class_id=PLATFORM_CLASS_ID,
                        class_label=PLATFORM_LABEL,
                        confidence=conf,
                        bbox=bbox,
                        polygon_camera_px=list(simplified),
                        centroid_camera_px=(cx, cy),
                        mask_quality=conf,
                        area_camera_px=area,
                    )
                )
        return out


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------
def build_detector(
    config: InferenceConfig,
    label_map: dict[int, str] | None = None,
    *,
    frame_size: tuple[int, int] = (1280, 720),
    postprocess: PostprocessConfig | None = None,
) -> Detector:
    if not config.enabled:
        logger.warning("inference.enabled is false — using MockDetector")
        return MockDetector(*frame_size, postprocess=postprocess)

    backend = (config.backend or "yolo").lower()

    if backend == "mock":
        logger.info("inference backend = mock (synthetic detections)")
        return MockDetector(*frame_size, postprocess=postprocess)

    if backend == "background_subtraction":
        ref_path = config.background_subtraction.reference_path
        try:
            ref = load_reference_image(ref_path)
        except (FileNotFoundError, RuntimeError) as exc:
            logger.warning(
                "background reference unavailable (%s) — falling back to MockDetector. "
                "Run `python tools/capture_background.py` once the camera is connected.",
                exc,
            )
            return MockDetector(*frame_size, postprocess=postprocess)
        logger.info("inference backend = background_subtraction (ref=%s)", ref_path)
        return BackgroundSubtractionDetector(ref, config.background_subtraction, postprocess=postprocess)

    if backend == "yolo":
        if not config.model_path or not Path(config.model_path).exists():
            logger.warning(
                "model file %r missing — falling back to MockDetector", config.model_path
            )
            return MockDetector(*frame_size, postprocess=postprocess)
        logger.info("inference backend = yolo (model=%s)", config.model_path)
        return UltralyticsYOLODetector(config, label_map=label_map, postprocess=postprocess)

    logger.warning("unknown inference backend %r — falling back to MockDetector", backend)
    return MockDetector(*frame_size, postprocess=postprocess)

