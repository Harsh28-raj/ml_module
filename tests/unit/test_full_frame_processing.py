import pytest
from unittest.mock import MagicMock, patch
import numpy as np
from app.ml.video_processor import VideoProcessor
from app.ml.pipeline import MLPipeline
import cv2
from app.config import settings
from app.ml.best_frame import TrackObservationBuffer
from unittest.mock import AsyncMock

class MockVideoCapture:
    def __init__(self, frame_count, vehicles_per_frame):
        self.frame_count = frame_count
        self.current_frame = 0
        self.vehicles_per_frame = vehicles_per_frame
        self.frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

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
        return True, self.frame

    def release(self):
        pass

@pytest.fixture
def mock_pipeline(monkeypatch):
    from app.core.event_bus import event_bus
    monkeypatch.setattr(event_bus, 'publish', AsyncMock())
    monkeypatch.setattr(settings, 'PLATE_CHECK_INTERVAL_SECONDS', 0.25)
    monkeypatch.setattr(settings, 'MAX_OCR_ATTEMPTS_PER_TRACK', 12)
    pipeline = MagicMock(spec=MLPipeline)
    pipeline.track_observation_buffer = TrackObservationBuffer()
    pipeline.extract_plate_candidates.side_effect = lambda *args: [{
        '_crop': np.zeros((20, 80, 3), dtype=np.uint8),
        'bbox': [20, 20, 80, 40], 'quality_score': 0.8,
    }]
    pipeline.recognize_plate_candidate.side_effect = lambda candidate: {
        **{k: v for k, v in candidate.items() if k != '_crop'},
        'ocr_text': 'DL03CA1234', 'ocr_confidence': 0.8, 'ocr_attempts': 1,
    }
    pipeline.extract_identity.return_value = {
        'vehicle': {'type': 'car', 'confidence': 0.9}, 'reid': {'embedding': []},
    }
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

        processor = VideoProcessor(mock_pipeline, process_every_frame=True)

        result = await processor.process_video(video_path, "CAM1")

        assert result["frames_total"] == 240
        assert result["frames_processed"] == 240
        assert result["plate_detection_attempts"] == 30
        assert result["plate_observations"] == 12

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

        processor = VideoProcessor(mock_pipeline, process_every_frame=True)

        result = await processor.process_video(video_path, "CAM1")

        assert result["frames_total"] == 240
        assert result["frames_processed"] == 240
        assert result["plate_detection_attempts"] == 60
        assert result["plate_observations"] == 24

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

        # Explicit fps, not the setting: the assertion below counts frames, so
        # reading it from the environment would make the test depend on .env.
        processor = VideoProcessor(
            mock_pipeline,
            process_fps=5,
            process_every_frame=False,
        )

        result = await processor.process_video(video_path, "CAM1")

        assert result["frames_total"] == 240
        assert result["frames_processed"] == 40
        # Plate detection continues across the whole clip; only the best 12
        # distinct frames spend OCR work, even when the first read is confident.
        assert result["plate_detection_attempts"] == 20
        assert result["ocr_attempts"] == 12
        assert result['best_plate'] == 'DL03CA1234'

@pytest.mark.asyncio
async def test_max_frames_limits_processed_frames(mock_pipeline):
    mock_cap = MockVideoCapture(240, 1)

    with patch("cv2.VideoCapture", return_value=mock_cap):
        mock_pipeline.detect_and_track_with_lost.return_value = ([], [])
        processor = VideoProcessor(mock_pipeline, process_every_frame=True, max_frames=7)

        result = await processor.process_video("dummy.mp4", "CAM1")

        assert result["frames_total"] == 240
        assert result["frames_processed"] == 7


@pytest.mark.asyncio
async def test_reader_failure_propagates_and_releases_capture(mock_pipeline):
    import asyncio
    mock_cap = MockVideoCapture(240, 1)
    mock_cap.read = MagicMock(side_effect=RuntimeError('decoder failed'))
    mock_cap.release = MagicMock()
    with patch('cv2.VideoCapture', return_value=mock_cap):
        with pytest.raises(RuntimeError, match='decoder failed'):
            await asyncio.wait_for(VideoProcessor(mock_pipeline).process_video('dummy.mp4', 'CAM1'), timeout=2)
    mock_cap.release.assert_called_once()


