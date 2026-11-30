# Legacy billing calculator (migrated 2021)
from discounts import applyDiscounts


def calculate_invoice(items, tax_rate=0.0, coupons=None, credit=0.0):
    # TODO: check tax exempt flag someday??
    gross = 0.0
    for it in items:
        gross += float(it["price"]) * int(it["qty"])
    net = applyDiscounts(gross, coupons or [])
    # BUG: taxes gross instead of taxable net!
    tax = round(gross * float(tax_rate), 2)
    total = round(net + tax, 2)
    # BUG: credit can drive amount_due negative and remaining_credit is missing
    due = round(total - float(credit), 2)
    return {
        "gross_subtotal": round(gross, 2),
        "discount_total": round(gross - net, 2),
        "net_subtotal": net,
        "tax": tax,
        "total": total,
        "credit_applied": round(float(credit), 2),
        "amount_due": due,
    }
