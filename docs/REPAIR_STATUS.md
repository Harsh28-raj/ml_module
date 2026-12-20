# Repair status — 6 December 2026

Current authentication, persistent jobs, camera preview and deployment status: [HARDENING.md](HARDENING.md). The earlier limitations below are superseded where that report records a change.

## Implemented

- OCR cleanup preserves valid series letters before the final four digits. Regression tests cover I, T and O, with and without the country prefix.
- Video processing waits for frame OCR before finalizing tracks, preventing late observations from recreating finalized tracks. This intentionally trades frame overlap for correct ordering; throughput must be measured.
- Plate detector inference uses its existing lock to serialize access to the shared predictor.
- The job queue rejects overload, drains during shutdown and supports restarting its executor. Unaccepted video jobs remove their temporary upload and return HTTP 503.
- Vehicle history is exposed for reports, trajectory lookup respects data mode, and zero-valued coordinates are preserved.
- Search subscriptions expire without holding a background request open for ten minutes; repeated searches refresh the expiry.
- Tests use current buffer, tracker and ReID APIs and distinguish frame processing from bounded OCR attempts.
- Frontend reports no longer silently replace history failures with empty history. Plate-search parsing handles the suggested `Search plate ...` syntax. The API defaults to the local backend, and dependency updates clear the reported npm audit findings.

## Accuracy evaluation

The supplied best.pt is the plate detector; OCR uses EasyOCR. Improving detection metrics is not the same as improving exact plate reading. No model weights have been retrained or replaced in this repair.

Run `python -m scripts.benchmark_current_ocr --images PATH` from the backend root to evaluate the current plate-reading stage using benchmark/ground_truth.json. All 45 scored images are absent from this clone; the command explicitly refuses to produce a score with missing inputs. The old scripts/benchmark_ocr.py evaluates the legacy pipeline.

Restore the labeled images, run a baseline and candidate on the same held-out set, inspect false readings, and evaluate representative video sequences separately. Do not tune on the final test set. Additional training requires a representative labeled training/validation split and compute appropriate to the training run. No measured accuracy improvement is claimed yet.

## Follow-up status

See [LOCAL_VERIFICATION.md](LOCAL_VERIFICATION.md) for the subsequent successful database, real-video API and browser checks. The list below records the earlier work queue; verified items are superseded by that report.

## Earlier work queue

- Database migration and persistence tests on an isolated PostgreSQL/pgvector database, followed by real-video end-to-end checks.
- Concurrent same-camera video isolation, error/cancellation cleanup, model resource limits and inference throughput tests.
- Authentication/authorization, bounded uploads, durable jobs, event failure handling, and production deployment controls described in PRODUCTION.md.
- Frontend browser workflow tests, remaining lint warnings, report pagination, and real camera streaming integration.

These changes are a verified repair stage, not a claim that every project bug has been found or that production readiness is complete.
