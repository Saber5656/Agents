---
name: git-workspace-prep
description: Create or resume an isolated Git worktree for an assigned task while preserving existing work and verifying the immutable base.
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---

# git-workspace-prep

## Prepare or resume

Inspect repository identity, origin fetch/push URLs, branch, worktrees, current changes and the latest remote base. Choose a task branch/worktree using the assignment; routine naming does not require a user decision. Pin the full immutable base SHA in the task record.

For a new task, use `harness.delivery.prepare_worktree` or equivalent `git worktree add -b` at the selected SHA. Verify actual cwd, branch and HEAD before starting the writer. For a resume, reuse the matching task/path/branch, verify ancestry and ownership of changes since base, and retain issue-owned commits and dirty work. Do not require a resumed HEAD to equal the original base. A pre-existing branch without the matching worktree is `reconciliation_required`; a detached/unrelated path is `workspace_conflict`; an unavailable base is `base_unavailable`; and remote fetch/readback failure is `remote_incomplete`. These states preserve the checkout and do not trigger reset, stash, clean, or delete.

Only one active writer may own a worktree/ref/resource. A separate worktree does not prove semantic independence. Existing conflicting ownership, an unknown external writer or missing base is an explicit queued reconciliation state. Do not reset, stash, delete or repurpose another checkout. For explicitly requested visible App tasks use `codex-worktree-thread`. Never prepare the same worktree twice through two interfaces.

In the two-branch workflow start at fetched `origin/main` and keep the task
branch local. The coordinator uses `push` after review. A worktree does not
grant publication rights. See `$AGENTS_ROOT/policies/repository-delivery.md`.
