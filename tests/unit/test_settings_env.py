"""Environment values as people paste them into hosting dashboards (Render)."""
import pytest

from app.config import Settings

FRONTEND = 'https://traffic-monitor-frontend.vercel.app'


@pytest.mark.parametrize('raw', [
    f'["{FRONTEND}"]',
    FRONTEND,
    f'{FRONTEND}/',
    f' "{FRONTEND}" ',
])
def test_cors_origins_accept_json_or_plain_url(monkeypatch, raw):
    monkeypatch.setenv('CORS_ORIGINS', raw)
    assert Settings(_env_file=None).CORS_ORIGINS == [FRONTEND]


def test_cors_origins_comma_separated(monkeypatch):
    monkeypatch.setenv('CORS_ORIGINS', f'{FRONTEND}, http://localhost:5173')
    assert Settings(_env_file=None).CORS_ORIGINS == [FRONTEND, 'http://localhost:5173']


def test_list_defaults_unchanged(monkeypatch):
    monkeypatch.delenv('CORS_ORIGINS', raising=False)
    monkeypatch.delenv('STREAM_HOSTS', raising=False)
    settings = Settings(_env_file=None)
    assert settings.CORS_ORIGINS == ['http://localhost:5173', 'http://127.0.0.1:5173']
    assert settings.STREAM_HOSTS == []


def test_stream_hosts_json_and_plain(monkeypatch):
    monkeypatch.setenv('STREAM_HOSTS', '["cam1.local", "10.0.0.5"]')
    assert Settings(_env_file=None).STREAM_HOSTS == ['cam1.local', '10.0.0.5']
    monkeypatch.setenv('STREAM_HOSTS', 'cam1.local,10.0.0.5')
    assert Settings(_env_file=None).STREAM_HOSTS == ['cam1.local', '10.0.0.5']


@pytest.mark.parametrize('raw', [
    '{"admin":{"role":"admin"}}',
    'AUTH_ACCOUNTS_JSON={"admin":{"role":"admin"}}',
    '\'{"admin":{"role":"admin"}}\'',
])
def test_auth_accounts_json_accepts_pasted_forms(monkeypatch, raw):
    monkeypatch.setenv('AUTH_ACCOUNTS_JSON', raw)
    assert Settings(_env_file=None).AUTH_ACCOUNTS_JSON == '{"admin":{"role":"admin"}}'


@pytest.mark.parametrize('raw', ['{admin}', '["admin"]'])
def test_auth_accounts_json_invalid_fails_with_clear_message(monkeypatch, raw):
    monkeypatch.setenv('AUTH_ACCOUNTS_JSON', raw)
    with pytest.raises(ValueError, match='AUTH_ACCOUNTS_JSON'):
        Settings(_env_file=None)


def test_ml_enabled_defaults_to_installed_stack(monkeypatch):
    import app.config as config
    monkeypatch.delenv('ML_ENABLED', raising=False)
    monkeypatch.setattr(config, 'find_spec', lambda name: None)
    assert config.Settings(_env_file=None).ML_ENABLED is False
    monkeypatch.setattr(config, 'find_spec', lambda name: object())
    assert config.Settings(_env_file=None).ML_ENABLED is True
    monkeypatch.setenv('ML_ENABLED', 'false')
    assert config.Settings(_env_file=None).ML_ENABLED is False
