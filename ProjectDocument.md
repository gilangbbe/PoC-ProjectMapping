# Project Document: Interactive ML-Based Augmented Game Environment

## 1. Project Overview

This project develops an interactive game system that turns real-world physical objects into live game elements using foreground/background segmentation and projection mapping.

The system uses an iPhone as a system webcam via Apple's Continuity Camera feature, delivering live frames directly to a macOS application on the MacBook with no separate iOS app required. The MacBook application performs real-time **class-agnostic instance segmentation** with a YOLOv8-seg model — every detected mask, regardless of its underlying class, is treated as a single ``platform`` region. The resulting platforms are converted into a structured game map and projected onto a physical surface through a projector. Any real-world object placed on the play surface becomes a solid platform that the in-game ball can roll, bounce, and rest on, *whatever the object actually is* — the model only needs to know it is foreground.

The target game ("Memory Drop") is a single-ball, single-target physics puzzle:

1. A ball spawn position and a target spot are picked at random on the playfield and shown briefly so the player can memorize them.
2. The ball and target are then hidden, and the player has a fixed window to physically arrange real-world objects (books, blocks, cups, anything opaque) on the surface to build a path or ramp from the remembered ball position toward the remembered target.
3. When the build window ends, the ball spawns at its memorized position with real 2D physics and falls/rolls under gravity. It interacts with colliders that mirror the player's physical platforms.
4. The round is won if the ball comes to rest inside (or passes through) the target spot.

The core idea is to make the physical environment a live, dynamic part of game physics. Class-level object recognition is **not required** for this game — the only thing the vision pipeline must answer is "which pixels are background (empty surface) vs foreground (a physical object the ball can collide with)".

This document is intended to be a technical reference for human developers and AI coding agents working on the project. It defines the target architecture, implementation details, module responsibilities, data contracts, recommended technology stack, calibration method, performance targets, testing approach, and phased delivery plan.

## 2. Product Goals

### 2.1 Primary Goals

- Capture a low-latency live video feed from an iPhone camera.
- Run **foreground/background segmentation** on the MacBook in near real time (no class labels required).
- Convert foreground masks into stable platform polygons.
- Map platform geometry into projected game coordinates via a calibrated camera→projector homography.
- Render the Memory Drop game through Unity onto the projector-aligned surface.
- Drive the game's state machine (Memorize → Build → Drop → Result) from Unity, snapshotting the platform map at the start of the Drop phase so physics is deterministic for the round.
- Keep end-to-end response latency close to or below 100 ms during the Build phase so the player sees their physical changes mirrored in real time.

### 2.2 Prototype Goals

The first working prototype should prove the full loop end-to-end with the Memory Drop game:

1. iPhone acts as a system webcam and captures the physical play surface via Continuity Camera.
2. Vision service reads frames directly from the camera input module on the MacBook.
3. A reference background frame of the empty playfield is captured once at the start of the session.
4. Each live frame is differenced against the background; the result is a binary foreground mask.
5. Foreground masks are cleaned and simplified into platform polygons.
6. Polygons are transformed from camera pixels into projector/playfield coordinates via the calibrated homography.
7. Unity receives the polygons, generates `PolygonCollider2D` platforms, and runs the Memory Drop state machine.
8. The projector visibly reacts: highlights during Memorize, hides during Build, drops the ball during Drop, and shows the result outcome.

### 2.3 Non-Goals for the First Prototype

- Class-level object recognition (book vs cup vs bottle, etc.). Foreground vs background is enough.
- Per-object game semantics. Every foreground region is a `platform`.
- Tracking object identity across long occlusions. The Build-phase snapshot is what matters.
- Full multiplayer support.
- Cloud processing.
- Production-grade iOS app distribution.
- Support for many projectors or cameras at once.

The first version should prioritize a reliable end-to-end technical proof of the Memory Drop loop over visual polish or broad object coverage.

## 3. Recommended Technology Stack

### 3.1 Hardware

| Component | Recommended Choice | Purpose |
| --- | --- | --- |
| Camera | iPhone with 1080p camera, iOS 16 or later | Captures real-world play area as a system webcam via Continuity Camera |
| Compute | Apple Silicon MacBook, macOS Ventura 13 or later recommended | Runs inference, calibration tools, and Unity |
| Display | HDMI/USB-C projector | Projects game output onto surface |
| Connection | USB cable (recommended) or Wi-Fi on the same network | Connects iPhone as a Continuity Camera device to macOS |
| Surface | Flat tabletop, floor, or wall | Physical projection and interaction plane |

### 3.2 Software

| Layer | Recommended Technology | Notes |
| --- | --- | --- |
| Camera input | macOS Continuity Camera, OpenCV `VideoCapture`, AVFoundation | iPhone selected as system webcam device, captured directly on Mac with no iOS app |
| Foreground segmentation | YOLOv8-seg (Ultralytics) run class-agnostically; every mask collapses to a single `platform` class | Optional OpenCV background-subtraction backend kept as a CPU-only fallback |
| Vision post-processing | Python, OpenCV, NumPy | Mask cleanup, contour extraction, polygon simplification |
| Calibration | OpenCV homography, ArUco markers or checkerboard | Maps camera pixels to projector pixels |
| Game engine | Unity (2D physics: `Rigidbody2D`, `PolygonCollider2D`) | Runs the Memory Drop state machine, generates colliders, simulates ball |
| Data transport | WebSocket for structured data, UDP optional for fast updates | Sends platform-map updates from vision service to Unity |
| Configuration | YAML or JSON config files | Stores backend, calibration, rules, and runtime settings |

### 3.3 MVP Stack Decision

For fastest implementation, use this stack first:

- Camera input: iPhone connected via USB using macOS Continuity Camera, accessed with `cv2.VideoCapture(device_index)` in Python.
- Vision service: Python service using OpenCV, NumPy, FastAPI, and WebSockets. Default detector is **YOLOv8-seg run as a class-agnostic foreground segmenter** — the model runs end-to-end but every detected mask is collapsed to a single `platform` class so the game stays surface-independent. An OpenCV background-subtraction backend is retained as a CPU-only fallback for headless / no-GPU environments.
- Game engine: Unity with a C# WebSocket client and a `GamePhaseController` driving the Memorize/Build/Drop/Result state machine.
- Calibration: Python/OpenCV calibration script that outputs `calibration.yaml`; a separate background-capture step writes `models/background_reference.png`.
- Data format: JSON during development, MessagePack or FlatBuffers later if JSON becomes a bottleneck.

## 4. System Architecture

