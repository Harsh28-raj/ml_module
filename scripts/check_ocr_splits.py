"""Check local OCR train/test manifests for missing data and obvious leakage.

Each manifest has an `images` array with `file`, `plate`, and `group` fields.
Group must identify a vehicle or source clip, not an individual crop. This
tool checks supplied labels; it never generates or verifies them.
"""
import argparse
import hashlib
import json
from pathlib import Path


def inspect_split(manifest_path: Path, root: Path):
    root = root.resolve()
    manifest_bytes = manifest_path.read_bytes()
    data = json.loads(manifest_bytes.decode('utf-8'))
    cases = data.get('images') if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValueError('Each manifest must contain a nonempty images array')
    hashes, groups, plates = set(), set(), set()
    image_fingerprints = []
    counts = {'positive': 0, 'negative': 0, 'unknown': 0}
    for row in cases:
        if not isinstance(row, dict) or not isinstance(row.get('file'), str) or not row['file']:
            raise ValueError('Each case needs a file path')
        if 'plate' not in row or (row['plate'] is not None and not isinstance(row['plate'], str)):
            raise ValueError('Each case needs a plate string or null for unknown')
        label = row['plate']
        if label and (not label.isascii() or not label.isalnum() or label != label.upper()):
            raise ValueError('Positive labels must be uppercase ASCII letters and digits')
        counts['unknown' if label is None else 'positive' if label else 'negative'] += 1
        if label:
            plates.add(label)
        group = row.get('group')
        if not isinstance(group, str) or not group.strip():
            raise ValueError('Each case needs a vehicle or clip group')
        path = (root / row['file']).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError('An image is missing or outside the image directory')
        with path.open('rb') as image:
            digest = hashlib.file_digest(image, 'sha256').hexdigest()
        if digest in hashes:
            raise ValueError('A split contains duplicate image content')
        if 'sha256' in row and row['sha256'] != digest:
            raise ValueError('An image does not match its recorded SHA-256')
        hashes.add(digest)
        image_fingerprints.append((row['file'], digest))
        groups.add(group.strip())
    # Bind each manifest path to its bytes; sorting makes the result independent
    # of row order while the separate manifest hash records exact manifest bytes.
    encoded = json.dumps(sorted(image_fingerprints), ensure_ascii=True,
                         separators=(',', ':')).encode('utf-8')
    fingerprints = {'manifest_sha256': hashlib.sha256(manifest_bytes).hexdigest(),
                    'image_map_sha256': hashlib.sha256(encoded).hexdigest()}
    return hashes, groups, plates, counts, fingerprints


def check_splits(train_manifest: Path, train_images: Path, test_manifest: Path, test_images: Path):
    train_hashes, train_groups, train_plates, train_counts, train_fingerprints = inspect_split(train_manifest, train_images)
    test_hashes, test_groups, test_plates, test_counts, test_fingerprints = inspect_split(test_manifest, test_images)
    return {'train_count': sum(train_counts.values()), 'test_count': sum(test_counts.values()),
            'train_labels': train_counts, 'test_labels': test_counts,
            'train_fingerprints': train_fingerprints, 'test_fingerprints': test_fingerprints,
            'overlapping_images': len(train_hashes & test_hashes),
            'overlapping_groups': len(train_groups & test_groups),
            'overlapping_positive_labels': len(train_plates & test_plates)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train-manifest', type=Path, required=True)
    parser.add_argument('--train-images', type=Path, required=True)
    parser.add_argument('--test-manifest', type=Path, required=True)
    parser.add_argument('--test-images', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = check_splits(args.train_manifest, args.train_images, args.test_manifest, args.test_images)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.exit(2, f'Invalid dataset: {error}\n')
    print(json.dumps(result, indent=2))
    if result['overlapping_images'] or result['overlapping_groups'] or result['overlapping_positive_labels']:
        parser.exit(1, 'Split leakage detected; no accuracy claim should use this split.\n')
    if result['train_labels']['unknown'] or result['test_labels']['unknown']:
        parser.exit(1, 'Unknown labels must be reviewed or excluded before training or scoring.\n')
    print('No exact-image, supplied-group or positive-label overlap detected. Labels and group completeness are not verified.')


if __name__ == '__main__':
    main()
