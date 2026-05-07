# Engineering Journal

This document records key design decisions, deviations from [ProjectDocument.md](ProjectDocument.md), and onboarding notes. New entries go at the top with the date.

---

## 2026-05-07 — Phase 4: aggressive noise reduction, continuous-drop mechanic, and build-FPS parity

### Why this entry exists

Three pieces of operator feedback after Phase 3 shipped:

1. *"The shape is so noisy. Sometimes it turns chaotic each frame."*
   Chaikin + per-vertex EMA + DP simplification helped, but a perceptible
   per-frame ripple remained — and on bad lighting frames the polygon
   could still degenerate for a frame or two before the smoothing caught
   up.
2. *"Mechanic change: the ball drops in intervals, the round ends only
   when the player makes the ball touch the spot. During the drop phase
   keep the interaction dynamic — the player can move the object or make
   that object apply physics to the ball while the balls drop. Also
   introduce random obstacles."*
3. *"FPS in the built player is much worse than in the Unity editor."*

This entry covers the response to all three.

### Vision-side: temporal mask voting (the dominant noise filter)

Hypothesis: the contour smoothing fights symptoms, not the cause. The
*binary mask itself* flickers from one frame to the next — pixels near
threshold cross back and forth, especially under projector light. Once
that mask is unstable, no amount of polygon-level smoothing can fully
recover, because the contour vertex *count* changes between frames.

Fix: a ring buffer of the most recent `temporal_window` binary masks in
[BackgroundSubtractionDetector](vision-service/src/vision_service/inference.py).
A pixel is only emitted as foreground if it crossed the threshold in at
least `temporal_min_votes` of those frames. Defaults: window=5,
min_votes=3. With these, a single bright noise frame is voted out
entirely; a real object that just appeared takes 3 frames to "lock in"
(matches `object_activation_frames=3` in the tracker, which is also
bumped). This is dramatically more effective than morphology because
it explicitly buys stability with latency, and the trade is tunable.

### Vision-side: tracker stability gate

Added in [tracking.py](vision-service/src/vision_service/tracking.py):
when an update's centroid jump is below `stability_centroid_px` AND the
area change is within `stability_area_ratio`, the EMA blend factor is
multiplied by `stability_quiet_alpha_scale` (default 0.25). Effect: a
stationary object's smoothed outline freezes hard instead of rippling
on noise. A real motion exceeds the gate and the polygon tracks it at
the configured alpha.

Defaults retuned (and surfaced in `runtime.yaml`):

| Knob | Old | New | Rationale |
|---|---|---|---|
| `polygon_ema_alpha` | 0.4 | 0.2 | More damping on the regular path |
| `object_activation_frames` | 2 | 3 | Reject 1–2-frame transients |
| `object_lost_grace_frames` | 5 | 8 | Don't drop on a single bad frame |
| `min_area_px` | 800 | 1500 | Throw away small noise blobs |
| `polygon_epsilon_ratio` | 0.01 | 0.015 | Slightly coarser polygons → fewer floppy edges |
| `stability_centroid_px` | — | 6.0 | New stability gate |
| `stability_area_ratio` | — | 0.10 | New stability gate |
| `stability_quiet_alpha_scale` | — | 0.25 | New stability gate |
| `bg.temporal_window` | — | 5 | New mask voting |
| `bg.temporal_min_votes` | — | 3 | New mask voting |

### Unity: continuous-drop mechanic + obstacles

`GamePhaseController` was reworked. The `Drop` phase is renamed to
`Play` and behaves very differently:

* The ball is **respawned on a fixed `dropIntervalSeconds`** (default
  2.5 s) and **also auto-respawned when it leaves the playfield**, so
  the player isn't stuck waiting after a near-miss rolls off the table.
* The round **only ends when the ball enters the target**. There is a
  generous `playMaxSeconds` safety cap (60 s) recorded as a MISS.
* Live colliders **stay updating** during Play (`freezeUpdates = false`)
  so the player can keep nudging real objects to redirect the ball.
  This is the key shift from Phase 3 where the level was snapshotted at
  the start of Drop.
* A new `ObstacleSpawner` MonoBehaviour spawns N (default 3) static
  circular obstacles in the middle band of the playfield at the start
  of Play, picked by a new `PlayfieldRandomizer.PickObstacles(...)`
  helper that respects the ball/target spawn margins.

