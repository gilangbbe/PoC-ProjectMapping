# Engineering Journal

This document records key design decisions, deviations from [ProjectDocument.md](ProjectDocument.md), and onboarding notes. New entries go at the top with the date.

---

## 2026-05-04 — Phase 1 software-side complete; hardware items deferred

### Changed

- **Wire format** gained `polygon_normalized_flat: list[float]` on `DetectedObject` — a flat `[x0,y0,x1,y1,…]` mirror of `polygon_normalized`. Reason: Unity's `JsonUtility` cannot deserialise jagged arrays (`float[][]`). The nested form stays in the payload for tooling convenience; Unity reads only the flat one. This was called out in yesterday's Journal entry as the top blocker — now resolved without adding `Newtonsoft.Json` to the Unity project.
- **Unity scaffolds** updated:
  - `GameMapState.cs` `DetectedObject` now declares `polygon_normalized_flat: float[]` instead of jagged `float[][]`.
  - `DynamicColliderManager.cs` reads pairs out of the flat array.
  - New `DebugOverlay.cs` renders frame_id / map_id / latency / receive-side FPS / object count via `OnGUI`. Wired by referencing the same `GameMapState`.
- **`tools/download_model.py`** wraps `ultralytics.YOLO(...)` so the operator can fetch `yolov8n-seg.pt` into `models/` with a single command, and prints a clear error if `ultralytics` isn't installed.
- **End-to-end integration test** (`tests/test_integration_websocket.py`) drives the *real* FastAPI app through `TestClient.websocket_connect("/maps")`, asserts schema validity, confirms `MockDetector` produces objects, and enforces the Phase 1 throughput floor of 15 FPS. It also verifies `polygon_normalized_flat` is consistent with the nested form so the Unity contract can't drift silently. Added `httpx` to `[project.optional-dependencies].dev`.

### Validated

```bash
cd vision-service && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                            # → 22 passed in ~2.7 s
```

The integration test observed roughly 60 FPS of WebSocket throughput in the test harness on the dev Mac, well above the 15 FPS floor. Real-camera FPS will be lower and depends on iPhone framerate + YOLO inference cost — that measurement is reserved for the hardware items below.

### Deferred to operator (hardware required)

These Phase 1 items cannot be exercised from the agent context — they need a physical iPhone-as-Continuity-Camera, real YOLO weights, and a Unity Editor session. They are tracked as `[ ] (hardware)` in [`Roadmap.md`](Roadmap.md):

- Confirm `cv2.VideoCapture` picks up the iPhone via the auto-discovery loop in `camera_input.py`. If not, set `video.device_index` explicitly in `config/runtime.yaml`.
- `python tools/download_model.py` then run `python -m vision_service.app …` and confirm `/health` reports `detector: ultralytics-yolo`. Watch for MPS-related warnings on Apple Silicon.
- Open the Unity project, drop the four scripts into a scene, hit Play, and verify `DynamicColliderManager` outlines real objects.
- Manual end-to-end latency check: move an object and time the on-screen response. Target < 300 ms.

### Why I held this line

Tempting alternative: generate a `.unity` scene file directly. Rejected — Unity scene YAML is fragile, version-coupled, and easy to corrupt; a hand-written scene would likely cost more debugging time than just dropping the four MonoBehaviours into a scene manually. The README in `unity-game/` documents the steps.

### What's next (handoff to Phase 2)

Once the hardware items above are confirmed, Phase 2 (calibration + projection mapping) can begin:

1. Build a Unity calibration scene that displays four numbered markers at known projector pixels (use `ProjectionCalibrationView.cs` as a starting point).
2. Read off the corresponding camera-pixel positions from a still capture.
3. Run `tools/calibrate_projector.py --pair … --camera 1280x720 --projector 1920x1080`.
4. Confirm `/calibration` now reports a non-`identity_default` id and that the Unity scene refuses gameplay until the new id is loaded.

---

## 2026-05-05 — Phase 0 finished, end-to-end mock pipeline online

### Changed

