"""Class-to-game-rule mapping (ProjectDocument §4.2.5).

Reads ``game_rules.yaml``, transforms tracker output into ``DetectedObject``
payloads in normalized playfield coordinates.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import yaml

from .calibration import (
    Calibration,
    camera_pixel_to_normalized_playfield,
    camera_polygon_to_normalized_playfield,
)
from .schemas import DetectedObject
from .tracking import Track


@dataclass(frozen=True)
class GameRule:
    game_type: str
    collider: str
    padding_px: int
    min_area_px: int


class GameRules:
    def __init__(self, by_label: dict[str, GameRule]):
        self._by_label = by_label
        if "unknown" not in by_label:
            raise ValueError("game_rules.yaml must define an 'unknown' fallback class")

    def get(self, label: str) -> GameRule:
        return self._by_label.get(label, self._by_label["unknown"])

    @classmethod
    def load(cls, path: str | Path) -> "GameRules":
        data = yaml.safe_load(Path(path).read_text())
        rules = {
            label: GameRule(
                game_type=cfg["game_type"],
                collider=cfg["collider"],
                padding_px=int(cfg.get("padding_px", 0)),
                min_area_px=int(cfg.get("min_area_px", 0)),
            )
            for label, cfg in data["classes"].items()
        }
        return cls(rules)


def tracks_to_detected_objects(
    tracks: Iterable[Track],
    rules: GameRules,
    calibration: Calibration,
    *,
    fps: float = 30.0,
) -> list[DetectedObject]:
    """Translate tracker state into wire-format ``DetectedObject``s."""
    out: list[DetectedObject] = []
    for track in tracks:
        det = track.detection
        rule = rules.get(det.class_label)

        if det.area_camera_px < rule.min_area_px:
            continue

        polygon_norm = camera_polygon_to_normalized_playfield(
            calibration, det.polygon_camera_px
        )
        polygon_norm_flat: list[float] = []
        for pt in polygon_norm:
            polygon_norm_flat.append(float(pt[0]))
            polygon_norm_flat.append(float(pt[1]))
        centroid_norm = list(
            camera_pixel_to_normalized_playfield(calibration, det.centroid_camera_px)
        )

        # Convert per-frame velocity (camera px) -> per-second normalized.
        vx_px, vy_px = track.velocity_per_frame
        playfield_w = max(calibration.projector_size[0], 1)
        playfield_h = max(calibration.projector_size[1], 1)
        v_per_s = [
            float(vx_px / playfield_w * fps),
            float(vy_px / playfield_h * fps),
        ]

        out.append(
            DetectedObject(
                object_id=track.object_id,
                class_id=det.class_id,
                class_label=det.class_label,
                game_type=rule.game_type,
                confidence=float(det.confidence),
                state=track.state,
                collider=rule.collider,
                bbox_camera_px=[
                    int(det.bbox[0]), int(det.bbox[1]),
                    int(det.bbox[2]), int(det.bbox[3]),
                ],
                centroid_normalized=centroid_norm,
                polygon_normalized=polygon_norm,
                polygon_normalized_flat=polygon_norm_flat,
                velocity_normalized_per_s=v_per_s,
                age_frames=int(track.age_frames),
                metadata={
                    "area_camera_px": float(det.area_camera_px),
                    "mask_quality": float(det.mask_quality),
                },
            )
        )
    return out
