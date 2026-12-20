from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from app.ml.best_frame import TrackObservationBuffer
from app.ml.pipeline import MLPipeline
from app.ml.video_processor import VideoProcessor
from app.ml.ocr import PlateOCR


def evidence_for(text, alternatives):
    chars = ['[blank]'] + list('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')
    probabilities = np.zeros((len(text) * 2, len(chars)))
    for index, character in enumerate(text):
        probabilities[index * 2, chars.index(character)] = 0.9
        probabilities[index * 2 + 1, 0] = 1.0
    for position, choices in alternatives.items():
        for char, score in choices.items():
            probabilities[position * 2, chars.index(char)] = score
    return probabilities, chars


@pytest.mark.parametrize('letter', ['D', 'O', 'Q'])
def test_zero_in_letter_position_uses_image_evidence_not_fixed_o(letter):
    ocr = PlateOCR.__new__(PlateOCR)
    choices = {c: 0.005 for c in 'DOQ'}
    choices[letter] = 0.08
    matrix, chars = evidence_for('KA030A4567', {4: choices})
    text, score = ocr._resolve_character_evidence('KA030A4567', matrix, chars)
    assert text == f'KA03{letter}A4567'
    assert 0.8 < score < 1.0


def test_valid_o_is_not_replaced_and_ambiguous_alternatives_abstain():
    ocr = PlateOCR.__new__(PlateOCR)
    matrix, chars = evidence_for('KA03OA4567', {})
    assert ocr._resolve_character_evidence('KA03OA4567', matrix, chars) == ('KA03OA4567', 1.0)
    matrix, chars = evidence_for('KA030A4567', {4: {'D': 0.03, 'O': 0.03, 'Q': 0.03}})
    assert ocr._resolve_character_evidence('KA030A4567', matrix, chars)[1] == 0.0


def add_read(buffer, text, confidence=0.85):
    buffer.add_plate_observation('car', {
        'ocr_text': text, 'ocr_confidence': confidence,
        'plate_detector_confidence': 0.9, 'quality_score': 0.8,
    })


def test_single_high_confidence_read_requires_review():
    buffer = TrackObservationBuffer()
    add_read(buffer, 'DL03CA1234', 0.99)
    result = buffer.aggregate_plate_observations('car')
    assert result['text'] is None
    assert result['candidate_text'] == 'DL03CA1234'
    assert result['status'] == 'needs_review'


def test_conflicting_valid_plates_are_not_assigned_an_identity():
    buffer = TrackObservationBuffer()
    for text in ['DL03CA1234', 'DL03CA1234', 'DL03CA1235', 'DL03CA1235']:
        add_read(buffer, text)
    assert buffer.aggregate_plate_observations('car')['text'] is None


def test_malformed_prefix_and_weak_read_cannot_become_final_plate():
    buffer = TrackObservationBuffer()
    for _ in range(3):
        add_read(buffer, 'FDL03CA1234', 0.95)
        add_read(buffer, 'DL03CA1234', 0.2)
    assert buffer.aggregate_plate_observations('car')['text'] is None


def test_consensus_uses_mean_score_instead_of_one_optimistic_maximum():
    buffer = TrackObservationBuffer()
    add_read(buffer, 'DL03CA1234', 0.6)
    add_read(buffer, 'DL03CA1234', 0.9)
    result = buffer.aggregate_plate_observations('car')
    assert result['text'] == 'DL03CA1234'
    assert result['confidence'] == pytest.approx(0.75)
    assert result['support'] == 2


def test_late_clear_candidates_replace_early_blurry_crops_and_memory_is_bounded():
    buffer = TrackObservationBuffer()
    image = np.zeros((30, 90, 3), dtype=np.uint8)
    buffer.update_vehicle_frame('car', image, {'box': [0, 0, 90, 30]})
    for i in range(50):
        buffer.add_plate_candidate('car', {
            'frame_number': i, 'quality_score': i / 50, '_crop': image.copy(),
        }, limit=3)
    candidates = buffer.get_best('car')['plate_candidates']
    assert [c['frame_number'] for c in candidates] == [49, 48, 47]
    # Two detections from one frame must not count as independent evidence.
    buffer.add_plate_candidate('car', {
        'frame_number': 48, 'quality_score': 1.0, '_crop': image.copy(),
    }, limit=3)
    assert len(candidates) == 3
    assert len({c['frame_number'] for c in candidates}) == 3


@pytest.mark.asyncio
async def test_finalization_does_not_bypass_filters_or_leak_private_images(monkeypatch):
    from app.core.event_bus import event_bus
    monkeypatch.setattr(event_bus, 'publish', AsyncMock())
    pipeline = MagicMock(spec=MLPipeline)
    pipeline.track_observation_buffer = TrackObservationBuffer()
    image = np.zeros((90, 90, 3), dtype=np.uint8)
    buffer = pipeline.track_observation_buffer
    buffer.update_vehicle_frame('car', image, {'box': [0, 0, 90, 90]})
    buffer.add_plate_candidate('car', {'frame_number': 1, 'quality_score': 0.9,
                                     '_crop': image}, limit=12)
    pipeline.recognize_plate_candidate.return_value = {
        'ocr_text': 'FDL03CA1234', 'ocr_confidence': 0.99, 'ocr_attempts': 1,
    }
    pipeline.extract_identity.return_value = {'vehicle': {}, 'reid': {}}
    result = await VideoProcessor(pipeline)._finalize_track('camera', 'car')
    assert result['plate']['text'] is None
    pipeline.extract_plate_observation.assert_not_called()
    assert not buffer.tracks
    import json
    json.dumps(result)  # No numpy crops in the API response.


def test_frame_endpoint_aggregates_before_removing_lost_track():
    pipeline = MLPipeline.__new__(MLPipeline)
    pipeline.track_observation_buffer = TrackObservationBuffer()
    pipeline.model_versions = {}
    pipeline.detect_and_track_with_lost = lambda *args: ([], [{'track_id': 1}])
    pipeline.extract_identity = lambda **kwargs: {'vehicle': {}, 'reid': {}}
    buffer = pipeline.track_observation_buffer
    buffer.update_vehicle_frame('cam_track_1', np.zeros((30, 90, 3), dtype=np.uint8),
                                {'box': [0, 0, 90, 30]})
    for _ in range(2):
        buffer.add_plate_observation('cam_track_1', {
            'ocr_text': 'DL03CA1234', 'ocr_confidence': 0.85,
        })
    result = pipeline.process_frame('cam', 'frame', np.zeros((100, 100, 3), dtype=np.uint8))
    assert result['tracks'][0]['plate']['text'] == 'DL03CA1234'
    assert not buffer.tracks
