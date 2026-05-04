import numpy as np
import pytest

from vision_service.calibration import Calibration
from vision_service.mapper import GameRule, GameRules, tracks_to_detected_objects
from vision_service.schemas import STATE_ACTIVE
from vision_service.tracking import Detection, Track


def _calib() -> Calibration:
    H = np.eye(3)
    return Calibration(
        calibration_id="t",
        camera_size=(1280, 720),
        projector_size=(1280, 720),
        playfield_polygon_projector_px=[(0, 0), (1280, 0), (1280, 720), (0, 720)],
        H_camera_to_projector=H,
        H_projector_to_camera=H.copy(),
    )


def _rules() -> GameRules:
    return GameRules({
        "book": GameRule(game_type="platform", collider="solid", padding_px=0, min_area_px=0),
        "tiny": GameRule(game_type="obstacle", collider="solid", padding_px=0, min_area_px=10_000),
        "unknown": GameRule(game_type="obstacle", collider="solid", padding_px=0, min_area_px=0),
    })


def _track(label: str = "book", area: float = 400.0) -> Track:
    poly = [(100.0, 100.0), (300.0, 100.0), (300.0, 200.0), (100.0, 200.0)]
    det = Detection(
        class_id=73, class_label=label, confidence=0.9,
        bbox=(100.0, 100.0, 200.0, 100.0),
        polygon_camera_px=poly,
        centroid_camera_px=(200.0, 150.0),
        mask_quality=0.95,
        area_camera_px=area,
    )
    return Track(
        object_id="obj_1",
        detection=det,
        state=STATE_ACTIVE,
        age_frames=10,
        consecutive_hits=10,
        consecutive_misses=0,
        velocity_per_frame=(0.0, 0.0),
    )


def test_polygon_normalized_in_unit_range():
    objs = tracks_to_detected_objects([_track()], _rules(), _calib())
    assert len(objs) == 1
    for x, y in objs[0].polygon_normalized:
        assert 0.0 <= x <= 1.0
        assert 0.0 <= y <= 1.0


def test_min_area_filter_drops_small_detections():
    rules = _rules()
    objs = tracks_to_detected_objects([_track(label="tiny", area=100.0)], rules, _calib())
    assert objs == []


def test_unknown_label_falls_back_to_unknown_rule():
    objs = tracks_to_detected_objects([_track(label="never-defined")], _rules(), _calib())
    assert objs[0].game_type == "obstacle"
