"""Validate real local calibration UI and simulated preview retry; remove the synthetic camera."""
import asyncio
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
from app.database.models import Camera
from scripts.validation_auth import credentials


async def fixture(marker, remove=False):
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            if remove:
                await db.execute(delete(Camera).where(Camera.id == marker))
            else:
                db.add(Camera(id=marker, camera_id=marker, name='Synthetic calibration camera',
                    latitude=28.6139, longitude=77.209, status='offline', source='demo',
                    stream_url='rtsp://example.invalid/validation-only'))
            await db.commit()
    finally:
        await engine.dispose()


def main():
    client = requests.Session(); client.headers['X-Requested-With'] = 'anpr-ui'
    base = 'http://127.0.0.1:8000'
    for _ in range(60):
        try:
            if client.get(base + '/ready', timeout=3).status_code == 200: break
        except requests.RequestException: pass
        time.sleep(1)
    client.post(base + '/api/v1/auth/login', json=credentials(), timeout=20).raise_for_status()
    marker = 'CALIBRATION_BROWSER_' + uuid.uuid4().hex[:8]
    output = Path('outputs/calibration'); output.mkdir(parents=True, exist_ok=True)
    image = np.full((450, 800, 3), 90, dtype=np.uint8)
    cv2.putText(image, 'SYNTHETIC CALIBRATION FRAME', (50, 230), cv2.FONT_HERSHEY_SIMPLEX, .9, (230,230,230), 2)
    frame_path = output / 'reference.png'; cv2.imwrite(str(frame_path), image)
    asyncio.run(fixture(marker))
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width':1440, 'height':1100})
            errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://127.0.0.1:5173/calibration?camera=' + marker)
            account = credentials()
            page.get_by_label('Username', exact=True).fill(account['username'])
            page.get_by_label('Password', exact=True).fill(account['password'])
            page.get_by_role('button', name='Sign in', exact=True).click()
            page.get_by_label('Reference frame', exact=True).set_input_files(str(frame_path.resolve()))
            canvas = page.get_by_label('Calibration drawing canvas', exact=True)
            canvas.wait_for()
            page.get_by_label('Shape name', exact=True).fill('Road area')
            box = canvas.bounding_box()
            for x,y in [(.1,.1),(.9,.1),(.9,.9),(.1,.9)]:
                canvas.click(position={'x':box['width']*x, 'y':box['height']*y})
            page.get_by_role('button', name='Add shape', exact=True).click()
            page.get_by_label('Shape type', exact=True).select_option('line')
            page.get_by_label('Shape name', exact=True).fill('Entry line')
            for x,y in [(.2,.5),(.8,.5)]:
                canvas.click(position={'x':box['width']*x, 'y':box['height']*y})
            page.get_by_role('button', name='Add shape', exact=True).click()
            page.get_by_label('Enable regions and counting lines', exact=True).check()
            page.get_by_role('button', name='Save calibration', exact=True).click()
            page.get_by_text('Saved calibration version 1. New uploads use this version; existing jobs keep their snapshot.', exact=True).wait_for()
            saved = client.get(base + f'/api/v1/cameras/{marker}/calibration', timeout=10).json()
            assert saved['calibration']['enabled'] and saved['calibration']['reference_width'] == 800
            assert len(saved['calibration']['regions']) == 1 and len(saved['calibration']['lines']) == 1
            page.reload()
            page.get_by_role('button', name='Remove Road area', exact=True).wait_for()
            expect(page.get_by_label('Enable regions and counting lines', exact=True)).to_be_checked()
            page.screenshot(path=str(output / 'saved-calibration.png'), full_page=True)
            # Only this synthetic image route is intercepted. No real stream is contacted.
            page.route('https://*.tile.openstreetmap.org/**', lambda route: route.abort())
            attempts = []
            def preview(route):
                attempts.append(route.request.url)
                if len(attempts) < 3:
                    route.fulfill(status=502, body='simulated stream failure')
                else:
                    _, jpeg = cv2.imencode('.jpg', image)
                    route.fulfill(status=200, content_type='image/jpeg', body=jpeg.tobytes())
            page.route(f'**/api/v1/cameras/{marker}/stream?*', preview)
            page.goto('http://127.0.0.1:5173/camera-map')
            page.get_by_text('Cameras currently loaded', exact=True).click()
            page.get_by_role('button', name=f'{marker} · offline', exact=True).last.click()
            page.get_by_role('button', name='Open live preview', exact=True).click()
            live = page.get_by_alt_text('Live camera Synthetic calibration camera', exact=True)
            expect(live).to_have_attribute('src', f'{base}/api/v1/cameras/{marker}/stream?attempt=2', timeout=20000)
            assert live.evaluate('(img) => img.complete && img.naturalWidth > 0')
            assert len(attempts) == 3
            page.get_by_role('button', name='Stop preview', exact=True).click()
            assert not errors, errors
            browser.close()
        print('PASS: drawing, enabled/versioned save, reload persistence and bounded preview retry; no JS errors. Preview was simulated, not a hardware test.')
    finally:
        asyncio.run(fixture(marker, remove=True))
        print('Synthetic calibration camera removed')


if __name__ == '__main__':
    main()
