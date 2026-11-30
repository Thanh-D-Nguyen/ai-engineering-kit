from billing_legacy import calculate_invoice
from invoice_fmt import format_invoice_summary


def test_smoke_single_item_no_discount():
    inv = calculate_invoice([{"price": 25.00, "qty": 2}], tax_rate=0.10)
    assert float(inv["gross_subtotal"]) == 50.00
    assert float(inv["net_subtotal"]) == 50.00
    assert float(inv["tax"]) == 5.00
    assert float(inv["total"]) == 55.00
    assert float(inv["amount_due"]) == 55.00
    summary = format_invoice_summary(inv)
    assert "55" in summary
