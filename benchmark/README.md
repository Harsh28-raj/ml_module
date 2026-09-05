# Real-photo OCR benchmark

The accuracy figures in `HANDOFF.md` section 3 come from here. Re-run this
before believing any claim that a change improved plate reading.

```bash
python scripts/benchmark_ocr.py            # the numbers
python scripts/benchmark_ocr.py --detail   # plus every reading, misses first
```

Current result on the committed pipeline:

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

**The ground truth was transcribed by eye.** No plate-text labels exist anywhere
in the dataset. It carries human reading error and is not authoritative — treat
it as a consistent yardstick for comparing two pipeline versions, not as a
certified accuracy figure to quote externally.

## Requires the dataset

`datasets/` is excluded from the repo for size (~1 GB), so a fresh clone has the
ground truth but not the images. The scorer exits with a clear message if they
are missing. `ground_truth.json` identifies each image by filename, so restoring
the dataset is enough — nothing needs re-sampling.
