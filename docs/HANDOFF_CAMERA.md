# Camera ingestion handoff

Updated 8 December 2026. All changes are local.

## Implemented

The existing MJPEG preview now uses at most two capture workers per backend process. Each worker owns open, read, JPEG encoding and release on one thread, keeps only the latest encoded frame, and retries failed opens, reads and encodes with a 1/2/4/8 second capped delay. A received and encoded frame resets the delay. The response ends on client disconnect and signals its worker to stop; the slot is held until that worker actually exits. A busy preview returns HTTP 429. Stream host validation is unchanged. The response starts with HTTP 200 even when a camera is unavailable, and waits for frames while retrying; it does not imply connectivity. Preview workers do not perform inference or update configured camera status. Restart the local backend to load the change.

OpenCV is asked for five-second open/read timeouts, but the installed backend may ignore them. A blocked call can therefore delay shutdown and hold a slot indefinitely; threads cannot be safely killed. URL-bearing exceptions are not logged by this worker. Native OpenCV/FFmpeg logging behavior is outside its control. Limits are per process, and preview and one-frame probe limits are separate.

## Verification

Focused tests: 6 passed (19 dependency deprecation warnings) with the command below. They cover reconnect after a failed read, same-thread capture ownership, the worker limit, deferred release during a blocked read, response disconnect, host rejection, and the existing one-frame probe. Tests simulate capture and do not use physical cameras, inference models or network streams. Physical-camera reliability, resource consumption and throughput remain unmeasured.

```powershell
cd E:\Multi-camera\backend
python -m pytest tests/unit/test_camera_preview.py tests/unit/test_camera_probe.py -q -p no:cacheprovider
```

## Remaining work and shared integration

Continuous live inference is not implemented. The current video processor is designed around bounded uploaded files and must not be pointed indefinitely at a live source as a substitute: tracker lifecycle, bounded per-track state, observation identity, timestamps, restart behavior and persistence need a deliberate live-session design and local sustained tests. A physical camera is needed for stream compatibility, native timeout behavior, failure recovery and performance measurements; no camera settings have been guessed.

A production integration needs a shared application lifecycle change: in `app/main.py`, start and stop a dedicated live-ingestion manager during application lifespan, await its workers during shutdown, and expose narrowly scoped start/stop and health controls with appropriate authorization. A live inference implementation also needs an agreed bounded execution capacity and a way to isolate a capture backend that ignores timeouts (prefer a managed subprocess with termination and cleanup). These changes were not made in shared files. Existing map status remains configured metadata, and the probe remains a one-frame check rather than continuous health.

## Standalone live-session foundation and coordination request (8 December)

Added `app/services/live_ingestion.py` and `tests/unit/test_live_ingestion.py`. This is an unconnected, process-local asynchronous session foundation, not a camera capture adapter or live inference feature. A manager requires explicit positive session and frame-byte limits, admits up to its capacity, and rejects new sessions after shutdown. Each session retains at most one waiting encoded byte frame in addition to the frame currently being consumed. It replaces older waiting frames, counts drops, retries source failures with bounded exponential delay, discards pending frames on disconnect, and assigns each connection a generation and each session a unique ID. A frame's UTC timestamp is local receipt time, not a camera exposure time. Source and consumer exceptions are not included in snapshots. The consumer must use the session ID and generation to isolate/reset tracker state and establish a separately reviewed event identity and persistence contract; this component does not do so.

Stop is cooperative: a source read, close, or consumer that does not return can keep the task and its admission slot indefinitely. A timed wait or shutdown returns false in that case and does not pretend the work stopped. A consumer already processing a frame may finish after disconnect or stop. The source factory, read, close, and consumer must be nonblocking async operations; the byte limit applies after the source has created a frame and cannot bound decoder/native memory. There is no automatic application start, authorization, source validation, real camera access, durable state, inference, or production subprocess implementation. A process-local session limit is not a multi-worker global limit.

Latest focused check, after inspecting running processes and without models, services, network sources or database fixtures:

```powershell
cd E:\Multi-camera\backend
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest --noconftest -p no:cacheprovider tests/unit/test_live_ingestion.py -q
Remove-Item Env:PYTEST_DISABLE_PLUGIN_AUTOLOAD
```

Result: 3 passed, one pytest configuration warning (asyncio plugin disabled). The tests exercise simulated bounded backlog and shutdown with a blocked source, reconnect after open and oversized-frame failures, timestamps and generation, and consumer failure. They do not establish sustained memory, physical-camera behavior, inference throughput, or safe termination of native capture. Earlier preview checks above remain historical.

**Operations coordination request, before any shared lifecycle/configuration edit:** review an opt-in lifespan integration that creates one manager per backend process with explicit finite capacity, byte and retry limits, stops admission before shutdown, requests all sessions stop, and reports incomplete shutdown without releasing slots early. The capture adapter must run native open/read in a supervised process with bounded IPC, termination and confirmed cleanup before releasing capacity; validate this independently before wiring it in. Agree how capacity interacts with preview, probes, upload inference and multiple backend processes. Shared settings, app lifespan, routes, migrations and policy remain untouched here. Future controls must authenticate reads and restrict start/stop to authorized write roles, revalidate the configured stream host at connection time, avoid credential leakage and record suitable sanitized audit events. Do not expose this foundation as a route until the capture, tracker reset, bounded track lifetime, event identity, timestamp, persistence/replay and shutdown contracts are reviewed and tested. No physical-camera configuration has been selected.

