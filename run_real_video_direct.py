import asyncio
import json
from app.config import settings
from app.ml.pipeline import MLPipeline
from app.ml.video_processor import VideoProcessor

import sys

VIDEO_PATH = sys.argv[1] if len(sys.argv) > 1 else "data/WhatsApp Video 2026-09-07 at 5.54.32 PM.mp4"
CAMERA_ID = "test-camera-01"

async def run():
    print("Loading ML Pipeline...")
    config = {
        "device": settings.DEVICE,
        "yolo_model_path": settings.YOLO_MODEL_PATH,
        "ocr_enabled": settings.OCR_ENABLED,
        "tracking_enabled": settings.TRACKING_ENABLED,
        "reid_enabled": settings.REID_ENABLED,
    }
    
    pipeline = MLPipeline(config)
    processor = VideoProcessor(pipeline)
    
    print(f"Processing video: {VIDEO_PATH}")
    result = await processor.process_video(VIDEO_PATH, CAMERA_ID)
    
    print("\n--- RESULTS ---")
    print(f"frames_total: {result.get('frames_total')}")
    print(f"frames_processed: {result.get('frames_processed')}")
    print(f"plate_detection_attempts: {result.get('plate_detection_attempts')}")
    print(f"plate_observations: {result.get('plate_observations')}")
    print(f"tracks_processed: {result.get('tracks_processed')}")
    
    timings = result.get("timings", {})
    if timings:
        print("\n--- TIMING METRICS ---")
        print(f"T1 (Video Open): {timings.get('T1_video_open', 0):.3f}s")
        print(f"T2 (Frame Read): {timings.get('T2_frame_read', 0):.3f}s")
        print(f"T3 (Vehicle Detect): {timings.get('T3_vehicle_detect', 0):.3f}s")
        print(f"T4 (Plate Detect): {timings.get('T4_plate_detect', 0):.3f}s")
        print(f"T5 (OCR): {timings.get('T5_ocr', 0):.3f}s")
        print(f"T6 (DB Event): {timings.get('T6_db_event', 0):.3f}s")
        print(f"Total Wall Clock: {timings.get('total_wall_clock', 0):.3f}s")
    
    print("\n--- TRACKS ---")
    tracks = result.get('tracks', [])
    for track in tracks:
        track_id = track.get('track_id')
        plate_text = track.get('plate', {}).get('text')
        plate_conf = track.get('plate', {}).get('confidence')
        print(f"Track: {track_id} | Final OCR: {plate_text} (conf: {plate_conf})")
        
    # Write to a file for easy viewing
    with open('real_video_verification_results.json', 'w') as f:
        json.dump(result, f, indent=2)
        
if __name__ == "__main__":
    asyncio.run(run())
