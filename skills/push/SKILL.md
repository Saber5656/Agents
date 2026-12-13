---
name: push
description: Publish reviewed commits to the authorized Git ref. Use the repository policy to distinguish a direct main update from a named remote branch.
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---

# push

For public non-fork repositories owned by Saber5656 follow `$AGENTS_ROOT/policies/repository-delivery.md`.
The coordinator pushes the exact reviewed local task SHA to `refs/heads/main`
after local static checks and inspecting outgoing history. Verify origin's
fetch and push URLs, any rewrites, the current remote base and fast-forward
ancestry. If main advanced, reconcile in the task worktree and recheck. No
remote task branch, PR or push CI. Read back the remote SHA and fast-forward
the canonical checkout. See `$AGENTS_ROOT/docs/git-delivery.md` for commands.

Elsewhere follow the project's rules. For a named remote task branch verify
ownership and the expected old SHA with `git ls-remote --heads` before sending
anything. An upstream setting or possible fast-forward does not establish
ownership. Preserve a colliding branch and choose a distinct name. Screen
all outgoing commits and metadata for secrets and private paths.

Never rewrite history, skip hooks, publish unrelated refs or retry an uncertain push
without an authoritative readback. A push alone grants no PR or merge authority.
