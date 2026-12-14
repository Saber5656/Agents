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
  section, requests a plan and supplies both to Astra.
- PreToolUse requests a check for each supported action. A rejection denies the
  action. A stop invalidates the plan. PostToolUse records available status fields.
- Stop rereads the quality section and reviews the proposed response with recent
  activity. One correction may be requested. Unresolved objections halt the turn.
  A Stop hook cannot retract text already displayed or reverse side effects.
- Each model call can add latency and consume Devin quota. No alternate model or
  API key fallback is configured. Missing plans, invalid replies, wrong models
  and provider errors block affected operations when the handler runs.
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