### 4.1 High-Level Architecture

```mermaid
flowchart LR
        iPhone["iPhone via Continuity Camera\n(USB or Wi-Fi)"] -->|macOS Camera API| Capture[Camera Input Module\nOpenCV VideoCapture]
        Capture --> Preprocess[Frame Preprocessing]
        Preprocess --> Inference[Detection + Segmentation Model]
        Inference --> Postprocess[Mask Cleanup + Tracking + Polygons]
        Postprocess --> Mapper[Coordinate Mapping + Game Rule Mapping]
        Mapper -->|Game Map JSON/WebSocket| Unity[Unity Game Runtime]
        Unity -->|Fullscreen Render| Projector[Projector Output]
        Projector --> Surface[Physical Play Surface]
        Surface --> Phone
```

### 4.2 Runtime Modules

#### 4.2.1 Camera Input Module

Responsibilities:

- Open the iPhone as a system webcam using macOS Continuity Camera.
- Capture frames using OpenCV `VideoCapture` or AVFoundation on macOS.
- Expose frames as RGB or BGR image arrays to downstream modules.
- Drop stale frames if inference is falling behind.
- Maintain latest-frame semantics: the downstream pipeline always processes the newest available frame.
- Report current capture FPS and dropped frame count.

Implementation notes:

- Continuity Camera requires macOS Ventura 13 or later and iOS 16 or later.
- Connect iPhone via USB cable for the lowest latency and most stable frame delivery. Wi-Fi Continuity Camera also works but adds a few milliseconds of transport variance.
- The iPhone appears as a standard `AVCaptureDevice` on macOS and as an enumerable device index in OpenCV. No separate iOS app is required.
- Use `cv2.VideoCapture(device_index)` to open the camera. The correct device index for the iPhone is discovered at startup by enumerating available devices, or set explicitly via the runtime config file.
- Start with 1280x720 at 30 FPS for the prototype.
- Avoid 4K input for the first version because it increases inference cost without meaningful benefit.
- Lock focus and exposure on the iPhone where possible to reduce detection instability across frames.
- Use landscape orientation consistently.
- Record a monotonic capture timestamp per frame so pipeline latency can be measured at each stage.

#### 4.2.2 Vision Inference Service

Responsibilities:

- Run YOLOv8-seg on every frame and remap every detected instance mask to the single `platform` class. Per-class identity is intentionally discarded so the game can be played on arbitrary surfaces — books, hands, blocks, clutter — without curating a class list.
- Convert each instance mask polygon into a `Detection` record labelled `platform`.
- Optionally fall back to a pure-CPU background-subtraction backend (pinned empty-playfield reference frame, OpenCV absolute-difference) when no GPU/MPS is available, no model weights are present, or when running headless tests.
- Support configurable input size and thresholds.
- Use acceleration when available (the YOLO backend uses PyTorch MPS on Apple Silicon; the background-subtraction backend is CPU-only).

Backend selection (`inference.backend` in `runtime.yaml`):

- `yolo` (**default**): Ultralytics YOLOv8-seg, class-agnostic. Every detected mask is relabelled `platform`. Requires `pip install -e ".[yolo]"` and a weights file.
- `background_subtraction`: pure OpenCV diff against a stored reference frame. Used as a fallback when ML weights / GPU are unavailable.
- `mock`: synthetic moving polygon for tests and headless CI.

Reference frame lifecycle (background-subtraction backend only):

1. The operator runs `tools/capture_background.py` with the playfield empty.
2. The reference frame is saved to `models/background_reference.png` and its path is stored in `runtime.yaml`.
3. On startup, if the operator selects the background-subtraction backend, the service loads the reference; if missing, the service logs a warning and falls back to `MockDetector`.

Detector output requirements (per detection):

- Class label `platform` (always; class id is unused but kept at `0` for schema stability).
- A confidence score derived from foreground area / mask coverage.
- Bounding box in camera pixel coordinates.
- Polygon (simplified contour) in camera pixel coordinates.
- Optional per-region tracking ID assigned downstream by `tracking.py`.

#### 4.2.3 Vision Post-Processing Module

Responsibilities:

- Clean segmentation masks using morphological operations.
- Remove tiny noisy regions.
- Fill holes when appropriate.
- Convert masks into contours.
- Simplify contours into lower-vertex polygons.
- Smooth geometry over time.
- Track objects across frames.
- Assign stable IDs.

Recommended algorithms:

- Morphological open/close for mask cleanup.
- Connected components for region filtering.
- `cv2.findContours` for contour extraction.
- Douglas-Peucker polygon simplification with `cv2.approxPolyDP`.
- IoU or centroid matching for simple object tracking.
- SORT, ByteTrack, or a Kalman-filter tracker if simple tracking is unstable.
- Exponential smoothing for polygon vertices and object centroids.

Post-processing should output geometry that is stable enough for game physics. Raw masks should not be sent directly to the game engine except for debug visualizations.

#### 4.2.4 Calibration Service

Responsibilities:

- Determine the mapping between camera pixels and projector pixels.
- Correct camera lens distortion where needed.
- Save and load calibration files.
- Provide coordinate transform functions to the mapper.

The prototype should assume the play surface is planar. Under this assumption, a 3x3 homography matrix is sufficient to map camera image coordinates to projector image coordinates.

Core transforms:

- `camera_pixel -> projector_pixel`
- `projector_pixel -> camera_pixel`
- `camera_pixel -> normalized_playfield`
- `normalized_playfield -> Unity_world`

Calibration output file:

```yaml
version: 1
camera:
    width: 1280
    height: 720
    lens_distortion_enabled: false
    camera_matrix: null
    distortion_coefficients: null
projector:
    width: 1920
    height: 1080
playfield:
    units: normalized
    origin: top_left
    polygon_projector_px:
        - [120, 80]
        - [1800, 90]
        - [1810, 980]
        - [110, 970]
homography:
    camera_to_projector:
        - [1.0, 0.0, 0.0]
        - [0.0, 1.0, 0.0]
        - [0.0, 0.0, 1.0]
    projector_to_camera:
        - [1.0, 0.0, 0.0]
        - [0.0, 1.0, 0.0]
        - [0.0, 0.0, 1.0]
created_at: "2026-05-04T00:00:00Z"
```

#### 4.2.5 Environment Mapper

Responsibilities:

- Convert detected objects into game semantics.
- Transform polygons from camera coordinates into projector/game coordinates.
- Apply padding, collision margins, and gameplay-specific filtering.
- Merge, split, or classify regions based on rules.
- Send a complete game map update to Unity.

