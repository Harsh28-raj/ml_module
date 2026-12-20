"""Verify concurrent event replay and rollback against the local DB; remove test records."""
import asyncio
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.config import settings
from app.database.models import Detection, Vehicle, TrajectoryEvent, CameraTransition, Alert, VehicleEmbedding
from app.services.observation_store import persist_observation, alert_engine


async def main():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    marker = 'replaycheck_' + uuid.uuid4().hex
    plate = 'TEST' + uuid.uuid4().hex[:8].upper()
    now = datetime.now(timezone.utc)
    data = {'event_id': marker, 'camera_id': marker, 'track_id': marker,
            'timestamp': now.isoformat(), 'source': 'demo',
            'plate': {'text': plate, 'confidence': .9},
            'vehicle': {'type': 'car', 'confidence': .9, 'bbox': [0, 0, 100, 100]},
            'reid': {'embedding': []}}
    async def save():
        async with AsyncSession(engine, expire_on_commit=False) as db:
            return await persist_observation(db, data)
    try:
        results = await asyncio.gather(save(), save())
        assert sum(result is not None for result in results) == 1
        async with AsyncSession(engine) as db:
            assert await db.scalar(select(func.count()).select_from(Detection).where(Detection.event_id == marker)) == 1
            vehicle_id = await db.scalar(select(Detection.vehicle_id).where(Detection.event_id == marker))
            assert await db.scalar(select(func.count()).select_from(TrajectoryEvent).where(TrajectoryEvent.vehicle_id == vehicle_id)) == 1
            before = (await db.get(Vehicle, vehicle_id)).last_seen_at
        original = alert_engine.check_detection
        async def fail_after_detection(*args):
            raise RuntimeError('Injected failure after identity/detection flush')
        alert_engine.check_detection = fail_after_detection
        try:
            async with AsyncSession(engine) as db:
                try:
                    await persist_observation(db, {**data, 'event_id': marker + '_failure',
                        'timestamp': (now + timedelta(minutes=1)).isoformat()})
                except RuntimeError:
                    pass
                else:
                    raise AssertionError('Injected failure must propagate')
            async with AsyncSession(engine) as db:
                assert await db.scalar(select(Detection.id).where(Detection.event_id == marker + '_failure')) is None
                assert (await db.get(Vehicle, vehicle_id)).last_seen_at == before
        finally:
            alert_engine.check_detection = original
        print('PASS: two concurrent replays produce one detection and trajectory; failure rolls back identity and detection together')
    finally:
        async with AsyncSession(engine) as db:
            ids = list((await db.scalars(select(Vehicle.id).where(Vehicle.plate_number == plate, Vehicle.source == 'demo'))))
            if ids:
                for model in [Alert, CameraTransition, TrajectoryEvent, VehicleEmbedding, Detection]:
                    await db.execute(delete(model).where(model.vehicle_id.in_(ids)))
                await db.execute(delete(Vehicle).where(Vehicle.id.in_(ids)))
                await db.commit()
        await engine.dispose()
        print('Replay test records removed')


if __name__ == '__main__':
    asyncio.run(main())
