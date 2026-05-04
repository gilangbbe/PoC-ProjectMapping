# Data contracts

Authoritative source: [`../ProjectDocument.md`](../ProjectDocument.md) §7.

Wire format example (abbreviated):

```json
{
  "schema_version": 1,
  "map_id": "map_000123",
  "frame_id": 4567,
  "timestamp_ms": 1730000000000,
  "source": {"camera_width": 1280, "camera_height": 720,
             "projector_width": 1920, "projector_height": 1080},
  "latency": {"capture_to_receive_ms": 8.4, "inference_ms": 24.1,
              "postprocess_ms": 1.2, "total_estimated_ms": 33.7},
  "objects": [
    {
      "object_id": "obj_42",
      "class_id": 73,
      "class_label": "book",
      "game_type": "platform",
      "confidence": 0.91,
      "state": "active",
      "collider": "solid",
      "bbox_camera_px": [120, 240, 200, 90],
      "centroid_normalized": [0.45, 0.51],
      "polygon_normalized": [[0.40, 0.46], [0.50, 0.46],
                             [0.50, 0.56], [0.40, 0.56]],
      "velocity_normalized_per_s": [0.0, 0.0],
      "age_frames": 87,
      "metadata": {"area_camera_px": 18000.0, "mask_quality": 0.93}
    }
  ],
  "removed_object_ids": [],
  "debug": {"model_name": "ultralytics-yolo", "calibration_id": "calibration_…"}
}
```

`state` is one of `new | active | lost | removed`. See
`vision_service.schemas` for the canonical Python definition and
`unity-game/Assets/Scripts/GameMapState.cs` for the C# mirror.
