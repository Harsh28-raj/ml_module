"""Browser smoke test against a running local frontend and backend."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', type=Path, required=True)
    parser.add_argument('--url', default='http://127.0.0.1:5173')
    args = parser.parse_args()
    if args.url not in ('http://127.0.0.1:5173', 'http://localhost:5173'):
        parser.error('This script is restricted to the local frontend')
    from scripts.validation_auth import credentials
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(args.url + '/video')
        user = credentials()
        page.get_by_label('Username', exact=True).fill(user['username'])
        page.get_by_label('Password', exact=True).fill(user['password'])
        page.get_by_role('button', name='Sign in', exact=True).click()
        page.locator('input[type=file]').set_input_files(str(args.video.resolve()))
        with page.expect_response(lambda r: '/ml/process-video?' in r.url, timeout=60000) as upload:
            page.get_by_role('button', name='Process Video', exact=True).click()
        response = upload.value
        assert response.ok, response.text()
        job_id = response.json()['job_id']
        page.get_by_text('Frames Processed', exact=True).wait_for(state='visible', timeout=600000)
        assert page.get_by_text('Frames Processed', exact=True).is_visible()
        page.goto(args.url + '/reports')
        page.get_by_role('button', name='Generate Report', exact=True).click()
        page.get_by_role('button', name='Generate Report', exact=True).wait_for(state='visible', timeout=60000)
        assert 'Failed to generate report' not in page.locator('body').inner_text()
        assert page.locator('tbody tr').count() > 0
        assert not errors, errors
        print(json.dumps({'browser_upload_job': job_id, 'report_rows': page.locator('tbody tr').count(),
                          'javascript_errors': errors, 'status': 'passed'}))
        browser.close()


if __name__ == '__main__':
    main()
