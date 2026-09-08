import pytest
import os
from httpx import AsyncClient, ASGITransport
import asyncio
from dotenv import load_dotenv
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

from app.main import app
from app.config import settings

@pytest.mark.asyncio
async def test_demo_trajectory():
    # Force DATA_MODE to demo
    original_mode = settings.DATA_MODE
    settings.DATA_MODE = "demo"
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/api/v1/vehicles/veh_c1a60dad/trajectory")
        
        assert response.status_code == 200
        data = response.json()
        
        # 1. Total sightings must be exactly 5
        assert data["total_sightings"] == 5
        assert len(data["trajectory"]) == 5
        
        # 2. Camera order and coordinates
        expected_cams = ["DEMO_CAM_01", "DEMO_CAM_02", "DEMO_CAM_03", "DEMO_CAM_04", "DEMO_CAM_05"]
        expected_coords = [
            (28.7041, 77.1025),
            (28.6950, 77.1150),
            (28.6823, 77.1325),
            (28.6665, 77.1516),
            (28.6519, 77.1672)
        ]
        
        for i, pt in enumerate(data["trajectory"]):
            assert pt["sequence"] == i + 1
            assert pt["camera_id"] == expected_cams[i]
            assert abs(pt["latitude"] - expected_coords[i][0]) < 0.0001
            assert abs(pt["longitude"] - expected_coords[i][1]) < 0.0001
            
        # 3. GeoJSON validation [lng, lat]
        geojson = data["geojson"]
        assert geojson["type"] == "Feature"
        assert geojson["geometry"]["type"] == "LineString"
        coords = geojson["geometry"]["coordinates"]
        assert len(coords) == 5
        
        for i, c in enumerate(coords):
            assert abs(c[0] - expected_coords[i][1]) < 0.0001 # lng
            assert abs(c[1] - expected_coords[i][0]) < 0.0001 # lat
            
    # Restore
    settings.DATA_MODE = original_mode

@pytest.mark.asyncio
async def test_real_trajectory():
    # Force DATA_MODE to real
    original_mode = settings.DATA_MODE
    settings.DATA_MODE = "real"
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/api/v1/vehicles/veh_c1a60dad/trajectory")
        
        assert response.status_code == 200
        data = response.json()
        
        # In real data, there are 4 trajectory events, and none of them use DEMO_CAM
        assert data["total_sightings"] == 4
        assert len(data["trajectory"]) == 4
        for pt in data["trajectory"]:
            assert "DEMO" not in pt["camera_id"]
            
    # Restore
    settings.DATA_MODE = original_mode
