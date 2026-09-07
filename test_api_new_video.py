import requests
import time
import json

BASE_URL = "http://127.0.0.1:8000"
video_path = "data/WhatsApp Video 2026-09-06 at 2.49.57 PM.mp4"

print("==================================================================")
print("TESTING NEW VIDEO VIA API & TRAJECTORY GENERATION")
print("==================================================================")

# Step 1: Upload and process via API
print(f"\n[Step 1] Uploading '{video_path}' to CAM_01...")
with open(video_path, "rb") as f:
    files = {"file": ("video.mp4", f, "video/mp4")}
    res = requests.post(f"{BASE_URL}/api/v1/ml/process-video?camera_id=CAM_01", files=files)

job = res.json()
print("API Response:", job)
job_id = job.get("job_id")

for _ in range(60):
    status = requests.get(f"{BASE_URL}/api/v1/ml/jobs/{job_id}").json()
    if status.get("status") == "completed":
        print("[SUCCESS] Video Processed successfully!")
        result = status.get("result", {})
        print(f"Detected Plates: {result.get('detected_plates')}")
        print(f"Best Plate: {result.get('best_plate')}")
        break
    time.sleep(1)

# Step 2: Search for the detected plate (e.g. KA02MM9091)
target_plate = "KA02MM9091"
print(f"\n[Step 2] Searching DB for plate '{target_plate}'...")
search_res = requests.get(f"{BASE_URL}/api/v1/search/vehicles?plate={target_plate}").json()
print(f"Matches found: {len(search_res)}")

if search_res:
    v = search_res[0]
    vid = v["id"]
    print(f"Vehicle Found! ID: {vid} | Plate: {v.get('plate_number')} | Type: {v.get('vehicle_type')}")
    
    # Step 3: Fetch Trajectory
    print(f"\n[Step 3] Fetching Trajectory for Vehicle {vid}...")
    traj = requests.get(f"{BASE_URL}/api/v1/vehicles/{vid}/trajectory").json()
    print("\n--- TRAJECTORY RESULT ---")
    print(f"Plate: {traj.get('plate_number')}")
    print(f"Total Sightings: {traj.get('total_sightings')}")
    for pt in traj.get("trajectory", []):
        print(f"  Seq #{pt['sequence']} | Camera: {pt['camera_id']} | GPS: ({pt['latitude']}, {pt['longitude']}) | Time: {pt['timestamp']}")
    print("\n--- GeoJSON Linestring ---")
    print(json.dumps(traj.get("geojson"), indent=2))
