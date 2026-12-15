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
installation. Inspect the resulting user hooks and enable and trust each new
command in Codex `/hooks`. Restart the client and verify a disposable turn.
Reinstall after moving the checkout or interpreter and retire stale commands.
To recover from a broken install, use the client's hook settings outside the
affected turn. Never approve a task on the strength of a failed check.

## Lifecycle and limits

- SessionStart reads COMMON-AGENTS.md. UserPromptSubmit rereads the quality
  section and starts a private background worker. Plans and corrections are
  delivered at subsequent tool boundaries. A worker coalesces activity per turn.
  Superseded guidance is discarded. Pending review never implies approval.
- PreToolUse continues immediately for a narrow list including pwd, git status
  and git diff --stat. Edits, compound commands and unknown tools require
  synchronous review. A denial prevents execution. PostToolUse records available
  status fields. The final review supersedes any outstanding background work.
- Stop rereads the quality section and reviews the proposed response with recent
  activity. One correction may be requested. Unresolved objections halt the turn.
  A Stop hook cannot retract text already displayed or reverse side effects.
- Calls use Devin quota. No API key fallback is configured. Missing turn state,
  invalid replies, wrong models and provider errors block guarded checks.
  An unavailable observer reports a warning at a later hook.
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
