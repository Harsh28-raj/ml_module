"""Compare line-crossing events against manually reviewed local ground truth.

Both CSV files need clip,line,direction,time_seconds columns. Matching is within
the same clip, line and direction, using the supplied time tolerance. This does
not establish accuracy until the annotations and footage are independently checked.
"""
import argparse
from collections import defaultdict
import csv
import json
import math
from pathlib import Path


DIRECTIONS = {'negative_to_positive', 'positive_to_negative'}


def read_events(path: Path):
    groups = defaultdict(list)
    with path.open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        required = {'clip', 'line', 'direction', 'time_seconds'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('CSV requires clip,line,direction,time_seconds columns')
        for row in reader:
            clip, line, direction = (row[key].strip() if row.get(key) else ''
                                     for key in ('clip', 'line', 'direction'))
            if not clip or not line or direction not in DIRECTIONS:
                raise ValueError('Every event needs a clip, line, and valid crossing direction')
            try:
                time_seconds = float(row['time_seconds'])
            except (TypeError, ValueError):
                raise ValueError('Every crossing time must be a nonnegative finite number')
            if not math.isfinite(time_seconds) or time_seconds < 0:
                raise ValueError('Every crossing time must be a nonnegative finite number')
            groups[(clip, line, direction)].append(time_seconds)
    return groups


def evaluate(expected, observed, tolerance):
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError('Tolerance must be nonnegative and finite')
    truth_count = sum(map(len, expected.values()))
    observed_count = sum(map(len, observed.values()))
    if not truth_count and not observed_count:
        raise ValueError('Both event lists are empty; no score produced')
    matched = 0
    for group in expected.keys() | observed.keys():
        truth = sorted(expected.get(group, []))
        predictions = sorted(observed.get(group, []))
        i = j = 0
        # Sorted earliest-compatible matching maximizes the number of matches.
        while i < len(truth) and j < len(predictions):
            if predictions[j] < truth[i] - tolerance:
                j += 1
            elif predictions[j] > truth[i] + tolerance:
                i += 1
            else:
                matched += 1
                i += 1
                j += 1
    false_positive = observed_count - matched
    false_negative = truth_count - matched
    precision = matched / observed_count if observed_count else None
    recall = matched / truth_count if truth_count else None
    return {'ground_truth_events': truth_count, 'predicted_events': observed_count,
            'matched': matched, 'false_positive': false_positive, 'missed': false_negative,
            'precision': precision, 'recall': recall, 'tolerance_seconds': tolerance,
            'scope': 'Matching events only; annotation and field representativeness are not verified.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ground-truth', type=Path, required=True)
    parser.add_argument('--predictions', type=Path, required=True)
    parser.add_argument('--tolerance', type=float, required=True, help='Matching window in seconds')
    args = parser.parse_args()
    try:
        result = evaluate(read_events(args.ground_truth), read_events(args.predictions), args.tolerance)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
