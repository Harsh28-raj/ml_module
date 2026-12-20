# Administration and evidence lifecycle

## Roles and access auditing

Viewers read evidence and reports. Operators upload/process, correct OCR and
acknowledge/resolve alerts. Administrators configure cameras/calibration, manage
watchlists, read access audits and explicitly clean evidence.

`/audit` shows recent authenticated HTTP requests from bounded local rotating
logs: username, role, method, route pattern, status, duration and completion.
Bodies, cookies, tokens, raw record IDs and query strings are not recorded.
Raw Uvicorn URL access logging is disabled for new server runs. Existing older
logs are not retroactively rewritten. Long stream requests are recorded when
they finish. WebSocket event delivery has separate authentication but no complete
per-message audit. These local files are not tamper-proof compliance evidence.

Audit logs rotate at 2 MB with five backups. This is size-based retention, not a
chosen organization-wide retention period. The UI is administrator-only. The
resource endpoint reports the API process RSS, host memory, normalized process
CPU and free workspace disk. The first CPU sample is intentionally unavailable.
It is not a GPU throughput or representative load benchmark.

## Watchlists and alert actions

`/watchlist` supports administrator add/update/remove with reasons and optional
future expiry. Changes keep reviewer/time and before/after records. Expired
entries do not generate new matches. OCR review can generate a human-reviewed
watchlist match without replacing the original OCR or silently merging identities.
Automatic consensus matches carry a separate verification label.

Recent unresolved matches are suppressed per type, vehicle, camera, source and
plate for five minutes. Alert acknowledgment and resolution keep reviewer/time
history. Repeated acknowledgment does not append duplicate actions. Resolved
alerts can generate a later new match; a watchlist match remains a prompt for
review, not proof of identity or wrongdoing.

## Explicit evidence cleanup

`/retention` previews database evidence older than a chosen number of days and
within a chosen source/camera. The default source is demo, default age is 30 days,
and human-verified detections are excluded. No automatic database cleanup is
configured by this feature.

The preview covers at most 500 oldest matching detections. It reports linked
review/embedding counts, signs the exact detection IDs/review versions to the
administrator, and expires after ten minutes. Applying requires a separate
explicit UI confirmation. Single-use action markers prevent repeated application.
If evidence/review versions changed, a new preview is required. Deletion of the
selected detections, linked review records and embeddings is one transaction.

This tool does not erase every copy of a plate: job result JSON, exported files,
vehicle identities, alerts, watchlist audits and trajectories are retained. An
organization-wide policy and coordinated cleanup of those stores remain open.
Backups also need their own retention decision. No real evidence was deleted by
validation; synthetic fixtures were isolated by unique camera IDs.

Failed video uploads have a separate bounded lifecycle: 24 hours for retry, with
expiry at startup/submission and every five minutes. Completed/cancelled inputs
are removed. Operators can explicitly discard a retained failed input. The job
record and its attempt history remain.

## Resource limits

Defaults are 250 MB per upload, 2 GB total in `state/uploads`, at least 512 MB
workspace disk free, ten minutes and 18,000 decoded source frames per analysis.
Still-image endpoints limit uploads to 10 MB and 20 million pixels by default;
JPEG, PNG, WebP and BMP are accepted. These limits are configurable with
`MAX_IMAGE_BYTES` and `MAX_IMAGE_PIXELS`. Multipart parsing precedes these checks,
so an ingress body limit is still required.
Bounded samples of longer files are permitted within decoded-frame/time limits.
Unknown frame counts are guarded during decoding. Input copies are removed on
quota/validation failure. These settings are configurable in `.env`; raise them
only after measuring the target machine. Production ingress must also enforce
request-body limits, since multipart parsing occurs before endpoint validation.

## Verification

- `scripts.validate_watchlist`: real DB expiry, history, human review match,
  suppression, acknowledgment/resolution and idempotent action tests, rolled back.
- `scripts.validate_retention`: signature, exact scope, verified exclusion,
  changed-review conflict, linked cleanup and single-use token tests, rolled back.
- `scripts.validate_watchlist_browser`: complete local UI workflow and CSV export,
  with synthetic records removed.
- `scripts.validate_admin_operations_browser`: real resource/audit display and
  confirmed cleanup of one uniquely scoped synthetic row, preserving its verified
  companion. Remaining fixtures are removed.
- Unit tests check audit redaction/admin permission, upload cleanup, bounded video
  analysis, expiry, role permissions and cooperative cancellation.
