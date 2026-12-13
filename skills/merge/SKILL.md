---
name: merge
description: Merge or reconcile branches in the requested local checkout while preserving intent; use pr-merge-gate for GitHub PR merging.
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---

# merge

## Local merge

For a release promotion use `pr` and `pr-merge-gate`. For Saber5656 public non-fork repositories only the owner merges into release manually. Never merge or enqueue those promotions yourself.

Identify whether the request means a local branch merge or a GitHub PR merge. Route an explicit PR URL/number to `pr-merge-gate`; do not consume it as a request to update every local repository.

For local work, inspect target branch, selected source commit, index, dirty files and existing commits before mutation. Preserve unrelated changes. Commit only when requested/already authorized, with `commit` validation and review; do not sweep dirty state into a checkpoint merely to make merge convenient.

The managed-repository helper accepts `--repo-name NAME` to limit an operation
to an explicitly named repository. A request naming one repository must not fetch,
commit, stash, or merge any other configured repository. A GitHub PR URL or PR
number is routed to `pr-merge-gate`; it is never treated as a local repository
merge request.

Prefer a fast-forward when applicable. A requested history-preserving merge may create a merge commit. Resolve ordinary conflicts by preserving both intended behaviors and verifying the affected code. Ask only when a real specification choice cannot be established. Never reset, clean, force push, bypass hooks or silently change repositories. This local operation alone does not publish. Record source/result SHA, conflict decisions and checks.
