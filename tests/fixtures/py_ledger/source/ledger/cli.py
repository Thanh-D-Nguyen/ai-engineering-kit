"""CLI entrypoint for py-ledger."""

from __future__ import annotations

import argparse
import sys

from ledger.calculator import account_balances
from ledger.parser import parse_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ledger", description="Simple ledger CLI.")
    parser.add_argument("file", help="Path to CSV ledger file")
    parser.add_argument("--balance", action="store_true", help="Print account balances")
    args = parser.parse_args(argv)

    entries = parse_file(args.file)
    balances = account_balances(entries)
    for account, total in balances.items():
        print(f"{account}: {total:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
