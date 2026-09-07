import os
import tempfile
import time
import cv2
import numpy as np
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, File, UploadFile, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.ml.pipeline import MLPipeline
from app.core.event_bus import event_bus
from app.api.v1 import analytics, websocket_router, cameras, vehicles, alerts
from app.services.identity import identity_engine
from app.services.trajectory import trajectory_engine
from app.services.analytics import analytics_engine
from app.services.alerts import alert_engine
from app.realtime.websocket import manager

from app.database.database import async_session_maker

# Wire up event subscribers
async def on_vehicle_observation(data):
    """Processes historical storage and trajectories from a finalized observation."""
    async with async_session_maker() as session:
        vehicle_id, decision = await identity_engine.process_detection(session, data)
        
        # Save detection record
        import uuid
        import dateutil.parser
        from app.database.models import Detection
        timestamp_str = data.get('timestamp')
        ts = dateutil.parser.parse(timestamp_str) if timestamp_str else datetime.now(timezone.utc)
        vx1, vy1, vx2, vy2 = data.get('vehicle', {}).get('bbox', [0, 0, 0, 0])
        
        detection_obj = Detection(
            id=f"det_{uuid.uuid4().hex[:8]}",
            event_id=data.get('event_id', f"evt_{uuid.uuid4().hex}"),
            vehicle_id=vehicle_id,
            camera_id=data.get('camera_id'),
            track_id=data.get('track_id'),
            timestamp=ts,
            frame_id="1",
            plate_text=data.get('plate', {}).get('text'),
            plate_confidence=data.get('plate', {}).get('confidence'),
            vehicle_type=data.get('vehicle', {}).get('type', 'car'),
            detection_confidence=data.get('vehicle', {}).get('confidence', 0.9),
            source=data.get('source', 'real'),
            bbox=[vx1, vy1, vx2, vy2]
        )
        session.add(detection_obj)
        await session.commit()
        
        await analytics_engine.record_detection(session, data)
        await alert_engine.check_detection(session, data, vehicle_id)
        
        transition = await trajectory_engine.update_trajectory(session, vehicle_id, data)
        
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

# Global reference to MLPipeline to ensure it's loaded only once
ml_pipeline = None

from app.core.job_manager import job_manager

@asynccontextmanager
async def lifespan(app: FastAPI):
    global ml_pipeline
    print("Loading ML models. This may take a moment...")
    
    config = {
        "device": settings.DEVICE,
        "yolo_model_path": settings.YOLO_MODEL_PATH,
        "ocr_enabled": settings.OCR_ENABLED,
        "tracking_enabled": settings.TRACKING_ENABLED,
        "reid_enabled": settings.REID_ENABLED,
    }
    ml_pipeline = MLPipeline(config)
    print("ML pipeline loaded and ready.")
    
    # Start the Job Manager
    await job_manager.start()
    
    yield
    
    # Cleanup on shutdown
    ml_pipeline = None
    await job_manager.stop()

app = FastAPI(
    title="Unified AI ANPR Backend",
    description="City-Wide AI Engine for Multi-Camera ANPR",
    version="1.0.0",
    lifespan=lifespan
)

# CORS configuration (Open access for Hackathon / Demo)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174", "http://127.0.0.1:5174", "http://localhost:3000", "http://localhost:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(analytics.router)
app.include_router(websocket_router.router)

app.include_router(cameras.router)
app.include_router(vehicles.router)
app.include_router(alerts.router)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/ready")
def ready():
    if ml_pipeline is None:
        raise HTTPException(status_code=503, detail="Models not loaded yet")
    return {"status": "ready"}

@app.post("/api/v1/ml/process-frame")
async def process_frame_endpoint(
    file: UploadFile = File(...),
    camera_id: str = Query("CAM_01")
):
    if not ml_pipeline:
        raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty file uploaded")

    image = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(status_code=400, detail="Could not decode image")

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
    source: str = Query("real")
):
    if not ml_pipeline:
        raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
    temp_fd, temp_path = tempfile.mkstemp(suffix=".mp4")
    
    try:
        contents = await file.read()
        with os.fdopen(temp_fd, 'wb') as f:
            f.write(contents)
    except Exception as e:
        os.remove(temp_path)
        raise HTTPException(status_code=500, detail="Failed to save video file")

    import uuid
    job_id = f"job_{uuid.uuid4().hex[:8]}"

    from app.ml.video_processor import VideoProcessor
    processor = VideoProcessor(
        ml_pipeline,
        process_fps=settings.VIDEO_PROCESS_FPS,
        process_every_frame=process_every_frame,
        max_frames=max_frames,
        source=source
    )
    
    async def run_processor():
        try:
            return await processor.process_video(temp_path, camera_id, job_id)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)
    
    # Submit job to job manager
    await job_manager.submit_job(job_id, run_processor)
    
    return {
        "job_id": job_id,
        "status": "processing",
        "message": "Video processing started in background."
    }

@app.get("/api/v1/ml/jobs/{job_id}")
async def get_job_status(job_id: str):
    if job_id not in job_manager.jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return job_manager.jobs[job_id]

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

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty file uploaded")

    image = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(status_code=400, detail="Could not decode image")

    started = time.perf_counter()
    height, width = image.shape[:2]

    def as_plate(obs):
        if not obs:
            return {"text": None, "confidence": None, "bbox": None,
                    "detector_confidence": None}
        return {
            "text": obs["ocr_text"],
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
    if not any(d["plate"]["text"] for d in detections):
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
