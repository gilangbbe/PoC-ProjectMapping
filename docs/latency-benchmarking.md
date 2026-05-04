# Latency benchmarking

The vision service tracks per-stage latency in `vision_service.metrics` and
exposes the rolling averages on `GET /health`:

```json
{
  "fps_input": 30.0,
  "fps_inference": 29.4,
  "fps_map_output": 29.4,
  "average_total_latency_ms": 33.7
}
```

Run the polling helper:

```bash
python tools/benchmark_latency.py --samples 30 --interval 1.0
```

Targets (ProjectDocument §6):

| Stage | Goal |
|-------|------|
| capture → receive | < 15 ms |
| inference | < 25 ms (YOLOv8n-seg @ 640, MPS) |
| postprocess | < 5 ms |
| **end-to-end** | **< 50 ms** |

If a stage misses target, profile with `cProfile` or Instruments before
optimising — see ProjectDocument §11 for tuning options.