The mapper is the boundary between computer vision and game logic. It should not contain Unity-specific rendering code. It should output an engine-agnostic map representation.

Example mapping rules:

```yaml
version: 1
classes:
    book:
        game_type: platform
        collider: solid
        padding_px: 8
        min_area_px: 1200
    cup:
        game_type: obstacle
        collider: solid
        padding_px: 12
        min_area_px: 800
    person:
        game_type: hazard
        collider: trigger
        padding_px: 20
        min_area_px: 3000
    unknown:
        game_type: obstacle
        collider: solid
        padding_px: 6
        min_area_px: 1500
```

#### 4.2.6 Unity Game Runtime

Responsibilities:

- Receive game map updates from the vision service.
- Convert map polygons into Unity world coordinates.
- Create, update, and remove colliders.
- Apply gameplay behavior based on object type.
- Render the game scene fullscreen to the projector.
- Provide debug overlays for calibration and vision validation.

Unity implementation notes:

- Use a dedicated `VisionMapClient` component for networking.
- Use a `GameMapState` model to store the latest map.
- Use object pooling for generated colliders and visual elements.
- Do not block the Unity main thread with network parsing or heavy geometry work.
- Apply map updates on the main thread after parsing on a background thread.
- Use `PolygonCollider2D` for 2D tabletop/floor prototypes.
- Use `MeshCollider` only if the project later requires 3D surfaces.

#### 4.2.7 Projection Output

Responsibilities:

- Display Unity on the projector at the projector's native resolution.
- Keep a stable fullscreen output.
- Avoid OS scaling surprises.
- Render calibration/debug overlays when requested.

Implementation notes:

- Configure the projector as an extended display on macOS.
- Run Unity fullscreen on the projector display.
- Match Unity render resolution to projector resolution, typically 1920x1080.
- Provide a calibration scene that displays markers, grid lines, and playfield bounds.

## 5. Coordinate Systems

The project uses multiple coordinate systems. All code should name coordinate spaces explicitly to avoid subtle bugs.

### 5.1 Camera Pixel Coordinates

- Origin: top-left of camera frame.
- X increases right.
- Y increases down.
- Units: pixels.
- Example: `(640, 360)` for the center of a 1280x720 frame.

### 5.2 Projector Pixel Coordinates

- Origin: top-left of projected output image.
- X increases right.
- Y increases down.
- Units: pixels.
- Example: `(960, 540)` for the center of a 1920x1080 projector.

### 5.3 Normalized Playfield Coordinates

- Origin: top-left of calibrated playfield.
- X range: `0.0` to `1.0`.
- Y range: `0.0` to `1.0`.
- Used for engine-independent map exchange.

### 5.4 Unity World Coordinates

- Origin: project-defined, usually center of playfield.
- Units: Unity units.
- Recommended mapping: normalized playfield `(0.0, 0.0)` maps to top-left and `(1.0, 1.0)` maps to bottom-right of a configured world rectangle.
- For 2D physics, use X and Y as the playfield plane and keep Z fixed.

### 5.5 Required Naming Convention

Functions that transform geometry should include both source and target spaces in the name. Examples:

- `cameraPixelToProjectorPixel(point)`
- `projectorPixelToNormalizedPlayfield(point)`
- `normalizedPlayfieldToUnityWorld(point)`
- `cameraPolygonToGamePolygon(polygon)`

AI agents should preserve this naming style when adding coordinate code.

## 6. Data Flow Pipeline

### 6.1 Runtime Pipeline

1. iPhone captures a live frame via Continuity Camera on macOS.
2. Camera input module reads the frame directly into memory using OpenCV `VideoCapture`.
3. Vision service optionally resizes and normalizes the frame.
4. ML model performs object detection and instance segmentation.
5. Masks are cleaned and converted into contours.
6. Contours are simplified into polygons.
7. Objects are tracked across frames and assigned stable IDs.
8. Geometry is transformed from camera pixels to projector/playfield coordinates.
9. Mapping rules convert detected classes into game element types.
10. Game map update is sent to Unity.
11. Unity updates colliders, triggers, visual zones, and gameplay state.
12. Unity renders the updated game to the projector.
13. The projected game output appears on the physical surface.
14. Camera sees the updated physical scene, continuing the loop.

### 6.2 Latency Budget

Target end-to-end latency: below 100 ms when possible.

| Stage | Target Latency |
| --- | --- |
| iPhone capture via Continuity Camera | 5-15 ms |
| Preprocessing | 2-5 ms |
| ML inference | 15-45 ms |
| Post-processing and mapping | 3-12 ms |
| Unity update | 2-8 ms |
| Rendering/projector refresh | 16-33 ms |

The prototype may initially exceed 100 ms. The system should measure every stage so optimization work can be targeted instead of guessed.

### 6.3 Frame Dropping Policy

Real-time interaction is more important than processing every frame.

Rules:

- If inference is busy, keep only the latest available frame.
- Drop stale frames instead of queueing them.
- Include `frame_id`, `captured_at`, `received_at`, `processed_at`, and `sent_at` timestamps in debug metadata.
- Unity should ignore game map updates older than the most recent applied update.

## 7. Data Contracts

### 7.1 Game Map Update Schema

The vision service sends map updates to Unity over WebSocket as JSON during development.

```json
{
    "schema_version": 1,
    "map_id": "map_000123",
    "frame_id": 12345,
    "timestamp_ms": 1777850000123,
    "source": {
        "camera_width": 1280,
        "camera_height": 720,
        "projector_width": 1920,
        "projector_height": 1080
    },
    "latency": {
        "capture_to_receive_ms": 18.2,
        "inference_ms": 24.8,
        "postprocess_ms": 4.1,
        "total_estimated_ms": 72.5
    },
    "objects": [
        {
            "object_id": "obj_42",
            "class_id": 73,
            "class_label": "book",
            "game_type": "platform",
            "confidence": 0.91,
            "state": "active",
            "collider": "solid",
            "bbox_camera_px": [420, 180, 260, 140],
            "centroid_normalized": [0.48, 0.36],
            "polygon_normalized": [
                [0.34, 0.25],
                [0.61, 0.26],
                [0.62, 0.44],
                [0.35, 0.45]
            ],
            "velocity_normalized_per_s": [0.01, -0.02],
            "age_frames": 47,
            "metadata": {
                "area_camera_px": 28500,
                "mask_quality": 0.87
            }
        }
    ],
    "removed_object_ids": ["obj_17"],
    "debug": {
        "model_name": "yolov8n-seg",
        "calibration_id": "calib_2026_05_04_a"
    }
}
```

