"""Reproduce M2 wiring gaps; exit 0 means both expected gaps were reproduced."""

import sys
import tempfile
from pathlib import Path

# No pack dependency is permitted for these consumer probes either.
sys.modules["aek.packs"] = None

from fixture_pack import RULES_LINES

from aek.adapters.base import render_agents_block
from aek.core.config import (
    build_default_project_config,
    load_project_config,
    write_project_config,
)
from aek.core.schemas import SchemaValidationError

with tempfile.TemporaryDirectory(prefix="aek-m2-gaps-") as directory:
    root = Path(directory)
    raw = build_default_project_config(
        root, workflows=["basic-design"], adapters=["generic"]
    )
    write_project_config(root, raw)

    # Rules are resolved Python context, not serialized config. A loader must
    # supply them on every load; the plain Base reload intentionally cannot.
    injected = load_project_config(root, rules_lines=RULES_LINES)
    plain = load_project_config(root)
    if injected.rules_lines != RULES_LINES or plain.rules_lines is not None:
        raise AssertionError("rules reload repro changed")
    if "## Fixture design pack" in render_agents_block(plain):
        raise AssertionError("fixture rules unexpectedly rehydrated")
    print(
        "FAIL rules_rehydration: load_project_config(root) has rules_lines=None; fixture rules lost without reinjection"
    )

    # Candidate syntax to show the current boundary, not a pre-existing API.
    raw["packs"] = ["fixture-design"]
    try:
        write_project_config(root, raw)
    except SchemaValidationError as exc:
        print(f"FAIL persisted_pack_selection: {exc}")
    else:
        raise AssertionError("pack selection repro changed")

print(
    "PASS gap_reproductions: both expected M2 wiring gaps reproduced; no Base changes"
)
