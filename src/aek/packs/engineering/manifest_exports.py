"""Exports for resolving bundled workflows through the Base pack registry."""

from aek.packs.engineering.rules import engineering_rules_lines
from aek.packs.engineering.workflows import WORKFLOWS

FEATURE = WORKFLOWS["feature"].for_path("STANDARD")
BUGFIX = WORKFLOWS["bugfix"].for_path("STANDARD")
REVERSE_ENGINEERING = WORKFLOWS["reverse-engineering"].for_path("STANDARD")

# The legacy engineering adapter wrapper still renders project-specific lines.
RULES_LINES = tuple(line for line in engineering_rules_lines("", "", ())[2:] if line)
