"""FastAPI service exposing the license plate detection + OCR pipeline."""
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, File, HTTPException, Query, UploadFile

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / 'scripts'))

from ocr_pipeline import get_model, get_reader, process_frame  # noqa: E402

VEHICLE_TYPE = 'car'


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Warm the detector and OCR reader up front so the first request does not
    # pay the ~10s load cost.
    get_model()
    get_reader()
    yield


app = FastAPI(title='ANPR ML Module', version='1.0.0', lifespan=lifespan)


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.post('/ml/process-frame')
async def process_frame_endpoint(
    file: UploadFile = File(...),
    camera_id: str = Query('CAM_01'),
):
    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail='Empty file uploaded')

    image = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(status_code=400, detail='Could not decode image')

    timestamp = datetime.now(timezone.utc).isoformat()

    detections = [
        {
            'camera_id': camera_id,
            'timestamp': timestamp,
            'plate_no': det['plate_no'],
            'confidence': det['confidence'],
            'ocr_confidence': det['ocr_confidence'],
            'bbox': det['bbox'],
            'vehicle_type': VEHICLE_TYPE,
        }
        for det in process_frame(image)
    ]

    return {'camera_id': camera_id, 'detections': detections}
