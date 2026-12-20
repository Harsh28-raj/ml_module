"""Pure transcription metrics, independent of model loading and database access."""
def edit_distance(expected: str, prediction: str) -> int:
    row = list(range(len(prediction) + 1))
    for index, char in enumerate(expected, 1):
        following = [index]
        for column, other in enumerate(prediction, 1):
            following.append(min(following[-1] + 1, row[column] + 1,
                                 row[column - 1] + (char != other)))
        row = following
    return row[-1]


def summarize(results: list[dict]) -> dict:
    if not results:
        raise ValueError('Cannot score an empty benchmark')
    if any(not isinstance(row.get('plate'), str) for row in results):
        raise ValueError('Unknown labels cannot be scored as negatives')
    positives = [row for row in results if row['plate']]
    negatives = [row for row in results if not row['plate']]
    letters = sum(len(row['plate']) for row in positives)
    errors = sum(edit_distance(row['plate'], row['prediction']) for row in positives)
    return {
        'count': len(results), 'positive_count': len(positives), 'negative_count': len(negatives),
        'exact_match_accuracy': sum(row['plate'] == row['prediction'] for row in positives) / len(positives) if positives else None,
        'character_error_rate': errors / letters if letters else None,
        'missed_read_rate': sum(not row['prediction'] for row in positives) / len(positives) if positives else None,
        'wrong_plate_rate': sum(bool(row['prediction']) and row['prediction'] != row['plate'] for row in positives) / len(positives) if positives else None,
        'false_read_rate': sum(bool(row['prediction']) for row in negatives) / len(negatives) if negatives else None,
    }
