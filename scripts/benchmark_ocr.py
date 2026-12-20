"""Score the OCR pipeline against an unverified historical benchmark.

The eye-transcribed labels are not independently verified. Results are not
evidence of current accuracy or improvement; use reviewed held-out data.

    python scripts/benchmark_ocr.py            # the numbers
    python scripts/benchmark_ocr.py --detail   # plus every reading, misses first

Readings go through `process_frame`, the same entry point the API calls. That
matters: feeding the crop straight to `read_plate` skips the detector's own
re-crop and scores several points higher, which makes a preprocessing change
look like an improvement it is not.
"""
import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / 'scripts'))

GROUND_TRUTH = BASE_DIR / 'benchmark' / 'ground_truth.json'

# The benchmark images live in datasets/, which is excluded from the repo for
# size. A fresh clone therefore has the ground truth but not the pixels.
IMAGE_DIR = BASE_DIR / 'datasets' / 'yolo_ready' / 'test' / 'images'


def edit_distance(a, b):
    """Levenshtein distance between two strings."""
    previous = list(range(len(b) + 1))

    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(previous[j] + 1,          # deletion
                               current[j - 1] + 1,       # insertion
                               previous[j - 1] + (char_a != char_b)))
        previous = current

    return previous[-1]


def character_accuracy(truth, reading):
    """Fraction of `truth` recovered, as 1 - edits/len(truth), floored at 0.

    Edit distance rather than position-wise comparison, because the common
    failure is a dropped or invented character: that shifts every character
    after it, which a positional score would count as a total miss.
    """
    return max(0.0, 1 - edit_distance(truth, reading) / len(truth))


def load_cases():
    """Return the scorable (file, plate) pairs from the ground truth."""
    if not GROUND_TRUTH.exists():
        raise SystemExit(f"Ground truth not found at {GROUND_TRUTH}")

    document = json.loads(GROUND_TRUTH.read_text(encoding='utf-8'))
    return [(entry['file'], entry['plate'])
            for entry in document['images'] if entry['plate']]


def read_plate_from(path):
    """Return the best reading for an image, or '' when nothing is detected.

    The benchmark images are single-plate crops, so the highest-confidence
    detection is the one being scored.
    """
    import cv2
    from ocr_pipeline import process_frame

    image = cv2.imread(str(path))
    if image is None:
        raise SystemExit(f"Could not read image at {path}")

    detections = process_frame(image)
    if not detections:
        return '', 0.0

    best = max(detections, key=lambda d: d['confidence'])
    return best['plate_no'], best['ocr_confidence']


def run(detail=False):
    cases = load_cases()

    if not IMAGE_DIR.exists():
        raise SystemExit(
            f"Benchmark images not found at {IMAGE_DIR}.\n"
            "datasets/ is excluded from the repo for size - restore the "
            "dataset before running the benchmark."
        )

    results = []
    for index, (name, truth) in enumerate(cases, 1):
        reading, confidence = read_plate_from(IMAGE_DIR / name)
        results.append({
            'file': name,
            'truth': truth,
            'reading': reading,
            'ocr_confidence': round(confidence, 4),
            'exact': reading == truth,
            'character_accuracy': round(character_accuracy(truth, reading), 4),
        })
        print(f"\r  {index}/{len(cases)}", end='', file=sys.stderr, flush=True)
    print(file=sys.stderr)

    exact = sum(r['exact'] for r in results)
    chars = sum(r['character_accuracy'] for r in results) / len(results)
    confidence = sum(r['ocr_confidence'] for r in results) / len(results)

    if detail:
        # Misses first: they are what a change is trying to move.
        print()
        for r in sorted(results, key=lambda r: (r['exact'], r['character_accuracy'])):
            mark = 'ok  ' if r['exact'] else '    '
            print(f"  {mark}{r['truth']:<12} -> {r['reading']:<24}"
                  f" char {r['character_accuracy']:.2f}  conf {r['ocr_confidence']:.2f}")

    print(f"\n  images scored        {len(results)}")
    print(f"  exact match          {exact}/{len(results)} ({exact / len(results) * 100:.1f}%)")
    print(f"  character accuracy   {chars * 100:.1f}%")
    print(f"  mean ocr_confidence  {confidence:.4f}")

    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--detail', action='store_true',
                        help='print every reading, misses first')
    parser.add_argument('--json', metavar='PATH',
                        help='also write per-image results to a JSON file')
    args = parser.parse_args()

    if args.json:
        try:
            output = Path(args.json).open('x', encoding='utf-8')
        except OSError as error:
            parser.error(f'Cannot create new report {args.json}: {error}')
        # Reserve the report before model work. A failed run can leave an empty
        # or partial file, which must be inspected before choosing a new path.
        with output:
            results = run(detail=args.detail)
            json.dump(results, output, indent=1)
            output.write('\n')
        print(f"  wrote {args.json}")
    else:
        run(detail=args.detail)


if __name__ == '__main__':
    main()
