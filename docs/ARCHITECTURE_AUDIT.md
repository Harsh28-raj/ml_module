# Architecture Audit: Existing ML Project

## 1. Existing Architecture & Strengths
- **Implementation**: The existing repository (`ml_module`) contains a standalone FastAPI service (`api/main.py`) that loads a single `yolov8n.pt` model and an `easyocr` reader.
- **Pipeline Structure**: Detection and OCR logic are encapsulated in `scripts/ocr_pipeline.py`. It is a synchronous process exposing `process_frame()` and `process_image()` functions.
- **Deduplication**: Contains an effective union-find deduplication logic based on IoU and IoM to prevent over-merging overlapping plate boxes.
- **OCR Normalisation**: Employs heuristic coercion based on Indian number plate patterns (LL-DD-XX-DDDD) which improves character accuracy when OCR confidence is above 0.5. It also attempts to strip the "IND" prefix.
- **Dependencies**: Explicitly uses `torch` CPU builds to prevent bloat, `ultralytics`, `easyocr`, `opencv-python-headless`, and `fastapi`.

## 2. Existing Limitations & Missing Features
- **No Vehicle Tracking**: Multi-frame tracking is completely absent (`track_video.py` was never built). Each request is treated in isolation.
- **No Re-ID**: Re-Identification model and embedding logic do not exist.
- **Hardcoded Values**: `vehicle_type` is hardcoded to `"car"` in the FastAPI endpoint because the model only predicts the `license_plate` class.
- **Slow Inference**: The pipeline was benchmarked on CPU, leading to 2-16s per frame latency. GPU support was disabled in EasyOCR explicitly (`gpu=False`).
- **Separation of Concerns**: It currently operates as an independent API (`POST /ml/process-frame`). The SIH requirement strictly demands a *unified* architecture where this pipeline is an internal python service.
- **Accuracy Constraints**: Real-world exact match reading accuracy is low (~46.7%) largely due to low-resolution test crops and synthetic training data bias.

## 3. What Can Be Reused
- **`scripts/ocr_pipeline.py` logic**: The preprocessing steps (`preprocess_crop`, `deduplicate_boxes`, `group_into_rows`, `normalise_plate`, `strip_ind_prefix`) are robust and should be directly integrated into `app/ml/ocr.py` or `app/ml/plate_detector.py`.
- **YOLOv8 Weights**: `models/best.pt` can be reused directly for plate detection.
- **OCR Reader Setup**: The `easyocr` initialization can be reused (but needs to be configurable for GPU support).

## 4. What Must Be Refactored
- **API Server Removal**: `api/main.py` needs to be removed as a standalone server. The endpoint logic will be converted into `app/ml/pipeline.py` as an internally callable class (e.g., `MLPipeline`), avoiding HTTP loopback.
- **Device Configuration**: Change `gpu=False` in `easyocr.Reader` and model `.predict` calls to be responsive to a `DEVICE=auto` config.
- **Dependencies**: Remove `opencv-python-headless` from strict constraints if needed, but adapt `requirements.txt` into a larger unified one including `asyncpg`, `sqlalchemy`, `alembic`, `redis`, `websockets`, etc.

## 5. What Must Be Added
- **Multi-Object Tracking**: Needs ByteTrack or BoT-SORT integrated seamlessly with YOLO.
- **Vehicle Detection**: Currently, only plates are detected. We need a general vehicle detector (perhaps standard YOLOv8 COCO weights) to get vehicle boxes for tracking and Re-ID, from which plates are then cropped.
- **Vehicle Re-ID**: Abstract interface `VehicleReID` (e.g., using `torchvision.models` like ResNet or similar pre-trained Re-ID model if we can't find a specific one, or just a placeholder semantic embedding model) using pgvector.
- **Services Layer**: Identity, Trajectory, Analytics, Alerts, Registry Providers.
- **Database & Storage**: PostgreSQL + pgvector for persistence and semantic similarity; Redis for active state and caching.
- **WebSocket & REST APIs**: City-wide unified dashboards.
- **Event Bus**: In-memory pub/sub to distribute tracking and detection events to Identity, Trajectory, and Analytics engines without Kafka.
- **Containerization**: A unified `Dockerfile` and `docker-compose.yml` combining everything.

## 6. Migration Plan
1. **Initialize `sih-anpr`**: Scaffold the required directory structure.
2. **Port ML Logic**: Copy `ocr_pipeline.py` and `models/best.pt` into `app/ml/` and refactor into classes.
3. **Build Core & Database**: Implement SQLAlchemy models, pgvector, and database session handling.
4. **Implement Tracking & Re-ID**: Integrate BoT-SORT/ByteTrack and a Re-ID embedding extractor.
5. **Build Services**: Implement Identity Engine, Trajectory Engine, and Analytics.
6. **API & Websocket**: Wire up FastAPI routes and WebSocket fanout.
7. **End-to-End Test**: Run the pipeline with simulated video/image frames to ensure all components collaborate inside the unified memory space.
