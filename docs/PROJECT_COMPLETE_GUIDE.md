# Multi-camera project: complete guide and remaining work

Snapshot: 8 December 2026. This document describes local work and reported checks,
not a production deployment or an accuracy guarantee. The camera and OCR work may
change independently; consult the handoffs linked at the end for newer evidence.

## 1. What the project does

This project is a traffic-monitoring application with a React frontend and a
Python backend. It can manage camera information, process uploaded video, detect
and track vehicles within a video, collect plate-image evidence, assist with OCR
review, search reviewed sightings, configure counting lines, manage watchlists,
and produce reports. It also includes local operational tools for jobs, access
auditing, backup and explicitly previewed evidence cleanup.

The central distinction is between an implemented workflow and a validated field
result: local demonstrations and synthetic tests do not establish real-camera
accuracy, sustained live processing, or readiness for production use.

## 2. Repository layout and technology

The workspace contains two separate Git working trees, `backend/` and
`frontend/`. Both contain substantial uncommitted work, including existing
tracked deletions and untracked files. Preserve those changes when continuing.

| Area | Technology and location | Purpose |
| --- | --- | --- |
| Frontend | React, Vite, React Router, Leaflet, Recharts; `frontend/src/` | Pages, camera map, review and operations UI |
| Backend | Python, FastAPI; `backend/app/` | API, authentication, job handling and business logic |
| Data | PostgreSQL with pgvector; `backend/app/database/`, `backend/alembic/` | Camera, detection, review and related persistent records; migrations |
| Video and ML | `backend/app/ml/` | Detection, tracking, crop selection, OCR, calibration and video processing |
| Services | `backend/app/services/` | Observation persistence, identities, alerts, search, trajectories and camera foundations |
| Operations | `backend/deploy/`, `backend/scripts/` | Local checks, evaluation, backups and proposed container deployment |
| Documentation | `backend/docs/`, `frontend/docs/` | Progress, detailed workflows and task handoffs |

Local runtime state, uploads, logs, account information, signing keys, model
weights and configuration may contain sensitive or valuable data. Keep existing
files intact; do not include credentials in documentation or source control.

## 3. How the main workflow fits together

1. A user signs in; the session and role determine which operations are allowed.
2. An operator submits a bounded video or image. A processing job reports its
   status, progress and errors; video analysis can be cancelled or retried where
   its input is retained.
3. The backend detects and tracks vehicles, selects bounded plate-crop candidates,
   and attempts OCR. Readings and image crops are presented as evidence; uncertain
   readings and single-image readings require human review.
4. A reviewer can correct a plate while the original reading and review history
   remain available. Verified plate sightings can be searched and shown on a
   timeline. These are sightings, not proof of a continuous route.
5. Optional camera calibration defines regions and finite counting lines. Events,
   evidence, watchlists, alerts and reports expose different views of the results.
6. Administrators can inspect operational information and request a scoped
   evidence-cleanup preview before any explicit deletion.

Live preview and a one-frame connection probe are separate from uploaded-video
processing. **Continuous live-camera inference is not integrated.**

## 4. Frontend pages

| Page/route | Current purpose |
| --- | --- |
| `/` | Dashboard and overview |
| `/live`, `/video` | Camera/demo viewing and uploaded-video analysis |
| `/cameras`, `/camera-map` | Camera configuration, grouped map markers, saved areas and GeoJSON |
| `/calibration` | Opt-in camera regions and counting-line editing |
| `/ocr-review` | Crop inspection, human correction and review history |
| `/evidence` | Filtered detections and reviewed-plate sightings |
| `/processing` | Processing stages, queue information, cancel, retry and input discard |
| `/watchlist`, `/alerts` | Watchlist maintenance and alert review, acknowledgment and resolution |
| `/reports` | Filtered evidence reports and CSV export |
| `/audit`, `/retention` | Administrator audit and preview-first evidence cleanup |
| `/vehicles`, `/analytics`, `/chat` | Existing tracking, analytics and query interfaces |

Map tiles may contact an external provider. A configured camera status is not a
continuous connection-health measurement. See the [frontend README](../../frontend/README.md).

## 5. Current feature status

✓ means implemented and checked within the stated local scope; it does not mean
field-validated. ✗ means missing, incomplete or awaiting the stated validation.

