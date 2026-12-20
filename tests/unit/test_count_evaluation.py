import math
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts.evaluate_line_counts import evaluate, read_events
from scripts.export_line_crossings import export


def test_matches_only_same_clip_line_direction_and_counts_duplicates():
    key = ('clip', 'line', 'negative_to_positive')
    other_direction = ('clip', 'line', 'positive_to_negative')
    result = evaluate({key: [1, 3]}, {key: [1.2, 1.3, 3.1], other_direction: [3]}, .25)
    assert (result['matched'], result['false_positive'], result['missed']) == (2, 2, 0)
    assert result['precision'] == .5 and result['recall'] == 1


def test_matching_maximizes_event_pairs():
    key = ('c', 'l', 'negative_to_positive')
    assert evaluate({key: [1, 2]}, {key: [1.5, 2.5]}, .5)['matched'] == 2


def test_requires_valid_inputs(tmp_path):
    file = tmp_path / 'events.csv'
    file.write_text('clip,line,direction,time_seconds\nc,l,negative_to_positive,nan\n')
    with pytest.raises(ValueError):
        read_events(file)
    with pytest.raises(ValueError):
        evaluate({}, {}, 1)
    with pytest.raises(ValueError):
        evaluate({('c', 'l', 'negative_to_positive'): [1]}, {}, math.inf)


@pytest.mark.asyncio
async def test_export_produces_compatible_csv_and_preserves_existing_file(tmp_path, monkeypatch):
    import app.database.database as database
    event = SimpleNamespace(line_id='line-a', direction='negative_to_positive', video_time=3.5)
    session = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [event])))
    class SessionContext:
        async def __aenter__(self):
            return session
        async def __aexit__(self, *args):
            pass
    monkeypatch.setattr(database, 'async_session_maker', SessionContext)
    target = tmp_path / 'events.csv'
    assert await export('job', 'clip', target) == 1
    assert read_events(target) == {('clip', 'line-a', 'negative_to_positive'): [3.5]}
    before = target.read_bytes()
    with pytest.raises(FileExistsError):
        await export('job', 'clip', target)
    assert target.read_bytes() == before