Loose coupling preserved: the vision service knows nothing about
obstacles or rounds; it just keeps emitting platforms. The new gameplay
loop lives entirely in `GamePhaseController` + `ObstacleSpawner`.

`config/game_rules.yaml memory_drop` reflects the new params:
`drop_interval_seconds`, `play_max_seconds`, `obstacle_count`,
`obstacle_radius_normalized`. The old `drop_timeout_seconds` is gone.

### Unity: build-vs-editor FPS parity

Two causes investigated:

1. **Per-frame allocations in the hot path.** `DynamicColliderManager`
   was creating a fresh `HashSet<string>`, `List<string>`, and `Vector2[]`
   every map update — fine in editor (mono GC absorbs it) but visibly
   stuttery in IL2CPP builds. Replaced with reusable scratch buffers
   and a single trim-array per polygon length. Switched
   `PolygonCollider2D.points = pts` (which copies) to `SetPath(0, ...)`
   on a cached array.
2. **Default Player Settings**. Builds run with VSync on by default and
   no `Application.targetFrameRate`, so on a 60 Hz panel the player is
   capped at 60 fps regardless of how fast the simulation actually runs;
   on macOS, App Nap can throttle a backgrounded build to ~30 fps.
   Added a tiny `RuntimePerf` MonoBehaviour that, on `Awake`, sets
   `vSyncCount=0`, `targetFrameRate=120`,
   `Screen.sleepTimeout=NeverSleep`, and `Time.fixedDeltaTime=0.02`.
   Documented in `unity-game/README.md` how to attach it once in the
   scene.

### Tests

* New: `tests/test_noise_reduction.py` — verifies single-frame flicker is
  voted out, persistent objects survive the vote, and the stability
  gate dampens stationary updates while letting real motion through.
* Updated: existing `test_background_subtraction.py` cases pass
  `temporal_window=1` to opt out of voting, since they are
  single-frame fixtures.
* Total: 47 tests passing on the project's `vision-service/.venv`.

### What we explicitly did not do

* **No statistical background model (MOG2/KNN).** Mask voting + the
  stationary stability gate already kill the visible noise; a learned
  background model would also drift the platforms into the background
  if the player held still, which the current mechanic relies on.
* **No per-track polygon-IoU change gate.** The stability gate's
  centroid + area heuristic is cheaper and covers the same case
  (stationary object, frame-to-frame ripple). We can revisit if a
  partially-occluded object turns out to be a real failure mode.
* **No IL2CPP forced switch** — that's a Player Settings question for
  the operator, not something we want to enshrine in code yet.

### Next

* Capture a fresh background plate after the next room-light change and
  re-tune `fg_threshold` if needed.
* If the obstacle layout proves too crowded at obstacle_count=3, the
  knob is in `game_rules.yaml`.
* Profile the built player with the in-editor profiler attached
  remotely once the noise complaint is verified resolved on the
  physical setup.

---

## 2026-05-06 — Phase 3: polygon smoothing + Memory Drop polish

### Why this entry exists

Phase 2 played end-to-end on the desk (no projector yet, but full
state-machine round works). The single piece of operator feedback was
*"the polygons are noisy — they shimmer frame-to-frame"*. That's the
first thing Phase 3 fixes; the rest is the standard Memory Drop polish
(score, difficulty, win/miss feedback).

### Polygon smoothing (vision-side)

Two complementary stages, both off-by-default-friendly (set to 0/1.0 to
disable). Both shipped behind config knobs in `runtime.yaml`:

1. **Spatial smoothing** — `chaikin_smooth(points, iterations)` in
   [vision-service/src/vision_service/postprocess.py](vision-service/src/vision_service/postprocess.py).
   Chaikin's corner-cutting algorithm: each iteration replaces every
   vertex with two new vertices at 1/4 and 3/4 along the adjacent edges.
   Two iterations remove every visible jaggy on the synthetic test
   square while shrinking area by ~16% (corners are cut). Applied
   inside `filter_polygon` so every detector benefits.
