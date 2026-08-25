# Agentic Analytics & Burmese Sentiment Platform — Project Report

> **Project Title:** Foodpanda Burmese Review Intelligence Platform  
> **Version:** 0.1.0  
> **Date:** August 2026  
> **Repository:** `fixaro-ez/Agentic-Analytics-Burmese-Sentiment-Platform`

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Problem Statement & Objectives](#2-problem-statement--objectives)
3. [System Architecture](#3-system-architecture)
4. [Technology Stack](#4-technology-stack)
5. [Data Pipeline](#5-data-pipeline)
6. [NLP / Machine Learning](#6-nlp--machine-learning)
7. [Database Design](#7-database-design)
8. [Backend API](#8-backend-api)
9. [Frontend Application](#9-frontend-application)
10. [Authentication & Security](#10-authentication--security)
11. [Benchmarking & Analytics Engine](#11-benchmarking--analytics-engine)
12. [Testing Strategy](#12-testing-strategy)
13. [Deployment & Operations](#13-deployment--operations)
14. [Project Scope & Limitations](#14-project-scope--limitations)
15. [Directory Structure](#15-directory-structure)
16. [Future Work](#16-future-work)

---

## 1. Executive Summary

The **Foodpanda Burmese Review Intelligence Platform** is an end-to-end,
authenticated review-analytics system purpose-built for Foodpanda restaurant
branches in Myanmar. The platform automates the full lifecycle from data
collection through natural language processing to interactive business
intelligence:

1. **Scrapes** customer reviews from Foodpanda Myanmar via a structured API with
   a Playwright browser fallback.
2. **Cleans** Burmese and Zawgyi-encoded text through a five-stage NLP pipeline.
3. **Classifies** each review with a two-stage Aspect-Based Sentiment Analysis
   (ABSA) model — detecting five food-delivery aspects and assigning
   Positive / Negative / Neutral sentiment.
4. **Warehouses** results in PostgreSQL with a dimensional star schema.
5. **Serves** analytics via an authenticated FastAPI backend and a Next.js 16
   dark-first dashboard with brand and branch benchmarking, data mining,
   and natural-language chat.

The system identifies a Foodpanda branch by its stable **vendor code** extracted
from the canonical restaurant URL, making the identity resilient to display-name
changes. Brands and their branch membership are maintained manually through
authenticated backend endpoints.

---

## 2. Problem Statement & Objectives

### Problem

Myanmar's food-delivery market generates large volumes of customer reviews in
Burmese, Zawgyi, mixed-script, and Burglish text. Existing review dashboards
treat all reviews as unstructured text and offer no aspect-level sentiment
breakdown, no brand-level comparison, and no evidence guards for low-sample
conclusions.

### Objectives

| # | Objective | Measured by |
|---|---|---|
| 1 | Automated review collection with configurable limits (1–500) | Scrape success rate, reviews extracted vs. available |
| 2 | Burmese-aware text normalization with Zawgyi detection and conversion | Clean-to-filtered ratio, Zawgyi detection accuracy |
| 3 | Five-aspect sentiment classification | Per-aspect observation counts, zero-aspect rate |
| 4 | Guarded brand and branch benchmarking | Minimum-sample enforcement, evidence-based insights |
| 5 | Authenticated, owner-scoped scrape management | Supabase JWT validation, RLS policy enforcement |
| 6 | Interactive analytics with natural-language chat | Query coverage, Gemini response quality |

---

## 3. System Architecture

### High-Level Data Flow

```mermaid
flowchart LR
    A["Foodpanda Restaurant URL"] --> B["API Collector"]
    B -->|fallback| C["Playwright Browser"]
    B --> D["MongoDB"]
    C --> D
    D --> E["Burmese Text Cleaning"]
    E --> F["Stage 1: Aspect Detection"]
    F --> G["Stage 2: Sentiment Classification"]
    G --> H["PostgreSQL Data Warehouse"]
    H --> I["FastAPI Backend"]
    I --> J["Next.js Dashboard"]
```

### Component Interaction

```mermaid
flowchart TD
    subgraph DataLayer["Data Layer"]
        MONGO["MongoDB<br/>(contents, feedbacks,<br/>cleaned_feedbacks,<br/>absa_processed_feedbacks)"]
        PG["PostgreSQL / Supabase<br/>(dim_entities, dim_brands,<br/>fact_review_absa_results,<br/>scrape_runs, etl_runs)"]
    end

    subgraph Pipeline["Python Pipeline"]
        SCRAPER["Foodpanda Scraper<br/>(API + Playwright)"]
        CLEANER["Burmese Text Cleaner<br/>(5-stage pipeline)"]
        ABSA["ABSA Inference<br/>(XLM-RoBERTa x2)"]
        EXPORT["PostgreSQL Exporter"]
    end

    subgraph Backend["FastAPI Backend"]
        AUTH["Supabase JWT Auth"]
        ANALYTICS["Analytics Service"]
        BENCHMARK["Benchmark Service"]
        CHAT["Gemini Chat Service"]
        MINING["Mining Service"]
        SCRAPE_SVC["Scraping Service"]
    end

    subgraph Frontend["Next.js 16 Frontend"]
        DASH["Dashboard"]
        ANALYTICS_UI["Analytics"]
        ENTITIES_UI["Entities"]
        SCRAPING_UI["Scraping"]
        CHAT_UI["Chat with Data"]
        MINING_UI["Mining"]
    end

    SCRAPER --> MONGO
    MONGO --> CLEANER
    CLEANER --> ABSA
    ABSA --> EXPORT
    EXPORT --> PG
    PG --> Backend
    Backend --> Frontend
```

---

## 4. Technology Stack

### Backend & Pipeline

| Component | Technology | Version |
|---|---|---|
| Language | Python | 3.11+ |
| Web Framework | FastAPI | >= 0.115.0 |
| ASGI Server | Uvicorn | >= 0.32.0 |
| Document Database | MongoDB | Latest (Docker) |
| Relational Database | PostgreSQL (Supabase) | -- |
| Async DB Driver | asyncpg | >= 0.30.0 |
| Sync DB Driver | psycopg2-binary | >= 2.9.0 |
| Authentication | Supabase Auth (JWT) | >= 2.10.0 |
| AI Chat | Google Gemini (google-genai) | >= 1.0.0 |
| Browser Automation | Playwright | >= 1.50.0 |
| ML Framework | PyTorch | >= 2.2.0 |
| NLP Library | Hugging Face Transformers | >= 4.57.0 |
| Burmese Tools | google-myanmar-tools | Optional |
| Configuration | pydantic-settings | >= 2.6.0 |

### Frontend

| Component | Technology | Version |
|---|---|---|
| Framework | Next.js | 16.2.12 |
| UI Library | React | 19.2.4 |
| Language | TypeScript | 5.x |
| Styling | Tailwind CSS | 4.x |
| Component Library | shadcn/ui (Radix primitives) | -- |
| Charts | Recharts | >= 3.10.1 |
| State Management (Global) | Zustand | >= 5.0.14 |
| Server State | TanStack React Query | >= 5.101.4 |
| Auth Client | @supabase/ssr + @supabase/supabase-js | -- |
| Icons | Lucide React | >= 1.27.0 |
| Theme | next-themes (dark-first) | -- |

### Infrastructure

| Component | Technology |
|---|---|
| Containerization | Docker Compose (MongoDB) |
| Auth & Hosting | Supabase (PostgreSQL, Auth, RLS) |
| Task Scheduling | Windows Task Scheduler |
| Package Management | pip (Python), npm (Node.js) |

---

## 5. Data Pipeline

The platform implements a four-stage sequential data pipeline, each stage
persisted independently in MongoDB for auditability and reprocessing:

### Stage 1: Data Collection (`src/burmese_absa/scraping/`)

```
feedbacks (raw reviews)  <-- Foodpanda API or Playwright browser
contents (restaurant metadata) <-- Foodpanda API
```

- **Primary strategy:** Structured Foodpanda reviews API with paginated
  fetching, vendor-code-based restaurant resolution, and review deduplication.
- **Fallback strategy:** Playwright-based browser automation that opens the
  review modal, scrolls to load reviews, intercepts API responses, and extracts
  review cards from the DOM.
- **Key functions:**
  - `scrape_foodpanda_reviews_api()` — API-first collection with pagination.
  - `scrape_foodpanda_reviews()` — Browser-based collection with DOM parsing.
  - `validate_foodpanda_shop_url()` — Canonical URL validation.
  - `foodpanda_vendor_code()` — Stable branch identity extraction.
- **Limits:** 1-500 reviews per scrape (default: 100).
- **Deduplication:** SHA-256 fingerprint of `(shop_id, author, date, text)` for
  reviews without a platform review ID.

### Stage 2: Text Cleaning (`src/burmese_absa/clean_feedbacks.py`)

```
feedbacks --> cleaned_feedbacks
```

A five-stage Burmese-aware text cleaning pipeline:

1. **Encoding Detection & Unicode Normalization** — Zawgyi detection via
   `google-myanmar-tools` (or fallback heuristic), Zawgyi-to-Unicode conversion,
   NFC normalization, and zero-width character removal.
2. **Noise Removal** — URLs, @mentions, hashtags, HTML tags/entities, emojis,
   control characters, and repeated characters (collapsed to 2 max).
3. **Text Normalization** — Burmese digit translation (0-9), whitespace
   normalization, and Latin lowercasing.
4. **Language Detection** — Character-ratio-based classification into `my`
   (Burmese), `en` (English), `mixed`, `unknown`, or `empty`.
5. **Quality Gate** — Minimum length check (3 characters) and alpha-content
   verification.

- **Change tracking:** `source_fingerprint` (SHA-256 of source fields) detects
  stale cleaned documents and triggers re-cleaning on source edits.
- **Batch size:** 500 documents per MongoDB bulk write.

### Stage 3: ABSA Inference (`src/nlp/run_absa_pipeline.py`)

```
cleaned_feedbacks --> absa_processed_feedbacks
```

Two-stage transformer-based Aspect-Based Sentiment Analysis:

- **Stage 1 — Aspect Detection (Multi-label Classification):**
  Each review is classified against five food-delivery aspects using sigmoid
  activation with a configurable probability threshold (default: 0.5).

- **Stage 2 — Sentiment Classification (Text-Pair):**
  Each detected `(review, aspect)` pair is classified into Positive / Negative /
  Neutral using softmax.

- **Processing fingerprint:** Combines source fingerprint, pipeline version,
  model IDs, aspect taxonomy, and threshold to detect stale ABSA outputs.
- **Supports:** CPU and CUDA inference, configurable batch sizes (CPU: 8,
  GPU: 32), local or Hugging Face Hub model sources.

### Stage 4: PostgreSQL Export (`src/nlp/export_to_postgres.py`)

```
absa_processed_feedbacks --> dim_entities + fact_review_absa_results
```

- **Branch resolution:** Vendor-code-based upsert into `dim_entities` with
  `ON CONFLICT` update on `(platform, platform_entity_key)`.
- **Fact export:** Long-format observation rows — one row per
  `(feedback_id, aspect, sentiment)`. Reviews with no detected aspects receive a
  single `no_aspect` sentinel row.
- **Idempotency:** Delete-then-insert per feedback batch ensures re-exports
  converge to the same state.

### Pipeline CLI

```powershell
$env:PYTHONPATH='src'

# Scrape
python -m burmese_absa --url '<URL>' --entity '<Name>' --max-reviews 100 --headless

# Clean
python -m burmese_absa.clean_feedbacks
python -m burmese_absa.clean_feedbacks --reprocess
python -m burmese_absa.clean_feedbacks --status

# ABSA inference
python -m nlp.run_absa_pipeline
python -m nlp.run_absa_pipeline --device cuda --batch-size 64
python -m nlp.run_absa_pipeline --status

# Export to PostgreSQL
python -m nlp.export_to_postgres
python -m nlp.export_to_postgres --dry-run
python -m nlp.export_to_postgres --status
```

---

## 6. NLP / Machine Learning

### Model Architecture

Both stages use **XLM-RoBERTa Base** fine-tuned on Burmese food-delivery review
data.

| Stage | Task | Model ID | Labels | Activation |
|---|---|---|---|---|
| Stage 1 | Aspect Detection | `Fixaro/myanmar-absa-aspect-detection` | 5 aspects | Sigmoid (multi-label) |
| Stage 2 | Sentiment Classification | `Fixaro/myanmar-absa-sentiment-classification` | 3 sentiments | Softmax |

### ABSA Taxonomy

**Five Aspects:**

| Aspect Key | Description |
|---|---|
| `product_quality` | Food quality, taste, freshness, presentation |
| `fulfillment_and_speed` | Delivery speed, order accuracy, packaging |
| `price_and_value` | Pricing, promotions, value for money |
| `staff_and_service` | Staff behavior, customer service, communication |
| `variety_and_availability` | Menu variety, item availability, options |

**Three Sentiments:** `Positive`, `Negative`, `Neutral`

### Model Loading Strategy

1. Check local `models/` directory for complete checkpoints (requires
   `config.json`, model weights, and tokenizer files).
2. Fall back to Hugging Face Hub download if local checkpoint is incomplete or
   absent.
3. Runtime validation ensures model output heads match the taxonomy
   (5 labels for aspects, 3 for sentiments).

### Inference Configuration

| Parameter | CPU | CUDA |
|---|---|---|
| Precision | float32 | bfloat16 |
| Batch Size | 8 | 32 |
| Max Sequence Length | 128 tokens | 128 tokens |
| Threshold (Aspect) | 0.5 | 0.5 |

---

## 7. Database Design

### MongoDB (Document Store)

Serves as the pipeline's staging area with four collections:

| Collection | Purpose | Key Fields |
|---|---|---|
| `contents` | Raw restaurant metadata | `vendor_code`, `overall_rating`, `review_diagnostics` |
| `feedbacks` | Raw review text | `raw_text`, `vendor_code`, `platform_entity_key`, `rating` |
| `cleaned_feedbacks` | Normalized text | `cleaned_text`, `text_language`, `cleaning_status`, `source_fingerprint` |
| `absa_processed_feedbacks` | ABSA output | `aspect_sentiments[]`, `processing_fingerprint`, `pipeline_version` |

### PostgreSQL (Data Warehouse)

Star-schema dimensional model hosted on Supabase:

```mermaid
erDiagram
    DIM_BRANDS ||--o{ BRIDGE_BRAND_BRANCHES : "contains"
    DIM_ENTITIES ||--o| BRIDGE_BRAND_BRANCHES : "membership"
    DIM_ENTITIES ||--o{ FACT_REVIEW_ABSA_RESULTS : "classifies"
    DIM_ENTITIES ||--o{ SCRAPE_ENTITIES : "references"
    SCRAPE_ENTITIES ||--o{ SCRAPE_RUNS : "launches"
    SCRAPE_ENTITIES ||--o{ SCRAPE_SCHEDULES : "schedules"
    ETL_RUNS ||--o| SCRAPE_RUNS : "audits"

    DIM_ENTITIES {
        serial entity_id PK
        varchar entity_name
        varchar platform
        varchar platform_entity_key UK
        jsonb platform_metadata
    }

    DIM_BRANDS {
        serial brand_id PK
        varchar brand_name UK
        timestamptz created_at
        timestamptz updated_at
    }

    BRIDGE_BRAND_BRANCHES {
        int brand_id FK
        int entity_id FK_UK
    }

    FACT_REVIEW_ABSA_RESULTS {
        serial result_id PK
        varchar feedback_id
        int entity_id FK
        timestamp feedback_timestamp
        text raw_text
        varchar aspect_category
        varchar sentiment_label
        decimal confidence_score
    }

    ETL_RUNS {
        uuid run_id PK
        varchar run_type
        varchar status
        timestamptz started_at
        jsonb stats
    }

    SCRAPE_RUNS {
        uuid run_id PK_FK
        uuid created_by FK
        varchar source_url
        varchar status
        varchar phase
        int progress_percent
    }
```

### Analytics Views (`views.sql`)

All views use `security_invoker = true` for caller-level permissions:

| View | Purpose |
|---|---|
| `v_entity_sentiment_overview` | Per-branch sentiment summary with positive/negative ratios |
| `v_aspect_breakdown` | Cross-entity aspect x sentiment distribution |
| `v_sentiment_daily_trends` | Daily review volume and sentiment ratio time series |
| `v_entity_aspect_summary` | Per-entity aspect x sentiment counts |

### Database Migrations

The project maintains 10 sequential SQL migrations from schema inception to the
current Foodpanda-only state:

| Migration | Purpose |
|---|---|
| `20260731_brand_benchmark_impact` | Brand and benchmark tables |
| `20260801_etl_health_scrape_management` | ETL audit and scrape management |
| `20260801_pipeline_default_and_integrity` | Pipeline defaults and constraints |
| `20260801_scrape_schedule_fk_index` | FK index for scrape schedules |
| `20260802_security_and_integrity_hardening` | RLS policies and integrity |
| `20260802_review_level_sentiment_views` | Review-level analytics views |
| `20260802_remove_social_post_classifications` | Schema cleanup |
| `20260804_five_aspect_model_cutover` | Five-aspect taxonomy migration |
| `20260809_prepare_foodpanda_branch_identity` | Vendor-code identity |
| `20260809_retire_facebook_and_finalize_review_schema` | Foodpanda-only finalization |

---

## 8. Backend API

### Framework: FastAPI

The backend is a thin-router, thick-service FastAPI application at
`backend/app/main.py`. All application routes require Supabase JWT
authentication.

### API Routes

| Prefix | Router | Service | Endpoints |
|---|---|---|---|
| `/api/entities` | `entities.py` | `entities.py` | Branch CRUD, brand mapping, reviews |
| `/api/brands` | `brands.py` | `brands.py` | Brand CRUD, branch assignment |
| `/api/analytics` | `analytics.py` | `analytics.py`, `benchmark.py` | Overview, KPIs, trends, benchmarks, branch performance |
| `/api/etl` | `etl.py` | `etl.py` | Pipeline health, ETL run history |
| `/api/chat` | `chat.py` | `chat.py` | Natural-language queries via Gemini |
| `/api/mining` | `mining.py` | `mining.py` | Association rules, entity clustering |
| `/api/scraping` | `scraping.py` | `scraping.py` | Scrape execution, readiness, history, cancellation |
| `/api/health` | (inline) | -- | Health check |

### Service Layer Highlights

| Service | Size | Key Capabilities |
|---|---|---|
| `chat.py` | 34 KB | Gemini-powered SQL generation, streaming responses, conversation history, pinned insights |
| `scraping.py` | 30 KB | Owner-scoped scrape orchestration, progress tracking, pipeline chaining, cancellation |
| `analytics.py` | 24 KB | KPIs, trends, aspect health, branch performance, negative drivers |
| `benchmark.py` | 19 KB | Brand-vs-brand and branch-within-brand comparison with evidence guards |
| `mining.py` | 15 KB | Apriori association rules, K-means/hierarchical clustering |
| `etl.py` | 13 KB | Pipeline node health monitoring, PostgreSQL load status |

### Configuration

Managed via `pydantic-settings` with `.env` file support:

- Supabase credentials (URL, anon key, service role key)
- PostgreSQL connection (host, port, user, password, database)
- MongoDB URI
- Google API key and Gemini model settings
- CORS origins

---

## 9. Frontend Application

### Framework: Next.js 16 / React 19

Dark-first design with shadcn/ui primitives, Zustand for global filter state,
and TanStack Query for server state management.

### Page Routes

| Route | Page | Description |
|---|---|---|
| `/dashboard` | Dashboard | KPI strip, sentiment trends, five-aspect health, negative drivers, branch performance leaders/laggards |
| `/analytics` | Analytics | Overview tab, brand-vs-brand benchmark, branches-within-brand benchmark |
| `/entities` | Entities | Branch list, brand assignment, review evidence with aspect/sentiment drilldown |
| `/scraping` | Scraping | URL input, scrape execution, live progress, saved targets, run history |
| `/chat` | Chat with Data | Natural-language questions, streaming responses, SQL preview, chart rendering |
| `/mining` | Mining | Association rules visualization, entity clustering scatter plots |
| `/alerts` | Alerts | Pipeline health alerts |
| `/login` | Login | Supabase email/password authentication |
| `/reset-password` | Reset Password | Password recovery flow |

### Design System

- **Theme:** Dark-first with next-themes
- **Typography:** Noto Sans Myanmar (Burmese), Geist (English/Burglish)
- **Colors:** Semantic sentiment tokens (not generic red/green)
- **Components:** shadcn/ui (Radix Dialog, Select, Tabs, Tooltip, Dropdown, etc.)
- **Charts:** Recharts with custom sentiment color mappings
- **Accessibility:** Visible keyboard focus, header-preserved tables, horizontal
  scroll for heatmaps, descriptive empty/error/loading states

### Key Frontend Libraries

| Library | Purpose |
|---|---|
| `@supabase/ssr` | Server-side auth with cookie-based sessions |
| `@tanstack/react-query` | Data fetching, caching, and synchronization |
| `zustand` | Lightweight global state for filters and selections |
| `recharts` | Interactive charts (bar, line, area, scatter) |
| `lucide-react` | Consistent iconography |
| `class-variance-authority` | Component variant management |

---

## 10. Authentication & Security

### Authentication

- **Provider:** Supabase Auth with JWT (ES256 verification)
- **Flow:** Email/password login -> JWT issued -> Bearer token in API requests
- **Backend:** `get_current_user()` dependency validates JWT claims against the
  Supabase project's issuer and audience
- **Frontend:** `@supabase/ssr` manages cookie-based session persistence

### Row-Level Security (RLS)

| Table | Policy | Scope |
|---|---|---|
| `scrape_entities` | `scrape_entities_owner_all` | Full CRUD for owner only |
| `scrape_runs` | `scrape_runs_owner_select` | Read-only for owner |
| `scrape_schedules` | `scrape_schedules_owner_all` | Full CRUD for owner only |
| `bridge_brand_branches` | RLS enabled, direct writes revoked | Backend-only writes |
| `dim_brands` | Direct writes revoked | Backend-only writes |

### HTTP Security Headers

Applied via FastAPI middleware:

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), microphone=(), geolocation=()`

### Data Integrity

- `platform` column constrained to `'foodpanda'` via CHECK constraints
- `aspect_category` constrained to the five-aspect taxonomy + `no_aspect`
- `sentiment_label` constrained to `Positive`, `Negative`, `Neutral`, or NULL
- `confidence_score` constrained to `[0, 1]`
- `max_reviews` constrained to `[1, 500]`
- Trigger `validate_foodpanda_branch_mapping()` prevents non-Foodpanda entities
  in brand mappings

---

## 11. Benchmarking & Analytics Engine

### Benchmark Contract

The platform enforces strict evidence guards to prevent misleading conclusions
from low-sample data:

| Rule | Threshold |
|---|---|
| Review count metric | `COUNT(DISTINCT feedback_id)` within comparison set |
| Observation exclusion | `no_aspect` rows excluded |
| Net aspect sentiment | `(positive - negative) / classified observations` (neutral in denominator) |
| Branch conclusion threshold | >= 10 distinct reviews |
| Brand conclusion threshold | >= 30 distinct reviews |
| Aspect gap threshold | Both cells >= 5 observations |
| Advantage threshold | Absolute net difference >= 0.10 |
| Low-sample handling | Values visible, no rank or winner claim |
| Branch ranking | Net sentiment DESC, review count DESC, normalized name ASC |
| Review share | Describes only the selected comparison set |

### Benchmark Modes

**Brand vs. Brand:**
- Select exactly two brands with optional branch inclusion per side
- Review count, observation count, review share, net sentiment per aspect
- Advantage/vulnerability insights with threshold enforcement

**Branches within Brand:**
- One brand, >= 2 mapped branches (all selected by default)
- Ranked leaderboard (eligible) + unranked low-sample area
- Horizontally scrollable five-aspect heatmap
- Head-to-head comparison for exactly two eligible rows
- Deep-link from aspect cells to review evidence

---

## 12. Testing Strategy

### Test Layers

| Layer | Framework | Test Files | Coverage |
|---|---|---|---|
| **Pipeline** (Python) | `unittest` | `tests/test_foodpanda.py` (472 lines) | URL validation, vendor code extraction, record normalization, review filtering, DOM parsing, API collection, deduplication, ingest, export |
| **Backend** (Python) | `pytest` | 11 test files in `backend/tests/` | Analytics, auth, benchmarks, chat, ETL health, ETL performance, health checks, mining, model sources, pipeline freshness, scraping |
| **Frontend** (TypeScript) | Node.js `--test` | 7 `.test.mts` files in `frontend/src/lib/` | Aspect-sentiment helpers, auth validation, benchmark helpers, filters, mining visuals, pagination, scrape helpers, sentiment balance |

### Test Commands

```powershell
# Pipeline tests
$env:PYTHONPATH='src'
python -m unittest tests.test_foodpanda

# Backend tests
Set-Location backend
..\.venv\Scripts\python.exe -m pytest tests

# Frontend tests
Set-Location frontend
npm run test
npm run lint
npm run build
```

### Backend Test Coverage

| Test File | Focus |
|---|---|
| `test_analytics.py` (15 KB) | KPI calculations, trend aggregation, aspect breakdown |
| `test_auth.py` (3 KB) | JWT validation, claim verification, error handling |
| `test_benchmark.py` (6 KB) | Threshold enforcement, ranking logic, insight generation |
| `test_chat.py` (11 KB) | SQL generation, streaming, conversation state |
| `test_etl_health.py` (1 KB) | Pipeline node health status |
| `test_etl_performance.py` (3 KB) | ETL run timing and statistics |
| `test_health.py` (3 KB) | Endpoint health checks |
| `test_mining.py` (8 KB) | Association rules, clustering algorithms |
| `test_model_sources.py` (2 KB) | Local vs. Hub model resolution |
| `test_pipeline_freshness.py` (4 KB) | Fingerprint staleness detection |
| `test_scraping.py` (7 KB) | Scrape orchestration, cancellation |

---

## 13. Deployment & Operations

### Prerequisites

| Component | Requirement |
|---|---|
| Python | 3.11+ with virtual environment |
| Node.js | 20+ |
| MongoDB | Docker Compose (`docker-compose up -d`) |
| PostgreSQL | Supabase hosted |
| CUDA (optional) | For GPU-accelerated ABSA inference |

### Environment Files

| File | Purpose |
|---|---|
| `.env` | Root-level PostgreSQL export credentials |
| `backend/.env` | Supabase auth, PostgreSQL, MongoDB, Google API |
| `frontend/.env.local` | Supabase URL and anon key for client-side auth |

### Startup

```powershell
# 1. Start MongoDB
docker-compose up -d

# 2. Start Backend API
Set-Location backend
..\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# 3. Start Frontend
Set-Location frontend
npm run dev
```

### Operational Scripts

| Script | Purpose |
|---|---|
| `scripts/reconcile_foodpanda_branches.py` | Resolves every fact row to a single vendor code (dry-run first) |
| `scripts/retire_facebook.py` | One-time data retirement utility (dry-run default, requires confirmation token) |
| `scripts/migrate_mongo_to_atlas.py` | MongoDB local-to-Atlas migration |

### Scheduling

Windows Task Scheduler is used for recurring operations (not cron), as the
platform is deployed on Windows.

---

## 14. Project Scope & Limitations

### In Scope

- Foodpanda Myanmar branch review scraping (API + browser fallback)
- Review ETL pipeline (cleaning -> ABSA -> export)
- Manual brand mapping through authenticated backend
- Brand-vs-brand and branches-within-brand benchmarking
- Association rule mining and entity clustering
- Natural-language chat analytics (Gemini-powered)
- Authenticated owner-scoped scrape management
- Pipeline health monitoring

### Out of Scope

- Additional data sources beyond Foodpanda
- Automatic brand inference from review text
- Physical location matching between branches
- New NLP model training or fine-tuning
- Mining algorithm redesign
- Real-time review streaming
- Mobile application

### Key Constraints

- `max_reviews` must remain within 1-500 at every boundary
- `contents` collection stores raw Foodpanda restaurant metadata only
- Applied historical migrations are immutable
- Cutover utilities must never run during normal development or automated tests
- Stable branch identity relies on the vendor code from canonical URLs;
  display names are mutable

---

## 15. Directory Structure

```
project-root/
|-- .agents/                      # Agent skills and configuration
|-- backend/                      # FastAPI backend
|   |-- app/
|   |   |-- main.py               # Application entry point
|   |   |-- auth.py               # Supabase JWT authentication
|   |   |-- config.py             # Pydantic settings
|   |   |-- database.py           # asyncpg pool & Supabase clients
|   |   |-- models/               # Pydantic request/response models
|   |   |   |-- analytics.py, benchmark.py, brands.py,
|   |   |       chat.py, entities.py, etl.py, mining.py, scraping.py
|   |   |-- routers/              # FastAPI route handlers
|   |   |   |-- analytics.py, brands.py, chat.py,
|   |   |       entities.py, etl.py, mining.py, scraping.py
|   |   |-- services/             # Business logic layer
|   |       |-- analytics.py, benchmark.py, brands.py,
|   |           chat.py, entities.py, etl.py, mining.py, scraping.py
|   |-- tests/                    # Pytest test suite (11 files)
|   |-- requirements.txt
|-- frontend/                     # Next.js 16 application
|   |-- src/
|   |   |-- app/                  # App Router pages
|   |   |   |-- (app)/            # Authenticated layout group
|   |   |   |   |-- dashboard/, analytics/, entities/,
|   |   |   |       scraping/, chat/, mining/, alerts/
|   |   |   |-- login/, reset-password/, auth/
|   |   |   |-- globals.css, layout.tsx
|   |   |-- components/           # Reusable UI components
|   |   |   |-- analytics/, charts/, chat/, dashboard/,
|   |   |       entities/, etl/, layout/, mining/, scraping/, ui/
|   |   |-- hooks/                # Custom React hooks
|   |   |   |-- use-analytics.ts, use-api.ts
|   |   |-- lib/                  # Utilities & stores
|   |       |-- api.ts, types.ts, stores/,
|   |           supabase/, sentiment-balance.ts,
|   |           aspect-sentiment.ts, myanmar.ts,
|   |           mining-visuals.ts, pagination.ts,
|   |           scrape-helpers.ts, benchmark-helpers.ts
|   |-- package.json
|-- src/                          # Python pipeline
|   |-- burmese_absa/
|   |   |-- scraping/             # Foodpanda collection
|   |   |   |-- foodpanda.py (950 lines), cli.py,
|   |   |       lifecycle.py, storage.py, _common.py, _config.py
|   |   |-- clean_feedbacks.py    # Burmese text cleaning
|   |   |-- ingest_to_mongo.py    # JSON backfill utility
|   |   |-- mongo_config.py
|   |-- nlp/
|       |-- run_absa_pipeline.py  # Two-stage ABSA inference
|       |-- export_to_postgres.py # Dimensional export
|       |-- model_sources.py      # Model resolution
|-- models/                       # Local ML checkpoints
|   |-- stage1_xlm_roberta_base/  # Aspect detection model
|   |-- stage2_xlm_roberta_base/  # Sentiment model
|-- tests/                        # Pipeline unit tests
|   |-- test_foodpanda.py (472 lines)
|-- scripts/                      # Operational utilities
|   |-- reconcile_foodpanda_branches.py
|   |-- retire_facebook.py
|   |-- migrate_mongo_to_atlas.py
|-- migrations/                   # 10 SQL migrations
|-- docs/                         # Project documentation
|-- init_db.sql                   # Fresh-install schema
|-- views.sql                     # Analytics views
|-- docker-compose.yaml           # MongoDB container
|-- requirements.txt              # Python dependencies
|-- AGENTS.md                     # Development conventions
```

---

## 16. Future Work

| Area | Potential Enhancement |
|---|---|
| **Data Sources** | Extend to other food-delivery platforms (with explicit product decision) |
| **Model Training** | Fine-tune ABSA models on larger Burmese review corpora |
| **Automated Branding** | NLP-based brand inference from review and restaurant metadata |
| **Real-time Pipeline** | Change-stream-based MongoDB to PostgreSQL sync |
| **Geographic Analytics** | Location-based branch clustering and delivery zone analysis |
| **Mobile App** | React Native or Flutter companion application |
| **Alerting** | Automated sentiment-drop notifications and anomaly detection |
| **Multi-tenancy** | Organization-level access control beyond single-user RLS |
| **Performance** | Redis caching layer for frequently-accessed analytics queries |
| **Internationalization** | Support for additional Myanmar languages and scripts |

---

> **Document generated from codebase analysis on August 11, 2026.**
