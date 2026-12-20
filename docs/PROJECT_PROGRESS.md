# Project progress

Updated: 8 December 2026. All changes remain local.

✓ = implemented and verified for the stated local scope. ✗ = incomplete or awaiting validation.
This checklist does not imply production readiness or a percentage of completion.

| Status | Feature | Scope / remaining work |
| --- | --- | --- |
| ✓ | Local frontend and backend | Startup and API readiness checked |
| ✓ | Login and user roles | Cookie authentication and write permissions tested |
| ✓ | Complete-video analysis | Bundled clips and a 90-frame database-backed run checked |
| ✓ | Vehicle detection and within-camera tracking | Local model/unit tests and demo processing |
| ✓ | Bounded plate-crop selection | Late clear crops replace early poor crops; memory bounded |
| ✓ | OCR source crops and uncertainty display | Review labels and actual crop previews |
| ✓ | Still-image OCR and image limits | Single readings require review; encoded size and pixel limits checked |
| ✓ | Manual OCR review and audit history | Browser correction, history, reload and reopen passed |
| ✓ | Benchmark tooling and reviewed-crop export | Metrics and populated export tested |
| ✓ | OCR split leakage check | Checks exact image hashes, supplied groups and matching positive labels; label and group correctness still require review |
| ✓ | Optional perspective correction | Geometry and synthetic OCR checks; disabled by default |
| ✗ | Verified representative OCR dataset | Need varied, correctly labeled real camera examples |
| ✗ | Validated real-camera OCR accuracy | Demo readings still conflict; no accuracy claim |
| ✗ | OCR retraining and versioned rollout | Requires verified held-out data; weights not replaced |
| ✗ | GPU batching and throughput validation | Compatible hardware/capacity measurements pending |
| ✓ | Interactive camera map | Grouped markers, viewport queries, filters, saved areas and GeoJSON browser checks |
| ✓ | Evidence-based search | Plate/camera/type/date/source/review filters with crops and pagination |
| ✓ | Human-verified sighting timelines | Exact reviewed plate matching; sources separated; missing coordinates break lines |
| ✗ | Validated automatic cross-camera identity accuracy | False-match/fragmentation evaluation pending |
| ✓ | Camera region and line editor | Versioned opt-in geometry, drawing/save/reload checked |
| ✓ | Configured line-crossing engine | Direction, jitter, endpoints, repeat limits, persistence and replay checks |
| ✓ | Line-count evaluation tooling | CSV event matching tested; job export checked against local database; representative ground truth pending |
| ✗ | Field-calibrated traffic counts and occupancy | Representative ground truth and occupancy model pending |
| ✓ | Watchlist and reviewed alert workflow | Expiry, history, review match, suppression, acknowledgment and resolution checked |
| ✓ | Filtered evidence reports and CSV | Bounded server query, original/verified separation and browser CSV check |
| ✓ | Processing dashboard | Queue/stage/progress/attempt/error display and result links checked |
| ✓ | Cooperative cancellation and retry | Queued/running cancellation, retained input retry and manual discard checked |
| ✓ | Failed-upload retention | 24-hour retry window; startup/periodic expiry; safe upload-root cleanup |
| ✓ | Atomic observation storage and event replay | Concurrent same-event replay and injected rollback checks passed |
| ✗ | Distributed exactly-once processing | Local queue/state remains single-process; tracker nondeterminism remains a caveat |
| ✓ | Preview retry controls | Browser retries and bounded backend capture-worker reconnect tested with simulated failures; running backend needs restart to load the latest worker change |
| ✓ | On-demand camera connection check | One-frame probe and permission behavior tested with simulated capture; not continuous health monitoring |
| ✗ | Physical live-camera ingestion and health validation | Real streams, graceful endings, reconnect and sustained inference need field tests |
| ✓ | Access audit implementation | Bounded sanitized route-pattern audit; administrator read and redaction tests |
| ✓ | Resource and audit browser verification | Combined local browser check passed |
| ✓ | Explicit evidence-cleanup API | Signed preview, verified exclusion, stale-version protection and synthetic cleanup checked |
| ✓ | Evidence-cleanup browser verification | Synthetic scoped cleanup and verified-record preservation checked in browser |
| ✓ | Explicit retention preview input | Age field starts blank and is required; no policy selected, latest change not browser-tested |
| ✗ | Complete retention policy | Identity/alert/trajectory/job-history policies need a deliberate retention decision |
| ✓ | Bounded queries and report optimization | Pagination, viewport loading, thin report query; old N+1 report calls removed |
| ✗ | Representative database/load optimization | Large-data benchmarks and index measurements pending |
| ✓ | Local release-check scripts | Prepared for both repositories; individual checks run locally |
| ✓ | Synthetic backup and restore | Isolated database and state markers restored; application compatibility and rollback not tested |
| ✗ | Hosted CI and full deployment validation | Workflow files local only; not pushed/run remotely; container/target rollout pending |
| ✗ | Optional weather and road-incident layers | Deferred until core real-camera workflow is validated |
| ✓ | Local-only work | No commit, push, remote publication or third-party repository code import |

