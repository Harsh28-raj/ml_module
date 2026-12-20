# Local end-to-end verification — 6 December 2026

Current authentication, persistent jobs, camera preview and deployment status: [HARDENING.md](HARDENING.md). The earlier limitations below are superseded where that report records a change.

The local upload, processing, storage and report workflow was exercised against PostgreSQL 16 with pgvector. This is evidence for the tested paths, not a guarantee of OCR accuracy or production readiness.

## Verified results

- Fresh schema migration through `261206_blacklist` succeeded on the isolated `anpr_validation` database.
- API video test: `cam 1 .mp4`, 250 frames, job `job_cac7571a`, one persisted detection. Vehicle detections, trajectory, history, traffic/camera analytics and alerts endpoints were checked.
- Chromium browser test: upload `cam 2.mp4` using the Video Analysis page, wait for displayed results, then generate a report. Job `job_56f46a1d` completed; the report showed four rows and no JavaScript exceptions were recorded.
- Nine application routes opened in Chromium without JavaScript exceptions.
- Synthetic persistence test verified identity continuity across two cameras, last-seen updates, blacklist alerts, trajectory events and detection storage. Synthetic records and the real video test results remain in the isolated database.
- Frontend production build succeeded; its large-bundle warning remains. The existing 25 unit tests passed after runtime changes; additional regression tests cover event failures, per-upload state isolation and equatorial coordinates.

## Run locally

The session created a git-ignored `.env` pointing at the isolated database. Frontend: `http://127.0.0.1:5173`; API documentation: `http://127.0.0.1:8000/docs`.

With Docker Desktop running, start the backend from its root using `powershell -File scripts/start-local.ps1`. Start the frontend in another terminal with `npm run dev -- --host 127.0.0.1`. Install dependencies first if using a new machine. The startup script uses a localhost-only database port and a development password; it is not a deployment script. Keep the database container to retain its data.

To repeat verification from the backend root:

```powershell
python -m scripts.validate_local_e2e --video '../frontend/src/assets/demo/cam 1 .mp4' --frames 250
python -m scripts.validate_browser --video '../frontend/src/assets/demo/cam 2.mp4'
python -m scripts.validate_persistence
```

The browser script requires Playwright and its Chromium browser (`python -m playwright install chromium`). The scripts create test records and should target the isolated local system, not production.

## Remaining limits

No training dataset was restored and no weights were retrained. OCR readings from test videos are unverified predictions, not accuracy measurements. The live-feed grid still plays bundled files; no physical camera stream has been connected. Authentication/roles, durable jobs, retention, backup/restore, load testing and production deployment remain separate work. The migration repair is tested on a fresh database; an existing deployment with a legacy Prisma schema needs its own schema comparison and backup before upgrading.
