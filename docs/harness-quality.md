# Measuring quality and delegating work

The agent that received the request chooses the acceptance criteria, checks
the evidence and owns delivery. Use a worker when a smaller assignment can
be finished and independently checked. Keep decisions that depend on the
whole request with the lead.

## Measure before and after

1. Pick representative inputs and expected outcomes before editing. Include
   an ordinary success, a failure and an important edge case. Keep the inputs
   and scoring rules fixed. Start behavior changes with a failing test.
2. Check the baseline and each meaningful revision with those cases. Inspect
   the actual artifact, test results and omissions. Fix any loss of correctness
   before comparing token usage. For documents, verify the relevant claims,
   examples and references against their sources.
3. Compare the total work needed for the same accepted results. Include
   retries, reviews and tool output. Keep reported input, cached input, output,
   elapsed time and missing observations separate. Distinguish the requested
   model from a model identified by the provider.
4. Give an independent reviewer the relevant diff and checks. Resolve findings
   by evidence. After a repair, revisit only affected cases and changed
   evidence. Reuse the original result for unchanged work.

These choices draw on the [pstack benchmark checklist](https://github.com/cursor/plugins/blob/main/pstack/skills/benchmark-checklist/SKILL.md)
and [iteration playbook](https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/hillclimb.md).
Apply [experience first](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-experience-first/SKILL.md)
by trying the user's actual journey on the candidate build or watching the
final exported cut. Compare the weakest moment to the same moment in the
previous version. A local test passing cannot establish that experience.
[Encode recurring failures in structure](https://github.com/cursor/plugins/blob/main/pstack/skills/principle-encode-lessons-in-structure/SKILL.md)
with a failing fixture or an executable check near the operation. Remove
duplicated prose when the behavior is enforced there.

## Give a worker one bounded assignment

Run from `AGENTS_ROOT` with the existing environment and Vault configured.
For example, preview two related questions about the same source file.

```sh
cd "$AGENTS_ROOT"
brief=$(mktemp)
cat > "$brief" <<'JSON'
{
  "handoff": "In harness/runner.py, when is a second provider attempted?",
  "limit": "In the same file, what bounds the extra prompt size?"
}
JSON
python3 -m harness delegate --kind research --batch --workspace "$AGENTS_ROOT" \
  --prompt-file "$brief" --accept 'Give the answer and a source location for each ID.' --plan
```

Remove `--plan` to send the assignment. A preview reports the route and
the size of the prompt without logging in or starting inference. The default
limit is 12,288 UTF-8 bytes including the worker instructions. Narrow a large
brief or explicitly change `--max-prompt-bytes`. Extra handoff context is
capped at 4,096 bytes. The full redacted checkpoint stays in the Vault.
These limits cover the supplied text. The provider can also load project
instructions, use tools and consume additional tokens. Bounded Codex workers
omit the automatic skill catalog with `skills.include_instructions=false`.
Provide the specific files the worker needs. See the
[Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).

| Kind | Give the worker | Check before accepting |
| --- | --- | --- |
| `research` | One question or a JSON object of 2–8 related questions with `--batch` | Trace each answer to the cited data or source |
| `implement` | A bounded behavior and files in an isolated writable checkout | Inspect the diff and reproduce the failing and passing tests |
| `write` | The audience, target files, facts and constraints | Read the result and verify claims and links |
| `review` | A separate read-only assignment with specific evidence | Verify each finding and its impact on the change |

Use distinct short IDs starting with an ASCII letter, followed by up to 39
letters, digits, underscores or hyphens. Only research supports batching.
Keep different scopes and permissions separate. Research and review use
Claude's read tools or the Codex read-only sandbox. Editing uses the existing
CLI workspace permissions. Bound the writable checkout itself when isolation
matters. File access depends on the CLI and the workspace permissions.

By default `delegate` sends research and writing to `gpt-6-luna` and
implementation and independent review to `gpt-6.2-sol` at low effort.
The receiving agent owns cross-task decisions and verification. A route
preview is a plan. A CLI request alone does not identify the serving model.

To pin a Codex model, use `--provider codex --reason TEXT --codex-model MODEL`.
An explicit `--provider claude` selects Sonnet at low effort with the existing
`gpt-5.6-luna` quota handoff. `--no-fallback` disables handoff. Never treat a
login or permission error as quota. Each attempt checks subscription access
and blocked billing configuration. The classic [run and review commands](../harness/README.md)
retain their Claude-first defaults for existing integrations.

## Check the record

The default output includes the status and Vault directory. Use `--json` for
the redacted record. Work needs a summary, specific evidence and no remaining
blockers for every item. Exit 0 indicates a complete response or review
approval. Exit 3 indicates actionable review findings. Exit 2 indicates
incomplete work, configuration problems or a failed execution. The lead
still verifies the evidence and makes the acceptance decision.

For a review, supply `--evidence-file relative/path` once per artifact,
especially for untracked, binary or non-Git inputs. The runner compares file
hashes and the available Git snapshot at the start, at completion and on
reuse. A Git status entry alone cannot establish untracked file contents.
Keep the review workspace stable and the run directory separate from it.

For recovery, supply the original arguments with `--run-dir` and `--resume`.
An omitted provider or model reuses the recorded route, including older
Claude defaults and pinned Luna runs. Keep the original override reason
and fallback policy. A conflicting model cannot reuse the record.
The directory must be under `$AGENTS_VAULT_ROOT/01-Projects/agent-runs`.
A completed or malformed answer is reused. A different assignment or changed
review evidence requires its own directory. Resolve transport failures and
reconcile outstanding work before retrying. Inspect reported costs with
`python3 -m harness usage --run-dir "$run_dir" --json` for the saved directory.
Missing usage stays unknown. A worker report does not measure the lead's
subscription balance.

## Benchmark this runner

```sh
python3 -m harness benchmark --repeat 7 --json
python3 scripts/validate.py
```

The offline `runner-v1` suite exercises review decisions, provider event
ordering, quota handling, bounded handoff, recovery and usage accounting.
It uses fixtures and temporary storage. Each of 25 cases must pass every
time. Replay counts measure repeatability. Median wall time is diagnostic.
The [validator](validation.md) runs three repetitions and saves the report
when an evidence directory is supplied.

For a separate live exercise, explicitly choose `python3 -m harness benchmark
--live codex --json` or use `--live claude`. After the offline checks pass,
one read-only batch asks three self-contained questions about retries, file
selection and usage. The command compares exact summaries with local expected
answers and checks the response format. Observed external tool use disqualifies
the exercise. It saves `benchmark.json` in the run
directory. A wrong answer exits 1 and a failed provider call exits 2.
`--repeat` affects only the offline cases. The live run consumes subscription
capacity, has no fallback and is excluded from validation and CI. It provides
a small, repeatable check of the route. Use project-specific tests to judge
real deliverables.

## Inspect a task and compare two outcomes

Run `python3 -m harness status --json`. Supply `--lifecycle PATH` to check
a chat registry. Omitting it skips chat reconciliation, including unlinked
work units. For running work the latest linked
service job takes precedence over task edits. A non-running job, an absent
timestamp, a future timestamp or an update older than 24 hours yields
`activity_unconfirmed`. Inspect the worker and any existing effects before
retrying. Recent records do not establish that a process is still alive.
The dashboard uses the same observation time. The stored task is unchanged.

For a delivery, inspect each task's `verification_gaps` and evidence links.
Acceptance checks, completion records and publication receipts have distinct
roles. Top-level `delivery_verified` covers all tasks and requirements in the
snapshot. Overall `complete` also accounts for pending or unreadable requested
chat operations. Neither flag independently evaluates the artifact's quality.

For repeated work, save two private JSON records like the following. Fix
the input and check definitions before running both versions. Use the same
input digest and versioned check names. Inspect the referenced artifacts
and evidence directly. Use only visible actions and observed counts.

```json
{
  "task": "status",
  "input_id": "fixture-v1",
  "agent": "local runner",
  "artifact": "status.json",
  "checks": {
    "stale-running-v1": {"passed": true, "evidence": "test.log"}
  },
  "actions": [{"action": "Checked the stale task", "evidence": "test.log"}],
  "interventions": 0,
  "retries": 1
}
```

Run `python3 -m harness.compare before.json after.json`. Read regressions and
remaining failures first. The command exits 1 for either, 2 for invalid input
and 0 when every candidate check passes. Numeric differences are after minus
before. Omit unavailable metrics (`interventions`, `retries`, `elapsed_seconds`,
`input_tokens`, `cached_input_tokens`, `output_tokens`). Missing differences
remain null. This compares recorded observations and cannot authenticate
evidence or attribute a change to an individual action. Keep reports private.
