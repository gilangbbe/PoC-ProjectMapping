# models/

Drop YOLOv8 segmentation weights here. The default config expects
`yolov8n-seg.pt`, downloadable from the
[Ultralytics releases](https://github.com/ultralytics/assets/releases).

The vision service falls back to the deterministic `MockDetector` when this
file is missing — so you can run the full WebSocket pipeline without weights.
