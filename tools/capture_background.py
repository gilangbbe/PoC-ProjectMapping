"""Capture a single reference frame of the empty playfield.

Usage::

    python tools/capture_background.py            # writes models/background_reference.png
    python tools/capture_background.py --device 1 # explicit camera index
    python tools/capture_background.py --warmup 30 # discard first 30 frames

Run with the play surface visible to the iPhone Continuity Camera and **no**
physical objects on it. The projector should be displaying the same content it
will show during the Build phase (typically a flat dark/grey background) so
the diff at runtime sees only objects, not projection changes.

The path written here must match `inference.background_subtraction.reference_path`
in `config/runtime.yaml` (default: `models/background_reference.png`).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vision-service" / "src"))

DEFAULT_OUT = ROOT / "models" / "background_reference.png"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", type=int, default=None,
                   help="camera index (default: auto-discover)")
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--warmup", type=int, default=15,
                   help="frames to discard before capture (default: 15)")
    p.add_argument("--out", default=str(DEFAULT_OUT),
                   help=f"output path (default: {DEFAULT_OUT.relative_to(ROOT)})")
    args = p.parse_args()

    try:
        import cv2  # type: ignore
    except ImportError:
        print("ERROR: OpenCV is required. Install with:")
        print("  pip install -e 'vision-service[cv]'")
        return 1

    from vision_service.camera_input import discover_device_index

    idx = args.device if args.device is not None else discover_device_index()
    print(f"opening camera index {idx} at {args.width}x{args.height}")

    cap = cv2.VideoCapture(idx)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    if not cap.isOpened():
        print(f"ERROR: could not open camera {idx}")
        return 1

    try:
        # Auto-exposure / auto-focus often takes a few frames to settle.
        for i in range(args.warmup):
            ok, _ = cap.read()
            if not ok:
                print(f"WARN: warmup frame {i} read failed; retrying")
                time.sleep(0.05)

        for attempt in range(5):
            ok, frame = cap.read()
            if ok and frame is not None:
                break
            time.sleep(0.1)
        else:
            print("ERROR: failed to read a frame after 5 attempts")
            return 1
    finally:
        cap.release()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), frame)
    print(f"wrote {out} ({frame.shape[1]}x{frame.shape[0]}, {frame.dtype})")
    print("Now ensure config/runtime.yaml points "
          "`inference.background_subtraction.reference_path` at this file.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
