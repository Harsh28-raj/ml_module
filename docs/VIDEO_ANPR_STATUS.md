# Video ANPR Status

### Implemented
* Video ingestion (via `cv2.VideoCapture`)
* Frame sampling (configurable FPS processing)
* Candidate buffering (In-memory bounded dictionary)
* Best-frame scoring (Area, Confidence, and Laplacian Variance Sharpness)
* Track-aware candidate handling (Isolated candidates per track ID)
* API endpoint (`POST /api/v1/ml/process-video`)
* Deterministic synthetic video tests (`tests/e2e/run_video_test.py`)
* Deterministic unit tests for quality scoring, track isolation, and memory safety (`tests/unit/test_best_frame.py`)

### Verified
* Deterministic Synthetic Video Orchestration (Pipeline Loop)
* Best-Frame Selection Scoring (Laplacian Variance and Confidence logic)
* Track Isolation (Candidates from Track A never mix with Track B)
* Memory Safety (Candidates are cleaned up instantly after finalization)
* API Endpoint Registration (`/docs` routing)

### Blocked
**Real traffic video fixture is currently unavailable, therefore unmocked real-video ML E2E validation is blocked.**

Currently, the E2E orchestration tests run under a deterministic `TEST_MODE=true` dependency injection which mocks the YOLO vehicle detector. The existing genuine ML test `tests/e2e/test_api.py::test_process_frame_endpoint` (which tests image upload) covers the single-frame execution, but multi-frame real video execution cannot be tested until a real `.mp4` traffic recording is added to the repository.

### Next validation

Once a real traffic MP4 is available, we will execute:

`MP4`
→ `YOLO Vehicle Detection`
→ `Tracking`
→ `Best Frame`
→ `Plate Detection`
→ `OCR`
→ `Identity`
→ `Trajectory`
→ `Analytics`
→ `Alerts`

To do this, simply set `TEST_MODE=false` when running the E2E script or uploading via the API.
