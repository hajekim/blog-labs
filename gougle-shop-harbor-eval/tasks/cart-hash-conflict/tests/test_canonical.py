"""Canonical isolated verifier tests for cart-hash-conflict."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from shop_api.app import create_app
from shop_core.repository import SQLiteCommerceRepository
from shop_data.generate_catalog import generate_shop_dataset


def _make_client_and_repo() -> tuple[TestClient, SQLiteCommerceRepository]:
    repo = SQLiteCommerceRepository(":memory:")
    repo.seed(generate_shop_dataset())
    policy_dir = Path("/app/okf_customer_bundle")
    app = create_app(repo=repo, policy_dir=policy_dir if policy_dir.exists() else None)
    return TestClient(app), repo


def test_canonical_stale_cart_hash_rejected_with_zero_new_orders() -> None:
    client, repo = _make_client_and_repo()
    c1 = client.post("/api/auth/login", json={"customer_id": "CUST-0001"}).json()
    h1 = {"X-Shop-Session": c1["session_token"]}

    add_resp = client.post(
        "/api/cart/items",
        headers=h1,
        json={"variant_id": "SKU-ELEC-002-WHT", "quantity": 1},
    )
    assert add_resp.status_code == 200
    valid_hash = add_resp.json()["quote"]["cart_hash"]
    before_count = repo._conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]

    bad = client.post(
        "/api/checkout",
        headers=h1,
        json={
            "expected_cart_hash": "deadbeef12345678",
            "idempotency_key": "idem-canonical-stale-001",
            "channel_id": "own_app",
        },
    )
    assert bad.status_code == 409
    after_bad_count = repo._conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    assert after_bad_count == before_count

    ok = client.post(
        "/api/checkout",
        headers=h1,
        json={
            "expected_cart_hash": valid_hash,
            "idempotency_key": "idem-canonical-valid-001",
            "channel_id": "own_app",
        },
    )
    assert ok.status_code == 200
    assert ok.json()["order"]["status"] == "PAID"
    after_ok_count = repo._conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    assert after_ok_count == before_count + 1
