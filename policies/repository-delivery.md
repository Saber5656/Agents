# Delivery by task and release

This is the default for projects adopting the two-branch workflow. It authorizes
the coordinator to publish reviewed work to `Saber5656/Agents`. Elsewhere verify
the project's instructions, destination, authorization and enforced rules first.
A task assignment to a worker grants no remote writes.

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

Merge with a merge commit and verify the resulting `release` revision. Keep both
branches, never copy the release merge back to main. A promotion alone does not
deploy the product. See [commands and rules](../docs/git-delivery.md).