| Status | Feature | Evidence and limits |
| --- | --- | --- |
| ✓ | Authentication and roles | Cookie sessions and role-based mutations tested locally; viewer, operator and administrator roles are supported. |
| ✓ | Uploaded video and still-image analysis | Local video processing and image limits checked. Demonstration OCR results were not an accuracy success. |
| ✓ | Within-camera tracking and crop selection | Local model/unit and demo checks; crop selection is bounded. |
| ✓ | OCR review and provenance | Corrections, original readings, crop previews and review history checked in a browser. |
| ✓ | OCR evaluation tools | Reviewed-crop export, metrics, split checks and dataset fingerprints implemented; source labels still require independent review. |
| ✗ | Real-camera OCR accuracy and retraining | Representative verified data, held-out evaluation, hardware and a training decision remain necessary. |
| ✓ | Camera map and evidence search | Map, filters, pagination, saved areas, GeoJSON and verified sighting flows checked locally. |
| ✗ | Automatic cross-camera identity accuracy | False matches and fragmentation require representative evaluation. |
| ✓ | Calibration and line counts | Geometry editor, line crossing, persistence, replay and evaluation tools checked; field accuracy is unmeasured. |
| ✗ | Occupancy and field-calibrated counts | Occupancy model and representative ground truth remain to be developed or validated. |
| ✓ | Watchlist, alerts and reports | Local review, alert workflow, filtered reports and CSV checked. |
| ✓ | Processing operations | Dashboard, cooperative cancellation, retained-input retry and discard checked; queue is single-process. |
| ✓ | Observation replay guard | Atomic storage and same-event replay checks passed; this does not give distributed exactly-once processing. |
| ✓ | Preview and probe | Simulated preview reconnect and one-frame probe checked; physical streams and native timeout behavior remain unverified. |
| ✗ | Continuous live inference | Standalone session and supervised capture foundations exist, but are not connected to application lifecycle, routes, inference or persistence. |
| ✓ | Access audit and scoped retention | Sanitized audit and explicit signed cleanup previews checked; verified detections excluded by default. |
| ✗ | Complete retention policy | Rules for other data, legal/operational holds, backups and deletion decisions remain open. |
| ✓ | Local release checks | Frontend and non-model backend profiles passed, with warnings; hosted CI has not run. |
| ✓ | Synthetic backup/restore | A database marker and state marker were restored in isolation; full application compatibility and rollback were not tested. |
| ✗ | Target rollout | Container builds, target configuration, security/load validation, monitoring, recovery and rollback are not established. |
| ✗ | Optional weather/incident layers | Deferred until the core real-camera workflow has been validated. |

## 6. What remains to build and validate

### A. Continuous camera processing

- Agree a bounded resource budget across live capture, previews, one-frame probes,
  uploaded jobs and backend processes. Review capacity and admission control.
- Review and integrate the standalone session manager and supervised capture
  adapter only after agreeing lifecycle and shutdown contracts. Stop admission
  before shutdown and retain capacity until cleanup is confirmed; expose an
  incomplete shutdown honestly.
- Define authorized control and health APIs, sanitized audit records, and stream
  host validation including DNS changes and redirects. Do not expose the current
  foundation as a live inference route before those contracts are reviewed.
- Design tracking for an indefinite stream: bound total active tracks, crop sizes,
  track lifetime and overload behavior. Reset tracker, line counter and
  observation state across reconnects. Define timestamps, dropped-frame handling,
  event identity and replay behavior without promising exactly-once processing.
- Test actual cameras, stream formats, disconnects, reconnects, native timeout
  behavior, resource use and sustained inference on the intended platform.

The existing preview uses a limited number of threads and retries capture, but
native OpenCV operations may ignore timeouts and hold a worker slot indefinitely.
Its HTTP response alone does not confirm camera connectivity. The standalone
subprocess approach has separate limitations and has not been field-tested.

### B. OCR dataset, accuracy and training

- Collect representative images from the intended cameras and conditions, with
  permission and appropriate data handling. Independently review positive and
  negative labels, provenance, duplicates and conflicts.
- Group related vehicles and clips across cameras; freeze and protect a held-out
  split. Run the split checker and record its fingerprints. Exact-byte, group and
  matching-text checks cannot detect every near-duplicate or labeling error.
- Measure exact plate accuracy, character errors, misses, false reads and latency
  on the held-out set. Single-crop benchmarks are not video-consensus or field
  accuracy. Historical benchmark labels are not independently verified.
- Decide whether training is justified and which method to use; review training
  scripts, protect existing weights and evaluate candidate versions before any
  rollout. No model retraining or verified accuracy claim is supported yet.
- Keep perspective correction disabled until representative comparisons show
  whether it helps under the intended conditions.

### C. Traffic, identity and performance

- Gather ground truth for line crossings and evaluate direction, missed events and
  false events at each actual camera calibration. Develop and validate occupancy
  only after agreeing its definition and measurement approach.
- Evaluate cross-camera false matches, missed matches and track fragmentation;
  verified plate timelines must not be treated as proof of uninterrupted tracking.
- Measure CPU/GPU memory, batching, throughput, queue latency, long-running
  stability, database growth, query plans and indexes on representative workloads.
- Decide whether the current single-process job model is sufficient. A distributed
  queue, durable event delivery and stronger retry semantics require separate work.

### D. Operations, retention and release

- Decide retention, access, holds and deletion behavior for evidence, identities,
  alerts, trajectories, jobs, audit files, exports, backups and external copies.
  The evidence tool is only a scoped preview-first cleanup, not a complete policy.
  Its age input starts blank. Failed uploads already have a separate 24-hour
  expiry lifecycle; no new retention period has been selected here.