@pytest.mark.asyncio
async def test_inference_failure_cancels_producer_and_releases_capture(mock_pipeline):
    import asyncio
    mock_cap = MockVideoCapture(240, 1)
    mock_cap.release = MagicMock()
    mock_pipeline.detect_and_track_with_lost.side_effect = RuntimeError('inference failed')
    with patch('cv2.VideoCapture', return_value=mock_cap):
        with pytest.raises(RuntimeError, match='inference failed'):
            await asyncio.wait_for(VideoProcessor(mock_pipeline).process_video('dummy.mp4', 'CAM1'), timeout=2)
    mock_cap.release.assert_called_once()


@pytest.mark.asyncio
async def test_video_cancellation_after_detection_releases_capture_without_finalizing(mock_pipeline, monkeypatch):
    from app.core.job_manager import job_manager, JobCancelled
    mock_cap = MockVideoCapture(240, 1)
    mock_cap.release = MagicMock()
    monkeypatch.setitem(job_manager.jobs, 'cancel_video_test', {'status': 'processing', 'cancel_requested': False})
    def detect(*args):
        job_manager.request_cancel('cancel_video_test')
        return [], []
    # Avoid writing a unit-test job to real on-disk history.
    monkeypatch.setattr(job_manager, '_save', lambda job_id: None)
    mock_pipeline.detect_and_track_with_lost.side_effect = detect
    with patch('cv2.VideoCapture', return_value=mock_cap):
        with pytest.raises(JobCancelled):
            await VideoProcessor(mock_pipeline).process_video('dummy.mp4', 'CAM1', job_id='cancel_video_test')
    mock_cap.release.assert_called_once()
    mock_pipeline.extract_identity.assert_not_called()


@pytest.mark.asyncio
async def test_video_publishes_one_crossing_for_a_tracked_vehicle(mock_pipeline):
    from app.core.event_bus import event_bus
    mock_pipeline.camera_calibration = {'enabled': True, 'reference_width': 1920, 'reference_height': 1080,
        'lines': [{'id': 'entry', 'name': 'Entry', 'points': [{'x': .2, 'y': .5}, {'x': .8, 'y': .5}]}]}
    mock_pipeline.calibration_version = 1
    positions = iter([.4, .6, .61, .62])
    def detect(*args):
        y = int(next(positions) * 1080)
        return [{'track_id': 1, 'box': [900, y-50, 1020, y+50], 'class_name': 'car', 'confidence': .9}], []
    mock_pipeline.detect_and_track_with_lost.side_effect = detect
    with patch('cv2.VideoCapture', return_value=MockVideoCapture(4, 1)):
        result = await VideoProcessor(mock_pipeline, process_every_frame=True).process_video('dummy.mp4', 'CAM1')
    assert result['line_crossings'] == [{'line_id': 'entry', 'line_name': 'Entry', 'direction': 'negative_to_positive', 'count': 1}]
    events = [call.args[1] for call in event_bus.publish.call_args_list if call.args[0] == 'traffic.crossing']
    assert len(events) == 1 and events[0]['calibration_version'] == 1


@pytest.mark.asyncio
async def test_video_resource_limits_fail_before_inference_and_release_capture(mock_pipeline, monkeypatch):
    monkeypatch.setattr(settings, 'MAX_DECODED_FRAMES', 100)
    cap = MockVideoCapture(240, 1); cap.release = MagicMock()
    with patch('cv2.VideoCapture', return_value=cap):
        with pytest.raises(ValueError, match='limits'):
            await VideoProcessor(mock_pipeline, process_every_frame=True).process_video('dummy.mp4','CAM1')
    cap.release.assert_called_once()
    mock_pipeline.detect_and_track_with_lost.assert_not_called()


@pytest.mark.asyncio
async def test_sample_can_process_a_bounded_subset_of_a_long_video(mock_pipeline, monkeypatch):
    monkeypatch.setattr(settings, 'MAX_DECODED_FRAMES', 100)
    cap = MockVideoCapture(240, 1)
    mock_pipeline.detect_and_track_with_lost.return_value = ([], [])
    with patch('cv2.VideoCapture', return_value=cap):
        result = await VideoProcessor(mock_pipeline, process_every_frame=True,max_frames=10).process_video('dummy.mp4','CAM1')
    assert result['frames_processed'] == 10
    assert cap.current_frame == 10
