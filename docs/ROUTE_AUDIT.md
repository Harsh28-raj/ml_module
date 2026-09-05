# SIH26-26127 Route Audit Report

## 1. FastAPI Entrypoints Discovered
* **Legacy/Incorrect Entrypoint**: `api/main.py` (Now renamed to `api/legacy_main.py.bak`) - This was a standalone ML-only API that only exposed `/health` and `/ml/process-frame`. 
* **Canonical Unified Entrypoint**: `app/main.py` - This is the primary FastAPI application containing the entire backend (API layer, authentication, DB routes, WebSocket, and ML integration).

## 2. Discovered Routers
The following routers were found in `app/api/v1/` and successfully registered into `app/main.py`:
* `app.api.v1.analytics`
* `app.api.v1.auth`
* `app.api.v1.cameras`
* `app.api.v1.vehicles`
* `app.api.v1.alerts`
* `app.api.v1.websocket_router`

## 3. Registered Routes
The following paths are successfully registered and exposed via `/openapi.json` and `/docs`:

**System & ML Routes**:
* `GET    /health`
* `GET    /ready`
* `POST   /api/v1/ml/process-frame`

**Authentication**:
* `POST   /api/v1/auth/register`
* `POST   /api/v1/auth/login`
* `GET    /api/v1/auth/me`

**Cameras**:
* `GET    /api/v1/cameras`
* `POST   /api/v1/cameras`
* `GET    /api/v1/cameras/{camera_id}`
* `PATCH  /api/v1/cameras/{camera_id}`
* `DELETE /api/v1/cameras/{camera_id}`

**Vehicles & Detections**:
* `GET    /api/v1/search/vehicles`
* `GET    /api/v1/vehicles`
* `GET    /api/v1/vehicles/{vehicle_id}`
* `GET    /api/v1/vehicles/{vehicle_id}/detections`
* `GET    /api/v1/vehicles/{vehicle_id}/trajectory`

**Analytics**:
* `GET    /api/v1/analytics/traffic`
* `GET    /api/v1/analytics/cameras`

**Alerts**:
* `GET    /api/v1/alerts`
* `GET    /api/v1/alerts/{alert_id}`
* `PATCH  /api/v1/alerts/{alert_id}/resolve`

**WebSockets**:
* `WS     /api/v1/ws/stream` (Registered via websocket_router)

## 4. Final Correct Startup Command
```bash
python -m uvicorn app.main:app --reload
```

## 5. Verification Result
**PASS.** The `app.main:app` module contains the unified logic as strictly required by the architectural constraints. The old file `api/main.py` has been neutralized to prevent future confusion. The OpenAPI schema accurately enumerates all the backend routes alongside the ML processes.
