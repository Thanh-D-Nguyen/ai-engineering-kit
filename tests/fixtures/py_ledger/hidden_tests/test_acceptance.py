"""Hidden acceptance tests for py-ledger multi-currency Decimal reporting and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from ledger import (
    Entry,
    LedgerParseError,
    account_balances,
    filter_entries,
    parse_entries,
    summary_report,
)
from ledger.cli import main as cli_main


def test_parser_comments_header_quoted_csv_tags_and_default_currency() -> None:
    raw = "\n".join(
        [
            "# Monthly ledger",
            "",
            "date,account,amount,currency,tags",
            '2026-01-05,"checking, main",0.10,,Work;urgent;work;;',
            "2026-01-06,savings,0.20,eur,Travel;Savings",
        ]
    )
    entries = parse_entries(raw)
    assert len(entries) == 2
    assert entries[0] == Entry(
        date="2026-01-05",
        account="checking, main",
        amount=Decimal("0.10"),
        currency="USD",
        tags=("urgent", "work"),
    )
    assert entries[1].currency == "EUR"
    assert entries[1].tags == ("savings", "travel")


def test_parser_rejects_bad_date_and_non_finite_amount_with_line_number() -> None:
    with pytest.raises(LedgerParseError, match="2"):
        parse_entries("2026-01-01,cash,10.00,USD,\n2026-99-99,cash,5.00,USD,\n")

    with pytest.raises(LedgerParseError, match="2"):
        parse_entries("2026-01-01,cash,10.00,USD,\n2026-01-02,cash,NaN,USD,\n")

    with pytest.raises(LedgerParseError, match="1"):
        parse_entries("2026-01-01,cash,Infinity,USD,\n")


def test_calculator_decimal_precision_filtering_and_multicurrency() -> None:
    entries = parse_entries(
        "\n".join(
            [
                "2026-01-01,cash,0.10,USD,food;Daily",
                "2026-01-02,cash,0.20,USD,daily",
                "2026-01-03,travel,10.00,EUR,trip",
                "2026-01-04,travel,5.00,GBP,trip",
            ]
        )
    )
    filtered = filter_entries(entries, start_date="2026-01-02", end_date="2026-01-03", tag="TRIP")
    assert [e.date for e in filtered] == ["2026-01-03"]

    usd_only = filter_entries(entries, end_date="2026-01-02")
    assert account_balances(usd_only) == {"cash": Decimal("0.30")}

    with pytest.raises(ValueError):
        account_balances(entries)

    report = summary_report(
        entries,
        target_currency="USD",
        rates={"eur": "1.105", "gbp": Decimal("1.255")},
    )
    assert report["currency"] == "USD"
    assert report["count"] == 4
    assert report["by_account"] == {
        "cash": Decimal("0.30"),
        "travel": Decimal("17.33"),
    }
    assert report["total"] == Decimal("17.63")


def test_cli_filtering_rates_json_and_error_exit_codes(tmp_path: Path, capsys) -> None:
    csv_path = tmp_path / "ledger.csv"
    csv_path.write_text(
        "\n".join(
            [
                "# Ledger export",
                "date,account,amount,currency,tags",
                "2026-02-01,ops,100.00,USD,infra;prod",
                "2026-02-05,ops,50.00,EUR,Infra",
                "2026-02-10,ops,25.00,EUR,dev",
            ]
        ),
        encoding="utf-8",
    )

    rc = cli_main(
        [
            str(csv_path),
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-06",
            "--tag",
            "INFRA",
            "--currency",
            "USD",
            "--rate",
            "EUR=1.10",
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == {
        "currency": "USD",
        "total": "155.00",
        "count": 2,
        "by_account": {"ops": "155.00"},
    }

    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("2026-02-01,ops,notanumber,USD,\n", encoding="utf-8")
    proc_bad = subprocess.run(
        [sys.executable, "-m", "ledger.cli", str(bad_csv), "--balance"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_bad.returncode == 2
    assert proc_bad.stderr.strip() != ""

    proc_missing_rate = subprocess.run(
        [sys.executable, "-m", "ledger.cli", str(csv_path), "--balance"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_missing_rate.returncode == 2
    assert proc_missing_rate.stderr.strip() != ""
