<div align="center">

# Multi-Camera Traffic Monitoring — Backend API

**FastAPI service that turns traffic-camera video into reviewable vehicle evidence: detection, plate OCR with human review, cross-camera sightings, counting lines, watchlists, alerts and reports.**

[![Live demo](https://img.shields.io/badge/live%20demo-traffic--monitor--frontend.vercel.app-22c55e?style=for-the-badge&logo=vercel&logoColor=white)](https://traffic-monitor-frontend.vercel.app)

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-async%20REST-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![YOLO](https://img.shields.io/badge/Ultralytics-YOLO-111F68)](https://docs.ultralytics.com/)
[![EasyOCR](https://img.shields.io/badge/OCR-EasyOCR-orange)](https://github.com/JaidedAI/EasyOCR)
[![Render](https://img.shields.io/badge/API%20on-Render-46E3B7?logo=render&logoColor=black)](https://render.com/)
[![Neon](https://img.shields.io/badge/DB%20on-Neon-00E599)](https://neon.tech/)

[Live demo](https://traffic-monitor-frontend.vercel.app) ·
[Frontend repo](https://github.com/Harsh28-raj/traffic-monitor-frontend) ·
[Deployment guide](docs/RENDER.md) ·
[Roadmap](docs/ROADMAP.md) ·
[Progress](docs/PROJECT_PROGRESS.md)

<img src="docs/media/demo-tour.gif" alt="Animated tour of the traffic monitoring dashboard" width="900">

</div>

---

## Table of contents

- [What it does](#what-it-does)
- [Live demo](#live-demo)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Main APIs](#main-apis)
- [Local setup](#local-setup)
- [Configuration](#configuration)
- [Deployment](#deployment-vercel--render--neon)
- [Testing and checks](#testing-and-checks)
- [Limitations](#honest-limitations)
- [Roadmap and docs](#roadmap-and-docs)

## What it does

| | Capability |
| --- | --- |
| 🎥 | **Video and image analysis** — bounded uploaded-video processing, YOLO vehicle and plate detection, within-camera tracking, plate-crop selection and EasyOCR reading. |
| 🔎 | **Human-in-the-loop OCR** — reviewers see the source crop, correct readings and keep the original prediction plus full review history. |
| 🗺️ | **Cameras and map** — camera registry with metadata, viewport queries, grouped markers, saved areas, GeoJSON, previews and one-frame connection checks. |
| 🚗 | **Identity and sightings** — plate-based and embedding-similarity (pgvector) matching, trajectories and exact human-verified plate sightings across cameras. |
| 📏 | **Calibration and counts** — opt-in road regions and finite counting lines with directional crossing events and versioned calibration. |
| 🚨 | **Watchlists and alerts** — watchlist history and expiry, reviewed matching, suppression, acknowledgement and resolution. |
| 📊 | **Reports** — filtered evidence reports and CSV export without source-image payloads. |
| 🛡️ | **Access and operations** — cookie sessions, viewer / operator / admin roles, sanitized access audit, persistent jobs with cancel and retry, preview-first evidence cleanup. |

## Live demo

**https://traffic-monitor-frontend.vercel.app**

- The hosted site shows **demo data** (records tagged `source='demo'`): Delhi camera locations, vehicles, detections with synthetic plate images labelled *DEMO*, OCR reviews, watchlist entries, line crossings and alerts.
- Login is required. **Ask the maintainer for demo credentials.**
- The API runs on Render's free tier and sleeps when idle: the first request can take 30 s to about 2 minutes while it wakes up.
- A short screen recording is available in the frontend repository:

<p align="center">
  <a href="https://github.com/Harsh28-raj/traffic-monitor-frontend/blob/main/docs/media/demo-tour.mp4">
    <img src="docs/media/video-thumbnail.jpg" alt="Watch the demo video (MP4)" width="640">
  </a>
  <br><sub>▶ Click the thumbnail to watch the demo video (MP4)</sub>
</p>

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/media/screenshots/dashboard.png" alt="Overview dashboard"><br><sub><b>Overview dashboard</b></sub></td>
    <td width="50%"><img src="docs/media/screenshots/camera-map.png" alt="Camera map"><br><sub><b>Camera map</b> with grouped markers</sub></td>
  </tr>
  <tr>
    <td><img src="docs/media/screenshots/ocr-review.png" alt="OCR review"><br><sub><b>OCR review</b> with source crops and history</sub></td>
    <td><img src="docs/media/screenshots/evidence.png" alt="Evidence search"><br><sub><b>Evidence search</b> and verified sightings</sub></td>
  </tr>
  <tr>
    <td><img src="docs/media/screenshots/alerts.png" alt="Alerts"><br><sub><b>Alerts</b> workflow</sub></td>
    <td><img src="docs/media/screenshots/api-docs.png" alt="Interactive API reference"><br><sub><b>Interactive API reference</b> (<code>/docs</code>)</sub></td>
  </tr>
</table>

More screens are in the [frontend README](https://github.com/Harsh28-raj/traffic-monitor-frontend#screenshots).

## Architecture

```mermaid
flowchart LR
    subgraph Client
        UI["React + Vite SPA<br/>(Vercel)"]
    end
    subgraph Hosted["Hosted (free tier)"]
        API["FastAPI API<br/>Render · ML_ENABLED=false"]
    end
    subgraph Local["Operator machine (full install)"]
        ML["FastAPI + ML pipeline<br/>OpenCV · YOLO · tracking · EasyOCR"]
    end
    DB[("PostgreSQL + pgvector<br/>Neon")]

    UI -- "/api, /health, /ready<br/>(same-origin proxy)" --> API
    API <--> DB
    ML <--> DB
    Video["Uploaded video / images"] --> ML
```

### Processing data flow

```mermaid
flowchart LR
    A[Camera config /<br/>uploaded video] --> B[Frame sampling<br/>OpenCV]
    B --> C[Vehicle + plate<br/>detection · YOLO]
    C --> D[Within-camera<br/>tracking]
    D --> E[Bounded crop<br/>selection]
    E --> F[OCR · EasyOCR]
    F --> G[(Observations<br/>atomic storage)]
    G --> H[Human review<br/>corrections + history]
    H --> I[Search · sightings · map]
    G --> J[Line-crossing counts]
    H --> K[Watchlist match → alerts]
    I --> L[Reports · CSV]
```

The hosted Render service runs **API-only**; the same database is shared with a full local install that does the video/ML processing, so locally processed results appear on the hosted site. See [docs/RENDER.md](docs/RENDER.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

| Layer | Technologies |
| --- | --- |
| API | Python 3.11, FastAPI, Pydantic, asyncio, WebSocket routes |
| Computer vision | OpenCV, Ultralytics YOLO, EasyOCR, PyTorch, NumPy |
| Data | PostgreSQL, pgvector, SQLAlchemy (async), asyncpg, Alembic |
| Security | Cookie sessions, role checks, `X-Requested-With` mutation guard, Origin checks, sanitized access audit |
| Hosting | Render (API), Neon (Postgres), Vercel (frontend proxy) |
| Testing | pytest, Playwright browser validation scripts, release-check script |

## Project structure

```text
backend/
├── app/
│   ├── api/v1/        # camera, review, evidence, watchlist, alert, report, operations APIs
│   ├── ml/            # detection, tracking, bounded OCR, optional perspective, calibration
│   ├── services/      # identity, atomic observation storage, trajectory, alert logic
│   ├── core/          # auth, cooperative persistent jobs, event bus, access audit
│   └── database/      # models and URL handling
├── alembic/           # versioned migrations
├── scripts/           # checks, evaluation, export, demo data, smoke test, README media capture
│   └── legacy/        # historical one-off scripts
├── tests/             # unit and e2e tests
├── docs/              # progress, behaviour, verification and deployment guides
├── render.yaml        # Render blueprint (API-only)
└── requirements*.txt  # full / dev / render (no ML) dependency sets
```

`state/`, `outputs/` and `logs/` are ignored local runtime data and must never be committed.

## Main APIs

The interactive reference is served at `/docs`.

| Route | Purpose |
| --- | --- |
| `/api/v1/auth/` | Session login / logout / current role |
| `/api/v1/cameras` | Registration, viewport map queries, preview and calibration |
| `/api/v1/ml/process-video`, `/jobs` | Uploads, persistent job status, cancellation, retained failed-input retry and input discard |
| `/api/v1/reviews` | Human verification, unchanged original OCR and audit history |
| `/api/v1/evidence` | Filtered detections and exact human-verified sightings |
| `/api/v1/watchlist`, `/alerts` | Expiry / change history and acknowledgement / resolution |
| `/api/v1/reports/evidence` | Bounded reports without source-image payloads |
| `/api/v1/analytics/line-crossings` | Counts separated by calibration / source |
| `/api/v1/system/metrics`, `/audit`, `/retention` | Resources, sanitized access logs, explicit preview-first evidence cleanup |
| `/health`, `/ready` | Process check; models + database readiness |

Existing vehicle, traffic analytics and WebSocket routes remain available.

**Roles:** operators can process, review and acknowledge; administrators manage configuration, watchlists and cleanup; viewers cannot perform mutations. REST mutations require the header `X-Requested-With: anpr-ui`; browser requests use the session cookie.

## Local setup

Requirements: Python 3.11, PostgreSQL with the pgvector extension (the local startup helper uses a named validation container on port 55432; Docker Desktop must be running).

```powershell
python -m pip install -r requirements-dev.txt
# configure .env from .env.example (do not overwrite an existing .env)
python -m alembic upgrade head
python -m scripts.create_account admin --role admin   # prompts for a password
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Backend: `http://127.0.0.1:8000` (API reference at `/docs`)
- Frontend: `http://127.0.0.1:5173` — see the [frontend repo](https://github.com/Harsh28-raj/traffic-monitor-frontend)

Existing local bootstrap credentials may be in `state/INITIAL_LOGIN.txt`; they are not production defaults. Account hashes, signing keys, credentials and runtime files must remain private and ignored. Model weights may download on first initialization.

### Demo data

```powershell
# load, or reload with fresh timestamps
python scripts/seed_demo_extras.py clear
python scripts/manage_demo.py reset
python scripts/seed_demo_extras.py seed
```

`scripts/manage_demo.py` seeds or clears the demo data set (Delhi cameras, vehicles, detections, trajectories and alerts) in the database named by `DATABASE_URL`. `scripts/seed_demo_extras.py` runs on top of it and adds 30 days of history, synthetic plate images labelled *DEMO*, OCR reviews, watchlist entries, alert history and line crossings; its `clear` must run before `manage_demo.py reset` or `clear`. Everything is stored with `source='demo'`. Run both only against a database where demo data is intended.

## Configuration

Key variables (see [.env.example](.env.example) for the full list):

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://…`; Neon `postgresql://…?sslmode=require` and `postgres://` forms are converted automatically |
| `ML_ENABLED` | `false` runs API-only without torch/YOLO/OCR (processing endpoints return 503) |
| `SESSION_SECRET` | Session signing key |
| `AUTH_ACCOUNTS_JSON` | Accounts for ephemeral hosts; generate with `python -m scripts.create_account <name> --role admin --print-env` |
| `CORS_ORIGINS` | JSON list (or comma-separated) of allowed frontend origins |
| `COOKIE_SAMESITE` | `lax` locally; `none` only if the frontend calls the API cross-site over HTTPS |
| `OCR_ENABLED`, `TRACKING_ENABLED`, `REID_ENABLED` | Pipeline stages |
| `OCR_PERSPECTIVE_ENABLED` | Experimental, off by default |
| `MAX_VIDEO_SECONDS`, `MAX_DECODED_FRAMES`, `MAX_UPLOAD_STORAGE_BYTES`, `MIN_FREE_DISK_BYTES` | Processing bounds |

## Deployment (Vercel + Render + Neon)

```mermaid
flowchart LR
    B[Browser] --> V["Vercel<br/>static SPA + rewrites"]
    V -- "/api/*, /health, /ready" --> R["Render web service<br/>alembic upgrade head → uvicorn"]
    R --> N[("Neon Postgres<br/>+ pgvector")]
    L["Local full install<br/>(ML processing)"] --> N
```

1. **Neon** — create a Postgres database; migrations create the schema on first start.
2. **Render** — *New → Blueprint* on this repo; `render.yaml` creates `traffic-monitor-api` (free plan, `requirements-render.txt`, `ML_ENABLED=false`). Set `DATABASE_URL`, `AUTH_ACCOUNTS_JSON` and `CORS_ORIGINS` in the dashboard.
3. **Vercel** — the frontend's `vercel.json` proxies `/api/*`, `/health` and `/ready` to the Render URL, so the session cookie is first-party.
4. **Smoke test** — `python scripts/smoke_live.py` with `SMOKE_USERNAME` / `SMOKE_PASSWORD` set in the environment.

Full step-by-step guide, free-tier behaviour and verification checklist: **[docs/RENDER.md](docs/RENDER.md)**. Other targets: [docs/PRODUCTION.md](docs/PRODUCTION.md).

## Testing and checks

```powershell
powershell -File scripts/check-release.ps1 -Database
python -m pytest tests/unit -q
python -m scripts.validate_review_browser
python -m scripts.validate_operations_browser
python -m scripts.validate_calibration_browser
python -m scripts.validate_watchlist_browser
python -m scripts.validate_admin_operations_browser
```

The default release unit profile excludes the two actual-weight model tests; `-IncludeModels` includes them. Browser scripts require a running local frontend, backend and development admin account; they remove their synthetic fixtures (validation job audit records remain). No script pushes or deploys.

OCR evaluation:

```powershell
python -m scripts.export_review_benchmark --output outputs/review_dataset
python -m scripts.benchmark_current_ocr --stage ocr --images outputs/review_dataset --labels outputs/review_dataset/labels.json
python -m scripts.compare_ocr_perspective --synthetic-smoke
```

An empty or unverified dataset cannot establish accuracy. Perspective correction stays disabled by default.

### Regenerating README media

Screenshots, the GIF and the video are captured from the live site with Playwright:

```powershell
$env:CAPTURE_USERNAME = "<account>"; $env:CAPTURE_PASSWORD = "<password>"
python -m scripts.capture_readme_media
```

It writes to `../frontend/docs/media/` and copies a subset to `docs/media/`. Credentials are read only from the environment.

## Honest limitations

- **Hosted demo uses demo data.** Records on the live site are seeded demo records (plate images are synthetic and labelled *DEMO*), not real traffic.
- **ML runs only locally.** The free Render instance (512 MB, 0.1 CPU) runs API-only; video and image analysis need a full local install against the same database.
- **No field-validated accuracy.** No representative OCR accuracy, cross-camera identity accuracy, count accuracy, throughput or uptime figure has been measured. Model confidence is not measured accuracy.
- **Live ingestion is a foundation.** Supervised capture with reconnect exists as standalone code tested with simulated sources; it is not wired to live inference or validated on physical cameras.
- **Single-process job queue.** Job state under `state/` is lost on a Render restart; database records persist.
- **Cold starts.** The free API sleeps after 15 idle minutes.

## Roadmap and docs

- [docs/ROADMAP.md](docs/ROADMAP.md) — prioritized next steps with "done when" checks
- [docs/PROJECT_PROGRESS.md](docs/PROJECT_PROGRESS.md) — verified features and remaining work
- [docs/RENDER.md](docs/RENDER.md) — hosted deployment
- [docs/CAMERA_MAP_AND_OPERATIONS.md](docs/CAMERA_MAP_AND_OPERATIONS.md) · [docs/CALIBRATION_AND_COUNTS.md](docs/CALIBRATION_AND_COUNTS.md) · [docs/ADMINISTRATION.md](docs/ADMINISTRATION.md) · [docs/PRODUCTION.md](docs/PRODUCTION.md)

---

<div align="center">
<sub>Backend: <a href="https://github.com/Harsh28-raj/ml_module">Harsh28-raj/ml_module</a> · Frontend: <a href="https://github.com/Harsh28-raj/traffic-monitor-frontend">Harsh28-raj/traffic-monitor-frontend</a></sub>
</div>