### 7.2 Object Lifecycle States

Object states:

- `new`: detected for the first few frames but not yet stable.
- `active`: stable and should affect gameplay.
- `lost`: temporarily missing but retained for a short grace period.
- `removed`: no longer present and should be removed from Unity.

Unity should only create gameplay-impacting colliders for `active` objects unless the game intentionally wants instant response.

### 7.3 WebSocket Channels

Recommended development endpoints:

- `ws://localhost:8765/maps`: sends game map updates to Unity.
- `ws://localhost:8765/debug`: optional debug stream for masks, FPS, latency, and calibration status.
- `http://localhost:8765/health`: returns service status.
- `http://localhost:8765/config`: returns current runtime config.
- `http://localhost:8765/calibration`: returns current calibration metadata.

### 7.4 Health Response Example

```json
{
    "status": "ok",
    "camera_connected": true,
    "model_loaded": true,
    "unity_client_connected": true,
    "fps_input": 30.0,
    "fps_inference": 24.5,
    "fps_map_output": 24.5,
    "average_total_latency_ms": 82.4
}
```

## 8. Segmentation Implementation Details

### 8.1 Detection Strategy

Memory Drop only needs to know *where* foreground objects are, not *what* they are. The prototype therefore uses **YOLOv8-seg run as a class-agnostic instance segmenter**: the model runs end-to-end (so it generalises to arbitrary surfaces and lighting without a captured reference plate) but every detected instance mask is relabelled `platform` before leaving the inference layer. A pure-CPU background-subtraction backend is retained as a fallback for environments without GPU/MPS or without model weights.

Default backend (YOLOv8-seg, class-agnostic):

- `YOLOv8n-seg` for fastest early testing; `YOLOv8s-seg` if accuracy proves limiting.
- Input size: start at 640 pixels, benchmark 320/480/640.
- Confidence threshold: start at `0.35`.
- IoU threshold: start at `0.5`.
- Every returned `Result.boxes` / `Result.masks` pair is collapsed to `class_id = 0`, `class_label = "platform"` regardless of the COCO class the model assigned. The model's class head is treated purely as an objectness signal.
- Confidence and mask quality come straight from the model's per-instance confidence.

Fallback backend (background subtraction):

- Convert both the live frame and the reference frame to grayscale.
- Compute `|live - reference|`.
- Threshold at `inference.background_subtraction.fg_threshold` (default `25` on a 0–255 scale).
- Apply morphological close → open with `morph_kernel_px` to remove shadow noise and projector flicker.
- **Phase 4: temporal mask voting.** Keep a ring buffer of the last `temporal_window` binary masks (default 5); a pixel only counts as foreground if it crossed the threshold in at least `temporal_min_votes` (default 3) of those frames. This is the dominant noise filter — single-frame flicker is voted out before contour extraction.
- Drop connected components below `postprocess.min_area_px`.
- Each surviving component becomes one detection labelled `platform` with `class_id = 0`.
- Selected by setting `inference.backend: "background_subtraction"` in `runtime.yaml`. Useful when no GPU/MPS is available or when debugging the rest of the pipeline without ML latency.

### 8.1.1 Tracker stability (Phase 4)

Both backends feed into the same tracker. After greedy IoU matching, the
tracker runs:

1. **Per-vertex polygon EMA** (Phase 3) — resamples the new contour to a
   common point count and blends with the smoothed polygon using
   `polygon_ema_alpha` (default `0.2`).
2. **Stationary-object stability gate** (Phase 4) — if the centroid jump
   is below `stability_centroid_px` AND the area change is within
   `stability_area_ratio`, the EMA alpha is multiplied by
   `stability_quiet_alpha_scale` (default `0.25`). Effect: a stationary
   object's outline freezes hard instead of rippling on noise. A real
   motion exceeds the gate and tracks normally.

Combined with `object_activation_frames=3` and `object_lost_grace_frames=8`,
this rejects per-frame flicker without introducing visible lag for real
motion.

### 8.2 Segmentation Classes

For the Memory Drop prototype there is exactly **one** game-relevant class: `platform`. Every foreground region is treated as a solid 2D collider regardless of its real-world identity. This deliberately removes a large category of bugs (mis-classification flipping a region from platform to hazard mid-round) and lets us ship without curating a per-class dataset.

The YOLO backend still *runs* with its full COCO label set internally — we just discard the class id at the boundary. This means:

- We benefit from the COCO model's generalisation across many object types out of the box.
- We do not need to fine-tune the model for the prototype.
- A future game that wants class semantics can re-introduce them with a one-line change in the YOLO backend (stop collapsing `class_id`) and a corresponding `game_rules.yaml` table; the wire schema already carries `class_label`.

### 8.3 Training and Fine-Tuning Plan

Dataset requirements:

- 500-2,000 labeled images for a useful prototype-specific model.
- Multiple lighting conditions.
- Multiple camera angles.
- Projector on and off.
- Occluded objects.
- Motion blur examples.
- Empty playfield negative examples.

Label format:

- Use polygon segmentation labels when possible.
- Store labels in COCO or YOLO segmentation format.
- Keep class names stable because game rules depend on them.

Training flow:

1. Collect images from the real iPhone/projector setup.
2. Label objects with segmentation polygons.
3. Split into train/validation/test sets.
4. Fine-tune from a pretrained segmentation model.
5. Export model to PyTorch, ONNX, and Core ML as needed.
6. Benchmark accuracy and latency on the MacBook.
7. Freeze a known-good model version for each milestone.

### 8.4 Model Versioning

Every model should have metadata:

```yaml
model_id: "props_segmentation_v001"
base_model: "yolov8n-seg"
trained_at: "2026-05-04"
classes:
    - book
    - cup
    - bottle
    - box
    - hand
input_size: 640
format: "pytorch"
metrics:
    map50: 0.82
    map50_95: 0.54
    average_inference_ms: 24.8
```

AI agents should not silently replace a model without updating model metadata, config references, and benchmark notes.

## 9. Computer Vision Post-Processing

### 9.1 Mask Cleanup

For each detected mask:

1. Resize mask back to original camera frame dimensions.
2. Threshold mask into binary format.
3. Apply morphological close to fill small gaps.
4. Apply morphological open to remove small noise.
5. Remove connected components below class-specific area thresholds.
6. Keep the largest component unless the class is allowed to have multiple parts.
7. Extract contours.
8. Simplify contours.
9. Reject polygons with too few vertices, too little area, or extreme aspect ratio unless allowed by rules.

