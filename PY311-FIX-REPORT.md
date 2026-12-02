# Python 3.11 f-string compatibility fix report

## Root cause

In `tests/test_m2_supplement.py::test_cross_run_refuses_pack_swap_and_reused_approval_ref`
(specifically the `verified-different-step` parametrization where `with_verifier=True`),
lines 167–170 built the `verifier=` line for the generated `plain_approval.py` module as:

```python
verifier_line = (
    "        verifier=f'{quote_command_arg(sys.executable)} "
    f"{{quote_command_arg({str(accept_script)!r})}}',\n"
)
```

Because `repr(str(accept_script))` emits a single-quoted string literal for ordinary paths,
line 9 of the generated `plain_approval.py` became:

```python
        verifier=f'{quote_command_arg(sys.executable)} {quote_command_arg('/path/to/accept_approval.py')}',
```

Reusing the outer f-string quote (`'`) inside an expression `{...}` is PEP 701 syntax
introduced in Python 3.12. Python 3.11 rejects it at import/parse time:

```text
Error: Schema validation failed for pack (.../plain-approval): Cannot import local module 'plain_approval': f-string: unmatched '(' (plain_approval.py, line 9)
```

This caused `main(["run", ...])` to exit `1` instead of `3`, producing `AssertionError: assert 1 == 3`.

### Pre-edit reproduction (Python 3.11.15)

- Command:
  `PYTHONPATH=src uv run --python 3.11 --no-project --with pytest --with PyYAML --with jsonschema python -m pytest "tests/test_m2_supplement.py::test_cross_run_refuses_pack_swap_and_reused_approval_ref[verified-different-step]" -vv --tb=long`
- Result: `1 failed` with `AssertionError: assert 1 == 3` and stderr
  `Cannot import local module 'plain_approval': f-string: unmatched '(' (plain_approval.py, line 9)`.
- Direct `ast.parse` on Python 3.11.15 confirmed `SyntaxError: f-string: unmatched '(' (plain_approval.py, line 9)` on the exact generated module source.

## Fix

Updated `verifier_line` in `tests/test_m2_supplement.py` (lines 167–170) to build the verifier
command via string concatenation instead of generating an f-string:

```python
verifier_line = (
    "        verifier=quote_command_arg(sys.executable) + ' ' + "
    f"quote_command_arg({str(accept_script)!r}),\n"
)
```

**Rationale:** String concatenation (`quote_command_arg(sys.executable) + ' ' + quote_command_arg(...)`)
produces the exact same `str` value as the original f-string while eliminating f-string quote
nesting altogether. Unlike switching the generated f-string's outer quotes to `"..."`, concatenation
remains syntactically valid on Python 3.11 even if `accept_script` contains single quotes, double
quotes, or both (where `repr()` chooses whichever quote form or escapes it needs).

No assertions, other test files, production code in `src/`, `STATE.md`, or docs were changed.

## Verification

Run from `/Users/thanhnguyen/orca/workspaces/ai-engineering-kit/aek-py311-fix` with `PYTHONPATH=src`:

- **`ast.parse` on generated `plain_approval.py`** (tested with 3 path variants: normal path,
  path with single quote, path with double quotes):
  - `/opt/homebrew/bin/python3.11` (3.11.15): OK for all 3 variants.
  - `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14` (3.14.7): OK for all 3 variants.
- **`tests/test_m2_supplement.py` on Python 3.11.15**
  (`PYTHONPATH=src uv run --python 3.11 --no-project --with pytest --with PyYAML --with jsonschema python -m pytest tests/test_m2_supplement.py -q`):
  `20 passed in 2.11s` (all 3 parametrizations of `test_cross_run_refuses_pack_swap_and_reused_approval_ref` green).
- **`tests/test_m2_supplement.py` on Python 3.14.7**
  (`PYTHONPATH=src python3 -m pytest tests/test_m2_supplement.py -q`):
  `20 passed, 1 warning in 1.80s` (warning: `pytest_asyncio` `asyncio.get_event_loop_policy` deprecation).
- **Full test suite on Python 3.14.7**
  (`PYTHONPATH=src python3 -m pytest -q`):
  `182 passed, 1 warning in 100.71s (0:01:40)` (0 failures).
- **Lint (`ruff check tests/test_m2_supplement.py`)**: `All checks passed!` (exit 0).
- **Whitespace check (`git diff --check`)**: exit 0.

## NOT_VERIFIED

- Full pytest suite (`182` tests) on Python 3.11 (`NOT_RUN`; only `tests/test_m2_supplement.py`
  and `ast.parse` checks were executed on Python 3.11.15).
- Python 3.12 / 3.13 local runs (`NOT_RUN`).
- Non-macOS operating systems (Linux / Windows CI runners) and GitHub Actions CI workflow
  (`NOT_RUN`; branch not pushed).
- `mypy tests/test_m2_supplement.py` (`NOT_VERIFIED`: local global Python 3.14 site-packages
  `numpy/__init__.pyi` tripped a Python 3.12 `type` statement syntax error under `python_version = "3.11"`).
- Independent review of the final diff (`NOT_RUN`).
