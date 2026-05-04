"""CLI to compute a camera→projector homography from manually-entered point pairs.

Usage:
    python tools/calibrate_projector.py \\
        --pair 100,100 480,270 \\
        --pair 1180,100 1440,270 \\
        --pair 1180,620 1440,810 \\
        --pair 100,620 480,810 \\
        --camera 1280x720 --projector 1920x1080 \\
        --out config/calibration.yaml

Each ``--pair`` is "<camera_x>,<camera_y> <projector_x>,<projector_y>".
"""
from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path

# Make ``vision_service`` importable when running from a checkout.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vision-service" / "src"))

from vision_service.calibration import compute_homography, reprojection_errors, save  # noqa: E402


def _parse_size(s: str) -> tuple[int, int]:
    w, h = s.lower().split("x")
    return int(w), int(h)


def _parse_pair(s: list[str]) -> tuple[tuple[float, float], tuple[float, float]]:
    if len(s) != 2:
        raise argparse.ArgumentTypeError("--pair takes two tokens: 'cx,cy px,py'")
    cam = tuple(float(v) for v in s[0].split(","))
    proj = tuple(float(v) for v in s[1].split(","))
    if len(cam) != 2 or len(proj) != 2:
        raise argparse.ArgumentTypeError("each point must be 'x,y'")
    return cam, proj  # type: ignore[return-value]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pair", nargs=2, action="append", required=True,
                   help="camera x,y followed by projector x,y (>=4 pairs)")
    p.add_argument("--camera", required=True, type=_parse_size)
    p.add_argument("--projector", required=True, type=_parse_size)
    p.add_argument("--out", default=str(ROOT / "config" / "calibration.yaml"))
    p.add_argument("--id", default=None, help="calibration_id (default: timestamped)")
    args = p.parse_args()

    pairs = [_parse_pair(pr) for pr in args.pair]
    src = [c for c, _ in pairs]
    dst = [d for _, d in pairs]

    H = compute_homography(src, dst)
    errs = reprojection_errors(H, src, dst)

    pw, ph = args.projector
    polygon = [(0, 0), (pw, 0), (pw, ph), (0, ph)]
    cal_id = args.id or f"calibration_{_dt.datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}"

    save(
        args.out,
        calibration_id=cal_id,
        camera_size=args.camera,
        projector_size=args.projector,
        playfield_polygon_projector_px=polygon,
        H_camera_to_projector=H,
        quality={
            "mean_reprojection_error_px": float(sum(errs) / len(errs)),
            "max_reprojection_error_px": float(max(errs)),
            "num_markers": len(pairs),
        },
    )
    print(f"wrote {args.out} (mean error {sum(errs)/len(errs):.3f} px)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
