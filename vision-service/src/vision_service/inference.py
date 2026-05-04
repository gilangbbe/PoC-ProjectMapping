"""Detection/segmentation backends (ProjectDocument §4.2.2 + §8).

Two implementations:

- ``MockDetector`` returns a synthetic bouncing rectangle; used for tests and
  for running the WebSocket loop without downloading model weights.
- ``UltralyticsYOLODetector`` lazy-imports ``ultralytics`` and runs YOLOv8-seg.

Both implement the ``Detector`` protocol so the orchestrator does not care
which one is active.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from .postprocess import PostprocessConfig, filter_polygon, polygon_area
from .tracking import Detection

logger = logging.getLogger(__name__)


@dataclass
class InferenceConfig:
    enabled: bool = True
    device: str = "mps"
    input_size: int = 640
    confidence_threshold: float = 0.35
    iou_threshold: float = 0.5
    model_path: str = ""


class Detector(Protocol):
    name: str

    def detect(self, frame: np.ndarray) -> list[Detection]: ...


# ---------------------------------------------------------------------------
# Mock detector
# ---------------------------------------------------------------------------
class MockDetector:
    """Deterministic synthetic detector for development without weights."""

    name = "mock"

    def __init__(self, width: int = 1280, height: int = 720) -> None:
        self.width = width
        self.height = height
        self._t0 = time.perf_counter()
        self._postprocess = PostprocessConfig(min_area_px=400)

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
                class_id=73,
                class_label="book",
                confidence=0.92,
                bbox=(cx - bw / 2, cy - bh / 2, bw, bh),
                polygon_camera_px=polygon,
                centroid_camera_px=(cx, cy),
                mask_quality=1.0,
                area_camera_px=polygon_area(polygon),
            )
        ]


# ---------------------------------------------------------------------------
# Ultralytics YOLO backend (lazy)
# ---------------------------------------------------------------------------
class UltralyticsYOLODetector:
    name = "ultralytics-yolo"

    def __init__(self, config: InferenceConfig, label_map: dict[int, str] | None = None):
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
        self._postprocess = PostprocessConfig()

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
                cls_id = int(boxes.cls[i].item())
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
                out.append(
                    Detection(
                        class_id=cls_id,
                        class_label=self.label_map.get(cls_id, f"class_{cls_id}"),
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
) -> Detector:
    if not config.enabled:
        logger.warning("inference.enabled is false — using MockDetector")
        return MockDetector(*frame_size)
    if not config.model_path or not Path(config.model_path).exists():
        logger.warning(
            "model file %r missing — falling back to MockDetector", config.model_path
        )
        return MockDetector(*frame_size)
    return UltralyticsYOLODetector(config, label_map=label_map)
