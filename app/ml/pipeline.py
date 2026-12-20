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
from app.ml.calibration import Calibration, Point, allowed_center
from app.config import settings
from app.core.event_bus import event_bus

class MLPipeline:
    def for_video(self):
        """Share loaded models, but keep tracker and observation state per upload."""
        import copy
        pipeline = copy.copy(self)
        pipeline.tracker = MultiCameraTracker()
        pipeline.track_observation_buffer = TrackObservationBuffer()
        pipeline.debug_crops_saved = 0
        return pipeline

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
        raw_calibration = getattr(self, 'camera_calibration', None)
        if getattr(self, '_calibration_source', object()) is not raw_calibration:
            self._calibration_cache = Calibration.model_validate(raw_calibration or {})
            self._calibration_source = raw_calibration
        calibration = self._calibration_cache
        if calibration.enabled:
            height, width = image.shape[:2]
            calibration.check_aspect(width, height)
            vehicle_detections = [detection for detection in vehicle_detections if allowed_center(
                Point(x=max(0, min(1, (detection['box'][0] + detection['box'][2]) / (2 * width))),
                      y=max(0, min(1, (detection['box'][1] + detection['box'][3]) / (2 * height)))), calibration)]
        
        if self.tracking_enabled:
            return self.tracker.update(camera_id, vehicle_detections)
        else:
            for i, d in enumerate(vehicle_detections):
                d['track_id'] = i + 1
            return vehicle_detections, []

    def extract_plate_candidates(self, vehicle_crop: np.ndarray, global_vx: int,
                                 global_vy: int) -> list:
        """Detect plates without spending the OCR budget on the first blurry view."""
        if vehicle_crop is None or vehicle_crop.size == 0:
            return []
        started = time.perf_counter()
        detections = self.plate_detector.detect(vehicle_crop, conf=settings.MIN_PLATE_CONFIDENCE)
        duration = time.perf_counter() - started
        height, width = vehicle_crop.shape[:2]
        candidates = []
        for detection in detections:
            x1, y1, x2, y2 = map(int, detection['box'])
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(width, x2), min(height, y2)
            w, h = x2 - x1, y2 - y1
            if w < settings.MIN_OCR_CROP_WIDTH or h < settings.MIN_OCR_CROP_HEIGHT:
                continue
            crop = vehicle_crop[y1:y2, x1:x2].copy()
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
            sharpness = min(float(cv2.Laplacian(gray, cv2.CV_64F).var()) / 200.0, 1.0)
            quality = (0.5 * min(w / 160.0, 1.0) + 0.25 * sharpness
                       + 0.25 * detection.get('confidence', 0.0))
            # Highly oblique/partial crops often have large area but little legible text.
            quality *= min(w / h / 2.0, 1.0)
            if max(w, h) > 768:
                scale = 768 / max(w, h)
                crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            bbox = [global_vx + x1, global_vy + y1, global_vx + x2, global_vy + y2]
            candidates.append({
                '_crop': crop, 'bbox': bbox, 'plate_bbox': bbox,
                'plate_detector_confidence': detection.get('confidence', 0.0),
                'plate_area': w * h, 'quality_score': quality,
                'timing': {'plate_duration': duration, 'ocr_duration': 0.0},
            })
        return candidates

    def recognize_plate_candidate(self, candidate: dict) -> dict:
        """Return serializable OCR evidence; private image buffers never enter API results."""
        started = time.perf_counter()
        text, confidence = self.ocr.read_crop(candidate['_crop']) if self.ocr_enabled else (None, None)
        return {**{k: v for k, v in candidate.items() if not k.startswith('_')},
                'ocr_text': text, 'ocr_confidence': confidence,
                'ocr_attempts': int(self.ocr_enabled),
                'timing': {**candidate.get('timing', {}),
                           'ocr_duration': time.perf_counter() - started}}

    def extract_plate_observation(self, vehicle_crop: np.ndarray, global_vx: int,
                                  global_vy: int, debug_info: dict = None) -> Optional[Dict[str, Any]]:
        """Single-frame callers use the same crop selection and recognition as video."""
        candidates = self.extract_plate_candidates(vehicle_crop, global_vx, global_vy)
        if not candidates:
            return None
        return self.recognize_plate_candidate(max(candidates, key=lambda c: c['quality_score']))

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
            if not tv.get('observed', True):
                continue
            vx1, vy1, vx2, vy2 = tv['box']
            h, w = image.shape[:2]
            vx1, vy1 = max(0, vx1), max(0, vy1)
            vx2, vy2 = min(w, vx2), min(h, vy2)
            
            if vx2 - vx1 < 10 or vy2 - vy1 < 10:
                continue

            vehicle_crop = image[vy1:vy2, vx1:vx2]
            track_id = f"{camera_id}_track_{tv['track_id']}"
            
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
            track_id = f"{camera_id}_track_{lt['track_id']}"
            plate_info = self.track_observation_buffer.aggregate_plate_observations(track_id)
            best_data = self.track_observation_buffer.finalize(track_id)
            if not best_data or best_data['best_frame'] is None:
                continue
                
            crop = best_data['best_frame']
            tv_best = best_data['best_detection']
            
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


