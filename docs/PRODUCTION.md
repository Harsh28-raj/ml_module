# Production readiness and operations

This is an implemented local application with tested workflows, not a verified
production deployment. [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md) is the current
feature checklist. Earlier audit documents are historical where superseded by
that checklist and the guides linked below.

## Implemented locally

- Session authentication, viewer/operator/admin permissions, protected mutations
  and WebSockets, sanitized bounded access audit and administrator audit UI.
- Complete bounded video analysis, persistent single-process jobs, cooperative
  cancellation, failed-input retry/expiry and resource measurements.
- Atomic identity/detection/alert/trajectory storage and same-event replay guards.
- Source-separated evidence, human OCR review/audit, verified sighting timelines,
  camera map/calibration, finite-line counts, watchlist/alert actions and reports.
- Explicit preview-first database evidence cleanup with verified records excluded
  by default. No automatic database deletion policy is enabled.

## Deployment preparation

Use `deploy/compose.yml`, not the historical root development Compose file, as
an initial deployment definition. It includes persistent database/state volumes,
internal API/database ports and a Caddy proxy. Set a strong URL-safe `DB_PASSWORD`
and the real `SITE_DOMAIN`, configure `STREAM_HOSTS`, review retention/access
requirements and prepare backups. The deployment Compose explicitly selects real
rather than mixed demo data. No target domain/server was supplied or deployed.

```powershell
docker compose -f deploy/compose.yml config --quiet
# After local checks, capacity testing and target configuration review:
docker compose -f deploy/compose.yml up -d --build
docker compose -f deploy/compose.yml exec backend python -m scripts.create_account admin --role admin
```

DNS/TLS, camera network access and target host security remain deployment work.
Do not use multiple backend replicas: the local queue, recovery and state volume
assume one exclusive process. Model downloads/cache placement, cold-start memory,
container builds and the target's CPU/GPU capacity must be tested. The source
requirements are not a fully reproducible platform lock; scan/pin dependencies
and artifacts for the actual release environment.

## Release checks

From the backend root:

```powershell
powershell -File scripts/check-release.ps1 -Database
# Explicit cached-weight model tests:
powershell -File scripts/check-release.ps1 -IncludeModels
```

From the frontend root:

```powershell
powershell -File scripts/check-release.ps1
```

These do not deploy, commit or push. Hosted workflow definitions are local drafts
until the owner pushes them and sees them run; no GitHub CI execution is claimed.
Their action tags were checked against the upstream releases:
[checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1),
[setup-python v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0),
[setup-node v7.2.0](https://github.com/actions/setup-node/releases/tag/v7.2.0).

Use a fresh PostgreSQL/pgvector database to validate the full migration chain and
`alembic check` for model/schema drift. Back up legacy databases before migration.
Replay guards are per deterministic event ID; tracker nondeterminism and new
uploads can still create different events. WebSocket delivery is best effort,
not a durable transactional outbox. A distributed broker/outbox is separate work.

## Accuracy and field acceptance

Do not claim a real-camera OCR accuracy score from the small demo or generated
plate tests. Current demo readings conflict. Build verified held-out examples,
split by vehicle/clip, and measure exact plates, character errors, false/missed
reads and latency before replacing weights or enabling perspective correction.
No OCR weights were retrained. Candidate plate-detection training is not itself
OCR transcription training.

Actual streams, field-calibrated counts, sustained throughput, fragmentation,
false identity matches, graceful stream termination and occupancy are not
validated by synthetic tests. Straight sighting lines are not road routes or
continuous tracking, and displayed model scores are not accuracy guarantees.

## Recovery, backups and retention

Pause writes and processing for coordinated database/state backup.
`deploy/backup.ps1` requires a new destination path and copies both database and
state; a failed run may leave a partial destination that must be reviewed. It uses
a unique temporary dump in the database container and attempts to remove it;
check any cleanup warning. Test restores in a separate database. Protect the
account hashes, signing key, runtime uploads, logs, exports and backups. Never
commit `.env`, bootstrap login files or state. Roll back application code together
with compatible schema/state; do not blindly downgrade migrations holding data.

Review input/duration/storage defaults, ingress body limits, disk quotas, rate
limits, access auditing, data deletion, backup retention and job-history growth.
The evidence cleanup tool has a deliberately narrower scope than a full retention
policy. A release still needs representative load/security testing, monitoring,
an incident procedure and a validated target rollback.

See [ADMINISTRATION.md](ADMINISTRATION.md),
[CAMERA_MAP_AND_OPERATIONS.md](CAMERA_MAP_AND_OPERATIONS.md),
[CALIBRATION_AND_COUNTS.md](CALIBRATION_AND_COUNTS.md), and
[PERSPECTIVE_CORRECTION.md](PERSPECTIVE_CORRECTION.md).
