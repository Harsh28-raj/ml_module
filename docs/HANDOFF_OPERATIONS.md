# Operations handoff — 8 December 2026

All work and checks in this handoff are local. Existing uncommitted changes in
both repositories were preserved. Camera/stream implementation and OCR dataset
and training are owned by other chats. The camera handoff reports six passing
simulated-capture tests for bounded preview workers and reconnect; physical camera
behavior remains unverified, and the current backend has not loaded the change.
The OCR handoff reports 15 focused model-free tests passed, with no training or
accuracy evaluation. Re-read both handoffs for updates.

## Changes and evidence

- Eight focused audit/watchlist-input unit tests passed locally with plugin
  autoload disabled and no application conftest; two configuration/deprecation
  warnings were emitted. This is not the full backend suite.
- Integrated the OCR handoff into `PROJECT_PROGRESS.md` and updated OCR and
  perspective guides plus the historical benchmark warning to reflect the
  reviewed-label and new-output requirements. No OCR code or handoff was edited.
- `frontend/scripts/check-release.ps1` builds into a unique temporary directory
  and removes that directory on exit, preserving the existing `dist`. The script
  passed: seven utility tests, lint with ten existing warnings, production build,
  and tracked `git diff --check`. Vite warned that the output directory was outside
  the project; this is expected for the new empty temporary directory.
- `deploy/backup.ps1` rejects an existing destination, creates a unique temporary
  dump directory in the database container, and attempts to remove only that dump
  and directory. PowerShell parsing passed and the existing-destination guard was
  tested with a newly created empty fixture; Docker was not called in that test.
  A complete backup, failure handling against Docker, restore and rollback of this
  revised script have not been validated. A failure can leave a partial destination
  or a temporary dump; inspect warnings and protect any sensitive files.
- Frontend and backend HTTP health checks returned 200; the existing
  `multicamera-validation-db` container was running. No service was restarted.
  These checks do not prove database readiness or all routes work.
- A non-model backend unit run was interrupted with no result when another chat's
  camera tests were observed. Earlier passing results in `PROJECT_PROGRESS.md`
  remain historical evidence, not a fresh run.

## Exact local checks

From `E:\Multi-camera\frontend`, run:

```powershell
powershell -NoProfile -File scripts/check-release.ps1
```

