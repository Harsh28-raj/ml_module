import os
import tempfile
import time
import asyncio
import logging
import shutil
import io
import warnings
from pathlib import Path
from typing import Literal
import numpy as np
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from PIL import Image, UnidentifiedImageError
if Image.open.__module__ == 'ultralytics.utils.patches':
    from ultralytics.utils.patches import _image_open as _open_image_header
else:
    _open_image_header = Image.open  # Preserve Pillow's opener before Ultralytics patches it.
from fastapi import FastAPI, File, UploadFile, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from app.core.auth import AccessMiddleware, router as auth_router
from app.config import settings
from app.core.event_bus import event_bus
from app.api.v1 import analytics, websocket_router, cameras, vehicles, alerts, reviews, evidence, watchlist, reports, system, retention
from app.services.identity import identity_engine
from app.services.trajectory import trajectory_engine
from app.services.analytics import analytics_engine
from app.services.alerts import alert_engine
from app.realtime.websocket import manager

from app.database.database import async_session_maker

# Structured access auditing records route patterns. Raw access URLs can contain
# plate-search queries, so keep request/error logging separate from raw URL logs.
logging.getLogger('uvicorn.access').disabled = True

# Wire up event subscribers
async def on_vehicle_observation(data):
    """Processes historical storage and trajectories from a finalized observation."""
    from app.services.observation_store import persist_observation
    async with async_session_maker() as session:
        stored = await persist_observation(session, data)
        if stored is None:
            return  # Replay of a committed event; no repeated identity/alert/trajectory writes.
        vehicle_id, decision, transition = stored['vehicle_id'], stored['decision'], stored['transition']

        # Broadcast finalized state to WebSocket (optional, depending on UI needs)
        await manager.broadcast_event("vehicle.finalized", {
            "vehicle_id": vehicle_id,
            "decision": decision,
            "camera_id": data.get("camera_id"),
            "plate": data.get("plate", {}).get("text"),
            "confidence": data.get("vehicle", {}).get("confidence")
        })
        
        if transition:
            await manager.broadcast_event("trajectory.updated", {
                "vehicle_id": transition.vehicle_id,
                "from": transition.from_camera_id,
                "to": transition.to_camera_id
            })

async def on_vehicle_search_match(data):
    """Instantly broadcasts a search match without waiting for DB."""
    await manager.broadcast_event(data["type"], {
        "plate": data.get("plate"),
        "camera_id": data.get("camera_id"),
        "track_id": data.get("track_id"),
        "timestamp": data.get("timestamp"),
        "confidence": data.get("ocr_confidence"),
        "camera_coords": data.get("camera_coords"),
        "image_data": data.get("image_data")
    })
    
    # Emit timing diagnostic for benchmark script
    import time
    if "timings" in data and data["timings"]:
        t4_ws_dispatch = time.time()
        await event_bus.publish("benchmark.timings", {
            "plate": data.get("plate"),
            "timings": data.get("timings"),
            "t4_ws_dispatch": t4_ws_dispatch
        })

event_bus.subscribe("vehicle.observation", on_vehicle_observation)
event_bus.subscribe("vehicle.search_match", on_vehicle_search_match)
event_bus.subscribe("vehicle.search_match_update", on_vehicle_search_match)


async def on_line_crossing(data):
    from sqlalchemy.dialects.postgresql import insert
    from app.database.models import LineCrossing
    async with async_session_maker() as session:
        await session.execute(insert(LineCrossing).values(**data).on_conflict_do_nothing(index_elements=['id']))
        await session.commit()


event_bus.subscribe('traffic.crossing', on_line_crossing)

# Global reference to MLPipeline to ensure it's loaded only once
ml_pipeline = None

from app.core.job_manager import job_manager


async def run_video_job(job_id, metadata):
    from app.ml.video_processor import VideoProcessor
    pipeline = ml_pipeline.for_video()
    pipeline.camera_calibration = metadata.get('calibration', {})
    pipeline.calibration_version = metadata.get('calibration_version', 0)
    processor = VideoProcessor(pipeline,
        process_fps=settings.VIDEO_PROCESS_FPS,
        process_every_frame=metadata['process_every_frame'],
        max_frames=metadata['max_frames'], source=metadata['source'])
    return await processor.process_video(metadata['path'], metadata['camera_id'], job_id)

