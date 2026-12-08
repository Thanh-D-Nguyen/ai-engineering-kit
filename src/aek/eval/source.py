"""Identity of the AEK source tree an eval run actually executed (recorded as ``aek_source``).

The digest is defined over Git blob ids so it can be computed both from a checkout on disk (by the
harness, for the package it imported) and from a Git tree object (by ``aek improve``, for the
baseline and candidate trees) and compared byte-for-byte.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from pathlib import Path


def git_blob_id(data: bytes) -> str:
    """Git's object id for a blob with ``data`` (SHA-1 over ``blob <len>\\0<data>``)."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def is_source_entry(rel_path: str) -> bool:
    """Byte-code caches are build output, not source."""
    parts = rel_path.split("/")
    return "__pycache__" not in parts and not rel_path.endswith((".pyc", ".pyo"))


def digest_entries(entries: Iterable[tuple[str, str]]) -> str:
    """SHA-256 over sorted ``(package-relative POSIX path, blob id)`` pairs."""
    body = "".join(f"{path}\0{blob}\n" for path, blob in sorted(entries) if is_source_entry(path))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def package_digest(package_dir: Path) -> str:
    """Digest of every file under ``package_dir`` as it exists on disk (symlinks hash their target text)."""
    entries: list[tuple[str, str]] = []
    for dirpath, dirnames, filenames in os.walk(package_dir, followlinks=False):
        linked = [d for d in dirnames if (Path(dirpath) / d).is_symlink()]
        dirnames[:] = [d for d in dirnames if d != "__pycache__" and d not in linked]
        for name in [*filenames, *linked]:
            path = Path(dirpath) / name
            rel = path.relative_to(package_dir).as_posix()
            data = os.readlink(path).encode("utf-8") if path.is_symlink() else path.read_bytes()
            entries.append((rel, git_blob_id(data)))
    return digest_entries(entries)


def running_package_digest() -> str:
    """Digest of the ``aek`` package this process imported (what adapters and the CLI shim run)."""
    return package_digest(Path(__file__).resolve().parents[1])
