"""Capture raw camera frames to disk for offline labelling.

Frames are saved as JPEGs to ``datasets/<run>/frame_000123.jpg`` along with a
``manifest.jsonl`` recording capture metadata.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vision-service" / "src"))

from vision_service.camera_input import CameraConfig, CameraInput  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", type=int, default=None)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=int, default=10)
    p.add_argument("--seconds", type=float, default=10.0)
    p.add_argument("--out", default=str(ROOT / "datasets"))
    args = p.parse_args()

    try:
        import cv2  # type: ignore
    except Exception:
        print("OpenCV is required: pip install -e '.[cv]'", file=sys.stderr)
        return 1

    run_dir = Path(args.out) / _dt.datetime.utcnow().strftime("run_%Y%m%dT%H%M%SZ")
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest = (run_dir / "manifest.jsonl").open("w")

    cam = CameraInput(CameraConfig(
        device_index=args.device, width=args.width, height=args.height,
        target_fps=args.fps,
    ))
    cam.start()
    deadline = time.time() + args.seconds
    last_id = -1
    saved = 0
    try:
        while time.time() < deadline:
            captured = cam.latest()
            if captured is None or captured.frame_id == last_id:
                time.sleep(1.0 / max(args.fps, 1))
                continue
            last_id = captured.frame_id
            fname = f"frame_{captured.frame_id:06d}.jpg"
            cv2.imwrite(str(run_dir / fname), captured.frame)
            manifest.write(json.dumps({
                "frame_id": captured.frame_id,
                "captured_at_ms": captured.captured_at_ms,
                "file": fname,
            }) + "\n")
            saved += 1
    finally:
        cam.stop()
        manifest.close()
    print(f"saved {saved} frames to {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
