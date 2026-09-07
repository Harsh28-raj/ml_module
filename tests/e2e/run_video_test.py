import asyncio
import logging
from app.ml.pipeline import MLPipeline
from app.ml.video_processor import VideoProcessor
from app.config import settings
import json

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

async def run():
    import os
    
    # Task 3: Clean Test Mode Separation
    # If TEST_MODE is true, we inject deterministic mock models
    TEST_MODE = False
    
    if TEST_MODE:
        print("--- RUNNING IN DETERMINISTIC TEST MODE ---")
        config = {
            "device": "cpu",
            "yolo_model_path": "models/best.pt",
            "ocr_enabled": False,
            "tracking_enabled": True,
            "reid_enabled": False
        }
        pipeline = MLPipeline(config)
        
        # Dependency Injection for deterministic mock testing
        class MockVehicleDetector:
            def detect(self, image, conf=0.3):
                return [{"box": [10, 200, 600, 300], "confidence": 0.99, "class_name": "car", "class_id": 2}]
                
        pipeline.vehicle_detector = MockVehicleDetector()
    else:
        print("--- RUNNING IN REAL ML MODE ---")
        config = {
            "device": "auto",
            "yolo_model_path": "models/best.pt",
            "ocr_enabled": True,
            "tracking_enabled": True,
            "reid_enabled": True
        }
        pipeline = MLPipeline(config)
    
    print("Processing dummy video...")
    processor = VideoProcessor(pipeline)
    results = await processor.process_video("tests/dummy_video.mp4", "TEST_CAM")
    
    print(f"\nFinal Finalized Tracks Processed: {len(results.get('tracks', []))}")
    
    print("\n--- TIMING METRICS ---")
    timings = results.get("timings", {})
    
    print("Total Processing Time (s): ", results.get("total_processing_ms", 0) / 1000.0)
    print("Frames Processed: ", results.get("frames_processed"))
    print("OCR Attempts: ", results.get("ocr_attempts"))
    print("OCR Successes: ", results.get("ocr_successes"))
    
    timings = results.get("timings", {})
    if timings:
        print(f"T1 (Video Open): {timings.get('T1_video_open', 0):.3f}s")
        print(f"T2 (Frame Read): {timings.get('T2_frame_read', 0):.3f}s")
        print(f"T3 (Vehicle Detect): {timings.get('T3_vehicle_detect', 0):.3f}s")
        print(f"T4 (Plate Detect): {timings.get('T4_plate_detect', 0):.3f}s")
        print(f"T5 (OCR): {timings.get('T5_ocr', 0):.3f}s")
        print(f"T6 (DB Event): {timings.get('T6_db_event', 0):.3f}s")
        print(f"Total Wall Clock: {timings.get('total_wall_clock', 0):.3f}s")
        
    for r in results.get("tracks", []):
        print("\n--- TRACK RESULT ---")
        print(f"Track ID: {r['track_id']}")
        print(f"Vehicle BBox: {r['vehicle']['bbox']}")
        if r['plate']:
            print(f"Plate Text: {r['plate']['text']} (Conf: {r['plate']['confidence']})")
        else:
            print("Plate: None")

if __name__ == "__main__":
    asyncio.run(run())
