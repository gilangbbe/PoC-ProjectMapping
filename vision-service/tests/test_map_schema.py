import json

import pytest

from vision_service.schemas import (
    DetectedObject,
    GameMapUpdate,
    LatencyInfo,
    SCHEMA_VERSION,
    STATE_ACTIVE,
    SourceInfo,
    dumps,
)


def _sample_object() -> DetectedObject:
    return DetectedObject(
        object_id="obj_1",
        class_id=73,
        class_label="book",
        game_type="platform",
        confidence=0.9,
        state=STATE_ACTIVE,
        collider="solid",
        bbox_camera_px=[10, 20, 30, 40],
        centroid_normalized=[0.5, 0.5],
        polygon_normalized=[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
        velocity_normalized_per_s=[0.0, 0.0],
        age_frames=12,
        metadata={"area_camera_px": 1200.0, "mask_quality": 0.8},
    )


def test_invalid_state_raises():
    with pytest.raises(ValueError):
        DetectedObject(
            object_id="x", class_id=0, class_label="x", game_type="x",
            confidence=0.0, state="bogus", collider="solid",
            bbox_camera_px=[0, 0, 1, 1], centroid_normalized=[0.0, 0.0],
            polygon_normalized=[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]],
        )


def test_dumps_produces_required_keys():
    upd = GameMapUpdate(
        map_id="map_1", frame_id=10, timestamp_ms=12345,
        source=SourceInfo(1280, 720, 1920, 1080),
        latency=LatencyInfo(),
        objects=[_sample_object()],
    )
    payload = json.loads(dumps(upd))
    assert payload["schema_version"] == SCHEMA_VERSION
    for key in ("map_id", "frame_id", "timestamp_ms", "source",
                "latency", "objects", "removed_object_ids", "debug"):
        assert key in payload
    obj = payload["objects"][0]
    for key in ("object_id", "class_id", "class_label", "game_type",
                "confidence", "state", "collider", "bbox_camera_px",
                "centroid_normalized", "polygon_normalized",
                "velocity_normalized_per_s", "age_frames", "metadata"):
        assert key in obj
