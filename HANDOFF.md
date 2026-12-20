# ANPR ML Module — Backend Handoff

> Historical document: the entry point, routes, tracking status, and deployment details below may be obsolete. Use [README.md](README.md) and [docs/PRODUCTION.md](docs/PRODUCTION.md) for current guidance. The benchmark figures below describe an earlier evaluation, not a production guarantee.

**Status:** API contract stable and ready to integrate. Detection is strong; end-to-end plate reading is not yet production-grade. Read [Known issues](#7-known-issues) before relying on the accuracy numbers.

**Last verified:** 2026-09-04

---

## 1. Quick start

```bash
pip install -r requirements.txt
uvicorn api.main:app --port 8001
```

First start takes ~15s: the detector and the EasyOCR reader are both warmed up front so the first request does not pay the load cost. EasyOCR also downloads its models on the first ever run.

```bash
# local
curl http://127.0.0.1:8001/health
curl -X POST "http://127.0.0.1:8001/ml/process-frame?camera_id=CAM_01" -F "file=@plate.jpg"

# live (AWS EC2 — see Deployment below; note the port is 8000, not 8001)
curl http://15.252.117.157:8000/health
curl -X POST "http://15.252.117.157:8000/ml/process-frame?camera_id=CAM_01" -F "file=@plate.jpg"
```

---

## Deployment

A live instance is running and reachable now.

| | |
|---|---|
| **Live API URL** | `http://15.252.117.157:8000` (Elastic IP — stable across stop/start) |
| Hosting | AWS EC2 — t2.micro, Ubuntu 22.04, `ap-south-1` (Mumbai) |
| Process manager | systemd unit `anpr-api.service` |
| Port | `8000` (the local dev instructions above use `8001`) |

The service is enabled under systemd, so it restarts automatically if the process
crashes and comes back up on instance reboot. No manual start is needed after a
reboot.

```bash
# on the instance
sudo systemctl status anpr-api
sudo journalctl -u anpr-api -f
```

### Limitations of this deployment

- **HTTP only — no TLS.** The API is served over plain `http://`. If the frontend is
  served over HTTPS, browsers will block these calls as mixed content and the
  requests will fail silently in the console. Fixing this needs a certificate and a
  TLS terminator (a reverse proxy, or a load balancer) in front of the service — a
  domain name is required either way, since certificates are not issued for bare IPs.
- **The instance must stay running.** This is a single long-lived EC2 instance, not a
  serverless or auto-scaling setup. If it is stopped, the API is unreachable — there
  is nothing to cold-start it back up. The address itself is stable — an Elastic IP
  is associated with the instance, so the URL survives a stop/start; only
  availability depends on the instance being up.
- Single instance, single process — there is no redundancy and no horizontal scaling.
  See section 6 for the per-request latency this implies.

---

## 2. API

### `GET /health`

```json
{"status": "ok"}
```

### `POST /ml/process-frame`

| Parameter | Type | Notes |
|---|---|---|
| `file` | multipart file | required — JPEG or PNG |
| `camera_id` | query string | optional, defaults to `CAM_01` |

Response — one entry per plate found, empty array when none:

```json
{
  "camera_id": "CAM_01",
  "detections": [
    {
      "camera_id": "CAM_01",
      "timestamp": "2026-09-04T13:00:45.276395+00:00",
      "plate_no": "UP81AE9889",
      "confidence": 0.7952,
      "ocr_confidence": 0.712,
      "bbox": [236, 1370, 503, 1489],
      "vehicle_type": "car"
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `timestamp` | UTC, ISO 8601, generated per request |
| `confidence` | YOLO detection confidence, 0–1 |
| `ocr_confidence` | mean EasyOCR confidence across text regions, 0–1 |
| `bbox` | `[x1, y1, x2, y2]` in source-image pixels — the detector's own box |
| `vehicle_type` | **always `"car"`** — hardcoded, see Known issues |

### Status codes

| Code | Condition |
|---|---|
| `200` | success (including zero detections) |
| `400` | corrupt/undecodable image, or empty file |
| `422` | `file` field missing |
| `405` | wrong method on the route |

**Integration notes**

- A `200` with `"detections": []` is normal — no plate found, not an error.
- `plate_no` can be an empty string when a plate is detected but unreadable.
- `plate_no` is **not** validated as a real plate. Treat it as a best-effort reading and check `ocr_confidence` before acting on it.

---

## 3. Accuracy — read this carefully

### The reported model metrics are measured on mostly synthetic data

The checkpoint records **mAP50 98.1%, precision 98.8%, recall 98.8%** (mAP50-95 87.3%). Those numbers are real, but the validation set they came from is **90.8% synthetic**: rendered black text on a white background, two lines, no plate body, border, or vehicle context. Detecting that is close to trivial.

Dataset composition by split:

| Split | Total | Synthetic renders | Real photo crops | Other |
|---|---|---|---|---|
| train | 9,302 | 8,302 (89.3%) | 963 | 37 |
| val | 1,163 | 1,056 (90.8%) | 102 | 5 |
| test | 1,164 | 1,042 (89.5%) | 117 | 5 |

**Do not quote 98.1% as real-world accuracy.**

### Measured performance on real photos

Benchmarked on the real photo crops in `test` — 50 sampled at random (seed 7), 5 excluded as genuinely unreadable (one blank plate, one warped script, three too blurry), leaving 45 scored:

| Metric | Result |
|---|---|
| Detection rate | **48/50 (96%)** |
| Exact-match plate reading | **21/45 (46.7%)** |
| Character-level accuracy | **78.2%** |

Improvement from the OCR post-processing described in section 5: exact match 33.3% → 46.7%, character accuracy 75.9% → 78.2%.

**Caveat on these figures:** no plate-text labels exist anywhere in the dataset, so this ground truth was transcribed by eye from the 50 images. It carries human reading error and is not an authoritative label set.

### Why reading accuracy is capped

The dominant failure mode is resolution, not logic. The real crops in this dataset are **30–98 pixels tall**. Of the 24 remaining misses, roughly 19 are pixel starvation — for example `MH04EF8726` read as `HHOLEF8726`. No post-processing fixes that; it needs higher-resolution input.

Expect real-world accuracy to depend far more on camera placement and resolution than on model tuning.

---

## 4. Files

```
ml_module/
├── api/main.py                  FastAPI app
├── models/best.pt               trained YOLOv8n, single class "license_plate" (6.2 MB)
├── scripts/
│   ├── ocr_pipeline.py          detection + OCR pipeline
│   ├── prepare_dataset.py       VOC XML -> YOLO, 80/10/10 split (seed 42)
│   ├── merge_dataset.py         merges primary + secondary datasets
│   └── train_yolo.py            training entrypoint
├── datasets/yolo_ready/         data.yaml, train/ val/ test/ (images + labels)
├── outputs/                     training artifacts
├── requirements.txt
└── HANDOFF.md
```

**`scripts/track_video.py` was specified but never built.** Multi-frame tracking does not exist. Each request is handled independently, with no plate persistence across frames.

### Using the pipeline directly

```python
from scripts.ocr_pipeline import process_image, process_frame

process_image("plate.jpg")          # path -> list of detections
process_frame(bgr_numpy_array)      # decoded BGR image -> same
```

Both return `[{plate_no, confidence, ocr_confidence, bbox}, ...]`. The model and OCR reader are cached module-level singletons — import once and reuse; do not construct per request.

---

## 5. How the pipeline works

1. **Detect** — YOLOv8n at `conf=0.25`.
2. **Deduplicate** — collapse boxes covering the same plate, keeping the highest-confidence one.
3. **Preprocess** each surviving crop — upscale 3× (`INTER_CUBIC`), greyscale, CLAHE (`clipLimit=2.0`, `tileGridSize=(8,8)`), `fastNlMeansDenoising`.
4. **OCR** — EasyOCR restricted to `A-Z0-9`.
5. **Order** regions into rows by vertical overlap, then top-to-bottom and left-to-right within each row.
6. **Post-process** — strip the embossed `IND` prefix, then correct glyph confusions.

### Deduplication

A close-up plate can fire several partially-overlapping boxes. On one test image the detector produced 4 boxes for a single plate, yielding garbage fragments (`2`, `6O`, `89`, `60`).

Greedy NMS cannot fix this. The boxes chain: box 3 had only **0.176 IoU** with the surviving box — below any safe threshold — but **0.897 IoM** with box 2, which was itself suppressed. Lowering the IoU threshold enough to catch it would start merging genuinely distinct plates.

Boxes are instead grouped **transitively** (union-find) when `IoU > 0.4` **or** `IoM > 0.5`, and each connected component collapses to its highest-confidence member. IoM (intersection over the *smaller* box) catches nested boxes that IoU scores low.

Validated across 150 images: fired on 58 (39%), with **zero over-merges** — the surviving count never dropped below the ground-truth plate count. Dedup runs *before* OCR, so each plate is read once; on the 4-box image that cut latency from 49.5s to 16.1s.

### Glyph normalisation

Indian plates follow `LL-DD-XX-DDDD`. OCR confuses glyphs that share a shape (`O/0`, `I/1`, `Z/2`, `S/5`, `G/6`, `B/8`), so a character of the wrong class in a known position is coerced.

Two guards keep this safe:

- The coerced result is kept **only if it forms a valid plate**. A reading that already parses is returned untouched, so correct output cannot be mangled. Unusual layouts (`DL4CAF1102`) and partial crops (`BQ3406`, `KA04`) pass through unchanged.
- Coercion assumes OCR returned the right *number* of characters. When it does not, the layout misaligns and a correct character can be corrupted. Measured on real crops, every reading this repaired scored at least 0.59 confidence while the cases it corrupted sat below 0.47 — so it is **gated at `ocr_confidence >= 0.5`**.

This recovered 6 plates on the benchmark with zero regressions:

```
MHO2BM1873 -> MH02BM1873      TN1QAF1638 -> TN10AF1638
WBO6C3031  -> WB06C3031       MHI2FK6915 -> MH12FK6915
APIOAP1498 -> AP10AP1498      MHO1AL5289 -> MH01AL5289
```

### Tunables

All in `scripts/ocr_pipeline.py`:

| Constant | Value | Purpose |
|---|---|---|
| `conf` (argument) | `0.25` | detection threshold |
| `DEDUP_IOU` / `DEDUP_IOM` | `0.4` / `0.5` | duplicate-box grouping |
| `MAX_PROCESSED_PIXELS` | `2_000_000` | caps denoise work — see below |
| `ROW_Y_OVERLAP` | `0.4` | row grouping for stacked plates |
| `PAD_TOP_RATIO` / `PAD_SIDE_RATIO` | `0.0` / `0.0` | crop padding, disabled — see below |
| `NORMALISE_MIN_CONFIDENCE` | `0.5` | gate on glyph correction |
| `MIN_LENGTH_AFTER_STRIP` | `6` | guard on `IND` stripping |

**`MAX_PROCESSED_PIXELS` is a crash guard, not a tuning knob.** `fastNlMeansDenoising` is superlinear in pixel count; a spurious full-frame box upscaled 3× reaches ~72 MPx and **segfaults the process** (`0xC0000005`), taking the API server down with it. Do not raise this without testing oversized boxes.

**Padding is deliberately off.** It was added to recover the clipped upper line of stacked plates, but measured on real photos it *cost* 1.9pp of character accuracy: real plates sit among dealer bands, watermarks and the embossed `IND`, and padding pulls that text into the reading. The knobs are retained so a tighter-framed camera can re-enable them.

---

## 6. Performance

Measured on CPU-only PyTorch (`2.13.0+cpu`, no CUDA available):

| Case | Latency |
|---|---|
| Typical single plate | 2–3s |
| Small crop | ~1.5s |
| Large / multi-box frame | up to ~16s |
| Server warm-up | ~15s (one-time) |

OCR dominates. **This is not viable for live frame processing.** A GPU is the single highest-impact change; the code paths are GPU-ready — `easyocr.Reader(gpu=False)` in `get_reader()` and the ultralytics device default are the two places to flip.

---

## 7. Known issues

| # | Issue | Impact | Notes |
|---|---|---|---|
| 1 | Metrics measured on ~90% synthetic data | **High** | Use the real-photo figures in section 3, not 98.1% |
| 2 | CPU-only latency (2–16s/frame) | **High** | Blocks live processing; needs GPU |
| 3 | `scripts/track_video.py` never built | **Medium** | No multi-frame tracking or plate persistence |
| 4 | Reading accuracy 46.7% exact | **Medium** | Capped by 30–98px source crops |
| 5 | `vehicle_type` hardcoded `"car"` | **Medium** | Model is single-class; treat as a placeholder |
| 6 | Small/distant plates missed | Low | 1 of 5 real full-scene images missed a 160×84 plate at `conf=0.25` |
| 7 | Glyph normalisation can misfire | Low | Only above 0.5 confidence; assumes correct character count |
| 8 | `IND` strip is literal | Low | Misses when OCR reads the `D` as `O`, e.g. `INODL7CF8240` |
| 9 | `requirements.txt` unpinned | Low | No version constraints; consider pinning before deploy |
| 10 | `0.5` threshold tuned on 45 images | Low | Reasonable default, not a validated constant |
| 11 | 1 GB RAM on the t2.micro host | **Medium** | Enough, but not comfortable. Startup succeeded with no OOM, unlike the earlier attempt on a 512 MB host; headroom was not measured. Torch + EasyOCR dominate the footprint, so a second worker or heavy concurrency is the likely OOM trigger |
| 12 | No HTTPS — API served over plain HTTP | **High** if the frontend is HTTPS, otherwise Low | A browser on an HTTPS page blocks plain-HTTP calls as mixed content; requests fail in the console without ever reaching the server, so this is a hard blocker for an HTTPS frontend. Standard fix is Nginx as a TLS reverse proxy in front of uvicorn with a free Let's Encrypt certificate (`certbot`). **This requires a domain name** — Let's Encrypt does not issue certificates for bare IP addresses |

---

## 8. Recommended next steps

1. **Retrain on real photographs.** The single highest-value change. Current weights are fit largely to synthetic renders; real-world detection will not match 98.1%.
2. **Move to GPU.** Turns a 2–16s pipeline into something usable live.
3. **Re-benchmark on actual camera footage** at the resolution and angles the cameras will really produce, then re-tune `conf` and `NORMALISE_MIN_CONFIDENCE` against that.
4. **Build `track_video.py`** if multi-frame plate persistence is needed.
5. **Decide `vehicle_type`** — either add a second model/class, or drop the field from the contract.

---

## 9. Environment verified

Python 3.14.6 on Windows 11.

| Package | Version |
|---|---|
| ultralytics | 8.4.137 |
| torch | 2.13.0+**cpu** |
| easyocr | 1.7.2 |
| opencv-python | 5.0.0.93 |
| fastapi | 0.139.2 |
| uvicorn | 0.51.0 |
| numpy | 2.5.1 |
| pandas | 3.0.3 |

`requirements.txt` also carries `pyyaml` (used by `prepare_dataset.py`) and `python-multipart` (required for FastAPI file uploads).

### Training run recorded in the checkpoint

| | |
|---|---|
| Base model | `yolov8n.pt` |
| Epochs | 60 |
| Batch | 30 |
| Image size | 640 |
| Wall time | 1,481s (~24.7s/epoch) |
| Classes | 1 — `license_plate` |