2. **Temporal smoothing** — per-vertex EMA in `Tracker._update_matched`
   in [vision-service/src/vision_service/tracking.py](vision-service/src/vision_service/tracking.py).
   The catch is that two snapshots of the same object usually have
   different vertex counts, so I added `resample_polygon(points, n)`
   that walks the perimeter and samples `n` evenly-spaced points. Then
   the new and old polygons are blended at every vertex with
   `blended = (1-α)·old + α·new`. `α = 0.4` is a noticeably calmer
   outline without visible lag; `α = 1.0` disables smoothing.

Both knobs live under `postprocess:` in
[config/runtime.yaml](config/runtime.yaml) — `chaikin_iterations`,
`polygon_ema_alpha`, `polygon_resample_points`. They're read by
`Pipeline.__init__` in [vision-service/src/vision_service/app.py](vision-service/src/vision_service/app.py)
and passed into `build_detector` (so all three detector backends use
the same Chaikin setting) and `Tracker` (for the EMA).

### Memory Drop polish (Unity-side)

- New: [ScoreKeeper.cs](unity-game/Assets/Scripts/ScoreKeeper.cs) — round
  number, wins, misses, current/best streak. `R` resets during Idle.
- New: [DifficultyProgression.cs](unity-game/Assets/Scripts/DifficultyProgression.cs)
  — pure function of the round number. `memorize_seconds`, `build_seconds`
  decay; `min_distance_normalized` grows. All three are clamped to
  configurable floors/ceilings so the puzzle stays solvable.
- New: [ResultFlash.cs](unity-game/Assets/Scripts/ResultFlash.cs) —
  full-screen IMGUI green/red flash on WIN/MISS, fades over `0.6 s`.
- Modified: [TargetZone.cs](unity-game/Assets/Scripts/TargetZone.cs) — sin-driven
  scale pulse on the sprite while it's visible.
- Modified: [BallController.cs](unity-game/Assets/Scripts/BallController.cs) —
  optional `TrailRenderer` reference; cleared on respawn, enabled at
  Drop, disabled when hidden.
- Modified: [GameHud.cs](unity-game/Assets/Scripts/GameHud.cs) — top-right
  score block (round + W/M + streak/best); reset hint while Idle.
- Modified: [GamePhaseController.cs](unity-game/Assets/Scripts/GamePhaseController.cs)
  — calls `scoreKeeper.BeginRound()` at Memorize start, applies
  `DifficultyProgression` if assigned, calls `RecordWin/RecordMiss`
  and `resultFlash.Play(win)` at Result start.

### Tests

- New: [vision-service/tests/test_polygon_smoothing.py](vision-service/tests/test_polygon_smoothing.py)
  — 11 tests covering Chaikin (vertex count, identity at 0
  iterations, area preservation, edge-length convergence on jagged
  input), `resample_polygon` (count, on-perimeter, short-input
  fallback), `filter_polygon` integration with Chaikin, and tracker
  EMA at α=0.5 and α=1.0.
- All vision-service tests pass: `42 passed in 2.86 s` (was 31).

### Validated

```bash
cd vision-service && .venv/bin/python -m pytest
# → 42 passed
```

### Deferred to operator (hardware)

- Play a 5-round session on the desk and confirm the difficulty curve
  feels right. Tweak `DifficultyProgression` defaults if not.
- Drop in audio assets and wire `AudioSource` clips for spawn/win/miss.
- Calibration/debug toggle in-game (extend `DebugOverlay.cs` to be
  hideable).

### Why I held this line

- Tempting alternative: replace Chaikin with `cv2.approxPolyDP` at a
  larger epsilon. Rejected — DP simplification removes vertices but
  *keeps* whatever sharp corners remain, so the visible jaggies
  persist; Chaikin actually rounds them. We do both: DP first to drop
  redundant vertices, then Chaikin to soften corners.
- Tempting alternative: do the temporal EMA in screen-space inside
  Unity. Rejected — Unity already has the burden of `JsonUtility`
  parsing on the main thread; doing the smoothing on the Python side
  also means *every* consumer of the WebSocket stream gets the calmer
  output for free.
- Tempting alternative: persist scores to disk. Rejected — the
  prototype is a single-session demo; PlayerPrefs would be the right
  call later, but adding it now is scope creep.

---

## 2026-05-05 (later) — Reverted default backend to YOLO (class-agnostic)

### Why

