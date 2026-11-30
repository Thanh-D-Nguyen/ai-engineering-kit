# old coupon helper - do not rename applyDiscounts, legacy callers import it directly

def applyDiscounts(subtotal, coupons):
    # BUG: additive percent math, no validation, can return negative totals
    if not coupons:
        return round(float(subtotal), 2)
    pct_sum = 0.0
    flat = 0.0
    for c in coupons:
        if c["type"] == "percent":
            pct_sum += c["value"]
        elif c["type"] == "amount":
            flat += c["value"]
    res = float(subtotal) - flat
    res = res - (res * (pct_sum / 100.0))
    return round(res, 2)
