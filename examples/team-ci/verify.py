"""Verify a committed change using the project's installed AEK and policy."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="Trusted base commit or ref for the change under review")
    parser.add_argument("--project", type=Path, default=Path.cwd())
    args = parser.parse_args()

    def git(*argv: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(args.project), *argv], timeout=30)

    def aek(*argv: str) -> int:
        return subprocess.run(
            [sys.executable, "-m", "aek", *argv, "-C", str(args.project)], check=False,
        ).returncode

    base = git("rev-parse", "--verify", "--end-of-options", f"{args.base}^{{commit}}").decode("ascii").strip()
    affected = git("diff", "--name-only", "-z", base, "HEAD", "--").decode("utf-8").split("\0")
    files = [f"./{path}" for path in affected if path]
    if result := aek("doctor"):
        return result
    if not files:
        print("No committed changes in this comparison.")
        return 0
    head = git("rev-parse", "--short=12", "HEAD").decode("ascii").strip()
    task = f"ci-{head}"
    if result := aek("plan", "--task", task, "--files", *files):
        return result
    return aek("verify", "--task", task, "--strict")


if __name__ == "__main__":
    raise SystemExit(main())
