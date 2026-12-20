import os
import json
import time
from app.ml.pipeline import MLPipeline

CAMERA_VIDEOS = [
    ("CAM_01", "data/WhatsApp Video 2026-09-05 at 12.40.14 PM (1).mp4", "Connaught Place"),
    ("CAM_02", "data/WhatsApp Video 2026-09-05 at 12.40.14 PM.mp4", "India Gate"),
    ("CAM_03", "data/WhatsApp Video 2026-09-05 at 12.40.15 PM (1).mp4", "AIIMS Ring Road"),
    ("CAM_04", "data/WhatsApp Video 2026-09-05 at 12.40.15 PM.mp4", "DND Toll Plaza"),
    ("CAM_05", "data/WhatsApp Video 2026-09-06 at 2.49.57 PM.mp4", "Cyber Hub Junction")
]

def main():
    print("==================================================================")
    print("CITY-WIDE MULTI-CAMERA ANPR PROCESSING (5 CAMERAS)")
    print("==================================================================")

    pipeline = MLPipeline({"device": "cpu"})
    all_camera_results = []
    global_detected_plates = {}

    t_total_start = time.time()

    for cam_id, video_path, cam_name in CAMERA_VIDEOS:
        if not os.path.exists(video_path):
            print(f"[SKIP] Video not found: {video_path}")
            continue

        print(f"\n>>> Processing Camera: {cam_id} ({cam_name})")
        print(f"    File: {video_path}")
        
        t0 = time.time()
        res = pipeline.process_video(video_path, camera_id=cam_id)
        elapsed = time.time() - t0

        plates = res.get("detected_plates", [])
        best_plate = res.get("best_plate")
        tracks_count = res.get("tracks_processed", 0)

        print(f"    Processed in: {elapsed:.2f}s | Total Frames: {res.get('frames_total')} | Sampled: {res.get('frames_processed')}")
        print(f"    Tracks Finalized: {tracks_count} | Detected Plates: {plates}")

        for t in res.get("tracks", []):
            p_text = t.get("plate", {}).get("text")
            p_conf = t.get("plate", {}).get("confidence")
            v_type = t.get("vehicle", {}).get("type")
            if p_text:
                if p_text not in global_detected_plates:
                    global_detected_plates[p_text] = []
                global_detected_plates[p_text].append({
                    "camera_id": cam_id,
                    "camera_name": cam_name,
                    "confidence": p_conf,
                    "vehicle_type": v_type
                })

        all_camera_results.append({
            "camera_id": cam_id,
            "camera_name": cam_name,
            "video_path": video_path,
            "result": res
        })

    print("\n==================================================================")
    print("MULTI-CAMERA TRAJECTORY CORRELATION SUMMARY")
    print("==================================================================")
    print(f"Total Cameras Processed: {len(all_camera_results)}")
    print(f"Unique Number Plates Discovered: {len(global_detected_plates)}")
    
    for plate, sightings in global_detected_plates.items():
        print(f"\nPlate: {plate} ({len(sightings)} camera sightings)")
        for s in sightings:
            print(f"  -> {s['camera_id']} ({s['camera_name']}) | Vehicle: {s['vehicle_type']} | OCR Conf: {s['confidence']:.2f}")

    total_wall = time.time() - t_total_start
    print(f"\nAll 5 cameras processed in total: {total_wall:.2f} seconds!")
    print("==================================================================")

if __name__ == "__main__":
    main()
