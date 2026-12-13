# Git delivery

See [repository policy](../policies/repository-delivery.md) for authority and
the two branch roles. The commands below assume the Agents task checkout, a
single verified origin and a reviewed task head. Never bypass hooks or rules.

## Task worktree to main

`prepare_worktree(repo, path, branch, full_base_oid)` reuses a checkout only
when the path and branch match and HEAD descends from that base. Resource
exclusion belongs to the writer or task service. For mixed staging see
[commit](../skills/commit/SKILL.md) for preserving the original index.

Capture `base` at worktree creation. Reconcile an advanced remote first.
Run each step only after its predecessor succeeds.

```sh
head=$(git rev-parse HEAD)
python3 -m harness.delivery check-main --repo . --base "$base" --head "$head"
actionlint
test "$(git ls-remote origin refs/heads/main | cut -f1)" = "$base"
git --no-replace-objects merge-base --is-ancestor "$base" "$head"
git -c remote.origin.mirror=false push --force-with-lease="refs/heads/main:$base" \
  --no-follow-tags --recurse-submodules=no origin "${head}:refs/heads/main"
test "$(git ls-remote origin refs/heads/main | cut -f1)" = "$head"
python3 -m harness.delivery sync --repo "$AGENTS_ROOT" --remote "$verified_url" --merge-sha "$head"
```

`check-main` checks ancestry, whitespace, changed Python syntax and JSON,
and screens outgoing messages and additions across the full history. Inspect
public content and binary assets separately. The explicit lease pins the old
SHA even if main is rewound or deleted while connecting. Use it only with
the immutable IDs and the successful ancestry check above. Never rewrite history.
`sync` checks the destination and attached branch and fast-forwards only a clean
checkout containing the expected history. Preserve dirty or divergent state.
If the remote moved after the push, establish containment before retrying.

## Main to release

Before creating or editing even a draft, screen the proposed title and body
with `python3 -m harness.delivery check-public FILE --english` for each.
If the user explicitly selected another language for the PR, omit `--english`
and set `english=False` in `GitHub.create_or_reuse_pr`.

Create a draft PR from the same repository's main. Read back the PR, review
threads, protection, check runs and both OIDs. Mark it ready after review.
Use the current PR number and observed full commit IDs. An optional reviewer
may skip a non-default target. During Agents promotion, only a completed skip
with a distinct, optional check name is exempt. Both the PR and the latest
check run on this head must confirm the skip. Every required job must succeed.
Failed, pending or ambiguous observations still block the merge.

Hand the PR and both SHAs to the owner. Immediately before manually merging,
the owner must compare both live SHAs with the handoff. If either has changed,
stop for a fresh review and checks. Never use an agent,
auto-merge or a merge queue to promote. After the owner merges, verify
the two parents against the reviewed release and main revisions and compare
the release tree with main at the reviewed SHA. Keep both branches.

## Repository settings

The versioned [main](../.github/rulesets/main.json) and
[release](../.github/rulesets/release.json) rulesets describe the live target.
Changing files alone does not apply settings. With repository administration
write access compare effective rules, existing rule IDs and classic protection
before creating or updating only the matching rules. Verify again after writing.

Both block deletion and force pushes. The separate [owner rule](../.github/rulesets/release-owner.json)
restricts updates to the owner's GitHub identity via PR. Keep this exception
isolated from required checks, review and history protection. Release requires a merge PR, resolved
discussions and all three jobs from the GitHub Actions app. No extra approver
is required. Leave strict up-to-date checks off so the previous release merge
need not enter main. [Validation](../.github/workflows/validate.yml) listens
only for PRs targeting release. Its first job rejects any other source before
checking out code. A PR can modify its own workflow. Required job names and
app IDs alone cannot authenticate its source branch. Verify the source repository, branch and head independently before handoff.
Changing main during an open promotion updates that PR and
reruns its checks. Batch work before opening the PR to reduce CI runs.
