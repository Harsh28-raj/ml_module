# Implementation Report: Unified AI ANPR Backend

## Existing ML Functionality
- **Plate Detection:** Custom trained YOLOv8 model for Indian License Plates (`models/best.pt`).
- **OCR:** EasyOCR with heuristics for Indian plate patterns, including deduplication logic, `IND` prefix stripping, and character normalisation.
- **Preprocessing:** Contrast Limited Adaptive Histogram Equalization (CLAHE) and denoising.

## New Functionality
- **Unified Architecture:** Migrated the standalone ML FastAPI service into a fully integrated monolithic Python backend utilizing a core `MLPipeline`.
- **Vehicle Detection:** Introduced a general object detector (`yolov8n.pt`) to detect standard vehicle classes (car, truck, bus, motorcycle) prior to cropping plates.
- **Multi-Camera Tracking:** Implemented an IOU-based `VehicleTracker` (SORT-style) that independently tracks vehicles across frames for each camera stream.
- **Vehicle Re-Identification (Re-ID):** Implemented a `VehicleReID` abstraction and fallback visual similarity extractor utilizing `torchvision.models.resnet50` for extracting 2048-d semantic embeddings.
- **Core Services Engine:** 
  - `IdentityEngine`: Uses exact plate matches and embedding Cosine Similarity (fallback to pgvector in production) to identify unique vehicles.
  - `TrajectoryEngine`: Maintains sequential camera transitions.
  - `AnalyticsEngine`: Computes traffic densities (HIGH, MEDIUM, LOW) across cameras.
  - `AlertEngine`: Creates mock alerts for missing or low-confidence readings.
- **Database Layer:** Fully structured SQLAlchemy schema leveraging `pgvector` for scalable Re-ID vector searches.
- **Event Bus:** Asynchronous decoupled memory queue for broadcasting events across engines.
- **Realtime WebSocket:** Fan-out `vehicle.detected` and `trajectory.updated` events.

## Architecture
```text
CCTV / VIDEO
     |
     v
 +----------------------+
 |   Unified Python App |
 |      FastAPI         |
 +----------------------+
     |
 +---+------------------+
 |                      |
 v                      v
ML Engine          Core Engines & API
 |                      |
 v                      v
YOLO (Vehicle)          Identity
Tracker                 Trajectory
YOLO (Plate)            Analytics
OCR                     Alerts
Re-ID                   WebSocket / REST
 |                      |
 +---------+------------+
           |
           v
  PostgreSQL (pgvector) & Redis
```

## APIs
- `GET /health`, `GET /ready`
- `GET /api/v1/analytics/traffic`, `GET /api/v1/analytics/cameras`
- `POST /api/v1/ml/process-frame`
- `WS /ws`

## Database
- `users`, `cameras`, `vehicles`
- `detections`, `vehicle_embeddings` (pgvector 2048-dim), `trajectory_events`
- `camera_transitions`, `alerts`, `audit_logs`

## Testing & Performance
- Full end-to-end simulation via `scripts/run_demo.py` verifying detection, tracking, identity assignment, and trajectory building.
- FastAPI E2E tests included via `tests/e2e/test_full_pipeline.py`.
- **Latency Notes:** Re-ID feature extraction (ResNet50) and YOLOv8n object detection add marginal latency alongside EasyOCR.

## Known Limitations
- The provided `best.pt` YOLO model only detects license plates. The pipeline now cascades from a general vehicle detector to the plate detector.
- Tracker is simplistic (IOU based). In a highly occluded scenario, BoT-SORT / ByteTrack via Ultralytics natively is recommended.
- Re-ID is based on generic ImageNet features. True Re-ID requires a model trained with triplet loss on vehicular datasets.

## Future Improvements
- Replace ResNet fallback with OSNet or FastReID model checkpoints.
- Kafka Event Bus for distributed processing.
- Authorized VAHAN integration for actual owner lookup.
