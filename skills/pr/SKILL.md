---
name: pr
description: Create or update an authorized GitHub PR, including a release promotion. Ordinary Agents tasks finish with push.
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---

# pr

For a release use the same repository's `main` as head and `release` as base.
Read both remote SHAs. Do not create or push a task branch for a promotion.
For a project that requires task PRs, verify the intended base and publish the
reviewed task ref first. Follow `$AGENTS_ROOT/policies/repository-delivery.md`.

1. Check the actual diff, outgoing commits and public text for private paths
   and secrets. Write the title and body in English unless another language
   is requested for the PR. Include user-visible changes, checks and limits.
   Use `Closes #N` only for satisfied acceptance criteria.
2. Look up **open** PRs by exact repository, source and target. Exclude forks
   for promotions. For fork contributions verify the authorized source owner
   and branch through the connector. Reuse one match. Reconcile
   multiple matches or a lost create response before any further mutation.
3. Use a supported connector or `GitHub.create_or_reuse_pr` to create a draft.
   Preserve existing metadata unless asked to change it. Read back URL, number,
   head SHA, base, title and body. Do not manually summon review bots.
4. Recheck current-head CI and reviews after fixes. For Saber5656 public
   non-fork releases, mark the reviewed draft ready for review, recheck both
   SHAs and all required jobs, then hand off to the owner for manual merge.
   A PR-only request stops before merge.
