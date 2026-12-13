# Reproducible validation

Use Python 3.11 or newer in a clean checkout. Install the declared development dependency and run the single entrypoint:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/validate.py
```

`requirements-dev.txt` pins `pytest==9.0.3`. Only a PR targeting `release` starts CI. The CI workflow uses the same
entrypoint and checks that the checkout is exactly `$GITHUB_SHA` before running
it. Official GitHub Actions are pinned to full commit SHAs. Release CI installs
FFmpeg (including ffprobe) and checks the SHA-256 of the Gitleaks 8.30.1 Linux
x64 archive before extraction. Install these tools on your PATH and add
`--fail-on-skip` to reproduce the release gate. By default local validation
reports skipped cases and their reasons without making a skip fatal.

The command runs the tests under `tests/` and `skills/`, the offline harness
benchmark and the portfolio scanner for the nested `skills/*` scope at Git
`HEAD`. It prints test counts, benchmark outcomes, and the scanner's skill,
finding, blocker, compliance and scope counts. Missing or incomplete checks fail.

The [harness benchmark](harness-quality.md) repeats 25 deterministic cases
three times. All 75 checks must pass, even with `--skip-portfolio`.
No subscription, provider process or login shell is required for the benchmark.
Use `python3 -m harness benchmark --repeat 7` to compare local iterations.
Live inference requires a separate explicit `--live` selection and is excluded from CI.

For an application or data-bearing project, pair this repository validation
with the optional [project delivery profile](delivery-profiles.md), when one is
present. Otherwise reuse only concrete build, service, health, deployment, and
migration commands documented in the repository README, package scripts, CI,
or configuration. `scripts/validate.py` never invents commands from a missing
profile; a stage whose target or read-back evidence is unavailable remains
unverified until it is recorded.

The scanner requires a clean selected scope. Run it after committing the revision under test, or use `python scripts/validate.py --skip-portfolio` only when you are iterating on unrelated uncommitted changes. The skip is explicit and reported.

Portfolio reports are written to a temporary directory and removed after the command. To retain the complete run, pass an explicit evidence directory:

```bash
python scripts/validate.py --evidence-dir /tmp/agents-validation
```

The directory receives raw `pytest-output.txt`, `harness-benchmark.json`, scanner output, and
`portfolio-audit.json`/`portfolio-audit.md`. Validation errors are recorded in
`validation-error.txt`; test and scanner failures still retain their output.
Existing files are never overwritten: a repeated name receives a numeric
suffix such as `pytest-output.1.txt`.

The validator fails for an empty or incomplete inventory, a nonzero scanner
exit or a blocker. Wording signals remain advisory. Prompt scenarios are
fixtures. Evaluation files alone do not establish model or product quality.
Retired workflow tests have been removed with their obsolete entry points.
The current delivery, installation, routing and publication hygiene tests
exercise the maintained paths. Local-only symlinks are never traversed as
public source. See [task and release checks](git-delivery.md).
