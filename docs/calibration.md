# Calibration

The vision service ships an *identity* calibration so the pipeline runs
without any setup. Replace it with a measured homography before projecting:

```bash
python tools/calibrate_projector.py \
    --pair 100,100 480,270 \
    --pair 1180,100 1440,270 \
    --pair 1180,620 1440,810 \
    --pair 100,620  480,810 \
    --camera 1280x720 --projector 1920x1080 \
    --out config/calibration.yaml
```

The script writes a new `config/calibration.yaml` with `calibration_id` set to
a UTC timestamp, plus per-marker reprojection errors under `quality:`.

While `calibration_id == "identity_default"`, the Unity client should refuse
projected gameplay and only render diagnostics — see ProjectDocument §18.
