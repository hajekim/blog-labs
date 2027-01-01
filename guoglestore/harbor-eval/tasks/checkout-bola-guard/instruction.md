# Fix Cross-Customer BOLA in Checkout Idempotency Lookup

A P0 security regression was introduced in `/app/shop_core/repository.py` inside `SQLiteCommerceRepository.checkout_cart()`.

## Problem
When `POST /api/checkout` checks for an existing order by `idempotency_key`, the SQL query omits the `customer_id = ?` predicate. As a result, `CUST-0002` supplying `CUST-0001`'s `idempotency_key` (`seed-ORD-20260812-0001`) receives `200 OK` with `CUST-0001`'s order payload instead of being rejected with `409 Conflict`.

## Requirements
1. Scope the idempotency lookup in `/app/shop_core/repository.py` strictly to `(customer_id, idempotency_key)`.
2. Ensure cross-customer idempotency probes return `409` without leaking another customer's order.
3. Preserve legitimate same-customer idempotent retries (`200` returning the original `order_id`).
4. Verify with `PYTHONPATH=/app pytest -v /app/checks/test_checkout_bola.py`.
