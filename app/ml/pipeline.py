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
            process_fps=settings.PROCESS_FPS,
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
        vehicle_detections = self.vehicle_detector.detect(image, conf=0.3)
        
        if self.tracking_enabled:
            return self.tracker.update(camera_id, vehicle_detections)
        else:
            for i, d in enumerate(vehicle_detections):
                d['track_id'] = i + 1
            return vehicle_detections, []

    def extract_plate_observation(self, vehicle_crop: np.ndarray, global_vx: int, global_vy: int) -> Optional[Dict[str, Any]]:
        """Run plate detection and OCR on a vehicle crop and return the observation and attempt metrics."""
        plate_detections = self.plate_detector.detect(vehicle_crop, conf=0.25)
        if not plate_detections:
            return None
            
        best_plate = None
        best_ocr_conf = 0.0
        best_plate_text = None
        ocr_attempts_count = 0
        
        if self.ocr_enabled:
            for pd in plate_detections:
                px1, py1, px2, py2 = pd['box']
                if px2 - px1 > 2 and py2 - py1 > 2:
                    plate_crop = vehicle_crop[py1:py2, px1:px2]
                    from app.ml.preprocessing import preprocess_crop
                    processed_crop = preprocess_crop(plate_crop)
                    ocr_attempts_count += 1
                    text, conf = self.ocr.read_crop(processed_crop)
                    if text and conf is not None:
                        if conf > best_ocr_conf:
                            best_ocr_conf = conf
                            best_plate_text = text
                            best_plate = pd
                            
        # Even if OCR fails on the crop, if we haven't found a text, we can still fall back 
        # to the highest confidence plate detection just to track that a plate was seen.
        if not best_plate and plate_detections:
            best_plate = max(plate_detections, key=lambda x: x.get('confidence', 0))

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
        Original synchronous processing method for a single image upload API.
        Does NOT use TrackObservationBuffer.
        """
        timestamp = datetime.now(timezone.utc).isoformat()
        tracked_vehicles = self.detect_and_track(camera_id, image)
        
        tracks_output = []
        for tv in tracked_vehicles:
            vx1, vy1, vx2, vy2 = tv['box']
            h, w = image.shape[:2]
            vx1, vy1 = max(0, vx1), max(0, vy1)
            vx2, vy2 = min(w, vx2), min(h, vy2)
            
            if vx2 - vx1 < 10 or vy2 - vy1 < 10:
                continue

            vehicle_crop = image[vy1:vy2, vx1:vx2]
            
            extracted_id = self.extract_identity(vehicle_crop, tv['class_name'], tv.get('confidence', 0.9))
            obs = self.extract_plate_observation(vehicle_crop, vx1, vy1)
            
            plate_info = {
                "text": obs['ocr_text'] if obs else None,
                "confidence": obs['ocr_confidence'] if obs else None,
                "bbox": obs['bbox'] if obs else None
            }

            event_id = f"evt_{uuid.uuid4().hex}"
            tracks_output.append({
                "event_id": event_id,
                "schema_version": "1.0",
                "track_id": f"track_{tv['track_id']}",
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


