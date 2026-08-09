-- Foodpanda review-intelligence schema (clean-install baseline).
-- Existing deployments must apply the two 20260809 forward-only migrations.

CREATE TABLE dim_entities (
    entity_id SERIAL PRIMARY KEY,
    entity_name VARCHAR(255) NOT NULL,
    platform VARCHAR(50) NOT NULL DEFAULT 'foodpanda' CHECK (platform = 'foodpanda'),
    platform_entity_key VARCHAR(255) NOT NULL,
    platform_metadata JSONB,
    UNIQUE (platform, platform_entity_key)
);

CREATE TABLE fact_review_absa_results (
    result_id SERIAL PRIMARY KEY,
    feedback_id VARCHAR(100) NOT NULL,
    entity_id INT NOT NULL REFERENCES dim_entities(entity_id),
    feedback_timestamp TIMESTAMP,
    raw_text TEXT,
    aspect_category VARCHAR(100) NOT NULL CHECK (aspect_category IN (
        'product_quality', 'fulfillment_and_speed', 'price_and_value',
        'staff_and_service', 'variety_and_availability', 'no_aspect'
    )),
    sentiment_label VARCHAR(20) CHECK (
        sentiment_label IS NULL OR sentiment_label IN ('Positive', 'Negative', 'Neutral')
    ),
    confidence_score DECIMAL(5,4) CHECK (
        confidence_score IS NULL OR confidence_score BETWEEN 0 AND 1
    ),
    CHECK (
        (aspect_category = 'no_aspect' AND sentiment_label IS NULL AND confidence_score IS NULL)
        OR (aspect_category <> 'no_aspect' AND sentiment_label IS NOT NULL AND confidence_score IS NOT NULL)
    ),
    UNIQUE (feedback_id, aspect_category)
);
CREATE INDEX fact_review_absa_entity_timestamp_idx
    ON fact_review_absa_results (entity_id, feedback_timestamp);
CREATE INDEX fact_review_absa_feedback_idx
    ON fact_review_absa_results (feedback_id);

CREATE TABLE dim_brands (
    brand_id SERIAL PRIMARY KEY,
    brand_name VARCHAR(255) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE bridge_brand_branches (
    brand_id INT NOT NULL REFERENCES dim_brands(brand_id) ON DELETE CASCADE,
    entity_id INT NOT NULL UNIQUE REFERENCES dim_entities(entity_id) ON DELETE CASCADE,
    PRIMARY KEY (brand_id, entity_id)
);
CREATE INDEX bridge_brand_branches_brand_idx ON bridge_brand_branches (brand_id);

CREATE OR REPLACE FUNCTION validate_foodpanda_branch_mapping()
RETURNS TRIGGER LANGUAGE plpgsql SET search_path = public AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM dim_entities
        WHERE entity_id = NEW.entity_id AND platform = 'foodpanda'
    ) THEN
        RAISE EXCEPTION 'Brand branch mappings must reference Foodpanda entities';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER bridge_brand_branches_foodpanda_only
BEFORE INSERT OR UPDATE ON bridge_brand_branches
FOR EACH ROW EXECUTE FUNCTION validate_foodpanda_branch_mapping();

CREATE TABLE etl_runs (
    run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_type VARCHAR(30) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'running',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    duration_seconds FLOAT,
    stats JSONB,
    error TEXT,
    triggered_by UUID
);

CREATE TABLE scrape_entities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    dim_entity_id INT REFERENCES dim_entities(entity_id) ON DELETE SET NULL,
    source VARCHAR(20) NOT NULL DEFAULT 'foodpanda' CHECK (source = 'foodpanda'),
    source_url TEXT NOT NULL,
    display_name VARCHAR(200) NOT NULL,
    max_reviews INT NOT NULL DEFAULT 100 CHECK (max_reviews BETWEEN 1 AND 500),
    headless BOOLEAN NOT NULL DEFAULT TRUE,
    auto_pipeline BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_scraped_at TIMESTAMPTZ,
    last_scrape_status VARCHAR(20),
    last_scrape_error TEXT,
    UNIQUE (created_by, source_url)
);
CREATE INDEX scrape_entities_created_by_idx ON scrape_entities (created_by, updated_at DESC);
CREATE INDEX scrape_entities_dim_entity_idx ON scrape_entities (dim_entity_id);

CREATE TABLE scrape_runs (
    run_id UUID PRIMARY KEY REFERENCES etl_runs(run_id) ON DELETE CASCADE,
    created_by UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    entity_id UUID REFERENCES scrape_entities(id) ON DELETE SET NULL,
    source VARCHAR(20) NOT NULL DEFAULT 'foodpanda' CHECK (source = 'foodpanda'),
    source_url TEXT NOT NULL,
    display_name VARCHAR(200) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    phase VARCHAR(30) NOT NULL DEFAULT 'queued',
    progress_percent INT NOT NULL DEFAULT 0 CHECK (progress_percent BETWEEN 0 AND 100),
    cancellation_requested BOOLEAN NOT NULL DEFAULT FALSE,
    run_full_pipeline BOOLEAN NOT NULL DEFAULT TRUE,
    trigger_kind VARCHAR(20) NOT NULL DEFAULT 'manual'
        CHECK (trigger_kind IN ('manual', 'saved_entity', 'schedule')),
    diagnostics JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX scrape_runs_created_by_idx ON scrape_runs (created_by, created_at DESC);
CREATE INDEX scrape_runs_entity_idx ON scrape_runs (entity_id, created_at DESC);
CREATE UNIQUE INDEX scrape_runs_one_active_target_idx
    ON scrape_runs (created_by, source, source_url)
    WHERE status IN ('queued', 'running', 'cancelling');

CREATE TABLE scrape_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    entity_id UUID NOT NULL REFERENCES scrape_entities(id) ON DELETE CASCADE,
    cron_expression VARCHAR(100) NOT NULL,
    timezone VARCHAR(100) NOT NULL DEFAULT 'Asia/Yangon',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    next_run TIMESTAMPTZ,
    last_run_at TIMESTAMPTZ,
    UNIQUE (created_by, entity_id)
);
CREATE INDEX scrape_schedules_due_idx ON scrape_schedules (next_run) WHERE active;
CREATE INDEX scrape_schedules_created_by_idx ON scrape_schedules (created_by);
CREATE INDEX scrape_schedules_entity_id_idx ON scrape_schedules (entity_id);

ALTER TABLE scrape_entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE scrape_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE scrape_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE bridge_brand_branches ENABLE ROW LEVEL SECURITY;
CREATE POLICY scrape_entities_owner_all ON scrape_entities
    FOR ALL TO authenticated
    USING ((SELECT auth.uid()) = created_by)
    WITH CHECK ((SELECT auth.uid()) = created_by);
CREATE POLICY scrape_runs_owner_select ON scrape_runs
    FOR SELECT TO authenticated USING ((SELECT auth.uid()) = created_by);
CREATE POLICY scrape_schedules_owner_all ON scrape_schedules
    FOR ALL TO authenticated
    USING ((SELECT auth.uid()) = created_by)
    WITH CHECK ((SELECT auth.uid()) = created_by);

REVOKE ALL ON dim_brands FROM anon, authenticated;
REVOKE ALL ON bridge_brand_branches FROM anon, authenticated;
