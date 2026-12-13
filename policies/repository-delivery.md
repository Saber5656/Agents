# Delivery by task and release

Use this workflow for current and new public, non-fork repositories owned
by Saber5656. The coordinator may publish reviewed tasks to main. Keep
private repositories, forks and other owners under their own policies.
A worker has no remote write authority. Verify live permissions and rules.

## Set up each new public repository

Before the first push include [release verification](../docs/release-source.yml)
as `.github/workflows/release-source.yml`. Use the same source check or an
equivalent one if CI already exists. Run project CI on pull requests targeting
release. Keep scheduled security scans and intentional tag workflows separate.
Check hosting integrations before pushing. Never deploy from a task push.

After the initial main push, create release at the verified main SHA once.
Never reset an existing release. Apply the [main rules](../.github/rulesets/main.json)
and adapt the [release rules](../.github/rulesets/release.json) to require
`release-source` and the actual project jobs from GitHub Actions. Remove
Agents-specific job names where absent. Use `github-oss-repo-hardening`
to inspect inherited rules and reconcile settings. Disable auto-merge and
automatic branch deletion. Apply the separate [owner update rule](../.github/rulesets/release-owner.json)
after verifying the account ID. Only the owner's user ID may update release
through a PR. Never add this exception to CI or history protection. Inventory
write collaborators, apps and keys. Credentials acting as the owner cannot
be distinguished from the owner by these rules. Verify effective rules, refs and
workflow triggers before reporting setup complete. Do not publish a release.

## Finish a task

1. Start a local worktree and task branch at the fetched `origin/main` commit.
   Keep the implementation, targeted tests and pre-commit review together.
2. Before publishing, inspect every outgoing commit and diff for scope, private
   paths and secrets. Run local static checks on the exact candidate (for Agents,
   `python3 -m harness.delivery check-main --repo . --base "$base" --head "$head"`
   and the relevant linters). The push itself has no CI or full-suite gate.
3. Verify the fetch and push destinations and the current remote base. Push the
   reviewed task commit directly to `refs/heads/main`, fast-forward only. If main has
   advanced, reconcile in the task worktree and recheck the resulting change.
   No remote task branch or task PR is needed.
4. Read back remote main, fast-forward the canonical checkout while preserving
   local work and record the published SHA. Reconcile an uncertain result before
   retrying. This completes source delivery. Verify installation or deployment
   separately when it is part of the requested outcome.
5. The coordinator retires authorized task worktrees and branches only after
   verifying integration. Preserve active or dirty work and both long-lived refs.

## Promote a batch

Only a release request starts promotion. Create or reuse one open PR from this
repository's `main` to `release`. Check the exact revisions, current CI and
review findings. For Agents require `release-source`, `tests` and `dashboard`
from GitHub Actions. If main changes, evaluate the new diff and wait for its
checks. Resolve findings on main through the same task path.

Hand the PR URL, current revisions, checks and open findings to the owner.
Only the owner performs the manual merge commit on GitHub. Never merge,
enqueue or enable auto-merge for release, even if every check passes.
Ask the owner to compare both SHAs with the handoff immediately before merging.
Any change needs fresh review and checks. After the owner merges, verify both parents and the release tree. Keep
both branches and never copy the merge back into main. Check any deployment
separately. See [commands and rules](../docs/git-delivery.md).
