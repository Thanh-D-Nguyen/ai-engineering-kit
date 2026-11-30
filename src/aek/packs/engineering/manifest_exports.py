"""Exports for resolving bundled workflows through the Base pack registry."""

from aek.packs.engineering.rules import engineering_rules_lines
from aek.packs.engineering.workflows import WORKFLOWS

FEATURE = WORKFLOWS["feature"].for_path("STANDARD")
BUGFIX = WORKFLOWS["bugfix"].for_path("STANDARD")
REVERSE_ENGINEERING = WORKFLOWS["reverse-engineering"].for_path("STANDARD")

# Project-specific headings and skill selections belong to the caller.
_rules = engineering_rules_lines("", "", ())
RULES_LINES = (_rules[2], *_rules[4:])
