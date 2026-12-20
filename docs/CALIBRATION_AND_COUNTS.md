# Camera regions and line counts

Open `/calibration`, select a camera, and load a still frame with the same crop,
orientation and aspect ratio as its videos. The reference image stays in browser
memory; only normalized geometry and dimensions are saved. Administrators can
edit; other roles can inspect saved configurations and counts.

Draw a road inclusion polygon, an exclusion polygon, or a two-point counting
line. Give it a name and select **Add shape**. Toggle **Enable regions and counting
lines** only after checking the reference alignment, then save. Coordinates must
be normalized within the frame; degenerate, duplicate and self-intersecting
geometry is rejected. Save uses a version check to avoid overwriting another edit.

Region filtering tests vehicle bounding-box centers before tracking. Multiple
inclusion regions form a union; exclusions take precedence, including boundaries.
This does not crop the detector input or guarantee a GPU speed improvement.

New video uploads snapshot calibration and version. Existing jobs and retries
keep their original snapshot. A materially different aspect ratio fails explicitly
instead of silently applying misaligned regions. Correct the camera configuration
and upload again to use a new snapshot. No existing camera was enabled by this work.

Counting lines detect transitions between stable sides of a finite line segment.
A 0.005 normalized-distance deadband suppresses jitter; a track contributes at
most once per line per direction during its lifetime. Crossing the infinite
extension beyond a line endpoint does not count. Directions are relative to
endpoint order (`negative_to_positive` / `positive_to_negative`), not automatic
road-entry/exit labels. Re-identification is not required for line crossing.

Crossing events have stable job/camera/track/line/direction IDs and are inserted
with conflict handling, so replay of those same events does not inflate counts.
The result includes per-line direction totals, and `/api/v1/analytics/line-crossings`
groups stored counts by camera, line, source and calibration version. The page
shows those groups and warns if the 1,000-group limit is reached.

`video_time` is seconds into the uploaded video. `observed_at` is ingestion time,
not a verified physical capture time. Cancelled jobs can leave earlier counted
crossings. A new upload is a new job and can legitimately count the footage again.
Tracker fragmentation can still overcount; benchmark with labeled camera footage
before using totals as traffic ground truth. Occupancy and speed estimation are
not implemented by this line-counter feature.

Verification: unit tests cover inclusion/exclusion boundaries, disabled mode,
aspect mismatch, invalid/touching polygons, direction, jitter, endpoint misses,
repeated-crossing limits, filtering before tracking and video event emission.
`scripts.validate_calibration` checks version conflicts, validation and replay-safe
database counts, rolling back fixtures. `scripts.validate_calibration_browser`
checks drawing, save and reload with a synthetic frame, and simulated preview
error recovery. Its test camera is removed. Physical-camera accuracy remains open.

## Evaluate crossing events

Manually review representative footage and prepare a ground-truth CSV with
`clip,line,direction,time_seconds` columns. Use the calibration's line IDs,
the line direction values above, and seconds measured from the start of the
same clip. Choose clip identifiers consistently; do not infer labels from model
predictions. A header-only ground-truth file represents a reviewed clip with
no crossings, not an unreviewed clip.

Export a single job's predictions to a new file, then compare with a chosen
time tolerance:

```powershell
python -m scripts.export_line_crossings --job-id JOB_ID --clip CLIP_ID --output outputs/count_predictions.csv
python -m scripts.evaluate_line_counts --ground-truth PATH_TO_REVIEWED_CSV --predictions outputs/count_predictions.csv --tolerance 1.0
```

The export refuses to overwrite an existing file. Check the job ID: zero rows
may mean no events or an incorrect ID. The evaluation matches crossings only
within the same clip, line and direction, and reports matched, missed, extra,
precision and recall. A tolerance can pair distinct nearby vehicles; inspect
edge cases and report the chosen tolerance. These scripts do not verify labels,
evaluate occupancy, or establish field accuracy without representative footage.
