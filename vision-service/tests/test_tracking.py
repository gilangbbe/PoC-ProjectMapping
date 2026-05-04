from vision_service.schemas import STATE_ACTIVE, STATE_LOST, STATE_NEW
from vision_service.tracking import Detection, Tracker, TrackerConfig


def _det(x: float, y: float, w: float = 20, h: float = 20, label: str = "book", cls: int = 73) -> Detection:
    poly = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    return Detection(
        class_id=cls,
        class_label=label,
        confidence=0.9,
        bbox=(x, y, w, h),
        polygon_camera_px=poly,
        centroid_camera_px=(x + w / 2, y + h / 2),
        mask_quality=1.0,
        area_camera_px=w * h,
    )


def test_new_object_becomes_active_after_activation_frames():
    tr = Tracker(TrackerConfig(activation_frames=2, lost_grace_frames=2))
    tracks, _ = tr.update([_det(0, 0)])
    assert tracks[0].state == STATE_NEW
    tracks, _ = tr.update([_det(1, 1)])  # IoU stays high
    assert tracks[0].state == STATE_ACTIVE


def test_missing_object_is_lost_then_removed():
    tr = Tracker(TrackerConfig(activation_frames=1, lost_grace_frames=2))
    tr.update([_det(50, 50)])
    tr.update([])           # miss 1
    tracks, removed = tr.update([])  # miss 2
    assert tracks[0].state == STATE_LOST
    assert removed == []
    tracks, removed = tr.update([])  # miss 3 -> exceeds grace
    assert tracks == []
    assert len(removed) == 1


def test_id_is_stable_across_frames():
    tr = Tracker(TrackerConfig(activation_frames=1))
    tracks_a, _ = tr.update([_det(0, 0)])
    tracks_b, _ = tr.update([_det(2, 2)])
    assert tracks_a[0].object_id == tracks_b[0].object_id
