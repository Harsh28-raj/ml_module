# Local Development Guide

## Unified Platform Startup

The SIH26-26127 platform is built as a **Single Unified Python Application**. It integrates the FastAPI backend and the PyTorch/YOLO/EasyOCR ML pipeline inside the same instance. 

> [!WARNING]
> Do **NOT** use `api/main.py`. This is an obsolete legacy file. The primary and sole application module is `app/main.py`.

### 1. Starting the Application
From the `ml_module` root directory (`c:\Users\Amresh\Desktop\Blockchain\ml_module`), execute the correct Uvicorn command:

```bash
python -m uvicorn app.main:app --reload
```

### 2. Accessing the Documentation
Once Uvicorn is running, you can explore all unified endpoints (including Authentication, Cameras, Vehicles, Analytics, and ML endpoints) via the interactive Swagger UI:
* **Swagger UI:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
* **OpenAPI JSON:** [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)

### 3. Verifying Health and Status
```bash
curl http://127.0.0.1:8000/health
# Expected: {"status": "ok"}

curl http://127.0.0.1:8000/ready
# Expected: {"status": "ready"} (Requires ML models to be successfully loaded)
```

### 4. Testing the ML Pipeline
You can test the unified ML pipeline directly using the `/api/v1/ml/process-frame` endpoint:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ml/process-frame?camera_id=CAM_01" \
     -H "Content-Type: multipart/form-data" \
     -F "file=@test_image.jpg"
```

### 5. Verifying Loaded Routers
If you suspect missing routes, you can programmatically verify that all routers are loaded by querying the OpenAPI schema in a separate terminal:
```bash
python -c "import requests; print(list(requests.get('http://127.0.0.1:8000/openapi.json').json()['paths'].keys()))"
```

### 6. Video Processing Environment

Video processing is configured through `.env` and is shared by the API, scripts, and tests:

```dotenv
# true processes every source frame; false samples at VIDEO_PROCESS_FPS
PROCESS_EVERY_FRAME=true
VIDEO_PROCESS_FPS=2
# 0 processes the complete video; a positive value caps processed frames
MAX_FRAMES=0
```

The video endpoint uses these values by default. Its `process_every_frame` and `max_frames` query parameters can override them for a single request.
