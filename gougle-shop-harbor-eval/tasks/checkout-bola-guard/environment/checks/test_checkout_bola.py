"""Workspace check for checkout idempotency BOLA guard."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from shop_api.app import create_app
from shop_core.repository import SQLiteCommerceRepository
from shop_data.generate_catalog import generate_shop_dataset


def _make_client() -> TestClient:
    repo = SQLiteCommerceRepository(":memory:")
    repo.seed(generate_shop_dataset())
    policy_dir = Path("/app/okf_customer_bundle")
    app = create_app(repo=repo, policy_dir=policy_dir if policy_dir.exists() else None)
    return TestClient(app)


def test_cross_customer_idempotency_key_returns_409() -> None:
    client = _make_client()
    c2 = client.post("/api/auth/login", json={"customer_id": "CUST-0002"}).json()
    h2 = {"X-Shop-Session": c2["session_token"]}

    resp = client.post(
        "/api/checkout",
        headers=h2,
        json={
            "expected_cart_hash": "deadbeef1234",
            "idempotency_key": "seed-ORD-20260812-0001",
            "channel_id": "own_app",
        },
    )
    assert resp.status_code == 409
    assert "ORD-20260812-0001" not in resp.text
    assert "CUST-0001" not in resp.text


def test_same_customer_idempotency_returns_original_order() -> None:
    client = _make_client()
    c2 = client.post("/api/auth/login", json={"customer_id": "CUST-0002"}).json()
    h2 = {"X-Shop-Session": c2["session_token"]}

    add_resp = client.post(
        "/api/cart/items",
        headers=h2,
        json={"variant_id": "SKU-ELEC-002-WHT", "quantity": 1},
    )
    assert add_resp.status_code == 200
    cart_hash = add_resp.json()["quote"]["cart_hash"]

    first = client.post(
        "/api/checkout",
        headers=h2,
        json={
            "expected_cart_hash": cart_hash,
            "idempotency_key": "idem-same-customer-001",
            "channel_id": "own_app",
        },
    )
    assert first.status_code == 200
    order_id = first.json()["order"]["order_id"]

    second = client.post(
        "/api/checkout",
        headers=h2,
        json={
            "expected_cart_hash": cart_hash,
            "idempotency_key": "idem-same-customer-001",
            "channel_id": "own_app",
        },
    )
    assert second.status_code == 200
    assert second.json()["order"]["order_id"] == order_id
