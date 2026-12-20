# Local improvement roadmap

All changes remain in the local repositories. No push or remote publication is
part of this work. Existing uncommitted changes are preserved.

| Order | Work | Status |
| --- | --- | --- |
| 1 | OCR evidence review, corrections and audit history | Complete locally: API and browser workflow verified |
| 2 | Reviewed crop export and OCR benchmark metrics | Tooling complete locally: populated export and metrics verified; real dataset pending |
| 3 | Perspective correction with measured regression comparison | Optional implementation and synthetic comparison complete; real-data activation pending |
| 4 | Training workflow and held-out evaluation | Pending verified diverse dataset |
| 5 | Adaptive frame selection | Bounded selection implemented; broader measurement pending |
| 6 | GPU acceleration and batching | Pending compatible hardware/capacity validation |
| 7 | Processing dashboard and resource metrics | Complete locally; browser checked |
| 8 | Job cancellation and safe retry | Complete locally; single-process queue |
| 9 | Camera reconnect and stream health | On-demand one-frame check implemented; continuous ingestion, reconnect and field validation pending |
| 10 | Camera regions and counting-line calibration | Complete locally; field validation pending |
| 11 | Evidence-based vehicle search | Complete locally |
| 12 | Confirmed journey timeline | Human-verified sightings implemented locally |
| 13 | Reviewed watchlist workflow and deduplication | Complete locally |
| 14 | Traffic counts and occupancy | Line counts implemented; field accuracy and occupancy pending |
| 15 | Durable queue and duplicate protection | Local persistence and same-event replay guard; distributed processing pending |
| 16 | Retention, audit and access controls | Roles, audit and explicit evidence cleanup implemented; complete retention policy pending |
| 17 | Query measurements, indexes and pagination | Bounded queries implemented; representative measurements pending |
| 18 | Deployment checks and rollback validation | Local checks passed; target deployment and rollback validation pending |

Stages are marked complete only after their checks pass. Features requiring
training data, actual cameras, or compatible hardware are not represented as
validated by code alone.

The detailed tick/cross checklist and verification record are in [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md).