- Browser-test the latest blank retention input. Do not delete real evidence during
  validation or enable automatic deletion without a deliberate decision.
- Validate a coordinated backup of the actual application database and state with
  writes paused, then restore into an isolated environment and check application
  compatibility. Validate rollback separately against the intended target.
- Review migrations, configuration, dependency and artifact pinning, model cache,
  deployment builds, TLS/networking, monitoring, security, load, incident response
  and access controls for the target environment. Do not run multiple backend
  replicas without redesigning the single-process queue/state assumptions.
- Hosted workflow files are local drafts; hosted CI, publication and deployment
  have not been performed.

## 7. Evidence from local checks

| Check | Result | What it does not prove |
| --- | --- | --- |
| Frontend release script | 7 utility tests passed; lint had 10 warnings; temporary production build passed | Real camera behavior or browser verification of the latest retention-field change |
| Backend non-model unit profile | 133 passed, 2 model tests deselected, 19 warnings | A full model or field acceptance test |
| Camera foundation handoff | 11 focused simulated capture/session tests passed | Physical streams, inference, sustained native memory or persistence |
| OCR handoff | 26 focused model-free tests passed | OCR inference, training or measured accuracy |
| Backup fixture | Synthetic database marker restored to a separate container and state marker to a separate directory | Application/schema compatibility, consistent live backup, target rollback |
| Earlier browser/database checks | Reviews, map, evidence, calibration, jobs, watchlists, reports and retention workflows checked with local fixtures | Current target deployment or field performance |

Tracked `git diff --check` passed in both repositories. Git's diff check does not
inspect untracked files. A running backend may not include later source changes
until deliberately restarted; no restart was performed for these checks.

## 8. Safe local checks and working practices

Inspect running processes and the current handoffs first. Avoid concurrent tests
with the other chats, especially model-heavy work, and do not restart shared
services without coordination. Use isolated databases and unique synthetic
fixtures for mutating checks. Some tests can load application dependencies or
models; inspect their scope and existing resources before running them.

From `E:\Multi-camera\frontend`:

```powershell
powershell -NoProfile -File scripts/check-release.ps1
```

From `E:\Multi-camera\backend`:

```powershell
python -m pytest tests/unit -m 'not model' -q -p no:cacheprovider
git diff --check
powershell -NoProfile -File scripts/validate_backup_fixture.ps1
```

The backup fixture uses locally cached Docker images, creates unique
network-disabled synthetic containers and a temporary directory, and cleans up
its own fixtures. It does not test a real application deployment. Database and
browser validation scripts can create records and may require a running stack;
review their targets and side effects first. Model initialization may download
weights if they are not already available; do not allow downloads under the
current local-only instructions.

Existing configuration, account files, signing keys, weights, logs and data must
not be overwritten. Never print credentials. Do not commit, push, publish, upload
repository data or remotely deploy under the current project instructions.

## 9. Decisions and inputs needed from the project owner

| Needed | Why |
| --- | --- |
| Actual camera access, formats and network environment | Validate preview, connection recovery, calibration and live ingestion. |
| Representative footage and independently reviewed labels | Establish OCR, tracking and counting accuracy. |
| Available CPU/GPU and expected number of streams | Set a realistic resource budget and measure throughput. |
| Desired retention rules and any holds | Define coverage, access and deletion for each data type and backup. |
| Target environment and operating requirements | Validate security, deployment, monitoring, restore and rollback. |
| Training and rollout decisions | Determine whether to develop candidate models after reliable evaluation. |
| Priority for optional features | Decide when weather/incident layers and other deferred work matter. |

## 10. Detailed references and coordination

- [Project progress checklist](PROJECT_PROGRESS.md) and [local roadmap](LOCAL_ROADMAP.md).
- [Camera handoff](HANDOFF_CAMERA.md): latest capture/session work, test results,
  limitations and proposed integration contracts.
- [OCR handoff](HANDOFF_OCR.md) and [OCR data workflow](OCR_DATA_WORKFLOW.md):
  dataset preparation, split checks and evaluation limits.
- [Operations handoff](HANDOFF_OPERATIONS.md): release evidence, backup fixture,
  retention decisions and camera coordination response.
- [Camera map and operations](CAMERA_MAP_AND_OPERATIONS.md),
  [calibration and counts](CALIBRATION_AND_COUNTS.md),
  [OCR repair](OCR_REPAIR.md), and [perspective correction](PERSPECTIVE_CORRECTION.md).
- [Production guide](PRODUCTION.md), [administration](ADMINISTRATION.md),
  [backend README](../README.md), and [frontend README](../../frontend/README.md).

Camera/stream and OCR dataset/training work are owned by their respective chats;
coordinate shared backend configuration, migration and lifecycle changes in the
handoffs before editing. Do not edit another chat's handoff or owned code.
