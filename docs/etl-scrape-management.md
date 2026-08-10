# ETL and Scrape Management

## Scrape lifecycle

1. An authenticated owner creates or launches a Foodpanda branch target.
2. The collector tries the structured review API and falls back to the browser
   review surface when required.
3. Both strategies stop at `max_reviews` (default 100, range 1–500).
4. Raw restaurant metadata and reviews are upserted idempotently into MongoDB.
5. Full pipeline runs clean → five-aspect ABSA → PostgreSQL review export.
6. `scrape_runs` and `etl_runs` expose progress and terminal diagnostics.

Saved targets, schedules, and runs remain owner-scoped through RLS. A schedule
cannot launch a second concurrent run for the same target.

## Readiness

The readiness surface checks only:

- MongoDB
- five-aspect and sentiment model sources (complete local checkpoints when
  present, otherwise the two public Hugging Face checkpoints)
- PostgreSQL

The repository intentionally ignores the multi-gigabyte `models/` directory.
On a fresh clone, the first ABSA run downloads and caches both checkpoints, so
Internet access is required for that first run only.

The backend also retains the loaded model pair for later scrape runs. A backend
restart makes the next ABSA run cold again, but subsequent runs reuse the warm
models. PostgreSQL publication resolves all branch IDs in one query and uses
bulk inserts; it must not perform one remote lookup per review. The scrape UI
reports cleaning, model/ABSA, export, and finalization as separate phases.

No unrelated credential or content-pipeline status belongs in readiness.

## Stable branch propagation

The Foodpanda vendor code is written to restaurant metadata and every review,
then preserved through cleaning and ABSA. Export resolves `entity_id` from the
stable key, never from the display name.

## Operational verification

```powershell
$env:PYTHONPATH='src'
python -m burmese_absa.clean_feedbacks --status
python -m nlp.run_absa_pipeline --status
python -m nlp.export_to_postgres --status

Set-Location backend
..\.venv\Scripts\python.exe -m pytest tests/test_scraping.py tests/test_etl_health.py
```

Cancellation is cooperative between collection steps. Browser resources and
database audit records must still reach a terminal state after cancellation.
