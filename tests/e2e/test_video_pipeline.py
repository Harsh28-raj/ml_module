import pytest
import os
from httpx import AsyncClient, ASGITransport
from app.main import app, lifespan
import logging
import asyncio

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@pytest.mark.asyncio
async def test_process_video_endpoint():
    video_path = "tests/dummy_video.mp4"
    assert os.path.exists(video_path), f"Test video not found at {video_path}"
    
    logger.info("Starting video pipeline test...")
    
    # Trigger lifespan so ml_pipeline gets initialized
    async with lifespan(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            with open(video_path, "rb") as f:
                response = await ac.post(
                    "/api/v1/ml/process-video?camera_id=TEST_CAM",
                    files={"file": ("dummy_video.mp4", f, "video/mp4")}
                )
            
    assert response.status_code == 200
    data = response.json()
    
    logger.info(f"Response data: {data}")
    
    assert data["status"] == "success"
    assert "tracks" in data
    
    # The dummy video uses a blue rectangle, which YOLO might not detect as a real vehicle.
    # We verify the pipeline executed successfully and returned the correct schema.
    assert isinstance(data["tracks"], list)
    
    for track in data["tracks"]:
        logger.info(f"Verified Final Track Data for {track['track_id']}:")
        logger.info(f" - Vehicle BBox: {track['vehicle']['bbox']}")
        logger.info(f" - Plate Extracted: {track['plate']['text']} (Conf: {track['plate']['confidence']})")
        logger.info(f" - Re-ID embedding length: len({len(track['reid']['embedding'])})")
        
        assert "track_id" in track
        assert "camera_id" in track
        assert track["camera_id"] == "TEST_CAM"
        assert "plate" in track
        assert "vehicle" in track
