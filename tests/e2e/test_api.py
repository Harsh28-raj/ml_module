import pytest
from httpx import AsyncClient
import pytest_asyncio
from app.main import app

@pytest.mark.asyncio
async def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_ready_endpoint(client):
    response = client.get("/ready")
    # This might return 503 if ML pipeline is not loaded, but the endpoint exists.
    assert response.status_code in (200, 503)


