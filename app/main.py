import os
import tempfile
import cv2
import numpy as np
from contextlib import asynccontextmanager
from fastapi import FastAPI, File, UploadFile, HTTPException, Query, BackgroundTasks
from app.config import settings
from app.ml.pipeline import MLPipeline
from app.core.event_bus import event_bus
from app.api.v1 import analytics, websocket_router, auth, cameras, vehicles, alerts
from app.services.identity import identity_engine
from app.services.trajectory import trajectory_engine
from app.services.analytics import analytics_engine
from app.services.alerts import alert_engine
from app.realtime.websocket import manager

from app.database.database import async_session_maker

# Wire up event subscribers
async def on_vehicle_detected(data):
    async with async_session_maker() as session:
        # data is a single track/detection dict
        vehicle_id, decision = await identity_engine.process_detection(session, data)
        
        await analytics_engine.record_detection(session, data)
        await alert_engine.check_detection(session, data, vehicle_id)
        
        transition = await trajectory_engine.update_trajectory(session, vehicle_id, data)
        
        # Broadcast to WebSocket
        await manager.broadcast_event("vehicle.detected", {
            "vehicle_id": vehicle_id,
            "decision": decision,
            "camera_id": data.get("camera_id"),
            "plate": data.get("plate", {}).get("text"),
            "confidence": data.get("vehicle", {}).get("confidence")
        })
        
        if transition:
            # Need to format datetime if it exists for JSON broadcast
            await manager.broadcast_event("trajectory.updated", {
                "vehicle_id": transition.vehicle_id,
                "from": transition.from_camera_id,
                "to": transition.to_camera_id
            })

event_bus.subscribe("vehicle.detected", on_vehicle_detected)

# Global reference to MLPipeline to ensure it's loaded only once
ml_pipeline = None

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
    
    yield
    
    # Cleanup on shutdown
    ml_pipeline = None

app = FastAPI(
    title="Unified AI ANPR Backend",
    description="City-Wide AI Engine for Multi-Camera ANPR",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(analytics.router)
app.include_router(websocket_router.router)
app.include_router(auth.router)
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
    result = ml_pipeline.process_frame(camera_id, "frame_api_test", image)
    
    # Dispatch each track to the event bus
    for track in result.get("tracks", []):
        track["camera_id"] = camera_id
        track["timestamp"] = result.get("timestamp")
        await event_bus.publish("vehicle.detected", track)
    
    return result

@app.post("/api/v1/ml/process-video")
async def process_video_endpoint(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    camera_id: str = Query("CAM_01"),
    process_every_frame: bool = Query(False)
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

    from app.ml.video_processor import VideoProcessor
    processor = VideoProcessor(ml_pipeline, process_fps=5, process_every_frame=process_every_frame)
    
    try:
        results = await processor.process_video(temp_path, camera_id)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
            
    return results
