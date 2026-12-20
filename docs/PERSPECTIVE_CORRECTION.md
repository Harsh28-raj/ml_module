# Plate perspective correction

Status: implemented as an experimental OCR view; disabled by default.
This stage does not establish real-camera accuracy or replace model weights.

`rectify_plate` in `app/ml/preprocessing.py` finds large convex quadrilateral
borders using image edges and bright-region silhouettes. It checks coverage,
side lengths, aspect ratio and distortion before applying a perspective warp.
Already straight, small, blank and uncertain crops return no extra view.
Geometry work is limited to 1024 pixels on the longest side; warped output is
also bounded. Original pixels are not modified.

When enabled, the reader adds one enhanced rectified view to the existing OCR
candidates. The original source remains the review evidence, and alternate
views do not count as independent frames in temporal consensus. Choosing a
higher OCR score can still choose a wrong reading, so benchmark comparisons
must track regressions as well as improvements.

## Comparison

From the backend directory:

```powershell
python -m scripts.compare_ocr_perspective --synthetic-smoke --output NEW_SMOKE_REPORT
python -m scripts.compare_ocr_perspective --images outputs/review_dataset --labels outputs/review_dataset/labels.json --output NEW_REPORT
```

The comparison loads one OCR model and runs each input with the option off and
on. It records exact matches, character errors, missed/wrong/false readings,
latency, improved and regressed cases, and previews of geometry candidates.
Choose a new report path and ensure its associated `<report>.previews` directory
does not exist. Synthetic input fixtures use a temporary directory. These commands
load a model: inspect running processes first and use only locally available weights.

Synthetic examples have known generated labels and test mechanics only. They
are not a held-out real-world benchmark. Exported human reviews must have
correct verified labels and be separated by vehicle/clip from training data.
An empty labeled collection cannot produce an accuracy result.

The demo crop inspection found candidate geometry in 15 of 45 saved crops.
Their labels remain disputed/unverified; this is a geometry count, not an
accuracy score. Before/after previews were inspected. Some source crops are
partial or blurry and remain unsuitable for reliable transcription.

## Activation

Leave `OCR_PERSPECTIVE_ENABLED=false` until a representative verified comparison
shows an acceptable accuracy/latency tradeoff. To opt in locally after evaluation,
set it to `true` in `.env` and restart the backend. Set it back to `false` and
restart to roll back. The comparison script never changes the setting.

The source crop, audit data and model weights are preserved. Camera calibration,
deblurring, super-resolution and retraining are separate work.

## Local verification result

All 61 backend unit tests passed. The generated-image comparison had six positive
plates and one blank: exact positive reads changed from 5/6 to 6/6, one case
improved, no case regressed, and the blank stayed unreadable. Mean observed times
were approximately 1.24s without correction and 1.39s with correction in that run.
Timing includes sequential CPU OCR and is not a throughput benchmark. The
option remains disabled; real-camera accuracy validation is still pending.
