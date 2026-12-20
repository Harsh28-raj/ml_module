from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import Mock

from app.core import auth, audit
from app.api.v1.system import router


def test_access_audit_records_patterns_and_omits_sensitive_request_data(monkeypatch):
    recorder=Mock();monkeypatch.setattr(audit,'write_access',recorder)
    monkeypatch.setattr(auth,'current_user',lambda token:{'username':'test-admin','role':'admin'})
    app=FastAPI();app.add_middleware(auth.AccessMiddleware)
    @app.post('/api/v1/reviews/{detection_id}')
    def review(detection_id:str):return {'ok':True}
    response=TestClient(app).post('/api/v1/reviews/PRIVATE_ID?plate=PRIVATE_PLATE',
        headers={'X-Requested-With':'anpr-ui','Cookie':'anpr_session=PRIVATE_TOKEN'},json={'password':'PRIVATE_PASSWORD'})
    assert response.status_code==200
    assert recorder.call_args.args[2]=='/api/v1/reviews/{detection_id}'
    assert recorder.call_args.args[3]==200
    recorded=repr(recorder.call_args)
    for secret in ['PRIVATE_ID','PRIVATE_PLATE','PRIVATE_TOKEN','PRIVATE_PASSWORD']:assert secret not in recorded


def test_permission_denial_audit_does_not_record_raw_path(monkeypatch):
    recorder=Mock();monkeypatch.setattr(audit,'write_access',recorder)
    monkeypatch.setattr(auth,'current_user',lambda token:{'username':'viewer','role':'viewer'})
    app=FastAPI();app.add_middleware(auth.AccessMiddleware)
    response=TestClient(app).post('/api/v1/watchlist/PRIVATE_PLATE/remove',headers={'X-Requested-With':'anpr-ui'})
    assert response.status_code==403
    assert 'PRIVATE_PLATE' not in repr(recorder.call_args)


def test_audit_read_requires_administrator(monkeypatch):
    from app.api.v1 import system
    monkeypatch.setattr(system,'current_user',lambda token:{'username':'viewer','role':'viewer'})
    app=FastAPI();app.include_router(router)
    assert TestClient(app).get('/api/v1/audit').status_code==403
