from pathlib import Path
import threading
import numpy as np
from ultralytics import YOLO

DEDUP_IOU = 0.4
DEDUP_IOM = 0.5
PAD_TOP_RATIO = 0.0
PAD_SIDE_RATIO = 0.0

class PlateDetector:
    def __init__(self, model_path: str, device: str = 'auto'):
        if not Path(model_path).exists():
            raise FileNotFoundError(f"Plate model not found at {model_path}")
        self.model = YOLO(model_path)
        self._lock = threading.Lock()
        
        self.device = None
        if device.lower() in ('cuda', 'auto'):
            import torch
            if torch.cuda.is_available():
                self.device = 0 # first GPU
            else:
                self.device = 'cpu'
        else:
            self.device = 'cpu'

        # Warm-up inference so Ultralytics model fusion happens once safely
        try:
            dummy = np.zeros((64, 64, 3), dtype=np.uint8)
            self.model.predict(source=dummy, device=self.device, verbose=False)
        except Exception:
            pass

    def _overlap_ratios(self, box_a, box_b):
        """Return (IoU, IoM) for two xyxy boxes."""
        ix1, iy1 = max(box_a[0], box_b[0]), max(box_a[1], box_b[1])
        ix2, iy2 = min(box_a[2], box_b[2]), min(box_a[3], box_b[3])

        intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
        if not intersection:
            return 0.0, 0.0

        area_a = (box_a[2] - box_a[0]) * (box_a[3] - box_a[1])
        area_b = (box_b[2] - box_b[0]) * (box_b[3] - box_b[1])
        union = area_a + area_b - intersection

        return intersection / union, intersection / min(area_a, area_b)

    def deduplicate_boxes(self, boxes):
        """Collapse boxes covering one plate, keeping the most confident of each."""
        parent = list(range(len(boxes)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(i, j):
            root_i, root_j = find(i), find(j)
            if root_i != root_j:
                parent[root_j] = root_i

        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                iou, iom = self._overlap_ratios(boxes[i][0], boxes[j][0])
                if iou > DEDUP_IOU or iom > DEDUP_IOM:
                    union(i, j)

        winners = {}
        for i, (_, confidence) in enumerate(boxes):
            root = find(i)
            if root not in winners or confidence > boxes[winners[root]][1]:
                winners[root] = i

        return [boxes[i] for i in sorted(winners.values())]

    def pad_box(self, box, width, height):
        """Expand a detection box for reading, favouring the top, clamped to frame."""
        x1, y1, x2, y2 = box
        box_w, box_h = x2 - x1, y2 - y1

        return [
            max(0, int(x1 - box_w * PAD_SIDE_RATIO)),
            max(0, int(y1 - box_h * PAD_TOP_RATIO)),
            min(width, int(x2 + box_w * PAD_SIDE_RATIO)),
            min(height, int(y2 + box_h * PAD_SIDE_RATIO)),
        ]

    def detect(self, image, conf=0.25):
        """Detect plates in a BGR image array. Returns deduplicated and padded boxes."""
        height, width = image.shape[:2]

        boxes = []
        with self._lock:
            results = self.model.predict(source=image, conf=conf, device=self.device, verbose=False)
        for result in results:
            for box in result.boxes:
                x1, y1, x2, y2 = (int(v) for v in box.xyxy[0].tolist())

                x1, y1 = max(0, x1), max(0, y1)
                x2, y2 = min(width, x2), min(height, y2)
                if x2 - x1 < 2 or y2 - y1 < 2:
                    continue

                boxes.append(([x1, y1, x2, y2], float(box.conf[0])))

        deduplicated = self.deduplicate_boxes(boxes)
        
        final_detections = []
        for box, confidence in deduplicated:
            px1, py1, px2, py2 = self.pad_box(box, width, height)
            final_detections.append({
                'box': [px1, py1, px2, py2],
                'original_box': box,
                'confidence': confidence
            })
            
        return final_detections
