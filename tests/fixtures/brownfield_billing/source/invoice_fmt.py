def format_invoice_summary(invoice):
    # Quick string formatter from old script
    lines = [
        "Subtotal: $" + str(invoice["gross_subtotal"]),
        "Discount: -$" + str(invoice["discount_total"]),
        "Tax: $" + str(invoice["tax"]),
        "Total: $" + str(invoice["total"]),
        "Due: $" + str(invoice["amount_due"]),
    ]
    return "\n".join(lines)
