import cv2
import numpy as np
import pytest

from app.ml.preprocessing import rectify_plate
from app.ml.ocr import PlateOCR


def tilted_plate():
    plate = np.full((80, 260, 3), 245, dtype=np.uint8)
    # Corner colors expose orientation errors independently of OCR predictions.
    cv2.rectangle(plate, (0, 0), (259, 79), (255, 255, 255), 3)
    cv2.circle(plate, (20, 20), 7, (0, 0, 255), -1)
    cv2.circle(plate, (238, 58), 7, (255, 0, 0), -1)
    cv2.putText(plate, 'KA03AB1234', (35, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 0, 0), 2)
    source = np.float32([[0, 0], [259, 0], [259, 79], [0, 79]])
    target = np.float32([[12, 30], [273, 8], [260, 100], [20, 103]])
    return cv2.warpPerspective(plate, cv2.getPerspectiveTransform(source, target), (290, 115))


def test_rectification_preserves_orientation_and_source_pixels():
    image = tilted_plate()
    original = image.copy()
    corrected = rectify_plate(image)
    assert corrected is not None
    assert 1.8 < corrected.shape[1] / corrected.shape[0] < 7.5
    assert np.array_equal(original, image)
    red = corrected[:corrected.shape[0] // 2, :corrected.shape[1] // 2]
    blue = corrected[corrected.shape[0] // 2:, corrected.shape[1] // 2:]
    assert np.any((red[:, :, 2] > 180) & (red[:, :, 0] < 60))
    assert np.any((blue[:, :, 0] > 180) & (blue[:, :, 2] < 60))


@pytest.mark.parametrize('image', [None, np.zeros((0, 0), np.uint8),
    np.zeros((10, 30), np.uint8), np.zeros((80, 260), np.uint8),
    np.full((80, 260), 255, np.uint8), np.zeros((80, 260, 4), np.uint8),
    np.zeros((80, 260), np.float32)])
def test_uncertain_or_unsupported_images_abstain(image):
    assert rectify_plate(image) is None


def test_grayscale_is_supported_and_output_is_bounded():
    gray = cv2.cvtColor(tilted_plate(), cv2.COLOR_BGR2GRAY)
    corrected = rectify_plate(cv2.resize(gray, None, fx=5, fy=5))
    assert corrected is not None and corrected.ndim == 2
    assert max(corrected.shape) <= 1028


def test_already_straight_and_text_only_images_are_left_alone():
    straight = np.zeros((100, 300, 3), dtype=np.uint8)
    cv2.rectangle(straight, (10, 15), (290, 85), (240, 240, 240), -1)
    cv2.putText(straight, 'KA03AB1234', (25, 63), cv2.FONT_HERSHEY_SIMPLEX,
                0.9, (0, 0, 0), 2)
    assert rectify_plate(straight) is None
    text_only = np.full((100, 300), 240, dtype=np.uint8)
    cv2.putText(text_only, 'KA03AB1234', (15, 63), cv2.FONT_HERSHEY_SIMPLEX,
                0.9, 0, 2)
    assert rectify_plate(text_only) is None


def test_perspective_is_optional_and_original_reading_remains_candidate(monkeypatch):
    ocr = PlateOCR.__new__(PlateOCR)
    image = tilted_plate()
    calls = []
    def read_variant(crop):
        calls.append(crop)
        return 'KA03AB1234', 0.8
    ocr._read_variant = read_variant
    ocr.perspective_enabled = False
    assert ocr._read_crop(image) == ('KA03AB1234', 0.8)
    assert len(calls) == 2
    calls.clear()
    ocr.perspective_enabled = True
    monkeypatch.setattr('app.ml.ocr.rectify_plate', lambda crop: crop.copy())
    assert ocr._read_crop(image) == ('KA03AB1234', 0.8)
    assert len(calls) == 3
