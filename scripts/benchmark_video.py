import asyncio
import sys
import time
from typing import Dict, Any

sys.path.append(".")
from app.config import settings
from app.ml.pipeline import MLPipeline
from app.ml.video_processor import VideoProcessor
from app.services.search import search_manager
from app.core.event_bus import event_bus

class BenchmarkObserver:
    def __init__(self, target_plate: str):
        self.target_plate = target_plate
        self.t0 = time.time()
        self.t1 = None 
        self.t2 = None 
        self.t3 = None
        self.t4 = None
        self.t5 = None
        
        event_bus.subscribe("vehicle.search_match", self.on_search_match)
        event_bus.subscribe("vehicle.search_match_update", self.on_search_match)
        event_bus.subscribe("benchmark.timings", self.on_timing_received)

    async def on_search_match(self, data):
        if data.get('plate') == self.target_plate:
            now = time.time()
            if self.t3 is None:
                self.t3 = now
                print(f"\n[BENCHMARK] ⚡ IMMEDIATE MATCH (T3) at {now - self.t0:.2f}s! Confidence: {data.get('confidence')}")

    async def on_timing_received(self, data):
        if data.get('plate') == self.target_plate:
            if self.t4 is None:
                self.t4 = data.get("t4_ws_dispatch")
                timings = data.get("timings", {})
                self.t1 = timings.get("t1_plate_detected")
                self.t2 = timings.get("t2_ocr_completed")
                print(f"[BENCHMARK] WS Broadcast confirmed (T4) at {self.t4 - self.t0:.2f}s")

async def run_benchmark(video_path: str, target_plate: str):
    print(f"=== Starting Benchmark ===")
    print(f"Video: {video_path}")
    print(f"Target Plate: {target_plate}")
    print(f"VIDEO_PROCESS_FPS: {settings.VIDEO_PROCESS_FPS}")
    print(f"PLATE_CHECK_INTERVAL: {settings.PLATE_CHECK_INTERVAL_SECONDS}s")
    
    # We must load the app to wire up the WS events correctly
    import app.main
    
    # 1. Add Search Target
    search_manager.add_target(target_plate)
    
    # 2. Setup ML
    config = {
        "device": settings.DEVICE,
        "yolo_model_path": settings.YOLO_MODEL_PATH,
        "ocr_enabled": settings.OCR_ENABLED,
        "tracking_enabled": settings.TRACKING_ENABLED,
        "reid_enabled": settings.REID_ENABLED,
    }
    pipeline = MLPipeline(config)
    processor = VideoProcessor(pipeline)
    observer = BenchmarkObserver(target_plate)
    
    print("\nProcessing started...")
    observer.t0 = time.time()
    
    # 3. Process
    result = await processor.process_video(video_path, "CAM_BENCHMARK")
    
    observer.t5 = time.time()
    
    print("\n=== Benchmark Results ===")
    print(f"Frames Total: {result['frames_total']}")
    print(f"Frames Processed: {result['frames_processed']}")
    print(f"Plate Detection Attempts: {result['plate_detection_attempts']}")
    print(f"OCR Attempts: {result['ocr_attempts']}")
    print(f"OCR Successes: {result['ocr_successes']}")
    print(f"Tracks Finalized: {result['tracks_processed']}")
    
    print("\n--- Latency Timings ---")
    print(f"T0 (Video processing started): 0.0s")
    if observer.t4:
        t1_val = observer.t1 - observer.t0 if observer.t1 else 0
        t2_val = observer.t2 - observer.t0 if observer.t2 else 0
        t3_val = observer.t3 - observer.t0
        t4_val = observer.t4 - observer.t0
        print(f"T1 (Plate Candidate Detected): {t1_val:.2f}s")
        print(f"T2 (OCR Completed): {t2_val:.2f}s")
        print(f"T3 (Search Match Emitted): {t3_val:.2f}s")
        print(f"T4 (WebSocket Delivered): {t4_val:.2f}s")
        print(f"\nInternal Micro-Latencies:")
        print(f"  OCR processing: {(observer.t2 - observer.t1)*1000:.2f} ms")
        print(f"  EventBus dispatch: {(observer.t3 - observer.t2)*1000:.2f} ms")
        print(f"  WebSocket send overhead: {(observer.t4 - observer.t3)*1000:.2f} ms")
    else:
        print("T3/T4: NEVER MATCHED")
        
    t5_val = observer.t5 - observer.t0
    print(f"T5 (Video Complete): {t5_val:.2f}s")
    
    if observer.t4:
        if observer.t4 < observer.t5:
            print(f"✅ PASS: Real-time event dispatched {t5_val - t4_val:.2f}s BEFORE video completion.")
        else:
            print("❌ FAIL: Match occurred after video completion.")
            
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("Usage: python scripts/benchmark_video.py <path_to_video> <target_plate>")
        sys.exit(1)
        
    asyncio.run(run_benchmark(sys.argv[1], sys.argv[2]))
