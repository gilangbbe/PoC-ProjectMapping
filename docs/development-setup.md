# Development setup

## Prerequisites

- macOS Ventura 13+ on Apple Silicon
- iPhone running iOS 16+ (acts as Continuity Camera)
- Python 3.11+
- Unity 2022 LTS

## First-time setup

```bash
git clone <this-repo>
cd PoC-ProjectMapping/vision-service
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"             # tests pass without OpenCV
pip install -e ".[cv,yolo]"         # full inference path
pytest -q                            # should report all green

# (Optional) download YOLOv8n-seg weights into ../models/yolov8n-seg.pt
```

## Running the pipeline

```bash
# terminal 1 — vision service
source vision-service/.venv/bin/activate
python -m vision_service.app --config config/runtime.yaml

# terminal 2 — health check
python tools/benchmark_latency.py
```

Open the Unity scene from `unity-game/` and press Play to consume the stream.
