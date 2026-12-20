# OCR handoff

Updated 8 December 2026. All work is local; no training or model evaluation was run.

## Changes and checks

- `export_review_benchmark` now requires a new output directory. It retains each reviewed row when identical image bytes occur, so duplicate or conflicting reviews remain visible; the manifest reports duplicate review and missing-image counts. A missing vehicle ID produces a null group instead of inventing an independent group. Vehicle IDs are only hints and can fail to connect the same vehicle across cameras or clips. The exporter selects verified non-null plate reviews; it does not establish verified negatives or export unknowns. A failed export can leave a partial new directory; inspect it and choose another new path before retrying.
- `check_ocr_splits` counts positive, negative and unknown labels separately. It checks exact image hashes, supplied groups and matching positive labels across splits, returning a nonzero status on overlap or unknown labels. Matching text is a leakage warning, not proof of a shared vehicle; even different texts can refer to the same vehicle if a review is wrong. Unknown rows still need a valid image and group for leakage inspection. It rejects duplicate image content within a split; reconcile duplicate reviews and conflicts before building a split.
- When a row contains `sha256`, even an empty or null value must match the actual image hash; omit the field if no hash is recorded. The checker hashes bytes but does not decode or verify images.
- Split output now includes per-split fingerprints of exact manifest bytes and of each referenced image path paired with its content hash. Record the output with the dataset version. These fingerprints describe bytes read during the run, not an atomic snapshot or proof of review; freeze inputs and rerun before use. The encoding is documented in `OCR_DATA_WORKFLOW.md`.
- `docs/OCR_DATA_WORKFLOW.md` describes review provenance, representative sampling, related-source grouping, split freezing, command exit statuses and the limits of automated checks. It does not assert the required reviews have occurred.
- Metrics reject unknown labels instead of counting them as negatives. Perspective comparison uses the current benchmark's label validation, reports excluded unknowns, uses temporary synthetic fixtures, and preserves existing reports and previews. Its unique preview directory is named after the report plus `.previews`.
- The legacy scorer reserves a new `--json` report exclusively before calling its scoring function and defers model imports until inference. Existing reports are protected even if another process creates the path first. An interrupted run may leave an empty or partial report; inspect it and choose another path. Its labels and scores remain historical and unverified.
- The current benchmark requires an explicit `--labels` manifest; it no longer silently selects historical unverified labels. Explicit selection does not verify the data.
- Focused, model-free test result: **26 passed** using the command below, including legacy report preservation and creation, explicit current-benchmark labels, split CLI outcomes, invalid recorded hashes and fingerprint changes. `git diff --check -- scripts/benchmark_ocr.py benchmark/README.md` also passed. Global test collection previously imported the application and stalled in this environment; these focused tests used `--noconftest`. No OCR inference, training, model download, weight replacement, or accuracy measurement was attempted in this work.

## Exact local instructions

From `E:\Multi-camera\backend`, for the focused tests:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest --noconftest -p pytest_asyncio.plugin tests/unit/test_ocr_splits.py tests/unit/test_benchmark_inputs.py -q
Remove-Item Env:PYTEST_DISABLE_PLUGIN_AUTOLOAD
```

For a reviewed export, choose a **new, unused** directory and run `python -m scripts.export_review_benchmark --output PATH`. This reads the configured local database. Inspect the manifest, resolve duplicate and conflicting reviews against original evidence, and independently assign consistent groups covering every shared vehicle and clip across cameras. Do not infer a negative from a missing or unreadable plate. In a manifest `plate` is a verified positive string, `""` is an explicitly verified negative, and `null` is unknown. The manifest format itself cannot prove a label was reviewed.

After assembling independently reviewed train and held-out manifests and images, run:

```powershell
python -m scripts.check_ocr_splits --train-manifest TRAIN_LABELS --train-images TRAIN_IMAGES --test-manifest TEST_LABELS --test-images TEST_IMAGES
```

A zero result checks only exact bytes, supplied group IDs, and matching positive labels. It cannot detect re-encoded or near-duplicate images, incomplete grouping, mislabeled records, related clips, review bias, or prior use in model development. Establish provenance and independent, representative held-out data before any accuracy or improvement claim. The legacy `benchmark/ground_truth.json` labels and historical benchmark figures are not independently verified; `scripts/benchmark_ocr.py` also has older scoring. Avoid using it as the verified-data workflow.

Once a representative verified collection exists and sufficient hardware is available, inspect running processes first and avoid concurrent model-heavy work with the backend or other chats. Use `python -m scripts.benchmark_current_ocr --images IMAGE_DIR --labels LABELS --stage ocr --output NEW_REPORT` for single-crop measurements, or `--stage plate-detection` for detector plus reader. `python -m scripts.compare_ocr_perspective --images IMAGE_DIR --labels LABELS --output NEW_REPORT` compares crop OCR views; its report and preview directory must be new. These are single-image measurements, not video-consensus or field accuracy. Model dependencies and weights must already be available locally; do not allow downloads or replace weights. No training recipe or weights are justified by the available evidence.

## Shared-file handoff

- `docs/OCR_REPAIR.md`: the previously requested split and export descriptions are present. Its owner should note that the current benchmark now requires an explicit `--labels` argument.
- `docs/PERSPECTIVE_CORRECTION.md`: the previously requested new report, preview directory and temporary synthetic-fixture descriptions are present.
- `scripts/train_yolo.py` is a shared plate-detector training script, not an OCR training recipe. Its owner should review it before any use: it currently tries to create an already-existing `models` directory with `exist_ok=False`, references `yolov8n.pt` by name (which may trigger a download if unavailable), and uses a fixed sample prediction location. It does not establish reviewed-data provenance or a protected held-out split. No changes to that shared script were made here.

Remaining: independently verified, representative positives and negatives; provenance and leakage review; a protected held-out split; hardware/process availability; and a user decision on the eventual training approach. No accuracy or model-improvement claim is supported by these changes.
