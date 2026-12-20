"""Check resources, sanitized audit and explicitly scoped cleanup of synthetic evidence."""
import asyncio
from datetime import datetime,timedelta,timezone
import json
import time
import uuid

from playwright.sync_api import sync_playwright,expect
import requests
from sqlalchemy import select,delete
from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession
from sqlalchemy.pool import NullPool

from app.config import settings
from app.database.models import Detection
from scripts.validation_auth import credentials


async def fixture(marker,remove=False):
    engine=create_async_engine(settings.DATABASE_URL,poolclass=NullPool)
    try:
        async with AsyncSession(engine) as db:
            if remove:
                await db.execute(delete(Detection).where(Detection.camera_id==marker))
            else:
                for suffix,status in [('', 'pending'),('_verified','verified')]:
                    db.add(Detection(id=marker+suffix,event_id=marker+suffix,camera_id=marker,
                        timestamp=datetime.now(timezone.utc)-timedelta(days=60),source='demo',review_status=status,review_version=0))
            await db.commit()
    finally:await engine.dispose()


def main():
    base='http://127.0.0.1:8000';client=requests.Session();client.headers['X-Requested-With']='anpr-ui'
    for _ in range(60):
        try:
            if client.get(base+'/ready',timeout=3).status_code==200:break
        except requests.RequestException:pass
        time.sleep(1)
    client.post(base+'/api/v1/auth/login',json=credentials(),timeout=20).raise_for_status()
    marker='ADMIN_BROWSER_'+uuid.uuid4().hex[:8]
    asyncio.run(fixture(marker))
    try:
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1440,'height':1100})
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto('http://127.0.0.1:5173/processing')
            account=credentials();page.get_by_label('Username',exact=True).fill(account['username'])
            page.get_by_label('Password',exact=True).fill(account['password'])
            page.get_by_role('button',name='Sign in',exact=True).click()
            page.get_by_text('API process memory',exact=True).wait_for()
            assert page.get_by_text('Host memory available',exact=True).is_visible()
            metrics=client.get(base+'/api/v1/system/metrics',timeout=10).json()
            assert metrics['process_rss_bytes']>0 and metrics['disk_free_bytes']>0
            page.goto('http://127.0.0.1:5173/retention')
            page.get_by_label('Retention camera',exact=True).fill(marker)
            page.get_by_role('button',name='Preview cleanup',exact=True).click()
            page.get_by_role('heading',name='Cleanup preview',exact=True).wait_for()
            expect(page.get_by_role('button',name='Permanently delete previewed evidence',exact=True)).to_be_disabled()
            page.get_by_label('Confirm evidence deletion',exact=True).check()
            with page.expect_response(lambda response:'/api/v1/retention/apply' in response.url) as applied:
                page.get_by_role('button',name='Permanently delete previewed evidence',exact=True).click()
            assert applied.value.status==200,applied.value.text()
            assert applied.value.json()['counts']['detections']==1
            result=client.get(base+'/api/v1/reports/evidence',params={'camera':marker},timeout=10).json()
            assert len(result['items'])==1 and result['items'][0]['review_status']=='verified'
            client.get(base+'/api/v1/evidence',params={'plate':'PRIVATE12345'},timeout=10).raise_for_status()
            audit=client.get(base+'/api/v1/audit?limit=100',timeout=10).json()
            assert 'PRIVATE12345' not in json.dumps(audit)
            assert marker not in json.dumps(audit)
            assert any(row['route']=='/api/v1/retention/apply' for row in audit['items'])
            page.goto('http://127.0.0.1:5173/audit')
            page.get_by_role('heading',name='Access audit',exact=True).wait_for()
            expect(page.locator('tbody tr').first).to_be_visible()
            assert not errors,errors
            browser.close()
        print('PASS: live resource metrics, preview/confirmation cleanup of one scoped synthetic row, verified-record preservation and sanitized audit UI; no JS errors')
    finally:
        asyncio.run(fixture(marker,remove=True));print('Remaining synthetic evidence removed')


if __name__=='__main__':main()
