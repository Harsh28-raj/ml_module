# Camera map, evidence search and processing controls

All implementation stays local. These pages use the existing React/Leaflet
dependencies; no OSIRIS or WorldMonitor code has been copied.

## Camera map

Open `/camera-map`. Registered cameras with valid coordinates appear as markers.
Nearby markers group into a popup listing the cameras; zooming separates groups.
The viewport query loads at most 1,000 rows and explicitly reports truncation.
Status filters use configured camera metadata, not a continuous connectivity test.
Zero coordinates are valid; missing/out-of-range coordinates are counted separately.

Saved areas are browser-local bounding boxes, limited to 20. They survive reload,
can be reopened and removed, and are not road regions or counting-line calibration.
GeoJSON exports only loaded camera coordinates and public metadata. Stream URLs
and credentials are excluded. Map tiles require internet access and retain
OpenStreetMap attribution; local markers can still render if tiles are unavailable.

A selected camera links to filtered OCR reviews and evidence. An enabled stream
opens only on operator interaction. The preview retries browser load errors at
2, 4 and 8 seconds, stops after three automatic retries, and has a manual retry
button. This is not evidence of actual-camera reconnection reliability; graceful
MJPEG termination and real stream behavior still need hardware tests.

## Evidence and verified sightings

Open `/evidence`. Filters include plate, camera, vehicle type, verification,
source, and timezone-aware dates. Results are paginated and include saved source
crops, original OCR and human verification status. Verification defaults to
human-verified records. All/pending searches match saved accepted OCR or verified
text; speculative candidates are displayed as evidence but not searched as identities.

Verified sightings match the exact reviewed registration within one data source.
Demo and real sightings are never mixed in a journey. The timeline orders recorded
timestamps and reports intervals. Lines connect consecutive known locations and
break at missing coordinates. They are not road routes, proof of continuous
tracking, speed estimates or proof that cloned plates belong to the same vehicle.
Only the first 200 sightings are returned, with an explicit limit notice.

## On-demand camera check

The Cameras page distinguishes configured status from a live check. An
administrator can select **Check stream** to attempt a connection and read one
frame. Results include the check time and indicate a received frame, unavailable
stream, missing configuration, or host not allowed by `STREAM_HOSTS`. The check
does not update camera metadata or run inference. It is not continuous monitoring.
At most two checks run at once; busy requests receive a retry response. OpenCV is
asked to apply five-second open and read timeouts, but support depends on its
FFmpeg backend. Only allow trusted camera hosts and networks. Tests cover simulated
captures and access control, and the page was checked in a browser with mocked API
responses; behavior on a real camera remains to be validated.

## Processing dashboard

Open `/processing`. The page lists queued, processing, completed, failed and
cancelled jobs, with camera, phase, progress, available timings, attempts and errors.
It polls every three seconds and pauses overlapping requests. Historical jobs may
lack timestamps. Result links open the exact selected job rather than an unrelated
last-upload result. Sidebar API readiness is checked against `/ready`; it no longer
claims that all systems are operational without checking.

Operators/admins can cancel queued/running jobs. Cancellation is cooperative:
in-flight CPU inference or reading returns before the next checkpoint stops the
job. The capture waits for its outstanding reader before release. Previously
committed observations remain; cancellation is not a database rollback of the
entire video. Completed/cancelled uploaded inputs are removed.

Failed inputs remain eligible for retry for 24 hours after upload. Retrying uses
the same job ID and stores attempt/error history (last ten attempts). Expired
failed inputs are pruned at startup, submission and every five minutes. Operators
can explicitly delete a retained failed input without deleting its job audit.
If the input is missing/expired, upload again. This is input retention only;
database evidence and job-history retention policies remain separate work.

## Replay and transaction behavior

Video events use deterministic IDs derived from job, camera and track IDs. For
the same event ID, PostgreSQL advisory transaction locks and the unique event
constraint prevent concurrent duplicate detection writes. Identity, detection,
alert and trajectory writes now commit in one observation transaction. A failure
rolls them all back. Service-level intermediate commits are flushes inside this
transaction. Recent unresolved alerts are suppressed for the same type, vehicle,
camera and source for five minutes; demo alerts retain their demo source.

This is not an exactly-once distributed system: tracker/model nondeterminism can
change track IDs on replay, and WebSocket delivery remains best effort. Re-uploading
the same file as a new job is not deduplicated. One backend process still owns
the local queue/state volume; no multi-replica support is claimed.

## Checks

```powershell
python -m scripts.validate_camera_map
python -m scripts.validate_evidence
python -m scripts.validate_observation_replay
python -m scripts.validate_operations_browser
python -m pytest tests/unit -q
```

The map/evidence database checks roll back their fixtures. The replay check
removes its unique test records. The operations browser check removes synthetic
cameras/evidence, but leaves actual cancelled/failed job audit entries. Its invalid
video fixture is explicitly discarded after retry verification. It blocks map tile
requests to keep external tile availability out of local functional checks.
