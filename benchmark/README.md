# Real-photo OCR benchmark

**Historical and unverified:** the labels below were transcribed by eye and have
not been independently verified, and the figures are not a current accuracy
claim. The legacy scorer has older scoring behavior; do not
use it for verified evaluation. See `docs/HANDOFF_OCR.md` and
`scripts.benchmark_current_ocr` for the current reviewed-data workflow.

The historical figures in `HANDOFF.md` section 3 come from here. This dataset
does not establish an independently verified accuracy or improvement claim.

```bash
python scripts/benchmark_ocr.py            # the numbers
python scripts/benchmark_ocr.py --detail   # plus every reading, misses first
```

Historical result reported for an earlier pipeline:

```
images scored        45
exact match          21/45 (46.7%)
character accuracy   79.1%
mean ocr_confidence  0.6448
```

## What is being measured

50 images sampled from the **117 real photo crops** in the test split
(`random.Random(7).sample(sorted(paths), 50)`); the other 1,047 images in that
split are synthetic renders and reading them is close to trivial, so they would
inflate the result rather than describe it.

5 of the 50 are excluded as genuinely unreadable by a human — one blank plate,
one warped script face, three too blurry — leaving **45 scored**. Each carries
its reason in `ground_truth.json`.

**Character accuracy** is `1 - edit_distance/len(truth)`, floored at zero and
averaged over images. Edit distance rather than position-wise comparison,
because the common failure is a dropped or invented character, which shifts
everything after it — a positional score would read that as a total miss.

## Two things that will mislead you

**Score through `process_frame`, not `read_plate`.** The scorer does this
already. Feeding a benchmark crop straight to `read_plate` skips the detector's
own re-crop and scores several points higher; a preprocessing change measured
that way can show a +6.7pp gain that is worth exactly 0.0pp in the API. A light
unsharp mask was evaluated and rejected on precisely that basis.

**The ground truth was transcribed by eye.** It can contain reading errors and
has not been independently verified. Historical comparisons using these labels
do not establish accuracy or an improvement on representative data.

For a legacy JSON report, supply `--json NEW_PATH`; the file is created
exclusively before inference. Existing files are never replaced. An interrupted
or failed run can leave an empty or partial file; inspect it and choose a new
path for a retry. The parent directory must already exist.

## Requires the dataset

`datasets/` is excluded from the repo for size (~1 GB), so a fresh clone has the
ground truth but not the images. The scorer exits with a clear message if they
are missing. `ground_truth.json` identifies each image by filename, so restoring
the dataset is enough — nothing needs re-sampling.
