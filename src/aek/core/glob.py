"""Cross-platform POSIX path normalization and glob matching."""

from __future__ import annotations

import os
import re
import sys
from functools import lru_cache
from pathlib import Path

NON_CODE_EXTENSIONS = frozenset(
    {
        ".md",
        ".rst",
        ".txt",
        ".adoc",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".pdf",
    }
)

NON_CODE_FILENAMES = frozenset(
    {
        "LICENSE",
        "LICENSE.txt",
        "LICENSE.md",
        "CHANGELOG",
        "CHANGELOG.md",
        "AUTHORS",
    }
)

_CODE_FILENAMES = frozenset({"cmakelists.txt"})
_CODE_DIR_NAMES = frozenset({"requirements", "constraints"})
_CODE_TXT_RE = re.compile(r"^(?:requirements|constraints).*\.txt$", re.IGNORECASE)


def to_posix_rel(path: str | Path, repo_root: Path | None = None) -> str:
    """Return a clean POSIX-normalized relative path string without leading './'."""
    if isinstance(path, Path):
        p = path
    else:
        p = Path(path.replace("\\", "/"))

    if repo_root is not None and p.is_absolute():
        try:
            p = p.resolve().relative_to(repo_root.resolve())
        except ValueError:
            pass

    raw = p.as_posix()
    while raw.startswith("./"):
        raw = raw[2:]
    return raw.strip("/")


def _canonicalize_existing_case(root: Path, rel: Path) -> Path:
    """Canonicalize existing path segments to actual on-disk casing on case-insensitive OSes."""
    if os.name != "nt" and sys.platform != "darwin":
        return rel
    parts = rel.parts
    if not parts:
        return rel
    cur = root
    resolved_parts: list[str] = []
    for idx, part in enumerate(parts):
        if not cur.is_dir():
            resolved_parts.extend(parts[idx:])
            break
        try:
            entries = list(cur.iterdir())
        except OSError:
            resolved_parts.extend(parts[idx:])
            break
        exact = next((e for e in entries if e.name == part), None)
        if exact is not None:
            resolved_parts.append(exact.name)
            cur = exact
            continue
        folded = part.lower()
        ci_match = next((e for e in entries if e.name.lower() == folded), None)
        if ci_match is not None:
            resolved_parts.append(ci_match.name)
            cur = ci_match
            continue
        resolved_parts.extend(parts[idx:])
        break
    return Path(*resolved_parts)


def resolve_repo_rel(path: str | Path, repo_root: Path) -> str:
    """Resolve ``path`` against ``repo_root`` and reject escapes outside the repository root."""
    raw_str = str(path)
    if "\x00" in raw_str:
        raise ValueError(f"Path contains invalid NUL byte: '{path}'")
    root = repo_root.resolve()
    normalized_input = raw_str.replace("\\", "/")
    candidate = (root / Path(normalized_input)).resolve()
    try:
        rel = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path escapes repository root: '{path}'") from exc
    rel = _canonicalize_existing_case(root, rel)
    return to_posix_rel(rel)


def _normalize_pattern(pattern: str) -> str:
    """POSIX-normalize a glob: drop leading ``./`` segments and ``/`` but keep dot-names (``.aek/**``)."""
    norm = pattern.replace("\\", "/")
    while True:
        stripped = norm.lstrip("/").removeprefix("./")
        if stripped == norm:
            return norm.rstrip("/")
        norm = stripped


@lru_cache(maxsize=512)
def _compile_glob(pattern: str, ignore_case: bool = False) -> re.Pattern[str]:
    """Compile a POSIX glob pattern supporting ``**``, ``*``, ``?``, and ``[...]``."""
    norm = _normalize_pattern(pattern)
    i = 0
    n = len(norm)
    parts: list[str] = ["^"]

    while i < n:
        ch = norm[i]
        if ch == "*":
            if i + 1 < n and norm[i + 1] == "*":
                if i + 2 < n and norm[i + 2] == "/":
                    # **/ matches zero or more directory segments
                    parts.append("(?:.*/)?")
                    i += 3
                    continue
                parts.append(".*")
                i += 2
                continue
            parts.append("[^/]*")
        elif ch == "?":
            parts.append("[^/]")
        elif ch == "[":
            end = norm.find("]", i + 1)
            if end == -1:
                parts.append(re.escape(ch))
            else:
                inner = norm[i + 1 : end]
                if inner.startswith("!"):
                    inner = "^" + inner[1:]
                parts.append(f"[{inner}]")
                i = end
        else:
            parts.append(re.escape(ch))
        i += 1

    parts.append("$")
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile("".join(parts), flags)


def posix_glob_match(rel_path: str, pattern: str, *, ignore_case: bool = False) -> bool:
    """Match a POSIX relative path against a glob pattern."""
    clean_path = to_posix_rel(rel_path)
    clean_pattern = _normalize_pattern(pattern)
    if not clean_pattern:
        return False

    regex = _compile_glob(clean_pattern, ignore_case=ignore_case)
    if regex.match(clean_path):
        return True

    # If the pattern has no slash (e.g. '*.py' or '.env'), also match the basename.
    if "/" not in clean_pattern:
        basename = clean_path.rsplit("/", 1)[-1]
        if regex.match(basename):
            return True

    return False


def match_any_glob(
    rel_path: str,
    patterns: list[str] | tuple[str, ...],
    *,
    ignore_case: bool = False,
) -> bool:
    """Return True if ``rel_path`` matches any pattern in ``patterns``."""
    return any(posix_glob_match(rel_path, pat, ignore_case=ignore_case) for pat in patterns)


def is_non_code_path(rel_path: str) -> bool:
    """Return True only when ``rel_path`` is clearly documentation or non-code asset."""
    clean = to_posix_rel(rel_path)
    parts = [p.lower() for p in clean.split("/") if p]
    dir_parts = parts[:-1]
    basename = clean.rsplit("/", 1)[-1]
    if (
        any(seg in _CODE_DIR_NAMES for seg in dir_parts)
        or basename.lower() in _CODE_FILENAMES
        or _CODE_TXT_RE.match(basename)
    ):
        return False
    if basename in NON_CODE_FILENAMES:
        return True
    suffix = Path(basename).suffix.lower()
    return suffix in NON_CODE_EXTENSIONS
