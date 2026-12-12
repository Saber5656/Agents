# Current workflow for user-managed skills

`COMMON-AGENTS.md` and the current user request define the operating policy.
Legacy Saihai intake, authority/manifests, fixed roles and approval gates are
retired. Unchanged historical references may explain earlier designs but must
not be loaded as active prerequisites or used to reactivate old infrastructure.

Use clear English for user-facing conversation, progress, handoffs and new report
names, including when input is Japanese. Read `policies/communication.md` for
artifact-language exceptions, source preservation and concise reporting. Follow
established code conventions when descriptive documentation is stale, preserving
explicit requirements, security rules and intended migrations. Report each
observed documentation/code inconsistency and its disposition in the final reply.

Use existing authenticated App/CLI capabilities. Load the canonical local `.env`
when necessary; roots are `AGENTS_ROOT`, `SKILLS_ROOT`, `AGENTS_VAULT_ROOT`.
Never guess a replacement Vault. Keep full available requirements, corrections,
context, decisions and raw evidence privately in Vault, with links from durable
local tasks. Redact secrets and state missing/truncated history explicitly.

Delegate ordinary independent implementation, research and writing to Claude,
and request reviews from a separate Claude execution by default (Sonnet/low).
The agent directly receiving the user request coordinates scope, adoption of findings and final quality (Astra for Codex, the native agent for Devin/Hermes/Cursor). Native applications keep their own models and features; launching Codex is not a prerequisite. Use Codex
Luna/low automatically on actual provider quota exhaustion; authentication,
permission, network and timeout failures are distinct. Direct Codex selection
needs a task-specific reason. Tiny inseparable work may stay with the lead.
Use `python3 -m harness delegate` in `AGENTS_ROOT` for focused work, with
`--kind`, `--workspace`, `--prompt-file` and `--accept`. Group only related
read-only research with `--batch`. Use `--kind review` separately and bind
untracked evidence with `--evidence-file`. When Claude is signed out, a lead
with a confirmed ChatGPT subscription can explicitly select Codex with
`--provider codex --reason` and record why. Never treat login failure as quota.
Check the actual deliverable against the same representative cases before
and after changes. Record output quality, regressions and observed usage.
For this repository, `python3 -m harness benchmark` is the offline check
between iterations. The validator runs it again. See `docs/harness-quality.md`.
Use the Hermes bridge for X search through the existing Grok OAuth route;
record the actual provider and never claim a substitute has X-only access.

For ordinary development, the endpoint is validation, pre-commit review,
accepted finding remediation, minimal commits, branch push/PR, verified merge,
main synchronization and matching chat organization. A task-specific explicit
restriction can narrow it. Do not repeat routine permission questions. A
read-only inspection alone is not publication authorization.

Code behavior changes use TDD. Documentation-only changes explain why code TDD
is inapplicable and use relevant consistency/behavior checks. Every commit is
reviewed; self-review is allowed unless independent review was requested.
Review findings are judged by the main agent. Accepted in-scope defects are
fixed and verified automatically; unrelated discoveries are captured locally
for a separately invoked issueization agent, never silently implemented.

Run one review for unchanged work and evidence. Reuse its recorded result,
including an incomplete or malformed response; a timer or an unchanged failed
check does not authorize another model review. After a relevant adopted repair,
perform only the checks and targeted re-review needed for the changed evidence.
Resolve transport/process state mechanically before deciding whether any new
provider invocation is needed. Do not add frameworks or unrelated improvements
to finish a concrete acceptance task; record new separate work locally instead.

Use one active writer per worktree/ref/shared resource. Pin immutable bases and
reuse matching existing work. Preserve unrelated staged/dirty files and commits.
The local task system keeps execution state separate from issueization status,
with many-to-many work-unit/Issue/PR links and individual acceptance evidence.
A pending unrelated follow-up does not block its originating task.

The current background service must persist before transitions, reconcile old
processes and uncertain remote effects before retry, and recover automatically
when runnable. Worker timeout, quota wait and backoff are not whole-task
abandonment. UI operations remain explicitly pending when the supported App is
unavailable. Never claim App-independent execution from a foreground run alone.

Halt an operation that incurs separate charges beyond subscribed-agent tokens
or concretely violates security. Record the exact action/evidence without secret
values, preserve work and continue independent eligible tasks. Do not turn an
ordinary failing test, repair choice or timeout into a generic approval gate.
Do not switch to paid API inference, provision paid services, disclose secrets,
expand access outside the assignment or bypass repository protection.

GitHub titles/bodies are English and checked for private paths/secrets before
create, edit or comment. Use `Refs` until the actual acceptance is met; distinguish
mock success, tested, installed, merged and real usability. For this Agents
repository, the coordinator may push verified `main` directly as specified by
`policies/repository-delivery.md`; workers do not push the shared default branch.
Other repositories retain their normal PR workflow. Never force push, rewrite
history, bypass hooks/protection, or automatically destroy other work.
