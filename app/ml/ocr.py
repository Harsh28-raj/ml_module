import re
import easyocr
import numpy as np
import threading
import cv2
from app.ml.preprocessing import preprocess_crop, rectify_plate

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
    def __init__(self, device: str = 'auto', perspective_enabled: bool | None = None):
        from app.config import settings
        self.perspective_enabled = settings.OCR_PERSPECTIVE_ENABLED if perspective_enabled is None else perspective_enabled
        self._lock = threading.Lock()
        use_gpu = False
        if device.lower() in ('cuda', 'auto'):
            import torch
            if torch.cuda.is_available():
                use_gpu = True

        self.reader = easyocr.Reader(['en'], gpu=use_gpu, verbose=False)
        # Keep character evidence from this reader only (never patch EasyOCR globals).
        # Its public text result alone discards the D/O/Q alternatives behind a '0'.
        self._decoder = self.reader.converter.decode_beamsearch
        self._character_evidence = []
        self.reader.converter.decode_beamsearch = self._capture_decode

    def _capture_decode(self, matrices, beamWidth=5):
        texts = self._decoder(matrices, beamWidth=beamWidth)
        self._character_evidence.extend(zip(texts, matrices.copy()))
        return texts

    def _resolve_character_evidence(self, raw_text, probabilities, characters):
        """Resolve impossible digits in letter positions from model alternatives.

        Do not replace a valid letter, insert missing characters, or force a plate
        from a dictionary. Only use aligned CTC runs and confusable alternatives.
        The returned multiplier reflects ambiguity *within* those alternatives;
        this is a format-conditioned OCR score, not calibrated accuracy.
        """
        normalized = self.normalise_plate(raw_text)
        if self.is_valid_pattern(raw_text) or not self.is_valid_pattern(normalized):
            return raw_text, 1.0
        indices = probabilities.argmax(axis=1)
        runs = []
        previous = 0
        for index, character_id in enumerate(indices):
            if character_id and character_id != previous:
                runs.append([characters[character_id], [probabilities[index]]])
            elif character_id and runs:
                runs[-1][1].append(probabilities[index])
            previous = character_id
        if ''.join(run[0] for run in runs) != raw_text:
            # Beam search changed the alignment. Never apply position guesses to it.
            return raw_text, 0.0 if any(c.isdigit() and n.isalpha() for c, n in zip(raw_text, normalized)) else 1.0
        confusions = {'0': 'DOQ', '1': 'ILT', '2': 'Z', '3': 'B', '4': 'A',
                      '5': 'S', '6': 'G', '8': 'B'}
        corrected = list(raw_text)
        ambiguity = 1.0
        for position, (original, expected) in enumerate(zip(raw_text, normalized)):
            if not (original.isdigit() and expected.isalpha() and original in confusions):
                continue
            evidence = np.mean(runs[position][1], axis=0)
            options = {c: float(evidence[characters.index(c)]) for c in confusions[original] if c in characters}
            if not options or sum(options.values()) <= 0:
                return raw_text, 0.0
            chosen = max(options, key=options.get)
            share = options[chosen] / sum(options.values())
            if share < 0.6:
                return raw_text, 0.0
            corrected[position] = chosen
            ambiguity = min(ambiguity, share)
        return ''.join(corrected), ambiguity

    def _read_variant(self, image):
        self._character_evidence.clear()
        results = self.reader.readtext(image, allowlist=PLATE_ALLOWLIST, decoder='beamsearch')
        resolved = []
        for polygon, raw_text, confidence in results:
            matching = [matrix for text, matrix in self._character_evidence if text == raw_text]
            if matching:
                # EasyOCR may retry low-contrast regions. Use the least ambiguous
                # available alignment; all still retain the original result score.
                choices = [self._resolve_character_evidence(raw_text, matrix, self.reader.converter.character)
                           for matrix in matching]
                text, multiplier = max(choices, key=lambda choice: choice[1])
                resolved.append((polygon, text, confidence * multiplier))
            else:
                resolved.append((polygon, raw_text, confidence))
        self._character_evidence.clear()
        return self._parse_results(resolved)

    def strip_ind_prefix(self, plate_no: str) -> str:
        """Drop embossed country prefixes like IND / 1ND and separator artifacts."""
        if not plate_no:
            return plate_no
        
        # Common prefix variations
        for pfx in ('IND', '1ND'):
            if plate_no.startswith(pfx) and len(plate_no) - len(pfx) >= MIN_LENGTH_AFTER_STRIP:
                plate_no = plate_no[len(pfx):]
                break

        # Remove separator vertical line / bar artifacts before the last 4 digits
        # e.g. DLJCABI1234 -> DLJCAB1234
        # Letters before the numeric suffix may belong to the registration.
        # Never delete them based on their visual resemblance to a separator.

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
        with self._lock:
            return self._read_crop(crop)

    def _read_crop(self, crop: np.ndarray) -> tuple[str | None, float | None]:
        """Compare a gentle resize with enhancement, preserving character evidence."""
        if crop is None or crop.size == 0:
            return None, None

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        h, w = gray.shape
        scale = min(max(1.0, 96.0 / h), (2_000_000 / (w * h)) ** 0.5)
        gray = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))),
                          interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
        candidates = [self._read_variant(gray), self._read_variant(preprocess_crop(crop))]
        if not any(text and self.is_valid_pattern(text) and (score or 0) >= 0.6 for text, score in candidates):
            candidates.append(self._read_variant(crop))
        if getattr(self, 'perspective_enabled', False):
            rectified = rectify_plate(crop)
            if rectified is not None:
                candidates.append(self._read_variant(preprocess_crop(rectified)))
        # Prefer a complete registration to a high-confidence fragment such as '8031'.
        return max(candidates, key=lambda result: (
            bool(result[0] and self.is_valid_pattern(result[0]) and (result[1] or 0) >= NORMALISE_MIN_CONFIDENCE),
            result[1] or 0,
        ))

