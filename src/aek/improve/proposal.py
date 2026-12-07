"""Bounded proposal artifact: schema validation, unified-diff parsing, path allowlist, edit budget."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from aek.core.schemas import validate_against_schema
from aek.improve.policy import EditBudget, ImprovePolicy

PROPOSAL_SCHEMA = "improve-proposal"
_DIFF_GIT_RE = re.compile(r"^diff --git a/(\S+) b/(\S+)$")
_HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
_INDEX_RE = re.compile(r"^index [0-9a-f]{7,64}\.\.[0-9a-f]{7,64}(?: (\d{6}))?$")
_REGULAR_FILE_MODE = "100644"
_EXTENDED_HEADERS = ("similarity index ", "dissimilarity index ", "\\ No newline at end of file")


@dataclass
class FileChange:
    """One file touched by a proposal diff."""

    old_path: str | None
    new_path: str | None
    added: int = 0
    removed: int = 0
    added_bytes: int = 0
    removed_bytes: int = 0
    binary: bool = False

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(p for p in (self.old_path, self.new_path) if p))


@dataclass
class ParsedDiff:
    """Structural summary of a unified diff."""

    files: list[FileChange] = field(default_factory=list)

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(p for f in self.files for p in f.paths))

    @property
    def changed_lines(self) -> int:
        return sum(f.added + f.removed for f in self.files)


def _strip_prefix(raw: str, prefix: str) -> str | None:
    raw = raw.split("\t", 1)[0].strip()
    if raw == "/dev/null":
        return None
    if not raw.startswith(prefix):
        raise ValueError(f"Diff path '{raw}' must use the '{prefix}' prefix.")
    return raw[len(prefix):]


def normalize_rel_path(raw: str) -> str:
    """Return a safe POSIX repo-relative path or raise (absolute, drive, traversal, NUL)."""
    if not raw or "\x00" in raw or "\\" in raw:
        raise ValueError(f"Invalid diff path '{raw}'.")
    if PureWindowsPath(raw).anchor or PurePosixPath(raw).is_absolute():
        raise ValueError(f"Diff path must be repository-relative: '{raw}'.")
    parts = PurePosixPath(raw).parts
    if any(part in ("..", ".") for part in parts) or not parts:
        raise ValueError(f"Diff path escapes or is not normalized: '{raw}'.")
    return "/".join(parts)


def parse_unified_diff(text: str) -> ParsedDiff:
    """Parse a git-style unified diff; hunk lengths are tracked so headers cannot hide in hunks."""
    parsed = ParsedDiff()
    current: FileChange | None = None
    old_left = new_left = 0
    for line in text.splitlines():
        if old_left > 0 or new_left > 0:
            if current is None:
                raise ValueError("Hunk without a file header.")
            if line.startswith("+"):
                new_left -= 1
                current.added += 1
                current.added_bytes += len(line[1:].encode("utf-8")) + 1
            elif line.startswith("-"):
                old_left -= 1
                current.removed += 1
                current.removed_bytes += len(line[1:].encode("utf-8")) + 1
            elif line.startswith(" ") or line == "":
                old_left -= 1
                new_left -= 1
            elif not line.startswith("\\"):
                raise ValueError("Malformed hunk body in proposal diff.")
            if old_left < 0 or new_left < 0:
                raise ValueError("Hunk line counts do not match its header.")
            continue
        match = _DIFF_GIT_RE.match(line)
        if match:
            current = FileChange(normalize_rel_path(match.group(1)), normalize_rel_path(match.group(2)))
            parsed.files.append(current)
            continue
        if current is None:
            if line.strip():
                raise ValueError("Diff must start with a 'diff --git' header.")
            continue
        hunk = _HUNK_RE.match(line)
        if hunk:
            old_left = int(hunk.group(1)) if hunk.group(1) is not None else 1
            new_left = int(hunk.group(2)) if hunk.group(2) is not None else 1
        elif line.startswith("--- "):
            old = _strip_prefix(line[4:], "a/")
            current.old_path = normalize_rel_path(old) if old else None
        elif line.startswith("+++ "):
            new = _strip_prefix(line[4:], "b/")
            current.new_path = normalize_rel_path(new) if new else None
        elif line.startswith("rename from "):
            current.old_path = normalize_rel_path(line.split(" ", 2)[2])
        elif line.startswith("rename to "):
            current.new_path = normalize_rel_path(line.split(" ", 2)[2])
        elif line.startswith(("new file mode ", "deleted file mode ")):
            if line.rsplit(" ", 1)[1] != _REGULAR_FILE_MODE:
                raise ValueError("Proposal diff may only create or delete regular non-executable files.")
        elif line.startswith(("old mode ", "new mode ", "copy from ", "copy to ")):
            raise ValueError("Proposal diff must not change file modes or copy files.")
        elif line.startswith("index "):
            index = _INDEX_RE.match(line)
            if index is None or index.group(1) not in (None, _REGULAR_FILE_MODE):
                raise ValueError("Proposal diff may only touch regular non-executable files.")
        elif line.startswith(("Binary files ", "GIT binary patch")):
            current.binary = True
        elif not line.startswith(_EXTENDED_HEADERS) and line.strip():
            raise ValueError("Unexpected line in proposal diff header.")
    if old_left > 0 or new_left > 0:
        raise ValueError("Proposal diff ends inside a hunk.")
    if not parsed.files:
        raise ValueError("Proposal diff contains no file changes.")
    return parsed


@dataclass(frozen=True)
class Proposal:
    """Validated proposal artifact plus its parsed diff."""

    data: dict[str, Any]
    diff: ParsedDiff

    @property
    def proposal_id(self) -> str:
        return str(self.data["proposal_id"])

    @property
    def target(self) -> str:
        return str(self.data["target"])

    @property
    def kind(self) -> str:
        return str(self.data["kind"])

    @property
    def diff_text(self) -> str:
        return str(self.data["diff"])

    @property
    def diff_sha256(self) -> str:
        return hashlib.sha256(self.diff_text.encode("utf-8")).hexdigest()

    @property
    def predicted_delta(self) -> float:
        return float(self.data["predicted_effect"]["delta"])

    def proposer_text(self) -> str:
        """Every proposer-authored string, for leakage scanning."""
        return json.dumps(self.data, ensure_ascii=False, sort_keys=True)


def load_proposal(data: dict[str, Any]) -> Proposal:
    """Schema-validate a proposal payload and parse its diff."""
    validate_against_schema(data, PROPOSAL_SCHEMA)
    return Proposal(data=data, diff=parse_unified_diff(str(data["diff"])))


def load_proposal_bytes(raw: bytes) -> Proposal:
    """Parse a submitted proposal file; every failure is a ``ValueError``."""
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Proposal file must contain a JSON object.")
    return load_proposal(data)


def check_paths(proposal: Proposal, policy: ImprovePolicy) -> list[str]:
    """Deterministic allowlist check: any protected or non-allowlisted path rejects the proposal.

    Reasons name the file by its 1-based position in the diff, never by the submitted path text.
    """
    reasons: list[str] = []
    for n, change in enumerate(proposal.diff.files, start=1):
        if change.binary:
            reasons.append(f"diff file #{n}: binary change refused")
        for path in change.paths:
            if policy.is_protected(path):
                reasons.append(f"diff file #{n}: protected path (Base/validators/approval/graders/held-out/loop state)")
            elif not policy.is_allowed(path):
                reasons.append(f"diff file #{n}: path outside the proposal content allowlist")
    if proposal.kind == "remove" and not all(
        f.added == 0 and f.removed > 0 and f.old_path and f.new_path in (None, f.old_path) for f in proposal.diff.files
    ):
        reasons.append("removal proposal must only delete lines or files (no additions, renames or new files)")
    return reasons


def check_budget(proposal: Proposal, budget: EditBudget) -> list[str]:
    """Enforce the annealed edit budget (max files, max changed lines)."""
    reasons: list[str] = []
    n_files = len(proposal.diff.files)
    if n_files > budget.max_files:
        reasons.append(f"edit budget exceeded: {n_files} files > {budget.max_files} (round {budget.round})")
    lines = proposal.diff.changed_lines
    if lines > budget.max_changed_lines:
        reasons.append(
            f"edit budget exceeded: {lines} changed lines > {budget.max_changed_lines} (round {budget.round})"
        )
    return reasons


def estimate_tokens(n_bytes: int) -> int:
    """Coarse, deterministic token estimate (~4 bytes per token)."""
    return max(0, (n_bytes + 3) // 4)


def check_complexity(proposal: Proposal, repo_root: Path, policy: ImprovePolicy) -> tuple[list[str], dict[str, Any]]:
    """Size/token budget for each changed component after the diff would apply."""
    reasons: list[str] = []
    components: list[dict[str, Any]] = []
    total_growth = 0
    for n, change in enumerate(proposal.diff.files, start=1):
        before = 0
        if change.old_path:
            src = repo_root / change.old_path
            before = src.stat().st_size if src.is_file() else 0
        after = 0 if change.new_path is None else max(0, before + change.added_bytes - change.removed_bytes)
        growth = estimate_tokens(after) - estimate_tokens(before)
        total_growth += growth
        components.append({
            "file": n,
            "tokens_before": estimate_tokens(before),
            "tokens_after": estimate_tokens(after),
        })
        if estimate_tokens(after) > policy.max_component_tokens:
            reasons.append(
                f"component token budget exceeded: diff file #{n} ~{estimate_tokens(after)} tokens "
                f"> {policy.max_component_tokens}"
            )
    if total_growth > policy.max_token_growth:
        reasons.append(f"token growth budget exceeded: +{total_growth} > {policy.max_token_growth}")
    return reasons, {"components": components, "token_growth": total_growth}
