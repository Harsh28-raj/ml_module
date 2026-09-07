import os
import sys
import asyncio
import glob
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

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
    processor = VideoProcessor(pipeline, source="real")

    # Global Accumulators
    stats = {
        "frames": 0,
        "tracks": 0,
        "plate_attempts": 0,
        "plate_obs": 0,
        "ocr_attempts": 0,
        "ocr_successes": 0
    }

    semaphore = asyncio.Semaphore(2) # Bounded concurrency

    async def process_video_task(i, vid_path):
        camera_id = f"CAM_{i+1:02d}"
        
        async with semaphore:
            print(f"\n[START] Processing {camera_id}: {vid_path}")
            
            async with async_session_maker() as session:
                await upsert_camera(session, camera_id, f"Real Camera {i+1}")

            result = await processor.process_video(vid_path, camera_id)
            
            frames = result.get('frames_processed', 0)
            tracks = result.get('tracks_processed', 0)
            plate_attempts = result.get('plate_detection_attempts', 0)
            plate_obs = result.get('plate_observations', 0)
            ocr_attempts = result.get('ocr_attempts', 0)
            ocr_succ = result.get('ocr_successes', 0)
            
            stats["frames"] += frames
            stats["tracks"] += tracks
            stats["plate_attempts"] += plate_attempts
            stats["plate_obs"] += plate_obs
            stats["ocr_attempts"] += ocr_attempts
            stats["ocr_successes"] += ocr_succ
            
            print(f"\n[DONE] {camera_id} Diagnostics:")
            print(f"  Frames processed: {frames}")
            print(f"  Tracks generated (Active/Finalized): {tracks}")
            print(f"  Plate crop attempts: {plate_attempts}")
            print(f"  Valid plate observations (Raw): {plate_obs}")
            print(f"  OCR attempts: {ocr_attempts}")
            print(f"  OCR successes (Accepted): {ocr_succ}")
            print(f"  Rejection Rate: {((plate_attempts - ocr_succ)/max(1, plate_attempts))*100:.1f}%")

    # 3. Process Concurrently
    tasks = [process_video_task(i, path) for i, path in enumerate(real_videos)]
    await asyncio.gather(*tasks)

    print("\n" + "=" * 40)
    print("TOTAL INGESTION DIAGNOSTICS")
    print(f"Videos processed: {len(real_videos)}")
    print(f"Total frames: {stats['frames']}")
    print(f"Total unique tracks: {stats['tracks']}")
    print(f"Total plate detection attempts: {stats['plate_attempts']}")
    print(f"Total plate observations: {stats['plate_obs']}")
    print(f"Total OCR attempts: {stats['ocr_attempts']}")
    print(f"Total OCR successes: {stats['ocr_successes']}")
    print("=" * 40)

if __name__ == "__main__":
    asyncio.run(main())
