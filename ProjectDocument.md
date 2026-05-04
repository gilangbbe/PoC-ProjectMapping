# Project Document: Interactive ML-Based Augmented Game Environment

## 1. Project Overview

This project develops an interactive game system that turns real-world physical objects into live game elements using machine learning-based object detection, instance segmentation, semantic segmentation, and projection mapping.

The system uses an iPhone as a system webcam via Apple's Continuity Camera feature, delivering live frames directly to a macOS application on the MacBook with no separate iOS app required. The MacBook application performs real-time computer vision inference, converts detected objects and segmented regions into a structured game map, and projects the resulting game environment onto a physical surface through a projector. Real-world objects can become obstacles, platforms, targets, boundaries, hazards, portals, or interactive zones depending on their class, shape, position, and configured game rules.

The core idea is to transform any physical tabletop, floor, wall, or play surface into a playable adaptive game field in real time. The physical environment becomes the level editor, and the projected game reacts as objects are added, removed, moved, or rotated.

This document is intended to be a technical reference for human developers and AI coding agents working on the project. It defines the target architecture, implementation details, module responsibilities, data contracts, recommended technology stack, calibration method, performance targets, testing approach, and phased delivery plan.

## 2. Product Goals

### 2.1 Primary Goals

- Capture a low-latency live video feed from an iPhone camera.
- Run object detection and segmentation on the MacBook in near real time.
- Convert segmentation outputs into stable game-ready geometry.
- Map real-world object geometry into projected game coordinates.
- Render an interactive game through Unity onto a projector-aligned surface.
- Update gameplay dynamically when objects move, appear, or disappear.
- Keep end-to-end response latency close to or below 100 ms where possible.

### 2.2 Prototype Goals

The first working prototype should prove the full loop:

1. iPhone acts as a system webcam and captures the physical play surface via Continuity Camera.
2. Vision service reads frames directly from the camera input module on the MacBook.
3. Vision service detects and segments objects.
4. Segmented masks are simplified into polygons.
5. Polygons are transformed into projector/game coordinates.
6. Unity receives those polygons and creates colliders or interactive zones.
7. Projector displays gameplay that visibly reacts to object changes.

### 2.3 Non-Goals for the First Prototype

- Perfect recognition of every possible object.
- Full multiplayer support.
- Cloud processing.
- Production-grade iOS app distribution.
- Complex game content pipeline.
- Support for many projectors or cameras at once.

The first version should prioritize a reliable end-to-end technical proof over visual polish or broad object coverage.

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
| ML inference | YOLO segmentation model, PyTorch MPS, Core ML, or ONNX Runtime | Start with YOLOv8n-seg or similar lightweight model |
| Vision post-processing | Python, OpenCV, NumPy | Mask cleanup, contour extraction, polygon simplification |
| Calibration | OpenCV homography, ArUco markers or checkerboard | Maps camera pixels to projector pixels |
| Game engine | Unity | Receives maps, creates gameplay objects, renders projector output |
| Data transport | WebSocket for structured data, UDP optional for fast updates | Sends game map updates from vision service to Unity |
| Configuration | YAML or JSON config files | Stores model, calibration, rules, and runtime settings |

### 3.3 MVP Stack Decision

For fastest implementation, use this stack first:

- Camera input: iPhone connected via USB using macOS Continuity Camera, accessed with `cv2.VideoCapture(device_index)` in Python. No separate iOS app is required.
- Vision service: Python service using OpenCV, Ultralytics YOLO segmentation, NumPy, FastAPI, and WebSockets.
- Game engine: Unity with a C# WebSocket client.
- Calibration: Python/OpenCV calibration script that outputs `calibration.yaml`.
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

- Load the object detection and segmentation model.
- Run inference on each selected frame.
- Return class labels, confidence scores, bounding boxes, masks, and optional embeddings.
- Support configurable inference size and confidence thresholds.
- Use acceleration when available.

Recommended model path:

