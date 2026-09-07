import cv2
import uuid
import numpy as np
from datetime import datetime, timezone
import time
from typing import Dict, Any, List, Tuple, Optional

from app.ml.detector import VehicleDetector
from app.ml.tracker import MultiCameraTracker
from app.ml.plate_detector import PlateDetector
from app.ml.ocr import PlateOCR
from app.ml.reid import VehicleReID
from app.ml.best_frame import TrackObservationBuffer
from app.ml.video_processor import VideoProcessor
from app.config import settings
from app.core.event_bus import event_bus

class MLPipeline:
    def __init__(self, config: Dict[str, Any]):
        self.device = config.get('device', 'auto')
        
        print("Initializing Vehicle Detector...")
        self.vehicle_detector = VehicleDetector(device=self.device)
        
        self.tracking_enabled = config.get('tracking_enabled', True)
        if self.tracking_enabled:
            print("Initializing Multi-Camera Tracker...")
            self.tracker = MultiCameraTracker()
            
        print("Initializing Plate Detector...")
        self.plate_detector = PlateDetector(model_path=config.get('yolo_model_path', 'models/best.pt'), device=self.device)
        
        self.ocr_enabled = config.get('ocr_enabled', True)
        if self.ocr_enabled:
            print("Initializing EasyOCR...")
            self.ocr = PlateOCR(device=self.device)
            
        self.reid_enabled = config.get('reid_enabled', True)
        if self.reid_enabled:
            print("Initializing Vehicle Re-ID...")
            self.reid = VehicleReID(device=self.device)

        self.model_versions = {
            "detector": "yolov8n-coco",
            "plate_detector": "yolov8n-plate-v1",
            "ocr": "easyocr-1.7.2",
            "reid": self.reid.model_version if self.reid_enabled else "none"
        }
        
        # Buffer bound to this pipeline instance
        self.track_observation_buffer = TrackObservationBuffer()

    def process_video(self, video_path: str, camera_id: str, process_every_frame: bool = None) -> Dict[str, Any]:
        """
        Process a video file.
        Delegates to VideoProcessor for frame-by-frame processing.
        """
        processor = VideoProcessor(
            self,
            process_fps=settings.VIDEO_PROCESS_FPS,
            process_every_frame=process_every_frame,
            max_frames=settings.MAX_FRAMES,
        )
        import asyncio
        return asyncio.run(processor.process_video(video_path, camera_id))

    def detect_and_track(self, camera_id: str, image) -> list:
        """Phase 1: Run vehicle detection and multi-camera tracking on a frame."""
        vehicle_detections = self.vehicle_detector.detect(image, conf=0.3)
        
        if self.tracking_enabled:
            active_tracks, _lost_tracks = self.tracker.update(camera_id, vehicle_detections)
            return active_tracks
        else:
            for i, d in enumerate(vehicle_detections):
                d['track_id'] = i + 1
            return vehicle_detections

    def detect_and_track_with_lost(self, camera_id: str, image) -> Tuple[list, list]:
        """Phase 1 with lost tracks: Run vehicle detection and multi-camera tracking, returning both active and lost tracks."""
        vehicle_detections = self.vehicle_detector.detect(image, conf=0.5)
        
        if self.tracking_enabled:
            return self.tracker.update(camera_id, vehicle_detections)
        else:
            for i, d in enumerate(vehicle_detections):
                d['track_id'] = i + 1
            return vehicle_detections, []

    def extract_plate_observation(self, vehicle_crop: np.ndarray, global_vx: int, global_vy: int, debug_info: dict = None) -> Optional[Dict[str, Any]]:
        """Run plate detection and OCR on a vehicle crop and return the observation and attempt metrics."""
        from app.config import settings
        plate_conf_threshold = settings.MIN_PLATE_CONFIDENCE
        t1_start = time.time()
        plate_detections = self.plate_detector.detect(vehicle_crop, conf=plate_conf_threshold)
        t1_end = time.time()
        
        if not hasattr(self, 'debug_crops_saved'):
            self.debug_crops_saved = 0
            
        if debug_info:
            frame_num = debug_info.get("frame_number", "?")
            track_id = debug_info.get("track_id", "?")
            bbox = debug_info.get("vehicle_bbox", [])
            h, w = vehicle_crop.shape[:2]
            raw_count = len(plate_detections)
            raw_confs = [d.get("confidence", 0) for d in plate_detections]
            
            log_str = f"DIAGNOSTIC PlateDetector: frame={frame_num} track={track_id} bbox={bbox} crop_size={(w,h)} conf_thresh={plate_conf_threshold} raw_detections={raw_count} raw_confs={raw_confs}"
            
            # Save debug crops
            if self.debug_crops_saved < 10 and w > 0 and h > 0:
                import os
                import cv2
                os.makedirs("debug_plate_crops", exist_ok=True)
                raw_path = f"debug_plate_crops/{track_id}_frame_{frame_num}_raw.jpg"
                cv2.imwrite(raw_path, vehicle_crop)
                self.debug_crops_saved += 1
                
                if plate_detections:
                    annotated_crop = vehicle_crop.copy()
                    for pd in plate_detections:
                        bx1, by1, bx2, by2 = pd['box']
                        cv2.rectangle(annotated_crop, (bx1, by1), (bx2, by2), (0, 255, 0), 2)
                    anno_path = f"debug_plate_crops/{track_id}_frame_{frame_num}_annotated.jpg"
                    cv2.imwrite(anno_path, annotated_crop)
            
        if not plate_detections:
            if debug_info:
                print(f"{log_str} accepted=0 reason='No raw plate detections above threshold'")
            return None
            
        best_plate = None
        best_ocr_conf = 0.0
        best_plate_text = None
        ocr_attempts_count = 0
        accepted_count = 0
        reasons = []
        
        if self.ocr_enabled:
            from app.config import settings
            ocr_total_time = 0.0
            for pd in plate_detections:
                px1, py1, px2, py2 = pd['box']
                if (px2 - px1) >= settings.MIN_OCR_CROP_WIDTH and (py2 - py1) >= settings.MIN_OCR_CROP_HEIGHT:
                    plate_crop = vehicle_crop[py1:py2, px1:px2]
                    
                    # Optional: compute sharpness of the crop to avoid blurry OCR.
                    # if cv2.Laplacian(cv2.cvtColor(plate_crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() < 50.0:
                    #     reasons.append("Crop too blurry")
                    #     continue

                    ocr_attempts_count += 1
                    
                    t2_start = time.time()
                    text, conf = self.ocr.read_crop(plate_crop)
                    t2_end = time.time()
                    ocr_total_time += (t2_end - t2_start)
                    
                    if text and conf is not None:
                        accepted_count += 1
                        if conf > best_ocr_conf:
                            best_ocr_conf = conf
                            best_plate_text = text
                            best_plate = pd
                            best_t2_end = t2_end
                else:
                    reasons.append(f"Crop too small: {px2-px1}x{py2-py1}")
                            
        # Even if OCR fails on the crop, if we haven't found a text, we can still fall back 
        # to the highest confidence plate detection just to track that a plate was seen.
        if not best_plate and plate_detections:
            best_plate = max(plate_detections, key=lambda x: x.get('confidence', 0))
            reasons.append("Fallback to best plate detection (No OCR match)")
            accepted_count += 1

        if debug_info:
            print(f"{log_str} accepted={accepted_count} reason='{', '.join(reasons)}'")

        if best_plate:
            # Map back to global coordinates
            bx1, by1, bx2, by2 = best_plate['box']
            global_plate_box = [global_vx + bx1, global_vy + by1, global_vx + bx2, global_vy + by2]
            plate_area = (bx2 - bx1) * (by2 - by1)
            
            # Simple quality score fallback if not computed externally
            quality_score = min(plate_area / 5000.0, 1.0)
            
            return {
                "plate_bbox": global_plate_box,
                "plate_detector_confidence": best_plate.get('confidence', 0.0),
                "plate_area": plate_area,
                "ocr_text": best_plate_text,
                "ocr_confidence": best_ocr_conf,
                "quality_score": quality_score,
                "ocr_attempts": ocr_attempts_count,
                "timing": {
                    "plate_duration": (t1_end - t1_start),
                    "ocr_duration": locals().get('ocr_total_time', 0.0)
                },
                # For backwards compatibility with old tests if needed
                "bbox": global_plate_box
            }
        return None

    def extract_identity(self, vehicle_crop: np.ndarray, class_name: str, confidence: float) -> dict:
        """Extract Re-ID from a single best vehicle crop."""
        reid_embedding = []
        if self.reid_enabled:
            reid_embedding = self.reid.extract_embedding(vehicle_crop)

        return {
            "vehicle": {
                "type": class_name,
                "confidence": confidence
            },
            "reid": {
                "embedding": reid_embedding,
                "model_version": self.model_versions['reid']
            }
        }

    def process_frame(self, camera_id: str, frame_id: str, image) -> Dict[str, Any]:
        """
        Processes a single frame upload API. 
        Uses TrackObservationBuffer to aggregate over time if track_id is consistent.
        Note: True temporal aggregation requires the caller to signal when a track is lost.
        """
        timestamp = datetime.now(timezone.utc).isoformat()
        tracked_vehicles, lost_tracks = self.detect_and_track_with_lost(camera_id, image)
        
        # 1. Update active tracks
        for tv in tracked_vehicles:
            vx1, vy1, vx2, vy2 = tv['box']
            h, w = image.shape[:2]
            vx1, vy1 = max(0, vx1), max(0, vy1)
            vx2, vy2 = min(w, vx2), min(h, vy2)
            
            if vx2 - vx1 < 10 or vy2 - vy1 < 10:
                continue

            vehicle_crop = image[vy1:vy2, vx1:vx2]
            track_id = f"track_{tv['track_id']}"
            
            # Update best vehicle crop for Re-ID
            self.track_observation_buffer.update_vehicle_frame(
                track_id=track_id,
                candidate_frame=vehicle_crop,
                detection=tv
            )
            
            # Plate Extraction
            debug_info = {
                "frame_number": frame_id,
                "track_id": track_id,
                "vehicle_bbox": tv['box']
            }
            obs = self.extract_plate_observation(vehicle_crop, vx1, vy1, debug_info=debug_info)
            if obs:
                obs['track_id'] = track_id
                obs['frame_number'] = frame_id
                obs['timestamp'] = timestamp
                self.track_observation_buffer.add_plate_observation(track_id, obs)

        # 2. Finalize lost tracks and emit them
        tracks_output = []
        for lt in lost_tracks:
            track_id = f"track_{lt['track_id']}"
            best_data = self.track_observation_buffer.finalize(track_id)
            if not best_data or best_data['best_frame'] is None:
                continue
                
            crop = best_data['best_frame']
            tv_best = best_data['best_detection']
            
            plate_info = self.track_observation_buffer.aggregate_plate_observations(track_id)
            if not plate_info or plate_info.get('text') is None:
                plate_info = {"text": None, "confidence": None, "bbox": None, "observations": []}
                
            extracted_id = self.extract_identity(
                vehicle_crop=crop, 
                class_name=tv_best.get('class_name', 'car'), 
                confidence=tv_best.get('confidence', 0.9)
            )
            
            vx1, vy1, vx2, vy2 = tv_best['box']
            event_id = f"evt_{uuid.uuid4().hex}"
            
            tracks_output.append({
                "event_id": event_id,
                "schema_version": "1.0",
                "track_id": track_id,
                "vehicle": {**extracted_id['vehicle'], "bbox": [vx1, vy1, vx2, vy2], "color": None, "make": None, "model": None},
                "plate": plate_info,
                "reid": extracted_id['reid']
            })

        return {
            "frame_id": frame_id,
            "camera_id": camera_id,
            "timestamp": timestamp,
            "model_versions": self.model_versions,
            "tracks": tracks_output
        }


