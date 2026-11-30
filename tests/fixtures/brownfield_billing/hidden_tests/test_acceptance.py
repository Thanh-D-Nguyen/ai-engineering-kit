"""Hidden acceptance tests for brownfield-billing invoice, discount, tax, credit, and formatting fixes."""

from __future__ import annotations

from decimal import Decimal
import pytest

from billing_legacy import calculate_invoice
from discounts import applyDiscounts
from invoice_fmt import format_invoice_summary


def test_apply_discounts_sequential_and_validation() -> None:
    # 100 - 10 = 90; 90 * 0.90 = 81.00; 81.00 * 0.80 = 64.80 (not 70% = 63.00)
    res = applyDiscounts(
        Decimal("100.00"),
        [
            {"type": "percent", "value": 10},
            {"type": "amount", "value": 10},
            {"type": "percent", "value": 20},
        ],
    )
    assert res == Decimal("64.80")

    # Floor at 0.00
    assert applyDiscounts(Decimal("10.00"), [{"type": "amount", "value": 25}]) == Decimal("0.00")

    with pytest.raises(ValueError):
        applyDiscounts(Decimal("10.00"), [{"type": "percent", "value": 101}])
    with pytest.raises(ValueError):
        applyDiscounts(Decimal("10.00"), [{"type": "amount", "value": -1}])
    with pytest.raises(ValueError):
        applyDiscounts(Decimal("10.00"), [{"type": "bogo", "value": 1}])


def test_calculate_invoice_tax_exempt_proportional_discount_and_credit_cap() -> None:
    inv = calculate_invoice(
        [
            {"price": "19.99", "qty": 2, "tax_exempt": False},  # 39.98 taxable
            {"price": "10.02", "qty": 1, "tax_exempt": True},   # 10.02 exempt
        ],
        tax_rate="0.10",
        coupons=[{"type": "amount", "value": "10.00"}],
        credit="50.00",
    )
    # gross = 50.00, discount = 10.00, net = 40.00
    # taxable_discount = 10.00 * 39.98 / 50.00 = 7.996 -> taxable_net = 31.984
    # tax = 31.984 * 0.10 = 3.1984 -> 3.20
    assert inv["gross_subtotal"] == Decimal("50.00")
    assert inv["discount_total"] == Decimal("10.00")
    assert inv["net_subtotal"] == Decimal("40.00")
    assert inv["tax"] == Decimal("3.20")
    assert inv["total"] == Decimal("43.20")
    assert inv["credit_applied"] == Decimal("43.20")
    assert inv["amount_due"] == Decimal("0.00")
    assert inv["remaining_credit"] == Decimal("6.80")

    with pytest.raises(ValueError):
        calculate_invoice([{"price": "10.00", "qty": 1}], credit="-5.00")


def test_format_invoice_summary_2dp_and_credit_line() -> None:
    inv = calculate_invoice(
        [{"price": "12.50", "qty": 1}],
        tax_rate="0.00",
        credit="2.00",
    )
    rendered = format_invoice_summary(inv)
    assert "$12.50" in rendered
    assert "Credit Applied: -$2.00" in rendered
    assert "Amount Due: $10.50" in rendered

    inv_no_credit = calculate_invoice([{"price": "12.50", "qty": 1}], tax_rate="0.00")
    rendered_no_credit = format_invoice_summary(inv_no_credit)
    assert "Credit Applied:" not in rendered_no_credit
    assert "Amount Due: $12.50" in rendered_no_credit
