# Video ANPR Implementation

## Architecture
The unified FastAPI backend has been updated to support video-to-best-frame ingestion. Instead of executing plate detection and OCR on every single frame, the system now tracks vehicles across multiple frames, evaluates crop quality, and executes the expensive ML components exactly once per vehicle on the sharpest representative frame.

## New Files
* `app/ml/best_frame.py`: Implements `BestFrameSelector`. Calculates visual quality using detection confidence, bounding box area, and image sharpness via Laplacian variance.
* `app/ml/video_processor.py`: Orchestrates frame ingestion from `.mp4` sources using `cv2.VideoCapture`, samples at configurable FPS, and handles finalization of tracks when they are lost.
* `tests/e2e/run_video_test.py`: Mock deterministic test to verify candidate frame tracking and quality scoring.
* `tests/create_dummy_video.py`: Generates a synthetic moving-vehicle video with dynamic blurring to verify the sharpness scoring logic.

## Modified Files
* `app/ml/pipeline.py`: Split the single monolithic `process_frame` into two phases:
  1. `detect_and_track_with_lost()`
  2. `extract_plate_and_identity()`
* `app/main.py`: Added the `POST /api/v1/ml/process-video` REST endpoint.

## Endpoint

```http
POST /api/v1/ml/process-video?camera_id=CAM_01
Content-Type: multipart/form-data

file: <binary mp4>
```

### Sample Response
```json
{
  "status": "success",
  "tracks_processed": 1,
  "tracks": [
    {
      "event_id": "evt_abc123",
      "schema_version": "1.0",
      "track_id": "track_12",
      "camera_id": "CAM_01",
      "timestamp": "2026-09-05T15:30:00Z",
      "vehicle": {
        "type": "car",
        "confidence": 0.9,
        "bbox": [10, 200, 600, 300],
        "color": null,
        "make": null,
        "model": null
      },
      "plate": {
        "text": "MH12DE1433",
        "confidence": 0.89,
        "bbox": [150, 250, 250, 290]
      },
      "reid": {
        "embedding": [...],
        "model_version": "v1.0"
      }
    }
  ]
}
```

## How to Test Locally
Generate the dummy video and run the pipeline mock test:
```bash
python tests/create_dummy_video.py
set PYTHONPATH=.
python tests/e2e/run_video_test.py
```
*(On Linux/Mac use `export PYTHONPATH=.`)*
