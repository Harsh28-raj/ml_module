from pathlib import Path
from ultralytics import YOLO
import threading

class VehicleDetector:
    def __init__(self, model_name: str = 'yolov8n.pt', device: str = 'auto'):
        # Will automatically download to current directory or use existing if present
        self.model = YOLO(model_name)
        self._lock = threading.Lock()
        
        self.device = None
        if device.lower() in ('cuda', 'auto'):
            import torch
            if torch.cuda.is_available():
                self.device = 0
            else:
                self.device = 'cpu'
        else:
            self.device = 'cpu'

        # COCO classes: 2=car, 3=motorcycle, 5=bus, 7=truck
        self.vehicle_classes = [2, 3, 5, 7]

    def detect(self, image, conf=0.3):
        """Detect vehicles in a BGR image array.
        
        Returns:
            List of dicts: [{'box': [x1, y1, x2, y2], 'confidence': float, 'class_id': int, 'class_name': str}, ...]
        """
        detections = []
        # predict on the specified classes only to save processing if possible, or filter post-prediction
        with self._lock:
            results = self.model.predict(source=image, conf=conf, device=self.device, classes=self.vehicle_classes, verbose=False)
        
        for result in results:
            for box in result.boxes:
                x1, y1, x2, y2 = (int(v) for v in box.xyxy[0].tolist())
                class_id = int(box.cls[0])
                confidence = float(box.conf[0])
                class_name = self.model.names[class_id]
                
                detections.append({
                    'box': [x1, y1, x2, y2],
                    'confidence': confidence,
                    'class_id': class_id,
                    'class_name': class_name
                })
                
        return detections
