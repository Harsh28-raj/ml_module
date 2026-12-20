import pytest
import torch
import numpy as np
import cv2
from app.ml.reid import VehicleReID
from app.ml.detector import VehicleDetector
from app.ml.best_frame import TrackObservationBuffer

@pytest.mark.model
def test_reid_abstraction():
    # Phase 12 - Re-ID Test
    reid = VehicleReID(device="cpu")
    
    # Mock a dummy crop
    dummy_crop = np.zeros((224, 224, 3), dtype=np.uint8)
    embedding = reid.extract_embedding(dummy_crop)
    
    assert embedding is not None
    assert len(embedding) == 2048
    
    # Test similarity
    emb1 = np.random.rand(2048)
    emb2 = np.random.rand(2048)
    sim = reid.compare(emb1.tolist(), emb2.tolist())
    assert 0 <= sim <= 1.0

@pytest.mark.model
def test_vehicle_detector():
    # Phase 8 - Vehicle Detection Test
    detector = VehicleDetector(model_name="yolov8n.pt", device="cpu")
    # Just checking initialization and class filtering properties
    assert detector.model is not None

def create_sharp_image(size=(100, 100)) -> np.ndarray:
    """Create a sharp test image with high frequency content (edges)."""
    img = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    # Draw a high-contrast checkerboard pattern for high Laplacian variance
    for y in range(0, size[1], 10):
        for x in range(0, size[0], 10):
            if ((x // 10) + (y // 10)) % 2 == 0:
                img[y:y+10, x:x+10] = 255
    return img

def create_blurry_image(size=(100, 100)) -> np.ndarray:
    """Create a blurry test image (low frequency content)."""
    img = np.full((size[1], size[0], 3), 128, dtype=np.uint8)
    # Add a gentle gradient - very low Laplacian variance
    for y in range(size[1]):
        img[y, :] = int(128 + (y / size[1]) * 50)
    return img

def test_best_frame_selector_sharp_vs_blurry():
    """Test that sharp images score higher than blurry ones."""
    selector = TrackObservationBuffer()
    
    sharp_img = create_sharp_image()
    blurry_img = create_blurry_image()
    
    detection = {
        'box': [0, 0, 100, 100],
        'confidence': 0.9,
        'class_name': 'car'
    }
    
    sharp_score = selector.score(sharp_img, detection)
    blurry_score = selector.score(blurry_img, detection)
    
    # Sharp image should have higher score due to sharpness component
    assert sharp_score > blurry_score, f"Sharp score {sharp_score} should be > blurry score {blurry_score}"

def test_best_frame_selector_track_finalization():
    """Test that track finalization yields the expected top candidate."""
    selector = TrackObservationBuffer()
    
    # Create three frames with different quality scores
    sharp_img = create_sharp_image()
    medium_img = cv2.GaussianBlur(sharp_img, (5, 5), 1.0)  # Slightly blurred
    blurry_img = create_blurry_image()
    
    track_id = "track_1"
    detection_base = {
        'box': [0, 0, 100, 100],
        'confidence': 0.9,
        'class_name': 'car'
    }
    
    # Update with frames in random order
    selector.update_vehicle_frame(track_id, blurry_img, detection_base)
    selector.update_vehicle_frame(track_id, sharp_img, detection_base)
    selector.update_vehicle_frame(track_id, medium_img, detection_base)
    
    # Finalize and get best
    best_data = selector.finalize(track_id)
    
    assert best_data is not None, "Should return best data for finalized track"
    assert best_data['best_frame'] is not None, "Best frame should not be None"
    assert best_data['frames_seen'] == 3, "Should have seen 3 frames"
    
    # The best frame should be the sharp one
    best_score = best_data['best_score']
    sharp_score = selector.score(sharp_img, detection_base)
    
    # Best score should match sharp frame score (within floating point precision)
    assert abs(best_score - sharp_score) < 0.01, f"Best score {best_score} should match sharp score {sharp_score}"
    
    # Track should be removed from memory
    assert track_id not in selector.tracks, "Track should be removed after finalize"

def test_best_frame_selector_area_scoring():
    """Test that larger bounding boxes score higher (area component)."""
    selector = TrackObservationBuffer()
    
    img = create_sharp_image((200, 200))
    
    small_box_detection = {
        'box': [0, 0, 50, 50],  # Area = 2500
        'confidence': 0.9,
        'class_name': 'car'
    }
    
    large_box_detection = {
        'box': [0, 0, 150, 150],  # Area = 22500
        'confidence': 0.9,
        'class_name': 'car'
    }
    
    small_score = selector.score(img, small_box_detection)
    large_score = selector.score(img, large_box_detection)
    
    # Larger box should score higher due to area component
    assert large_score > small_score, f"Large box score {large_score} should be > small box score {small_score}"

def test_best_frame_selector_confidence_scoring():
    """Test that higher confidence detections score higher."""
    selector = TrackObservationBuffer()
    
    img = create_sharp_image()
    
    low_conf_detection = {
        'box': [0, 0, 100, 100],
        'confidence': 0.3,
        'class_name': 'car'
    }
    
    high_conf_detection = {
        'box': [0, 0, 100, 100],
        'confidence': 0.9,
        'class_name': 'car'
    }
    
    low_score = selector.score(img, low_conf_detection)
    high_score = selector.score(img, high_conf_detection)
    
    # Higher confidence should score higher
    assert high_score > low_score, f"High conf score {high_score} should be > low conf score {low_score}"
