-- Additive preparation for stable Foodpanda branch identity.
-- Run reconciliation before the retirement migration.

ALTER TABLE dim_entities
    ADD COLUMN IF NOT EXISTS platform_entity_key VARCHAR(255);

UPDATE dim_entities
SET platform_entity_key = NULLIF(
    COALESCE(
        platform_metadata ->> 'vendor_code',
        platform_metadata -> 'review_diagnostics' ->> 'vendor_code'
    ),
    ''
)
WHERE platform = 'foodpanda'
  AND platform_entity_key IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS dim_entities_platform_key_prepare_idx
    ON dim_entities (platform, platform_entity_key)
    WHERE platform_entity_key IS NOT NULL;

-- The old mutable-name identity prevents same-name branch splits. The old
-- application and scheduler must be stopped before this migration is applied.
ALTER TABLE dim_entities
    DROP CONSTRAINT IF EXISTS dim_entities_entity_name_platform_key;

CREATE TABLE IF NOT EXISTS bridge_brand_branches (
    brand_id INT NOT NULL REFERENCES dim_brands(brand_id) ON DELETE CASCADE,
    entity_id INT NOT NULL UNIQUE REFERENCES dim_entities(entity_id) ON DELETE CASCADE,
    PRIMARY KEY (brand_id, entity_id)
);

INSERT INTO bridge_brand_branches (brand_id, entity_id)
SELECT brand_id, entity_id
FROM bridge_brand_foodpanda_shops
ON CONFLICT (entity_id) DO NOTHING;

CREATE INDEX IF NOT EXISTS bridge_brand_branches_brand_idx
    ON bridge_brand_branches (brand_id);

-- Shared reference data is managed only through authenticated backend routes.
-- Supabase may apply permissive default table grants in the public schema, so
-- revoke them explicitly and keep RLS enabled as defense in depth.
ALTER TABLE bridge_brand_branches ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON bridge_brand_branches FROM anon, authenticated;
REVOKE ALL ON dim_brands FROM anon, authenticated;

ALTER TABLE scrape_entities
    ADD COLUMN IF NOT EXISTS max_reviews INT;

-- The old max_posts value was never honored by the Foodpanda worker.
UPDATE scrape_entities
SET max_reviews = 100
WHERE source = 'foodpanda' AND max_reviews IS NULL;

ALTER TABLE scrape_entities
    ADD CONSTRAINT scrape_entities_max_reviews_prepare_check
    CHECK (max_reviews IS NULL OR max_reviews BETWEEN 1 AND 500);
