import sys
import os
import asyncio
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

print("--- API VALIDATION ---")
demo_vehicle_id = "veh_demo_up16of8031"

print("\n1. GET /api/v1/vehicles")
resp1 = client.get("/api/v1/vehicles")
if resp1.status_code == 200:
    data = resp1.json()
    vehicles = data if isinstance(data, list) else data.get("vehicles", [])
    found = next((v for v in vehicles if v.get("id") == demo_vehicle_id), None)
    if found:
        print("PASS: demo vehicle found in list")
    else:
        print("FAIL: demo vehicle not found in list")
else:
    print(f"FAIL: status code {resp1.status_code}")

print(f"\n2. GET /api/v1/vehicles/{demo_vehicle_id}")
resp2 = client.get(f"/api/v1/vehicles/{demo_vehicle_id}")
if resp2.status_code == 200:
    v = resp2.json()
    print(f"PASS: Found vehicle {v.get('id')} with plate {v.get('plate_number')}")
else:
    print(f"FAIL: status code {resp2.status_code}")

print(f"\n3. GET /api/v1/vehicles/{demo_vehicle_id}/trajectory")
resp3 = client.get(f"/api/v1/vehicles/{demo_vehicle_id}/trajectory")
if resp3.status_code == 200:
    data = resp3.json()
    traj = data.get("trajectory", [])
    if len(traj) == 5:
        print("PASS: Trajectory count is 5")
        cams = [t.get("camera_id") for t in traj]
        print("Cameras:", cams)
    else:
        print(f"FAIL: Trajectory count is {len(traj)}")
        print(traj)
else:
    print(f"FAIL: status code {resp3.status_code}")
