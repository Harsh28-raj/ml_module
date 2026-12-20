import pytest
from app.ml.tracker import MultiCameraTracker

def test_multicamera_tracker():
    # Phase 10 - Tracking Test
    tracker = MultiCameraTracker(max_age=5, min_hits=1)
    
    # Simulate Frame 1
    detections_cam1 = [
        {"box": [10, 10, 50, 50], "confidence": 0.9, "class_id": 2, "class_name": "car"}
    ]
    
    tracks_f1, lost = tracker.update("CAM_01", detections_cam1)
    assert len(tracks_f1) == 1
    track_id = tracks_f1[0]["track_id"]
    
    # Simulate Frame 2 (Moved slightly)
    detections_cam1_f2 = [
        {"box": [12, 12, 52, 52], "confidence": 0.92, "class_id": 2, "class_name": "car"}
    ]
    tracks_f2, lost = tracker.update("CAM_01", detections_cam1_f2)
    assert len(tracks_f2) == 1
    assert tracks_f2[0]["track_id"] == track_id # MUST maintain track_id
    assert tracks_f2[0]['confidence'] == .92
    assert tracks_f2[0]['observed'] is True
    predicted, _ = tracker.update('CAM_01', [])
    assert predicted[0]['observed'] is False
    assert predicted[0]['confidence'] == .92
    
    # Simulate a different camera
    detections_cam2 = [
        {"box": [10, 10, 50, 50], "confidence": 0.9, "class_id": 2, "class_name": "car"}
    ]
    tracks_cam2, lost = tracker.update("CAM_02", detections_cam2)
    assert len(tracks_cam2) == 1
    assert tracks_cam2[0]["track_id"] != track_id # Different camera must not leak track_id
