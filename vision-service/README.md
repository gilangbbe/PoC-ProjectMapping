# vision-service

Python service that captures the iPhone-as-Continuity-Camera feed, runs YOLOv8
instance segmentation, transforms detections into normalized playfield
coordinates, and broadcasts a JSON `GameMapUpdate` over WebSocket.

## Quick start

```bash
cd vision-service
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"        # core + tests (runs without OpenCV/YOLO weights)
pip install -e ".[cv,yolo]"    # add OpenCV + Ultralytics for real inference
pytest -q

# Run the orchestrator (defaults to MockDetector if model file missing)
python -m vision_service.app --config ../config/runtime.yaml
```

## Endpoints

| Path           | Type      | Purpose                                |
|----------------|-----------|----------------------------------------|
| `ws://…/maps`  | WebSocket | Game-map updates (broadcast to Unity)  |
| `/health`      | GET       | FPS, latency, calibration id           |
| `/config`      | GET       | Effective runtime config               |
| `/calibration` | GET       | Active calibration descriptor          |

See [`../ProjectDocument.md`](../ProjectDocument.md) §4–§7 for full architecture.

## Tests

```bash
pytest -q
```

Tests run without OpenCV or Ultralytics by exercising the pure-NumPy and
mock-detector code paths.