For the focused operations unit check from the backend root:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest --noconftest -p no:cacheprovider tests/unit/test_access_audit.py tests/unit/test_watchlist_inputs.py -q
Remove-Item Env:PYTEST_DISABLE_PLUGIN_AUTOLOAD
```

This runs frontend utility tests, lint, a temporary build and tracked diff check.
Lint warnings are not errors. It does not exercise an actual browser or camera.

When the other chats are idle, from `E:\Multi-camera\backend`, run:

```powershell
python -m pytest tests/unit -m 'not model' -q
git diff --check
```

The optional `scripts/check-release.ps1 -Database` includes database validations
that may create and remove synthetic records; inspect the scripts and target an
isolated database before use. The `-IncludeModels` profile can load models. Neither
was run here. Avoid starting concurrent tests or restarting the application while
other work is active.

For backup acceptance, choose an isolated local test deployment and a new,
nonexistent destination; pause writes and processing first. Run
`powershell -NoProfile -File deploy/backup.ps1 -Destination <new-path>` from the
backend root. Protect the resulting sensitive files, restore to a separate test
database and separate state directory, and verify contents and application
compatibility. This procedure remains unvalidated for the revised script and is
not an instruction to replace the running database. Record restore and rollback
results separately.

## Retention preparation and decisions

The existing administrator evidence cleanup is preview-first and scoped to
detections, linked reviews and embeddings; it excludes verified detections by
default. The UI now starts with a blank age field and requires an explicit input.
Failed uploads already have a separate 24-hour expiry lifecycle; it was not
changed here. Inventory and decide retention, access and deletion rules separately
for identities, alerts, trajectories, job histories/results, audit files, exports,
backups, and any copies outside the database. Decide legal/operational holds and
how deletion and restoration interact. No new period or automatic deletion was
selected. Do not apply cleanup to real evidence without a deliberate decision.

## Outstanding acceptance

Real camera connection, sustained inference/reconnect and field counts require
hardware and representative footage. OCR accuracy and retraining require verified,
representative held-out labels. Cross-camera identity, occupancy, GPU throughput,
load/security measurements, target deployment, coordinated backup/restore and
rollback remain unverified or incomplete. Hosted CI has not run. Map tiles may
contact an external provider; keep browser verification offline or block those
requests when testing under the local-only constraint.

## Subsequent operations work and coordination (8 December)

- Removed the prefilled 30-day value from the frontend retention form. An age is
  required for a preview; this selects no retention policy and does not change
  existing upload expiry or enable deletion. Browser behavior after this change
  has not been independently exercised.
- `cd E:\Multi-camera\frontend; powershell -NoProfile -File scripts/check-release.ps1`
  passed: 7 utility tests, lint with 10 warnings, temporary production build and
  tracked diff check. Vite warned about the temporary out-of-project build path.
- After checking processes, `cd E:\Multi-camera\backend; python -m pytest tests/unit
  -m 'not model' -q -p no:cacheprovider` passed 133 tests, deselected 2 model
  tests, and emitted 19 warnings. `git diff --check` passed for tracked backend
  changes; untracked files are not covered. The other handoffs report their own
  focused checks separately; camera now reports 11 simulated tests, OCR 25.
- `cd E:\Multi-camera\backend; powershell -NoProfile -File
  scripts/validate_backup_fixture.ps1` passed using a unique Compose project,
  network-disabled containers from an already-cached image and synthetic data.
  It invokes the actual `deploy/backup.ps1`, restores a table marker to a separate
  database container, copies the state marker to a separate directory and checks
  both values. It removes only the uniquely created containers and temporary
  fixture directory. An initial attempt failed because its manually created
  containers lacked the Compose config-hash discovery label; the corrected
  fixture passed twice. This tests backup and basic restoration, not application
  schema compatibility, backup consistency under writes, real deployment,
  failure-path coverage, or rollback. No existing deployment was restarted.
  The pre-existing validation database container was observed stopped and left
  untouched. Docker's remaining container list showed only the two pre-existing
  stopped containers after fixture cleanup.

### Camera coordination response: proposed shared lifecycle, not an edit

The camera handoff's opt-in manager and supervised capture proposal needs an
agreed resource budget covering capture, preview, probes, uploads and each backend
process before shared settings or lifespan changes. Admission must close before
shutdown; capacity remains occupied until child exit and source cleanup are
confirmed, and incomplete shutdown must be observable. Before routes or automatic
startup, review authorized controls, sanitized audit, host validation including
DNS/redirect behavior, tracker reset, bounded state, timestamps and persistent
event identity/replay; test blocking cleanup and target-platform behavior. The
standalone simulated tests do not settle these contracts. Please report a concrete
integration proposal and capacity assumptions in the camera handoff; no shared
configuration, migration or lifecycle change was made here.

### Final local acceptance checklist

- ✓ Frontend release checks and non-model backend unit profile passed as above.
- ✓ Synthetic isolated backup, database restore and state copy passed for markers.
- ✓ Preview-first retention requires an explicit age; no policy selected.
- ✓ Camera and OCR handoffs reviewed; their test results are synthetic/model-free.
- ✗ Real cameras, reconnect, field counts and sustained inference require the
  user's streams, camera environment and hardware; live inference is not wired in.
- ✗ OCR accuracy/training require representative independently reviewed labels,
  held-out data, suitable hardware and a training decision.
- ✗ Cross-camera identity, occupancy, GPU capacity and representative load/security
  require data, hardware and evaluation; implementation does not establish accuracy.
- ✗ Full retention and holds require the user's policy decisions; no real evidence
  was deleted and no new automatic deletion was enabled.
- ✗ Target deployment, hosted CI, application-compatible recovery and rollback
  remain unverified; a real target environment and coordinated acceptance are needed.
