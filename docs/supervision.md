# Codex supervision

Astra communicates and executes. Devin SWE-2.1 Medium plans each submitted
turn, checks proposed actions and reviews the answer. Explicit user requirements
and authorization remain binding. Keep technical review and delivery checks.
This uses a dedicated CLI path. The ordinary Devin worker and its restriction
on generic read-only review are unchanged.

## Setup

Install the [Devin CLI](https://docs.devin.ai/cli/) in `~/.local/bin`, sign in
with the intended account and verify `devin models` lists `swe-2-1-medium`.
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
  authorization still apply. No Devin review can be inferred.
- SessionStart reads COMMON-AGENTS.md. UserPromptSubmit rereads the quality
  section and starts a private background worker. Plans and corrections are
  delivered at subsequent tool boundaries. A worker coalesces activity per turn.
  A critical warning superseded by a newer review request or a newer
  observed action is advisory. A plan covers the original request.
  Pending review never implies approval.
- PreToolUse continues immediately for a narrow list including pwd, git status
  and git diff --stat. Edits, compound commands and unknown tools get a
  synchronous review attempt. PostToolUse records available status fields.
  Ordinary corrections are guidance for the next step. They cannot change
  a tool call already submitted. A hook never grants tool permission.
- Only a current, validated `stop` with `severity: critical` from the expected
  reviewer stops work. The reply must name a supported hazard and quote
  the relevant request, tool arguments, latest action or proposed answer.
  The model judges the risk. The program checks the source of the quote.
  A confirmed finding denies tool calls for that turn even if Devin
  subsequently fails. Resolve the hazard and submit a new request to resume.
- Stop attempts a synchronous final review. One correction may continue
  the turn. Further corrections are warnings. Only a critical finding halts
  the turn. A Stop hook cannot retract text or reverse side effects.

## If supervision is unavailable

Missing or invalid state, oversized input, stale responses, a wrong model,
an invalid decision and CLI failures give warnings. Work continues within
existing authorization. Report the missing review. Never claim approval or
use an outage as permission for publication, charges or destructive work.

Run `python3 -I scripts/codex-supervision.py --status` for the local retry
window. This does not call Devin. No active cooldown does not prove health.
Check `devin auth status` and `devin models` separately. Successful login
and model listing do not establish inference availability.

Planning, observation and tool checks time out after 25 seconds per attempt.
A final answer review can take up to 75 seconds within the 95-second hook
timeout. Both timeouts are advisory. A free-model rate limit pauses
new supervision calls across turns until the reported UTC reset time, or
60 seconds if unknown. Timeouts, a missing CLI and other nonzero exits
pause attempts for 30 seconds. The next eligible hook tries again. The
private `devin-health.json` stores only a reason and retry timestamp. Raw
stderr is never displayed or stored. No paid model or API key fallback
is configured.

## Providers and scope

- In `harness/supervisors.py`, ACTIVE selects planning, guarded checks and
  final review. OBSERVER selects follow-up checks (SWE-2.1 Low). For a new
  provider such as DeepSeek, review authorization and cost, add a read-only
  adapter returning the observed model ID and JSON reply, and change both
  selections. ORIGINAL identifies legacy plans. No DeepSeek calls are enabled.
- This applies to all participating Codex sessions, including CLI workers. Hook
  trust, supported events, timeout behavior and sandbox permissions are host
  controls. Hooks cannot enforce policy on clients that skip them or protect
  their own code against a process with unrestricted local write access.

## Data flow

Devin receives the redacted prompt, quality rules, plan, proposed tool arguments,
recent operation summaries and proposed answer. Tool responses contribute only
numeric or boolean status fields. No automatic workspace diff is sent. Include
verification evidence in the answer. Redaction is best effort. Do not submit
secrets or material that cannot be shared with Devin. Account-side retention
also applies. Local turn state lives under `~/.local/state/agents/supervision`
with private permissions. Approved completion removes the turn data. New submissions prune abandoned
turns older than 24 hours. Up to 256 empty lock files can remain.
