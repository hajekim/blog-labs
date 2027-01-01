"""Canonical isolated verifier tests for jeju-return-refund."""

from __future__ import annotations

from shop_core.pricing import calculate_return_refund
from shop_core.repository import SQLiteCommerceRepository
from shop_data.generate_catalog import generate_shop_dataset


def test_canonical_jeju_partial_return_surcharge() -> None:
    repo = SQLiteCommerceRepository(":memory:")
    repo.seed(generate_shop_dataset())
    try:
        ord5 = repo.get_customer_order("CUST-0003", "ORD-20260915-0005")
        assert ord5 is not None
        jeju_quote = calculate_return_refund(
            order=ord5,
            return_item_ids=["OI-20260915-01"],
            reason="change_of_mind",
            is_recalled_sku=False,
        )
        assert jeju_quote.return_shipping_deduction_krw == 9000
        assert jeju_quote.net_refund_krw == 25000
        assert "제주/도서산간" in jeju_quote.reason_summary
    finally:
        repo.close()


def test_canonical_non_jeju_partial_return_unchanged() -> None:
    repo = SQLiteCommerceRepository(":memory:")
    repo.seed(generate_shop_dataset())
    try:
        ord2 = repo.get_customer_order("CUST-0002", "ORD-20260918-0002")
        assert ord2 is not None
        seoul_quote = calculate_return_refund(
            order=ord2,
            return_item_ids=["OI-20260918-01"],
            reason="change_of_mind",
            is_recalled_sku=False,
        )
        assert seoul_quote.return_shipping_deduction_krw == 6000
        assert seoul_quote.net_refund_krw == 33000
    finally:
        repo.close()