1. Start with a lightweight instance segmentation model such as YOLOv8n-seg or YOLOv8s-seg.
2. Fine-tune on project-specific objects if generic classes are not reliable.
3. Convert the chosen model to Core ML or ONNX after the prototype is stable.
4. Benchmark PyTorch MPS, Core ML, and ONNX Runtime on the target MacBook.

Model output requirements:

- Object class ID and class label.
- Detection confidence.
- Bounding box in camera pixel coordinates.
- Binary or polygon mask in camera pixel coordinates.
- Optional per-object tracking ID.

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

## 8. Machine Learning Implementation Details

### 8.1 Detection Strategy

The first prototype should use instance segmentation because it gives both object identity and object shape. Semantic segmentation can be added later for region-level understanding, such as floor, wall, table, hand, or background.

Recommended first model:

- `YOLOv8n-seg` for fastest early testing.
- `YOLOv8s-seg` if accuracy is too low and performance allows it.
- Input size: start at 640 pixels, benchmark 320/480/640.
- Confidence threshold: start at `0.35`, tune per class.
- IoU threshold: start at `0.5`.

### 8.2 Segmentation Classes

Initial useful object classes:

- `book`: platform or wall.
- `cup`: obstacle or tower.
- `bottle`: obstacle.
- `box`: platform, wall, or target.
- `person` or `hand`: hazard, cursor, or ignored region.
- `sports ball`: player object or dynamic object.
- `unknown`: fallback obstacle when class confidence is low but mask quality is usable.

For a custom game, create a project-specific dataset with the exact physical props the game expects.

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

### 11.1 First Game Prototype

The first game should be simple enough to validate the technology.

Recommended prototype: projected 2D arena game.

- Player: projected digital character or ball.
- Physical objects: become walls, platforms, hazards, or targets.
- Goal: collect projected items or reach an exit while avoiding hazards.
- Interaction: moving physical objects changes the level layout.
- Win condition: reach target, survive timer, or collect all items.

### 11.2 Object-to-Game Mapping

Objects should be mapped through configuration, not hardcoded in Unity.

Examples:

- Book -> platform or wall.
- Cup -> circular obstacle.
- Bottle -> tower obstacle.
- Box -> wall or target zone.
- Hand -> temporary hazard or ignored object.
- Empty projected region -> walkable area.

### 11.3 Collider Generation

Unity should generate colliders from normalized polygons.

Rules:

- Clamp polygons to the playfield bounds.
- Reject invalid polygons.
- Simplify polygons before collider creation.
- Apply collider padding in the mapper where possible.
- Use object pooling to avoid allocation spikes.
- Update colliders only when geometry changes enough to matter.

### 11.4 Gameplay Stability Rules

To prevent jittery gameplay:

- Do not update colliders every frame if movement is below a small threshold.
- Keep colliders alive briefly when detections flicker.
- Use visual interpolation for projected object highlights.
- Separate debug visualization from gameplay colliders.
- Allow a calibration/debug mode where game physics is paused.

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
postprocess:
    min_area_px: 800
    polygon_epsilon_ratio: 0.01
    object_activation_frames: 2
    object_lost_grace_frames: 5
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

### Phase 2: Calibration and Projection Mapping

Goal: Align camera detections with projector output.

Tasks:

- Implement marker projection view.
- Detect markers in camera frame.
- Compute homography.
- Save and load calibration file.
- Transform polygons into projector/playfield coordinates.

Exit criteria:

- A detected physical object is highlighted in the correct projected location.
- Mean reprojection error is below the chosen threshold.

### Phase 3: Playable Game Prototype

Goal: Create an engaging playable demo.

Tasks:

- Implement player movement or autonomous game entity.
- Map physical objects to game mechanics.
- Add scoring, win/lose state, and restart flow.
- Add visual feedback around detected objects.
- Add calibration/debug mode toggle.

Exit criteria:

- A user can play a short game session using physical objects as level elements.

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