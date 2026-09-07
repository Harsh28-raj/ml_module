import re
import easyocr
import numpy as np
from app.ml.preprocessing import preprocess_crop

PLATE_ALLOWLIST = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
IND_PREFIX = 'IND'
MIN_LENGTH_AFTER_STRIP = 6

TO_DIGIT = str.maketrans({'O': '0', 'Q': '0', 'D': '0', 'I': '1', 'L': '1', 'T': '1',
                          'Z': '2', 'J': '3', 'A': '4', 'S': '5', 'G': '6', 'B': '8'})
TO_LETTER = str.maketrans({'0': 'O', '1': 'I', '2': 'Z', '3': 'B', '4': 'A', '5': 'S',
                           '6': 'G', '8': 'B'})

STANDARD_PATTERNS = [
    re.compile(r'^[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}$'),  # Standard 10-11 chars: DL03CA1234, HR26DQ5551
    re.compile(r'^[A-Z]{2}\d{1}[A-Z]{1,3}\d{4}$'),  # 9 chars with 1-digit RTO: DL3CAB1234, DL8CAB1234
    re.compile(r'^[A-Z]{2}\d{1,2}\d{4}$'),           # Vintage/Simple 7-8 chars: DL31234, HR261234
    re.compile(r'^\d{2}BH\d{4}[A-Z]{1,2}$')          # Bharat series: 22BH1234AA
]

STATE_FIXES = {
    '0L': 'DL', '1L': 'DL', 'D1': 'DL', 'D7': 'DL', 'DI': 'DL', 'OL': 'DL',
    'H8': 'HR', 'HA': 'HR', 'H1': 'HR', 'M8': 'MH', 'MB': 'MH', 'U8': 'UP',
    'UB': 'UP', 'U1': 'UP', 'K4': 'KA', 'T4': 'TN', '7N': 'TN', 'P8': 'PB',
    '8R': 'BR', '8H': 'BH', 'G1': 'GJ', 'R1': 'RJ', 'R7': 'RJ'
}

NORMALISE_MIN_CONFIDENCE = 0.35
ROW_Y_OVERLAP = 0.4

