import sys
import time
import requests
from app.config import settings

API_URL = "http://127.0.0.1:8001/api/v1/ml/process-video"
VIDEO_PATH = "WhatsApp Video 2026-09-05 at 12.40.14 PM (1).mp4"
CAMERA_ID = "test-camera-01"

def run_test():
    print(f"Waiting for {API_URL} to be ready...")
    for _ in range(30):
        try:
            requests.get("http://127.0.0.1:8001/health")
            break
        except requests.exceptions.ConnectionError:
            time.sleep(1)
            
    print(f"Submitting {VIDEO_PATH} to {API_URL}...")
    start_time = time.time()
    
    with open(VIDEO_PATH, "rb") as f:
        files = {"file": (VIDEO_PATH, f, "video/mp4")}
        params = {
            "camera_id": CAMERA_ID,
            "process_every_frame": str(settings.PROCESS_EVERY_FRAME).lower(),
            "max_frames": settings.MAX_FRAMES,
        }
        
        try:
            response = requests.post(API_URL, params=params, files=files)
            response.raise_for_status()
            
            end_time = time.time()
            data = response.json()
            
            print(f"\n[SUCCESS] Processing Complete in {end_time - start_time:.2f} seconds!")
            print(f"Status: {data.get('status')}")
            print(f"Tracks Processed: {data.get('tracks_processed')}")
            
            tracks = data.get('tracks', [])
            print(f"\n--- TRACK DETAILS ({len(tracks)} tracks) ---")
            for t in tracks:
                print(f"Track ID: {t.get('track_id')}")
                vehicle = t.get('vehicle', {})
                print(f"  Vehicle: {vehicle.get('type')} (Conf: {vehicle.get('confidence')}), BBox: {vehicle.get('bbox')}")
                
                plate = t.get('plate', {})
                print(f"  Plate: {plate.get('text')} (Conf: {plate.get('confidence')}), BBox: {plate.get('bbox')}")
                
                reid = t.get('reid', {})
                print(f"  ReID Model: {reid.get('model_version')}")
                print(f"  ReID Embedding Length: {len(reid.get('embedding', []))}")
                
            import json
            with open("real_video_results.json", "w") as out:
                json.dump(data, out, indent=2)
            print("\nSaved full JSON to real_video_results.json")
            
        except requests.exceptions.RequestException as e:
            print(f"[ERROR] API Request Failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                print(e.response.text)

if __name__ == "__main__":
    run_test()
