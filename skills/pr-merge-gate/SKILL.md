---
name: pr-merge-gate
description: Verify an authorized GitHub PR against current reviews, refs and checks, then merge to its observed destination.
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---

# pr-merge-gate

A read-only review never authorizes a merge. For an Agents promotion verify
the exact same-repository `main` → `release` pair, reusing only an open PR.
Require `release-source`, `tests` and `dashboard` from GitHub Actions on the
current head and a merge commit. Do not squash, rebase or delete either ref.

Read the exact head and base SHAs, native rules and protection, current checks,
review decisions and unresolved threads. Incomplete discovery or UNKNOWN
mergeability calls for another observation. Repair accepted findings on the
source branch and validate the changed diff. Re-read after any ref change.

For Saber5656 public non-fork repositories, stop at handoff for release.
Give the owner both SHAs to recheck before manually merging. Never merge,
enqueue or enable auto-merge for these promotions.

For other authorized merges follow the applicable project policy.
Use `python3 -m harness.delivery merge --repo owner/repo --pr N --branch BASE_BRANCH --merge-method merge --head HEAD_SHA --base BASE_SHA`
from the Agents checkout. Use the observed target and allowed strategy.
Do not bypass protection or claim atomic base/merge-queue guarantees.
On a lost response, inspect the same PR instead of issuing blind duplicate mutations.

Read back MERGED and merge SHA. For promotion, verify the resulting release
tree against the promoted head. Keep main at its own history. For a PR targeting
main, fast-forward the clean canonical checkout to verified remote main.
Preserve dirty/divergent/detached state with an exact blocker.
