"""Peak hours are grouped by local clock hour, not UTC."""
import asyncio
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.config import Settings, settings
from app.services.analytics import analytics_engine


class _Session:
    def __init__(self, dialect):
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect))
        self.query = None

    async def execute(self, query):
        self.query = query
        return SimpleNamespace(all=lambda: [SimpleNamespace(hour=9, count=4), SimpleNamespace(hour=None, count=1)])


def test_peak_hours_use_analytics_timezone_on_postgres():
    session = _Session('postgresql')
    hours = asyncio.run(analytics_engine.get_peak_hours(session))
    sql = str(session.query.compile(dialect=postgresql.dialect(), compile_kwargs={'literal_binds': True}))
    assert f"timezone('{settings.ANALYTICS_TIMEZONE}'" in sql
    assert hours == [{'hour': 9, 'volume': 4}]


def test_peak_hours_fall_back_to_stored_time_elsewhere():
    session = _Session('sqlite')
    asyncio.run(analytics_engine.get_peak_hours(session))
    assert 'timezone(' not in str(session.query)


def test_unknown_analytics_timezone_rejected(monkeypatch):
    monkeypatch.setenv('ANALYTICS_TIMEZONE', 'Mars/Olympus')
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_default_analytics_timezone_is_india(monkeypatch):
    monkeypatch.delenv('ANALYTICS_TIMEZONE', raising=False)
    assert Settings(_env_file=None).ANALYTICS_TIMEZONE == 'Asia/Kolkata'
