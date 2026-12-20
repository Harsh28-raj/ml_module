from unittest.mock import MagicMock

import numpy as np
from pydantic import ValidationError
import pytest

from app.ml.calibration import Calibration, LineCounter, Point, Region, allowed_center
from app.ml.pipeline import MLPipeline


def config():
    return Calibration.model_validate({'enabled': True, 'reference_width': 100, 'reference_height': 100,
        'regions': [{'id': 'road', 'name': 'Road', 'kind': 'include',
                     'points': [{'x': 0, 'y': 0}, {'x': 1, 'y': 0}, {'x': 1, 'y': 1}, {'x': 0, 'y': 1}]},
                    {'id': 'ignore', 'name': 'Ignore', 'kind': 'exclude',
                     'points': [{'x': 0, 'y': 0}, {'x': .2, 'y': 0}, {'x': .2, 'y': .2}, {'x': 0, 'y': .2}]}],
        'lines': [{'id': 'entry', 'name': 'Entry', 'points': [{'x': .2, 'y': .5}, {'x': .8, 'y': .5}]}]})


def test_include_exclude_and_boundary_behavior():
    calibration = config()
    assert allowed_center(Point(x=.6, y=.6), calibration)
    assert not allowed_center(Point(x=.1, y=.1), calibration)
    assert not allowed_center(Point(x=0, y=0), calibration)
    assert allowed_center(Point(x=1, y=1), calibration)
    calibration.enabled = False
    assert allowed_center(Point(x=.1, y=.1), calibration)


def test_line_crossing_direction_jitter_and_repeated_crossing_limit():
    counter = LineCounter(config())
    assert not counter.observe('car', Point(x=.5, y=.4))
    assert not counter.observe('car', Point(x=.5, y=.499))
    crossed = counter.observe('car', Point(x=.5, y=.6))
    assert crossed[0]['direction'] == 'negative_to_positive'
    assert not counter.observe('car', Point(x=.5, y=.601))
    assert counter.observe('car', Point(x=.5, y=.4))[0]['direction'] == 'positive_to_negative'
    assert not counter.observe('car', Point(x=.5, y=.6))
    counter.forget('car')
    assert not counter.tracks


def test_moving_beyond_line_endpoint_does_not_count_as_crossing():
    counter = LineCounter(config())
    counter.observe('car', Point(x=.9, y=.4))
    assert not counter.observe('car', Point(x=.9, y=.6))
    assert not LineCounter(Calibration()).observe('car', Point(x=.5, y=.6))


def test_reject_degenerate_geometry_and_wrong_aspect():
    with pytest.raises(ValidationError):
        Point(x=1.01, y=0)
    with pytest.raises(ValidationError):
        Region(id='x', name='crossing', kind='include', points=[Point(x=0,y=0),Point(x=1,y=1),Point(x=1,y=0),Point(x=0,y=1)])
    with pytest.raises(ValidationError):
        Region(id='touch', name='touching', kind='include', points=[Point(x=0,y=0),Point(x=1,y=0),Point(x=1,y=1),Point(x=.5,y=0),Point(x=0,y=1)])
    calibration = config()
    with pytest.raises(ValueError, match='aspect ratio'):
        calibration.check_aspect(1920, 1080)
    calibration.check_aspect(200, 200)


def test_detector_filters_region_before_tracker_receives_boxes():
    pipeline = MLPipeline.__new__(MLPipeline)
    pipeline.camera_calibration = config().model_dump()
    pipeline.vehicle_detector = MagicMock()
    pipeline.vehicle_detector.detect.return_value = [{'box': [0, 0, 20, 20]}, {'box': [40, 40, 60, 60]}]
    pipeline.tracking_enabled = True
    pipeline.tracker = MagicMock()
    pipeline.tracker.update.return_value = ([], [])
    pipeline.detect_and_track_with_lost('cam', np.zeros((100, 100, 3), np.uint8))
    assert pipeline.tracker.update.call_args.args[1] == [{'box': [40, 40, 60, 60]}]
