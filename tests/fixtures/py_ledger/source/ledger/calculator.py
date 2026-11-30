"""Ledger balance calculations (contains intentional float & currency limitations at base commit)."""

from __future__ import annotations

from collections.abc import Iterable

from ledger.parser import Entry


def account_balances(entries: Iterable[Entry]) -> dict[str, float]:
    """Aggregate net balance per account."""
    totals: dict[str, float] = {}
    for entry in entries:
        totals[entry.account] = totals.get(entry.account, 0.0) + float(entry.amount)
    return dict(sorted(totals.items()))
