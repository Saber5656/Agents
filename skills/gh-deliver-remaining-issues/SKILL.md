---
name: gh-deliver-remaining-issues
description: Implement the scoped GitHub backlog in isolated worktrees, verify each outcome and deliver via the repository’s branch policy.
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---

# gh-deliver-remaining-issues

1. Reconcile open Issues, PRs, earlier task records and the live checkout.
   Track dependencies and acceptance per Issue, even when grouping work.
   Reuse existing work and avoid duplicate assignments.
2. Use `git-workspace-prep` per independently deliverable unit. Check shared
   APIs, resources and writers before overlapping work. Route bounded work
   and a separate review via `$SKILLS_ROOT/CURRENT-WORKFLOW.md`.
3. After targeted validation, repair and review, commit each reversible intent.
   Use `push` for direct main delivery where authorized. Only a requested
   promotion uses `pr` and `pr-merge-gate` in the two-branch workflow.
   Respect projects requiring task PRs and narrower delivery requests.
4. Compare each Issue and parent outcome to the actual commit, checks and any
   required installed product behavior. Keep pending evidence visible. Save
   unrelated discoveries locally for the separate issue batch.

For work spanning App shutdown, use the installed background service when
authorized. Reconcile unknown processes and remote writes before retrying.
Do not claim persistence, integration or closure from a worker summary.
