import cv2
import asyncio
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List
from app.config import settings

class VideoProcessor:
    def __init__(
        self,
        ml_pipeline,
        process_fps: int = None,
        process_every_frame: bool = None,
        max_frames: int = None,
    ):
        self.pipeline = ml_pipeline
        self.process_fps = process_fps if process_fps is not None else settings.PROCESS_FPS
        self.process_every_frame = (
            process_every_frame if process_every_frame is not None else settings.PROCESS_EVERY_FRAME
        )
        self.max_frames = max_frames if max_frames is not None else settings.MAX_FRAMES
        
        self.plate_detection_attempts = 0
        self.plate_observations = 0
        self.ocr_attempts = 0
        self.ocr_successes = 0

    async def process_video(self, video_path: str, camera_id: str) -> Dict[str, Any]:
        """
        Processes a video file, extracting best frames for each vehicle track,
        running OCR on every frame (if process_every_frame), aggregating, and dispatching events.
        """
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
        
        while True:
            ret, frame = cap.read()
            if not ret:
                break
                
            frame_idx += 1
                
            if frame_idx % frame_skip != 0:
                continue

            if self.max_frames > 0 and frames_processed >= self.max_frames:
                break
                
            frames_processed += 1
                
            # Phase 1: Detect and Track
            tracked_vehicles, lost_tracks = self.pipeline.detect_and_track_with_lost(camera_id, frame)
            
            frame_plate_attempts = 0
            for tv in tracked_vehicles:
                vx1, vy1, vx2, vy2 = tv['box']
                h, w = frame.shape[:2]
                vx1, vy1 = max(0, vx1), max(0, vy1)
                vx2, vy2 = min(w, vx2), min(h, vy2)
                
                if vx2 - vx1 < 10 or vy2 - vy1 < 10:
                    continue

                vehicle_crop = frame[vy1:vy2, vx1:vx2]
                track_id = f"track_{tv['track_id']}"
                
                # Update best vehicle crop for Re-ID
                self.pipeline.track_observation_buffer.update_vehicle_frame(
                    track_id=track_id,
                    candidate_frame=vehicle_crop,
                    detection=tv
                )
                
                # If process_every_frame, run Plate Extraction on every active vehicle crop in this frame
                if self.process_every_frame:
                    frame_plate_attempts += 1
                    self.plate_detection_attempts += 1
                    obs = self.pipeline.extract_plate_observation(vehicle_crop, vx1, vy1)
                    if obs:
                        self.plate_observations += 1
                        self.ocr_attempts += obs.get('ocr_attempts', 0)
                        if obs.get('ocr_text'):
                            self.ocr_successes += 1
                            
                        obs['track_id'] = track_id
                        obs['frame_number'] = frame_idx
                        obs['timestamp'] = datetime.now(timezone.utc).isoformat()
                        self.pipeline.track_observation_buffer.add_plate_observation(track_id, obs)
                        
            print(f"FRAME_CHECK frame={frame_idx} vehicles={len(tracked_vehicles)} plate_attempts={frame_plate_attempts}")
                
            # Handle lost tracks from the tracker
            for lt in lost_tracks:
                track_id = f"track_{lt['track_id']}"
                event = await self._finalize_track(camera_id, track_id)
                if event:
                    finalized_events.append(event)

        # Finalize any remaining tracks when video ends
        remaining_tracks = list(self.pipeline.track_observation_buffer.tracks.keys())
        for track_id in remaining_tracks:
            event = await self._finalize_track(camera_id, track_id)
            if event:
                finalized_events.append(event)

        cap.release()
        
        return {
            "status": "success",
            "camera_id": camera_id,
            "frames_total": frames_total,
            "frames_processed": frames_processed,
            "plate_detection_attempts": self.plate_detection_attempts,
            "plate_observations": self.plate_observations,
            "ocr_attempts": self.ocr_attempts,
            "ocr_successes": self.ocr_successes,
            "ocr_observations": self.plate_observations,
            "tracks_processed": len(finalized_events),
            "tracks": finalized_events
        }

    async def _finalize_track(self, camera_id: str, track_id: str) -> Dict[str, Any]:
        """Runs the ReID on the best frame, aggregates temporal plates, and emits event."""
        from app.core.event_bus import event_bus
        
        # 1. Get temporal plate aggregation BEFORE finalize deletes the track
        plate_info = {}
        if self.process_every_frame:
            plate_info = self.pipeline.track_observation_buffer.aggregate_plate_observations(track_id)
            
        best_data = self.pipeline.track_observation_buffer.finalize(track_id)
        if not best_data or best_data['best_frame'] is None:
            return None
            
        crop = best_data['best_frame']
        tv = best_data['best_detection']
        
        # 2. Extract Re-ID Identity from the single best vehicle crop
        extracted_id = self.pipeline.extract_identity(
            vehicle_crop=crop, 
            class_name=tv.get('class_name', 'car'), 
            confidence=tv.get('confidence', 0.9)
        )
        
        if not self.process_every_frame:
            # Fallback for old mode: extract plate from best crop once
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
            "track_id": track_id,
            "camera_id": camera_id,
            "timestamp": timestamp,
            "vehicle": {**extracted_id['vehicle'], "bbox": [vx1, vy1, vx2, vy2], "color": None, "make": None, "model": None},
            "plate": plate_info,
            "reid": extracted_id['reid']
        }
        
        # Publish to the unified backend systems
        await event_bus.publish("vehicle.detected", payload)
        
        print(f"FINALIZED {track_id}: Plate={plate_info.get('text')} Conf={plate_info.get('confidence')} Obs={len(plate_info.get('observations', []))}")
        
        return payload
