import cv2
import numpy as np
from typing import Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)

import re
from app.ml.ocr import STANDARD_PATTERNS

def normalize_plate_text(text: str) -> str:
    """Strips whitespace, converts to uppercase, and removes non-alphanumeric characters."""
    if not text:
        return ""
    text = text.upper()
    return re.sub(r'[^A-Z0-9]', '', text)

class TrackObservationBuffer:
    """
    Evaluates visual quality of vehicle crops over time and retains the best single representative frame for Re-ID.
    Also buffers temporal plate observations and computes a robust OCR consensus.
    """
    
    def __init__(self, max_candidates_per_track: int = 100, max_observations_per_track: int = 20, min_ocr_confidence: float = 0.40):
        self.max_candidates = max_candidates_per_track
        self.max_observations = max_observations_per_track
        self.min_ocr_confidence = min_ocr_confidence
        # active tracks dictionary
        self.tracks: Dict[str, Dict[str, Any]] = {}

    def score(self, frame_crop: np.ndarray, detection: Dict[str, Any]) -> float:
        # Confidence score
        base_confidence = detection.get('confidence', 0.5)
        
        # Area score (normalized roughly to a 500x500 box = 250,000)
        box = detection.get('box', [0, 0, 0, 0])
        area = max((box[2] - box[0]) * (box[3] - box[1]), 0)
        area_score = min(area / 250000.0, 1.0)
        
        # Sharpness score
        if frame_crop is not None and frame_crop.size > 0:
            gray = cv2.cvtColor(frame_crop, cv2.COLOR_BGR2GRAY) if len(frame_crop.shape) == 3 else frame_crop
            laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()
            # Laplacian var is low for blurry, high for sharp. Normalizing to ~1000.
            sharpness_score = min(laplacian_var / 1000.0, 1.0)
        else:
            sharpness_score = 0.0
            
        # Configure weights
        w_conf = 0.4
        w_sharp = 0.4
        w_area = 0.2
        
        final_score = (base_confidence * w_conf) + (sharpness_score * w_sharp) + (area_score * w_area)
        return final_score

    def update_vehicle_frame(self, track_id: str, candidate_frame: np.ndarray, detection: Dict[str, Any]):
        """Evaluate a new vehicle frame for Re-ID best crop."""
        if candidate_frame is None or candidate_frame.size == 0:
            return
            
        score = self.score(candidate_frame, detection)
        
        if track_id not in self.tracks:
            self.tracks[track_id] = {
                'best_score': score,
                'best_frame': candidate_frame.copy(),
                'best_detection': detection,
                'frames_seen': 1,
                'observations': []
            }
        else:
            self.tracks[track_id]['frames_seen'] += 1
            
            if score > self.tracks[track_id]['best_score']:
                self.tracks[track_id]['best_score'] = score
                self.tracks[track_id]['best_frame'] = candidate_frame.copy()
                self.tracks[track_id]['best_detection'] = detection

    def add_plate_observation(self, track_id: str, observation: Dict[str, Any]):
        """Store a plate observation for temporal consensus."""
        if track_id not in self.tracks:
            # Should not happen as vehicle is updated first, but just in case
            self.tracks[track_id] = {
                'best_score': 0.0,
                'best_frame': None,
                'best_detection': {},
                'frames_seen': 1,
                'observations': []
            }
        
        obs_list = self.tracks[track_id]['observations']
        obs_list.append(observation)
        
        # Sort by quality score (or ocr_confidence) and keep top N to bound memory
        if len(obs_list) > self.max_observations:
            obs_list.sort(key=lambda x: x.get('quality_score', x.get('ocr_confidence', 0.0)), reverse=True)
            self.tracks[track_id]['observations'] = obs_list[:self.max_observations]

    def add_plate_candidate(self, track_id: str, candidate: Dict[str, Any], limit: int):
        """Retain a bounded set of clear plate crops, including better late views.

        Candidates are sampled at distinct video times by VideoProcessor. Only one
        detection per frame can vote, even if the detector returns overlapping boxes.
        """
        track = self.tracks.get(track_id)
        if track is None:
            return
        candidates = track.setdefault('plate_candidates', [])
        frame = candidate.get('frame_number')
        previous = next((c for c in candidates if c.get('frame_number') == frame), None)
        if previous is not None:
            if previous['quality_score'] >= candidate['quality_score']:
                return
            candidates[:] = [c for c in candidates if c is not previous]
        candidates.append(candidate)
        candidates.sort(key=lambda c: c['quality_score'], reverse=True)
        del candidates[max(1, limit):]

    def aggregate_plate_observations(self, track_id: str) -> Dict[str, Any]:
        """Compute the final plate text using deterministic weighted consensus."""
        track_data = self.tracks.get(track_id)
        empty = {"text": None, "confidence": None, "candidate_text": None,
                 "status": "unreadable", "support": 0, "agreement": 0.0,
                 "bbox": None, "observations": []}
        if not track_data or not track_data['observations']:
            return empty
            
        obs_list = track_data['observations']
        
        text_scores = {}
        
        for obs in obs_list:
            raw_text = obs.get('ocr_text')
            conf = obs.get('ocr_confidence')
            
            if not raw_text or conf is None:
                continue
                
            norm_text = normalize_plate_text(raw_text)
            
            # Low confidence filter
            if conf < self.min_ocr_confidence:
                continue
                
            if not any(pattern.fullmatch(norm_text) for pattern in STANDARD_PATTERNS):
                continue
                
            pd_conf = obs.get('plate_detector_confidence', 0.5)
            q_score = obs.get('quality_score', 0.5)
            
            # Deterministic weighted consensus score formula:
            # weighted_score = (ocr_conf * 0.6) + (detector_conf * 0.2) + (quality * 0.2)
            weighted_score = (conf * 0.6) + (pd_conf * 0.2) + (q_score * 0.2)
            
            if norm_text not in text_scores:
                text_scores[norm_text] = {"total_weighted_score": 0.0, "count": 0,
                                          "confidence_sum": 0.0, "best": obs}
                
            text_scores[norm_text]["total_weighted_score"] += weighted_score
            text_scores[norm_text]["count"] += 1
            text_scores[norm_text]["confidence_sum"] += conf
            if conf > text_scores[norm_text]['best'].get('ocr_confidence', 0):
                text_scores[norm_text]['best'] = obs
                
        if not text_scores:
            return {**empty, "observations": obs_list,
                    "status": "needs_review" if any(o.get('ocr_text') for o in obs_list) else "unreadable"}
            
        # Select the text with the highest total weighted consensus score
        best_text = max(text_scores.keys(), key=lambda t: text_scores[t]["total_weighted_score"])
        winner = text_scores[best_text]
        best_conf = winner['confidence_sum'] / winner['count']
        agreement = winner['total_weighted_score'] / sum(s['total_weighted_score'] for s in text_scores.values())
        # OCR confidence is not an accuracy guarantee. Require independent frames
        # to agree; retain rejected evidence for inspection without assigning identity.
        accepted = winner['count'] >= 2 and agreement >= 0.6 and best_conf >= 0.55
        
        return {
            "text": best_text if accepted else None,
            "candidate_text": best_text,
            "confidence": best_conf,
            "status": "consensus" if accepted else "needs_review",
            "support": winner['count'],
            "agreement": agreement,
            "bbox": winner['best'].get('bbox'),
            "observations": obs_list
        }

    def get_best(self, track_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve the best data for a track without deleting it."""
        return self.tracks.get(track_id)

    def finalize(self, track_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve the best data and remove the track from memory."""
        best_data = self.get_best(track_id)
        if best_data:
            logger.info(f"BEST FRAME SELECTED: track_id={track_id} score={best_data['best_score']:.4f}")
        if track_id in self.tracks:
            del self.tracks[track_id]
        return best_data
