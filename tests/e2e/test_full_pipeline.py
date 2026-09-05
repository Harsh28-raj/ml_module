import pytest
import cv2
import numpy as np
from fastapi.testclient import TestClient

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from app.main import app

client = TestClient(app)

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

# To test the ML pipeline properly we would ideally wait for models to load.
# In FastAPI test client, the lifespan events are executed, so models should load.
def test_process_frame_endpoint():
    # Create a dummy image
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    _, img_encoded = cv2.imencode('.jpg', img)
    
    response = client.post(
        "/api/v1/ml/process-frame?camera_id=CAM_01",
        files={"file": ("test.jpg", img_encoded.tobytes(), "image/jpeg")}
    )
    
    # We expect 200 OK or 503 if models missing
    if response.status_code == 503:
        pytest.skip("BLOCKED — dependency unavailable (Models not loaded)")
    assert response.status_code == 200
    data = response.json()
    assert data["camera_id"] == "CAM_01"
    assert "tracks" in data
    # Because it's a black image, there should be 0 detections
    assert len(data["tracks"]) == 0
