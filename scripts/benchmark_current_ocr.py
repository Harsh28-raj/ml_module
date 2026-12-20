"""Evaluate current plate detection + OCR on labeled single-plate crops.

Run from the repository root: python -m scripts.benchmark_current_ocr --images PATH
This measures the plate-reading stage, not vehicle detection or video tracking.
"""
import argparse
import json
from pathlib import Path


def load_cases(labels: Path, image_root: Path):
    """Validate a manifest and distinguish unknown labels from verified negatives."""
    manifest = json.loads(labels.read_text(encoding='utf-8'))
    rows = manifest.get('images') if isinstance(manifest, dict) else None
    if not isinstance(rows, list):
        raise ValueError('Manifest must contain an images array')
    root = image_root.resolve()
    cases, paths = [], set()
    excluded = 0
    for row in rows:
        if not isinstance(row, dict) or 'plate' not in row:
            raise ValueError('Each entry must explicitly contain a plate label or null')
        label = row['plate']
        if label is None:
            excluded += 1
            continue
        if not isinstance(label, str) or (label and (not label.isascii() or not label.isalnum() or label != label.upper())):
            raise ValueError('Plate labels must be uppercase ASCII letters/digits, an empty verified negative, or null')
        name = row.get('file')
        if not isinstance(name, str) or not name:
            raise ValueError('Each labeled entry needs an image path')
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError('A labeled image is missing or outside the image directory')
        if path in paths:
            raise ValueError('The same image path appears more than once')
        paths.add(path)
        cases.append(row)
    if not cases:
        raise ValueError('No labeled examples; no score produced')
    return cases, excluded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path, required=True)
    parser.add_argument('--labels', type=Path, required=True,
                        help='explicit reviewed manifest; historical labels are not independently verified')
    parser.add_argument('--output', type=Path, default=Path('outputs/current_ocr.json'))
    parser.add_argument('--stage', choices=['plate-detection', 'ocr'], default='plate-detection',
                        help='ocr evaluates already cropped plates; plate-detection also runs the detector')
    args = parser.parse_args()
    try:
        cases, excluded = load_cases(args.labels, args.images)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.output.exists():
        parser.error('Output already exists; choose a new --output path to preserve the previous report')

    import cv2
    from app.config import settings
    from app.ml.pipeline import MLPipeline
    from app.ml.plate_detector import PlateDetector
    from app.ml.ocr import PlateOCR

    # Reuse the current production plate-reading method without loading unrelated models.
    pipeline = MLPipeline.__new__(MLPipeline)
    if args.stage == 'plate-detection':
        pipeline.plate_detector = PlateDetector(settings.YOLO_MODEL_PATH, settings.DEVICE)
    pipeline.ocr_enabled = True
    pipeline.ocr = PlateOCR(settings.DEVICE)
    results = []
    for case in cases:
        image = cv2.imread(str(args.images / case['file']))
        if image is None:
            parser.error(f'Unreadable image: {case["file"]}')
        import time
        started = time.perf_counter()
        if args.stage == 'ocr':
            text, confidence = pipeline.ocr.read_crop(image)
            observation = {'ocr_text': text, 'ocr_confidence': confidence}
        else:
            observation = pipeline.extract_plate_observation(image, 0, 0) or {}
        text = observation.get('ocr_text') or ''
        confidence = observation.get('ocr_confidence') or 0
        prediction = text if pipeline.ocr.is_valid_pattern(text) and confidence >= 0.4 else ''
        results.append({**case, 'prediction': prediction,
                        'raw_prediction': text,
                        'latency_ms': (time.perf_counter() - started) * 1000,
                        'exact_match': prediction == case['plate'],
                        'confidence': observation.get('ocr_confidence')})
    from app.ml.ocr_metrics import summarize
    import statistics
    report = {'stage': args.stage, 'excluded_unlabeled_count': excluded,
              'scope': 'single image; not video consensus or field accuracy', **summarize(results),
              'mean_latency_ms': statistics.mean(r['latency_ms'] for r in results),
              'results': results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open('x', encoding='utf-8') as output:
            json.dump(report, output, indent=2)
    except FileExistsError:
        parser.error('Output already exists; choose a new --output path')
    print(json.dumps({key: value for key, value in report.items() if key != 'results'}, indent=2))
    print(f'Report: {args.output}')


if __name__ == '__main__':
    main()
