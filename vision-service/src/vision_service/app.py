"""Vision-service orchestrator.

Wires camera input, inference, post-processing, tracking, mapping, and the
WebSocket transport together. Run with:

    python -m vision_service.app --config ../config/runtime.yaml
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import logging.config
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import uvicorn

from . import __version__, calibration as calib_module
from .camera_input import CameraConfig, CameraInput
from .inference import BackgroundSubtractionConfig, InferenceConfig, build_detector
from .mapper import GameRules, tracks_to_detected_objects
from .metrics import FpsCounter, LatencyTracker, now_ms
from .postprocess import PostprocessConfig
from .schemas import GameMapUpdate, LatencyInfo, SourceInfo, dumps
from .tracking import Tracker, TrackerConfig

logger = logging.getLogger("vision_service.app")

REPO_ROOT = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _resolve_path(p: str | Path) -> Path:
    path = Path(p)
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()


def load_runtime_config(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def configure_logging(cfg_path: Path | None) -> None:
    if cfg_path and cfg_path.exists():
        data = yaml.safe_load(cfg_path.read_text())
        logging.config.dictConfig(data)
    else:
        logging.basicConfig(level=logging.INFO,
                            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
class Pipeline:
    def __init__(self, runtime_cfg: dict[str, Any]):
        self.runtime_cfg = runtime_cfg

        cam_cfg = runtime_cfg["video"]
        self.camera = CameraInput(CameraConfig(
            device_index=cam_cfg.get("device_index"),
            width=int(cam_cfg["input_width"]),
            height=int(cam_cfg["input_height"]),
            target_fps=int(cam_cfg["target_fps"]),
        ))

        inf_cfg = runtime_cfg["inference"]
        model_path = _resolve_path(inf_cfg.get("model_path") or "")
        bg_raw = inf_cfg.get("background_subtraction", {}) or {}
        bg_ref_path = bg_raw.get("reference_path", "")
        if bg_ref_path:
            bg_ref_path = str(_resolve_path(bg_ref_path))
        bg_cfg = BackgroundSubtractionConfig(
            reference_path=bg_ref_path,
            fg_threshold=int(bg_raw.get("fg_threshold", 25)),
            morph_kernel_px=int(bg_raw.get("morph_kernel_px", 5)),
            blur_kernel_px=int(bg_raw.get("blur_kernel_px", 5)),
            temporal_window=int(bg_raw.get("temporal_window", 5)),
            temporal_min_votes=int(bg_raw.get("temporal_min_votes", 3)),
            dilate_kernel_px=int(bg_raw.get("dilate_kernel_px", 0)),
        )
        self.inference_cfg = InferenceConfig(
            enabled=bool(inf_cfg.get("enabled", True)),
            backend=str(inf_cfg.get("backend", "background_subtraction")),
            device=str(inf_cfg.get("device", "cpu")),
            input_size=int(inf_cfg.get("input_size", 640)),
            confidence_threshold=float(inf_cfg.get("confidence_threshold", 0.35)),
            iou_threshold=float(inf_cfg.get("iou_threshold", 0.5)),
            model_path=str(model_path) if model_path != REPO_ROOT else "",
            background_subtraction=bg_cfg,
        )
        # Label map from model.yaml (id -> label)
        model_yaml_path = _resolve_path("config/model.yaml")
        label_map: dict[int, str] = {}
        if model_yaml_path.exists():
            model_data = yaml.safe_load(model_yaml_path.read_text())
            for entry in model_data.get("classes", []):
                label_map[int(entry["id"])] = str(entry["label"])
        self.detector = build_detector(
            self.inference_cfg,
            label_map=label_map,
            frame_size=(self.camera.config.width, self.camera.config.height),
            postprocess=self._build_postprocess_cfg(runtime_cfg.get("postprocess", {})),
        )

        post_cfg = runtime_cfg["postprocess"]
        self.tracker = Tracker(TrackerConfig(
            activation_frames=int(post_cfg.get("object_activation_frames", 3)),
            lost_grace_frames=int(post_cfg.get("object_lost_grace_frames", 8)),
            polygon_ema_alpha=float(post_cfg.get("polygon_ema_alpha", 0.2)),
            polygon_resample_points=int(post_cfg.get("polygon_resample_points", 64)),
            stability_centroid_px=float(post_cfg.get("stability_centroid_px", 6.0)),
            stability_area_ratio=float(post_cfg.get("stability_area_ratio", 0.10)),
            stability_quiet_alpha_scale=float(post_cfg.get("stability_quiet_alpha_scale", 0.25)),
        ))

        self.calibration = calib_module.load(
            _resolve_path(runtime_cfg.get("calibration", {}).get("path", "config/calibration.yaml"))
        )
        self.rules = GameRules.load(
            _resolve_path(runtime_cfg.get("game_rules", {}).get("path", "config/game_rules.yaml"))
        )

        self.fps_input = FpsCounter()
        self.fps_inference = FpsCounter()
        self.fps_output = FpsCounter()
        self.latency = LatencyTracker()

        self._frame_id_emitted = -1
        self._map_counter = 0
        self._stop = asyncio.Event()
        self._clients: set[WebSocket] = set()
        self._client_lock = asyncio.Lock()
        self._target_period = 1.0 / float(runtime_cfg["output"].get("map_update_rate_hz", 30))

    # ------------------------------------------------------------------
    @staticmethod
    def _build_postprocess_cfg(raw: dict[str, Any]) -> PostprocessConfig:
        return PostprocessConfig(
            min_area_px=int(raw.get("min_area_px", 800)),
            polygon_epsilon_ratio=float(raw.get("polygon_epsilon_ratio", 0.01)),
            morph_kernel_px=int(raw.get("morph_kernel_px", 3)),
            chaikin_iterations=int(raw.get("chaikin_iterations", 2)),
        )

    # ------------------------------------------------------------------
    def start_camera(self) -> None:
        self.camera.start()
    def stop(self) -> None:
        self._stop.set()
        self.camera.stop()

    # ------------------------------------------------------------------
    async def register(self, ws: WebSocket) -> None:
        async with self._client_lock:
            self._clients.add(ws)

    async def unregister(self, ws: WebSocket) -> None:
        async with self._client_lock:
            self._clients.discard(ws)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    # ------------------------------------------------------------------
    async def run(self) -> None:
        logger.info("pipeline starting (detector=%s)", self.detector.name)
        while not self._stop.is_set():
            t_loop = time.perf_counter()
            update = await asyncio.to_thread(self._process_one)
            if update is not None:
                payload = dumps(update)
                await self._broadcast(payload)
                self.fps_output.tick()
            sleep_for = self._target_period - (time.perf_counter() - t_loop)
            if sleep_for > 0:
                await asyncio.sleep(sleep_for)

    def _process_one(self) -> GameMapUpdate | None:
        captured = self.camera.latest()
        if captured is None or captured.frame_id == self._frame_id_emitted:
            return None
        self._frame_id_emitted = captured.frame_id
        self.fps_input.tick()

        t_inf0 = time.perf_counter()
        detections = self.detector.detect(captured.frame)
        inf_ms = (time.perf_counter() - t_inf0) * 1000
        self.latency.record("inference", inf_ms)
        self.fps_inference.tick()

        t_post0 = time.perf_counter()
        tracks, removed_ids = self.tracker.update(detections)
        objects = tracks_to_detected_objects(
            tracks, self.rules, self.calibration,
            fps=max(self.fps_inference.fps(), 1.0),
        )
        post_ms = (time.perf_counter() - t_post0) * 1000
        self.latency.record("postprocess", post_ms)

        capture_age = max(now_ms() - captured.captured_at_ms, 0)
        self.latency.record("capture_to_receive", float(capture_age))

        self._map_counter += 1
        return GameMapUpdate(
            map_id=f"map_{self._map_counter:06d}",
            frame_id=captured.frame_id,
            timestamp_ms=now_ms(),
            source=SourceInfo(
                camera_width=self.camera.config.width,
                camera_height=self.camera.config.height,
                projector_width=self.calibration.projector_size[0],
                projector_height=self.calibration.projector_size[1],
            ),
            latency=LatencyInfo(
                capture_to_receive_ms=float(capture_age),
                inference_ms=inf_ms,
                postprocess_ms=post_ms,
                total_estimated_ms=float(capture_age) + inf_ms + post_ms,
            ),
            objects=objects,
            removed_object_ids=removed_ids,
            debug={
                "model_name": self.detector.name,
                "calibration_id": self.calibration.calibration_id,
            },
        )

    async def _broadcast(self, payload: str) -> None:
        async with self._client_lock:
            dead: list[WebSocket] = []
            for ws in self._clients:
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self._clients.discard(ws)

    # ------------------------------------------------------------------
    def health_payload(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "camera_connected": self.camera.latest() is not None,
            "model_loaded": True,
            "unity_client_connected": self.client_count > 0,
            "fps_input": round(self.fps_input.fps(), 2),
            "fps_inference": round(self.fps_inference.fps(), 2),
            "fps_map_output": round(self.fps_output.fps(), 2),
            "average_total_latency_ms": round(self.latency.total_average_ms(), 2),
            "calibration_id": self.calibration.calibration_id,
            "detector": self.detector.name,
            "version": __version__,
        }


# ---------------------------------------------------------------------------
# FastAPI wiring
# ---------------------------------------------------------------------------
def build_app(runtime_cfg: dict[str, Any]) -> FastAPI:
    pipeline = Pipeline(runtime_cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pipeline.start_camera()
        task = asyncio.create_task(pipeline.run())
        try:
            yield
        finally:
            pipeline.stop()
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    app = FastAPI(title="Vision Service", version=__version__, lifespan=lifespan)
    app.state.pipeline = pipeline

    @app.get("/health")
    def health() -> dict[str, Any]:
        return pipeline.health_payload()

    @app.get("/config")
    def config() -> dict[str, Any]:
        return runtime_cfg

    @app.get("/calibration")
    def calibration_endpoint() -> dict[str, Any]:
        c = pipeline.calibration
        return {
            "calibration_id": c.calibration_id,
            "camera_size": list(c.camera_size),
            "projector_size": list(c.projector_size),
            "playfield_polygon_projector_px": [list(p) for p in c.playfield_polygon_projector_px],
            "is_identity_default": c.is_identity_default,
        }

    @app.websocket("/maps")
    async def maps_ws(websocket: WebSocket) -> None:
        await websocket.accept()
        await pipeline.register(websocket)
        try:
            while True:
                # We don't expect inbound messages, but keep the channel open.
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            await pipeline.unregister(websocket)

    return app


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Vision service orchestrator")
    p.add_argument("--config", default=str(REPO_ROOT / "config" / "runtime.yaml"))
    p.add_argument("--logging", default=str(REPO_ROOT / "config" / "logging.yaml"))
    return p.parse_args()


def main() -> None:
    args = parse_args()
    configure_logging(Path(args.logging))
    runtime_cfg = load_runtime_config(Path(args.config))
    app = build_app(runtime_cfg)
    uvicorn.run(
        app,
        host=runtime_cfg["server"]["host"],
        port=int(runtime_cfg["server"]["port"]),
        log_level=runtime_cfg["debug"].get("log_level", "info").lower(),
    )


if __name__ == "__main__":
    main()
