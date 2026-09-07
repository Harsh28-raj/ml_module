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
    ):
        self.pipeline = ml_pipeline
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
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Could not open video: {video_path}")

        source_fps = cap.get(cv2.CAP_PROP_FPS)
        if source_fps <= 0:
            source_fps = 30.0
            
        frames_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.process_every_frame:
            frame_skip = 1
        else:
            frame_skip = max(1, int(source_fps / self.process_fps))
        
        frame_idx = 0
        frames_processed = 0
        finalized_events = []
        
        start_time = time.time()
        
        while True:
            ret, frame = cap.read()
            if not ret:
                break
                
            frame_idx += 1
            current_video_time = frame_idx / source_fps
                
            if frame_idx % frame_skip != 0:
                continue

            if self.max_frames > 0 and frames_processed >= self.max_frames:
                break
                
            frames_processed += 1
                
            # Yield control to event loop so WebSocket and other routes aren't blocked
            await asyncio.sleep(0.001)
                
            # Phase 1: Detect and Track
            # Run in executor to prevent blocking the asyncio event loop
            from app.core.job_manager import job_manager
            tracked_vehicles, lost_tracks = await job_manager.run_in_executor(
                self.pipeline.detect_and_track_with_lost, camera_id, frame
            )
            
            frame_plate_attempts = 0
            for tv in tracked_vehicles:
                vx1, vy1, vx2, vy2 = tv['box']
                h, w = frame.shape[:2]
                vx1, vy1 = max(0, vx1), max(0, vy1)
                vx2, vy2 = min(w, vx2), min(h, vy2)
                
                if vx2 - vx1 < 10 or vy2 - vy1 < 10:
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
                
                # Phase 4 & 7: Throttle plate detection and early termination
                time_since_check = current_video_time - state['last_plate_check']
                should_check_plate = self.process_every_frame or (time_since_check >= settings.PLATE_CHECK_INTERVAL_SECONDS and not state['reliable_reached'])
                
                if should_check_plate:
                    # Phase 6: Bounded OCR
                    if self.process_every_frame or state['ocr_attempts'] < settings.MAX_OCR_ATTEMPTS_PER_TRACK:
                        frame_plate_attempts += 1
                        self.plate_detection_attempts += 1
                        state['last_plate_check'] = current_video_time
                        
                        debug_info = {
                            "frame_number": frame_idx,
                            "track_id": track_id,
                            "vehicle_bbox": tv['box']
                        }
                        
                        from app.core.job_manager import job_manager
                        obs = await job_manager.run_in_executor(
                            self.pipeline.extract_plate_observation, vehicle_crop, vx1, vy1, debug_info
                        )
                        if obs:
                            self.plate_observations += 1
                            attempts_made = obs.get('ocr_attempts', 1)
                            self.ocr_attempts += attempts_made
                            state['ocr_attempts'] += attempts_made
                            
                            if obs.get('ocr_text'):
                                self.ocr_successes += 1
                                
                            obs['track_id'] = track_id
                            obs['frame_number'] = frame_idx
                            obs['timestamp'] = datetime.now(timezone.utc).isoformat()
                            self.pipeline.track_observation_buffer.add_plate_observation(track_id, obs)
                            
                            # Phase 8: Evaluate Temporal OCR consensus
                            plate_info = self.pipeline.track_observation_buffer.aggregate_plate_observations(track_id)
                            conf = plate_info.get('confidence') or 0.0
                            if conf >= settings.RELIABLE_PLATE_CONF:
                                state['reliable_reached'] = True
                            
                            # Phase 11/12: Trigger active search provisional match check (to be implemented)
                            best_track_data = self.pipeline.track_observation_buffer.get_best(track_id)
                            best_crop = best_track_data['best_frame'] if best_track_data else vehicle_crop
                            
                            matched = await self._evaluate_active_search(
                                camera_id, 
                                track_id, 
                                plate_info, 
                                current_video_time, 
                                best_crop,
                                obs.get("timing", {})
                            )
                            
                            if matched:
                                print(f"🎯 Target matched! Early terminating video processing.")
                                cap.release()
                                return {
                                    "status": "success",
                                    "camera_id": camera_id,
                                    "job_id": job_id,
                                    "frames_total": frames_total,
                                    "frames_processed": frames_processed,
                                    "plate_detection_attempts": self.plate_detection_attempts,
                                    "plate_observations": self.plate_observations,
                                    "ocr_attempts": self.ocr_attempts,
                                    "ocr_successes": self.ocr_successes,
                                    "tracks_processed": len(finalized_events),
                                    "tracks": finalized_events,
                                    "total_processing_ms": (time.time() - start_time) * 1000,
                                    "early_terminated": True
                                }
                            
            # Handle lost tracks
            for lt in lost_tracks:
                track_id = f"{camera_id}_track_{lt['track_id']}"
                event = await self._finalize_track(camera_id, track_id)
                if event:
                    finalized_events.append(event)
                    
            # Publish video progress
            if job_id and frames_processed % 10 == 0:
                await event_bus.publish("video.progress", {
                    "job_id": job_id,
                    "status": "processing",
                    "frames_total": frames_total,
                    "frames_sampled": frames_processed,
                    "plates_recognized": self.ocr_successes,
                    "progress": frames_processed / (frames_total / frame_skip) if frames_total > 0 else 0
                })

        # Finalize any remaining tracks when video ends
        remaining_tracks = list(self.pipeline.track_observation_buffer.tracks.keys())
        for track_id in remaining_tracks:
            if track_id.startswith(f"{camera_id}_"):
                event = await self._finalize_track(camera_id, track_id)
                if event:
                    finalized_events.append(event)

        cap.release()
        
        return {
            "status": "success",
            "camera_id": camera_id,
            "job_id": job_id,
            "frames_total": frames_total,
            "frames_processed": frames_processed,
            "plate_detection_attempts": self.plate_detection_attempts,
            "plate_observations": self.plate_observations,
            "ocr_attempts": self.ocr_attempts,
            "ocr_successes": self.ocr_successes,
            "tracks_processed": len(finalized_events),
            "tracks": finalized_events,
            "total_processing_ms": (time.time() - start_time) * 1000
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
            "reid": extracted_id['reid']
        }
        
        # Publish to the unified backend systems
        await event_bus.publish("vehicle.observation", payload)
        
        return payload