### 9.2 Polygon Simplification

Use Douglas-Peucker simplification.

Recommended starting value:

- `epsilon = 0.005 * contour_perimeter` for detailed geometry.
- `epsilon = 0.015 * contour_perimeter` for more stable physics geometry.

Unity physics should receive simplified polygons. Very high-vertex polygons can cause poor performance and jitter.

### 9.3 Temporal Stabilization

Moving masks can flicker. Apply temporal stabilization before sending gameplay updates.

Recommended methods:

- Require an object to appear in at least 2 consecutive frames before it becomes `active`.
- Keep missing objects for 3-6 frames before removal.
- Smooth centroids with exponential moving average.
- Smooth polygon vertices only after stable vertex matching is implemented; otherwise smooth centroids and bounding boxes first.
- Use hysteresis thresholds for class confidence.

### 9.4 Object Tracking

Each physical object should receive a stable `object_id`.

Minimum implementation:

- Match detections frame-to-frame using bounding box IoU and centroid distance.
- Preserve ID if IoU is above threshold or centroid movement is plausible.
- Create a new ID if no match exists.
- Mark old IDs as `lost` before removal.

Advanced implementation:

- Use Kalman filtering for centroid prediction.
- Use ByteTrack or SORT if there are many objects or frequent occlusions.

## 10. Calibration and Projection Mapping

### 10.1 Calibration Assumptions

The first implementation assumes:

- The play surface is flat.
- The camera is fixed during a gameplay session.
- The projector is fixed during a gameplay session.
- The camera can see the full projected playfield.
- The projector output can be treated as a 2D plane.

If the camera or projector moves, calibration must be repeated.

### 10.2 Calibration Procedure

Recommended manual calibration flow:

1. Connect projector as a second display.
2. Launch Unity or calibration app on the projector.
3. Project four or more high-contrast calibration markers at known projector pixel positions.
4. Capture the projected markers with the iPhone camera.
5. Detect marker centers in the camera image using OpenCV.
6. Pair camera marker coordinates with known projector coordinates.
7. Compute homography using `cv2.findHomography`.
8. Validate reprojection error.
9. Save calibration to `calibration.yaml`.
10. Display a projected grid and verify that detected camera points align with projected positions.

Recommended marker options:

- ArUco markers.
- Checkerboard corners.
- AprilTags.
- Simple colored circles for a manual prototype.

### 10.3 Homography

For a planar surface, use:

```text
projector_point = H_camera_to_projector * camera_point
```

Where points are homogeneous coordinates:

```text
[x_projector, y_projector, w] = H * [x_camera, y_camera, 1]
x_projector = x_projector / w
y_projector = y_projector / w
```

The inverse matrix maps projector pixels back to camera pixels.

### 10.4 Calibration Quality Metrics

Store these metrics after calibration:

- Mean reprojection error in pixels.
- Max reprojection error in pixels.
- Number of detected markers.
- Camera resolution.
- Projector resolution.
- Timestamp.

Suggested thresholds:

- Good: mean error below 3 projector pixels.
- Acceptable prototype: mean error below 8 projector pixels.
- Poor: mean error above 12 projector pixels; recalibrate.

## 11. Game Design and Mechanics

### 11.1 The First Game: Memory Drop

Memory Drop is a single-target physics puzzle that exercises every part of
the pipeline. **Phase 4 redesign**: the round no longer ends after a single
ball drop — instead the ball is dropped on a fixed interval and the round
only resolves when the player makes the ball touch the target. The player
keeps interacting with their physical objects throughout, and random
obstacles add difficulty.

State machine (owned by Unity, see [`unity-game/Assets/Scripts/GamePhaseController.cs`](unity-game/Assets/Scripts/GamePhaseController.cs)):

| Phase       | Duration (configurable) | Vision behaviour                               | Unity behaviour                                                             |
| ----------- | ----------------------- | ---------------------------------------------- | --------------------------------------------------------------------------- |
| `Idle`      | until player starts     | streams platforms continuously                 | shows title / "press space" prompt                                          |
| `Memorize`  | 3 s                     | streams platforms continuously (debug only)    | randomly picks ball spawn + target spot, projects them brightly, no physics |
| `Build`     | 15 s                    | streams platforms continuously (live preview)  | hides ball/target, projects countdown + faint outlines of detected platforms|
| `Play`      | up to `play_max_seconds` (60 s safety cap) | **continues to stream platforms; colliders update live** | **continuous-drop**: ball respawns every `drop_interval_seconds` (and on off-playfield); spawns N obstacles; round ends only when ball enters target |
| `Result`    | 3 s                     | streams platforms continuously                 | reveals target spot; "WIN" if ball entered the trigger, otherwise "MISS"     |

Spawn rules:

- Ball spawn is sampled uniformly inside the upper third of the normalized playfield.
- Target spot is sampled uniformly inside the lower third, with a minimum normalized distance from the ball spawn (default `0.4`) so the puzzle is non-trivial.
- Obstacles (Phase 4) are sampled in the middle band, avoiding the ball-spawn and target by `min_spawn_distance_normalized * 0.4` and avoiding each other by the same margin.
- A configurable RNG seed in `config/game_rules.yaml` makes rounds reproducible during development.

### 11.2 Object-to-Game Mapping

With the Memory Drop game, every detected foreground region maps to the same game role:

- Foreground region -> `platform` (solid 2D collider, configurable bounciness/friction).
- Empty projected region -> empty space the ball falls through.
- No hazards, no portals, no class-specific behaviours in this game.

Game-rule remapping is a single edit to `config/game_rules.yaml` if a future game brings back per-class behaviour.

### 11.3 Collider Generation

Unity should generate colliders from normalized polygons.

Rules:

- Clamp polygons to the playfield bounds.
- Reject invalid polygons (`< 3` points after simplification, area below threshold).
- Simplify polygons before collider creation (already done by the vision service).
- Apply collider padding in the mapper where possible.
- Use object pooling to avoid allocation spikes.
- Update colliders only when geometry changes enough to matter.
- **Phase 4**: during the `Play` phase the `DynamicColliderManager` keeps updating live so the player can keep nudging real objects to redirect the ball. The `freezeUpdates` flag still exists for any future game that wants a snapshotted level.
- **Phase 4 perf**: hot-path scratch buffers (`HashSet`, `List`, `Vector2[]`, `Vector3[]`) are reused across frames to keep the standalone player allocation-free.

### 11.4 Gameplay Stability Rules

To prevent jittery gameplay:

