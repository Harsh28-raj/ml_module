import os
from httpx import AsyncClient, ASGITransport
import asyncio
from dotenv import load_dotenv
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

from app.main import app
from app.config import settings

async def verify_demo():
    print("VERIFYING DEMO MODE")
    original_mode = settings.DATA_MODE
    settings.DATA_MODE = "demo"
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/api/v1/vehicles/veh_c1a60dad/trajectory")
        assert response.status_code == 200
        data = response.json()
        assert data["total_sightings"] == 5
        assert len(data["trajectory"]) == 5
        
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
            
        geojson = data["geojson"]
        assert geojson["type"] == "Feature"
        assert geojson["geometry"]["type"] == "LineString"
        coords = geojson["geometry"]["coordinates"]
        assert len(coords) == 5
        
        for i, c in enumerate(coords):
            assert abs(c[0] - expected_coords[i][1]) < 0.0001
            assert abs(c[1] - expected_coords[i][0]) < 0.0001
    settings.DATA_MODE = original_mode
    print("PASS DEMO MODE")

async def verify_real():
    print("VERIFYING REAL MODE")
    original_mode = settings.DATA_MODE
    settings.DATA_MODE = "real"
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/api/v1/vehicles/veh_c1a60dad/trajectory")
        assert response.status_code == 200
        data = response.json()
        assert data["total_sightings"] == 4
        assert len(data["trajectory"]) == 4
        for pt in data["trajectory"]:
            assert "DEMO" not in pt["camera_id"]
    settings.DATA_MODE = original_mode
    print("PASS REAL MODE")

async def verify_additional_demo():
    print("\nVERIFYING NEW DEMO VEHICLE (veh_dl01xy9999)")
    original_mode = settings.DATA_MODE
    settings.DATA_MODE = "demo"
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/api/v1/vehicles/veh_dl01xy9999/trajectory")
        assert response.status_code == 200
        data = response.json()
        print(f"Vehicle: {data['vehicle_id']} | Plate: {data['plate_number']}")
        print(f"Total Sightings: {data['total_sightings']}")
        print(f"GeoJSON coordinates: {data['geojson']['geometry']['coordinates']}")
        
    settings.DATA_MODE = original_mode
    print("PASS NEW DEMO VEHICLE\n")

async def main():
    try:
        await verify_demo()
        await verify_real()
        await verify_additional_demo()
        print("ALL VERIFICATIONS PASSED")
    except AssertionError as e:
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
