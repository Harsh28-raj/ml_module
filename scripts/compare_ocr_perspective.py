"""Compare the same OCR reader with perspective correction off/on.

python -m scripts.compare_ocr_perspective --synthetic-smoke
python -m scripts.compare_ocr_perspective --images outputs/review_dataset --labels outputs/review_dataset/labels.json
Synthetic cases check mechanics only; they do not establish camera accuracy.
"""
import argparse
import json
from pathlib import Path
import statistics
import time
import tempfile

from scripts.benchmark_current_ocr import load_cases


def synthetic_cases(root):
    import cv2
    import numpy as np
    root.mkdir(parents=True, exist_ok=True)
    cases = []
    for number, plate in enumerate(['KA03AB1234', 'DL03CA4567', 'HR26DQ5551']):
        image = np.full((90, 340, 3), 245, dtype=np.uint8)
        cv2.rectangle(image, (1, 1), (338, 88), (20, 20, 20), 2)
        cv2.putText(image, plate, (12, 61), cv2.FONT_HERSHEY_SIMPLEX, 1.35, (10, 10, 10), 2)
        for view, target in [('straight', None), ('tilted', [[15, 35], [359, 10], [345, 118], [22, 115]])]:
            if target is not None:
                source = np.float32([[0, 0], [339, 0], [339, 89], [0, 89]])
                warped = cv2.warpPerspective(image, cv2.getPerspectiveTransform(source, np.float32(target)), (380, 130))
            else:
                warped = image
            filename = f'synthetic_{number}_{view}.png'
            cv2.imwrite(str(root / filename), warped)
            cases.append({'file': filename, 'plate': plate, 'group': f'synthetic_{number}'})
    cv2.imwrite(str(root / 'blank.png'), np.full((90, 340, 3), 245, dtype=np.uint8))
    cases.append({'file': 'blank.png', 'plate': '', 'group': 'blank'})
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path)
    parser.add_argument('--labels', type=Path)
    parser.add_argument('--synthetic-smoke', action='store_true')
    parser.add_argument('--output', type=Path, default=Path('outputs/perspective/comparison.json'))
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output already exists; choose a new --output path')
    excluded = 0
    temporary = None
    if args.synthetic_smoke:
        if args.images or args.labels:
            parser.error('Use --synthetic-smoke alone or supply --images and --labels')
        temporary = tempfile.TemporaryDirectory(prefix='ocr-perspective-')
        root = Path(temporary.name)
        cases = synthetic_cases(root)
    else:
        if not args.images or not args.labels:
            parser.error('Supply --images and --labels, or use --synthetic-smoke')
        root = args.images
        try:
            cases, excluded = load_cases(args.labels, root)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    root = root.resolve()
    if not cases:
        parser.error('No verified labels; cannot produce an accuracy score')
    for case in cases:
        path = (root / case['file']).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            parser.error(f'Missing image or path outside image root: {case["file"]}')

    import cv2
    from app.config import settings
    from app.ml.ocr import PlateOCR
    from app.ml.ocr_metrics import summarize
    from app.ml.preprocessing import rectify_plate
    reader = PlateOCR(settings.DEVICE, perspective_enabled=False)
    results = {'baseline': [], 'perspective': []}
    eligible = 0
    preview = args.output.parent / (args.output.name + '.previews')
    preview_created = False
    for case in cases:
        image = cv2.imread(str(root / case['file']))
        if image is None:
            raise ValueError(f'Unreadable image: {case["file"]}')
        rectified = rectify_plate(image)
        eligible += int(rectified is not None)
        if rectified is not None:
            if not preview_created:
                preview.mkdir(parents=True, exist_ok=False)
                preview_created = True
            # Index-based names avoid user-controlled output paths.
            cv2.imwrite(str(preview / f'{len(results["baseline"]):04d}.jpg'), rectified)
        for mode, enabled in [('baseline', False), ('perspective', True)]:
            reader.perspective_enabled = enabled
            started = time.perf_counter()
            text, confidence = reader.read_crop(image)
            prediction = text if text and reader.is_valid_pattern(text) and (confidence or 0) >= 0.4 else ''
            results[mode].append({**case, 'prediction': prediction, 'raw_prediction': text,
                                  'confidence': confidence, 'latency_ms': (time.perf_counter() - started) * 1000})
        print(f'{case["file"]}: {results["baseline"][-1]["prediction"]!r} -> {results["perspective"][-1]["prediction"]!r}', flush=True)
    summaries = {mode: {**summarize(rows), 'mean_latency_ms': statistics.mean(r['latency_ms'] for r in rows)}
                 for mode, rows in results.items()}
    improved = sum(a['prediction'] != a['plate'] and b['prediction'] == b['plate']
                   for a, b in zip(results['baseline'], results['perspective']))
    regressed = sum(a['prediction'] == a['plate'] and b['prediction'] != b['plate']
                    for a, b in zip(results['baseline'], results['perspective']))
    report = {'scope': 'synthetic smoke test only' if args.synthetic_smoke else 'supplied labeled crop collection',
              'excluded_unlabeled_count': excluded, 'geometry_candidates': eligible, 'improved_cases': improved, 'regressed_cases': regressed,
              'summaries': summaries, 'results': results,
              'activation': 'No configuration or model weights changed by this comparison.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
    print(json.dumps({key: value for key, value in report.items() if key != 'results'}, indent=2))


if __name__ == '__main__':
    main()