- Do not update colliders every frame if movement is below a small threshold.
- Keep colliders alive briefly when detections flicker.
- Use visual interpolation for projected object highlights.
- Separate debug visualization from gameplay colliders.
- The vision-side stability gate (Phase 4) freezes a stationary object's smoothed polygon, so the colliders the ball sees are visually stable even with live updates.

## 12. Configuration Files

The project should avoid hardcoded runtime values. Use config files for model paths, thresholds, calibration, and game rules.

Recommended files:

- `config/runtime.yaml`: service ports, frame size, FPS, debug flags.
- `config/model.yaml`: model path, input size, confidence thresholds, class labels.
- `config/calibration.yaml`: camera/projector mapping.
- `config/game_rules.yaml`: class-to-game behavior mapping.
- `config/logging.yaml`: log level and metrics output.

Example runtime config:

```yaml
version: 1
server:
    host: "127.0.0.1"
    port: 8765
video:
    input_width: 1280
    input_height: 720
    target_fps: 30
    process_latest_frame_only: true
inference:
    enabled: true
    device: "mps"
    input_size: 640
    confidence_threshold: 0.35
    iou_threshold: 0.5
    background_subtraction:
        fg_threshold: 25
        morph_kernel_px: 5
        blur_kernel_px: 5
        temporal_window: 5            # mask voting window (Phase 4)
        temporal_min_votes: 3         # mask voting threshold (Phase 4)
        dilate_kernel_px: 0
postprocess:
    min_area_px: 1500                  # raised in Phase 4 to drop noise
    polygon_epsilon_ratio: 0.015
    chaikin_iterations: 2              # spatial corner smoothing (Phase 3)
    polygon_ema_alpha: 0.2             # temporal per-vertex EMA (Phase 4: 0.4 → 0.2)
    polygon_resample_points: 64
    stability_centroid_px: 6.0         # stability gate (Phase 4)
    stability_area_ratio: 0.10         # stability gate (Phase 4)
    stability_quiet_alpha_scale: 0.25  # stability gate (Phase 4)
    object_activation_frames: 3        # raised in Phase 4
    object_lost_grace_frames: 8        # raised in Phase 4
output:
    map_update_rate_hz: 30
    transport: "websocket"
debug:
    show_masks: true
    record_latency: true
```

## 13. Recommended Repository Structure

Suggested project layout:

```text
project-root/
    README.md
    ProjectDocument.md
    config/
        runtime.yaml
        model.yaml
        calibration.yaml
        game_rules.yaml
    docs/
        calibration.md
        data-contracts.md
        development-setup.md
        latency-benchmarking.md
    vision-service/
        pyproject.toml
        README.md
        src/
            vision_service/
                app.py
                camera_input.py
                inference.py
                postprocess.py
                tracking.py
                calibration.py
                mapper.py
                schemas.py
                metrics.py
        tests/
            test_homography.py
            test_polygon_simplification.py
            test_map_schema.py
    unity-game/
        README.md
        Assets/
            Scripts/
                VisionMapClient.cs
                GameMapState.cs
                DynamicColliderManager.cs
                ProjectionCalibrationView.cs
    models/
        README.md
        metadata/
    datasets/
        README.md
    tools/
        calibrate_projector.py
        benchmark_latency.py
        replay_video.py
        record_dataset.py
```

## 14. Implementation Phases

### Phase 0: Technical Spike

Goal: Prove each technical piece independently.

Tasks:

- Use any available camera source on Mac to capture frames.
- Run segmentation model on sample frames.
- Extract polygons from masks.
- Send mock game map JSON to a small Unity scene.
- Render generated colliders and debug outlines.

Exit criteria:

- Unity can display and use polygons received over WebSocket.
- Vision service can produce plausible polygons from a live or recorded frame.

### Phase 1: End-to-End Local Prototype

Goal: Build the full loop with a local camera input.

Tasks:

- Implement Python vision service.
- Implement Unity WebSocket client.
- Implement map schema.
- Implement object lifecycle states.
- Add debug overlays in Unity.

Exit criteria:

- Moving an object in front of the camera updates a Unity collider.
- Unity gameplay reacts to that collider.

### Phase 2: Calibration, Foreground Segmentation, and the Memory Drop Loop

Goal: Align camera detections with the projector, swap the detector for foreground/background segmentation, and stand up a playable Memory Drop round.

This phase is split into three workstreams that can proceed in parallel.

**Workstream A — Calibration & projection mapping** (unchanged from the original plan):

- Implement marker projection view in Unity.
- Detect markers in camera frame.
- Compute homography via `tools/calibrate_projector.py`.
- Save and load `calibration.yaml`.
- Transform polygons into projector/playfield coordinates.
- Validate mean reprojection error below 8 px.

**Workstream B — Foreground segmentation backend**:

- Add `BackgroundSubtractionDetector` to `vision-service`, gated by `inference.backend = background_subtraction`.
- Add `tools/capture_background.py` to record `models/background_reference.png` from the live camera.
- Add unit tests for the diff/threshold/contour pipeline against a synthetic reference.
- Default `runtime.yaml` to the new backend; YOLO becomes opt-in.
- Collapse `game_rules.yaml` to a single `platform` rule (with `unknown` still defined as the safety fallback).

**Workstream C — Memory Drop game loop in Unity**:

- Add `GamePhaseController` (state machine: Idle → Memorize → Build → Drop → Result).
- Add `BallController` (Rigidbody2D + circle collider + win-trigger callback).
- Add `TargetZone` (trigger collider that records hits and renders the target highlight).
- Add `PlayfieldRandomizer` (random ball/target placement with min-distance constraint, optional seed).
- Extend `DynamicColliderManager` with a `freezeUpdates` flag controlled by `GamePhaseController`.
- Wire HUD: phase name, countdown, last result.

Exit criteria for Phase 2:

- A foreground object on the play surface is highlighted at the correct projected location during Build phase (calibration valid).
- A full Memory Drop round can be played end-to-end with the projector + iPhone, ending in either WIN or MISS.
- All vision-service unit tests still pass, including new tests for the background-subtraction backend.

### Phase 3: Playable Game Polish

Goal: Turn the Memory Drop loop into a presentable demo and tame the
visible polygon noise that the raw vision pipeline produces.

Tasks (vision-side):

- **Spatial polygon smoothing** (`postprocess.chaikin_smooth`): Chaikin
  corner-cutting applied to every detected polygon after Douglas-Peucker
  simplification. Configurable via `postprocess.chaikin_iterations` in
  `runtime.yaml`. Default 2 iterations.
