"""Lightweight metrics utilities (ProjectDocument §17)."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from threading import Lock


class FpsCounter:
    """Rolling FPS over the last ``window`` ticks."""

    def __init__(self, window: int = 30) -> None:
        self._times: deque[float] = deque(maxlen=window)
        self._lock = Lock()

    def tick(self) -> None:
        with self._lock:
            self._times.append(time.perf_counter())

    def fps(self) -> float:
        with self._lock:
            if len(self._times) < 2:
                return 0.0
            span = self._times[-1] - self._times[0]
            if span <= 0:
                return 0.0
            return (len(self._times) - 1) / span


@dataclass
class StageTimer:
    """Records the duration of a single named pipeline stage."""

    name: str
    samples: deque[float] = field(default_factory=lambda: deque(maxlen=120))

    def record(self, duration_ms: float) -> None:
        self.samples.append(duration_ms)

    def average_ms(self) -> float:
        if not self.samples:
            return 0.0
        return sum(self.samples) / len(self.samples)


class LatencyTracker:
    """Aggregates per-stage timings for the /health endpoint."""

    def __init__(self) -> None:
        self._stages: dict[str, StageTimer] = {}
        self._lock = Lock()

    def record(self, stage: str, duration_ms: float) -> None:
        with self._lock:
            self._stages.setdefault(stage, StageTimer(stage)).record(duration_ms)

    def averages(self) -> dict[str, float]:
        with self._lock:
            return {name: t.average_ms() for name, t in self._stages.items()}

    def total_average_ms(self) -> float:
        return sum(self.averages().values())


def now_ms() -> int:
    return int(time.time() * 1000)
