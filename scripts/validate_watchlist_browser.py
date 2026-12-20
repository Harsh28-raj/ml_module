"""Real local watchlist -> reviewed OCR -> acknowledged/resolved alert -> CSV report check.

Unique synthetic test records and audit entries are removed afterward.
"""
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import time
import uuid

from playwright.sync_api import sync_playwright, expect
import requests
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.config import settings
from app.database.models import Detection, PlateReview, Alert, AlertAction, BlacklistedVehicle, WatchlistAudit
from scripts.validation_auth import credentials


async def fixture(marker, plate, remove=False):
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            if remove:
                alert_ids = select(Alert.id).where(Alert.camera_id == marker)
                await db.execute(delete(AlertAction).where(AlertAction.alert_id.in_(alert_ids)))
                await db.execute(delete(Alert).where(Alert.camera_id == marker))
                await db.execute(delete(PlateReview).where(PlateReview.detection_id == marker))
                await db.execute(delete(Detection).where(Detection.id == marker))
                await db.execute(delete(BlacklistedVehicle).where(BlacklistedVehicle.plate_number == plate))
                await db.execute(delete(WatchlistAudit).where(WatchlistAudit.plate_number == plate))
            else:
                db.add(Detection(id=marker, event_id=marker, camera_id=marker, timestamp=datetime.now(timezone.utc),
                                 source='demo', review_status='pending', review_version=0, vehicle_type='car'))
            await db.commit()
    finally:
        await engine.dispose()


def main():
    base = 'http://127.0.0.1:8000'
    client = requests.Session(); client.headers['X-Requested-With']='anpr-ui'
    for _ in range(60):
        try:
            if client.get(base+'/ready',timeout=3).status_code == 200: break
        except requests.RequestException: pass
        time.sleep(1)
    client.post(base+'/api/v1/auth/login',json=credentials(),timeout=20).raise_for_status()
    marker = 'WATCHLIST_BROWSER_'+uuid.uuid4().hex[:8]
    plate = 'TEST'+uuid.uuid4().hex[:8].upper()
    asyncio.run(fixture(marker,plate))
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width':1440,'height':1100},accept_downloads=True)
            errors=[]; page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto('http://127.0.0.1:5173/watchlist')
            account=credentials()
            page.get_by_label('Username',exact=True).fill(account['username'])
            page.get_by_label('Password',exact=True).fill(account['password'])
            page.get_by_role('button',name='Sign in',exact=True).click()
            page.get_by_label('Watchlist plate',exact=True).fill(plate)
            page.get_by_label('Watchlist reason',exact=True).fill('Synthetic browser validation only')
            page.get_by_role('button',name='Add or update entry',exact=True).click()
            page.get_by_role('button',name='History '+plate,exact=True).click()
            page.get_by_role('heading',name='Watchlist history: '+plate,exact=True).wait_for()
            page.goto('http://127.0.0.1:5173/ocr-review?camera='+marker)
            page.get_by_label('Verified plate '+marker,exact=True).fill(plate)
            page.get_by_label('Review reason '+marker,exact=True).fill('Synthetic browser evidence verification')
            with page.expect_response(lambda response: response.request.method=='POST' and f'/reviews/{marker}' in response.url) as saved:
                page.get_by_role('button',name='Save verified plate',exact=True).click()
            assert saved.value.status==200,saved.value.text()
            alerts=client.get(base+'/api/v1/alerts?limit=500',timeout=10).json()
            alert=next(row for row in alerts if row['camera_id']==marker)
            assert alert['metadata_json']['verification']=='human'
            page.goto('http://127.0.0.1:5173/alerts')
            page.get_by_role('button',name='View alert '+alert['id'],exact=True).click()
            drawer=page.get_by_role('complementary',name='Alert details',exact=True)
            drawer.get_by_role('button',name='Acknowledge alert',exact=True).click()
            drawer.get_by_text('Acknowledged by',exact=False).wait_for()
            drawer.get_by_role('button',name='Resolve',exact=True).click()
            drawer.get_by_role('button',name='View alert history',exact=True).click()
            expect(drawer.locator('ol li')).to_have_count(2)
            page.goto('http://127.0.0.1:5173/reports')
            page.get_by_label('Report Camera ID',exact=True).fill(marker)
            page.get_by_label('Report verification',exact=True).select_option('verified')
            page.get_by_role('button',name='Generate Report',exact=True).click()
            expect(page.locator('tbody tr')).to_have_count(1)
            with page.expect_download() as downloaded:
                page.get_by_role('button',name='Export CSV',exact=True).click()
            csv=Path(downloaded.value.path()).read_text(encoding='utf-8-sig')
            assert '"verified_plate"' in csv and plate in csv and '"demo"' in csv
            page.goto('http://127.0.0.1:5173/watchlist')
            page.get_by_label('Removal reason',exact=True).fill('Remove synthetic browser fixture')
            page.get_by_role('button',name='Remove '+plate,exact=True).click()
            expect(page.get_by_role('button',name='Remove '+plate,exact=True)).to_have_count(0)
            assert not errors,errors
            browser.close()
        print('PASS: watchlist add/history, review-triggered alert, acknowledgment/resolution/history, verified report CSV and removal; no JS errors')
    finally:
        asyncio.run(fixture(marker,plate,remove=True))
        print('Synthetic watchlist, review, detection and alert records removed')


if __name__=='__main__':main()
