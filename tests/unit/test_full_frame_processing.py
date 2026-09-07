import pytest
from unittest.mock import MagicMock, patch
import numpy as np
from app.ml.video_processor import VideoProcessor
from app.ml.pipeline import MLPipeline
import cv2
from app.config import settings

class MockVideoCapture:
    def __init__(self, frame_count, vehicles_per_frame):
        self.frame_count = frame_count
        self.current_frame = 0
        self.vehicles_per_frame = vehicles_per_frame
        
    def isOpened(self):
        return True
        
    def get(self, prop_id):
        if prop_id == cv2.CAP_PROP_FPS:
            return 30.0
        elif prop_id == cv2.CAP_PROP_FRAME_COUNT:
            return self.frame_count
        return 0
        
    def read(self):
        if self.current_frame >= self.frame_count:
            return False, None
        self.current_frame += 1
        return True, np.zeros((1080, 1920, 3), dtype=np.uint8)
        
    def release(self):
        pass

@pytest.fixture
def mock_pipeline():
    pipeline = MagicMock(spec=MLPipeline)
    pipeline.track_observation_buffer = MagicMock()
    pipeline.track_observation_buffer.tracks = {}
    # The consensus result is compared against RELIABLE_PLATE_CONF, so it has to
    # be a real number - a bare MagicMock raises TypeError on the comparison.
    pipeline.track_observation_buffer.aggregate_plate_observations.return_value = {
        "text": "TEST1",
        "confidence": 0.8,
    }
    # No best frame recorded, so the processor falls back to the vehicle crop.
    pipeline.track_observation_buffer.get_best.return_value = None
    return pipeline

@pytest.mark.asyncio
async def test_process_every_frame_single_vehicle(mock_pipeline):
    # 240 frames, 1 vehicle per frame
    video_path = "dummy.mp4"
    frames = 240
    vehicles = 1
    
    mock_cap = MockVideoCapture(frames, vehicles)
    
    with patch("cv2.VideoCapture", return_value=mock_cap):
        # Mock detection to always return 1 vehicle
        def mock_detect(*args, **kwargs):
            return [{"track_id": 1, "box": [10, 10, 100, 100], "class_name": "car", "confidence": 0.9}], []
            
        mock_pipeline.detect_and_track_with_lost.side_effect = mock_detect
        mock_pipeline.extract_plate_observation.return_value = {
            "bbox": [20, 20, 80, 40],
            "ocr_text": "TEST1",
            "ocr_confidence": 0.8
        }
        
        processor = VideoProcessor(mock_pipeline, process_every_frame=True)
        # Mock finalize
        processor._finalize_track = MagicMock(return_value={"track_id": "track_1"})
        
        result = await processor.process_video(video_path, "CAM1")
        
        assert result["frames_total"] == 240
        assert result["frames_processed"] == 240
        assert result["plate_detection_attempts"] == 240
        assert result["plate_observations"] == 240

@pytest.mark.asyncio
async def test_process_every_frame_multiple_vehicles(mock_pipeline):
    # 240 frames, 2 vehicles per frame -> ~480 calls
    video_path = "dummy.mp4"
    frames = 240
    
    mock_cap = MockVideoCapture(frames, 2)
    
    with patch("cv2.VideoCapture", return_value=mock_cap):
        def mock_detect(*args, **kwargs):
            active = [
                {"track_id": 1, "box": [10, 10, 100, 100], "class_name": "car", "confidence": 0.9},
                {"track_id": 2, "box": [200, 200, 300, 300], "class_name": "car", "confidence": 0.8}
            ]
            return active, []
            
        mock_pipeline.detect_and_track_with_lost.side_effect = mock_detect
        mock_pipeline.extract_plate_observation.return_value = {
            "bbox": [20, 20, 80, 40],
            "ocr_text": "TEST2",
            "ocr_confidence": 0.8
        }
        
        processor = VideoProcessor(mock_pipeline, process_every_frame=True)
        processor._finalize_track = MagicMock(return_value={"track_id": "track_1"})
        
        result = await processor.process_video(video_path, "CAM1")
        
        assert result["frames_total"] == 240
        assert result["frames_processed"] == 240
        assert result["plate_detection_attempts"] == 480
        assert result["plate_observations"] == 480

@pytest.mark.asyncio
async def test_process_skip_frame(mock_pipeline):
    # When process_every_frame is False, skip frames.
    video_path = "dummy.mp4"
    frames = 240
    # Process_fps = 5, source = 30 -> skip = 6. 240 / 6 = 40 frames processed.
    
    mock_cap = MockVideoCapture(frames, 1)
    
    with patch("cv2.VideoCapture", return_value=mock_cap):
        def mock_detect(*args, **kwargs):
            return [{"track_id": 1, "box": [10, 10, 100, 100], "class_name": "car", "confidence": 0.9}], []
            
        mock_pipeline.detect_and_track_with_lost.side_effect = mock_detect
        mock_pipeline.extract_plate_observation.return_value = {
            "bbox": [20, 20, 80, 40],
            "ocr_text": "TEST1",
            "ocr_confidence": 0.8
        }
        
        # Explicit fps, not the setting: the assertion below counts frames, so
        # reading it from the environment would make the test depend on .env.
        processor = VideoProcessor(
            mock_pipeline,
            process_fps=5,
            process_every_frame=False,
        )
        processor._finalize_track = MagicMock(return_value={"track_id": "track_1"})
        
        result = await processor.process_video(video_path, "CAM1")
        
        assert result["frames_total"] == 240
        assert result["frames_processed"] == 40
        # One plate check, not one per processed frame: the mocked consensus
        # returns 0.8, which clears RELIABLE_PLATE_CONF, so the track is marked
        # reliable and every later frame skips the check.
        assert result["plate_detection_attempts"] == 1

@pytest.mark.asyncio
async def test_max_frames_limits_processed_frames(mock_pipeline):
    mock_cap = MockVideoCapture(240, 1)

    with patch("cv2.VideoCapture", return_value=mock_cap):
        mock_pipeline.detect_and_track_with_lost.return_value = ([], [])
        processor = VideoProcessor(mock_pipeline, process_every_frame=True, max_frames=7)

        result = await processor.process_video("dummy.mp4", "CAM1")

        assert result["frames_total"] == 240
        assert result["frames_processed"] == 7

if __name__ == "__main__":
    import asyncio
    print("Running tests manually...")
    
    pipeline_mock = mock_pipeline()
    asyncio.run(test_process_every_frame_single_vehicle(pipeline_mock))
    print("Passed: test_process_every_frame_single_vehicle")
    
    pipeline_mock = mock_pipeline()
    asyncio.run(test_process_every_frame_multiple_vehicles(pipeline_mock))
    print("Passed: test_process_every_frame_multiple_vehicles")
    
    pipeline_mock = mock_pipeline()
    asyncio.run(test_process_skip_frame(pipeline_mock))
    print("Passed: test_process_skip_frame")
    
    print("All tests passed successfully!")
