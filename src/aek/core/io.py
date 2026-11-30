"""Shared atomic file I/O, secret redaction, and cross-platform command quoting helpers."""

from __future__ import annotations

import json
import os
import re
import shlex
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Any

_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
_AUTH_HEADER_RE = re.compile(
    r"(?i)(\bAuthorization\s*:\s*(?:Bearer|Basic)\s+)[A-Za-z0-9._~+/=-]{8,}"
)
_TOKEN_PREFIX_RE = re.compile(
    r"\b(?:"
    r"gh[pousr]_[A-Za-z0-9_]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{20,}|"
    r"AKIA[0-9A-Z]{16}|"
    r"AIza[0-9A-Za-z_-]{35}|"
    r"xox[baprs]-[0-9A-Za-z-]{10,}"
    r")\b"
)
_BASIC_AUTH_URL_RE = re.compile(
    r"([a-zA-Z][a-zA-Z0-9+.-]*://[^/\s:@\"'\\]+:)([^/\s@\"'\\]+)(@)"
)
_SECRET_KEY_NAMES = (
    r"(?:[A-Z0-9_]*_)?(?:"
    r"SECRET_ACCESS_KEY|ACCESS_TOKEN|AUTH_TOKEN|API_KEY|SECRET_KEY|"
    r"PRIVATE_KEY|CLIENT_SECRET|PASSWORD|PASSWD|TOKEN|SECRET"
    r")"
)
_ENV_SECRET_RE = re.compile(
    rf'(?i)(?P<prefix>(?:\\["\']|["\'])?\b{_SECRET_KEY_NAMES}\b(?:\\["\']|["\'])?\s*[=:]\s*)'
    rf'(?:(?P<esc>\\["\'])(?P<esc_val>(?:(?!(?P=esc)).){{4,}})(?P=esc)'
    rf'|(?P<q>["\'])(?P<q_val>(?:(?!(?P=q)).){{4,}})(?P=q)'
    rf'|(?P<raw>[^\s"\'\\,;\}}\])]{{6,}}))'
)


def _replace_env_secret(match: re.Match[str]) -> str:
    prefix = match.group("prefix")
    esc = match.group("esc")
    if esc is not None:
        return f"{prefix}{esc}[REDACTED]{esc}"
    q = match.group("q")
    if q is not None:
        return f"{prefix}{q}[REDACTED]{q}"
    return f"{prefix}[REDACTED]"


def redact_secrets(text: str) -> str:
    """Redact common credentials, tokens, and private key blocks from persisted output."""
    if not text:
        return text
    cleaned = _PEM_BLOCK_RE.sub("[REDACTED_PRIVATE_KEY]", text)
    cleaned = _AUTH_HEADER_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _BASIC_AUTH_URL_RE.sub(r"\1[REDACTED]\3", cleaned)
    cleaned = _TOKEN_PREFIX_RE.sub("[REDACTED]", cleaned)
    cleaned = _ENV_SECRET_RE.sub(_replace_env_secret, cleaned)
    return cleaned


def ensure_repo_contained_path(
    repo_root: Path,
    target: Path | str,
    *,
    label: str | None = None,
) -> Path:
    """Verify ``target`` and every parent component resolve inside ``repo_root``."""
    raw_str = str(target)
    desc = label or raw_str
    if "\x00" in raw_str:
        raise ValueError(f"Path contains invalid NUL byte: '{desc}'")

    root = repo_root.resolve()
    candidate = Path(target)
    if candidate.is_absolute():
        rel: Path | None = None
        for base in (root, repo_root):
            try:
                rel = candidate.relative_to(base)
                break
            except ValueError:
                continue
        if rel is None:
            raise ValueError(f"Path escapes repository root '{root}': '{desc}'")
    else:
        rel = Path(raw_str.replace("\\", "/"))

    cur = root
    for part in rel.parts:
        cur = cur / part
        resolved_cur = cur.resolve()
        try:
            resolved_cur.relative_to(root)
        except ValueError as exc:
            raise ValueError(
                f"Path escapes repository root '{root}' via symlink or traversal: '{desc}'"
            ) from exc

    resolved_target = cur.resolve()
    try:
        resolved_target.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path escapes repository root '{root}': '{desc}'") from exc
    return resolved_target


def _resolve_target_mode(path: Path, mode: int | None) -> int | None:
    if os.name == "nt":
        return None
    if mode is not None:
        return mode
    if path.exists() and not path.is_symlink():
        return stat.S_IMODE(path.lstat().st_mode)
    umask = os.umask(0o022)
    os.umask(umask)
    return 0o666 & ~umask


def read_text_preserve_newlines(path: Path) -> str:
    """Read UTF-8 text without universal-newline translation."""
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def detect_line_ending(text: str | None) -> str:
    """Return the dominant line ending (``'\\r\\n'`` or ``'\\n'``) in ``text``."""
    if not text:
        return "\n"
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    return "\r\n" if crlf > lf else "\n"


def atomic_write_text(path: Path, content: str, *, mode: int | None = None) -> None:
    """Write UTF-8 text atomically using a temporary sibling file and ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    target_mode = _resolve_target_mode(path, mode)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        if target_mode is not None:
            os.chmod(tmp_name, target_mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Serialize ``data`` as pretty JSON and write atomically."""
    rendered = json.dumps(data, indent=2, sort_keys=False) + "\n"
    atomic_write_text(path, rendered)


_WIN_CMD_META = frozenset(' \t&|<>^()%!"')


def _quote_windows_cmd_arg(arg: str) -> str:
    """Quote an argument defensively for Windows ``cmd.exe`` (``shell=True``)."""
    if any(ch in arg for ch in ("\r", "\n", "\x00")):
        raise ValueError("Windows command argument cannot contain CR, LF, or NUL characters.")
    if arg == "":
        return '""'
    quoted = subprocess.list2cmdline([arg])
    if not (len(quoted) >= 2 and quoted.startswith('"') and quoted.endswith('"')) and any(
        ch in arg for ch in _WIN_CMD_META
    ):
        trailing = len(quoted) - len(quoted.rstrip("\\"))
        backslashes = "\\" * trailing
        quoted = f'"{quoted}{backslashes}"'
    return quoted.replace("%", "%%")


def quote_command_arg(arg: str) -> str:
    """Quote an executable or argument safely for ``shell=True`` across POSIX and Windows."""
    if os.name == "nt":
        return _quote_windows_cmd_arg(arg)
    return shlex.quote(arg)
