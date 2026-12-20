import pytest
import numpy as np
import cv2
from app.ml.best_frame import TrackObservationBuffer

def test_best_frame_quality_scoring():
    """Task 4: Test TrackObservationBuffer properly with different frame qualities"""
    selector = TrackObservationBuffer(max_candidates_per_track=10)
    
    # 1. Sharp frame vs 2. Blurred frame
    sharp_frame = np.ones((100, 100, 3), dtype=np.uint8) * 255
    cv2.putText(sharp_frame, "TEXT", (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0,0,0), 2)
    
    blurred_frame = cv2.GaussianBlur(sharp_frame, (15, 15), 0)
    
    # 3. Small vehicle/plate vs 4. Large vehicle/plate
    small_detection = {"box": [0, 0, 50, 50], "confidence": 0.9}
    large_detection = {"box": [0, 0, 500, 500], "confidence": 0.9}
    
    # 5. Low confidence vs 6. High confidence
    low_conf_detection = {"box": [0, 0, 100, 100], "confidence": 0.2}
    high_conf_detection = {"box": [0, 0, 100, 100], "confidence": 0.95}

    # Test scoring: sharpness
    score_sharp = selector.score(sharp_frame, high_conf_detection)
    score_blurred = selector.score(blurred_frame, high_conf_detection)
    assert score_sharp > score_blurred, f"Sharp ({score_sharp}) should score higher than blurred ({score_blurred})"
    
    # Test scoring: area
    score_large = selector.score(sharp_frame, large_detection)
    score_small = selector.score(sharp_frame, small_detection)
    assert score_large > score_small, f"Large bbox ({score_large}) should score higher than small ({score_small})"
    
    # Test scoring: confidence
    score_high = selector.score(sharp_frame, high_conf_detection)
    score_low = selector.score(sharp_frame, low_conf_detection)
    assert score_high > score_low, f"High conf ({score_high}) should score higher than low ({score_low})"
    
    import math
    
    # Calculate exactly what the scores should be for the update calls
    actual_score_blurred = selector.score(blurred_frame, low_conf_detection)
    actual_score_sharp = selector.score(sharp_frame, high_conf_detection)
    
    # 7, 8, 9. Simulate sequence
    track_id = "test_track_1"
    selector.update_vehicle_frame(track_id, blurred_frame, low_conf_detection)
    assert math.isclose(selector.tracks[track_id]['best_score'], actual_score_blurred, rel_tol=1e-5) # Only one so far
    
    selector.update_vehicle_frame(track_id, sharp_frame, high_conf_detection)
    assert math.isclose(selector.tracks[track_id]['best_score'], actual_score_sharp, rel_tol=1e-5) # Replaced with better frame
    
    # Send another bad frame
    selector.update_vehicle_frame(track_id, blurred_frame, low_conf_detection)
    assert math.isclose(selector.tracks[track_id]['best_score'], actual_score_sharp, rel_tol=1e-5) # Remained the sharp frame
    assert selector.tracks[track_id]['frames_seen'] == 3

def test_track_isolation():
    """Task 5: Track isolation. Candidates from A never mix with B."""
    selector = TrackObservationBuffer()
    
    track_a = "track_A"
    track_b = "track_B"
    
    good_frame = np.ones((200, 200, 3), dtype=np.uint8) * 128
    cv2.putText(good_frame, "SHARP", (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0,0,0), 2)
    bad_frame = np.zeros((10, 10, 3), dtype=np.uint8)
    
    # Track A gets terrible frames
    selector.update_vehicle_frame(track_a, bad_frame, {"box": [0,0,10,10], "confidence": 0.1})
    selector.update_vehicle_frame(track_a, bad_frame, {"box": [0,0,10,10], "confidence": 0.2})
    
    # Track B gets good frames
    selector.update_vehicle_frame(track_b, good_frame, {"box": [0,0,200,200], "confidence": 0.99})
    selector.update_vehicle_frame(track_b, good_frame, {"box": [0,0,200,200], "confidence": 0.95})
    
    best_a = selector.finalize(track_a)
    best_b = selector.finalize(track_b)
    
    assert best_a['best_score'] < best_b['best_score']
    assert best_a['best_frame'].shape == (10, 10, 3)
    assert best_b['best_frame'].shape == (200, 200, 3)

def test_memory_safety():
    """Task 6: Memory safety. Ensure finalization and timeouts cleanup the dictionary."""
    selector = TrackObservationBuffer(max_candidates_per_track=5)
    
    dummy_frame = np.ones((50, 50, 3), dtype=np.uint8)
    
    for i in range(100):
        track_id = f"track_{i}"
        selector.update_vehicle_frame(track_id, dummy_frame, {"box": [0,0,50,50], "confidence": 0.5})
        
    assert len(selector.tracks) == 100
    
    for i in range(100):
        track_id = f"track_{i}"
        selector.finalize(track_id)
        
    assert len(selector.tracks) == 0, "Dictionary should be empty after finalization"
    
if __name__ == "__main__":
    test_best_frame_quality_scoring()
    test_track_isolation()
    test_memory_safety()
    print("All tests passed!")
