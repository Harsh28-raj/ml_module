# Reviewed OCR data preparation

This workflow prepares evidence for a later decision; it does not verify labels,
train a model, or establish accuracy. Follow applicable local access and
retention rules for source images and review records.

## Collection and review

1. Define the intended use and sampling plan before collecting examples: cameras,
   locations, time periods, lighting, weather, plate types, crop quality and
   other conditions that matter in deployment. Record selection criteria and
   known gaps. An export of available reviews is convenience sampling and may
   not represent the target population.
2. Preserve references to the original source, camera, clip or capture time,
   image hash, review version, and review decisions in an access-controlled
   provenance record. Retain the original evidence according to local policy.
   Record reviewer identity or role, review date, disagreements and their
   resolution. A manifest alone does not prove an independent review occurred.
3. Verify plate text against source evidence independently and resolve conflicts.
   Mark unreadable or unresolved cases unknown; do not guess or turn missing
   text into a negative. An empty string is reserved for an explicitly reviewed
   negative appropriate to the evaluated stage. Confirm the intended meaning
   of negatives before reporting a false-read rate.
4. Export into a new directory using `python -m scripts.export_review_benchmark
   --output NEW_DIRECTORY`. Inspect missing-image and duplicate-review counts;
   reconcile all duplicate or conflicting rows using the source evidence. The
   exporter supplies positive verified reviews, not a representative collection
   or a verified-negative set. Assign independent groups: its vehicle ID is
   only a hint and can be missing or fail to connect the same vehicle.

## Split, freeze and inspect

Group related observations so a vehicle, clip, or connected set of related
sources appears in only one split, including across cameras and dates. Inspect
near-duplicates and re-encodings manually. Assign the train/development and
held-out sets at the group level without using held-out model outcomes. Record
the assignment method and seed if random, source exclusions, dataset version,
review cutoff, manifest hashes, image hashes, label counts, group counts and
sampling breakdowns. Keep the held-out set access-controlled and unchanged
during development; any changes require a new version and recorded reason.

Manifests contain an `images` array. Each row needs a relative `file`, a `group`
shared by related observations, and a `plate`: uppercase ASCII letters and
digits for a verified positive, `""` for a verified negative, or `null` for an
unknown. If supplied, `sha256` must match the exact image bytes. Use the same
group identifiers consistently in both manifests. Unknown entries require an
image and group for inspection, but must be reviewed or excluded from the final
training and scoring manifests.

From the backend directory, run:

```powershell
python -m scripts.check_ocr_splits --train-manifest TRAIN_LABELS --train-images TRAIN_IMAGES --test-manifest TEST_LABELS --test-images TEST_IMAGES
```

Exit 0 means the automated checks found no exact-byte, supplied-group, or
positive-text overlap and no unknowns. Exit 1 means overlap or unknown labels;
exit 2 means invalid input. Resolve each finding against source evidence and
rerun. Identical plate text is a warning, not conclusive identity evidence.
The output includes a SHA-256 of the exact manifest bytes and an image-map
fingerprint per split: SHA-256 of the UTF-8 compact JSON encoding of the
lexicographically sorted `[file, image_sha256]` pairs, with ASCII escaping.
Record these fingerprints with the dataset version and check output. A manifest
formatting change alters its fingerprint; changing image bytes or their paths
alters the image-map fingerprint. The fingerprints cover only referenced images
and describe bytes observed during that run, not an atomic snapshot. Freeze the
inputs while checking and rerun before use; hashes alone do not prove review.
The checker does not decode images or establish label correctness, independent
review, group completeness, near-duplicate absence, representativeness, or
that the test set was never used in development. Verify these separately.

## Before model work

Freeze the evaluation plan, metrics, and decisions on exclusions before seeing
held-out results. Confirm representative reviewed positives and negatives,
training provenance, independent held-out data and an appropriate training
approach. Inspect running processes and available hardware before loading a
model. Use only locally available dependencies and weights; prevent downloads.
Do not train, replace deployed weights, or claim improvement until the required
data and evaluation are actually available. See `HANDOFF_OCR.md` for commands,
scope, current blockers and shared-file requests.
