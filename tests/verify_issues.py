import asyncio
import httpx
import os
import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_analytics_traffic():
    with TestClient(app) as client:
        response = client.get("/api/v1/analytics/traffic")
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.json()}")
        assert response.status_code == 200

def test_process_video():
    video_path = "WhatsApp Video 2026-09-05 at 12.40.14 PM (1).mp4"
    if not os.path.exists(video_path):
        video_path = "WhatsApp Video 2026-09-05 at 12.40.14 PM.mp4"
        
    with open(video_path, "rb") as f:
        files = {"file": ("test_video.mp4", f, "video/mp4")}
        with TestClient(app) as client:
            response = client.post("/api/v1/ml/process-video?camera_id=Test-Cam-01&process_every_frame=true", files=files)
            print(f"Status Code: {response.status_code}")
            print(f"Response: {response.json()}")
        
if __name__ == "__main__":
    test_analytics_traffic()
    test_process_video()
