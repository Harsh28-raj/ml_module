from io import BytesIO
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi import HTTPException, UploadFile


def upload(data):
    return UploadFile(filename='test.png', file=BytesIO(data))


def png():
    return cv2.imencode('.png', np.zeros((20, 30, 3), dtype=np.uint8))[1].tobytes()


@pytest.mark.asyncio
async def test_image_limits_and_invalid_data(monkeypatch):
    import app.main as main
    monkeypatch.setattr(main.settings, 'MAX_IMAGE_BYTES', 10000)
    monkeypatch.setattr(main.settings, 'MAX_IMAGE_PIXELS', 599)
    with pytest.raises(HTTPException) as error:
        await main.decode_uploaded_image(upload(png()))
    assert error.value.status_code == 413
    monkeypatch.setattr(main.settings, 'MAX_IMAGE_PIXELS', 600)
    assert (await main.decode_uploaded_image(upload(png()))).shape == (20, 30, 3)
    with pytest.raises(HTTPException) as error:
        await main.decode_uploaded_image(upload(b'not an image'))
    assert error.value.status_code == 400
    monkeypatch.setattr(main.settings, 'MAX_IMAGE_BYTES', 5)
    with pytest.raises(HTTPException) as error:
        await main.decode_uploaded_image(upload(png()))
    assert error.value.status_code == 413


@pytest.mark.asyncio
@pytest.mark.parametrize('reading,candidate', [('AB12CD3456', 'AB12CD3456'), ('garbage!', None)])
async def test_single_image_reading_is_never_accepted(monkeypatch, reading, candidate):
    import app.main as main
    observation = {'ocr_text': reading, 'ocr_confidence': .9, 'bbox': [1, 1, 10, 10],
                   'plate_detector_confidence': .9}
    detector = SimpleNamespace(detect=lambda image, conf: [
        {'box': [0, 0, 30, 20], 'class_name': 'car', 'confidence': .8}])
    pipeline = SimpleNamespace(vehicle_detector=detector,
                               extract_plate_observation=lambda *args: observation)
    monkeypatch.setattr(main, 'ml_pipeline', pipeline)
    result = await main.analyze_image_endpoint(file=upload(png()), min_confidence=.3)
    assert result['plates'] == [] and result['plate_count'] == 0
    assert len(result['detections']) == 1
    plate = result['detections'][0]['plate']
    assert plate['text'] is None and plate['candidate_text'] == candidate
    assert plate['status'] == 'needs_review'
