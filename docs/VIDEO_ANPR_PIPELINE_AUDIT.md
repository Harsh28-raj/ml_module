# Video-to-Best-Frame ANPR Pipeline Audit

## 1. Current State of the Repository
* **FastAPI Entrypoint**: `app/main.py` (Unified Application).
* **Video Ingestion**: There is currently **no existing video/RTSP processing loop** inside the backend. The API only exposes a single-frame endpoint (`POST /api/v1/ml/process-frame`). The database schema for `Camera` includes `stream_url`, but no background tasks currently consume it.
* **Frame Flow**: The user uploads an image, it is decoded using OpenCV, and passed sequentially to Vehicle Detection -> Tracking -> Plate Detection -> OCR.
* **Tracking Implementation**: `app/ml/tracker.py` contains `IOUTracker` and `MultiCameraTracker`. It assigns `track_id` to bounding boxes frame-by-frame, but the pipeline does not utilize it to accumulate temporal state for plate detection.
* **Database / Redis**: PostgreSQL persists vehicles, detections, alerts, and trajectories. Redis is not explicitly used yet for active track buffering.
* **Existing Tests**: E2E API tests, tracker unit tests, ML abstraction tests exist, but no video/temporal tests exist.

## 2. Where Best-Frame Selection Should Be Integrated
The best-frame selection must break the strict linear single-frame flow.
Currently: `Frame -> Vehicle -> Plate -> OCR`
Proposed:
1. **Video Processor**: Iterates over frames (with configurable frame sampling, e.g. 5 FPS).
2. **Detection & Tracking**: Runs on every sampled frame. `VehicleDetector` + `MultiCameraTracker` generate `track_id`s and bounding boxes.
3. **Best Frame Candidate Storage**: For each `track_id`, we store crops (in-memory or Redis) and calculate a Quality Score.
4. **Finalization**: When a `track_id` disappears (timeout/lost) OR reaches a maximum candidate limit, the `BestFrameSelector` selects the single best frame.
5. **Plate & OCR**: Only the selected BEST frame is passed to `PlateDetector`, `PlateOCR`, and `VehicleReID`.
6. **Publish**: The resulting best data is published to the internal `event_bus`.

## 3. Files to Modify
* `app/ml/pipeline.py`: Must separate tracking/detection from OCR/Plate detection so they can run asynchronously or deferred.
* `app/main.py` (or a new `app/api/v1/video.py`): Needs a new endpoint (`POST /api/v1/ml/process-video`) to handle video file uploads and process them frame-by-frame.
* `app/ml/tracker.py`: Ensure track termination/loss events can be listened to by the pipeline so we know when to finalize a vehicle.

## 4. Files to Create
* `app/ml/best_frame.py`: Implements `BestFrameSelector` with quality scoring (blur, size, confidence).
* `app/ml/video_processor.py`: A class to decode video streams/files, sample frames, and orchestrate the frame -> tracker -> best frame -> ocr pipeline.

## 5. Files to Remain Unchanged
* `app/ml/plate_detector.py`, `app/ml/ocr.py`, `app/ml/detector.py`: The underlying neural network wrappers should remain exactly as they are.
* `app/services/*.py`: The Identity Engine, Trajectory Engine, etc., should remain unchanged, as they expect a finished detection payload from the EventBus.
