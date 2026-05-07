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

## Phase 2 — Calibration, Foreground Segmentation & Memory Drop Loop

The first game is **Memory Drop**: a ball and a target spot spawn at random and are
shown briefly. They are then hidden, and the player has a build window to physically
arrange real-world objects on the surface. When the build window ends, the ball drops
under real 2D physics and must land in the target. The vision pipeline only needs to
distinguish *foreground* from *background* — class labels are not required.

See [ProjectDocument.md §11.1](ProjectDocument.md) for the full state machine.

### Workstream A — Calibration & projection mapping

- [ ] Implement projector calibration scene (Unity) showing 4 numbered corner markers at known projector pixels (extend `ProjectionCalibrationView.cs`)
- [ ] Drive `tools/calibrate_projector.py` end-to-end on real hardware (read camera-pixel positions → solve → write `calibration.yaml`)
- [ ] Verify `mapper.py` polygons land in the right projector location during Build phase (visual check via `DynamicColliderManager` outlines)
- [ ] Validate mean reprojection error < 8 px on the prototype rig

### Workstream B — Class-agnostic YOLO segmentation (+ background-subtraction fallback)

- [x] YOLO backend (`UltralyticsYOLODetector`) collapses every detected mask to the single `platform` class so the game stays surface-independent
- [x] Default `config/runtime.yaml` to `backend: yolo`; `background_subtraction` and `mock` available as opt-in fallbacks
- [x] `BackgroundSubtractionDetector` retained as a CPU-only fallback for headless / no-GPU environments (gated by `inference.backend = background_subtraction`)
- [x] `tools/capture_background.py` — writes `models/background_reference.png` from one camera frame (only required for the fallback backend)
- [x] Collapse `config/game_rules.yaml` to a single `platform` rule (+ `unknown` fallback); update `MockDetector` and `mapper.py` accordingly
- [x] Unit tests for the fallback diff/threshold/contour pipeline (`tests/test_background_subtraction.py`)
- [ ] **(hardware)** Run YOLOv8-seg on real iPhone frames with `device: mps` and confirm class-agnostic platform extraction is stable under projector light
- [ ] **(hardware, optional)** Capture a background plate to validate the fallback backend on the same rig

### Workstream C — Memory Drop game loop in Unity

- [x] `GamePhaseController.cs` — Idle → Memorize → Build → Drop → Result state machine with configurable timings
- [x] `BallController.cs` — Rigidbody2D circle; spawned at memorized position at Drop start; reports landing
- [x] `TargetZone.cs` — trigger collider that records hits; rendered only during Memorize/Result
- [x] `PlayfieldRandomizer.cs` — random spawns with min-distance constraint and optional seed
- [x] Extend `DynamicColliderManager.cs` with `freezeUpdates` flag so the level is stable during Drop
- [x] HUD: phase name, countdown, last result (extend `DebugOverlay.cs` or new `GameHud.cs`)
- [x] **(hardware)** Play a full round end-to-end on the projector rig: WIN or MISS resolves correctly. **Played end-to-end on the desk (no projector yet); WIN/MISS resolves correctly. Operator feedback: detected polygons are too noisy → addressed in Phase 3.**

### Exit criteria for Phase 2

- A foreground object on the play surface is highlighted at the correct projected location during Build phase.
- A full Memory Drop round can be played end-to-end and resolves WIN or MISS correctly.
- All vision-service unit tests still pass, including the new background-subtraction tests.

## Phase 3 — Memory Drop Polish

Goal: address the noisy-polygon feedback from Phase 2 playtest and turn the
prototype into a presentable demo.

### Workstream A — Polygon stability (vision-side)

- [x] `chaikin_smooth` in `vision_service.postprocess` — Chaikin corner-cutting applied after Douglas-Peucker simplification (configurable, default 2 iterations)
- [x] `resample_polygon` in `vision_service.postprocess` — even-arc-length resampling so two snapshots of the same object can be EMA-blended vertex-by-vertex
- [x] Per-vertex temporal EMA in `Tracker._update_matched` (configurable `polygon_ema_alpha`, default `0.4`)
- [x] Wire `chaikin_iterations`, `polygon_ema_alpha`, `polygon_resample_points` from `runtime.yaml` through `app.Pipeline` → `build_detector` and `Tracker`
- [x] Unit tests for Chaikin, resample, and tracker EMA (`tests/test_polygon_smoothing.py`, +11 tests)

### Workstream B — Game polish (Unity-side)

