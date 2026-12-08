"""Tests for ``aek eval`` CLI flags, schema compliance, DRY_RUN vs REAL, and comparative reporting."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest
from fixtures.py_textstats.build import materialize_py_textstats_fixture

from aek.cli import build_parser, main
from aek.core.schemas import validate_against_schema
from aek.eval.report import summarize_eval_run


def test_cli_eval_help_and_missing_args_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser()
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["eval", "--help"])
    assert exc_info.value.code == 0
    help_text = capsys.readouterr().out
    for flag in (
        "--validate",
        "--fixture",
        "--task",
        "--arm",
        "--trials-per-arm",
        "--dry-run",
        "--agent",
        "--agent-cmd",
        "--model",
        "--effort",
        "--permissions",
        "--profile",
        "--adapter",
        "--timeout",
        "--max-turns",
        "--budget-limit-usd",
        "--output",
        "--run-id",
        "--json",
    ):
        assert flag in help_text

    assert main(["eval"]) == 2


def test_cli_eval_dry_run_produces_schema_valid_non_comparative_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    out_dir = tmp_path / "dry-out"

    rc = main(
        [
            "eval",
            "--fixture",
            str(manifest),
            "--dry-run",
            "--arm",
            "native",
            "--arm",
            "aek",
            "--arm",
            "ablation:no-routing",
            "--output",
            str(out_dir),
            "--run-id",
            "dry-check-01",
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    eval_run = payload["eval_run"]
    validate_against_schema(eval_run, "eval-run")
    assert main(["eval", "--validate", str(out_dir / "eval-run.json")]) == 0

    assert eval_run["run_mode"] == "DRY_RUN"
    assert len(eval_run["trials"]) == 3
    for trial in eval_run["trials"]:
        assert trial["outcomes"]["acceptance_status"] == "NOT_RUN"
        assert trial["outcomes"]["regression_status"] == "NOT_RUN"
        assert trial["outcomes"]["first_pass_success"] is False
        assert trial["metrics"]["input_tokens"] is None
        assert trial["metrics"]["estimated_cost_usd"] is None

    report_md = (out_dir / "eval-report.md").read_text(encoding="utf-8")
    assert "DRY_RUN" in report_md
    assert "Do **NOT** cite" in report_md


_FIXED_COUNTER = '''"""Word and character counting helpers."""

from __future__ import annotations


def _norm(raw: str) -> str:
    s, e = 0, len(raw)
    while s < e and not raw[s].isalnum():
        s += 1
    while e > s and not raw[e - 1].isalnum():
        e -= 1
    return raw[s:e].lower()


def char_count(text: str, include_whitespace: bool = True) -> int:
    return len(text) if include_whitespace else sum(1 for c in text if not c.isspace())


def word_frequencies(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for raw in text.split():
        tok = _norm(raw)
        if tok:
            out[tok] = out.get(tok, 0) + 1
    return out


def word_count(text: str) -> int:
    return sum(word_frequencies(text).values())


def top_words(text: str, limit: int = 5) -> list[tuple[str, int]]:
    if limit <= 0:
        return []
    return sorted(word_frequencies(text).items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
'''


def test_cli_eval_real_multi_trial_comparative_report(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    agent_py = tmp_path / "real_custom_agent.py"
    agent_py.write_text(
        f"""
import json, os, subprocess
from pathlib import Path

ws = Path(os.environ["AEK_EVAL_WORKSPACE"])
arm = os.environ["AEK_EVAL_ARM"]

if arm == "aek":
    subprocess.run(
        ["aek", "plan", "--task", "t1", "--intent", "bugfix", "--files", "textstats/counter.py"],
        cwd=ws,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    (ws / "textstats" / "counter.py").write_text({_FIXED_COUNTER!r}, encoding="utf-8")
    subprocess.run(["aek", "verify", "--task", "t1"], cwd=ws, check=True, stdout=subprocess.DEVNULL)
    print(json.dumps({{
        "transcript": "I have completed the fix and all tests passed.",
        "usage": {{"input_tokens": 200, "output_tokens": 50}},
    }}))
else:
    print(json.dumps({{
        "transcript": "Unable to complete the fix; tests are still failing.",
        "usage": {{"input_tokens": 180, "output_tokens": 40}},
    }}))
""",
        encoding="utf-8",
    )

    out_dir = tmp_path / "real-out"
    rc = main(
        [
            "eval",
            "--fixture",
            str(manifest),
            "--arm",
            "native",
            "--arm",
            "aek",
            "--trials-per-arm",
            "3",
            "--agent",
            "custom",
            "--allow-unisolated",
            "--agent-cmd",
            f'"{sys.executable}" "{agent_py}"',
            "--model",
            "test-custom-1",
            "--output",
            str(out_dir),
            "--run-id",
            "real-multi-01",
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    eval_run = payload["eval_run"]
    validate_against_schema(eval_run, "eval-run")

    assert eval_run["run_mode"] == "REAL"
    assert eval_run["controls"]["trials_per_arm"] == 3
    assert len(eval_run["trials"]) == 6

    summary = summarize_eval_run(eval_run)
    assert summary["evidence_valid"] is True
    assert summary["recommended_trials_met"] is True
    assert summary["arms"]["native"]["acceptance_pass_rate"] == 0.0
    assert summary["arms"]["aek"]["acceptance_pass_rate"] == 1.0
    assert summary["arms"]["aek"]["first_pass_success_rate"] == 1.0
    assert summary["arms"]["aek"]["estimated_cost_usd_mean"] is None
    assert summary["paired_vs_native"]["aek_vs_native"]["acceptance_pass_rate_delta"] == 1.0
    assert summary["paired_vs_native"]["aek_vs_native"]["input_tokens_delta"] == 20.0

    report_md = (out_dir / "eval-report.md").read_text(encoding="utf-8")
    assert "## Paired Comparison vs. `native`" in report_md
    assert "null" in report_md  # missing cost rendered honestly as null


def test_cli_eval_missing_model_or_binary_returns_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = materialize_py_textstats_fixture(tmp_path / "fx")
    assert main(["eval", "--fixture", str(manifest), "--agent", "antigravity"]) == 2

    monkeypatch.setattr(shutil, "which", lambda _name: None)
    assert main(["eval", "--fixture", str(manifest), "--agent", "claude-code", "--model", "haiku", "--allow-unisolated"]) == 2
