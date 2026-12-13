# Skill Portfolio Audit Contract

## Snapshot identity

Bind every audit to an immutable repository revision and an explicit repository-relative scope list. Nested skill roots are valid when the manifest selects them explicitly (for example `skills/*`). Compute `scope_digest` over sorted repository-relative paths and content digests. If source files change during the audit, a selected skill is missing, or HEAD differs from the manifest, return `audit_incomplete` with exit code `2`; never combine observations from different revisions.

## Provenance profiles

Do not treat the same skill copied into plugin caches, system directories, symlinked install roots, and task worktrees as independent source skills. Record source identity, canonical repository, revision, and copy type.

Profile resolution order:

1. explicit caller mapping;
2. tracked repository provenance policy;
3. verifiable upstream package metadata;
4. `unclassified`.

## Deterministic findings

- YAML/frontmatter cannot be parsed.
- required portable or profile-specific field is missing.
- directory name and `name` disagree.
- duplicate active names exist in the same canonical source set.
- invalid status/category/profile enum.
- referenced local file, script, test, fixture, or eval input does not exist.
- eval JSON is invalid, names another skill, or repeats IDs. Each case needs
  an integer or nonempty text ID, a prompt and an observable outcome.
  Supplied assertions or expectations are nonempty lists of nonblank strings.
- read-only contract declares obvious write/mutation tools without an explained evidence-output boundary.
- active contracts reference a removed/deprecated capability without migration evidence.
- benchmark claims freshness without a matching evaluated contract digest.

Unrelated untracked paths outside the explicit scope do not invalidate the audit. A selected directory, `SKILL.md`, or nested input symlink is rejected before its target is read when it crosses the repository boundary.

## Semantic review candidates

Semantic candidates require human/agent reasoning and must not be hard-coded as automatic deletion or compliance:

- duplicate user intent and output artifact;
- trigger collision or routing ambiguity;
- mixed responsibilities or control-plane ownership;
- merge/split/retirement opportunity;
- assertions that do not discriminate skill behavior;
- benchmark methodology that hides failure or variance.

## Baseline comparison

Finding identity is `rule_id + canonical sorted skill IDs + normalized evidence locator`. Compare current and previous reports:

- absent→present: `new`;
- present→present: `existing`;
- present→absent: `improved`;
- evidence cannot be compared: `unverified`.

Standalone audits use `report_only` by default. With a baseline,
`new_blockers` reports a nonzero status for new blockers. The Agents release
validator also reads the full inventory and refuses any deterministic
blocker, including pre-existing ones. Semantic candidates remain advisory.

## Retirement evidence

A retirement proposal includes consumers, active references, docs, roles, scripts, tests, evals, migration target, capability parity, order of operations, rollback, and explicit approval owner. Reference count zero alone is insufficient.
