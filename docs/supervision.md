# Codex supervision

Choose one profile for local Codex. [Gemini handoff](gemini-handoff.md) uses
two synchronous hooks for Astra. It replaces the five entries below and
requires explicit confirmation of a proposed task. The supervisor settings,
status counters and failure behavior below apply to the five-hook profile only.

## Five-hook supervision

Astra communicates and executes. By default Devin SWE-2.1 Low assigns the
work, checks proposed actions and observes results in the background.
SWE-2.1 Medium reviews the answer. Explicit user requirements
and authorization remain binding. Keep technical review and delivery checks.
This uses a dedicated CLI path. The ordinary Devin worker and its restriction
on generic read-only review are unchanged.

## Setup

Install the [Devin CLI](https://docs.devin.ai/cli/) in `~/.local/bin`, sign in
with the intended account and verify `devin models` lists both `swe-2-1-low`
and `swe-2-1-medium` as free.
Check the plan and quota before enabling user-wide inference. Trust the stable
Agents checkout in Devin after inspecting it. From that checkout run
`python3 -I scripts/codex-supervision.py --install` using a stable Python 3.11+
installation. Use the same interpreter for upgrades. Registration sets
`onFailure: continue` for new hooks and updates matching Devin commands
with their managed status messages. It does not enable or trust them.
Inspect all five entries in Codex `/hooks`. Changed entries may require
renewed trust. Restart the client and verify a disposable turn. Reinstall
after moving the checkout or interpreter and retire stale commands.
If a previous installation prevents repairs, use Codex hook settings
outside the affected turn.

## Lifecycle and limits

- With hooks absent or disabled, native Codex permissions and the user's
  authorization still apply. No supervisor review can be inferred.
- SessionStart supplies COMMON-AGENTS.md. On each [UserPromptSubmit](https://learn.chatgpt.com/docs/hooks#userpromptsubmit)
  the command sends the redacted current request to the supervisor before
  Astra starts. The supervisor returns a goal, ordered steps, constraints and
  checks. A valid assignment, including a revised one, goes into
  `hookSpecificOutput.additionalContext` together with the quality rules.
  The original user message remains visible to Codex. Astra executes the
  assignment and uses the request to preserve intent and permissions. A
  follow-up may require context that only Astra has. This hook can supply
  instructions but cannot enforce a model's interpretation.
- PreToolUse continues immediately for a narrow list including pwd, git status
  and git diff --stat. Edits, compound commands and unknown tools get a
  synchronous review attempt. A hook never grants tool permission.
  Corrections guide the next step. They cannot change an already submitted call.
- PostToolUse records available status fields. One background worker per turn
  coalesces overlapping updates. After success, posts within five seconds
  update history without starting a fresh worker. The next eligible observation
  and the final review can see recent actions. A superseded critical warning
  becomes advice. Pending review never implies approval.
- Only a current, validated `stop` with `severity: critical` from the expected
  reviewer stops work. The reply must name a supported hazard and quote
  the relevant request, tool arguments, latest action or proposed answer.
  The model judges the risk. The program checks the source of the quote.
  For observation, the reviewer must also explicitly confirm that the hazard
  is still active with `ongoing: true`. A past operation alone is advisory.
  For overlapping calls, a pending action must have a tool ID. Its completion
  supersedes a finding based on its earlier pending status.
  A confirmed finding denies tool calls for that turn even if the supervisor
  subsequently fails. Resolve the hazard and submit a new request to resume.
- Stop attempts a synchronous final review. One correction may continue
  the turn. Further corrections are warnings. Only a critical finding halts
  the turn. A Stop hook cannot retract text or reverse side effects.

## If supervision is unavailable

Missing or invalid state, oversized input, stale responses, a wrong model,
an invalid decision and CLI failures give warnings. Work continues within
existing authorization. Report the missing review. Never claim approval or
use an outage as permission for publication, charges or destructive work.

When assignment fails, the hook explicitly instructs Astra to proceed from
the request. Time limits are 45 seconds for assignment, 35 for guarded checks,
45 for background observation and 75 for final review. Each synchronous
hook has a 95-second host timeout. For the built-in read-only Devin reviewer,
a guarded check has 18 seconds for the initial call and up to 17 seconds
for one retry. An observation has 23 seconds and up to 22 seconds. The retry
uses only the remaining budget. It repeats the same review on the same model,
never the tool operation. It consumes another free-model call. A slow first
reply can be cut short to leave room for this retry. A timeout is the only
retry trigger. Explicit quota, login and permission errors take precedence
over timeouts. Those errors, malformed replies and custom adapters do not
trigger retries. Assignment and final review retain one attempt each.

After a failed check or observation, that stage backs off for 30 seconds
in that turn. A failed check still reports its cause if tool activity changes
during the wait. If a check cannot reacquire the turn lock within half a
second, a confirmed critical finding still stops work. A synchronous stop
publishes an empty `.halt` marker for the current turn before saving state. Otherwise the
hook warns without overwriting turn state. An empty `.missed` marker per
call lets the matching completion restore the redacted action for observation.
The marker immediately supersedes older observer findings. It starts the
per-turn backoff only if the review itself failed without a shared pause.
A temporary empty `.checking` file covers each guarded invocation. A final
review cannot approve or remove a turn with a live check or a new missed
action. An in-flight check alone cannot cancel a critical finding on an
unchanged answer. After 95 seconds without a matching completion, a fresh final review
can assess the answer with an explicit missing-result notice. The hook also
reports the gap to Astra. Approval of the answer cannot verify the action.
A different turn cannot inherit these results. Identical warnings are
suppressed when state can be saved. Final review still reports failure. Only an explicit Devin rate limit pauses new calls across turns
until the reported UTC reset time, or 60 seconds if unknown. Saving that
shared pause is best effort. If another process holds the lock for half a
second or the remaining budget expires, a separate quota file preserves
the reset. The latest valid reset applies. Private `devin-health.json` and
any `devin-health.*.quota` files contain only a reason and retry time.
The hook does not record provider stderr. No paid fallback is configured.

Run `python3 -I scripts/codex-supervision.py --status` to see the configured
models, quota wait and best-effort counters for the current UTC day and
configuration. `attempts` counts attempted reviews. `responses` counts returned
model replies before decision validation. `valid` and `invalid` show validation
outcomes. `failed` includes invalid replies and transport failures, with
`timeouts` counting reviews that ended in timeout. Each review counts once
even when retried. `retries` counts entries into the retry path, subject to
the same quota check. `recovered` counts validated replies on retry.
`skipped` counts throttled requests and
ineligible submissions. `issued` counts prepared
hook outputs for assignments, guarded feedback and final decisions. A valid
reply may be stale. Counters alone cannot prove that Astra saw or followed an
instruction. Status does not call the provider. Verify a fresh turn end to end
and compare the assignment in the hook output with Astra's first response.

## Changing the supervisor

No file is required for the defaults. To switch all stages together use a
private, user-owned `~/.config/agents/supervision.toml`. Changes apply on the
next request. A turn with a changed configuration gets a warning and cannot
reuse the previous assignment. An invalid file disables supervision with a
warning. It never selects a different provider automatically.

```toml
provider = "devin"
model = "swe-2-1-medium"
task_model = "swe-2-1-low"
observer_model = "swe-2-1-low"
```

Omit both overrides to use the same model throughout. `task_model` applies
to assignments and guarded checks. `observer_model` applies to observations.
Built-in Devin accepts only the two models above. For another provider use a trusted,
read-only local adapter, after verifying data sharing, authorization and cost.

```toml
provider = "command"
command = "/absolute/path/to/review-adapter"
model = "provider-model-id"
```

The command runs directly without a shell, with HOME and a limited PATH.
It receives one JSON object on stdin with `model`, `stage` (plan, check,
observe or review) and `prompt`. Return one JSON object on stdout containing
the observed `model` and a `response` object following that stage's prompt.
For example, a successful check can return
`{"model":"provider-model-id","response":{"decision":"approve","guidance":"In scope."}}`.
The adapter controls its own authentication, read-only behavior and billing.
Use only a trusted executable in a trusted directory. Use physical paths for the
configuration and adapter. Symlinks, group or world writable files and
replaceable directory entries are rejected. No Google or DeepSeek endpoint is enabled by this example.

Hook trust, supported events, timeout behavior and sandbox permissions are
host controls. Existing installations may retain a Devin status label. Use
`--status` for the selected provider. Hooks cannot enforce policy on clients
that skip them or protect their code from unrestricted local writes.

## Data flow

The built-in Devin command turns off optional [configuration imports](https://docs.devin.ai/cli/reference/configuration/read-config-from)
from Claude, Cursor and Codex in its temporary configuration. Native Devin
and standard project rules still load. Tool denials and the sandbox remain
in force. The shared user configuration is unchanged.

The only task input supplied by the hook for assignment is the redacted prompt.
Later stages receive that prompt, the assignment and either the proposed tool
arguments, up to three recent operations for observation, or up to twelve
operations, pending feedback, quality rules and proposed answer for review. Tool responses contribute only
numeric or boolean status fields. No automatic workspace diff is sent. Include
verification evidence in the answer. Redaction is best effort. Do not submit
secrets or material that cannot be shared with the configured provider. Account-side retention
also applies. Local turn state lives under `~/.local/state/agents/supervision`
with private permissions. Approved completion removes the turn data. New submissions prune abandoned
turns, empty check and recovery markers and extra quota files older than 24 hours.
Up to 256 empty turn lock files can remain.
