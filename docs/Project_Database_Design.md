# Project Database Design

## Identity and ownership

`dim_entities` represents Foodpanda branches. The stable identity is
`(platform, platform_entity_key)`, where the key is the vendor code extracted
from the canonical restaurant URL. `entity_name` is mutable.

`dim_brands` and `bridge_brand_branches` are shared reference data. The bridge
has a unique `entity_id`, so each branch belongs to at most one brand. A trigger
rejects mappings to non-Foodpanda entities.

```mermaid
erDiagram
  DIM_BRANDS ||--o{ BRIDGE_BRAND_BRANCHES : contains
  DIM_ENTITIES ||--o| BRIDGE_BRAND_BRANCHES : membership
  DIM_ENTITIES ||--o{ FACT_REVIEW_ABSA_RESULTS : classifies
  SCRAPE_ENTITIES ||--o{ SCRAPE_RUNS : launches
  SCRAPE_ENTITIES ||--o{ SCRAPE_SCHEDULES : schedules
  ETL_RUNS ||--o| SCRAPE_RUNS : audits
```

## Core tables

| Table | Important columns and constraints |
|---|---|
| `dim_entities` | `entity_id`, mutable `entity_name`, `platform='foodpanda'`, required `platform_entity_key`, metadata, unique stable key |
| `dim_brands` | `brand_id`, unique case-insensitive `brand_name`, timestamps |
| `bridge_brand_branches` | `brand_id`, unique `entity_id`, `created_at` |
| `fact_review_absa_results` | `feedback_id`, `entity_id`, timestamp, text, aspect, sentiment, confidence; unique review/aspect/sentiment observation |
| `etl_runs` | pipeline status, row/document counts, timestamps, error and metadata |
| `scrape_entities` | owner, URL, branch name, `max_reviews` 1–500, fallback/pipeline flags |
| `scrape_runs` | owner-scoped live execution and progress |
| `scrape_schedules` | owner-scoped cron expression and IANA timezone |

## MongoDB collections

- `contents`: raw restaurant metadata only—canonical URL, vendor code, display
  name, overall rating, diagnostics, and scrape timestamps.
- `feedbacks`: raw reviews carrying the vendor code.
- `cleaned_feedbacks`: normalized review text plus stable branch key.
- `absa_processed_feedbacks`: aspect/sentiment output plus stable branch key.

## Analytics views

`views.sql` defines review-only overview, aspect, trend, and entity-aspect views.
Every analytics view uses `security_invoker` so caller permissions remain in
force.

## Security

- All FastAPI application endpoints require authenticated Supabase JWTs.
- Scrape management tables use owner-scoped RLS.
- Direct anonymous and authenticated writes to brand mappings are revoked.
- Shared brand writes occur through authenticated backend services.
- No frontend Data API grants are required for these objects.

## Upgrade path

1. Apply `20260809_prepare_foodpanda_branch_identity.sql`.
2. Run `scripts/reconcile_foodpanda_branches.py` until its dry-run has zero
   unresolved facts, then run its confirmed mode.
3. Apply `20260809_retire_facebook_and_finalize_review_schema.sql` during the
   verified maintenance cutover.
4. Reapply `views.sql`.

Fresh databases use `init_db.sql`, which already represents the final state.
