"""Defensive checks for held-out artifact containment across filesystem spellings."""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

import pytest
from conftest import init_git_repo
from fixtures.py_textstats.build import materialize_py_textstats_fixture

from aek.cli import main
from aek.improve.heldout import HELDOUT_WITHHELD, load_heldout_store, operator_paths


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    checkout = tmp_path.resolve() / "répo"
    checkout.mkdir()
    init_git_repo(checkout, {"README": "proposer-visible tree\n"})
    return checkout


def _require_same_directory(path: Path, alias: Path) -> None:
    if not alias.exists() or not path.samefile(alias):
        pytest.skip("Temporary filesystem does not provide this alias")


@pytest.fixture
def firmlink_repo(repo: Path) -> Path:
    if sys.platform != "darwin":
        pytest.skip("APFS firmlinks are macOS-specific")
    alias = Path("/System/Volumes/Data") / repo.relative_to(repo.anchor)
    _require_same_directory(repo, alias)
    return alias


def test_firmlink_alias_cannot_load_checkout_store(repo: Path, firmlink_repo: Path) -> None:
    store = repo / "private-store"
    store.mkdir()
    (store / "task.txt").write_text("synthetic held-out task\n", encoding="utf-8", newline="\n")
    with pytest.raises(ValueError) as error:
        load_heldout_store(firmlink_repo / store.name, repo, verify_lock=False)
    assert str(error.value) == HELDOUT_WITHHELD


@pytest.mark.skipif(sys.platform != "darwin", reason="Tests a native APFS normalization alias")
def test_nfd_alias_cannot_select_checkout_output(repo: Path) -> None:
    alias = repo.with_name(unicodedata.normalize("NFD", repo.name))
    _require_same_directory(repo, alias)
    with pytest.raises(ValueError) as error:
        operator_paths(repo)(alias / "new" / "results")
    assert str(error.value) == HELDOUT_WITHHELD


def test_symlink_component_is_refused_even_when_parent_traversal_cancels_it(repo: Path) -> None:
    parent = repo.parent
    outside = parent / "outside"
    outside.mkdir()
    alias = parent / "alias"
    try:
        alias.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Cannot create a symlink on this filesystem ({exc})")
    check = operator_paths(repo)
    assert check(parent / "new-output") == parent / "new-output"
    with pytest.raises(ValueError) as error:
        check(alias / ".." / "new-output")
    assert str(error.value) == HELDOUT_WITHHELD


def test_containment_normalizes_unicode_and_case_even_for_missing_paths(repo: Path) -> None:
    alias = repo.with_name(unicodedata.normalize("NFD", repo.name.upper()))
    with pytest.raises(ValueError) as error:
        operator_paths(repo)(alias / "new" / "results")
    assert str(error.value) == HELDOUT_WITHHELD


def test_containment_uses_checkout_identity_at_existing_ancestor(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    alias = repo.parent / "same-identity"
    alias.mkdir()
    checkout_info = repo.stat()
    real_stat = Path.stat

    def stat(path: Path, *args, **kwargs):
        return checkout_info if path == alias else real_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)
    with pytest.raises(ValueError) as error:
        operator_paths(repo)(alias / "new" / "results")
    assert str(error.value) == HELDOUT_WITHHELD


def test_containment_fails_closed_on_lookup_error(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = repo.parent / "inaccessible"
    real_lstat = Path.lstat

    def lstat(path: Path):
        if path == target:
            raise PermissionError("operator-only path details")
        return real_lstat(path)

    monkeypatch.setattr(Path, "lstat", lstat)
    with pytest.raises(ValueError) as error:
        operator_paths(repo)(target / "new" / "results")
    assert str(error.value) == HELDOUT_WITHHELD


def test_heldout_eval_cli_refuses_firmlink_output(repo: Path, firmlink_repo: Path, capsys) -> None:
    manifest = materialize_py_textstats_fixture(repo.parent / "private-fixture")
    args = ["eval", "--fixture", str(manifest), "--heldout-repo", str(repo), "--arm", "native", "--dry-run"]

    assert main([*args, "--output", str(repo / "heldout-results")]) == 1
    assert HELDOUT_WITHHELD in capsys.readouterr().err
    result = main([*args, "--output", str(firmlink_repo / "heldout-results")])
    assert not (repo / "heldout-results").exists()
    assert result == 1
    assert HELDOUT_WITHHELD in capsys.readouterr().err
