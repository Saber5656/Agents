# Skills in Agents

User-managed source skills live under `skills/<skill-name>/` in the Agents
repository. `$AGENTS_ROOT`, `$SKILLS_ROOT`, and `$AGENTS_VAULT_ROOT` come from the
ignored local `.env`; `.env.example` documents the portable variables.

Each skill contains `SKILL.md` and optional `agents/`, `references/`, `scripts/`,
`evals/`, and `tests/` directories. Vendor-owned `.system/` and plugin packages,
local evaluation output, and installed-only user skills retain separate
provenance. Do not overwrite an installed-only skill or local customization.

Use [the current workflow](CURRENT-WORKFLOW.md). Keep shared instructions
there and load each skill's examples and references only when needed.
For branch and release behavior follow [repository delivery](../policies/repository-delivery.md).

See [preserving installation](../docs/skill-installation.md) for inventory,
file-specific deployment, effective digest read-back, and preimage rollback.
Never point every consuming surface at a replacement root without first
reconciling existing copies and preserving local edits. App reload and real
behavioral verification are distinct from source edits and filesystem checks.

Keep examples portable with relative paths or environment variables.
