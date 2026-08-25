-- Keep manual brand mapping operational for installations that have completed
-- branch-identity preparation but have not yet performed the broader cutover.
-- The final schema no longer contains this column, so this migration is a safe
-- no-op there and does not modify or remove stored data.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'dim_brands'
          AND column_name = 'facebook_entity_id'
          AND is_nullable = 'NO'
    ) THEN
        ALTER TABLE dim_brands
            ALTER COLUMN facebook_entity_id DROP NOT NULL;
    END IF;
END $$;