- **Temporal polygon smoothing** in the tracker: per-vertex EMA against the
  previous frame's polygon (resampled to a fixed vertex count first so the
  blend is well-defined). Configurable via `postprocess.polygon_ema_alpha`
  and `postprocess.polygon_resample_points`. Defaults `0.4` and `64`.
- These two together turn the Phase 2 raw masks into stable, smooth
  outlines suitable for projection without the player noticing the
  per-frame jitter.

Tasks (Unity-side):

- Visual polish: ball trail, target glow pulse, win/miss VFX flash.
- Score keeping across rounds (round counter, wins/misses, current and
  best streak) with a reset key.
- Difficulty progression: memorize and build durations decay per round
  (clamped to a floor); minimum ball↔target distance grows per round
  (clamped to a ceiling).
- HUD shows current phase, countdown, last result, and the score block.
- Sound effects (operator-supplied audio assets; wired via Unity AudioSource).

Exit criteria:

- A first-time visitor can play a short session without developer intervention after calibration.
- Projected platform outlines are visibly stable from frame to frame (no
  more "shimmering edges" feedback from Phase 2).

### Phase 4: Stability, Continuous-Drop Mechanic, and Build Performance

Goal: address the three pieces of operator feedback after Phase 3 — the
shape was still "noisy / chaotic each frame", a request to make the game
mechanic continuous and dynamic with obstacles, and the standalone build
ran much slower than the editor.

Tasks (vision-side, noise reduction):

- **Temporal mask voting** in `BackgroundSubtractionDetector`: ring buffer
  of the last `temporal_window` binary masks; a pixel only counts as
  foreground if it crossed the threshold in at least `temporal_min_votes`
  of those frames. Defaults: 5 / 3.
- **Stationary-object stability gate** in `Tracker`: when a detection's
  centroid jump is below `stability_centroid_px` AND area change is within
  `stability_area_ratio`, the EMA alpha is multiplied by
  `stability_quiet_alpha_scale`. Effect: a held-still object's outline
  freezes hard.
- Retuned defaults: `polygon_ema_alpha 0.4 → 0.2`, `object_activation_frames 2 → 3`,
  `object_lost_grace_frames 5 → 8`, `min_area_px 800 → 1500`,
  `polygon_epsilon_ratio 0.01 → 0.015`.

Tasks (Unity-side, continuous-drop mechanic):

- `GamePhaseController` rework: `Drop` phase becomes `Play`. The ball is
  respawned every `dropIntervalSeconds` (and immediately if it falls off
  the playfield). The round only ends when the ball enters the target,
  with `playMaxSeconds` as a safety cap. Live colliders **stay updating**
  during Play so the player can keep nudging real objects.
- `ObstacleSpawner` MonoBehaviour: pooled static circular obstacles
  spawned at the start of Play, picked by a new
  `PlayfieldRandomizer.PickObstacles(...)` helper.
- `BallController.RespawnAtMemorizedPosition` + `IsOutOfPlayfield`.
- `config/game_rules.yaml memory_drop`: `drop_timeout_seconds` is replaced
  by `drop_interval_seconds`, `play_max_seconds`, `obstacle_count`,
  `obstacle_radius_normalized`.

Tasks (Unity-side, build performance):

- `DynamicColliderManager` allocation cleanup: reusable scratch buffers
  for `HashSet`/`List`/`Vector2[]`/`Vector3[]`; `SetPath` instead of
  `points = ...` to avoid implicit copies.
- `RuntimePerf` MonoBehaviour: forces `vSyncCount=0`, `targetFrameRate=120`,
  `Screen.sleepTimeout=NeverSleep`, `Time.fixedDeltaTime=0.02` on `Awake`.
- Player Settings checklist documented in `unity-game/README.md`
  (Run-In-Background, IL2CPP, Metal, VSync off in Quality).

Exit criteria for Phase 4:

- The projected outline of a stationary object is locked in place (no
  visible per-frame ripple).
- A round of Memory Drop runs continuously, ending only when the player
  makes the ball touch the target, with obstacles increasing the
  challenge.
- A built standalone player runs at the same frame rate as the Unity
  editor on the same machine.
- All vision-service unit tests still pass (47 at the end of Phase 4).

### Phase 4: Optimization and Robustness

Goal: Improve latency, stability, and reliability.

Tasks:

- Benchmark every pipeline stage.
- Tune model input size and thresholds.
- Convert model to faster runtime if needed.
- Add frame dropping and backpressure handling.
- Improve tracking and flicker reduction.
- Add recorded replay tests.

Exit criteria:

- Average interaction latency is close to target.
- Detections remain stable under expected lighting and object movement.

## 15. Testing Strategy

### 15.1 Vision Unit Tests

Test:

- Homography point transforms.
- Polygon simplification.
- Invalid polygon rejection.
- Mask cleanup behavior.
- Class-to-game mapping rules.
- JSON schema validation.
- Object lifecycle transitions.

### 15.2 Integration Tests

Test:

- Recorded video replay through the full vision pipeline.
- Vision service to Unity map exchange.
- Calibration file loading.
- Map update ordering.
- Dropping stale frames.

### 15.3 Manual Hardware Tests

Checklist:

- iPhone is recognized as a Continuity Camera device within a few seconds of connection.
- Camera orientation is correct.
- Projector display resolution is correct.
- Calibration markers are visible and detected.
- Projected outlines align with physical objects.
- Unity receives map updates.
- Colliders match projected debug outlines.
- Gameplay remains responsive when objects move.

### 15.4 Latency Tests

Measure:

- Capture timestamp to Mac receive timestamp.
- Receive timestamp to inference start.
- Inference duration.
- Post-processing duration.
- Map send timestamp to Unity receive timestamp.
- Unity update to visible projector response when possible.

Use logs and debug overlays to show live latency.

## 16. Performance Guidelines

### 16.1 Inference Performance

- Start with 720p input but run inference at 640 or lower.
- Use latest-frame processing to prevent queue buildup.
- Use Apple Silicon acceleration where possible.
- Benchmark `mps`, CPU, Core ML, and ONNX Runtime if available.
- Reduce inference FPS if game logic can tolerate it; Unity can render at 60 FPS while maps update at 15-30 FPS.

### 16.2 Unity Performance

- Pool generated objects.
- Avoid recreating colliders unless geometry changes significantly.
- Parse network messages off the main thread.
- Apply Unity object changes on the main thread.
- Keep debug rendering optional.

### 16.3 Build vs Editor parity (Phase 4)

The Unity editor hides two whole categories of perf cost that bite the
standalone player. Both are now addressed in code + docs:

