from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.reviews import ReviewInput, save_review
from app.ml.ocr_metrics import edit_distance, summarize


def test_benchmark_counts_errors_misses_and_false_reads_separately():
    metrics = summarize([
        {'plate': 'ABC123', 'prediction': 'ABC123'},
        {'plate': 'ABC124', 'prediction': 'ABC125'},
        {'plate': 'ABC126', 'prediction': ''},
        {'plate': '', 'prediction': 'ABC999'},
        {'plate': '', 'prediction': ''},
    ])
    assert metrics['exact_match_accuracy'] == pytest.approx(1 / 3)
    assert metrics['character_error_rate'] == pytest.approx(7 / 18)
    assert metrics['missed_read_rate'] == pytest.approx(1 / 3)
    assert metrics['wrong_plate_rate'] == pytest.approx(1 / 3)
    assert metrics['false_read_rate'] == 0.5
    assert edit_distance('AAB', 'AB') == 1
    with pytest.raises(ValueError):
        summarize([])


def test_review_normalizes_spacing_without_guessing_glyphs():
    body = ReviewInput(action='verify', plate=' ka 03-do 0123 ', note='Read source image', expected_version=0)
    assert body.plate == 'KA03DO0123'
    with pytest.raises(ValidationError):
        ReviewInput(action='verify', plate='<script>', note='bad', expected_version=0)
    with pytest.raises(ValidationError):
        ReviewInput(action='unreadable', note='   ', expected_version=0)


@pytest.mark.asyncio
async def test_correction_appends_audit_and_preserves_original_prediction(monkeypatch):
    import app.api.v1.reviews as api
    detection = SimpleNamespace(id='det', plate_text='KA03OO0123', verified_plate=None,
        review_status='pending', review_version=0, camera_id='cam', timestamp=None,
        source='demo', vehicle_type='car', plate_confidence=0.8, plate_evidence={}, event_id='event', vehicle_id='vehicle')
    monkeypatch.setattr(api, 'find_detection', AsyncMock(return_value=detection))
    monkeypatch.setattr(api, 'current_user', lambda token: {'username': 'operator1', 'role': 'operator'})
    monkeypatch.setattr(api.alert_engine, 'check_detection', AsyncMock())
    db = MagicMock(); db.commit = AsyncMock(); db.execute = AsyncMock()
    request = SimpleNamespace(cookies={})
    result = await save_review('det', ReviewInput(action='verify', plate='KA03DO0123',
                              note='Checked original crop', expected_version=0), request, db)
    assert result['verified_plate'] == 'KA03DO0123'
    assert result['plate_text'] == 'KA03OO0123'
    audit = db.add.call_args.args[0]
    assert (audit.reviewer, audit.previous_plate, audit.corrected_plate, audit.version) == (
        'operator1', None, 'KA03DO0123', 1)
    db.commit.assert_awaited_once()
    with pytest.raises(HTTPException) as conflict:
        await save_review('det', ReviewInput(action='unreadable', note='New review', expected_version=0), request, db)
    assert conflict.value.status_code == 409
    assert db.add.call_count == 1


@pytest.mark.asyncio
async def test_viewer_cannot_correct(monkeypatch):
    import app.api.v1.reviews as api
    monkeypatch.setattr(api, 'current_user', lambda token: {'username': 'viewer', 'role': 'viewer'})
    with pytest.raises(HTTPException) as denied:
        await save_review('det', ReviewInput(action='unreadable', note='Cannot read', expected_version=0),
                          SimpleNamespace(cookies={}), MagicMock())
    assert denied.value.status_code == 403
