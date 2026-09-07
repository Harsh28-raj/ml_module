import os
import asyncio
import glob
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

# Must import main to register event_bus subscribers!
import app.main

from app.database.database import async_session_maker
from app.database.models import Camera
from app.config import settings
from app.ml.pipeline import MLPipeline
from app.ml.video_processor import VideoProcessor
from app.services.camera_metadata import get_camera_coordinates

async def upsert_camera(session: AsyncSession, camera_id: str, name: str):
    coords = get_camera_coordinates(camera_id)
    lat = coords.get('lat', 0.0)
    lng = coords.get('lng', 0.0)
    
    result = await session.execute(select(Camera).where(Camera.camera_id == camera_id))
    cam = result.scalar_one_or_none()
    
    if not cam:
        cam = Camera(
            id=f"cam_{camera_id}",
            camera_id=camera_id,
            name=name,
            latitude=lat,
            longitude=lng,
            location="Real Video Upload",
            status="online",
            source="real"
        )
        session.add(cam)
    else:
        cam.latitude = lat
        cam.longitude = lng
        cam.source = "real"
        
    await session.commit()

async def main():
    print("=" * 40)
    print("REAL VIDEO INGESTION")
    print("=" * 40)

    # 1. Discover videos
    # We will look in data/ and the root directory
    video_files = []
    video_files.extend(glob.glob("data/*.mp4"))
    video_files.extend(glob.glob("data/*.avi"))
    video_files.extend(glob.glob("data/*.mov"))
    video_files.extend(glob.glob("data/*.mkv"))
    video_files.extend(glob.glob("*.mp4"))
    video_files.extend(glob.glob("*.avi"))
    
    # Filter out dummy/test videos
    real_videos = [v for v in video_files if "dummy" not in v.lower() and "tests" not in v.lower()]
    real_videos = list(set(real_videos)) # deduplicate
    
    print(f"Videos found: {len(real_videos)}")
    
    if not real_videos:
        print("No real videos found. Exiting.")
        return

    # 2. Initialize ML Pipeline
    print("Loading ML Pipeline...")
    config = {
        "device": settings.DEVICE,
        "yolo_model_path": settings.YOLO_MODEL_PATH,
        "ocr_enabled": settings.OCR_ENABLED,
        "tracking_enabled": settings.TRACKING_ENABLED,
        "reid_enabled": settings.REID_ENABLED,
    }
    pipeline = MLPipeline(config)
    processor = VideoProcessor(pipeline)

    total_frames = 0
    total_plate_attempts = 0
    total_plate_obs = 0
    total_tracks = 0

    # Process each video sequentially
    for i, vid_path in enumerate(real_videos):
        camera_id = f"CAM_{i+1:02d}"
        print(f"\nProcessing {camera_id}: {vid_path}")
        
        # 3. Upsert Camera
        async with async_session_maker() as session:
            await upsert_camera(session, camera_id, f"Real Camera {i+1}")

        # 4. Process Video
        result = await processor.process_video(vid_path, camera_id)
        
        frames = result.get('frames_processed', 0)
        tracks = result.get('tracks_processed', 0)
        plate_attempts = result.get('plate_detection_attempts', 0)
        ocr_succ = result.get('ocr_successes', 0)
        
        total_frames += frames
        total_tracks += tracks
        total_plate_attempts += plate_attempts
        total_plate_obs += ocr_succ
        
        print(f"  frames: {frames}")
        print(f"  tracks: {tracks}")
        print(f"  plate attempts: {plate_attempts}")
        print(f"  recognized plates: {ocr_succ}")

    print("\n" + "=" * 40)
    print("TOTAL")
    print(f"videos: {len(real_videos)}")
    print(f"frames processed: {total_frames}")
    print(f"unique tracks: {total_tracks}")
    print(f"plate attempts: {total_plate_attempts}")
    print(f"OCR successes: {total_plate_obs}")
    print("=" * 40)

if __name__ == "__main__":
    asyncio.run(main())
