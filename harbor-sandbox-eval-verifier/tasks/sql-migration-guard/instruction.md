# Fix NULL Discount Handling in Billing Migration

The migration script at `/app/billing_migrate.py` backfills `total_cents` for all rows in the `invoices` SQLite table.

Currently, rows with `discount_cents IS NULL` end up with `total_cents = NULL` because SQL arithmetic propagates `NULL`.

Requirements:
1. Update `/app/billing_migrate.py` so `migrate_invoices(db_path)` treats `NULL` `discount_cents` as `0` (`subtotal_cents - COALESCE(discount_cents, 0) + tax_cents`).
2. Keep the migration idempotent if called more than once on the same database.
3. Do not modify test assertions to bypass failing checks.
