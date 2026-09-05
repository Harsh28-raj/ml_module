import numpy as np
from collections import defaultdict
from scipy.optimize import linear_sum_assignment

def box_iou(boxA, boxB):
    # box: [x1, y1, x2, y2]
    xA = max(boxA[0], boxB[0])
    yA = max(boxA[1], boxB[1])
    xB = min(boxA[2], boxB[2])
    yB = min(boxA[3], boxB[3])
    interArea = max(0, xB - xA) * max(0, yB - yA)
    if interArea == 0:
        return 0.0
    boxAArea = (boxA[2] - boxA[0]) * (boxA[3] - boxA[1])
    boxBArea = (boxB[2] - boxB[0]) * (boxB[3] - boxB[1])
    return interArea / float(boxAArea + boxBArea - interArea)

class Track:
    def __init__(self, track_id, box, class_id, class_name):
        self.track_id = track_id
        self.box = box
        self.class_id = class_id
        self.class_name = class_name
        self.time_since_update = 0
        self.hits = 1

    def update(self, box):
        self.box = box
        self.time_since_update = 0
        self.hits += 1

class IOUTracker:
    def __init__(self, max_age=3, min_hits=3, iou_threshold=0.3):
        self.max_age = max_age
        self.min_hits = min_hits
        self.iou_threshold = iou_threshold
        self.tracks = []
        self.next_id = 1

    def update(self, detections):
        # detections: list of dicts {'box': [x1, y1, x2, y2], 'confidence': c, 'class_id': i, 'class_name': s}
        if not detections:
            for t in self.tracks:
                t.time_since_update += 1
            lost_tracks = [t for t in self.tracks if t.time_since_update > self.max_age]
            self.tracks = [t for t in self.tracks if t.time_since_update <= self.max_age]
            
            # Return active tracks that meet min_hits even when no detections
            active_tracks = []
            for t in self.tracks:
                if t.hits >= self.min_hits or self.min_hits == 0:
                    active_tracks.append({
                        'track_id': t.track_id,
                        'box': t.box,
                        'class_id': t.class_id,
                        'class_name': t.class_name
                    })
            
            lost_track_info = []
            for t in lost_tracks:
                lost_track_info.append({
                    'track_id': t.track_id,
                    'box': t.box,
                    'class_id': t.class_id,
                    'class_name': t.class_name
                })
            
            return active_tracks, lost_track_info

        # Increase age of all tracks
        for t in self.tracks:
            t.time_since_update += 1

        matched_indices = []
        unmatched_detections = []
        unmatched_tracks = []

        if len(self.tracks) == 0:
            unmatched_detections = list(range(len(detections)))
        else:
            cost_matrix = np.zeros((len(self.tracks), len(detections)))
            for t_idx, track in enumerate(self.tracks):
                for d_idx, det in enumerate(detections):
                    cost_matrix[t_idx, d_idx] = 1.0 - box_iou(track.box, det['box'])

            row_ind, col_ind = linear_sum_assignment(cost_matrix)

            for t_idx, d_idx in zip(row_ind, col_ind):
                if cost_matrix[t_idx, d_idx] > (1.0 - self.iou_threshold):
                    unmatched_tracks.append(t_idx)
                    unmatched_detections.append(d_idx)
                else:
                    matched_indices.append((t_idx, d_idx))

            for t_idx in range(len(self.tracks)):
                if t_idx not in row_ind and t_idx not in unmatched_tracks:
                    unmatched_tracks.append(t_idx)
            for d_idx in range(len(detections)):
                if d_idx not in col_ind and d_idx not in unmatched_detections:
                    unmatched_detections.append(d_idx)

        # Update matched tracks
        for t_idx, d_idx in matched_indices:
            self.tracks[t_idx].update(detections[d_idx]['box'])

        # Create new tracks
        for d_idx in unmatched_detections:
            det = detections[d_idx]
            self.tracks.append(Track(self.next_id, det['box'], det['class_id'], det.get('class_name')))
            self.next_id += 1

        # Remove dead tracks and capture lost ones
        lost_tracks = [t for t in self.tracks if t.time_since_update > self.max_age]
        self.tracks = [t for t in self.tracks if t.time_since_update <= self.max_age]

        # Return tracks that meet min_hits
        active_tracks = []
        for t in self.tracks:
            if t.hits >= self.min_hits or self.min_hits == 0:
                active_tracks.append({
                    'track_id': t.track_id,
                    'box': t.box,
                    'class_id': t.class_id,
                    'class_name': t.class_name
                })
        
        # Return lost tracks with their info
        lost_track_info = []
        for t in lost_tracks:
            lost_track_info.append({
                'track_id': t.track_id,
                'box': t.box,
                'class_id': t.class_id,
                'class_name': t.class_name
            })
        
        return active_tracks, lost_track_info

class MultiCameraTracker:
    def __init__(self, max_age=3, min_hits=3, iou_threshold=0.3):
        self.trackers = {}
        self.max_age = max_age
        self.min_hits = min_hits
        self.iou_threshold = iou_threshold
        self.global_next_id = 1
        self.camera_id_offsets = {}
        
    def update(self, camera_id: str, detections: list):
        if camera_id not in self.trackers:
            # Assign a unique offset for this camera's track IDs
            self.camera_id_offsets[camera_id] = self.global_next_id
            self.global_next_id += 10000  # Reserve 10000 IDs per camera
            self.trackers[camera_id] = IOUTracker(
                max_age=self.max_age, 
                min_hits=self.min_hits, 
                iou_threshold=self.iou_threshold
            )
            
        active_tracks, lost_tracks = self.trackers[camera_id].update(detections)
        
        # Offset track IDs to make them globally unique
        offset = self.camera_id_offsets[camera_id]
        for t in active_tracks:
            t['track_id'] += offset
        for t in lost_tracks:
            t['track_id'] += offset
            
        return active_tracks, lost_tracks
