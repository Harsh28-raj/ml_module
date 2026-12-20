# Legacy manual scripts

These one-off migration, inspection, video and API scripts were previously in the repository root. They may use local filenames, hard-coded endpoints or mutate a database. Inspect each script and configure its inputs before use. Run from the repository root as a module, for example `python -m scripts.legacy.check_live_data`, so root-relative paths and imports remain available. They are not a substitute for the tests in `tests/` or Alembic migrations.
