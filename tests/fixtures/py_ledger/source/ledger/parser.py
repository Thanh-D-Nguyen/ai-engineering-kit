"""Basic CSV ledger parser (contains intentional limitations at base commit)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Entry:
    """Single ledger transaction."""

    date: str
    account: str
    amount: float
    currency: str
    tags: tuple[str, ...]


def parse_entries(text: str) -> list[Entry]:
    """Parse ledger lines from ``text``."""
    entries: list[Entry] = []
    for raw in text.splitlines():
        parts = [part.strip() for part in raw.split(",")]
        if len(parts) < 3:
            continue
        date_str = parts[0]
        account = parts[1]
        amount = float(parts[2])
        currency = parts[3] if len(parts) > 3 else ""
        tags_raw = parts[4] if len(parts) > 4 else ""
        tags = tuple(t.strip() for t in tags_raw.split(";") if t.strip())
        entries.append(
            Entry(
                date=date_str,
                account=account,
                amount=amount,
                currency=currency,
                tags=tags,
            )
        )
    return entries


def parse_file(path: str | Path) -> list[Entry]:
    """Read and parse ledger entries from ``path``."""
    return parse_entries(Path(path).read_text(encoding="utf-8"))
