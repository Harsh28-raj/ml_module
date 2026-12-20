# Multi-camera traffic monitoring backend

FastAPI, PostgreSQL/pgvector, vehicle/plate detection, OCR evidence review, camera
calibration, verified sightings, traffic line counts and local operations tools.
All current work remains local; no push or deployment has been performed.

Start with [PROJECT_PROGRESS.md](docs/PROJECT_PROGRESS.md) for verified features
and remaining work. The application is not declared production-ready: real-camera
OCR accuracy, representative load and target deployment still need validation.

## Layout

- `app/api/v1/`: camera, review, evidence, watchlist, alert, report and operations APIs.
- `app/ml/`: detection, tracking, bounded OCR, optional perspective and calibration.
- `app/services/`: identity, atomic observation storage, trajectory and alert logic.
- `app/core/`: authentication, cooperative persistent jobs, event bus and access audit.
- `app/database/`, `alembic/`: schema and versioned migrations.
- `scripts/`: local checks, evaluation, export, training and validation; `legacy/`
  retains historical one-off scripts.
- `docs/`: progress, behavior, verification and deployment guides.
- `state/`, `outputs/`, `logs/`: ignored local runtime data, never credentials to commit.

## Local setup

From this directory, install requirements in a suitable Python environment and
configure `.env` from `.env.example` without overwriting an existing configuration.
A PostgreSQL server with pgvector is required. The local startup helper uses the
named validation container on port 55432; Docker Desktop must be running.

```powershell
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m scripts.create_account admin --role admin
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The account command prompts for a password. Existing local bootstrap credentials
may be in `state/INITIAL_LOGIN.txt`; they are not production defaults. Account
hashes, signing keys, credentials and runtime files must remain private/ignored.
Model weights may download on first initialization. `/health` checks the process;
`/ready` checks loaded models and database access. `/docs` is the API reference.

Frontend: `http://127.0.0.1:5173`. Backend: `http://127.0.0.1:8000`.

## Main APIs

- `/api/v1/auth/`: session login/logout/current role.
- `/api/v1/cameras`: registration, viewport map queries, preview and calibration.
- `/api/v1/ml/process-video`, `/jobs`: uploads, persistent job status, cancellation,
  retained failed-input retry and input discard.
- `/api/v1/reviews`: human verification, unchanged original OCR and audit history.
- `/api/v1/evidence`: filtered detections and exact human-verified sightings.
- `/api/v1/watchlist`, `/alerts`: expiry/change history and acknowledgment/resolution.
- `/api/v1/reports/evidence`: bounded reports without source-image payloads.
- `/api/v1/analytics/line-crossings`: counts separated by calibration/source.
- `/api/v1/system/metrics`, `/audit`, `/retention`: resources, sanitized access logs,
  and explicit preview-first detection-evidence cleanup.
- Existing vehicle, traffic analytics and WebSocket routes remain available.

Operators can process/review/acknowledge. Administrators manage configuration,
watchlists and cleanup. Viewers cannot perform mutations. REST mutations require
`X-Requested-With: anpr-ui`; browser requests use the session cookie.

## Local checks

```powershell
powershell -File scripts/check-release.ps1 -Database
python -m pytest tests/unit -q
python -m scripts.validate_review_browser
python -m scripts.validate_operations_browser
python -m scripts.validate_calibration_browser
python -m scripts.validate_watchlist_browser
python -m scripts.validate_admin_operations_browser
```

The default release unit profile excludes the two actual-weight model tests;
`-IncludeModels` includes them. Browser scripts require a running local frontend,
backend and development admin account. They remove their synthetic fixtures;
validation job audit records remain. No script pushes or deploys.

For evaluation:

```powershell
python -m scripts.export_review_benchmark --output outputs/review_dataset
python -m scripts.benchmark_current_ocr --stage ocr --images outputs/review_dataset --labels outputs/review_dataset/labels.json
python -m scripts.compare_ocr_perspective --synthetic-smoke
```

An empty/unverified dataset cannot establish accuracy. Perspective correction
stays disabled by default. See [PRODUCTION.md](docs/PRODUCTION.md),
[CAMERA_MAP_AND_OPERATIONS.md](docs/CAMERA_MAP_AND_OPERATIONS.md),
[CALIBRATION_AND_COUNTS.md](docs/CALIBRATION_AND_COUNTS.md) and
[ADMINISTRATION.md](docs/ADMINISTRATION.md).