- **Bug fix in `config/calibration.yaml`**: shipped homography matrix was a 1.5× scale instead of identity. Replaced with `[[1,0,0],[0,1,0],[0,0,1]]` so unit tests and the running service both report normalized playfield coordinates correctly.
- Filled in the three remaining `vision-service` modules:
  - `inference.py` — `Detector` Protocol, deterministic `MockDetector` (sinusoidal moving rectangle; works without OpenCV by ignoring the input frame), and `UltralyticsYOLODetector` lazy-loading `ultralytics.YOLO`. `build_detector(...)` falls back to `MockDetector` whenever `enabled=False` or the weights file is missing — logged as a `WARNING`.
  - `camera_input.py` — threaded reader with single-slot latest-frame buffer; auto-discovers a working device index in `[0..3]`; falls back to a synthetic black-frame generator when OpenCV is missing so the orchestrator can still start in CI/dev.
  - `app.py` — FastAPI app with `lifespan` that starts the camera and a background asyncio task running `capture → infer → track → map → broadcast`. Endpoints: `WS /maps`, `GET /health`, `GET /config`, `GET /calibration`. CLI: `python -m vision_service.app --config config/runtime.yaml`.
- Added unit tests covering homography round-trip, Douglas-Peucker simplification, schema validation, tracker lifecycle (`new → active → lost → removed`), and mapper behaviour (area filter, `unknown` fallback, normalized polygons in `[0,1]`). **Result: 19 / 19 passing.**
- Added the four planned `tools/` scripts and the four Unity scaffolds plus README stubs for `vision-service/`, `unity-game/`, `models/`, `datasets/`, and four `docs/` pages.

### Deviations / known caveats

- **`JsonUtility` + jagged arrays**: Unity's built-in JSON parser cannot deserialise `polygon_normalized: float[][]`. The C# scaffold compiles, but the field will be `null` at runtime. Decision: defer fix until the Unity scene actually consumes data — at that point either drop in `Newtonsoft.Json` or swap the wire format to a `{ "x":..., "y":... }` per point structure. Documented in `unity-game/README.md`.
- **Synthetic camera fallback**: When `cv2` is missing, `CameraInput` emits all-black frames at the target FPS. Combined with `MockDetector` (which ignores the frame), this lets `app.py` start with zero external dependencies. Useful for headless CI; obviously not useful for actual gameplay.
- **`tools/replay_video.py` and `tools/record_dataset.py`**: require OpenCV (`pip install -e ".[cv]"`). Print a clear error and exit `1` if missing.
- **Per-second velocity scaling** in `mapper.py`: derived by multiplying per-frame pixel velocity by the live inference FPS, which is unstable until ~30 frames have elapsed. Acceptable for prototype; revisit when the game cares about smooth velocity.

### Validated commands

```bash
cd vision-service
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                                     # → 19 passed
python -c "from vision_service import app; \
           app.build_app(app.load_runtime_config(app.REPO_ROOT/'config'/'runtime.yaml'))"
# → builds successfully, logs "model file ... missing — falling back to MockDetector"
```

### What's next (handoff)

1. Drop real `yolov8n-seg.pt` into `models/` and confirm `UltralyticsYOLODetector` loads on Apple Silicon (`device: mps`).
2. Run `python -m vision_service.app` against a real iPhone-as-Continuity-Camera and verify `/health` shows `fps_input ≈ 30`.
3. Open the Unity project and replace `JsonUtility` deserialisation with a parser that handles the jagged `polygon_normalized` array.
4. Once Unity renders polygons, start Phase 2: write a calibration scene + run `tools/calibrate_projector.py` end-to-end.

---

## 2026-05-04 — Phase 0 scaffolding

### Why this entry exists
The project document is a spec, not code. This journal captures the choices made while turning the spec into a runnable repo so the next agent (or human) can pick up without re-deriving them.

### Repository layout
- Followed §13 of `ProjectDocument.md` exactly. The `ios-capture/` folder was intentionally omitted because the iPhone is now used as a Continuity Camera, not a custom-app source.
- `vision-service/` is a standard `src/` layout Python package (`pyproject.toml`, no `setup.py`). Python 3.11 was chosen as the minimum because it matches recent Ultralytics, OpenCV, and PyTorch MPS support on Apple Silicon.

### Vision service architecture
- The service is split into **pure modules** (`schemas`, `postprocess`, `tracking`, `calibration`, `mapper`, `metrics`) and **I/O modules** (`camera_input`, `inference`, `app`). All pure modules are unit-tested and have no OpenCV/Ultralytics import at module load time where avoidable, so tests run on minimal environments.
- `inference.py` defines a `Detector` protocol and ships two implementations:
  - `MockDetector` — deterministic, used by tests and by `app.py` when `inference.enabled: false` or no model file is present. This lets the WebSocket end-to-end loop be exercised without downloading a model.
  - `UltralyticsYOLODetector` — lazy-imports `ultralytics` only when instantiated, so the package is optional at install time.
