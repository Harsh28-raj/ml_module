"""Run against an isolated local server/database; creates camera and detection data."""
import argparse
import json
import time
from pathlib import Path

import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8000')
    parser.add_argument('--video', type=Path, required=True)
    parser.add_argument('--frames', type=int, default=90)
    parser.add_argument('--source', choices=['demo', 'real'], default='demo')
    args = parser.parse_args()
    if args.url not in ('http://127.0.0.1:8000', 'http://localhost:8000'):
        parser.error('This script is restricted to the isolated local server')
    from scripts.validation_auth import credentials
    client = requests.Session()
    client.headers['X-Requested-With'] = 'anpr-ui'
    client.post(args.url + '/api/v1/auth/login', json=credentials(), timeout=30).raise_for_status()

    def get(path):
        response = client.get(args.url + path, timeout=30)
        response.raise_for_status()
        return response.json()

    assert get('/ready')['status'] == 'ready'
    camera_id = f'VALIDATION_{int(time.time())}'
    response = client.post(args.url + '/api/v1/cameras', json={
        'camera_id': camera_id, 'name': 'Isolated validation camera',
        'latitude': 28.6, 'longitude': 77.2}, timeout=30)
    response.raise_for_status()
    with args.video.open('rb') as video:
        response = client.post(args.url + '/api/v1/ml/process-video',
                                 params={'camera_id': camera_id, 'max_frames': args.frames,
                                         'process_every_frame': 'true', 'source': args.source},
                                 files={'file': (args.video.name, video, 'video/mp4')}, timeout=60)
    response.raise_for_status()
    job_id = response.json()['job_id']
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        job = get('/api/v1/ml/jobs/' + job_id)
        if job['status'] in ('completed', 'failed'):
            break
        time.sleep(2)
    assert job['status'] == 'completed', job
    assert job['result']['frames_processed'] > 0, job
    assert job['result']['tracks'], 'No tracks: choose footage with visible vehicles'
    vehicles = get('/api/v1/vehicles?limit=1000')
    persisted = []
    for vehicle in vehicles:
        detections = get(f"/api/v1/vehicles/{vehicle['id']}/detections")
        matches = [d for d in detections if d['camera_id'] == camera_id]
        if matches:
            persisted.extend(matches)
            trajectory = get(f"/api/v1/vehicles/{vehicle['id']}/trajectory")
            assert any(p['camera_id'] == camera_id for p in trajectory['trajectory'])
            assert isinstance(get(f"/api/v1/vehicles/{vehicle['id']}/history"), list)
    assert len(persisted) == len(job['result']['tracks']), 'Processed tracks were not all persisted'
    get('/api/v1/analytics/traffic')
    get('/api/v1/analytics/cameras')
    get('/api/v1/alerts')
    report = {'job_id': job_id, 'camera_id': camera_id,
              'frames': job['result']['frames_processed'], 'persisted_detections': len(persisted),
              'plates': [d['plate_text'] for d in persisted], 'status': 'passed'}
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
