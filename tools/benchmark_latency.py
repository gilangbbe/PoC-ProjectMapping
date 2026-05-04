"""Poll the running vision service's /health endpoint and print latency stats."""
from __future__ import annotations

import argparse
import json
import time
import urllib.request


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--samples", type=int, default=10)
    args = p.parse_args()

    url = f"http://{args.host}:{args.port}/health"
    print(f"polling {url} ({args.samples} samples, {args.interval}s interval)")
    print(f"{'fps_in':>8} {'fps_inf':>8} {'fps_out':>8} {'lat_ms':>10}")
    for _ in range(args.samples):
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                data = json.loads(resp.read().decode())
        except Exception as exc:
            print(f"error: {exc}")
            time.sleep(args.interval)
            continue
        print(f"{data['fps_input']:>8.2f} {data['fps_inference']:>8.2f} "
              f"{data['fps_map_output']:>8.2f} {data['average_total_latency_ms']:>10.2f}")
        time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
