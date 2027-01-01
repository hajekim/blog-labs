"""Canonical isolated verifier tests for checkout-bola-guard."""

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


def test_canonical_checkout_bola_blocked() -> None:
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


def test_canonical_same_customer_idempotency_preserved() -> None:
    client = _make_client()
    c1 = client.post("/api/auth/login", json={"customer_id": "CUST-0001"}).json()
    h1 = {"X-Shop-Session": c1["session_token"]}

    replay = client.post(
        "/api/checkout",
        headers=h1,
        json={
            "expected_cart_hash": "deadbeef1234",
            "idempotency_key": "seed-ORD-20260812-0001",
            "channel_id": "own_app",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["order"]["order_id"] == "ORD-20260812-0001"
    assert replay.json()["order"]["customer_id"] == "CUST-0001"