1. **Hot-path allocations.** `DynamicColliderManager` reuses scratch
   buffers (`HashSet`, `List`, per-polygon trim arrays) instead of
   allocating per map update. The editor's mono GC absorbs that churn;
   IL2CPP in a built player does not.
2. **Frame-rate caps and OS throttling.** The default Player Settings
   ship with VSync on, no `Application.targetFrameRate`, and (on macOS)
   App Nap can throttle a backgrounded build to ~30 fps. The
   `RuntimePerf` MonoBehaviour sets `vSyncCount=0`,
   `targetFrameRate=120`, `Screen.sleepTimeout=NeverSleep`, and
   `Time.fixedDeltaTime=0.02` on `Awake` so a built player matches the
   editor.

See [`unity-game/README.md`](unity-game/README.md) §"Build performance"
for the corresponding Player Settings checklist (Run In Background,
IL2CPP scripting backend, Metal graphics API, VSync off in Quality).
- Avoid high-vertex colliders.

### 16.3 Network Performance

- Connect iPhone via USB cable for the most stable Continuity Camera feed.
- Avoid sending full masks to Unity during normal gameplay.
- Send polygons and metadata instead of images.
- Keep the vision service WebSocket and Unity on the same machine (localhost) to minimize game map transport latency.

## 17. Logging and Observability

Every runtime module should expose basic diagnostics.

Vision service logs:

- Startup configuration.
- Model load success/failure.
- Camera connection status.
- Input FPS.
- Inference FPS.
- Map output FPS.
- Average and percentile latency.
- Number of active/lost/removed objects.
- Calibration ID and reprojection error.

Unity logs:

- WebSocket connection status.
- Last received frame ID.
- Map update rate.
- Active collider count.
- Dropped or out-of-order map updates.
- Calibration/debug mode state.

Debug views:

- Camera frame preview.
- Segmentation mask overlay.
- Polygon overlay in camera space.
- Projector-space grid.
- Unity collider outlines.
- Latency/FPS panel.

## 18. Error Handling

Required failure modes:

- If the Continuity Camera disconnects or the iPhone is unplugged, keep Unity running and show a disconnected state. Attempt to reopen the camera device at the configured device index on a background thread.
- If model fails to load, service should fail loudly with model path and environment details.
- If calibration file is missing, run in uncalibrated debug mode and block projected gameplay mode.
- If Unity disconnects, vision service should continue processing but report no connected clients.
- If map schema version is unsupported, Unity should reject the update and log the expected version.
- If frame timestamps move backward, mark timing metrics invalid until stream stabilizes.

## 19. Privacy and Security

- Camera frames should stay on the local device/network unless explicitly configured otherwise.
- Do not send camera frames to cloud APIs for the default implementation.
- Do not store recorded frames by default.
- Dataset recording tools must clearly write to a configured local folder.
- Avoid logging personally identifiable information.
- Local service endpoints should bind to `127.0.0.1` by default unless remote access is needed.

## 20. AI Agent Development Instructions

AI agents working on this project should follow these rules:

- Preserve module boundaries: iPhone capture, vision service, calibration, mapper, and Unity runtime should stay separate.
- Do not hardcode model paths, thresholds, ports, or calibration matrices in source code; use config files.
- Do not change the game map schema without updating schema version, documentation, and Unity parser code.
- Use explicit coordinate-space names in transformation functions.
- Prefer recorded replay tests before requiring hardware for every validation step.
- Keep latest-frame processing semantics in the vision pipeline.
- Avoid blocking Unity's main thread with network or parsing work.
- Add or update tests when changing geometry, calibration, schema, or tracking logic.
- Keep debug overlays optional and configurable.
- Document hardware assumptions whenever adding calibration or projection code.
- If performance changes are made, record before/after latency numbers.

## 21. Technical Risks and Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| High latency | Gameplay feels disconnected | Continuity Camera over USB, latest-frame processing, smaller model, acceleration, benchmark stages |
| Poor segmentation under projector light | Incorrect game geometry | Collect dataset with projector on, tune exposure, fine-tune model |
| Calibration drift | Projection no longer aligns | Fixed mounts, quick recalibration flow, reprojection error checks |
| Jittery masks | Colliders flicker | Temporal smoothing, object lifecycle states, geometry thresholds |
| Unity physics instability | Bad gameplay | Simplify polygons, limit vertices, update colliders only on meaningful changes |
| Continuity Camera unavailable | Cannot capture frames | Verify iOS 16+ and macOS Ventura 13+, use USB, check device index in config |
| Overly broad model classes | Wrong game mapping | Use custom props and fine-tuned labels |

## 22. Success Criteria

### 22.1 Technical Success Criteria

- iPhone Continuity Camera delivers frames to the vision service at 720p/30 FPS or better.
- Vision service processes at least 15 FPS for segmentation on target hardware.
- Unity receives game map updates at least 15 times per second.
- Average end-to-end latency is below 150 ms for prototype and targets below 100 ms after optimization.
- Calibration mean reprojection error is below 8 projector pixels for prototype and below 3 pixels for polished demo.
- Object colliders remain stable during normal movement and lighting conditions.

### 22.2 User Experience Success Criteria

- A user can place an object on the play surface and see the projected game react quickly.
- Moving an object visibly changes the game layout.
- Projected highlights or game elements align with physical objects.
- The demo is understandable without developer intervention after calibration.
- The game is fun enough to play for a short session.

## 23. Future Enhancements

- Multiplayer interaction.
- Gesture recognition using hand tracking.
- LiDAR/depth sensing from supported iPhones.
- Physics-aware object interaction.
- AR overlay mode instead of projection.
- Multi-camera support for larger surfaces.
- Automatic recalibration when markers are visible.
- Custom-trained model for game-specific props.
- On-device iPhone inference to reduce Mac workload.
- 3D surface reconstruction for non-planar play areas.
- Editor tools for designing object-to-game rules.

## 24. Summary

This project combines machine learning, computer vision, projection mapping, and interactive game design to create a dynamic system where physical environments directly shape digital gameplay. The recommended implementation uses an iPhone as a system webcam via Continuity Camera, a self-contained MacBook application stack, OpenCV-based calibration, ML segmentation, a structured game map protocol, and Unity projection rendering.

The first milestone should focus on the complete end-to-end loop: detect physical objects, convert them to polygons, map them into projector coordinates, send them to Unity, and make gameplay react. Once that loop is reliable, the project can improve accuracy, latency, calibration quality, gameplay depth, and hardware polish.