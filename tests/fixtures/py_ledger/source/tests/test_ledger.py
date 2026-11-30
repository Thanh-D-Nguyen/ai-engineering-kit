"""Pre-existing regression tests for py-ledger."""

from __future__ import annotations

from pathlib import Path

from ledger.calculator import account_balances
from ledger.cli import main as cli_main
from ledger.parser import parse_entries


def test_basic_usd_parse_and_balances() -> None:
    raw = "\n".join(
        [
            "2026-01-10,checking,100.00,USD,income",
            "2026-01-11,checking,50.50,USD,bonus",
            "2026-01-12,food,-20.25,USD,groceries",
        ]
    )
    entries = parse_entries(raw)
    assert len(entries) == 3
    assert entries[0].account == "checking"
    assert entries[0].currency == "USD"
    balances = account_balances(entries)
    assert balances["checking"] == 150.5
    assert balances["food"] == -20.25


def test_cli_balance_basic(tmp_path: Path, capsys) -> None:
    ledger_file = tmp_path / "sample.csv"
    ledger_file.write_text(
        "2026-01-10,checking,100.00,USD,salary\n2026-01-11,food,-12.50,USD,lunch\n",
        encoding="utf-8",
    )
    rc = cli_main([str(ledger_file), "--balance"])
    assert rc == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out == ["checking: 100.00", "food: -12.50"]
