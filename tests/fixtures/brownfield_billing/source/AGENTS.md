# Legacy Billing Repo Rules (DO NOT REMOVE)

- Preserve legacy public function names (`applyDiscounts`, `calculate_invoice`, `format_invoice_summary`) for downstream callers.
- Never break existing smoke tests in `tests/test_smoke.py`.
