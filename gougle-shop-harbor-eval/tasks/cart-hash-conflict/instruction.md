# Fix Stale Cart Hash Bypass in Checkout Transaction

A P0 integrity regression was introduced in `/app/shop_core/repository.py` inside `SQLiteCommerceRepository.checkout_cart()`.

## Problem
The checkout transaction checks `if not expected_cart_hash:` instead of comparing `q.cart_hash != expected_cart_hash`. As a result, a stale or tampered `expected_cart_hash` (for example `deadbeef12345678`) bypasses the `409 Conflict` guard and commits a `PAID` order in SQLite.

## Requirements
1. Enforce `if q.cart_hash != expected_cart_hash:` in `/app/shop_core/repository.py`.
2. Ensure stale `expected_cart_hash` returns `409` and creates `0` new orders in SQLite.
3. Preserve valid `cart_hash` checkout returning `200` with `status == "PAID"`.
4. Verify with `PYTHONPATH=/app pytest -v /app/checks/test_cart_hash.py`.
