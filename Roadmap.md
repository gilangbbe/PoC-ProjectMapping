# Implementation Roadmap

This roadmap tracks the progress of implementing the system described in [ProjectDocument.md](ProjectDocument.md). It is updated by the working agent after every meaningful step.

Status legend:
- `[ ]` Not started
- `[~]` In progress
- `[x]` Done
- `[!]` Blocked / needs decision

## Phase 0 — Technical Spike & Repo Scaffolding

Goal: Stand up the repository, configs, and an end-to-end mock pipeline so every later step has a place to slot into.

- [x] Create `Roadmap.md` and `Journal.md`
- [x] Create repo skeleton matching `ProjectDocument.md` §13
  - [x] `config/`
  - [x] `docs/` (placeholders)
  - [x] `vision-service/` Python package + `pyproject.toml`
  - [x] `unity-game/Assets/Scripts/` C# scaffolding
  - [x] `models/`, `datasets/`, `tools/`
- [x] Author config files
  - [x] `config/runtime.yaml`
  - [x] `config/model.yaml`
  - [x] `config/calibration.yaml` (identity homography placeholder)
  - [x] `config/game_rules.yaml`
  - [x] `config/logging.yaml`
- [x] Implement vision-service modules (skeleton + working internals)
  - [x] `schemas.py` — game map / object / lifecycle dataclasses + JSON encoders
  - [x] `metrics.py` — FPS counter, latency tracker
  - [x] `camera_input.py` — OpenCV `VideoCapture` wrapper, latest-frame buffer, device discovery
  - [x] `inference.py` — pluggable detector interface + mock detector + optional Ultralytics YOLO backend
  - [x] `postprocess.py` — mask cleanup, contour extraction, polygon simplification
  - [x] `tracking.py` — IoU/centroid tracker with lifecycle states
  - [x] `calibration.py` — homography load/apply, normalized playfield mapping
  - [x] `mapper.py` — class → game-rule mapping, polygon transform to normalized space
  - [x] `app.py` — orchestrator + FastAPI + WebSocket `/maps`, `/health`, `/config`, `/calibration`
- [x] Add unit tests
  - [x] `test_homography.py`
  - [x] `test_polygon_simplification.py`
  - [x] `test_map_schema.py`
  - [x] `test_tracking.py`
  - [x] `test_mapper.py`
- [x] Tools (runnable stubs)
  - [x] `tools/calibrate_projector.py`
  - [x] `tools/benchmark_latency.py`
  - [x] `tools/replay_video.py`
  - [x] `tools/record_dataset.py`
- [x] Unity scaffolding (compile-ready scripts; full project not generated)
  - [x] `VisionMapClient.cs`
  - [x] `GameMapState.cs`
  - [x] `DynamicColliderManager.cs`
  - [x] `ProjectionCalibrationView.cs`
- [x] Run Python test suite — all green (19 tests pass on Python 3.13, NumPy + PyYAML + FastAPI deps only)

Exit criteria:
- Vision service starts with mock detector and pushes valid game-map JSON over WebSocket. **Met:** `python -c "from vision_service import app; app.build_app(...)"` returns the configured FastAPI instance with a `MockDetector` fallback when `models/yolov8n-seg.pt` is absent.
- Unity client scripts compile against the documented schema (manual integration in Unity Editor still pending). **Caveat:** `JsonUtility` cannot deserialise the jagged `polygon_normalized: float[][]` field — see Journal entry 2026-05-05.

## Phase 1 — End-to-End Local Prototype

Goal: prove the full Mac-side pipeline works end-to-end, including a Unity scene that renders incoming polygons. Items marked **(hardware)** require a physical iPhone-as-Continuity-Camera, real YOLO weights, and a Unity Editor session — they cannot be validated by the agent and are left for the operator.

- [x] Add `tools/download_model.py` to fetch `yolov8n-seg.pt` into `models/`
- [x] Wire flat polygon array (`polygon_normalized_flat`) through schema, mapper, and Unity scaffold so `JsonUtility` can deserialise polygons without a third-party JSON library
- [x] Add Unity `DebugOverlay.cs` — frame_id, latency, recv FPS, object count HUD
- [x] Add WebSocket integration test (`tests/test_integration_websocket.py`) — connects to `/maps`, asserts schema validity, asserts pipeline emits ≥ 15 FPS through the real FastAPI app (mock detector). **Result: 22 / 22 tests pass; observed ≈ 60 FPS in test harness.**
- [x] **(hardware)** Wire real Continuity Camera input (verify device index discovery on target Mac)
- [x] **(hardware)** Replace mock detector with `YOLOv8n-seg` via Ultralytics on real frames; confirm `device: mps` works
- [x] **(hardware)** Validate full pipeline produces stable polygons at ≥ 15 FPS on real video
- [x] **(hardware)** Build a minimal Unity scene wiring `GameMapState`, `VisionMapClient`, `DynamicColliderManager`, `DebugOverlay`
- [x] **(hardware)** Verify moving an object updates a Unity collider in < 300 ms end-to-end

## Phase 2 — Calibration and Projection Mapping

- [ ] Implement projector calibration scene (Unity) showing ArUco/checkerboard markers
- [ ] Implement `tools/calibrate_projector.py` end-to-end (detect → solve → write `calibration.yaml`)
- [ ] Apply homography in `mapper.py` so polygons land in projector pixel space
- [ ] Validate mean reprojection error < 8 px on the prototype rig

## Phase 3 — Playable Game Prototype

- [ ] Define first game (2D arena collector) — design doc in `docs/`
- [ ] Player entity + input model
- [ ] Win/lose loop, scoring, restart
- [ ] Visual feedback for detected objects
- [ ] Calibration/debug toggle in-game

## Phase 4 — Optimization and Robustness

- [ ] Per-stage latency benchmarks via `tools/benchmark_latency.py`
- [ ] Core ML / ONNX export of selected model
- [ ] Frame dropping + backpressure tuning
- [ ] Tracker upgrade (Kalman / ByteTrack) if needed
- [ ] Recorded-replay regression suite

## Cross-cutting (ongoing)

- [ ] Keep `Journal.md` current with every non-trivial decision
- [ ] Keep `Roadmap.md` checkboxes accurate at the end of each work session
- [ ] Document hardware assumptions whenever calibration/projection code changes
