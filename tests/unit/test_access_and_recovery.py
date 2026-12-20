import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.core import auth
from app.core.job_manager import JobManager


@pytest.fixture
def secured_app(monkeypatch):
    salt = '01' * 16
    users = {role: {'salt': salt, 'hash': auth.password_hash('testing-password', salt),
                    'role': role, 'version': 'v1'} for role in ('admin', 'operator', 'viewer')}
    monkeypatch.setattr(auth, 'accounts', lambda: users)
    monkeypatch.setattr(auth, 'secret', lambda: b'test-session-secret')
    monkeypatch.setattr(auth, '_attempts', {})
    app = FastAPI()
    app.include_router(auth.router)
    app.add_middleware(auth.AccessMiddleware)
    @app.get('/api/v1/cameras')
    @app.post('/api/v1/cameras')
    @app.post('/api/v1/ml/process-video')
    def endpoint():
        return {'ok': True}
    return app


@pytest.mark.parametrize('role,camera_status,upload_status', [('viewer',403,403),('operator',403,200),('admin',200,200)])
def test_permissions(secured_app, role, camera_status, upload_status):
    client = TestClient(secured_app)
    assert client.get('/api/v1/cameras').status_code == 401
    headers = {'X-Requested-With': 'anpr-ui'}
    login = client.post('/api/v1/auth/login', json={'username':role,'password':'testing-password'}, headers=headers)
    assert login.status_code == 200
    assert 'HttpOnly' in login.headers['set-cookie']
    assert client.get('/api/v1/cameras').status_code == 200
    assert client.post('/api/v1/cameras', headers=headers).status_code == camera_status
    assert client.post('/api/v1/ml/process-video', headers=headers).status_code == upload_status
    assert client.post('/api/v1/cameras').status_code == 403
    assert client.post('/api/v1/auth/logout', headers=headers).status_code == 200
    assert client.get('/api/v1/cameras').status_code == 401


def test_bad_password_and_cross_origin(secured_app):
    client = TestClient(secured_app)
    body = {'username':'admin','password':'incorrect'}
    assert client.post('/api/v1/auth/login', json=body, headers={'X-Requested-With':'anpr-ui'}).status_code == 401
    assert client.post('/api/v1/auth/login', json=body, headers={'X-Requested-With':'anpr-ui','Origin':'https://unexpected.invalid'}).status_code == 403


@pytest.mark.asyncio
async def test_interrupted_job_recovers_and_result_survives_restart(tmp_path):
    (tmp_path / 'job_test.json').write_text(json.dumps({
        'job': {'status':'processing','progress':0,'result':None,'error':None},
        'metadata': {'value':42}}))
    calls = []
    async def recover(job_id, metadata):
        calls.append(job_id)
        return metadata['value']
    manager = JobManager(max_workers=1, storage_dir=tmp_path)
    manager.recover = recover
    await manager.start()
    await manager.stop()
    assert manager.jobs['job_test']['result'] == 42
    restarted = JobManager(max_workers=1, storage_dir=tmp_path)
    restarted.recover = recover
    await restarted.start()
    await restarted.stop()
    assert restarted.jobs['job_test']['status'] == 'completed'
    assert calls == ['job_test']
