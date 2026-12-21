"""DATABASE_URL normalisation and connection options for hosted Postgres (Neon/Render)."""
import pytest

from app.config import Settings
from app.database.url import describe_database_url, normalize_database_url

NEON = 'ep-example-123456.ap-southeast-1.aws.neon.tech'


@pytest.mark.parametrize('raw, expected', [
    # Already in the documented form: unchanged.
    (f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=require',
     f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=require'),
    # Neon dashboard default.
    (f'postgresql://u:p@{NEON}/neondb?sslmode=require&channel_binding=require',
     f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=require'),
    # Heroku/Render style scheme.
    (f'postgres://u:p@{NEON}:5432/neondb?sslmode=require',
     f'postgresql+asyncpg://u:p@{NEON}:5432/neondb?ssl=require'),
    # Pasted with quotes, whitespace or the psql prefix.
    (f"  psql 'postgresql://u:p@{NEON}/neondb?sslmode=require'\n",
     f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=require'),
    (f'"postgresql+asyncpg://u:p@{NEON}/neondb?sslmode=verify-full"',
     f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=verify-full'),
    # Explicit ssl wins over sslmode; libpq connect_timeout maps to asyncpg timeout.
    (f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=require&sslmode=disable&connect_timeout=5',
     f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=require&timeout=5'),
    # Local development URL without parameters.
    ('postgresql+asyncpg://postgres:postgres@localhost:5432/anpr',
     'postgresql+asyncpg://postgres:postgres@localhost:5432/anpr'),
    # URL-encoded password characters survive.
    (f'postgresql://u:p%40ss%25w@{NEON}/neondb?sslmode=require',
     f'postgresql+asyncpg://u:p%40ss%25w@{NEON}/neondb?ssl=require'),
    # Other dialects are left alone.
    ('sqlite+aiosqlite:///test.db', 'sqlite+aiosqlite:///test.db'),
])
def test_normalize_database_url(raw, expected):
    assert normalize_database_url(raw) == expected


def test_settings_normalize_database_url_from_environment(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'postgres://u:p@{NEON}/neondb?sslmode=require&channel_binding=require')
    assert Settings().DATABASE_URL == f'postgresql+asyncpg://u:p@{NEON}/neondb?ssl=require'


def test_describe_database_url_hides_credentials():
    text = describe_database_url(f'postgresql+asyncpg://user:secret-pw@{NEON}/neondb?ssl=require')
    assert text == f'{NEON}:5432/neondb'
    assert 'secret' not in text and 'user' not in text


def test_connect_args_set_timeouts_and_pooler_statement_names():
    from app.database.database import connect_args
    direct = connect_args(f'postgresql+asyncpg://u:p@{NEON}/neondb')
    assert direct['timeout'] > 0 and direct['command_timeout'] > 0
    assert 'prepared_statement_name_func' not in direct
    pooled = connect_args('postgresql+asyncpg://u:p@ep-example-123456-pooler.aws.neon.tech/neondb')
    name = pooled['prepared_statement_name_func']
    assert name() != name()

