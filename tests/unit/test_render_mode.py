"""Settings used by the API-only (Render) deployment."""
import json
from app.config import settings
from app.core import auth


def test_accounts_and_secret_from_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, 'ACCOUNT_FILE', tmp_path / 'missing.json')
    monkeypatch.setattr(auth, 'SECRET_FILE', tmp_path / 'missing.key')
    salt = '11' * 16
    stored = {'ops': {'salt': salt, 'hash': auth.password_hash('long-password-1', salt),
                      'role': 'operator', 'version': 'v1'}}
    monkeypatch.setattr(settings, 'AUTH_ACCOUNTS_JSON', json.dumps(stored))
    monkeypatch.setattr(settings, 'SESSION_SECRET', 'fixed-secret')
    assert auth.accounts() == stored
    assert auth.secret() == b'fixed-secret'
    assert not (tmp_path / 'missing.key').exists()


def test_cross_site_cookie_is_secure(monkeypatch):
    from fastapi.testclient import TestClient
    from fastapi import FastAPI
    salt = '22' * 16
    monkeypatch.setattr(settings, 'AUTH_ACCOUNTS_JSON', json.dumps({'a': {
        'salt': salt, 'hash': auth.password_hash('long-password-2', salt), 'role': 'admin', 'version': 'v'}}))
    monkeypatch.setattr(settings, 'SESSION_SECRET', 'another-secret')
    monkeypatch.setattr(settings, 'COOKIE_SAMESITE', 'none')
    app = FastAPI()
    app.include_router(auth.router)
    response = TestClient(app).post('/api/v1/auth/login', json={'username': 'a', 'password': 'long-password-2'})
    cookie = response.headers['set-cookie'].lower()
    assert response.status_code == 200
    assert 'samesite=none' in cookie and 'secure' in cookie


def test_health_reports_whether_ml_is_enabled(monkeypatch):
    from app import main
    monkeypatch.setattr(settings, 'ML_ENABLED', False)
    assert main.health() == {'status': 'ok', 'ml_enabled': False}
    monkeypatch.setattr(settings, 'ML_ENABLED', True)
    assert main.health()['ml_enabled'] is True
