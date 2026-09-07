import asyncio
import os
from app.ml.pipeline import MLPipeline
from app.database.database import async_session_maker
from app.services.identity import identity_engine
from app.services.trajectory import trajectory_engine
from app.services.alerts import alert_engine
from app.database.models import Detection

def run_pipeline_on_new_video():
    video_path = "data/WhatsApp Video 2026-09-06 at 2.49.57 PM.mp4"
    if not os.path.exists(video_path):
        print(f"Error: {video_path} not found!")
        return

    print(f"=========================================================")
    print(f"Processing NEW Video: {video_path}")
    print(f"=========================================================")

    pipeline = MLPipeline({"device": "cpu"})
    result = pipeline.process_video(video_path, camera_id="CAM_01")
    
    print(f"Frames Total: {result['frames_total']}, Frames Processed: {result['frames_processed']}")
    print(f"Plate Detection Attempts: {result['plate_detection_attempts']}, Observations: {result['plate_observations']}")
    print(f"OCR Attempts: {result['ocr_attempts']}, Successes: {result['ocr_successes']}")
    print(f"Detected Plates: {result['detected_plates']}")
    print(f"Best Plate: {result['best_plate']}")
    print(f"Processing Time: {result['total_processing_ms']:.2f} ms")

    print("\n--- ALL TRACKS ---")
    for t in result['tracks']:
        plate_info = t.get('plate', {})
        txt = plate_info.get('text')
        conf = plate_info.get('confidence')
        print(f"  Track: {t['track_id']} | Type: {t['vehicle']['type']} (conf: {t['vehicle']['confidence']:.2f}) | Plate: {txt} (conf: {conf})")

if __name__ == "__main__":
    run_pipeline_on_new_video()

