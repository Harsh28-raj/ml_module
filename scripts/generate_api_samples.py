import json
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from fastapi.testclient import TestClient
from app.main import app

def generate_samples():
    print("Generating API samples using TestClient...")
    client = TestClient(app)
    
    samples = {}
    
    # 1. Cameras API
    res = client.get("/api/v1/cameras")
    if res.status_code == 200:
        data = res.json()
        samples["GET /api/v1/cameras"] = data[:2] if data else []
    else:
        print(f"Failed to fetch cameras: {res.status_code} {res.text}")
        
    # 2. Vehicles API
    res = client.get("/api/v1/vehicles")
    if res.status_code == 200:
        data = res.json()
        samples["GET /api/v1/vehicles"] = data[:2] if data else []
        
        # Get a specific vehicle for trajectory
        if data:
            vehicle_id = data[0]["id"]
            
            # Trajectory
            res_traj = client.get(f"/api/v1/vehicles/{vehicle_id}/trajectory")
            if res_traj.status_code == 200:
                samples["GET /api/v1/vehicles/{vehicle_id}/trajectory"] = res_traj.json()
                
            # History
            res_hist = client.get(f"/api/v1/vehicles/{vehicle_id}/history")
            if res_hist.status_code == 200:
                samples["GET /api/v1/vehicles/{vehicle_id}/history"] = res_hist.json()
                
    # 3. Analytics API
    res = client.get("/api/v1/analytics/traffic")
    if res.status_code == 200:
        samples["GET /api/v1/analytics/traffic"] = res.json()
        
    res = client.get("/api/v1/analytics/cameras")
    if res.status_code == 200:
        samples["GET /api/v1/analytics/cameras"] = res.json()
        
    # 4. Alerts API
    res = client.get("/api/v1/alerts")
    if res.status_code == 200:
        data = res.json()
        samples["GET /api/v1/alerts"] = data[:2] if data else []
        
    output_file = "frontend_api_samples.json"
    with open(output_file, "w") as f:
        json.dump(samples, f, indent=2)
        
    print(f"Successfully generated samples in {output_file}")

if __name__ == "__main__":
    generate_samples()
