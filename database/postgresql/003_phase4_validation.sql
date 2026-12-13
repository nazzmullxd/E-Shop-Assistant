-- =============================================================================
-- eShop Assistant Phase 4 - PostgreSQL runtime validation
-- Run only after 001_initial_schema.sql and 002_phase4_schema_hardening.sql.
-- This script is read-only. It expects a fresh, empty target database.
-- =============================================================================

DO $$
DECLARE
    expected_tables TEXT[] := ARRAY[
        'users', 'password_reset_tokens', 'user_sessions',
        'categories', 'products', 'product_variants', 'product_images',
        'customer_addresses', 'delivery_zones', 'delivery_slots', 'delivery_zone_slots',
        'carts', 'cart_items', 'coupons', 'orders', 'order_items',
        'payment_transactions', 'order_status_history', 'coupon_redemptions',
        'inventory_batches', 'inventory_movements', 'order_item_batches',
        'inventory_reservations', 'support_tickets', 'ticket_messages',
        'ticket_attachments', 'ticket_events', 'knowledge_articles', 'ai_runs',
        'ai_run_steps', 'ai_suggestions', 'ai_approvals', 'audit_logs', 'store_settings'
    ];
    missing_tables TEXT;
    checked_table_name TEXT;
    has_rows BOOLEAN;
    fk_count INTEGER;
    required_index_count INTEGER;
BEGIN
    SELECT STRING_AGG(x.table_name, ', ' ORDER BY x.table_name)
      INTO missing_tables
    FROM UNNEST(expected_tables) AS x(table_name)
    WHERE TO_REGCLASS(FORMAT('public.%I', x.table_name)) IS NULL;

    IF missing_tables IS NOT NULL THEN
        RAISE EXCEPTION 'Phase 4 validation failed. Missing tables: %', missing_tables;
    END IF;

    IF TO_REGCLASS('public.variant_inventory_availability') IS NULL THEN
        RAISE EXCEPTION 'Phase 4 validation failed. Missing view: variant_inventory_availability';
    END IF;

    IF (
        SELECT COUNT(*)
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'user_sessions'
          AND column_name = ANY (ARRAY['user_id', 'refresh_token_hash', 'expires_at', 'revoked_at'])
    ) <> 4 THEN
        RAISE EXCEPTION 'Phase 4 validation failed. user_sessions is missing one or more required columns.';
    END IF;

    IF (
        SELECT COUNT(*)
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'inventory_reservations'
          AND column_name = ANY (ARRAY['order_item_id', 'batch_id', 'variant_id', 'reserved_quantity', 'status', 'expires_at', 'closed_at'])
    ) <> 7 THEN
        RAISE EXCEPTION 'Phase 4 validation failed. inventory_reservations is missing one or more required columns.';
    END IF;

    IF (
        SELECT COUNT(*)
        FROM pg_constraint
        WHERE conrelid = 'public.inventory_reservations'::regclass
          AND contype = 'f'
          AND convalidated = TRUE
    ) <> 2 THEN
        RAISE EXCEPTION 'Phase 4 validation failed. inventory_reservations must have two validated composite foreign keys.';
    END IF;

    IF POSITION('inventory_reservations' IN PG_GET_VIEWDEF('public.variant_inventory_availability'::regclass, TRUE)) = 0 THEN
        RAISE EXCEPTION 'Phase 4 validation failed. Inventory availability view does not account for reservations.';
    END IF;

    SELECT COUNT(*) INTO fk_count
    FROM pg_constraint
    WHERE contype = 'f'
      AND connamespace = 'public'::REGnamespace
      AND convalidated = TRUE;

    IF fk_count < 60 THEN
        RAISE EXCEPTION 'Phase 4 validation failed. Expected at least 60 validated foreign keys; found %.', fk_count;
    END IF;

    SELECT COUNT(*) INTO required_index_count
    FROM pg_indexes
    WHERE schemaname = 'public'
      AND indexname IN (
          'uq_users_email_lower',
          'uq_users_username_lower',
          'uq_product_variants_sku_lower',
          'uq_coupons_code_normalized',
          'uq_inventory_reservations_active_item_batch',
          'idx_user_sessions_user_active',
          'idx_inventory_reservations_batch_status_expiry',
          'idx_inventory_reservations_order_item'
      );

    IF required_index_count <> 8 THEN
        RAISE EXCEPTION 'Phase 4 validation failed. Expected 8 Phase 4 indexes; found %.', required_index_count;
    END IF;

    FOREACH checked_table_name IN ARRAY expected_tables LOOP
        EXECUTE FORMAT('SELECT EXISTS (SELECT 1 FROM public.%I LIMIT 1)', checked_table_name)
           INTO has_rows;
        IF has_rows THEN
            RAISE EXCEPTION 'Phase 4 clean-schema validation failed: table % contains records. Use a separate empty validation database.', checked_table_name;
        END IF;
    END LOOP;

    RAISE NOTICE 'Phase 4 PostgreSQL validation passed: % required tables, inventory view, % validated foreign keys, 8 required indexes, and no seed/demo records.', CARDINALITY(expected_tables), fk_count;
END;
$$;

-- Human-readable catalog summary.
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_type = 'BASE TABLE'
ORDER BY table_name;

SELECT COUNT(*) AS validated_foreign_key_count
FROM pg_constraint
WHERE contype = 'f'
  AND connamespace = 'public'::REGnamespace
  AND convalidated = TRUE;

SELECT indexname
FROM pg_indexes
WHERE schemaname = 'public'
ORDER BY indexname;

SELECT * FROM variant_inventory_availability LIMIT 0;
