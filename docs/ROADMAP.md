# Roadmap

Prioritized from the gaps recorded in [PROJECT_COMPLETE_GUIDE.md](PROJECT_COMPLETE_GUIDE.md)
(section 5–6), [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md) and [RENDER.md](RENDER.md).
Hosting today: frontend on Vercel, API-only backend on Render free tier
(`ML_ENABLED=false`), Postgres on Neon; video/ML processing runs on a local
machine against the same database. Each item ends with a "done when" check.
No item is complete until that check has been run and recorded.

## Now — make the hosted demo reliable

1. **Backend answers on Render.** Fix start-up (env values, migrations, port binding).
   *Done when:* `python scripts/smoke_live.py` passes end to end through the Vercel URL.
2. **Manual browser pass.** Run the checklist in RENDER.md "Post-deploy verification",
   including Safari.
   *Done when:* every checklist step is recorded as passed or has an issue filed.
3. **Run hosted CI once.** `.github/workflows/local-checks.yml` exists but has never run on
   GitHub.
   *Done when:* the unit and schema jobs are green on `main`, and a frontend workflow
   (lint, test, build) is green too.
4. **Secrets and old resources.** Delete the old Neon project (`ep-muddy-scene…`);
   rotate any credential that was ever pasted into chat, logs or a shell history;
   confirm `.env*` and `.vercel` stay ignored in both repos.
   *Done when:* only one Neon project exists and `git log -p | grep` finds no
   connection string or password hash.
5. **Decide demo data on the shared DB.** Either load it with `manage_demo.py reset`
   (see RENDER.md) or leave the hosted site real-data-only, and say which on the login
   page or README.
   *Done when:* the hosted dashboard shows the intended data set and the choice is
   documented.

## Next — operate it like a service

6. **Uptime monitoring.** External check of `/health` and `/ready` through the Vercel
   URL with alerting to the owner.
   *Done when:* a deliberate outage (e.g. suspending the service) produces an alert.
7. **Cold starts.** The free instance sleeps after 15 idle minutes and the next request
   takes roughly 30–60 s. Options: accept it and show a "waking the server" message in
   the UI; move to a paid always-on instance; or a keep-warm ping (uses free-tier instance
   hours; check Render's current free-tier policy before relying on it).
   *Done when:* the choice is written down and the login page behaves acceptably on a
   cold start.
8. **Durable state on hosted deploys.** Job history, access audit log and retention
   preview tokens live in `state/`, which Render wipes on restart.
   *Done when:* the audit log (at least) is stored in the database and survives a
   redeploy.
9. **Security hardening.** Login rate limiting is per process and in memory; add
   security headers (CSP, HSTS, frame-ancestors) on Vercel; review session lifetime and
   account rotation via `AUTH_ACCOUNTS_JSON`; run `pip-audit` / `npm audit`.
   *Done when:* a header scan shows the agreed headers and dependency audits have no
   unaddressed high-severity findings.
10. **Retention policy.** Only scoped evidence cleanup exists. Define rules for other
    data, holds, backups and who approves deletion.
    *Done when:* a written policy exists and the retention preview/apply covers every
    data class it names.
11. **Backups and restore.** Use Neon point-in-time restore or scheduled dumps.
    *Done when:* a restore into a fresh branch has been performed and the smoke test
    passes against it.

## Later — accuracy and scale

12. **OCR evaluation dataset.** Collect representative, permitted images from the
    intended cameras; independently review labels; freeze a held-out split with the
    existing split checker.
    *Done when:* a fingerprinted held-out set exists and baseline OCR metrics on it are
    recorded (no retraining decision before this).
13. **Field count accuracy.** Line counts work but are unmeasured in the field;
    occupancy is not built.
    *Done when:* counts from at least one calibrated real camera are compared with
    manual ground truth and the error is reported.
14. **Cross-camera identity accuracy.** Measure false matches and fragmentation on
    representative data.
    *Done when:* precision/recall of journey linking are recorded on a labeled set.
15. **Multi-process job queue.** The queue is single-process; the replay guard does not
    give distributed exactly-once processing.
    *Done when:* two workers process jobs from a shared queue (e.g. Postgres- or
    Redis-backed) without duplicate results in a test.
16. **Live-ingestion integration.** The session manager and supervised capture exist
    but are not wired into app lifecycle, routes, inference or persistence.
    *Done when:* after the lifecycle/shutdown and resource-budget contracts are agreed,
    a real camera stream runs for a sustained period with reconnects, bounded memory and
    persisted detections.
17. **GPU processing host.** Render cannot run the models; processing stays local until
    a GPU or larger CPU host is chosen.
    *Done when:* a hosted worker processes an uploaded video into the shared database.
18. **Optional layers** (weather, incidents) — deferred until 12–16 are validated.
