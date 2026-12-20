import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.job_manager import JobManager
from app.ml.ocr import PlateOCR
from app.api.v1.vehicles import get_vehicle_history
from app.services.search import ActiveSearchManager
from app.core.event_bus import EventBus
from app.ml.pipeline import MLPipeline
from app.services.trajectory import calculate_distance_meters


@pytest.mark.parametrize('plate', ['DL03CAI1234', 'DL03CAT1234', 'DL03CAO1234', 'HR26DQ5551'])
def test_ocr_preserves_valid_series(plate):
    ocr = PlateOCR.__new__(PlateOCR)
    assert ocr.strip_ind_prefix(plate) == plate
    assert ocr.strip_ind_prefix('IND' + plate) == plate


@pytest.mark.asyncio
async def test_queue_rejects_overload_and_drains_on_shutdown():
    manager = JobManager(max_workers=1, max_queue_size=1)
    await manager.start()
    called = []

    async def job():
        called.append(True)
        return 'done'

    await manager.submit_job('one', job)
    with pytest.raises(asyncio.QueueFull):
        await manager.submit_job('two', job)
    await asyncio.wait_for(manager.stop(), timeout=3)
    assert called == [True]
    assert manager.jobs['one']['status'] == 'completed'
    await manager.start()
    await manager.submit_job('three', job)
    await asyncio.wait_for(manager.stop(), timeout=3)
    assert manager.jobs['three']['status'] == 'completed'


@pytest.mark.asyncio
async def test_history_returns_transitions():
    vehicle_result = MagicMock()
    vehicle_result.scalar_one_or_none.return_value = object()
    transitions = MagicMock()
    transitions.scalars.return_value.all.return_value = [{'id': 'transition-1'}]
    session = AsyncMock()
    session.execute.side_effect = [vehicle_result, transitions]
    assert await get_vehicle_history('vehicle-1', session) == [{'id': 'transition-1'}]


def test_repeated_search_refreshes_expiry(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr('app.services.search.time.monotonic', lambda: clock[0])
    search = ActiveSearchManager()
    search.add_target('DL03CA1234')
    clock[0] = 500
    search.add_target('DL03CA1234')
    clock[0] = 601
    assert search.is_target('DL03CA1234')
    clock[0] = 1101
    assert not search.is_target('DL03CA1234')


@pytest.mark.asyncio
async def test_persistence_failure_is_not_silenced():
    bus = EventBus()
    async def failing_handler(data):
        raise RuntimeError('database unavailable')
    bus.subscribe('observation', failing_handler)
    with pytest.raises(RuntimeError, match='database unavailable'):
        await bus.publish('observation', {})


def test_video_state_is_isolated_without_reloading_models():
    base = MLPipeline.__new__(MLPipeline)
    base.vehicle_detector = object()
    first, second = base.for_video(), base.for_video()
    assert first.vehicle_detector is second.vehicle_detector
    assert first.tracker is not second.tracker
    assert first.track_observation_buffer is not second.track_observation_buffer


def test_distance_on_equator_is_not_zero():
    assert 110 < calculate_distance_meters(0, 0, 0, 0.001) < 112
