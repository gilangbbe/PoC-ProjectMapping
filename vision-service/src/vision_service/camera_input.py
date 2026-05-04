"""Camera input via OpenCV ``VideoCapture`` (ProjectDocument §4.2.1).

The capture loop runs on a dedicated thread and stores only the latest frame.
Downstream consumers always pop the freshest frame, satisfying the "latest
frame only" semantics from §6.3.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class CameraConfig:
    device_index: Optional[int] = None        # None -> auto-discover
    width: int = 1280
    height: int = 720
    target_fps: int = 30


@dataclass
class CapturedFrame:
    frame: np.ndarray
    captured_at_ms: int
    frame_id: int


def discover_device_index(max_index: int = 4) -> int:
    """Probe ``cv2.VideoCapture(i)`` for the first index that opens."""
    import cv2  # type: ignore

    for i in range(max_index):
        cap = cv2.VideoCapture(i)
        if cap.isOpened():
            ok, _ = cap.read()
            cap.release()
            if ok:
                return i
    raise RuntimeError(
        "no camera device found. Connect the iPhone via Continuity Camera or set "
        "video.device_index in runtime.yaml explicitly."
    )


class CameraInput:
    """Background-thread camera reader with latest-frame semantics."""

    def __init__(self, config: CameraConfig) -> None:
        self.config = config
        self._latest: Optional[CapturedFrame] = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._frame_counter = 0
        self._dropped = 0

    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="camera-input", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    def latest(self) -> Optional[CapturedFrame]:
        with self._lock:
            return self._latest

    @property
    def dropped_frames(self) -> int:
        return self._dropped

    # ------------------------------------------------------------------
    def _run(self) -> None:
        try:
            import cv2  # type: ignore
        except Exception as exc:
            logger.error("OpenCV not available: %s — switching to synthetic frames", exc)
            self._run_synthetic()
            return

        idx = self.config.device_index
        if idx is None:
            idx = discover_device_index()
            logger.info("auto-discovered camera device index %s", idx)

        cap = cv2.VideoCapture(idx)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.height)
        cap.set(cv2.CAP_PROP_FPS, self.config.target_fps)

        if not cap.isOpened():
            logger.error("could not open camera %s — switching to synthetic frames", idx)
            self._run_synthetic()
            return

        period = 1.0 / max(self.config.target_fps, 1)
        try:
            while not self._stop.is_set():
                t0 = time.perf_counter()
                ok, frame = cap.read()
                if not ok:
                    logger.warning("camera read failed; will retry")
                    time.sleep(0.1)
                    continue
                self._publish(frame)
                elapsed = time.perf_counter() - t0
                if elapsed < period:
                    time.sleep(period - elapsed)
        finally:
            cap.release()

    def _run_synthetic(self) -> None:
        """Generate a moving rectangle so the rest of the pipeline can run."""
        period = 1.0 / max(self.config.target_fps, 1)
        h, w = self.config.height, self.config.width
        while not self._stop.is_set():
            frame = np.zeros((h, w, 3), dtype=np.uint8)
            self._publish(frame)
            time.sleep(period)

    def _publish(self, frame: np.ndarray) -> None:
        with self._lock:
            if self._latest is not None:
                self._dropped += 1
            self._frame_counter += 1
            self._latest = CapturedFrame(
                frame=frame,
                captured_at_ms=int(time.time() * 1000),
                frame_id=self._frame_counter,
            )
