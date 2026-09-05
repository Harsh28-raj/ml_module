# SIH26-26127 Test Audit & Gap Analysis

## 1. Current Architecture
The application correctly follows a unified monolithic Python pattern (FastAPI).
- **Core Server**: `app/main.py`
- **ML Pipeline**: `app/ml/` orchestrates `VehicleDetector` (yolov8n), `MultiCameraTracker`, `PlateDetector` (custom YOLO), `OCR` (EasyOCR), and `VehicleReID` (ResNet50).
- **Engines**: `IdentityEngine`, `TrajectoryEngine`, `AnalyticsEngine`, `AlertEngine` communicate asynchronously via `app/core/event_bus.py`.

## 2. Implemented Components
- FastAPI scaffold with lifespan events to load ML models once.
- SQLAlchemy database schema leveraging `pgvector` (`app/database/models.py`).
- WebSocket fanout logic (`app/realtime/websocket.py`).
- `docker-compose.yml` for standing up Postgres (pgvector) and Redis.

## 3. Missing or Incomplete Components (Gaps to Fix before Testing)
- **Database Migrations:** The `alembic` directory is missing. Must run `alembic init` and generate migrations.
- **Engine State:** Currently, `IdentityEngine` and `TrajectoryEngine` use in-memory dictionaries for the demo scope. They MUST be wired to SQLAlchemy `async_session` and PostgreSQL to pass Phases 3 & 14.
- **REST Endpoints:** Only `/health`, `/ready`, `/ws`, `/process-frame`, and mock analytics endpoints exist. The full REST suite requested in Phase 21 (`/api/v1/vehicles`, `/api/v1/cameras`, `/api/v1/alerts`) is missing.
- **Authentication:** No JWT / RBAC implementation exists (requested in Phase 23).
- **Test Coverage:** `tests/e2e/test_full_pipeline.py` only covers `/health` and a single black-frame test on `/process-frame`. Need to implement unit and integration tests covering the engines, tracker, and DB.

## 4. Hardcoded Values & Suspicious Implementations
- `IdentityEngine` hardcodes `0.75` cosine similarity threshold.
- `TrajectoryEngine` mocks "current location" using dictionaries.
- `app/main.py` uses global singleton `ml_pipeline`, which is fine but could be handled via FastAPI state.
- `VehicleReID` uses `torchvision.models.resnet50` which is a generic image classifier feature extractor, not a triplet-loss trained Vehicle Re-ID model (This must be documented clearly in the report as per the prompt).

## 5. Dependency Issues
- Dependencies are correctly specified in `requirements.txt` and successfully resolved locally in the test environment (cv2, torch, etc.).
- No `.env` template exists.

---

**Conclusion:** The structural architecture is exactly as requested (unified backend). However, the internal engines (Identity, Trajectory, Analytics) must be refactored to use the PostgreSQL database rather than memory, the missing REST routes must be added, and an extensive test suite must be built to validate the 30 phases.
