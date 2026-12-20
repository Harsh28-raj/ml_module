import requests
import json
import time

BASE_URL = "http://127.0.0.1:8000"

print("==================================================================")
print("STARTING MULTI-CAMERA ANPR TRAJECTORY TRIAL")
print("==================================================================")

# Step 1: Process Video on CAM_01
print("\n[Step 1] Uploading Video to Camera 1 (CAM_01 - Connaught Place)...")
with open("WhatsApp Video 2026-09-05 at 12.40.14 PM (1).mp4", "rb") as f:
    files = {"file": ("video1.mp4", f, "video/mp4")}
    r1 = requests.post(f"{BASE_URL}/api/v1/ml/process-video?camera_id=CAM_01", files=files)
    
job1 = r1.json()
print("CAM_01 Job Response:", job1)
job_id1 = job1.get("job_id")

# Poll for completion
for _ in range(60):
    status_res = requests.get(f"{BASE_URL}/api/v1/ml/jobs/{job_id1}").json()
    if status_res.get("status") == "completed":
        print("[SUCCESS] CAM_01 Video Processed successfully!")
        break
    time.sleep(1)

# Step 2: Process Video on CAM_02
print("\n[Step 2] Uploading Video to Camera 2 (CAM_02 - India Gate)...")
with open("WhatsApp Video 2026-09-05 at 12.40.14 PM (2).mp4", "rb") as f:
    files = {"file": ("video2.mp4", f, "video/mp4")}
    r2 = requests.post(f"{BASE_URL}/api/v1/ml/process-video?camera_id=CAM_02", files=files)

job2 = r2.json()
print("CAM_02 Job Response:", job2)
job_id2 = job2.get("job_id")

# Poll for completion
for _ in range(60):
    status_res = requests.get(f"{BASE_URL}/api/v1/ml/jobs/{job_id2}").json()
    if status_res.get("status") == "completed":
        print("[SUCCESS] CAM_02 Video Processed successfully!")
        break
    time.sleep(1)

# Step 3: Search for the Vehicle Plate
target_plate = "DL3CAB1234"
print(f"\n[Step 3] Searching for Vehicle Plate '{target_plate}'...")
search_res = requests.get(f"{BASE_URL}/api/v1/search/vehicles?plate={target_plate}").json()
print(f"Found {len(search_res)} matching vehicle(s):")

if not search_res:
    print("[ERROR] No vehicle found in search.")
    exit(0)

vehicle = search_res[0]
vehicle_id = vehicle["id"]
print(f"Target Vehicle ID: {vehicle_id} | Plate: {vehicle.get('plate_number')} | Type: {vehicle.get('vehicle_type')}")

# Step 4: Fetch Full Trajectory
print(f"\n[Step 4] Fetching Trajectory for Vehicle {vehicle_id}...")
traj_res = requests.get(f"{BASE_URL}/api/v1/vehicles/{vehicle_id}/trajectory").json()

print("\n==================================================================")
print("MULTI-CAMERA VEHICLE TRAJECTORY RESULT")
print("==================================================================")
print(f"Plate Number:    {traj_res.get('plate_number')}")
print(f"Vehicle Type:    {traj_res.get('vehicle_type')}")
print(f"Total Sightings: {traj_res.get('total_sightings')}")
print("\n--- Route Waypoints (Chronological Order) ---")
for pt in traj_res.get("trajectory", []):
    print(f"  Seq #{pt['sequence']} | Camera: {pt['camera_id']:<8} | GPS: ({pt['latitude']:.4f}, {pt['longitude']:.4f}) | Time: {pt['timestamp']} | Dwell: {pt['dwell_time']}s")

print("\n--- Map GeoJSON Linestring ---")
print(json.dumps(traj_res.get("geojson"), indent=2))
print("==================================================================")

