# Installing, Upgrading, and Removing AEK

This guide covers installing `aek` from a clean checkout, adopting it in a repository, upgrading safely, and removing AEK cleanly without clobbering existing project files.

---

## 1. Prerequisites

- **Python:** `3.11+`
- **Git:** `2.x+` (recommended; AEK also works in non-Git directories via filesystem fallback)
- **Virtual environment (`venv`):** strongly recommended so `aek` and its runtime dependencies stay isolated from system Python.

---

## 2. Install from a Clean Checkout

From a clean checkout of the AEK repository:

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install .
```

*(For local development or running tests, install with `pip install -e ".[dev]"`.)*

Verify the installation from outside or inside any directory:

```bash
aek --version
aek --help
```

`aek` installs as a standalone CLI with bundled JSON Schemas, built-in governance profiles (`rapid`, `standard`, `regulated`), and 5 portable `SKILL.md` skills.

---

## 3. Quickstart in a Target Repository

Change into your target repository (or pass `-C /path/to/repo`) and initialize AEK:

```bash
cd /path/to/your-project
aek init --profile standard
```

What `aek init` creates and updates:
- Creates `.aek/project.yaml` (auto-detecting common Python/Node/Go/Rust test and lint commands without modifying source code).
- Creates or appends `.aek/.gitignore` (`tasks/` and `skills/`, or `skills/` only when `commit_evidence: true`) without overwriting existing entries.
- Runs `aek sync` for enabled adapters (default: `antigravity`), injecting a delimited `<= 1,500`-byte managed block (`<!-- aek:begin -->` ... `<!-- aek:end -->`) into `AGENTS.md`, merging `.aek/skills` into `.agents/skills.json`, and staging bundled skills into gitignored `.aek/skills/`.
- **Conflict-safe guarantee:** Pre-existing user rules in `AGENTS.md` (or `CLAUDE.md` / `.github/copilot-instructions.md`) and pre-existing entries in `.agents/skills.json` are preserved verbatim. Malformed markers or invalid JSON fail fast with zero mutations.

Verify the setup and commit the tracked AEK setup files (`.aek/project.yaml`, `.aek/.gitignore`, and adapter rules/config files such as `AGENTS.md` / `.agents/skills.json`) so uncommitted init files do not count toward task scope during `FAST`-path checks:

```bash
aek doctor
git add .aek/project.yaml .aek/.gitignore AGENTS.md .agents/skills.json
git commit -m "chore: adopt aek"
```

Run a task end-to-end:

```bash
aek plan --task my-fix --intent bugfix --files src/app.py
# ... make edits and add/update tests ...
aek verify --task my-fix
aek status --task my-fix
```

If a human decision gate is triggered (e.g. `sensitive_path` or `breaking_change`), record it interactively in a live TTY:

```bash
aek approve --task my-fix --gate sensitive_path
```

---

## 4. Upgrading AEK

1. Update the installed package inside your virtual environment from the updated AEK checkout:

   ```bash
   source /path/to/venv/bin/activate
   pip install --upgrade /path/to/ai-engineering-kit
   ```

2. Refresh adapter projections inside each adopted repository:

   ```bash
   cd /path/to/your-project
   aek sync --dry-run    # preview any updates
   aek sync              # apply updates idempotently
   aek doctor
   ```

### Idempotency & No-Overwrite Guarantees

- Re-running `aek init` or `aek sync` on an already-initialized repository is **safe and idempotent** — unchanged files are untouched and existing `.aek/project.yaml` settings are preserved.
- Passing conflicting `--name`, `--profile`, or `--adapter` flags to `aek init` without `--force` exits `1` and refuses to overwrite `.aek/project.yaml`.
- Directory-based adapters (`claude-code`, `codex`, `copilot`) refuse to overwrite colliding user-owned skills that lack the `<!-- aek:managed-skill -->` marker.

---

## 5. Clean Removal

To remove AEK from a repository without disturbing pre-existing project configuration:

1. **Remove AEK-managed adapter blocks, entries, and staged skills:**

   ```bash
   aek sync --remove
   ```

   This removes **only** the `<!-- aek:begin -->` ... `<!-- aek:end -->` block from `AGENTS.md` / `CLAUDE.md` / `.github/copilot-instructions.md`, removes the `.aek/skills` entry from `.agents/skills.json` (preserving any other entries/keys), and deletes AEK-managed staged skills (deleting empty AEK-created files/directories while keeping pre-existing user content intact).

2. **(Optional) Remove canonical AEK config and local task state:**

   ```bash
   rm -rf .aek
   ```

3. **Uninstall the `aek` CLI package from your Python environment:**

   ```bash
   pip uninstall -y aek
   ```

---

## 6. Adapter Support & Verification Status

| Adapter | Managed Artifacts | Status | Notes |
|---|---|---|---|
| `antigravity` | `AGENTS.md` block + `.agents/skills.json` + gitignored `.aek/skills/` | **VERIFIED** | Verified in live `agy` sessions loading all 5 skills. |
| `claude-code` | `CLAUDE.md` block + `.claude/skills/<name>/SKILL.md` | **VERIFIED** | Verified in live `claude -p` CLI session. |
| `codex` | `AGENTS.md` block + `.agents/skills/<name>/SKILL.md` | **UNVERIFIED** | Prior live `codex exec` attempt failed (`model_not_found`); flagged `warn` in `aek doctor`. |
| `copilot` | `.github/copilot-instructions.md` block + `.github/skills/<name>/SKILL.md` | **UNVERIFIED** | Not live-tested in an environment with Copilot CLI installed; flagged `warn` in `aek doctor`. |
| `generic` | `AGENTS.md` block only (`skills="unsupported"`) | **UNVERIFIED** | Rules-only fallback; not live-tested against a standalone generic agent. |

Select adapters during initialization with `aek init --adapter <name>` (repeatable) or by editing `adapters:` in `.aek/project.yaml` followed by `aek sync`.

---

## 7. Security & Operational Notes

- **Untrusted repositories:** Deterministic checks configured in `.aek/project.yaml` (`checks[].command`) execute via your system shell during `aek verify`. Always inspect `.aek/project.yaml` before running `aek verify` in an untrusted repository.
- **Check cache fingerprinting (`watch_paths` opt-in):** Auto-detected checks in `.aek/project.yaml` omit `watch_paths` so `aek verify` uses the safe git-diff fallback (`aek:git_head` + `aek:git_diff` + changed files). Setting `checks[].watch_paths` is an explicit opt-in with a trade-off: a cached `PASS` is invalidated **only** when a file matching `watch_paths` changes (changes to unmatched test data, fixtures, or config files will not invalidate the cache).
- **Human gate enforcement:** `aek approve` requires an interactive TTY to record `PASS` (`recorded_via: interactive-tty`); non-interactive invocations remain `NOT_RUN`. Because a local agent with PTY access can theoretically drive a TTY prompt, high-assurance enforcement should pair AEK with signed commits or external CI approvals.
- **Path & output safety:** `task_id` values and repo target paths are strictly confined inside `.aek/tasks/` and the repository root; recognized secrets/tokens are redacted from persisted deterministic `output_tail` and eval transcripts.

### Running REAL evaluations

`aek eval --dry-run` prepares a pinned fixture and records setup evidence without running
agent or grader commands. REAL evaluation defaults to the agent's `plan` permission mode.
Use `--sandbox-image sha256:<local-image-id>` to run the agent and graders in separate
offline Linux containers on a trusted local Docker engine. Build or provision the image
with the agent executable, Python, Git, AEK dependencies, and fixture test tools it needs.
Use an image without credentials. Only the isolated trial checkout is writable. Its Git
metadata and the snapshotted AEK source are mounted read-only. Host environment secrets,
home directories, and Docker sockets are outside the trial mounts. No model API traffic
can leave these containers.

Use `--allow-unisolated` only with operator-trusted local fixtures and tools when an
offline container cannot run the agent. This mode permits host filesystem access and
has best-effort process cleanup. It is unavailable for operator-only held-out runs.
`--permissions dangerously-skip-permissions` additionally requires
`--allow-unsafe-permissions`. Reports record the execution boundary and image ID.

### Deterministic gate reuse

Checks execute on every verification by default. For a local deterministic check with a
complete dependency inventory, declare `watch_paths` and `cache_toolchain` on the check.
List executable names on `PATH`, absolute executable paths, or repository version files
prefixed with `./`. Include transitive tools and version inputs that are outside the
standard dependency manifests. Include every repository input in `watch_paths`. Files
ignored by Git, remote services, mutable external data and clocks make a check unsuitable
for reuse. Environment changes invalidate the fingerprint. List environment variables
whose values can appear in command output under `cache_env` to redact those values.

Use `aek verify --strict` in CI and for release gates. `--no-cache` remains an alias.
Existing receipts with the older fingerprint format are stale and refresh on verification.

### Adapter capability requirements

Set `required_adapter_capabilities: [rules, skills, workflow, quality_gates]` in
`.aek/project.yaml` when every enabled adapter must provide these capabilities.
`aek doctor` reports an error and `aek sync` refuses before writing projections
when a requirement is unavailable. The generic adapter supports rules plus the
shared AEK CLI workflow and gate commands. Its skill discovery is unsupported.
Native hooks are unsupported for every adapter.

The isolated eval fixture commit must contain regular files. AEK generates its
project configuration inside each trial. Pre-existing `.aek/` configuration,
Git symlinks and submodules are refused before host-side setup.

For hashed wheel installation, CI evidence retention and staged rollback, see [team adoption](team-adoption.md).