- The orchestrator in `app.py` runs capture + inference on a background thread (`asyncio.to_thread`) and broadcasts updates over a single WebSocket channel. JSON is dumped via the dataclass-aware encoder in `schemas.py`.

### Coordinate system handling
- Implemented all four spaces from §5 with explicitly named transforms: `camera_pixel_to_projector_pixel`, `projector_pixel_to_normalized_playfield`, `camera_pixel_to_normalized_playfield`, `normalized_playfield_to_unity_world`. The naming convention is enforced by tests on `calibration.py`.
- `calibration.yaml` stores the camera→projector homography directly. The inverse and the playfield rectangle are derived at load time so consumers only deal with one source of truth.

### Tracking & lifecycle
- The first tracker is intentionally simple: greedy IoU+centroid matching with a configurable activation count and lost grace period. This matches §9.4 "Minimum implementation". Upgrading to ByteTrack is left for Phase 4 and gated by measured instability.
- Lifecycle states (`new`, `active`, `lost`, `removed`) are emitted in the game-map message exactly as defined in §7.2. `removed_object_ids` is populated for the frame where an object transitions from `lost` → `removed`, then dropped on subsequent frames.

### Calibration default
- `config/calibration.yaml` ships with an **identity** homography and the playfield set to the full 1920×1080 projector frame. This is intentionally wrong-but-safe: it lets the pipeline run before a real calibration pass, and the `calibration_id` field marks it as `identity_default` so any downstream consumer (or human) immediately sees the placeholder.

### Mapper rules
- Game rules (`config/game_rules.yaml`) follow §4.2.5. Padding is currently a no-op pass-through field (declared in the schema, but the mapper does not yet inflate polygons). When projector-pixel padding is implemented in Phase 2, it must operate after the camera→projector transform — adding it earlier would distort by the homography.

### WebSocket transport
- Single endpoint `ws://127.0.0.1:8765/maps`. The `/debug` endpoint is reserved but not implemented. JSON only — MessagePack/FlatBuffers were deferred per §3.3 ("if JSON becomes a bottleneck"). Latency measurements should drive that decision, not preference.
- `127.0.0.1` binding by default per §19. Override via `runtime.yaml`.

### Unity scaffolding
- C# scripts are written to compile against Unity 2022 LTS with the built-in `System.Net.WebSockets` API and Unity's JSON utility (`Newtonsoft.Json` was avoided so no extra package install is required for the first prototype). They are **scaffolds**, not a complete Unity project — the `.unity` scene, project settings, and package manifest must be created in the Unity Editor.
- `VisionMapClient` parses on a background task and dispatches to the main thread via a thread-safe queue drained in `Update()`, satisfying §16.2.

### Deviations from the spec
1. **No `ios-capture/` folder.** Spec §13 still listed it before the Continuity-Camera change; removed here.
2. **Mock detector by default.** Lets `app.py` start without `ultralytics`, `torch`, or a model file. The spec assumes a model is always loaded; we treat the mock as a development convenience and log a `WARNING` whenever it is used.
3. **`config/logging.yaml` is minimal.** Spec mentions it; we ship a small Python `logging.config.dictConfig` document. Expand when shipping.
4. **Projection-pixel padding not yet applied.** Schema field exists; transform pending Phase 2.

### How to run (Phase 0 mock pipeline)
```bash
cd vision-service
python -m pip install -e ".[dev]"
python -m vision_service.app --config ../config/runtime.yaml
# In another shell:
pytest
```
The service will start with `MockDetector`, broadcasting a synthetic moving polygon on `ws://127.0.0.1:8765/maps`. Connect any WebSocket client to verify the schema.

### Open questions for the next agent
- Confirm the actual Continuity Camera device index on the target Mac (varies by attached cameras). Add to `runtime.yaml` once known.
- Decide whether the Unity client lives inside this repo or in a separate Unity project that consumes `unity-game/Assets/Scripts/` as a package. Current scaffolding assumes the former.
- Choose a model storage strategy before downloading any `.pt` file (Git LFS vs. external download script). `models/README.md` documents the convention but does not enforce it.