Earlier today I made YOLO opt-in and shipped background subtraction as the
default. The user pushed back: subtraction needs a static camera + a captured
reference plate + stable lighting, none of which match the *"play on whatever
surface, just drop the ball"* vision for Memory Drop. ML segmentation is
flexible across surfaces and lighting; a NumPy-only diff is not. The right
move is to **keep the ML model** and **drop only the per-class semantics**,
not the model itself.

### Change in one sentence

YOLO is the default detector again, but it now runs **class-agnostic**: every
detected instance mask is relabelled `platform` before leaving the inference
layer.

### Touched

- [vision-service/src/vision_service/inference.py](vision-service/src/vision_service/inference.py) — `InferenceConfig.backend` default flipped to `"yolo"`; `build_detector` default backend string is now `"yolo"`; module + `UltralyticsYOLODetector` docstrings rewritten so the YOLO path is described as the primary backend running in class-agnostic mode. The actual class-collapse logic was already in place from the earlier pivot (`class_id = PLATFORM_CLASS_ID, class_label = PLATFORM_LABEL`).
- [config/runtime.yaml](config/runtime.yaml) — `inference.backend: "yolo"`; reordered comment block so YOLO is described first.
- [ProjectDocument.md](ProjectDocument.md) — §1 overview, §3 stack table, §3 architecture summary, §4.2.2 Vision Inference Service, §8.1 Detection Strategy, §8.2 Segmentation Classes all rewritten so YOLO is presented as the default and background subtraction as a fallback.
- [Roadmap.md](Roadmap.md) — Workstream B retitled "Class-agnostic YOLO segmentation (+ background-subtraction fallback)" with item ordering updated.
- [unity-game/README.md](unity-game/README.md) — backend note updated.

### Validated

```bash
cd vision-service && .venv/bin/python -m pytest
# → 31 passed (no regressions; all background-subtraction tests still pass
#   because they pass `backend="background_subtraction"` explicitly)
```

### Notes for the operator

- The default backend now requires `pip install -e ".[yolo]"` and a weights
  file at `models/yolov8n-seg.pt`. If either is missing, the service logs a
  warning and falls back to `MockDetector` automatically — no crash.
- `tools/capture_background.py` is no longer required for the default flow;
  it's only needed if the operator chooses `backend: "background_subtraction"`.
- The wire schema is unchanged. Unity still receives `class_label = "platform"`,
  same as before.

### Why I held this line

- Tempting alternative: keep both backends "default" and pick based on
  whether weights are present. Rejected — implicit backend selection is the
  kind of thing that bites you at 2 a.m. on a demo. The choice is one
  config line.
- Tempting alternative: keep YOLO's original COCO labels and remap in
  `mapper.py`. Rejected — the wire payload should describe what the system
  actually distinguishes; today that's "platform vs nothing".

---

## 2026-05-05 — Phase 2 kicked off: Memory Drop pivot + foreground segmentation

### Why this entry exists

The product brief changed before Phase 2 started: instead of a class-aware
"projected arena" game, the first game is now **Memory Drop**, a single-ball
single-target physics puzzle where the player physically arranges real-world
objects to guide a virtual ball into a designated spot. Class-level recognition
is no longer needed; the only question the vision pipeline has to answer is
"foreground vs background". This entry captures the architectural reshape.

### Game concept (full version in ProjectDocument §11.1)

`Idle → Memorize → Build → Drop → Result → Idle`. Ball + target spawn at
random and are shown briefly, then hidden while the player has ~15 s to
build a real platform/ramp. When the timer ends, a `Rigidbody2D` ball is
dropped from the memorized position and must land in the target trigger zone.

### Architectural changes

- **Vision detector becomes pluggable, default = background subtraction.**
  Added `inference.backend` selector to `runtime.yaml` with three values:
  `background_subtraction` (new default), `yolo` (kept for future class-aware
  games), `mock` (tests, headless CI). The Memory Drop game runs entirely on
  the new backend; YOLO is opt-in.
- **`BackgroundSubtractionDetector`** in `vision_service.inference` does
  grayscale-diff-against-pinned-reference, morphological cleanup, contour →
  polygon, and emits one `platform` detection per surviving region. Pure
  OpenCV / NumPy with a pure-NumPy fallback path that works without OpenCV
  (sufficient for unit tests).
