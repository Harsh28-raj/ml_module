# OCR reading and review behavior

The demo results exposed three separate errors: video OCR stopped after one or
two early readings, finalization could bypass confidence filtering, and a digit
`0` in a letter position was always changed to `O` without checking the model's
other character predictions.

## Changes

- Video processing now samples plate detections throughout a track, every 0.1
  seconds by default. It retains at most 12 crops ranked by plate size,
  sharpness, detector score and aspect ratio. A clearer late frame can replace
  an earlier poor crop. Overlapping detections in one frame cannot vote twice.
- OCR runs on those selected crops when the track ends. It compares a gentle
  grayscale resize with the enhanced image, with a raw fallback when needed.
  Alternative image passes do not count as independent observations.
- For an impossible digit in a letter position, the reader examines aligned
  EasyOCR character probabilities among visually confusable letters. It preserves
  already valid letters and abstains when alternatives are ambiguous. No target
  registration, camera ID or demo filename is used in recognition.
- Final text requires at least two supporting observations, at least 60% of the
  eligible observation weight, and a mean winning OCR score of at least 0.55.
  Invalid formats and readings below 0.40 are excluded from consensus.
- Uncertain results have `text: null`, `status: needs_review`, and optionally a
  `candidate_text`. They are not added to `best_plate`/`detected_plates` or used
  for plate-based identity/search matches. Source observations and a small plate
  crop are returned for review. OCR scores are not calibrated accuracy estimates.
- The frame endpoint now aggregates observations before removing a lost track,
  and uses camera-scoped track keys. Video-reader/inference errors release the
  capture and stop its producer instead of leaving a job waiting indefinitely.

Search notifications now use consensus at track finalization. Uploaded video
analysis no longer terminates on a single early match. This trades earlier
notification for more evidence; CPU time can increase compared with two reads.

The read-only single-image endpoint cannot establish temporal agreement. It returns
eligible readings as `candidate_text` with `needs_review`, never as accepted
`text` or in the accepted `plates` list. Invalid or low-confidence readings have
no candidate. This endpoint does not persist a review record.

## Verification and limits

Before a train/held-out comparison, check manifests with
`python -m scripts.check_ocr_splits --train-manifest PATH --train-images DIR --test-manifest PATH --test-images DIR`.
Each entry needs an image `file` and a shared vehicle or clip `group`; a reviewed
positive has a plate string, a verified negative uses an empty string, and null
is unknown. The check counts these categories and rejects unknowns for a usable
split. It finds exact image, supplied-group and matching positive-label overlap,
duplicate images within a split, missing images and invalid paths. It
does not verify labels, detect visually similar crops, or prove that supplied
groups capture every shared vehicle and clip. No dataset or labels are created.

Reviewed-crop export requires a new output directory and preserves duplicate
reviews, including conflicting ones. A missing vehicle ID yields a null group;
review duplicates and independently establish grouping before making a split.

`scripts.benchmark_current_ocr` treats an empty plate string as a verified
negative and `null` as an excluded, unreviewed example. It reports the excluded
count and refuses to overwrite an existing report. Its single-image readings
are not a measurement of the video's multi-frame consensus.

Run from the backend directory:

```powershell
python -m pytest tests/unit -q
python -m scripts.validate_demo_ocr --expected VERIFIED_PLATE
```

The video script runs actual vehicle detection, tracking and OCR on the four
bundled clips. It disables Re-ID and does not import the API's database event
subscribers. It saves detailed observations to
`outputs/ocr_review/video_results.json`; `--expected` is used only for evaluation.
This small same-vehicle demo is not a representative accuracy benchmark.

The user supplied `UP60F8031` as the expected value. Inspection of clearer source
frames appeared to show `UP16DF8031`; confirmation of the physical registration
is pending. Neither value is forced into the reader. Do not report an accuracy
gain against an unverified label. Poor resolution, perspective, and D/O or 0/8
confusion can still require human review. Model weights were not retrained.

Initial checks: 46 backend unit tests passed. After adding source-crop previews,
the 21 affected OCR/video tests passed again. The frontend production build
passed; lint reports six existing warnings and no errors.

Restart the backend after code changes, refresh `/live`, and click **Analyse
Feed** again. Historical job results and previously stored identities are not
rewritten by a reader update. Retain old records as evidence until reviewed.

Memory: run model benchmarks sequentially on this workstation. Running a second
pipeline alongside the server and model tests exhausted available memory during
one attempt. Candidate buffers and the two-frame input queue are bounded, but
the model processes still need sufficient RAM.

## Complete-clip results

The final run processed 348, 172, 354 and 222 frames respectively. All four
vehicle plate readings required review. Leading candidates were `UP16DF8031`,
`UP16OF8031`, `UP16DF8030` and `UP16DF8031`; none met the agreement threshold.
The supplied expected label `UP60F8031` was not reproduced. Recognition accuracy
is therefore unresolved, even though invalid finalization and overconfident
presentation have been repaired. Detailed evidence is in the ignored local file
`outputs/ocr_review/final_video_results.json`. The 13 attempts in clip 1 cover
multiple tracks; the cap remains 12 per track.

Browser verification passed using recorded real-video results with intercepted
API responses: the review label and source plate crop rendered, with no JavaScript
errors. This verifies presentation, not live upload/database integration.
