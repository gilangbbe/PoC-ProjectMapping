"""Schemas for the game-map WebSocket payload (ProjectDocument §7.1).

These are plain dataclasses so they can be tested without pulling FastAPI or
pydantic. ``to_json_dict`` returns a JSON-serialisable dict, and
``GameMapEncoder`` lets ``json.dumps`` handle them directly.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict, is_dataclass
from typing import Any, Optional

SCHEMA_VERSION = 1

# Object lifecycle states (ProjectDocument §7.2)
STATE_NEW = "new"
STATE_ACTIVE = "active"
STATE_LOST = "lost"
STATE_REMOVED = "removed"

VALID_STATES = {STATE_NEW, STATE_ACTIVE, STATE_LOST, STATE_REMOVED}


@dataclass
class SourceInfo:
    camera_width: int
    camera_height: int
    projector_width: int
    projector_height: int


@dataclass
class LatencyInfo:
    capture_to_receive_ms: float = 0.0
    inference_ms: float = 0.0
    postprocess_ms: float = 0.0
    total_estimated_ms: float = 0.0


@dataclass
class DetectedObject:
    object_id: str
    class_id: int
    class_label: str
    game_type: str
    confidence: float
    state: str
    collider: str
    bbox_camera_px: list[int]                         # [x, y, w, h]
    centroid_normalized: list[float]                  # [x, y] in [0, 1]
    polygon_normalized: list[list[float]]             # [[x, y], ...] in [0, 1]
    polygon_normalized_flat: list[float] = field(default_factory=list)  # flat [x0,y0,x1,y1,...]; mirror of polygon_normalized for Unity JsonUtility
    velocity_normalized_per_s: list[float] = field(default_factory=lambda: [0.0, 0.0])
    age_frames: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.state not in VALID_STATES:
            raise ValueError(f"invalid state: {self.state!r}")


@dataclass
class GameMapUpdate:
    map_id: str
    frame_id: int
    timestamp_ms: int
    source: SourceInfo
    latency: LatencyInfo
    objects: list[DetectedObject] = field(default_factory=list)
    removed_object_ids: list[str] = field(default_factory=list)
    debug: dict[str, Any] = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION

    def to_json_dict(self) -> dict[str, Any]:
        return _dataclass_to_dict(self)


def _dataclass_to_dict(obj: Any) -> Any:
    if is_dataclass(obj):
        return {k: _dataclass_to_dict(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {k: _dataclass_to_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_dataclass_to_dict(v) for v in obj]
    return obj


class GameMapEncoder(json.JSONEncoder):
    def default(self, o: Any) -> Any:  # pragma: no cover - thin wrapper
        if is_dataclass(o):
            return _dataclass_to_dict(o)
        return super().default(o)


def dumps(update: GameMapUpdate) -> str:
    """Serialise a game-map update to the wire format."""
    return json.dumps(update.to_json_dict(), separators=(",", ":"))