- **Reference frame lifecycle.** A new `tools/capture_background.py` writes
  one warmed-up frame from the iPhone camera to
  `models/background_reference.png`. The service loads it at startup; if it
  is missing the service falls back to `MockDetector` and reports the
  reason on `/health`.
- **`game_rules.yaml` collapsed to a single `platform` rule** (plus the
  required `unknown` fallback). The dispatch table is intentionally kept in
  config rather than hard-coded so a future game can bring back per-class
  behaviour with one YAML edit.
- **Schema unchanged.** `class_label` is still in the wire format — the
  default backend just always emits `"platform"` with `class_id = 0`. This
  means **the Unity `GameMapState`/`DynamicColliderManager` from Phase 1
  works as-is**; no schema bump.
- **State machine lives in Unity.** The vision service stays stateless w.r.t.
  game phases. Unity's `GamePhaseController` drives the round and toggles
  `DynamicColliderManager.freezeUpdates = true` for the duration of the Drop
  phase so the ball sees a stable level even if the camera flickers.

### What shipped (software-only)

Vision side:

- `vision_service.inference` — added `BackgroundSubtractionDetector`,
  `BackgroundSubtractionConfig`, `load_reference_image`, `PLATFORM_LABEL`
  constant. Updated `MockDetector` to emit `platform` so tests against the
  default rules don't need fixture-only labels.
- `vision_service.app` — wires the new background-subtraction config block.
- `tests/test_background_subtraction.py` — 9 new tests covering empty diff,
  rectangle detection, two-region detection, sub-threshold ignore,
  resolution mismatch, `.npy` reference loading, and all three factory paths
  (mock / background-subtraction / fallback).
- `tools/capture_background.py` — single-shot reference frame capture with
  configurable warmup count.
- `tests/test_integration_websocket.py` — added a `_wait_for_camera_warmup`
  helper. The pre-existing FPS check was failing on Macs with a real camera
  attached because the OS takes ~3 s to deliver the first frame; the test
  now polls `/health` until `camera_connected` before measuring throughput.

Unity side:

- `GamePhaseController.cs` — full state machine. Owns timing, transitions,
  and the win/miss decision.
- `BallController.cs` — Rigidbody2D circle; physics inactive until
  `SpawnForDrop()` is called at the start of Drop.
- `TargetZone.cs` — trigger collider; fires `OnBallEntered` once per round.
- `PlayfieldRandomizer.cs` — sampled spawn positions with a min-distance
  constraint and an optional RNG seed for reproducible rounds.
- `DynamicColliderManager.cs` — added `freezeUpdates` flag.
- `GameHud.cs` — IMGUI overlay showing phase, countdown, last result.

Config:

- `runtime.yaml` — new `inference.backend` selector and
  `inference.background_subtraction` block.
- `game_rules.yaml` — collapsed to `platform` + `unknown`; added a
  `memory_drop` block with all round timings and spawn parameters in one
  place. Bumped `version` to 2 (the schema is a strict superset; old
  consumers still work).

### Validated

```bash
cd vision-service && .venv/bin/python -m pytest
# → 31 passed in ~5 s (was 22; +9 background-subtraction tests, +0 regressions)
```

### Deferred to operator (hardware)

- Capture a real background plate via `python tools/capture_background.py`
  with the projector showing its idle background and the playfield empty.
- Run `tools/calibrate_projector.py` end-to-end on the rig and confirm
  reprojection error < 8 px.
- Drop the four new MonoBehaviours into the Unity scene, wire references in
  the inspector, and play a full round to confirm WIN/MISS works.

### Why I held this line

- Tempting alternative: send `game_phase` as part of the WebSocket payload so
  the vision side could optimise (e.g. stop detecting during Drop). Rejected
  for now — the loose coupling between vision and game logic is one of the
  reasons Phase 1 stayed boring and reliable. Unity owns game state; vision
  owns perception. Revisit if Drop-phase CPU cost actually matters.
- Tempting alternative: fully delete the YOLO backend. Rejected — keeping it
  available behind a config switch costs nothing and preserves the door for
  class-aware games later.
- Tempting alternative: keep `class_label = "book"` and rely on `mapper.py`
  to remap. Rejected — emitting `"platform"` from the detector keeps the
  wire payload truthful about what the system actually distinguishes.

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
