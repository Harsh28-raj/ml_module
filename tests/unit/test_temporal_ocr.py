import pytest
import numpy as np
from app.ml.best_frame import TrackObservationBuffer, normalize_plate_text
from app.ml.pipeline import MLPipeline
import asyncio

def test_normalize_plate_text():
    assert normalize_plate_text(" up 32-ab 1234 ") == "UP32AB1234"
    assert normalize_plate_text("UP32AB1234") == "UP32AB1234"
    assert normalize_plate_text("up32ab1234") == "UP32AB1234"
    assert normalize_plate_text("") == ""
    assert normalize_plate_text(None) == ""

def test_outlier_consensus():
    buffer = TrackObservationBuffer(min_ocr_confidence=0.40)
    
    # Add observations
    observations = [
        {"ocr_text": "UP32AB1234", "ocr_confidence": 0.82, "plate_detector_confidence": 0.9, "quality_score": 0.8},
        {"ocr_text": "UP32AB1234", "ocr_confidence": 0.79, "plate_detector_confidence": 0.9, "quality_score": 0.8},
        {"ocr_text": "UP32AB1234", "ocr_confidence": 0.88, "plate_detector_confidence": 0.9, "quality_score": 0.8},
        {"ocr_text": "UP32AB1234", "ocr_confidence": 0.84, "plate_detector_confidence": 0.9, "quality_score": 0.8},
        {"ocr_text": "UP32AB123A", "ocr_confidence": 0.91, "plate_detector_confidence": 0.9, "quality_score": 0.8}, # outlier
    ]
    
    for obs in observations:
        buffer.add_plate_observation("track_1", obs)
        
    result = buffer.aggregate_plate_observations("track_1")
    assert result["text"] == "UP32AB1234"

def test_low_confidence_filter():
    buffer = TrackObservationBuffer(min_ocr_confidence=0.40)
    
    observations = [
        {"ocr_text": "UP32AB1234", "ocr_confidence": 0.82, "plate_detector_confidence": 0.9, "quality_score": 0.8},
        {"ocr_text": "UP32AB1234", "ocr_confidence": 0.79, "plate_detector_confidence": 0.9, "quality_score": 0.8},
        {"ocr_text": "BADREAD", "ocr_confidence": 0.21, "plate_detector_confidence": 0.5, "quality_score": 0.5},
    ]
    
    for obs in observations:
        buffer.add_plate_observation("track_2", obs)
        
    result = buffer.aggregate_plate_observations("track_2")
    assert result["text"] == "UP32AB1234"
    
    # Test only bad read
    buffer2 = TrackObservationBuffer(min_ocr_confidence=0.40)
    buffer2.add_plate_observation("track_3", {"ocr_text": "BADREAD", "ocr_confidence": 0.21, "plate_detector_confidence": 0.5, "quality_score": 0.5})
    res2 = buffer2.aggregate_plate_observations("track_3")
    assert res2["text"] is None

class MockVehicleDetector:
    def detect(self, image, conf=0.3):
        # 1 active vehicle
        return [{"box": [10, 10, 100, 100], "confidence": 0.9, "class_name": "car"}]

class MockTracker:
    def update(self, camera_id, detections):
        for d in detections:
            d["track_id"] = 1
        return detections, []

class MockPlateDetector:
    def detect(self, image, conf=0.25):
        # Plate detected
        return [{"box": [5, 5, 50, 20], "confidence": 0.85}]

class MockOCR:
    def read_crop(self, image):
        return "UP32AB1234", 0.85

def test_full_video_mocked():
    # We will test VideoProcessor explicitly mocking MLPipeline components
    config = {
        'tracking_enabled': True,
        'ocr_enabled': True,
        'reid_enabled': False
    }
    
    pipeline = MLPipeline(config)
    pipeline.vehicle_detector = MockVehicleDetector()
    pipeline.tracker = MockTracker()
    pipeline.plate_detector = MockPlateDetector()
    pipeline.ocr = MockOCR()
    
    from app.ml.video_processor import VideoProcessor
    processor = VideoProcessor(pipeline, process_fps=30, process_every_frame=True)
    
    # We can mock cv2.VideoCapture to yield 100 frames
    class MockCap:
        def __init__(self):
            self.frames = 0
        def isOpened(self):
            return True
        def get(self, prop):
            if prop == 5: # cv2.CAP_PROP_FPS
                return 30.0
            if prop == 7: # cv2.CAP_PROP_FRAME_COUNT
                return 100
            return 0
        def read(self):
            if self.frames >= 100:
                return False, None
            self.frames += 1
            # Return dummy frame
            return True, np.zeros((1080, 1920, 3), dtype=np.uint8)
        def release(self):
            pass
            
    import cv2
    cv2.VideoCapture = lambda x: MockCap()
    
    result = asyncio.run(processor.process_video("dummy.mp4", "cam-01"))
    
    assert result["frames_processed"] == 100
    assert result["ocr_attempts"] == 100
    assert result["ocr_successes"] == 100
    assert result["ocr_observations"] == 100