class PlateOCR:
    def __init__(self, device: str = 'auto'):
        use_gpu = False
        if device.lower() in ('cuda', 'auto'):
            import torch
            if torch.cuda.is_available():
                use_gpu = True

        self.reader = easyocr.Reader(['en'], gpu=use_gpu, verbose=False)

    def strip_ind_prefix(self, plate_no: str) -> str:
        """Drop embossed country prefixes like IND / 1ND and separator artifacts."""
        if not plate_no:
            return plate_no
        
        # Common prefix variations
        for pfx in ('IND', '1ND', 'IND1', 'IND0', 'IN'):
            if plate_no.startswith(pfx) and len(plate_no) - len(pfx) >= MIN_LENGTH_AFTER_STRIP:
                plate_no = plate_no[len(pfx):]
                break

        # Remove separator vertical line / bar artifacts before the last 4 digits
        # e.g. DLJCABI1234 -> DLJCAB1234
        m = re.match(r'^([A-Z0-9]{4,7})[I1TO](\d{4})$', plate_no)
        if m:
            plate_no = m.group(1) + m.group(2)

        return plate_no

    def is_valid_pattern(self, text: str) -> bool:
        return any(p.match(text) for p in STANDARD_PATTERNS)

    def normalise_plate(self, plate_no: str) -> str:
        """Fix glyph confusions using Indian license plate syntax rules."""
        if not plate_no:
            return plate_no

        clean = re.sub(r'[^A-Z0-9]', '', plate_no.upper())
        if self.is_valid_pattern(clean):
            return clean

        n = len(clean)
        if n < 6 or n > 12:
            return clean

        chars = list(clean)

        # 1. Bharat series (e.g. 22BH1234AA)
        if n >= 9 and ''.join(chars[2:4]) in ('BH', '8H', '81', 'B1'):
            chars[0] = chars[0].translate(TO_DIGIT)
            chars[1] = chars[1].translate(TO_DIGIT)
            chars[2] = 'B'
            chars[3] = 'H'
            for i in range(4, 8):
                chars[i] = chars[i].translate(TO_DIGIT)
            for i in range(8, n):
                chars[i] = chars[i].translate(TO_LETTER)
            cand = ''.join(chars)
            if self.is_valid_pattern(cand):
                return cand

        # 2. State Code (First 2 chars must be letters)
        st = ''.join(chars[:2])
        if st in STATE_FIXES:
            chars[0], chars[1] = STATE_FIXES[st][0], STATE_FIXES[st][1]
        else:
            chars[0] = chars[0].translate(TO_LETTER)
            chars[1] = chars[1].translate(TO_LETTER)
            st_cand = ''.join(chars[:2])
            if st_cand in STATE_FIXES:
                chars[0], chars[1] = STATE_FIXES[st_cand][0], STATE_FIXES[st_cand][1]

        # 3. Last 4 chars must be Digits
        if n >= 7:
            for i in range(n - 4, n):
                chars[i] = chars[i].translate(TO_DIGIT)

        # 4. Middle section (RTO + Series)
        middle_len = n - 2 - 4
        if middle_len == 3:
            # e.g. DL 3 CA 1234 or UP 16 B 1234
            if chars[3].isalpha() and chars[3] not in ('B', 'O', 'I', 'Z', 'S'):
                # 1-digit RTO + 2-letter series
                chars[2] = '3' if chars[2] in ('J', '3') else chars[2].translate(TO_DIGIT)
                chars[3] = chars[3].translate(TO_LETTER)
                chars[4] = chars[4].translate(TO_LETTER)
            elif chars[2].isdigit() and chars[3].isdigit():
                # 2-digit RTO + 1-letter series
                chars[4] = chars[4].translate(TO_LETTER)
            else:
                chars[2] = '3' if chars[2] in ('B', 'J') else chars[2].translate(TO_DIGIT)
                chars[3] = chars[3].translate(TO_LETTER)
                chars[4] = chars[4].translate(TO_LETTER)
        elif middle_len == 4:
            # 2-digit RTO + 2-letter series (e.g. DL 03 CA 1234, HR 26 DQ 5551)
            chars[2] = chars[2].translate(TO_DIGIT)
            chars[3] = chars[3].translate(TO_DIGIT)
            chars[4] = chars[4].translate(TO_LETTER)
            chars[5] = chars[5].translate(TO_LETTER)
        elif middle_len == 5:
            # 2-digit RTO + 3-letter series
            chars[2] = chars[2].translate(TO_DIGIT)
            chars[3] = chars[3].translate(TO_DIGIT)
            chars[4] = chars[4].translate(TO_LETTER)
            chars[5] = chars[5].translate(TO_LETTER)
            chars[6] = chars[6].translate(TO_LETTER)

        candidate = ''.join(chars)
        return candidate if self.is_valid_pattern(candidate) else clean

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

    def _parse_results(self, results: list) -> tuple[str | None, float | None]:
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

    def read_crop(self, crop: np.ndarray) -> tuple[str | None, float | None]:
        """
        Dual-pass OCR:
        1. Run on preprocessed/enhanced crop.
        2. If low confidence or empty, fall back to raw crop.
        """
        if crop is None or crop.size == 0:
            return None, None

        # Pass 1: Enhanced
        processed = preprocess_crop(crop)
        results = self.reader.readtext(processed, allowlist=PLATE_ALLOWLIST)
        plate_no, conf = self._parse_results(results)

        # Pass 2: Fallback on raw crop if needed
        if not plate_no or (conf is not None and conf < 0.6):
            raw_results = self.reader.readtext(crop, allowlist=PLATE_ALLOWLIST)
            raw_plate, raw_conf = self._parse_results(raw_results)
            if raw_plate and (conf is None or (raw_conf is not None and raw_conf > conf)):
                plate_no, conf = raw_plate, raw_conf

        return plate_no, conf

