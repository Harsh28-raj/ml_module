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
    TEST_MODE = os.getenv("TEST_MODE", "true").lower() == "true"
    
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
    
    print(f"\nFinal Finalized Tracks Processed: {len(results)}")
    for r in results:
        print("\n--- TRACK RESULT ---")
        print(f"Track ID: {r['track_id']}")
        print(f"Vehicle BBox: {r['vehicle']['bbox']}")
        if r['plate']:
            print(f"Plate Text: {r['plate']['text']} (Conf: {r['plate']['confidence']})")
        else:
            print("Plate: None")

if __name__ == "__main__":
    asyncio.run(run())
