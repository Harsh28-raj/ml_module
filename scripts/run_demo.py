import asyncio
import cv2
import time
import numpy as np
import os
import sys

# Ensure the app module can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.config import settings
from app.ml.pipeline import MLPipeline
from app.services.identity import identity_engine
from app.services.trajectory import trajectory_engine
from app.services.analytics import analytics_engine

async def run_demo():
    print("Starting Multi-Camera ANPR Trajectory Tracking Demo...")
    
    # 1. Initialize Pipeline
    config = {
        "device": settings.DEVICE,
        "yolo_model_path": settings.YOLO_MODEL_PATH,
        "ocr_enabled": settings.OCR_ENABLED,
        "tracking_enabled": settings.TRACKING_ENABLED,
        "reid_enabled": settings.REID_ENABLED,
    }
    pipeline = MLPipeline(config)
    print("ML Pipeline initialized.")

    # 2. Simulate cameras and video frames
    # Since we don't have real video files here, we will create dummy frames (black images)
    # just to show the pipeline structure without crashing.
    print("Simulating frames for cameras CAM_01, CAM_04, CAM_09")
    
    cameras = ["CAM_01", "CAM_04", "CAM_09"]
    
    for cam in cameras:
        # Create a dummy 640x480 frame
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        
        # We can draw a fake vehicle and plate if we wanted the detector to pick it up,
        # but since the detector needs real features, it will just return 0 detections for a black image.
        
        print(f"Processing frame from {cam}...")
        result = pipeline.process_frame(cam, f"frame_{cam}_1", frame)
        
    from app.database.database import async_session_maker

    async with async_session_maker() as session:
        # 3. Process detections via identity, trajectory, analytics
        for track in result.get("tracks", []):
            track["camera_id"] = cam
            track["timestamp"] = result.get("timestamp")
            
            # Identity Engine
            vehicle_id, decision = await identity_engine.process_detection(session, track)
            print(f"  -> Identity Decision: {decision} | Vehicle ID: {vehicle_id}")
            
            # Trajectory Engine
            transition = await trajectory_engine.update_trajectory(session, vehicle_id, track)
            if transition:
                print(f"  -> Transition detected: {transition}")
                
            # Analytics
            await analytics_engine.record_detection(session, track)
            
        # Print Analytics Summary
        summary = await analytics_engine.get_summary(session)
        print("\nAnalytics Summary:")
        print(f"Total Vehicles Processed: {summary['total_vehicles']}")
        for cam_id, count in summary['cameras'].items():
            density = await analytics_engine.get_traffic_density(session, cam_id)
            print(f"{cam_id}: {count} vehicles | Density: {density}")
            
    print("\nDemo completed.")

if __name__ == "__main__":
    asyncio.run(run_demo())