- [x] `ScoreKeeper.cs` — round counter + wins/misses + current/best streak; `R` key resets
- [x] `DifficultyProgression.cs` — per-round decay of memorize/build seconds; per-round growth of min ball↔target distance (all clamped)
- [x] `ResultFlash.cs` — full-screen green/red flash on WIN/MISS (IMGUI, fades over `durationSeconds`)
- [x] `TargetZone.cs` pulse animation while visible (sin-driven scale)
- [x] `BallController.cs` optional `TrailRenderer` hook (cleared on respawn, enabled at Drop)
- [x] `GameHud.cs` shows round/wins/misses/streak block + reset hint
- [x] `GamePhaseController.cs` calls `ScoreKeeper.BeginRound` / `RecordWin` / `RecordMiss` and applies `DifficultyProgression` at Memorize start
- [ ] **(hardware)** Play a 5-round session end-to-end and confirm difficulty curve feels right
- [ ] **(operator)** Drop in audio assets and wire `AudioSource` clips for spawn / win / miss
- [ ] **(operator)** Calibration/debug toggle in-game (extend `DebugOverlay.cs` to be hideable)

### Exit criteria for Phase 3

- Projected platform outlines are visibly stable from frame to frame (no more "shimmering edges").
- A first-time visitor can play a short session without developer intervention.
- All vision-service unit tests still pass, including the new smoothing tests.

## Phase 4 — Stability, Continuous-Drop Mechanic, and Build Performance

Goal: address the three pieces of operator feedback after Phase 3 — residual
shape noise, a more dynamic mechanic, and the Build-vs-Editor FPS gap.

### Workstream A — Stronger noise reduction (vision-side)

- [x] Temporal mask voting in `BackgroundSubtractionDetector` (`temporal_window`, `temporal_min_votes`)
- [x] Stationary-object stability gate in `Tracker` (`stability_centroid_px`, `stability_area_ratio`, `stability_quiet_alpha_scale`)
- [x] Tune defaults: `polygon_ema_alpha 0.4 → 0.2`, `object_activation_frames 2 → 3`, `object_lost_grace_frames 5 → 8`, `min_area_px 800 → 1500`, `polygon_epsilon_ratio 0.01 → 0.015`
- [x] Tests: `tests/test_noise_reduction.py` (single-frame flicker rejected, persistent object survives, stability gate dampens stationary updates)
- [ ] **(hardware)** Re-tune `fg_threshold` and `temporal_min_votes` against the room's current lighting

### Workstream B — Continuous-drop mechanic + obstacles (Unity-side)

- [x] `GamePhaseController.cs` rewrite: `Drop` → `Play` phase, ball respawns on `dropIntervalSeconds`, also auto-respawns on off-playfield, round ends only on target hit (or `playMaxSeconds` safety cap)
- [x] Live colliders stay updating during Play (`freezeUpdates = false`) so the player can keep nudging objects
- [x] `ObstacleSpawner.cs` — pooled static circular obstacles spawned at start of Play
- [x] `PlayfieldRandomizer.PickObstacles(count, ball, target, minDistance)` helper
- [x] `BallController.RespawnAtMemorizedPosition` + `IsOutOfPlayfield`
- [x] `config/game_rules.yaml memory_drop`: replaced `drop_timeout_seconds` with `drop_interval_seconds`, `play_max_seconds`, `obstacle_count`, `obstacle_radius_normalized`
- [ ] **(scene wiring)** In `MainScene.unity`, attach `ObstacleSpawner` to a new GameObject, drag onto `GamePhaseController.obstacleSpawner`, set sprite/colour
- [ ] **(hardware)** Play a 5-round session end-to-end with obstacles and confirm the difficulty curve still feels right

### Workstream C — Build-vs-Editor FPS parity

- [x] `DynamicColliderManager.cs`: removed per-frame `HashSet`/`List`/`Vector2[]` allocations; reused trim arrays for `SetPath` / `SetPositions`
- [x] `RuntimePerf.cs` — sets `vSyncCount=0`, `targetFrameRate=120`, `Screen.sleepTimeout=NeverSleep`, `Time.fixedDeltaTime=0.02` on `Awake`
- [x] Documented Player Settings recommendations in `unity-game/README.md`
- [ ] **(operator)** Profile a built player with the Unity Profiler attached remotely and confirm parity with editor

### Exit criteria for Phase 4

- The projected outline of a stationary object is locked in place (no visible per-frame ripple).
- A round of Memory Drop runs continuously, ending only when the player makes the ball touch the target, with obstacles increasing the challenge.
- A built player runs at the same frame rate as the Unity editor on the same machine.
- All vision-service unit tests still pass.

## Phase 5 — Optimization and Robustness

- [ ] Per-stage latency benchmarks via `tools/benchmark_latency.py`
- [ ] Core ML / ONNX export of selected model
- [ ] Frame dropping + backpressure tuning
- [ ] Tracker upgrade (Kalman / ByteTrack) if needed
- [ ] Recorded-replay regression suite

## Cross-cutting (ongoing)

- [ ] Keep `Journal.md` current with every non-trivial decision
- [ ] Keep `Roadmap.md` checkboxes accurate at the end of each work session
- [ ] Document hardware assumptions whenever calibration/projection code changes
