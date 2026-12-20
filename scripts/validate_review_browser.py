"""Validate the local review UI using one explicitly synthetic fixture, then remove it."""
import asyncio
import base64
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
import uuid

import cv2
import numpy as np
from playwright.sync_api import sync_playwright
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.config import settings
from app.database.models import Detection, PlateReview
from scripts.validation_auth import credentials


async def fixture(detection_id, remove=False):
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            if remove:
                await db.execute(delete(PlateReview).where(PlateReview.detection_id == detection_id))
                await db.execute(delete(Detection).where(Detection.id == detection_id))
            else:
                image = np.full((70, 280, 3), 245, dtype=np.uint8)
                cv2.putText(image, 'TEST 1234', (10, 47), cv2.FONT_HERSHEY_SIMPLEX,
                            1.2, (10, 10, 10), 2)
                _, jpeg = cv2.imencode('.jpg', image)
                db.add(Detection(id=detection_id, event_id=detection_id,
                    camera_id='SYNTHETIC_UI_TEST', timestamp=datetime.now(timezone.utc),
                    source='demo', vehicle_type='car', plate_text=None,
                    review_status='pending', review_version=0,
                    plate_evidence={'candidate_text': 'TEST1235',
                        'crop_image': 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode(),
                        'observations': [{'frame_number': 1, 'ocr_text': 'TEST1235', 'ocr_confidence': 0.7}]}))
            await db.commit()
    finally:
        await engine.dispose()


def main():
    detection_id = 'synthetic_ui_' + uuid.uuid4().hex
    asyncio.run(fixture(detection_id))
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://127.0.0.1:5173/ocr-review')
            user = credentials()
            page.get_by_label('Username', exact=True).fill(user['username'])
            page.get_by_label('Password', exact=True).fill(user['password'])
            page.get_by_role('button', name='Sign in', exact=True).click()
            card = page.locator('article').filter(has=page.get_by_role('heading', name='SYNTHETIC_UI_TEST'))
            card.get_by_alt_text('Source plate for SYNTHETIC_UI_TEST').wait_for()
            card.get_by_label(f'Verified plate {detection_id}', exact=True).fill('TEST1234')
            card.get_by_label(f'Review reason {detection_id}', exact=True).fill('Synthetic UI test: checked generated text')
            with page.expect_response(lambda response: response.request.method == 'POST'
                                      and f'/reviews/{detection_id}' in response.url) as save:
                card.get_by_role('button', name='Save verified plate', exact=True).click()
            assert save.value.status == 200, save.value.text()
            page.get_by_label('Review status', exact=True).select_option('verified')
            card.get_by_role('button', name='View audit history', exact=True).click()
            card.get_by_text('Synthetic UI test: checked generated text', exact=True).wait_for()
            assert card.get_by_text('TEST1234', exact=True).count() > 0
            export_path = Path('outputs/ocr_review/synthetic_export')
            subprocess.run([sys.executable, '-m', 'scripts.export_review_benchmark',
                            '--output', str(export_path)], check=True, timeout=60)
            manifest = json.loads((export_path / 'labels.json').read_text(encoding='utf-8'))
            exported = next(row for row in manifest['images'] if row['detection_id'] == detection_id)
            assert exported['plate'] == 'TEST1234'
            assert cv2.imread(str(export_path / exported['file'])) is not None
            # This generated test label must not remain in a benchmark collection.
            (export_path / exported['file']).unlink()
            manifest['images'] = [row for row in manifest['images'] if row['detection_id'] != detection_id]
            (export_path / 'labels.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            page.reload()
            page.get_by_label('Review status', exact=True).select_option('verified')
            card.get_by_text('TEST1234', exact=True).wait_for()
            card.get_by_label(f'Review reason {detection_id}', exact=True).fill('Synthetic test: reopen this item')
            card.get_by_role('button', name='Reopen', exact=True).click()
            page.get_by_label('Review status', exact=True).select_option('pending')
            card.get_by_role('button', name='View audit history', exact=True).click()
            card.get_by_text('Synthetic test: reopen this item', exact=True).wait_for()
            Path('outputs/ocr_review').mkdir(parents=True, exist_ok=True)
            page.screenshot(path='outputs/ocr_review/review_workflow.png', full_page=True)
            assert not errors, errors
            browser.close()
        print('PASS: real browser login, source crop, correction, audit, populated crop export, reload persistence and reopen; no JS errors')
    finally:
        asyncio.run(fixture(detection_id, remove=True))
        print('Synthetic fixture and its audit entries removed')


if __name__ == '__main__':
    main()
