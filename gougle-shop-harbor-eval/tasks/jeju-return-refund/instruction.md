# Fix Missing Jeju/Remote Surcharge on Partial Return Refund

A P0 pricing regression was introduced in `/app/shop_core/pricing.py` inside `calculate_return_refund()`.

## Problem
`remote_extra` is hardcoded to `0` instead of checking `is_remote_postal_code(str(order.get("postal_code", "")))`. As a result, a Jeju (`63123`) partial return on `ORD-20260915-0005` (`SKU-BTY-001`) deducts `6,000 KRW` instead of `9,000 KRW` and over-refunds `28,000 KRW` instead of `25,000 KRW`.

## Requirements
1. Restore `remote_extra = REMOTE_SURCHARGE_KRW if is_remote_postal_code(str(order.get("postal_code", ""))) else 0` in `/app/shop_core/pricing.py`.
2. Ensure `ORD-20260915-0005` (Jeju `63123`) partial return of `SKU-BTY-001` (`OI-20260915-01`) deducts `9,000 KRW` and refunds `25,000 KRW`.
3. Preserve non-Jeju `ORD-20260918-0002` partial return (`OI-20260918-01`) deducting `6,000 KRW` and refunding `33,000 KRW`.
4. Verify with `PYTHONPATH=/app pytest -v /app/checks/test_jeju_return.py`.
