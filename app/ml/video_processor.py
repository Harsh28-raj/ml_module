import cv2
import asyncio
import uuid
import time
from datetime import datetime, timezone
from typing import Dict, Any, List

from app.config import settings
from app.core.event_bus import event_bus

class VideoProcessor:
    def __init__(
        self,
        ml_pipeline,
        process_fps: int = None,
        process_every_frame: bool = None,
        max_frames: int = None,
        source: str = "real",
    ):
        self.pipeline = ml_pipeline
        self.source = source
        # `is not None` rather than `or`: 0 is a meaningful value for these and
        # would otherwise silently fall back to the setting.
        self.process_fps = (
            process_fps if process_fps is not None else settings.VIDEO_PROCESS_FPS
        )
        self.process_every_frame = (
            process_every_frame if process_every_frame is not None else settings.PROCESS_EVERY_FRAME
        )
        self.max_frames = max_frames if max_frames is not None else settings.MAX_FRAMES
        
        self.plate_detection_attempts = 0
        self.plate_observations = 0
        self.ocr_attempts = 0
        self.ocr_successes = 0
        
        # Timing Accumulators
        self.time_video_open = 0.0
        self.time_frame_read = 0.0
        self.time_vehicle_detect = 0.0
        self.time_plate_detect = 0.0
        self.time_ocr = 0.0
        self.time_db_event = 0.0
        
        # TrackProcessingState
        self.track_states: Dict[str, Dict[str, Any]] = {}

    def _get_track_state(self, track_id: str) -> Dict[str, Any]:
        if track_id not in self.track_states:
            self.track_states[track_id] = {
                'last_plate_check': -100.0,
                'ocr_attempts': 0,
                'highest_emitted_confidence': 0.0,
                'last_emitted_time': -100.0,
                'reliable_reached': False
            }
        return self.track_states[track_id]

    async def process_video(self, video_path: str, camera_id: str, job_id: str = None) -> Dict[str, Any]:
        t0 = time.time()
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Could not open video: {video_path}")
        self.time_video_open += time.time() - t0

        source_fps = cap.get(cv2.CAP_PROP_FPS)
        if source_fps <= 0:
            source_fps = 30.0
            
        frames_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.process_every_frame:
            frame_skip = 1
        else:
            frame_skip = max(1, int(source_fps / self.process_fps))
        
        # Phase 2: Decoupled Ingestion Queue
        frame_queue = asyncio.Queue(maxsize=10) # Bounded queue for backpressure
        self.early_terminate_flag = False
        
        async def frame_producer():
            f_idx = 0
            while not self.early_terminate_flag:
                t_start_read = time.time()
                
                # Use executor to avoid blocking the event loop with OpenCV
                from app.core.job_manager import job_manager
                ret, frame = await job_manager.run_in_executor(cap.read)
                self.time_frame_read += time.time() - t_start_read
                
                if not ret:
                    break
                    
                f_idx += 1
                
                if f_idx % frame_skip != 0:
                    continue
                    
                # Put to queue, applies backpressure if consumer is slow
                await frame_queue.put({
                    'frame': frame,
                    'frame_idx': f_idx,
                    'current_video_time': f_idx / source_fps
                })
            
            # EOF marker
            await frame_queue.put(None)
            
        producer_task = asyncio.create_task(frame_producer())
        
        frames_processed = 0
        finalized_events = []
        pending_ocr_tasks = set()
        
        start_time = time.time()
        
        while True:
            if self.early_terminate_flag:
                break
                
            queue_item = await frame_queue.get()
            if queue_item is None:
                frame_queue.task_done()
                break
                
            frame = queue_item['frame']
            frame_idx = queue_item['frame_idx']
            current_video_time = queue_item['current_video_time']

            if self.max_frames > 0 and frames_processed >= self.max_frames:
                self.early_terminate_flag = True
                break
                
            frames_processed += 1
                
            # Phase 1: Detect and Track
            # Run in executor to prevent blocking the asyncio event loop
            t_start_detect = time.time()
            from app.core.job_manager import job_manager
            tracked_vehicles, lost_tracks = await job_manager.run_in_executor(
                self.pipeline.detect_and_track_with_lost, camera_id, frame
            )
            self.time_vehicle_detect += time.time() - t_start_detect
            
            frame_plate_attempts = 0
            for tv in tracked_vehicles:
                vx1, vy1, vx2, vy2 = tv['box']
                h, w = frame.shape[:2]
                vx1, vy1 = max(0, vx1), max(0, vy1)
                vx2, vy2 = min(w, vx2), min(h, vy2)
                
                # Skip tiny far-away background cars where plate is impossible to read
                if (vx2 - vx1) < 60 or (vy2 - vy1) < 60:
                    continue

                vehicle_crop = frame[vy1:vy2, vx1:vx2]
                track_id = f"{camera_id}_track_{tv['track_id']}" # Camera isolation
                
                # Update best vehicle crop for Re-ID
                self.pipeline.track_observation_buffer.update_vehicle_frame(
                    track_id=track_id,
                    candidate_frame=vehicle_crop,
                    detection=tv
                )
                
                state = self._get_track_state(track_id)
                
                # Throttle plate detection and early termination (at most once every 1s per vehicle)
                time_since_check = current_video_time - state['last_plate_check']
                should_check_plate = (time_since_check >= settings.PLATE_CHECK_INTERVAL_SECONDS and not state['reliable_reached'])
                
                if should_check_plate:
                    # Bounded OCR (max 2 attempts per vehicle track)
                    if state['ocr_attempts'] < settings.MAX_OCR_ATTEMPTS_PER_TRACK:
                        frame_plate_attempts += 1
                        self.plate_detection_attempts += 1
                        state['last_plate_check'] = current_video_time

                        
                        debug_info = {
                            "frame_number": frame_idx,
                            "track_id": track_id,
                            "vehicle_bbox": tv['box']
                        }
                        
                        # Phase 6: Bounded OCR - Decoupled as an Async Task
                        async def run_ocr_task(v_crop, x1, y1, d_info, t_id, f_idx, s, c_time):
                            from app.core.job_manager import job_manager
                            o = await job_manager.run_in_executor(
                                self.pipeline.extract_plate_observation, v_crop, x1, y1, d_info
                            )
                            if o:
                                self.time_plate_detect += o.get("timing", {}).get("plate_duration", 0.0)
                                self.time_ocr += o.get("timing", {}).get("ocr_duration", 0.0)
                                
                                self.plate_observations += 1
                                attempts_made = o.get('ocr_attempts', 1)
                                self.ocr_attempts += attempts_made
                                s['ocr_attempts'] += attempts_made
                                
                                if o.get('ocr_text'):
                                    self.ocr_successes += 1
                                    
                                o['track_id'] = t_id
                                o['frame_number'] = f_idx
                                o['timestamp'] = datetime.now(timezone.utc).isoformat()
                                
                                t_start_db = time.time()
                                self.pipeline.track_observation_buffer.add_plate_observation(t_id, o)
                                
                                # Phase 8: Evaluate Temporal OCR consensus
                                plate_info = self.pipeline.track_observation_buffer.aggregate_plate_observations(t_id)
                                conf = plate_info.get('confidence') or 0.0
                                if conf >= settings.RELIABLE_PLATE_CONF:
                                    s['reliable_reached'] = True
                                    
                                self.time_db_event += time.time() - t_start_db
                                
                                # Phase 11/12: Trigger active search provisional match check
                                best_track_data = self.pipeline.track_observation_buffer.get_best(t_id)
                                best_crop = best_track_data['best_frame'] if best_track_data else v_crop
                                
                                matched = await self._evaluate_active_search(
                                    camera_id, 
                                    t_id, 
                                    plate_info, 
                                    c_time, 
                                    best_crop,
                                    o.get("timing", {})
                                )
                                
                                if matched:
                                    print(f"🎯 Target matched! Early terminating video processing.")
                                    self.early_terminate_flag = True
                        
                        task = asyncio.create_task(run_ocr_task(vehicle_crop, vx1, vy1, debug_info, track_id, frame_idx, state, current_video_time))
                        pending_ocr_tasks.add(task)
                        task.add_done_callback(pending_ocr_tasks.discard)
                            
            # Handle lost tracks
            t_start_db = time.time()
            tasks = []
            for lt in lost_tracks:
                track_id = f"{camera_id}_track_{lt['track_id']}"
                tasks.append(self._finalize_track(camera_id, track_id))
            if tasks:
                events = await asyncio.gather(*tasks)
                finalized_events.extend([e for e in events if e])
            self.time_db_event += time.time() - t_start_db
                    
            # Publish video progress
            if job_id and frames_processed % 10 == 0:
                await event_bus.publish("video.progress", {
                    "job_id": job_id,
                    "status": "processing",
                    "frames_total": frames_total,
                    "frames_sampled": frames_processed,
                    "plates_recognized": self.ocr_successes,
                    "progress": frames_processed / (frames_total / frame_skip) if frames_total > 0 and frame_skip > 0 else 0
                })
                
            frame_queue.task_done()

        # Wait for producer to finish (it should be done if we received None or early termination)
        if self.early_terminate_flag:
            producer_task.cancel()
            try:
                await producer_task
            except asyncio.CancelledError:
                pass
        else:
            await producer_task

        # Wait for all pending OCR tasks to complete before finalizing tracks
        if pending_ocr_tasks:
            await asyncio.gather(*pending_ocr_tasks)

        # Finalize any remaining tracks when video ends
        t_start_db = time.time()
        remaining_tracks = list(self.pipeline.track_observation_buffer.tracks.keys())
        tasks = []
        for track_id in remaining_tracks:
            if track_id.startswith(f"{camera_id}_"):
                tasks.append(self._finalize_track(camera_id, track_id))
        if tasks:
            events = await asyncio.gather(*tasks)
            finalized_events.extend([e for e in events if e])
        self.time_db_event += time.time() - t_start_db

        cap.release()
        
        # Sort tracks so that vehicles with detected plates appear at the TOP
        finalized_events.sort(
            key=lambda e: (
                1 if e.get("plate", {}).get("text") else 0,
                e.get("plate", {}).get("confidence") or 0.0
            ),
            reverse=True
        )
        
        detected_plates = [
            e.get("plate", {}).get("text")
            for e in finalized_events
            if e.get("plate", {}).get("text")
        ]

        return {
            "status": "success",
            "camera_id": camera_id,
            "job_id": job_id,
            "detected_plates": detected_plates,
            "best_plate": detected_plates[0] if detected_plates else None,
            "frames_total": frames_total,
            "frames_processed": frames_processed,
            "plate_detection_attempts": self.plate_detection_attempts,
            "plate_observations": self.plate_observations,
            "ocr_attempts": self.ocr_attempts,
            "ocr_successes": self.ocr_successes,
            "tracks_processed": len(finalized_events),
            "tracks": finalized_events,
            "total_processing_ms": (time.time() - start_time) * 1000,
            "timings": {
                "T1_video_open": self.time_video_open,
                "T2_frame_read": self.time_frame_read,
                "T3_vehicle_detect": self.time_vehicle_detect,
                "T4_plate_detect": self.time_plate_detect,
                "T5_ocr": self.time_ocr,
                "T6_db_event": self.time_db_event,
                "total_wall_clock": time.time() - start_time
            }
        }

        
    async def _evaluate_active_search(self, camera_id: str, track_id: str, plate_info: Dict[str, Any], current_video_time: float, vehicle_crop: Any, timings: Dict[str, float] = {}):
        from app.services.search import search_manager
        from app.services.camera_metadata import get_camera_coordinates
        import base64
        
        plate_text = plate_info.get('text')
        confidence = plate_info.get('confidence') or 0.0
        
        if not plate_text or confidence < 0.6:  # Minimum threshold for provisional check
            return
            
        if not search_manager.is_target(plate_text):
            return
            
        state = self._get_track_state(track_id)
        
        # Determine if we should emit provisional or update
        event_type = None
        
        if state['highest_emitted_confidence'] == 0.0:
            # First time matching this track
            event_type = "vehicle.search_match"
        else:
            # Check cooldown and confidence improvement
            time_since_emit = current_video_time - state['last_emitted_time']
            if time_since_emit >= settings.SEARCH_MATCH_COOLDOWN_SECONDS and confidence > state['highest_emitted_confidence'] + 0.02:
                event_type = "vehicle.search_match_update"
                
        if event_type:
            state['highest_emitted_confidence'] = confidence
            state['last_emitted_time'] = current_video_time
            
            # Encode image
            b64_img = None
            if vehicle_crop is not None:
                success, buffer = cv2.imencode('.jpg', vehicle_crop)
                if success:
                    b64_img = base64.b64encode(buffer).decode('utf-8')
                    
            camera_coords = get_camera_coordinates(camera_id)
            
            payload = {
                "type": event_type,
                "plate": plate_text,
                "camera_id": camera_id,
                "camera_coords": camera_coords,
                "track_id": track_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "ocr_confidence": confidence,
                "image_data": f"data:image/jpeg;base64,{b64_img}" if b64_img else None,
                "timings": timings
            }
            
            await event_bus.publish(event_type, payload)
            
            if event_type == "vehicle.search_match":
                return True
                
        return False
            
    async def _finalize_track(self, camera_id: str, track_id: str) -> Dict[str, Any]:
        """Runs the ReID on the best frame, aggregates temporal plates, and emits vehicle.finalized event."""
        
        plate_info = self.pipeline.track_observation_buffer.aggregate_plate_observations(track_id)
            
        best_data = self.pipeline.track_observation_buffer.finalize(track_id)
        if not best_data or best_data['best_frame'] is None:
            return None
            
        crop = best_data['best_frame']
        tv = best_data['best_detection']
        
        # Extract Re-ID Identity from the single best vehicle crop
        extracted_id = self.pipeline.extract_identity(
            vehicle_crop=crop, 
            class_name=tv.get('class_name', 'car'), 
            confidence=tv.get('confidence', 0.9)
        )
        
        if not plate_info or not plate_info.get("text"):
            # Fallback for old mode: extract plate from best crop once if none found
            self.plate_detection_attempts += 1
            vx1, vy1, vx2, vy2 = tv['box']
            obs = self.pipeline.extract_plate_observation(crop, vx1, vy1)
            if obs:
                self.plate_observations += 1
                plate_info = {
                    "text": obs['ocr_text'],
                    "confidence": obs['ocr_confidence'],
                    "bbox": obs['bbox'],
                    "observations": [obs]
                }
            else:
                plate_info = {"text": None, "confidence": None, "bbox": None, "observations": []}
                
        vx1, vy1, vx2, vy2 = tv['box']

        event_id = f"evt_{uuid.uuid4().hex}"
        timestamp = datetime.now(timezone.utc).isoformat()
        
        payload = {
            "event_id": event_id,
            "schema_version": "1.0",
            "type": "vehicle.finalized", # strict event schema
            "track_id": track_id,
            "camera_id": camera_id,
            "timestamp": timestamp,
            "vehicle": {**extracted_id['vehicle'], "bbox": [vx1, vy1, vx2, vy2], "color": None, "make": None, "model": None},
            "plate": plate_info,
            "reid": extracted_id['reid'],
            "source": self.source
        }
        
        # Publish to the unified backend systems
        await event_bus.publish("vehicle.observation", payload)
        
        return payload
