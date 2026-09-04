"""License plate detection + OCR pipeline.

Loads the fine-tuned YOLOv8 detector, crops each detected plate, enhances the
crop for small-text legibility, and reads it with EasyOCR.
"""
import re
import sys
from pathlib import Path

import cv2
import easyocr
import numpy as np
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = BASE_DIR / 'models' / 'best.pt'

PLATE_ALLOWLIST = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'

# Upscaling is what makes distant, low-resolution plates readable, but the
# denoise step is superlinear in pixel count: a full-frame box upscaled 3x
# reaches ~56 MPx and segfaults OpenCV. Cap the working area so a spurious
# oversized detection cannot take the process down.
UPSCALE_FACTOR = 3
MAX_PROCESSED_PIXELS = 2_000_000

# A close-up plate can fire several partially-overlapping boxes. Two boxes are
# treated as the same plate if they overlap by more than DEDUP_IOU relative to
# their union, or DEDUP_IOM relative to the smaller box - the latter catches a
# small box sitting largely inside a larger one, which IoU scores low.
DEDUP_IOU = 0.4
DEDUP_IOM = 0.5

# Indian plates carry an embossed "IND" next to the state code, which the OCR
# reads as a leading prefix. Strip it only when a plausible plate remains.
IND_PREFIX = 'IND'
MIN_LENGTH_AFTER_STRIP = 6

# Indian plates run LL-DD-XX-DDDD: two state letters, a two-digit RTO code, a
# one-to-three letter series, then four digits. OCR confuses glyphs that share
# a shape (O/0, I/1, Z/2), so a character of the wrong class in a known
# position is coerced. Only a coercion that yields a valid plate is kept, which
# leaves readings that already parse - and unusual layouts - untouched.
TO_DIGIT = str.maketrans({'O': '0', 'Q': '0', 'I': '1', 'L': '1', 'Z': '2',
                          'S': '5', 'G': '6', 'B': '8'})
TO_LETTER = str.maketrans({'0': 'O', '1': 'I', '2': 'Z', '5': 'S',
                           '6': 'G', '8': 'B'})
PLATE_FORMAT = re.compile(r'^[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}$')

STATE_CHARS = 2
RTO_CHARS = 2
NUMBER_CHARS = 4

# Coercion assumes OCR returned the right NUMBER of characters. When it does
# not, the layout is misaligned and a correct character can be coerced into a
# wrong one. Measured on real plate crops, every reading normalisation repaired
# scored at least 0.59 confidence, while the cases it corrupted sat below 0.47 -
# so low-confidence readings are left exactly as OCR returned them.
NORMALISE_MIN_CONFIDENCE = 0.5

# Indian plates are often stacked over two lines. OCR regions are grouped into
# rows when they overlap vertically by more than this fraction of the shorter
# region's height, so lines are read top-to-bottom rather than interleaved.
ROW_Y_OVERLAP = 0.4

# Padding the crop before reading was measured on real photo crops and cost
# 1.9pp of character accuracy: real plates sit among dealer bands, watermarks
# and the embossed "IND", and padding pulls that text into the reading. Left at
# zero, with the knobs kept so a higher-framing camera can re-enable them.
PAD_TOP_RATIO = 0.0
PAD_SIDE_RATIO = 0.0

# Loading the detector and the EasyOCR reader is expensive (the reader takes
# ~10s to spin up), so both are cached and shared across calls.
_model = None
_reader = None


def get_model():
    """Return the shared YOLO detector, loading it on first use."""
    global _model
    if _model is None:
        if not MODEL_PATH.exists():
            raise FileNotFoundError(f"Model not found at {MODEL_PATH}")
        _model = YOLO(str(MODEL_PATH))
    return _model


def get_reader():
    """Return the shared EasyOCR reader, loading it on first use."""
    global _reader
    if _reader is None:
        _reader = easyocr.Reader(['en'], gpu=False, verbose=False)
    return _reader


def _overlap_ratios(box_a, box_b):
    """Return (IoU, IoM) for two xyxy boxes.

    IoM is intersection over the *smaller* box's area, so a nested box scores
    high even when its IoU is dragged down by the size difference.
    """
    ix1, iy1 = max(box_a[0], box_b[0]), max(box_a[1], box_b[1])
    ix2, iy2 = min(box_a[2], box_b[2]), min(box_a[3], box_b[3])

    intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if not intersection:
        return 0.0, 0.0

    area_a = (box_a[2] - box_a[0]) * (box_a[3] - box_a[1])
    area_b = (box_b[2] - box_b[0]) * (box_b[3] - box_b[1])
    union = area_a + area_b - intersection

    return intersection / union, intersection / min(area_a, area_b)


