import json

import pytest

from scripts.benchmark_current_ocr import load_cases, main


def manifest(tmp_path, rows):
    path = tmp_path / 'labels.json'
    path.write_text(json.dumps({'images': rows}), encoding='utf-8')
    return path


def test_unknown_is_excluded_and_empty_string_is_a_negative(tmp_path):
    (tmp_path / 'plate.jpg').write_bytes(b'fixture')
    (tmp_path / 'blank.jpg').write_bytes(b'fixture2')
    path = manifest(tmp_path, [{'file': 'plate.jpg', 'plate': 'KA03AB1234'},
                               {'file': 'blank.jpg', 'plate': ''},
                               {'file': 'unknown.jpg', 'plate': None}])
    cases, excluded = load_cases(path, tmp_path)
    assert [row['plate'] for row in cases] == ['KA03AB1234', '']
    assert excluded == 1


@pytest.mark.parametrize('rows', [
    [{'file': 'plate.jpg'}],
    [{'file': 'plate.jpg', 'plate': 'ka 03'}],
    [{'file': '../other.jpg', 'plate': 'ABC123'}],
    [{'file': 'plate.jpg', 'plate': 'ABC123'}, {'file': 'plate.jpg', 'plate': ''}],
    [{'file': 'plate.jpg', 'plate': None}],
])
def test_rejects_ambiguous_or_invalid_manifest(tmp_path, rows):
    (tmp_path / 'plate.jpg').write_bytes(b'fixture')
    with pytest.raises(ValueError):
        load_cases(manifest(tmp_path, rows), tmp_path)


def test_existing_report_is_not_overwritten(tmp_path, monkeypatch):
    (tmp_path / 'plate.jpg').write_bytes(b'fixture')
    labels = manifest(tmp_path, [{'file': 'plate.jpg', 'plate': 'ABC123'}])
    report = tmp_path / 'report.json'
    report.write_text('previous result', encoding='utf-8')
    monkeypatch.setattr('sys.argv', ['benchmark', '--images', str(tmp_path),
                                    '--labels', str(labels), '--output', str(report)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert report.read_text(encoding='utf-8') == 'previous result'


def test_current_benchmark_requires_explicit_labels(tmp_path, monkeypatch):
    monkeypatch.setattr('sys.argv', ['benchmark', '--images', str(tmp_path)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_perspective_comparison_refuses_existing_report_before_loading_models(tmp_path, monkeypatch):
    from scripts.compare_ocr_perspective import main as compare
    report = tmp_path / 'existing.json'
    report.write_text('keep me', encoding='utf-8')
    monkeypatch.setattr('sys.argv', ['compare', '--synthetic-smoke', '--output', str(report)])
    with pytest.raises(SystemExit) as error:
        compare()
    assert error.value.code == 2
    assert report.read_text(encoding='utf-8') == 'keep me'


def test_metrics_reject_unknown_as_negative():
    from app.ml.ocr_metrics import summarize
    with pytest.raises(ValueError):
        summarize([{'plate': None, 'prediction': ''}])


@pytest.mark.asyncio
async def test_export_refuses_existing_directory(tmp_path):
    from scripts.export_review_benchmark import export
    destination = tmp_path / 'dataset'
    destination.mkdir()
    manifest = destination / 'labels.json'
    manifest.write_text('previous data', encoding='utf-8')
    with pytest.raises(FileExistsError):
        await export(destination)
    assert manifest.read_text(encoding='utf-8') == 'previous data'


def test_legacy_benchmark_refuses_existing_report_before_running(tmp_path, monkeypatch):
    from scripts import benchmark_ocr
    report = tmp_path / 'report.json'
    report.write_text('previous result', encoding='utf-8')
    monkeypatch.setattr('sys.argv', ['benchmark', '--json', str(report)])
    monkeypatch.setattr(benchmark_ocr, 'run', lambda **kwargs: pytest.fail('model work started'))
    with pytest.raises(SystemExit) as error:
        benchmark_ocr.main()
    assert error.value.code == 2
    assert report.read_text(encoding='utf-8') == 'previous result'


def test_legacy_benchmark_reserves_new_report_and_writes_results(tmp_path, monkeypatch):
    from scripts import benchmark_ocr
    report = tmp_path / 'report.json'
    monkeypatch.setattr('sys.argv', ['benchmark', '--json', str(report)])

    def fake_run(detail):
        assert report.exists()
        return [{'file': 'fixture.jpg', 'exact': True}]

    monkeypatch.setattr(benchmark_ocr, 'run', fake_run)
    benchmark_ocr.main()
    assert json.loads(report.read_text(encoding='utf-8')) == [{'file': 'fixture.jpg', 'exact': True}]
