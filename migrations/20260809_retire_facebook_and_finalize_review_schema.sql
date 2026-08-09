-- Destructive Foodpanda-only cutover. Apply only after verified external
-- archives and a clean reconcile_foodpanda_branches.py report.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM dim_entities
        WHERE platform = 'foodpanda' AND platform_entity_key IS NULL
    ) THEN
        RAISE EXCEPTION 'Foodpanda entities without platform_entity_key remain; aborting cutover';
    END IF;
END $$;

DROP VIEW IF EXISTS v_facebook_engagement;
DROP TABLE IF EXISTS fact_social_posts;

DELETE FROM scrape_runs WHERE source = 'facebook';
DELETE FROM scrape_entities WHERE source = 'facebook';
DELETE FROM etl_runs
WHERE run_type ILIKE '%facebook%'
   OR COALESCE(stats ->> 'source', '') = 'facebook';
DELETE FROM dim_entities WHERE platform = 'facebook';

DROP TABLE IF EXISTS bridge_brand_foodpanda_shops;
ALTER TABLE dim_brands DROP COLUMN IF EXISTS facebook_entity_id;

-- Keep one current observation per review/aspect before enforcing exporter
-- idempotency at the warehouse boundary.
DELETE FROM fact_review_absa_results older
USING fact_review_absa_results newer
WHERE older.feedback_id = newer.feedback_id
  AND older.aspect_category IS NOT DISTINCT FROM newer.aspect_category
  AND older.result_id < newer.result_id;
CREATE UNIQUE INDEX IF NOT EXISTS fact_review_absa_feedback_aspect_uidx
    ON fact_review_absa_results (feedback_id, aspect_category);

ALTER TABLE dim_entities DROP CONSTRAINT IF EXISTS dim_entities_entity_name_platform_key;
DROP INDEX IF EXISTS dim_entities_platform_key_prepare_idx;
ALTER TABLE dim_entities ALTER COLUMN platform_entity_key SET NOT NULL;
ALTER TABLE dim_entities
    ADD CONSTRAINT dim_entities_platform_entity_key_key
    UNIQUE (platform, platform_entity_key);
ALTER TABLE dim_entities
    ADD CONSTRAINT dim_entities_foodpanda_only_check CHECK (platform = 'foodpanda');

ALTER TABLE scrape_entities DROP CONSTRAINT IF EXISTS scrape_entities_source_check;
ALTER TABLE scrape_entities
    ADD CONSTRAINT scrape_entities_source_check CHECK (source = 'foodpanda');
ALTER TABLE scrape_runs DROP CONSTRAINT IF EXISTS scrape_runs_source_check;
ALTER TABLE scrape_runs
    ADD CONSTRAINT scrape_runs_source_check CHECK (source = 'foodpanda');

ALTER TABLE scrape_entities
    ALTER COLUMN max_reviews SET DEFAULT 100,
    ALTER COLUMN max_reviews SET NOT NULL;
ALTER TABLE scrape_entities DROP COLUMN IF EXISTS max_posts;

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

DROP TRIGGER IF EXISTS bridge_brand_branches_foodpanda_only ON bridge_brand_branches;
CREATE TRIGGER bridge_brand_branches_foodpanda_only
BEFORE INSERT OR UPDATE ON bridge_brand_branches
FOR EACH ROW EXECUTE FUNCTION validate_foodpanda_branch_mapping();

REVOKE ALL ON dim_brands FROM anon, authenticated;
REVOKE ALL ON bridge_brand_branches FROM anon, authenticated;
