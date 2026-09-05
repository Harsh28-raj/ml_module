import pytest
from fastapi.testclient import TestClient
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database.database import get_db, Base
from app.config import settings

# For testing, we ideally use a test database.
# Because pgvector is required, we need a real Postgres instance.
TEST_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/anpr_test"

# We won't strictly enforce failure here if DB is down, we will allow tests to skip themselves
@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"

@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client

@pytest.fixture
def mock_vehicle_data():
    return {
        "camera_id": "CAM_01",
        "plate": {"text": "UP32AB1234", "confidence": 0.95},
        "vehicle": {"type": "car", "confidence": 0.88},
        "reid_embedding": [0.1] * 2048
    }
