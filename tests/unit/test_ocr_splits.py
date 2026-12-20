import json

import pytest

from scripts.check_ocr_splits import check_splits, main


def write_case(root, name, content, group):
    (root / name).write_bytes(content)
    manifest = root / (name + '.json')
    manifest.write_text(json.dumps({'images': [{'file': name, 'plate': 'VERIFIED', 'group': group}]}))
    return manifest


def test_detects_group_and_content_leakage(tmp_path):
    first = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    second = write_case(tmp_path, 'two.jpg', b'two', 'vehicle-b')
    assert check_splits(first, tmp_path, second, tmp_path)['overlapping_groups'] == 0
    second = write_case(tmp_path, 'two.jpg', b'one', 'vehicle-a')
    result = check_splits(first, tmp_path, second, tmp_path)
    assert result['overlapping_groups'] == result['overlapping_images'] == 1


def test_rejects_missing_group_and_escaping_paths(tmp_path):
    good = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    bad = tmp_path / 'bad.json'
    bad.write_text(json.dumps({'images': [{'file': '../outside', 'plate': '', 'group': 'x'}]}))
    with pytest.raises(ValueError):
        check_splits(good, tmp_path, bad, tmp_path)
    bad.write_text(json.dumps({'images': [{'file': 'one.jpg', 'plate': ''}]}))
    with pytest.raises(ValueError):
        check_splits(good, tmp_path, bad, tmp_path)


def test_counts_unknown_and_verified_negatives_without_treating_them_as_positives(tmp_path):
    first = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    second = write_case(tmp_path, 'two.jpg', b'two', 'vehicle-b')
    data = json.loads(second.read_text())
    data['images'][0]['plate'] = None
    second.write_text(json.dumps(data))
    result = check_splits(first, tmp_path, second, tmp_path)
    assert result['test_labels'] == {'positive': 0, 'negative': 0, 'unknown': 1}
    data['images'][0]['plate'] = ''
    second.write_text(json.dumps(data))
    assert check_splits(first, tmp_path, second, tmp_path)['test_labels']['negative'] == 1


def test_rejects_invalid_positive_label(tmp_path):
    first = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    second = write_case(tmp_path, 'two.jpg', b'two', 'vehicle-b')
    data = json.loads(second.read_text())
    data['images'][0]['plate'] = 'unverified label'
    second.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        check_splits(first, tmp_path, second, tmp_path)


def test_matching_positive_labels_flag_possible_shared_vehicle(tmp_path):
    first = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    second = write_case(tmp_path, 'two.jpg', b'two', 'vehicle-b')
    result = check_splits(first, tmp_path, second, tmp_path)
    assert result['overlapping_positive_labels'] == 1
    assert result['overlapping_groups'] == 0


@pytest.mark.parametrize('recorded', ['', None, 'wrong'])
def test_rejects_invalid_recorded_hash(tmp_path, recorded):
    first = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    second = write_case(tmp_path, 'two.jpg', b'two', 'vehicle-b')
    data = json.loads(second.read_text())
    data['images'][0]['sha256'] = recorded
    second.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='SHA-256'):
        check_splits(first, tmp_path, second, tmp_path)


@pytest.mark.parametrize(('label', 'group', 'expected'), [
    ('DIFFERENT', 'vehicle-b', 0),
    (None, 'vehicle-b', 1),
    ('DIFFERENT', 'vehicle-a', 1),
    ('VERIFIED', 'vehicle-b', 1),
])
def test_cli_exit_status_for_review_and_leakage(tmp_path, monkeypatch, capsys, label, group, expected):
    first = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    second = write_case(tmp_path, 'two.jpg', b'two', group)
    data = json.loads(second.read_text())
    data['images'][0]['plate'] = label
    second.write_text(json.dumps(data))
    monkeypatch.setattr('sys.argv', ['check_ocr_splits', '--train-manifest', str(first),
                                    '--train-images', str(tmp_path), '--test-manifest', str(second),
                                    '--test-images', str(tmp_path)])
    if expected:
        with pytest.raises(SystemExit) as error:
            main()
        assert error.value.code == expected
    else:
        main()
        assert 'not verified' in capsys.readouterr().out


def test_fingerprints_track_manifest_and_path_to_image_mapping(tmp_path):
    first = write_case(tmp_path, 'one.jpg', b'one', 'vehicle-a')
    second = write_case(tmp_path, 'two.jpg', b'two', 'vehicle-b')
    rows = json.loads(first.read_text())
    (tmp_path / 'three.jpg').write_bytes(b'three')
    rows['images'].append({'file': 'three.jpg', 'plate': '', 'group': 'vehicle-c'})
    first.write_text(json.dumps(rows))
    before = check_splits(first, tmp_path, second, tmp_path)['train_fingerprints']
    assert before == check_splits(first, tmp_path, second, tmp_path)['train_fingerprints']
    (tmp_path / 'one.jpg').write_bytes(b'three')
    (tmp_path / 'three.jpg').write_bytes(b'one')
    swapped = check_splits(first, tmp_path, second, tmp_path)['train_fingerprints']
    assert swapped['image_map_sha256'] != before['image_map_sha256']
    assert swapped['manifest_sha256'] == before['manifest_sha256']
    first.write_text(json.dumps(rows, indent=2))
    reformatted = check_splits(first, tmp_path, second, tmp_path)['train_fingerprints']
    assert reformatted['manifest_sha256'] != swapped['manifest_sha256']
    assert reformatted['image_map_sha256'] == swapped['image_map_sha256']
