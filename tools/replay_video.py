"""Replay an MP4 through the vision pipeline as if it were the camera feed.

This is a thin offline driver that bypasses ``CameraInput`` and pushes frames
straight into the inference + tracking + mapper chain, printing the JSON
``GameMapUpdate`` payloads to stdout.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vision-service" / "src"))

import yaml  # noqa: E402

from vision_service import calibration as calib_module  # noqa: E402
from vision_service.inference import InferenceConfig, build_detector  # noqa: E402
from vision_service.mapper import GameRules, tracks_to_detected_objects  # noqa: E402
from vision_service.metrics import now_ms  # noqa: E402
from vision_service.schemas import GameMapUpdate, LatencyInfo, SourceInfo, dumps  # noqa: E402
from vision_service.tracking import Tracker, TrackerConfig  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", help="path to MP4 / any cv2-readable video")
    p.add_argument("--config", default=str(ROOT / "config" / "runtime.yaml"))
    p.add_argument("--max-frames", type=int, default=0, help="0 = unlimited")
    args = p.parse_args()

    try:
        import cv2  # type: ignore
    except Exception:
        print("OpenCV is required: pip install -e '.[cv]'", file=sys.stderr)
        return 1

    runtime = yaml.safe_load(Path(args.config).read_text())
    inf_cfg = runtime["inference"]
    detector = build_detector(InferenceConfig(
        enabled=bool(inf_cfg.get("enabled", True)),
        device=str(inf_cfg.get("device", "cpu")),
        input_size=int(inf_cfg.get("input_size", 640)),
        confidence_threshold=float(inf_cfg.get("confidence_threshold", 0.35)),
        iou_threshold=float(inf_cfg.get("iou_threshold", 0.5)),
        model_path=str(ROOT / inf_cfg["model_path"]) if inf_cfg.get("model_path") else "",
    ))
    tracker = Tracker(TrackerConfig())
    rules = GameRules.load(ROOT / runtime["game_rules"]["path"])
    calib = calib_module.load(ROOT / runtime["calibration"]["path"])

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print(f"could not open {args.video}", file=sys.stderr)
        return 1

    frame_id = 0
    while True:
        ok, frame = cap.read()
        if not ok or (args.max_frames and frame_id >= args.max_frames):
            break
        frame_id += 1
        detections = detector.detect(frame)
        tracks, removed = tracker.update(detections)
        objs = tracks_to_detected_objects(tracks, rules, calib)
        upd = GameMapUpdate(
            map_id=f"replay_{frame_id:06d}",
            frame_id=frame_id, timestamp_ms=now_ms(),
            source=SourceInfo(frame.shape[1], frame.shape[0],
                              calib.projector_size[0], calib.projector_size[1]),
            latency=LatencyInfo(),
            objects=objs, removed_object_ids=removed,
        )
        print(dumps(upd))
    cap.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
