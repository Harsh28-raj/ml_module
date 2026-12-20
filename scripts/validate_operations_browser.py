"""Real local browser/API checks for map, evidence and cooperative job cancellation.

Temporary synthetic cameras/detections are removed. A cancelled demo job remains
in job history as an actual processing audit entry. No external camera is opened.
"""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
import uuid

import cv2
import numpy as np
from playwright.sync_api import sync_playwright, expect
import requests
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.config import settings
from app.database.models import Camera, Detection
from scripts.validation_auth import credentials


async def fixtures(prefix, remove=False):
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            ids = [prefix + str(i) for i in range(2)]
            if remove:
                await db.execute(delete(Detection).where(Detection.id.in_(ids)))
                await db.execute(delete(Camera).where(Camera.id.in_(ids)))
            else:
                image = np.full((60, 250, 3), 245, dtype=np.uint8)
                cv2.putText(image, 'TEST1234', (10, 43), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 2)
                _, jpeg = cv2.imencode('.jpg', image)
                now = datetime.now(timezone.utc)
                for index, key in enumerate(ids):
                    db.add(Camera(id=key, camera_id=key, name='Synthetic browser camera',
                                  latitude=28.6139 + index * .001, longitude=77.209 + index * .001,
                                  source='demo', status='online'))
                    db.add(Detection(id=key, event_id=key, camera_id=key,
                        timestamp=now + timedelta(seconds=index * 60), source='demo', vehicle_type='car',
                        verified_plate='TEST1234', review_status='verified', review_version=1,
                        plate_evidence={'crop_image': 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode()}))
            await db.commit()
    finally:
        await engine.dispose()


def main():
    client = requests.Session()
    client.headers['X-Requested-With'] = 'anpr-ui'
    base = 'http://127.0.0.1:8000'
    for attempt in range(60):
        try:
            if client.get(base + '/ready', timeout=3).status_code == 200:
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    client.post(base + '/api/v1/auth/login', json=credentials(), timeout=20).raise_for_status()
    prefix = 'BROWSER_CHECK_' + uuid.uuid4().hex[:8] + '_'
    asyncio.run(fixtures(prefix))
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 1440, 'height': 1000}, accept_downloads=True)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            # Tile availability must not determine whether local marker workflows pass.
            page.route('https://*.tile.openstreetmap.org/**', lambda route: route.abort())
            page.goto('http://127.0.0.1:5173/camera-map')
            account = credentials()
            page.get_by_label('Username', exact=True).fill(account['username'])
            page.get_by_label('Password', exact=True).fill(account['password'])
            page.get_by_role('button', name='Sign in', exact=True).click()
            page.get_by_text('Cameras currently loaded', exact=True).click()
            page.get_by_role('button', name=f'{prefix}0 · online', exact=True).last.click()
            page.get_by_role('heading', name=prefix + '0', exact=True).wait_for()
            assert page.locator('.leaflet-interactive').count() > 0
            page.get_by_label('Area name', exact=True).fill('Synthetic test area')
            page.get_by_role('button', name='Save current area', exact=True).click()
            page.reload()
            page.get_by_role('button', name='Synthetic test area', exact=True).wait_for()
            page.get_by_role('button', name='Synthetic test area', exact=True).click()
            with page.expect_download() as download:
                page.get_by_role('button', name='Export visible cameras', exact=True).click()
            geojson = json.loads(Path(download.value.path()).read_text())
            assert any(row['properties']['camera_id'] == prefix + '0' for row in geojson['features'])
            assert all('stream_url' not in row['properties'] for row in geojson['features'])
            page.get_by_role('button', name='Remove Synthetic test area', exact=True).click()
            page.goto('http://127.0.0.1:5173/evidence?plate=TEST1234&camera=' + prefix + '0')
            page.get_by_role('button', name='Verified sightings for TEST1234', exact=True).wait_for()
            page.get_by_role('button', name='Verified sightings for TEST1234', exact=True).click()
            page.get_by_role('heading', name='Verified sightings: TEST1234 · demo', exact=True).wait_for()
            assert page.locator('.evidence-journey li').count() >= 2
            page.goto('http://127.0.0.1:5173/processing')
            page.get_by_role('heading', name='Processing dashboard', exact=True).wait_for()
            with Path('../frontend/src/assets/demo/cam 2.mp4').open('rb') as video:
                response = client.post(base + '/api/v1/ml/process-video',
                    params={'camera_id': 'CANCEL_VALIDATION_' + prefix, 'source': 'demo', 'max_frames': 0},
                    files={'file': ('cancellation_demo.mp4', video, 'video/mp4')}, timeout=60)
            response.raise_for_status()
            job_id = response.json()['job_id']
            page.get_by_role('button', name='Refresh jobs', exact=True).click()
            row = page.locator('tr').filter(has=page.get_by_text(job_id, exact=True))
            row.get_by_role('button', name='Cancel job', exact=True).click()
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                state = client.get(base + '/api/v1/ml/jobs/' + job_id, timeout=10).json()
                if state['status'] in ('cancelled', 'completed', 'failed'):
                    break
                time.sleep(1)
            assert state['status'] == 'cancelled', state
            page.get_by_role('button', name='Refresh jobs', exact=True).click()
            expect(row.locator('td').nth(1)).to_contain_text('cancelled')
            failed_upload = client.post(base + '/api/v1/ml/process-video',
                params={'camera_id': 'RETRY_VALIDATION_' + prefix, 'source': 'demo'},
                files={'file': ('invalid_demo.mp4', b'synthetic invalid video fixture', 'video/mp4')}, timeout=30)
            failed_upload.raise_for_status()
            failed_id = failed_upload.json()['job_id']
            for attempt in range(60):
                state = client.get(base + '/api/v1/ml/jobs/' + failed_id, timeout=10).json()
                if state['status'] == 'failed':
                    break
                time.sleep(1)
            assert state['status'] == 'failed'
            page.get_by_role('button', name='Refresh jobs', exact=True).click()
            failed_row = page.locator('tr').filter(has=page.get_by_text(failed_id, exact=True))
            failed_row.get_by_role('button', name='Retry job', exact=True).click()
            for attempt in range(60):
                state = client.get(base + '/api/v1/ml/jobs/' + failed_id, timeout=10).json()
                if state['status'] == 'failed' and state['attempt'] == 2:
                    break
                time.sleep(1)
            assert state['status'] == 'failed' and state['attempt'] == 2
            page.get_by_role('button', name='Refresh jobs', exact=True).click()
            failed_row.get_by_role('button', name='Delete retained input', exact=True).click()
            expect(failed_row.get_by_role('button', name='Retry job', exact=True)).to_have_count(0)
            assert not errors, errors
            output = Path('outputs/operations'); output.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output / 'processing.png'), full_page=True)
            browser.close()
        print(json.dumps({'map': 'passed', 'saved_area': 'passed', 'geojson': 'passed',
                          'verified_search_and_journey': 'passed', 'cancellation': job_id, 'retry_and_discard': failed_id,
                          'javascript_errors': errors}))
    finally:
        asyncio.run(fixtures(prefix, remove=True))
        print('Synthetic cameras and evidence removed')


if __name__ == '__main__':
    main()
