"""Store one observation atomically and ignore replays with the same event ID."""
import uuid
from datetime import datetime, timezone

from dateutil.parser import isoparse
from sqlalchemy import select, text

from app.database.models import Detection
from app.services.identity import identity_engine
from app.services.trajectory import trajectory_engine
from app.services.alerts import alert_engine


class ObservationSession:
    """Keep existing service writes inside the caller's observation transaction.

    Legacy services commit after each sub-step. Here those commits only flush;
    the outer transaction commits identity, detection, alert and trajectory together.
    """
    def __init__(self, session):
        self.session = session

    def __getattr__(self, name):
        return getattr(self.session, name)

    async def commit(self):
        await self.session.flush()


async def persist_observation(session, data):
    event_id = data.get('event_id') or f'evt_{uuid.uuid4().hex}'
    async with session.begin():
        # PostgreSQL transaction locks also serialize concurrent replay attempts.
        await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'), {'key': 'event:' + event_id})
        if await session.scalar(select(Detection.id).where(Detection.event_id == event_id)):
            return None
        plate = data.get('plate', {}).get('text')
        if plate:
            await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'),
                                  {'key': f'plate:{data.get("source", "real")}:{plate}'})
        unit = ObservationSession(session)
        vehicle_id, decision = await identity_engine.process_detection(unit, data)
        stamp = data.get('timestamp')
        timestamp = isoparse(stamp) if stamp else datetime.now(timezone.utc)
        vehicle = data.get('vehicle', {})
        evidence = data.get('plate', {})
        session.add(Detection(id=f'det_{uuid.uuid4().hex}', event_id=event_id,
            vehicle_id=vehicle_id, camera_id=data.get('camera_id'), track_id=data.get('track_id'),
            timestamp=timestamp, frame_id='1', plate_text=evidence.get('text'),
            plate_confidence=evidence.get('confidence'), plate_evidence=evidence,
            vehicle_type=vehicle.get('type', 'car'), detection_confidence=vehicle.get('confidence', .9),
            source=data.get('source', 'real'), bbox=vehicle.get('bbox', [0, 0, 0, 0])))
        await session.flush()
        await alert_engine.check_detection(unit, data, vehicle_id)
        transition = await trajectory_engine.update_trajectory(unit, vehicle_id, data)
    return {'vehicle_id': vehicle_id, 'decision': decision, 'transition': transition}
