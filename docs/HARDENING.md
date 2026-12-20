Current local feature/verification status: [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md). Atomic replay, review, watchlist, retention and audit behavior are now documented in [PRODUCTION.md](PRODUCTION.md) and [ADMINISTRATION.md](ADMINISTRATION.md); historical limitations below are superseded where those guides record a change.

# Authentication, recovery and deployment — 6 December 2026

## Implemented and tested

- Password-based sign-in using PBKDF2 hashes, signed eight-hour HttpOnly cookies, origin/header checks on writes, and a per-process login attempt limit. Production cookies require HTTPS. Account reset changes the account version and invalidates its previous sessions.
- Viewer: read access. Operator: read, ML processing and alert resolution. Admin: camera management plus operator permissions. WebSocket connections require a session and an allowed browser origin. This is one shared installation, not a multitenant system.
- Persistent job manifests and retained upload files in `state/`. Interrupted and queued jobs are loaded on startup and retried. Completed results remain available after restart. The browser remembers its last video job and resumes polling after reload.
- Camera configuration in the Cameras page and authenticated MJPEG previews in Live Feed. Camera credentials are omitted from camera API responses. `STREAM_HOSTS` must explicitly allow the configured hostname. Open/read timeouts are five seconds. Physical camera compatibility is unverified because no camera endpoint was supplied. Preview does not run continuous ANPR; uploads remain the tested inference path.
- Production Compose, nginx SPA hosting, Caddy TLS/proxy configuration, persistent volumes, and a backup script. Compose configuration and Caddy syntax were validated; production images and an actual deployment were not validated.
- Route splitting reduced the initial frontend JavaScript bundle from approximately 907 kB to 248 kB before compression, eliminating the large-chunk build warning at that point. Unused-code lint findings were reduced; some React effect warnings remain.

## Evidence

33 backend unit tests passed, including permissions, denied cross-origin writes and restart recovery from an interrupted job manifest. The authenticated Chromium workflow passed for sign-in, video upload, displayed results and report generation (job `job_80e07400`, four report rows, zero JavaScript errors).

50 authenticated vehicle-list requests at concurrency five completed successfully: median 0.071 seconds, maximum 0.495 seconds on this machine. This is a read-load smoke test, not a video-inference capacity measurement.

A PostgreSQL custom-format backup of the local validation database restored successfully into a separate test database; nine detection records were present after restore. The forced-process-restart integration command was blocked by automatic approval review with only “blocked by policy” as its reason; live crash recovery remains unverified beyond the unit test.

## Local login and account management

The generated local admin credentials are in the git-ignored `state/INITIAL_LOGIN.txt`. Do not commit that file or the account/session files. Reset the local account using:

```powershell
python -m scripts.create_account admin --role admin
python -m scripts.create_account reviewer --role viewer
python -m scripts.create_account operator --role operator
```

Passwords are entered privately at the prompt and must be at least 12 characters. Delete the initial plaintext credential file after setting a personal password. Restrict filesystem access to `state/`; its contents include account hashes, the session signing key, uploads and recognition results. Sign-out clears the browser cookie; copied tokens remain valid until expiry or an account-version reset.

## Camera configuration

Set `STREAM_HOSTS=["camera-hostname"]` in `.env` and restart the backend. Sign in as admin, open Cameras, and use Add or update camera. In Live Feed, select Open live preview. Do not expose RTSP credentials through frontend environment variables. A preview connection is opened per viewer; use a dedicated media gateway and connection limits for a larger installation. No camera URL was supplied for a physical-stream test.

## Production configuration

Set `DB_PASSWORD` to a long URL-safe random value, `SITE_DOMAIN` to the actual DNS hostname, and optionally `STREAM_HOSTS` to a JSON hostname list. From the backend root:

```powershell
docker compose -f deploy/compose.yml config --quiet
docker compose -f deploy/compose.yml up -d --build
docker compose -f deploy/compose.yml exec backend python -m scripts.create_account admin --role admin
```

DNS must point at the server and ports 80/443 must be reachable for Caddy certificates. The API/database ports are internal. Do not deploy multiple backend replicas: recovery and the queue assume one server process and an exclusive state volume. Existing legacy databases need schema review and backups before migration; the migration repair was tested on a fresh database.

Pause processing and other writes before taking a coordinated backup of the database and state directory. `powershell -File deploy/backup.ps1 -Destination PATH` copies both; protect/encrypt these backups and verify restoration in isolation. A restore needs PostgreSQL with pgvector, `pg_restore` into a new database, and the matching state directory. Do not overwrite a running production database to test a restore.

## Limits still requiring work or inputs

Recovery retries whole jobs and provides at-least-once processing, not exactly-once persistence: a crash after some observations commit may create duplicates on replay. Job history has no automatic retention policy. A distributed durable queue, coordinated transactions/idempotency, quotas, stream capacity limits, audit logging and broader load/penetration tests remain production work.

No labeled image dataset was supplied. `scripts/train_yolo.py` now accepts dataset, epochs, batch, device and seed arguments and writes candidate weights/metrics without replacing the deployed model. Those metrics measure plate detection, not OCR transcription. Use `scripts/benchmark_current_ocr.py` on held-out labeled images before claiming accuracy gains. No weights were retrained and no improvement in real-world OCR accuracy is claimed.
