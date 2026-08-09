# Foodpanda Burmese Review Intelligence

An authenticated review-intelligence platform for Foodpanda restaurant
branches in Myanmar. It collects reviews, cleans Burmese/Zawgyi text, runs a
two-stage five-aspect ABSA model, and supports guarded brand and within-brand
branch benchmarking.

## Architecture

```mermaid
flowchart LR
  F["Foodpanda API + browser fallback"] --> M["MongoDB"]
  M --> C["Burmese review cleaning"]
  C --> A["Aspect + sentiment models"]
  A --> P["PostgreSQL review warehouse"]
  P --> B["Authenticated FastAPI"]
  B --> N["Next.js dashboard"]
```

Each restaurant listing is a branch identified by its stable vendor code.
Display names may change. Brands and branch membership are maintained manually
after a successful scrape/export.

## Quick start

```powershell
docker-compose up -d
$env:PYTHONPATH='src'

# Collect up to 100 reviews and persist raw data
python -m burmese_absa --url '<foodpanda_restaurant_url>' --entity '<Branch Name>' --max-reviews 100 --headless

# Review-only analytical pipeline
python -m burmese_absa.clean_feedbacks
python -m nlp.run_absa_pipeline
python -m nlp.export_to_postgres

# API
Set-Location backend
..\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# UI (separate terminal)
Set-Location frontend
npm install
npm run dev
```

See `.env.example` files and [AGENTS.md](./AGENTS.md) for prerequisites and the
full command matrix.

## Product areas

| Route | Purpose |
|---|---|
| `/dashboard` | KPIs, trends, aspect health, drivers, and Branch Performance |
| `/analytics` | Overview, brand comparison, and branches-within-brand workspace |
| `/entities` | Branch list, manual brand mapping, and review evidence |
| `/scraping` | Manual Foodpanda scraping, live progress, and removable run history |
| `/chat` | Read-only natural-language analysis and evidence questions |
| `/mining` | Association rules and entity clusters |

## Benchmark contract

- Review count: distinct feedback IDs.
- Observation count: classified aspect/sentiment rows excluding `no_aspect`.
- Net aspect sentiment: `(positive - negative) / classified observations`,
  including neutral observations in the denominator.
- Branch conclusions require 10 reviews; brand conclusions require 30.
- Aspect gap claims require at least five observations in both cells and an
  absolute net difference of at least 0.10.
- Low-volume metrics remain visible but cannot receive a rank or claim.
- Review share covers only the branches selected for comparison.

## Data model

MongoDB holds raw restaurant metadata and review pipeline stages:

```text
contents
feedbacks → cleaned_feedbacks → absa_processed_feedbacks
```

PostgreSQL uses:

```text
dim_entities
dim_brands
bridge_brand_branches
fact_review_absa_results
etl_runs
scrape_runs
```

Fresh databases use `init_db.sql`. Existing installations apply migrations in
the order documented in [AGENTS.md](./AGENTS.md). The one-time retirement and
reconciliation sequence is documented in
[docs/facebook-retirement-runbook.md](./docs/facebook-retirement-runbook.md).

## Verification

```powershell
$env:PYTHONPATH='src'
python -m unittest tests.test_foodpanda

Set-Location backend
..\.venv\Scripts\python.exe -m pytest tests

Set-Location ..\frontend
npm run test
npm run lint
npm run build
```

For a presentation flow, use
[docs/FOODPANDA_BRANCH_DEMO.md](./docs/FOODPANDA_BRANCH_DEMO.md).