## Supervised capture adapter (8 December, subsequent work)

Added `app/services/live_capture.py`, `app/services/live_capture_worker.py`, and `tests/unit/test_live_capture.py`. This supersedes the earlier statement that there is no subprocess implementation: a standalone adapter now exists, but is **not wired into the application** or validated against physical cameras. It launches one child per connection using the current Python interpreter, passes the source URL through stdin rather than process arguments, suppresses child stderr, requests one JPEG at a time, validates the length before receiving it, and limits frame size. The configured receive timeout covers worker startup/open and each requested read. Failure, timeout, or cancellation initiates child termination; the parent drains stdout, escalates to kill after the configured termination timeout, and waits for actual exit before returning. Session reconnect policy can then create a new adapter. It has no URL authorization or host validation; the eventual caller must perform those checks on each connection. The timeout only applies after process creation, and an unkillable child or stuck consumer can still delay shutdown. OpenCV decoding and JPEG encoding can allocate memory before the encoded byte limit applies; the IPC/session limits do not cap that native memory. No camera exposure timestamp is available.

The adapter has not been integrated into preview, the API, inference, persistence, the shared lifespan, or a production capacity policy. Current preview and probe still have their separate thread limits and limitations. The prior operations coordination request remains open, including process-wide/global resource accounting, authorization, audit, tracker reset, observation identity, and failure/cleanup review. Host allowlisting needs review for DNS changes and redirects, and child/native behavior requires real-camera and target-platform validation. No credentials, camera settings, data, services or weights were changed.

After inspecting processes and waiting for the other project's focused test to finish, the following model-free check ran with only synthetic child processes and a stubbed OpenCV worker (no stream, files, network, database, or inference):

```powershell
cd E:\Multi-camera\backend
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest --noconftest -p no:cacheprovider tests/unit/test_live_capture.py tests/unit/test_live_ingestion.py -q
Remove-Item Env:PYTEST_DISABLE_PLUGIN_AUTOLOAD
```

Result: **9 passed**, one pytest configuration warning because the asyncio plugin was disabled. Coverage includes the real worker protocol with simulated OpenCV, demand-driven reads, oversized output and full-pipe cleanup, blocked-child termination with session shutdown, cancelled-read cleanup, sanitized failure, and the session tests listed above. This is not a sustained-load, hardware, physical-stream, inference, or end-to-end validation. `git diff --check -- app/services/live_capture.py app/services/live_capture_worker.py app/services/live_ingestion.py tests/unit/test_live_capture.py tests/unit/test_live_ingestion.py docs/HANDOFF_CAMERA.md` returned zero but these new files are untracked, so that command did not inspect their contents.

## Cleanup failure ownership and tracker review (8 December, latest)

A source `close()` error previously allowed the session to continue and eventually release capacity without proof that its resources exited. The standalone session now retries idempotent asynchronous close with capped backoff and retains the slot until close succeeds, including during shutdown. Its sanitized state can show `cleanup`; an indefinitely failing or blocked close intentionally holds capacity indefinitely. The source contract requires close to return only after cleanup is complete. The subprocess adapter also retries cleanup on startup failure before propagating that failure, since the caller never receives the adapter in that case, and cancels its stdout-drain task if a cleanup attempt fails. This relies on the adapter's process management and does not protect against a source implementation that falsely reports successful cleanup or a process killed outside application control.

Inspected the existing inference path: `TrackObservationBuffer.tracks` has per-track crop and observation limits but no overall track-count or crop-byte bound, `IOUTracker` uses frame-based aging, and the video processor finalizes tracks and creates IDs around a finite upload job. An indefinite stream cannot safely inherit those assumptions. Before any shared integration, agree explicit maximum concurrent tracks, crop dimensions/bytes, active lifetime and overload/finalization behavior; reset tracker, line-counter and observation state at reconnect boundaries; use monotonic timing for durations and label local receipt timestamps honestly; and define stable, unique event IDs for retry of a single finalized observation without implying exactly-once processing across restarts. Handle dropped frames and source outages explicitly when interpreting frame-based tracker age. These are proposed requirements, not implemented inference or a retention policy. No changes were made to shared ML, database, lifecycle or configuration files.

After the other chat's non-model backend test process exited and running processes were inspected, the following was run:

```powershell
cd E:\Multi-camera\backend
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest --noconftest -p no:cacheprovider tests/unit/test_live_capture.py tests/unit/test_live_ingestion.py -q
Remove-Item Env:PYTEST_DISABLE_PLUGIN_AUTOLOAD
```

Result: **11 passed**, one pytest configuration warning. New checks cover failed source cleanup retaining its session slot until it succeeds, and retrying subprocess startup cleanup. All sources and subprocesses were synthetic; this does not establish real-camera behavior, bounded native decoder memory, model throughput or persistent replay. The shared integration and hardware requests above remain open.