## Latest verification

- 8 December: frontend release checks passed (7 utility tests, lint with 10
  warnings and temporary build). Backend `python -m pytest tests/unit -m 'not
  model' -q -p no:cacheprovider` passed 133, deselected 2, with 19 warnings.
  Tracked backend `git diff --check` passed; untracked files are not checked.
- `powershell -NoProfile -File scripts/validate_backup_fixture.ps1` passed with
  synthetic data and network-disabled local containers: a database marker was
  restored to a separate container and a state marker copied to a separate
  directory. The application, real deployment consistency and rollback were not
  tested. See operations handoff for commands, first-attempt failure and limits.
- Camera handoff now reports 11 simulated live-session/capture tests; its
  standalone components are not wired to live inference. OCR handoff reports 25
  focused model-free tests and requires explicit labels for current benchmarks.
- Eight focused audit and watchlist-input tests passed with plugin autoload and
  the application conftest disabled; two warnings. This is not a full suite.
- Earlier 8 December operations: frontend release checks passed (seven utility tests,
  lint with ten warnings, temporary-directory build and tracked diff check).
  The backup script parses and rejects an existing destination before invoking
  Docker; that early check did not include backup and restore (see latest above).
- The backend non-model suite was interrupted without a result after another
  chat's camera tests appeared; previous backend results below are historical.
  Running frontend/backend and the existing validation database were left intact.
- Camera handoff reports six focused simulated-capture tests passed for bounded
  preview workers and reconnect; actual camera behavior remains unverified. The
  running backend was not restarted to load those changes.
- OCR handoff reports 15 focused model-free tests passed for split and benchmark
  inputs. Export preserves duplicate reviews and requires a new directory; unknown
  labels are not scored. No training, model evaluation or accuracy claim was made.
- Latest backend unit profile: 100 passed, 2 model tests deselected. The added export test and benchmark tests passed separately. The preceding database release checks passed. An earlier full suite after the image endpoint changes passed 88 tests including models.
- Seven frontend map/CSV utility tests passed. Production builds pass; lint has warnings, no errors.
- Local schema migrated through watchlist/audit/acknowledgment support.
- Database checks passed for review, map, verified evidence/reports, calibration,
  concurrent observation replay, watchlist/alert workflow and explicit retention.
- Browser checks passed for review/export, map/saved areas/GeoJSON, verified
  sightings, cancellation/retry/discard, calibration/simulated preview recovery,
  watchlist/review/acknowledgment/resolution, verified CSV export and resource/audit/retention operations.
- An earlier 90-frame end-to-end run stored the expected detection and trajectory.
  Its plate remained unaccepted; this was not an OCR accuracy success.
- After the tracker change, a 90-frame run of `cam 1 .mp4` found no qualifying
  track; a 250-frame run of that clip persisted one detection and trajectory,
  with no accepted plate. Its uniquely scoped camera and evidence were removed.
  The demo run matched an existing vehicle and updated its last-seen fields;
  those fields were not guessed back to their prior values. Job audits remain.
- Synthetic fixtures were removed or rolled back. Actual validation job audit
  entries remain. No real camera calibration was enabled and no real evidence
  was deleted by validation.

## Current work and limits

OCR accuracy, field camera behavior, occupancy, GPU
capacity and production rollout remain open. Optional map context feeds are not
required for the core traffic pipeline and remain deferred.

## Details

- [LOCAL_ROADMAP.md](LOCAL_ROADMAP.md)
- [OCR_REPAIR.md](OCR_REPAIR.md)
- [PERSPECTIVE_CORRECTION.md](PERSPECTIVE_CORRECTION.md)
- [CAMERA_MAP_AND_OPERATIONS.md](CAMERA_MAP_AND_OPERATIONS.md)
- [CALIBRATION_AND_COUNTS.md](CALIBRATION_AND_COUNTS.md)
