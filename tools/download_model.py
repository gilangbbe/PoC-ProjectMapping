"""Download YOLOv8n-seg weights into ``models/``.

Lazy-imports ultralytics, lets it perform the actual download (it caches into
``~/Library/Caches/torch/hub`` by default), then copies the weights into the
repo's ``models/`` directory so the runtime config picks them up.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--weights", default="yolov8n-seg.pt",
                   help="ultralytics asset name (default: yolov8n-seg.pt)")
    p.add_argument("--out", default=str(ROOT / "models" / "yolov8n-seg.pt"))
    args = p.parse_args()

    try:
        from ultralytics import YOLO  # type: ignore
    except Exception as exc:
        print(f"ultralytics not installed: {exc}\n"
              "  pip install -e 'vision-service[yolo]'", file=sys.stderr)
        return 1

    print(f"fetching {args.weights} via ultralytics ...")
    model = YOLO(args.weights)              # triggers download if missing
    src = Path(model.ckpt_path) if hasattr(model, "ckpt_path") and model.ckpt_path else None
    if src is None or not src.exists():
        # ultralytics often leaves the file in CWD when downloaded fresh
        candidate = Path.cwd() / args.weights
        if candidate.exists():
            src = candidate
    if src is None or not src.exists():
        print("could not locate downloaded weights on disk", file=sys.stderr)
        return 1

    dst = Path(args.out)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)
    print(f"weights ready at {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
