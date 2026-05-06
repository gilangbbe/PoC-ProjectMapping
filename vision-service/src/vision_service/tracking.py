"""Object tracking with simple lifecycle states (ProjectDocument §7.2, §9.4).

Greedy IoU + centroid matching, per-object age/lost counters, and stable IDs.
This is intentionally minimal — upgrade paths (Kalman, ByteTrack) are noted in
Journal.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count
from typing import Iterable

from .schemas import STATE_ACTIVE, STATE_LOST, STATE_NEW, STATE_REMOVED
from .postprocess import resample_polygon


BBox = tuple[float, float, float, float]  # x, y, w, h


@dataclass
class TrackerConfig:
    iou_match_threshold: float = 0.3
    activation_frames: int = 2
    lost_grace_frames: int = 5
    # Exponential-moving-average factor for per-vertex temporal smoothing of
    # the contour. 1.0 disables smoothing (use the raw detection); 0.0 freezes
    # the polygon at its first observation. 0.4 gives a noticeably calmer
    # outline without adding visible lag.
    polygon_ema_alpha: float = 0.4
    # Number of samples used when resampling polygons to a common length
    # before EMA. Higher = smoother edges, slightly more CPU. 64 is plenty
    # for objects rendered at projector resolution.
    polygon_resample_points: int = 64


@dataclass
class Detection:
    class_id: int
    class_label: str
    confidence: float
    bbox: BBox                              # camera pixels
    polygon_camera_px: list[tuple[float, float]]
    centroid_camera_px: tuple[float, float]
    mask_quality: float = 1.0
    area_camera_px: float = 0.0


@dataclass
class Track:
    object_id: str
    detection: Detection
    state: str = STATE_NEW
    age_frames: int = 0
    consecutive_hits: int = 0
    consecutive_misses: int = 0
    last_centroid: tuple[float, float] = (0.0, 0.0)
    velocity_per_frame: tuple[float, float] = (0.0, 0.0)
    pending_removal: bool = False           # signals "removed_object_ids" emit


def _iou(a: BBox, b: BBox) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix1 = max(ax, bx)
    iy1 = max(ay, by)
    ix2 = min(ax + aw, bx + bw)
    iy2 = min(ay + ah, by + bh)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    union = aw * ah + bw * bh - inter
    if union <= 0:
        return 0.0
    return inter / union


class Tracker:
    def __init__(self, config: TrackerConfig | None = None) -> None:
        self.config = config or TrackerConfig()
        self._tracks: dict[str, Track] = {}
        self._ids = (f"obj_{i}" for i in count(1))

    @property
    def tracks(self) -> dict[str, Track]:
        return self._tracks

    # ------------------------------------------------------------------
    def update(self, detections: Iterable[Detection]) -> tuple[list[Track], list[str]]:
        """Match new detections, advance lifecycle, return (active_tracks, removed_ids)."""
        detections = list(detections)
        unmatched_track_ids = set(self._tracks.keys())
        unmatched_det_idx = set(range(len(detections)))

        # Greedy match: best-IoU first
        candidates = []
        for tid, track in self._tracks.items():
            for di, det in enumerate(detections):
                iou = _iou(track.detection.bbox, det.bbox)
                if iou >= self.config.iou_match_threshold:
                    candidates.append((iou, tid, di))
        candidates.sort(reverse=True)

        for _iou_val, tid, di in candidates:
            if tid in unmatched_track_ids and di in unmatched_det_idx:
                self._update_matched(self._tracks[tid], detections[di])
                unmatched_track_ids.discard(tid)
                unmatched_det_idx.discard(di)

        # Unmatched detections -> new tracks
        for di in unmatched_det_idx:
            self._create_track(detections[di])

        # Unmatched tracks -> miss
        removed_ids: list[str] = []
        for tid in list(unmatched_track_ids):
            track = self._tracks[tid]
            track.consecutive_hits = 0
            track.consecutive_misses += 1
            track.age_frames += 1
            if track.consecutive_misses > self.config.lost_grace_frames:
                track.state = STATE_REMOVED
                removed_ids.append(tid)
                del self._tracks[tid]
            else:
                track.state = STATE_LOST

        return list(self._tracks.values()), removed_ids

    # ------------------------------------------------------------------
    def _create_track(self, det: Detection) -> Track:
        oid = next(self._ids)
        # Initialise smoothed polygon to a resampled copy of the first
        # observation so subsequent EMA updates can blend vertex-by-vertex.
        n = self.config.polygon_resample_points
        if n >= 3 and len(det.polygon_camera_px) >= 3:
            det.polygon_camera_px = resample_polygon(det.polygon_camera_px, n)
        track = Track(
            object_id=oid,
            detection=det,
            state=STATE_NEW,
            age_frames=1,
            consecutive_hits=1,
            consecutive_misses=0,
            last_centroid=det.centroid_camera_px,
        )
        if track.consecutive_hits >= self.config.activation_frames:
            track.state = STATE_ACTIVE
        self._tracks[oid] = track
        return track

    def _update_matched(self, track: Track, det: Detection) -> None:
        prev_centroid = track.detection.centroid_camera_px
        # Temporal polygon smoothing: resample the new detection to the same
        # vertex count as the smoothed polygon, then blend per-vertex.
        alpha = self.config.polygon_ema_alpha
        n = self.config.polygon_resample_points
        if (
            0.0 <= alpha < 1.0
            and n >= 3
            and len(det.polygon_camera_px) >= 3
            and len(track.detection.polygon_camera_px) >= 3
        ):
            new_pts = resample_polygon(det.polygon_camera_px, n)
            old_pts = track.detection.polygon_camera_px
            if len(old_pts) == n:
                blended = [
                    (
                        old_pts[i][0] * (1.0 - alpha) + new_pts[i][0] * alpha,
                        old_pts[i][1] * (1.0 - alpha) + new_pts[i][1] * alpha,
                    )
                    for i in range(n)
                ]
                det.polygon_camera_px = blended
            else:
                det.polygon_camera_px = new_pts
        track.detection = det
        track.consecutive_hits += 1
        track.consecutive_misses = 0
        track.age_frames += 1
        track.velocity_per_frame = (
            det.centroid_camera_px[0] - prev_centroid[0],
            det.centroid_camera_px[1] - prev_centroid[1],
        )
        track.last_centroid = det.centroid_camera_px
        if track.consecutive_hits >= self.config.activation_frames:
            track.state = STATE_ACTIVE
        else:
            track.state = STATE_NEW
