# Team adoption

Use one approved AEK wheel and dependency lock per Python and OS combination.
Build the wheelhouse from an approved commit in a clean checkout. Keep wheelhouses
and lockfiles under the same access control as release artifacts.

```sh
python -m pip wheel --wheel-dir "$RELEASE_WHEELS" .
python examples/team-ci/lock_wheelhouse.py "$RELEASE_WHEELS" > "$RELEASE_LOCK"

python -m venv .venv
# Activate the environment with the command for your shell.
python -m pip install --no-index --find-links "$RELEASE_WHEELS" --require-hashes -r "$RELEASE_LOCK"
python -m pip check
python -m aek --version
```

Record the source commit beside the lock. Build each new wheelhouse in an empty
directory. Archive the previous approved wheelhouse and lock for rollback. The
lock pins the exact built wheel, including builds that share a package version.

Initialize the pilot checkout with `aek init --profile standard`. Review
`.aek/project.yaml` and commit the policy and intended adapter projections.
Use `aek doctor` to detect config, projection and capability errors. Use
`required_adapter_capabilities` for adapter requirements, and `required: false`
for a deterministic check that policy does not require. The profile can still
require checks of that kind. Inspect `aek sync --dry-run` before updating
projections. Preserve user-owned rules and skills.

## CI

Install the locked wheels from the approved artifact store. Materialize a
trusted base commit and the candidate commit in a checkout. Use an
operator-controlled copy of the script and the lock.

Known limit: the example script loads `.aek/project.yaml` from the candidate
checkout, so a change can weaken the policy that gates it. Until the script can
load policy from the trusted base commit, require CODEOWNERS review on `.aek/`
and branch protection that prevents merging policy changes without that review.

```sh
python examples/team-ci/verify.py "$BASE_COMMIT" --project "$PROJECT_DIR"
```

Run the job with read-only repository permissions and without production secrets.
Project quality commands execute project code. Apply branch protection to the
required CI job and use `verify --strict` for required gates. The example preserves
exit codes from `aek verify`. Exit 1 means FAIL. Exit 2 means a required check or
review is incomplete. Resolve missing tools or review gates and run again. A
passing optional check cannot satisfy a missing required gate.

Archive `.aek/tasks/ci-*/evidence.json` even when the job fails. Label the archive
with the target commit, base commit and AEK wheel digest. Use the organization's
retention period and restrict evidence access to reviewers. Sensitive approval and
held-out files stay in operator-controlled storage.

## Upgrade and rollback

Install proposed upgrades in a new environment alongside the approved one.
Run doctor, inspect sync dry-run and run strict verification in a pilot checkout.
Review policy and evidence migrations before promotion. Older cache receipts
refresh on the next strict verification. Improvement evaluations issued before the
approval policy binding need to be evaluated again before signing.

For rollback, activate the previous approved environment or install from its
archived wheels and hash lock in a fresh environment. Restore reviewed project
config and projections from version control if they changed. Use `aek sync` to
apply the restored layout and rerun doctor and strict verification. Retain both
rounds of evidence under their original release identities.
