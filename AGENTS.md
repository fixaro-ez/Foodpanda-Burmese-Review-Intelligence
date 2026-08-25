# AGENTS.md

## Product boundary

This repository is a Foodpanda-only Burmese review-intelligence platform. A
Foodpanda restaurant listing is a branch. Brands are shared reference records
whose branch membership is managed manually after scraping/export.

- Do not add another ingestion source without an explicit product decision.
- `contents` stores raw Foodpanda restaurant metadata only.
- The analytical path is `feedbacks` → `cleaned_feedbacks` →
  `absa_processed_feedbacks` → `fact_review_absa_results`.
- Applied historical migrations are immutable. Runtime retirement terms may
  appear only in historical migrations and the one-time retirement utility.

## Prerequisites

- MongoDB: `docker-compose up -d`
- Root `.env`: PostgreSQL export credentials
- `backend/.env`: Supabase auth, PostgreSQL, MongoDB, and Google API settings
- Root `.venv` with Python dependencies
- Node.js 20+ for `frontend/`
- Windows deployment uses Task Scheduler, not cron

All Python commands run from the repository root with `PYTHONPATH=src`.

## Commands

```powershell
# Scrape one Foodpanda branch (1–500 reviews; default 100)
$env:PYTHONPATH='src'
python -m burmese_absa --url '<restaurant_url>' --entity '<Branch Name>' --max-reviews 100 --headless

# Review-only pipeline
python -m burmese_absa.clean_feedbacks
python -m burmese_absa.clean_feedbacks --reprocess
python -m burmese_absa.clean_feedbacks --status
python -m nlp.run_absa_pipeline
python -m nlp.run_absa_pipeline --device cuda --batch-size 64
python -m nlp.run_absa_pipeline --status
python -m nlp.export_to_postgres
python -m nlp.export_to_postgres --dry-run
python -m nlp.export_to_postgres --status

# JSON backfill (Foodpanda exports only)
python -m burmese_absa.ingest_to_mongo <file.json>

# Backend
Set-Location backend
uvicorn app.main:app --reload --port 8000

# Frontend
Set-Location frontend
npm run dev
npm run test
npm run lint
npm run build
```

## Tests

```powershell
$env:PYTHONPATH='src'
python -m unittest tests.test_foodpanda

Set-Location backend
..\.venv\Scripts\python.exe -m pytest tests

Set-Location frontend
npm run test
npm run lint
npm run build
```

## Database migrations

Apply in order:

```text
init_db.sql (fresh installations only)
migrations/20260731_brand_benchmark_impact.sql
migrations/20260801_etl_health_scrape_management.sql
migrations/20260801_pipeline_default_and_integrity.sql
migrations/20260801_scrape_schedule_fk_index.sql
migrations/20260802_security_and_integrity_hardening.sql
migrations/20260802_review_level_sentiment_views.sql
migrations/20260802_remove_social_post_classifications.sql
migrations/20260804_five_aspect_model_cutover.sql
migrations/20260809_prepare_foodpanda_branch_identity.sql
migrations/20260809_retire_facebook_and_finalize_review_schema.sql
migrations/20260824_brand_write_compatibility.sql
views.sql
```

The two 20260809 migrations are the forward-only upgrade path. Run
`scripts/reconcile_foodpanda_branches.py` between them. `init_db.sql` represents
the final Foodpanda-only state and is not applied over an existing database.
The 20260824 compatibility migration is safe to apply while an installation is
paused before the final cutover; it preserves existing data and becomes a no-op
after the final schema is in place.

## Cutover safety

- `scripts/retire_facebook.py` defaults to dry-run.
- Confirm mode requires the exact confirmation token and an external archive
  directory outside this repository.
- Archive checksums and disposable MongoDB/PostgreSQL restore verification must
  succeed before purge is available.
- Run `scripts/reconcile_foodpanda_branches.py` in dry-run first. It must resolve
  every fact row to one vendor code before the retirement migration.
- Never run cutover utilities during normal development or automated tests.

## Architecture

### Data pipeline

- `src/burmese_absa/scraping/foodpanda.py`: structured API collection with a
  Playwright browser fallback; both honor `max_reviews`.
- MongoDB `contents`: canonical URL, vendor code, display name, overall rating,
  diagnostics, and scrape timestamps.
- MongoDB review collections: raw, cleaned, and processed feedbacks.
- `src/nlp/export_to_postgres.py`: stable-key branch resolution and idempotent
  long-format fact export.

### Backend

- FastAPI at `backend/app/main.py`; all application routes require Supabase JWT.
- Thin routers and service-layer business logic.
- Owner-scoped RLS for scrape runs. Legacy saved-target and schedule tables are retained only for rollback and have no runtime API.
- Shared `dim_brands` and `bridge_brand_branches` reference data; direct client
  writes are denied and changes go through authenticated backend routes.
- Migrations are authoritative; services must not create schema at runtime.

### Frontend

- Next.js 16 / React 19, dark-first, shadcn primitives, Recharts, Zustand global
  filters, TanStack Query server state, and Supabase auth.
- `/scraping` is the only scrape manager.
- Dashboard shows Branch Performance.
- Analytics has Overview plus Brand and Branch benchmark modes.

### PostgreSQL model

| Object | Purpose |
|---|---|
| `dim_entities` | Foodpanda branches, unique by `(platform, platform_entity_key)` |
| `dim_brands` | Shared brand names |
| `bridge_brand_branches` | One-brand-at-most membership for each branch |
| `fact_review_absa_results` | One row per review/aspect/sentiment observation |
| `etl_runs` | Review-pipeline audit log |
| `scrape_runs` | Owner-scoped manual scrape management and progress |

Analytics views are declared in `views.sql` with `security_invoker`.

## Benchmark rules

- Reviews are `COUNT(DISTINCT feedback_id)` within the selected comparison set.
- Observations exclude `no_aspect`.
- Net aspect sentiment is `(positive - negative) / classified observations`;
  neutral remains in the denominator.
- Branch conclusion threshold: 10 distinct reviews.
- Brand conclusion threshold: 30 distinct reviews.
- Aspect gap threshold: both cells need 5 observations.
- Advantage threshold: absolute net difference at least 0.10.
- Low-sample rows remain visible but have no rank, winner, or gap claim.
- Branch rank: net sentiment descending, review count descending, normalized
  branch name ascending.
- Review share describes only the selected comparison set.

## Key conventions

- Stable branch identity comes from the Foodpanda vendor code extracted from a
  canonical restaurant URL; display names are mutable.
- `max_reviews` defaults to 100 and must remain within 1–500 at every boundary.
- ABSA taxonomy: `product_quality`, `fulfillment_and_speed`, `price_and_value`,
  `staff_and_service`, `variety_and_availability`.
- Sentiments: `Positive`, `Negative`, `Neutral`.
- Burmese Unicode, digits, and month names are first-class.
- Frontend sentiment colors must use semantic tokens, never generic red/green.