@asynccontextmanager
async def lifespan(app: FastAPI):
    global ml_pipeline
    if not settings.ML_ENABLED:
        print("ML_ENABLED=false: serving API without ML models (processing endpoints return 503).", flush=True)
        await job_manager.start()
        yield
        await job_manager.stop()
        return

    from app.ml.pipeline import MLPipeline
    print("Loading ML models. This may take a moment...", flush=True)

    config = {
        "device": settings.DEVICE,
        "yolo_model_path": settings.YOLO_MODEL_PATH,
        "ocr_enabled": settings.OCR_ENABLED,
        "tracking_enabled": settings.TRACKING_ENABLED,
        "reid_enabled": settings.REID_ENABLED,
    }
    ml_pipeline = MLPipeline(config)
    print("ML pipeline loaded and ready.", flush=True)
    
    # Start the Job Manager
    job_manager.recover = run_video_job
    await job_manager.start()
    
    yield
    
    # Cleanup on shutdown
    await job_manager.stop()
    ml_pipeline = None

app = FastAPI(
    title="Unified AI ANPR Backend",
    description="City-Wide AI Engine for Multi-Camera ANPR",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(AccessMiddleware)
app.include_router(auth_router)

# CORS also wraps authentication errors so the browser can display them.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(analytics.router)
app.include_router(websocket_router.router)

app.include_router(cameras.router)
app.include_router(vehicles.router)
app.include_router(alerts.router)
app.include_router(reviews.router)
app.include_router(evidence.router)
app.include_router(watchlist.router)
app.include_router(reports.router)
app.include_router(system.router)
app.include_router(retention.router)

async def decode_uploaded_image(file: UploadFile):
    """Bound encoded data and inspect dimensions before allocating decoded pixels."""
    import cv2
    contents = await file.read(settings.MAX_IMAGE_BYTES + 1)
    if not contents:
        raise HTTPException(400, "Empty file uploaded")
    if len(contents) > settings.MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image exceeds upload limit")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with _open_image_header(io.BytesIO(contents), formats=['JPEG', 'PNG', 'WEBP', 'BMP']) as header:
                if header.format not in {'JPEG', 'PNG', 'WEBP', 'BMP'}:
                    raise HTTPException(400, "Unsupported image format")
                width, height = header.size
                if width <= 0 or height <= 0 or width * height > settings.MAX_IMAGE_PIXELS:
                    raise HTTPException(413, "Image exceeds pixel limit")
        image = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
    except (UnidentifiedImageError, OSError, ValueError, cv2.error,
            Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise HTTPException(400, "Could not decode image")
    if image is None:
        raise HTTPException(400, "Could not decode image")
    return image

@app.get("/health")
def health():
    # ml_enabled lets the UI explain up front that video/image analysis is
    # off on an API-only deployment instead of after a failed upload.
    return {"status": "ok", "ml_enabled": settings.ML_ENABLED}

@app.get("/ready")
async def ready():
    if settings.ML_ENABLED and ml_pipeline is None:
        raise HTTPException(status_code=503, detail="Models not loaded yet")
    from sqlalchemy import text
    try:
        async with async_session_maker() as session:
            await session.execute(text("SELECT 1 FROM vehicles LIMIT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable or migrations missing")
    return {"status": "ready"}

@app.post("/api/v1/ml/process-frame")
async def process_frame_endpoint(
    file: UploadFile = File(...),
    camera_id: str = Query("CAM_01")
):
    if not ml_pipeline:
        raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
    image = await decode_uploaded_image(file)

    # The MLPipeline internally generates frame IDs, but we can pass a dummy one for the API endpoint
    result = await job_manager.run_in_executor(
        ml_pipeline.process_frame, camera_id, "frame_api_test", image
    )
    
    # Dispatch each track to the event bus
    for track in result.get("tracks", []):
        track["camera_id"] = camera_id
        track["timestamp"] = result.get("timestamp")
        await event_bus.publish("vehicle.detected", track)
    
    return result

@app.post("/api/v1/ml/process-video")
async def process_video_endpoint(
    file: UploadFile = File(...),
    camera_id: str = Query("CAM_01"),
    process_every_frame: bool | None = Query(None),
    max_frames: int | None = Query(None, ge=0),
    source: Literal["real", "demo"] = Query("real")
):
    if not ml_pipeline:
        raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
    os.makedirs('state/uploads', exist_ok=True)
    temp_fd, temp_path = tempfile.mkstemp(suffix=".mp4", dir=os.path.abspath('state/uploads'))
    
    try:
        with os.fdopen(temp_fd, 'wb') as f:
            size = 0
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Video exceeds upload limit")
                stored_bytes = 0
                for existing in Path('state/uploads').iterdir():
                    try:
                        if existing.is_file(): stored_bytes += existing.stat().st_size
                    except FileNotFoundError:
                        pass
                if stored_bytes + len(chunk) > settings.MAX_UPLOAD_STORAGE_BYTES or shutil.disk_usage('state/uploads').free - len(chunk) < settings.MIN_FREE_DISK_BYTES:
                    raise HTTPException(507, 'Upload storage limit reached. Delete retained failed inputs or retry later.')
                f.write(chunk)
            if size == 0:
                raise HTTPException(status_code=400, detail="Empty video uploaded")
    except HTTPException:
        os.remove(temp_path)
        raise
    except Exception as e:
        os.remove(temp_path)
        raise HTTPException(status_code=500, detail="Failed to save video file")

    import uuid
    job_id = f"job_{uuid.uuid4().hex[:8]}"

    metadata = {'path': temp_path, 'camera_id': camera_id,
                'process_every_frame': process_every_frame, 'max_frames': max_frames, 'source': source}
    from sqlalchemy import select
    from app.database.models import Camera
    try:
        async with async_session_maker() as session:
            camera = await session.scalar(select(Camera).where(Camera.camera_id == camera_id))
            metadata['calibration'] = camera.calibration if camera and camera.calibration else {}
            metadata['calibration_version'] = camera.calibration_version if camera else 0
    except Exception:
        os.remove(temp_path)
        raise HTTPException(503, 'Camera configuration unavailable; retry when the database is ready')

    # Submit job to job manager
    try:
        await job_manager.submit_job(job_id, run_video_job, job_id, metadata, recovery_metadata=metadata)
    except (asyncio.QueueFull, RuntimeError):
        os.remove(temp_path)
        raise HTTPException(status_code=503, detail="Video processing queue unavailable; retry later")
    
    return {
        "job_id": job_id,
        "status": "queued",
        "message": "Video processing started in background."
    }

@app.get("/api/v1/ml/jobs/{job_id}")
async def get_job_status(job_id: str):
    if job_id not in job_manager.jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return job_manager.jobs[job_id]


@app.get('/api/v1/ml/jobs')
async def list_jobs(skip: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100)):
    rows = []
    for job_id, job in job_manager.jobs.items():
        metadata = job_manager.metadata.get(job_id) or {}
        result = job.get('result') or {}
        rows.append({key: value for key, value in {
            'job_id': job_id, 'camera_id': metadata.get('camera_id'),
            'source': metadata.get('source'), 'status': job['status'],
            'phase': job.get('phase', job['status']), 'progress': job.get('progress', 0),
            'cancel_requested': job.get('cancel_requested', False),
            'retry_available': job_manager.retry_available(job_id),
            'can_discard_input': job['status'] == 'failed' and job_manager.input_path(job_id) is not None,
            'attempt': job.get('attempt', 1),
            'created_at': job.get('created_at'), 'started_at': job.get('started_at'),
            'finished_at': job.get('finished_at'), 'error': job.get('error'),
            'frames_processed': result.get('frames_processed'),
            'total_processing_ms': result.get('total_processing_ms'),
        }.items()})
    rows.sort(key=lambda row: (row['created_at'] or '', row['job_id']), reverse=True)
    return {'items': rows[skip:skip + limit], 'total': len(rows),
            'counts': {state: sum(row['status'] == state for row in rows)
                       for state in ('queued', 'processing', 'completed', 'failed', 'cancelled')},
            'workers': job_manager.max_workers, 'queue_capacity': job_manager.max_queue_size}


@app.post('/api/v1/ml/jobs/{job_id}/cancel')
async def cancel_job(job_id: str):
    if job_id not in job_manager.jobs:
        raise HTTPException(404, 'Job not found')
    try:
        job_manager.request_cancel(job_id)
    except ValueError as error:
        raise HTTPException(409, str(error))
    return {'job_id': job_id, 'status': 'cancellation_requested'}


@app.post('/api/v1/ml/jobs/{job_id}/retry')
async def retry_job(job_id: str):
    if not ml_pipeline:
        raise HTTPException(503, 'Video processing is disabled on this deployment')
    if job_id not in job_manager.jobs:
        raise HTTPException(404, 'Job not found')
    try:
        await job_manager.retry_job(job_id, run_video_job, job_id, job_manager.metadata.get(job_id))
    except asyncio.QueueFull:
        raise HTTPException(503, 'Queue full; retry later')
    except (ValueError, RuntimeError) as error:
        raise HTTPException(409, str(error))
    return {'job_id': job_id, 'status': 'queued'}


@app.post('/api/v1/ml/jobs/{job_id}/discard-input')
async def discard_job_input(job_id: str):
    if job_id not in job_manager.jobs:
        raise HTTPException(404, 'Job not found')
    try:
        job_manager.discard_input(job_id)
    except ValueError as error:
        raise HTTPException(409, str(error))
    return {'job_id': job_id, 'status': 'input_discarded'}

@app.post("/api/v1/ml/analyze-image")
async def analyze_image_endpoint(
    file: UploadFile = File(...),
    min_confidence: float = Query(0.3, ge=0.0, le=1.0)
):
    """Read the plates out of one still image.

    Same detectors and OCR as /process-frame, without the tracker. The tracker
    needs a vehicle to show up in three consecutive frames before it reports
    it, which is right for a video feed but means a one-off upload always comes
    back with an empty tracks list. This runs detection and OCR directly, so a
    single photo returns what is actually in it.

    Read-only: nothing is written to the database and no events are published.
    """
    if not ml_pipeline:
        raise HTTPException(status_code=503, detail="Pipeline not initialized")

    image = await decode_uploaded_image(file)

    started = time.perf_counter()
    height, width = image.shape[:2]

    def as_plate(obs):
        if not obs:
            return {"text": None, "confidence": None, "bbox": None,
                    "detector_confidence": None, "candidate_text": None,
                    "status": "unreadable"}
        from app.ml.best_frame import TrackObservationBuffer
        buffer = TrackObservationBuffer()
        buffer.add_plate_observation('image', obs)
        result = buffer.aggregate_plate_observations('image')
        return {
            "text": None,
            "candidate_text": result['candidate_text'],
            "status": result['status'],
            "confidence": round(obs["ocr_confidence"], 4) if obs["ocr_text"] else None,
            "bbox": obs["bbox"],
            "detector_confidence": round(obs["plate_detector_confidence"], 4),
        }

    detections = []
    for vehicle in ml_pipeline.vehicle_detector.detect(image, conf=min_confidence):
        vx1, vy1, vx2, vy2 = vehicle["box"]
        vx1, vy1 = max(0, vx1), max(0, vy1)
        vx2, vy2 = min(width, vx2), min(height, vy2)

        # Too small to hold a readable plate; the crop would also be degenerate.
        if vx2 - vx1 < 10 or vy2 - vy1 < 10:
            continue

        observation = ml_pipeline.extract_plate_observation(
            image[vy1:vy2, vx1:vx2], vx1, vy1
        )
        detections.append({
            "source": "vehicle",
            "vehicle": {
                "type": vehicle["class_name"],
                "confidence": round(vehicle["confidence"], 4),
                "bbox": [vx1, vy1, vx2, vy2],
            },
            "plate": as_plate(observation),
        })

    # A close-up or already-cropped plate photo has no car for the COCO detector
    # to find, so nothing above would run OCR at all. Fall back to reading the
    # whole frame as one region - only when no plate text was recovered, so a
    # normal photo does not get a duplicate entry.
    if not any(d["plate"]["status"] == "needs_review" for d in detections):
        observation = ml_pipeline.extract_plate_observation(image, 0, 0)
        if observation and observation["ocr_text"]:
            detections.append({
                "source": "full_frame",
                "vehicle": None,
                "plate": as_plate(observation),
            })

    plates = [d["plate"]["text"] for d in detections if d["plate"]["text"]]

    return {
        "filename": file.filename,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "processing_time_ms": round((time.perf_counter() - started) * 1000, 1),
        "image": {"width": width, "height": height},
        "vehicle_count": sum(1 for d in detections if d["vehicle"]),
        "plate_count": len(plates),
        "plates": plates,
        "detections": detections,
    }
