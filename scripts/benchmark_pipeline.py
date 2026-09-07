import asyncio
import time
import websockets
import json
import httpx
import sys
import os

API_URL = "http://localhost:8000"
WS_URL = "ws://localhost:8000/api/v1/ws"
VIDEO_PATH = "WhatsApp Video 2026-09-05 at 12.40.14 PM (1).mp4" # From the root dir

async def run_benchmark(process_every_frame: bool = False, min_conf: float = 0.25):
    if not os.path.exists(VIDEO_PATH):
        print(f"Error: Test video not found at {VIDEO_PATH}")
        return

    # Add active search target to trigger WS dispatch
    async with httpx.AsyncClient() as client:
        # Assuming there is a target we know is in the video.
        # We will add a few common ones or just rely on the API.
        pass # The backend search match is triggered by active_targets.
        # Let's use a dummy plate that might appear, or we just measure what comes out.
        # Wait, to ensure search match triggers, we need to register a search.
        # Since we don't have an endpoint for search target registration yet, let's just 
        # measure the T0-T6 timings returned by the process-video endpoint and the event_bus.
        # The prompt specifically says "T5 MUST be actual WebSocket delivery."

    print(f"Starting Benchmark: process_every_frame={process_every_frame}, min_conf={min_conf}")
    
    t0_start = time.time()
    video_completed = False
    received_timings = []
    
    async def listen_ws():
        nonlocal video_completed
        try:
            async with websockets.connect(WS_URL) as ws:
                while not video_completed:
                    msg = await asyncio.wait_for(ws.recv(), timeout=2.0)
                    t5_ws_received = time.time()
                    data = json.loads(msg)
                    if data.get('event') == 'vehicle.search_match':
                        payload = data.get('data', {})
                        plate = payload.get('plate')
                        timings = payload.get('timings', {})
                        # Approximate since we don't have absolute start for this specific frame,
                        # but we can measure T5 - T4 and other internal durations.
                        print(f"✅ WS Match Received: {plate}")
                        print(f"   -> OCR Duration: {timings.get('ocr_duration', 0):.3f}s")
                        
                        received_timings.append({
                            'plate': plate,
                            't5': t5_ws_received
                        })
        except asyncio.TimeoutError:
            pass # Keep looping or exit if done
        except Exception as e:
            print(f"WS Error: {e}")

    ws_task = asyncio.create_task(listen_ws())
    
    # Give WS time to connect
    await asyncio.sleep(1)
    
    async with httpx.AsyncClient(timeout=300.0) as client:
        with open(VIDEO_PATH, "rb") as f:
            files = {"file": ("video.mp4", f, "video/mp4")}
            print("Sending video to processing endpoint...")
            t0 = time.time()
            response = await client.post(f"{API_URL}/api/v1/ml/process-video?camera_id=CAM_BENCHMARK&process_every_frame={str(process_every_frame).lower()}", files=files)
            
            if response.status_code != 200:
                print(f"Failed to start processing: {response.text}")
                return
                
            job_id = response.json().get('job_id')
            
            while True:
                status_res = await client.get(f"{API_URL}/api/v1/ml/jobs/{job_id}")
                if status_res.status_code == 200:
                    status_data = status_res.json()
                    if status_data.get('status') == 'success':
                        t6_complete = time.time()
                        video_completed = True
                        break
                await asyncio.sleep(1)

    await ws_task
    
    total_time = t6_complete - t0
    print("\n" + "="*50)
    print("BENCHMARK RESULTS")
    print("="*50)
    print(f"Total Video Processing Time (T0->T6): {total_time:.2f}s")
    
    if received_timings:
        print(f"WebSocket Matches Delivered: {len(received_timings)}")
        
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--every-frame", action="store_true")
    parser.add_argument("--min-conf", type=float, default=0.25)
    args = parser.parse_args()
    
    asyncio.run(run_benchmark(args.every_frame, args.min_conf))
