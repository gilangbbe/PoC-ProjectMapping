# unity-game

Unity 2022 LTS project consuming the vision-service WebSocket stream.

## Scripts

| File | Role |
|------|------|
| `Assets/Scripts/VisionMapClient.cs` | Connects to `ws://127.0.0.1:8765/maps`, parses JSON on a background task, drains latest update on the main thread |
| `Assets/Scripts/GameMapState.cs` | Holds the most recent map snapshot and indexed object lookup |
| `Assets/Scripts/DynamicColliderManager.cs` | Pools `PolygonCollider2D` per object; create / update / destroy on lifecycle |
| `Assets/Scripts/ProjectionCalibrationView.cs` | Renders calibration grid + 4 corner markers |

## Setup

1. Open the folder as a Unity project (2022 LTS).
2. Create an empty scene with: `GameMapState`, `VisionMapClient`,
   `DynamicColliderManager`. Wire them in the inspector.
3. Run the vision service first, then press Play.

> **Note:** `JsonUtility` cannot deserialise jagged arrays such as
> `polygon_normalized: float[][]`. If you ship to production, swap to
> `Newtonsoft.Json` or write a small custom parser. The current scaffold
> compiles but the polygon array will be `null` when parsed by `JsonUtility`.
