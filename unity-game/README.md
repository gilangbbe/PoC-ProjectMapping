# unity-game

Unity 2022 LTS project consuming the vision-service WebSocket stream.

The first game is **Memory Drop** — see [`ProjectDocument.md §11`](../ProjectDocument.md)
for the design.

## Scripts

### Vision transport
| File | Role |
|------|------|
| `Assets/Scripts/VisionMapClient.cs` | Connects to `ws://127.0.0.1:8765/maps`, parses JSON on a background task, drains latest update on the main thread |
| `Assets/Scripts/GameMapState.cs` | Holds the most recent map snapshot and indexed object lookup |
| `Assets/Scripts/DynamicColliderManager.cs` | Pools `PolygonCollider2D` per detected platform. `freezeUpdates` is flipped to `true` during the Drop phase so the level is stable for physics |
| `Assets/Scripts/ProjectionCalibrationView.cs` | Renders calibration grid + 4 corner markers |
| `Assets/Scripts/DebugOverlay.cs` | IMGUI HUD for FPS / latency / object count |

### Memory Drop game loop (Phase 2)
| File | Role |
|------|------|
| `Assets/Scripts/GamePhaseController.cs` | Idle → Memorize → Build → **Play** → Result state machine. **Phase 4**: Drop renamed to Play; ball respawns on `dropIntervalSeconds`; round only ends on target hit (or `playMaxSeconds` safety cap). Live colliders stay updating during Play. |
| `Assets/Scripts/PlayfieldRandomizer.cs` | Randomly picks ball-spawn + target positions in normalized playfield coords. **Phase 4**: also picks obstacle positions in the middle band. |
| `Assets/Scripts/BallController.cs` | `Rigidbody2D` ball; physics activated only at the start of Play. Optional `TrailRenderer` hook. **Phase 4**: `RespawnAtMemorizedPosition` + `IsOutOfPlayfield` for continuous drops. |
| `Assets/Scripts/TargetZone.cs` | Trigger collider that detects the ball entering during Play. Pulses while visible. |
| `Assets/Scripts/GameHud.cs` | IMGUI overlay showing current phase, countdown, last result, score block |

### Memory Drop polish (Phase 3)
| File | Role |
|------|------|
| `Assets/Scripts/ScoreKeeper.cs` | Round counter + wins/misses + current/best streak. Press `R` during Idle to reset. |
| `Assets/Scripts/DifficultyProgression.cs` | Per-round decay of memorize/build durations; per-round growth of minimum ball↔target distance |
| `Assets/Scripts/ResultFlash.cs` | Full-screen green/red flash on WIN/MISS, fades out over ~0.6 s |

### Continuous drop + performance (Phase 4)
| File | Role |
|------|------|
| `Assets/Scripts/ObstacleSpawner.cs` | Pooled static circular obstacles spawned at the start of Play to add difficulty |
| `Assets/Scripts/RuntimePerf.cs` | Forces `vSyncCount=0`, `targetFrameRate=120`, `Screen.sleepTimeout=NeverSleep`, `Time.fixedDeltaTime=0.02` so a built player matches the editor's frame rate |

## Scene setup (Memory Drop)

1. Open the folder as a Unity project (2022 LTS).
2. Create an empty scene with these GameObjects:
   - **VisionPipeline** — attach `GameMapState`, `VisionMapClient`, `DynamicColliderManager`. Wire `state` references between them.
   - **Ball** — attach `Rigidbody2D` (Dynamic, gravity scale 1), `CircleCollider2D`, `SpriteRenderer`, `BallController`.
   - **Target** — attach `CircleCollider2D` (Is Trigger), `SpriteRenderer`, `TargetZone`.
   - **GameDirector** — attach `PlayfieldRandomizer`, `GamePhaseController`, `GameHud`. Wire all references.
3. Configure 2D physics gravity in `Edit → Project Settings → Physics 2D` (default `(0, -9.81)` is fine; flip Y if your projector is mounted upside-down).
4. Run the vision service first (`python -m vision_service.app`), then press **Play** in Unity. Press **Space** to start a round.

### Phase 3 polish wiring (optional but recommended)

5. Add a **GameDirector** child object **ScoreKeeper** with the `ScoreKeeper` component, and **DifficultyProgression** with that component.
6. Add a child **ResultFlash** with the `ResultFlash` component.
7. On **GameDirector → GamePhaseController**, drag `ScoreKeeper`, `DifficultyProgression`, and `ResultFlash` into the matching inspector slots.
8. On **GameDirector → GameHud**, drag `ScoreKeeper` into the `Score Keeper` slot.
9. Optionally add a `TrailRenderer` to **Ball**, then drag it into `BallController.trail`.

### Phase 4 wiring (continuous drop + obstacles + perf)

10. Add a **GameDirector** child object **ObstacleSpawner** with the `ObstacleSpawner` component. Assign a small filled-circle `Sprite` to `Obstacle Sprite` and pick a contrasting `Obstacle Color` (default orange).
11. On **GameDirector → GamePhaseController**, drag the `ObstacleSpawner` into the `Obstacle Spawner` slot. Set `Obstacle Count` (default 3), `Drop Interval Seconds` (default 2.5), and `Play Max Seconds` (default 60).
12. Add a top-level **PerfManager** GameObject and attach `RuntimePerf`. Defaults are good for the projector rig; adjust `Target Frame Rate` if your monitor is 60 Hz.

## Build performance

If a built player feels slower than the editor:

1. Confirm `RuntimePerf` is in the scene (it disables vsync and raises the frame-rate cap at runtime).
2. In `Edit → Project Settings → Player`:
   - Set **Run In Background** to **true** (so projector use isn't throttled by App Nap on macOS).
   - Set **Scripting Backend** to **IL2CPP** for the standalone target — slower to build but faster physics + GC than Mono.
   - Disable **Auto Graphics API** and pin to **Metal** on macOS for predictable timings.
3. In `Edit → Project Settings → Quality`:
   - Set **VSync Count** to **Don't Sync** (this is also enforced by `RuntimePerf` at runtime, but keeping the project setting matched avoids surprises).
4. Profile the running build with `Window → Analysis → Profiler` set to **Standalone Player** (autoconnect) — the per-frame allocations in `DynamicColliderManager` are the most likely regression hot-spot if it ever creeps back.

## Notes

- `polygon_normalized_flat` (a flat `float[]`) is the field Unity actually
  reads — `JsonUtility` cannot deserialise jagged arrays. The nested
  `polygon_normalized` is still in the wire format for tooling.
- During the Play phase, `DynamicColliderManager` keeps updating colliders
  live so the player can keep nudging real objects to redirect the ball
  (Phase 4 mechanic). The `freezeUpdates` flag is still in the API for
  any future game that wants a snapshotted level.
- Memory Drop only needs foreground vs background segmentation, but the
  vision service ships YOLOv8-seg as the **default** backend run in a
  class-agnostic mode (every detected mask is relabelled `platform`). This
  keeps the game playable on arbitrary surfaces without curating a class
  list. A pure-CPU `background_subtraction` backend is available as a
  fallback for environments without GPU/MPS — switch via
  `inference.backend` in `config/runtime.yaml` and capture a reference
  plate first via `python tools/capture_background.py`.
