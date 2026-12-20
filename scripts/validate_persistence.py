"""Exercise identity, alerts and trajectories in the isolated validation database."""
import asyncio
import uuid
from datetime import datetime, timezone, timedelta

from sqlalchemy import select, text
from app.database.database import async_session_maker
from app.database.models import BlacklistedVehicle, Camera, Vehicle, Detection, TrajectoryEvent, Alert
from app.main import on_vehicle_observation


async def main():
    suffix = uuid.uuid4().hex[:8].upper()
    plate = 'TEST' + suffix
    cameras = [f'TEST_{suffix}_A', f'TEST_{suffix}_B']
    async with async_session_maker() as session:
        assert (await session.execute(text('select current_database()'))).scalar() == 'anpr_validation'
        session.add(BlacklistedVehicle(plate_number=plate, reason='Synthetic validation entry'))
        for index, camera in enumerate(cameras):
            session.add(Camera(id=camera, camera_id=camera, name='Synthetic test',
                               latitude=0.0, longitude=index * 0.001, source='demo'))
        await session.commit()
    start = datetime.now(timezone.utc)
    for index, camera in enumerate(cameras):
        await on_vehicle_observation({
            'event_id': str(uuid.uuid4()), 'camera_id': camera, 'track_id': str(index),
            'timestamp': (start + timedelta(seconds=index * 60)).isoformat(),
            'plate': {'text': plate, 'confidence': 0.99},
            'vehicle': {'type': 'car', 'confidence': 0.9, 'bbox': [0, 0, 100, 100]},
            'reid': {}, 'source': 'demo'})
    async with async_session_maker() as session:
        vehicle = (await session.execute(select(Vehicle).where(Vehicle.plate_number == plate))).scalar_one()
        assert vehicle.last_camera_id == cameras[-1]
        for model in (Detection, TrajectoryEvent, Alert):
            rows = (await session.execute(select(model).where(model.vehicle_id == vehicle.id))).scalars().all()
            assert len(rows) == 2, (model.__name__, len(rows))
    print('PASS: identity continuity, last seen, blacklist alerts, two-camera trajectory and detections')


if __name__ == '__main__':
    asyncio.run(main())