def deduplicate_boxes(boxes):
    """Collapse boxes covering one plate, keeping the most confident of each.

    `boxes` is a list of (bbox, confidence) pairs; the same shape comes back.

    Greedy NMS suppresses pairwise and so leaves chains intact: a box that
    overlaps a suppressed neighbour heavily, but the surviving box only
    slightly, slips through. Boxes are therefore grouped transitively via
    union-find, letting a chain of partial overlaps resolve to a single plate.
    """
    parent = list(range(len(boxes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]  # path compression
            i = parent[i]
        return i

    def union(i, j):
        root_i, root_j = find(i), find(j)
        if root_i != root_j:
            parent[root_j] = root_i

    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            iou, iom = _overlap_ratios(boxes[i][0], boxes[j][0])
            if iou > DEDUP_IOU or iom > DEDUP_IOM:
                union(i, j)

    # Keep the highest-confidence box from each group.
    winners = {}
    for i, (_, confidence) in enumerate(boxes):
        root = find(i)
        if root not in winners or confidence > boxes[winners[root]][1]:
            winners[root] = i

    return [boxes[i] for i in sorted(winners.values())]


def strip_ind_prefix(plate_no):
    """Drop the embossed "IND" country prefix from a plate reading.

    Only a leading occurrence is removed, and only when what remains is still
    long enough to be a plate, so an "IND" inside valid plate text survives.
    """
    if not plate_no.startswith(IND_PREFIX):
        return plate_no

    remainder = plate_no[len(IND_PREFIX):]
    return remainder if len(remainder) >= MIN_LENGTH_AFTER_STRIP else plate_no


def pad_box(box, width, height):
    """Expand a detection box for reading, favouring the top, clamped to frame."""
    x1, y1, x2, y2 = box
    box_w, box_h = x2 - x1, y2 - y1

    return [
        max(0, int(x1 - box_w * PAD_SIDE_RATIO)),
        max(0, int(y1 - box_h * PAD_TOP_RATIO)),
        min(width, int(x2 + box_w * PAD_SIDE_RATIO)),
        min(height, int(y2 + box_h * PAD_SIDE_RATIO)),
    ]


def normalise_plate(plate_no):
    """Fix glyph confusions using the known plate layout.

    Returns the reading unchanged unless coercing wrong-class characters
    produces a valid plate, so a correct reading is never mangled.
    """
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


def preprocess_crop(crop):
    """Upscale, grayscale, contrast-equalise and denoise a plate crop."""
    height, width = crop.shape[:2]

    scale = min(UPSCALE_FACTOR, (MAX_PROCESSED_PIXELS / (width * height)) ** 0.5)
    if scale != 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale,
                          interpolation=cv2.INTER_CUBIC)

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    equalised = clahe.apply(gray)

    return cv2.fastNlMeansDenoising(equalised, None, 10, 7, 21)


def group_into_rows(regions):
    """Group OCR regions into text rows by vertical overlap.

    Sorting purely left-to-right interleaves the two lines of a stacked plate
    ("KA 00" over "AP 8933" reads as "KAAP008933"), so regions are first
    bucketed into rows that overlap vertically.
    """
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


def read_plate(crop):
    """OCR a preprocessed crop, returning (plate_no, ocr_confidence).

    EasyOCR splits a plate into several regions - across lines as well as
    within them - so regions are grouped into rows, then read top-to-bottom
    and left-to-right within each row.
    """
    results = get_reader().readtext(crop, allowlist=PLATE_ALLOWLIST)
    if not results:
        return '', 0.0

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
        for row in sorted(group_into_rows(regions), key=lambda r: r['y1'])
        for region in sorted(row['regions'], key=lambda r: r['x1'])
    ]

    text = ''.join(region['text'] for region in ordered)
    plate_no = ''.join(ch for ch in text.upper() if ch.isalnum())
    ocr_confidence = float(np.mean([r['confidence'] for r in ordered]))

    plate_no = strip_ind_prefix(plate_no)
    if ocr_confidence >= NORMALISE_MIN_CONFIDENCE:
        plate_no = normalise_plate(plate_no)

    return plate_no, ocr_confidence


def process_frame(image, conf=0.25):
    """Detect and read every plate in a BGR image array.

    Returns a list of {plate_no, confidence, ocr_confidence, bbox} dicts.
    """
    height, width = image.shape[:2]

    boxes = []
    for result in get_model().predict(source=image, conf=conf, verbose=False):
        for box in result.boxes:
            x1, y1, x2, y2 = (int(v) for v in box.xyxy[0].tolist())

            # Clamp to the frame so a box touching the edge still crops cleanly.
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(width, x2), min(height, y2)
            # Degenerate boxes cannot be resized or read.
            if x2 - x1 < 2 or y2 - y1 < 2:
                continue

            boxes.append(([x1, y1, x2, y2], float(box.conf[0])))

    # Deduplicate before reading, so each plate is OCR'd once.
    detections = []
    for box, confidence in deduplicate_boxes(boxes):
        # Read from a padded crop, but report the detector's own box.
        px1, py1, px2, py2 = pad_box(box, width, height)
        plate_no, ocr_confidence = read_plate(
            preprocess_crop(image[py1:py2, px1:px2])
        )

        detections.append({
            'plate_no': plate_no,
            'confidence': round(confidence, 4),
            'ocr_confidence': round(ocr_confidence, 4),
            'bbox': box,
        })

    return detections


def process_image(image_path, conf=0.25):
    """Detect and read every plate in an image file."""
    image = cv2.imread(str(image_path))
    if image is None:
        raise ValueError(f"Could not read image at {image_path}")
    return process_frame(image, conf=conf)


if __name__ == '__main__':
    import json

    if len(sys.argv) < 2:
        print("Usage: python ocr_pipeline.py <image_path>")
        sys.exit(1)

    print(json.dumps(process_image(sys.argv[1]), indent=2))
