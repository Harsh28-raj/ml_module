import re
import easyocr
import numpy as np
from app.ml.preprocessing import preprocess_crop

PLATE_ALLOWLIST = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
IND_PREFIX = 'IND'
MIN_LENGTH_AFTER_STRIP = 6

TO_DIGIT = str.maketrans({'O': '0', 'Q': '0', 'I': '1', 'L': '1', 'Z': '2',
                          'S': '5', 'G': '6', 'B': '8'})
TO_LETTER = str.maketrans({'0': 'O', '1': 'I', '2': 'Z', '5': 'S',
                           '6': 'G', '8': 'B'})
PLATE_FORMAT = re.compile(r'^[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}$')

STATE_CHARS = 2
RTO_CHARS = 2
NUMBER_CHARS = 4

NORMALISE_MIN_CONFIDENCE = 0.5
ROW_Y_OVERLAP = 0.4

class PlateOCR:
    def __init__(self, device: str = 'auto'):
        # Determine whether to use GPU for EasyOCR based on configuration
        use_gpu = False
        if device.lower() in ('cuda', 'auto'):
            # In auto, let easyocr try GPU, or we can explicitly pass True if CUDA is available.
            # We'll rely on torch check outside or pass True. EasyOCR will fallback gracefully if properly configured,
            # but setting True tries to use GPU.
            import torch
            if torch.cuda.is_available():
                use_gpu = True

        self.reader = easyocr.Reader(['en'], gpu=use_gpu, verbose=False)

    def strip_ind_prefix(self, plate_no: str) -> str:
        """Drop the embossed "IND" country prefix from a plate reading."""
        if not plate_no.startswith(IND_PREFIX):
            return plate_no
        remainder = plate_no[len(IND_PREFIX):]
        return remainder if len(remainder) >= MIN_LENGTH_AFTER_STRIP else plate_no

    def normalise_plate(self, plate_no: str) -> str:
        """Fix glyph confusions using the known plate layout."""
        if PLATE_FORMAT.match(plate_no):
            return plate_no

        series = len(plate_no) - (STATE_CHARS + RTO_CHARS + NUMBER_CHARS)
        if not 1 <= series <= 3:
            return plate_no

        rto_end = STATE_CHARS + RTO_CHARS
        series_end = rto_end + series
        candidate = (
            plate_no[:STATE_CHARS].translate(TO_LETTER)
            + plate_no[STATE_CHARS:rto_end].translate(TO_DIGIT)
            + plate_no[rto_end:series_end].translate(TO_LETTER)
            + plate_no[series_end:].translate(TO_DIGIT)
        )

        return candidate if PLATE_FORMAT.match(candidate) else plate_no

    def group_into_rows(self, regions: list) -> list:
        """Group OCR regions into text rows by vertical overlap."""
        rows = []
        for region in sorted(regions, key=lambda r: r['y1']):
            height = region['y2'] - region['y1']
            for row in rows:
                overlap = min(row['y2'], region['y2']) - max(row['y1'], region['y1'])
                shorter = min(row['y2'] - row['y1'], height)
                if shorter > 0 and overlap / shorter > ROW_Y_OVERLAP:
                    row['regions'].append(region)
                    row['y1'] = min(row['y1'], region['y1'])
                    row['y2'] = max(row['y2'], region['y2'])
                    break
            else:
                rows.append({'y1': region['y1'], 'y2': region['y2'],
                             'regions': [region]})
        return rows

    def read_crop(self, crop: np.ndarray) -> tuple[str | None, float | None]:
        """OCR a preprocessed crop, returning (plate_no, ocr_confidence)."""
        results = self.reader.readtext(crop, allowlist=PLATE_ALLOWLIST)
        if not results:
            return None, None

        regions = [
            {
                'text': text,
                'confidence': confidence,
                'x1': min(point[0] for point in polygon),
                'y1': min(point[1] for point in polygon),
                'y2': max(point[1] for point in polygon),
            }
            for polygon, text, confidence in results
        ]

        ordered = [
            region
            for row in sorted(self.group_into_rows(regions), key=lambda r: r['y1'])
            for region in sorted(row['regions'], key=lambda r: r['x1'])
        ]

        text = ''.join(region['text'] for region in ordered)
        plate_no = ''.join(ch for ch in text.upper() if ch.isalnum())
        
        if not plate_no:
            return None, None
            
        ocr_confidence = float(np.mean([r['confidence'] for r in ordered]))

        plate_no = self.strip_ind_prefix(plate_no)
        if ocr_confidence >= NORMALISE_MIN_CONFIDENCE:
            plate_no = self.normalise_plate(plate_no)

        return plate_no, ocr_confidence
