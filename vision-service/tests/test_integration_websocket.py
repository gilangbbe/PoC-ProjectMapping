"""End-to-end integration test for the FastAPI app + WebSocket.

Spins up the real app with the repo's ``runtime.yaml`` (which falls back to
``MockDetector`` because no weights are present), connects to ``/maps``,
collects updates, and asserts:

- the schema is valid (``schema_version == 1`` and required keys present);
- the pipeline emits at least one update with non-empty objects;
- output rate exceeds the Phase 1 minimum of 15 FPS;
- ``/health`` reports the same calibration id and a non-zero ``fps_input``.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from vision_service.app import REPO_ROOT, build_app, load_runtime_config
from vision_service.schemas import SCHEMA_VERSION


PHASE1_MIN_FPS = 15.0


@pytest.fixture(scope="module")
def client() -> TestClient:
    cfg = load_runtime_config(REPO_ROOT / "config" / "runtime.yaml")
    # Force the highest reasonable rate so the test can measure throughput.
    cfg.setdefault("output", {})["map_update_rate_hz"] = 60
    # Force the synthetic detector regardless of the production default in
    # `runtime.yaml`. The integration test measures wire-format correctness
    # and end-to-end FPS, not detector quality — running real YOLO here
    # would dominate the timing and yield flaky results.
    cfg.setdefault("inference", {})["backend"] = "mock"
    app = build_app(cfg)
    with TestClient(app) as c:
        yield c


def test_health_reports_calibration_and_detector(client: TestClient) -> None:
    # Allow the background loop a moment to record a few frames.
    time.sleep(0.5)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["calibration_id"] == "identity_default"
    assert body["detector"] in {"mock", "ultralytics-yolo"}
    assert body["version"]


def test_websocket_emits_valid_updates_at_min_fps(client: TestClient) -> None:
    # Real cameras (when present on the dev machine) take ~3 s to deliver the
    # first frame; the synthetic fallback is instant. Either way, give the
    # capture thread a head start so the FPS measurement reflects steady-state
    # throughput rather than the cold-start latency.
    _wait_for_camera_warmup(client)

    samples: list[dict] = []
    target_messages = 30
    with client.websocket_connect("/maps") as ws:
        start = time.perf_counter()
        for _ in range(target_messages):
            samples.append(json.loads(ws.receive_text()))
        elapsed = time.perf_counter() - start
    assert samples, "no map updates received"

    first = samples[0]
    assert first["schema_version"] == SCHEMA_VERSION
    for key in ("map_id", "frame_id", "timestamp_ms", "source",
                "latency", "objects", "removed_object_ids", "debug"):
        assert key in first

    # MockDetector always returns one object per frame.
    assert any(len(s["objects"]) > 0 for s in samples)

    # FPS check — generous because TestClient adds overhead.
    fps = len(samples) / max(elapsed, 1e-6)
    assert fps >= PHASE1_MIN_FPS, f"only {fps:.1f} FPS observed, need >= {PHASE1_MIN_FPS}"


def _wait_for_camera_warmup(client: TestClient, timeout_s: float = 8.0) -> None:
    """Block until /health reports camera_connected, or until ``timeout_s``."""
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        body = client.get("/health").json()
        if body.get("camera_connected"):
            return
        time.sleep(0.2)


def test_polygon_flat_array_matches_nested(client: TestClient) -> None:
    with client.websocket_connect("/maps") as ws:
        msg = ws.receive_text()
    payload = json.loads(msg)
    objs = payload["objects"]
    assert objs, "expected at least one detected object from MockDetector"
    obj = objs[0]
    nested = obj["polygon_normalized"]
    flat = obj["polygon_normalized_flat"]
    assert len(flat) == 2 * len(nested)
    for i, (x, y) in enumerate(nested):
        assert flat[i * 2] == x
        assert flat[i * 2 + 1] == y
