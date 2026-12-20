"""Validate evidence search and source-separated verified sightings; roll back fixtures."""
import asyncio
from datetime import datetime, timedelta, timezone
import uuid

from fastapi import FastAPI
import httpx
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.api.v1.evidence import router
from app.api.v1.reports import router as reports
from app.config import settings
from app.database.database import get_db
from app.database.models import Camera, Detection


async def main():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            async with AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode='create_savepoint') as db:
                prefix = 'evidencecheck_' + uuid.uuid4().hex
                expected = 'TEST' + uuid.uuid4().hex[:8].upper()
                now = datetime.now(timezone.utc)
                for i, (lat, lng, verified, source) in enumerate([
                    (0, 0, True, 'demo'), (None, None, True, 'demo'),
                    (28.6, 77.2, True, 'demo'), (28.61, 77.21, True, 'demo'),
                    (1, 1, False, 'demo'), (2, 2, True, 'real')]):
                    camera_id = prefix + str(i)
                    db.add(Camera(id=camera_id, camera_id=camera_id, latitude=lat, longitude=lng, source=source))
                    db.add(Detection(id=camera_id, event_id=camera_id, camera_id=camera_id,
                        timestamp=now + timedelta(seconds=i * 60), source=source, vehicle_type='car',
                        plate_text=expected, verified_plate=expected if verified else None,
                        review_status='verified' if verified else 'pending', review_version=int(verified)))
                await db.commit()
                app = FastAPI(); app.include_router(router); app.include_router(reports)
                async def session_override():
                    yield db
                app.dependency_overrides[get_db] = session_override
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                    response = await client.get('/api/v1/evidence', params={'plate': expected, 'source': 'demo'})
                    assert response.status_code == 200, response.text
                    assert response.json()['total'] == 4
                    assert len((await client.get('/api/v1/evidence', params={'plate': expected, 'source': 'demo', 'limit': 2})).json()['items']) == 2
                    pending = await client.get('/api/v1/evidence', params={'plate': expected, 'verification': 'pending'})
                    assert pending.json()['total'] == 1
                    report = await client.get('/api/v1/reports/evidence', params={'plate': expected, 'source': 'demo', 'verification':'verified', 'limit':2})
                    assert report.status_code == 200, report.text
                    assert report.json()['total'] == 4 and report.json()['limited']
                    assert len(report.json()['items']) == 2
                    assert all('plate_evidence' not in row and 'crop_image' not in row for row in report.json()['items'])
                    assert (await client.get('/api/v1/reports/evidence?limit=2001')).status_code == 422
                    journey = await client.get('/api/v1/evidence/journey', params={'plate': expected, 'source': 'demo'})
                    body = journey.json()
                    assert len(body['sightings']) == 4 and body['sightings'][0]['latitude'] == 0
                    assert body['sightings'][1]['latitude'] is None
                    assert body['sightings'][1]['seconds_since_previous'] == 60
                    assert len(body['geojson']['geometry']['coordinates']) == 1
                    # Missing coordinates must break the line, never bridge an unknown location.
                    assert body['geojson']['geometry']['coordinates'][0] == [[77.2, 28.6], [77.21, 28.61]]
                    real = await client.get('/api/v1/evidence/journey', params={'plate': expected, 'source': 'real'})
                    assert len(real.json()['sightings']) == 1
                    assert (await client.get('/api/v1/evidence?start=2026-01-01T00:00:00')).status_code == 422
                    assert (await client.get('/api/v1/evidence', params={'plate': '%'})).status_code == 422
            await transaction.rollback()
        print('PASS: verified-only search, pagination, pending filter, source separation, zero/missing coordinates, time intervals and broken-line geometry; fixtures rolled back')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
