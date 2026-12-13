# Rules for projects that require PRs to main

Use this reference only when that branch policy was selected.
Run commands from the skill directory. For credential selection and exact
authority see [GitHub automation](gh-automation.md).

### Default Branch Ruleset Script

Ruleset の baseline payload を作る場合は `scripts/apply-default-branch-ruleset.py` を使う。

Dry-run (use the intended executor with the user-managed credential already configured):

```bash
python3 scripts/apply-default-branch-ruleset.py --repo OWNER/REPO \
  --payload-out /PRIVATE/DIR/ruleset.json \
  --context-out /PRIVATE/DIR/context.private.json
```

Apply:

```bash
python3 scripts/apply-default-branch-ruleset.py \
  --repo OWNER/REPO \
  --mode apply \
  --yes \
  --payload-in /PRIVATE/DIR/ruleset.json \
  --context-in /PRIVATE/DIR/context.private.json
```

Apply には selected repository の short-lived fine-grained PAT と `Administration: write` を要求する。
保存済み `gh` credential での apply は、ユーザーがそのリスクを明示的に受け入れた場合だけ `--allow-stored-gh-auth` で許可する。
このスクリプトは token 値を表示しない。apply では dry-run で確認した payload を `--payload-in` で渡す。
既存 ruleset を置換する場合は、dry-runとapplyの両方に `--replace-existing` を指定し、その置換方針をreviewする。

Baseline payload:

- `target`: `branch`
- `enforcement`: `active`
- `conditions.ref_name.include`: `["~DEFAULT_BRANCH"]`
- `bypass_actors`: `[]`
- rules: `deletion`, `non_fast_forward`, `required_linear_history`, `pull_request`
- pull request parameters:
  - `allowed_merge_methods`: `["squash", "rebase"]`
  - `required_approving_review_count`: `0`
  - `required_review_thread_resolution`: `true`
  - `dismiss_stale_reviews_on_push`: `true`
  - `require_code_owner_review`: `false`
  - `require_last_push_approval`: `false`

Merge Queue is not part of the initial solo-maintainer baseline payload until
required checks are stable and workflows report on `merge_group`. Add it as a
second hardening pass after CI has passed at least once and queue behavior has
been verified.

### Merge Queue Eligibility and Workflow Evidence

Do not infer merge-queue availability from a successful `gh auth status`, an
Administration permission, or readable rulesets. GitHub currently documents
merge queues for public repositories owned by an organization and for private
organization repositories on GitHub Enterprise Cloud. Personal-account
repositories, private repositories without confirmed
Enterprise Cloud entitlement, and missing plan evidence are respectively
unsupported or unknown; unknown evidence must stop activation.

Internal repository eligibility is `unknown` in this adapter: the cited GitHub
documentation specifies public/private eligibility without establishing an internal
case. Keep activation disabled until direct product evidence resolves it; do not
turn missing evidence into a claim of unsupported product behavior.

Use `scripts/merge_queue_eligibility.py` with a read-only JSON fixture or
adapter result to keep product eligibility separate from workflow readiness:

```bash
python3 scripts/merge_queue_eligibility.py --input /PRIVATE/DIR/merge-queue-observation.json
```

The repository observation uses `owner_type`, `visibility`, and, for private
repositories, an explicit boolean `enterprise_cloud`. The workflow observation
uses exact required check identities and each check's observed `on` events.
Every required check must report on `merge_group`; a `pull_request` success
does not prove queue readiness. The command emits JSON and never changes GitHub
settings. Activation remains a separate, explicitly reviewed mutation after
the eligibility and workflow results are both ready.

The product rule is documented in GitHub's [merge queue guide](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue),
and the ruleset relationship is covered by GitHub's [rulesets documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets).

### Preserving Existing Rulesets

For an existing ruleset, `scripts/apply-default-branch-ruleset.py` first reads
the repository-owned object and creates the reviewed update from that
preimage. `merge_existing_ruleset` preserves existing enforcement, bypass
actors, conditions, unknown rule types, unknown rule parameters, and existing
status-check identities; it adds requested managed checks without discarding
their integration metadata. Server-owned `source`, `source_type`, and
`inherited` metadata is used for drift detection. Inherited/organization-owned or
other-repository rulesets are rejected before planning or mutation; repository
read access does not authorize writing their upstream owner. Metadata is never sent in the
repository write body.

The reviewed context stores a hash of the complete observed preimage (apart
from server timestamps). A change to an unrelated rule or setting causes the
apply to stop before any mutation. This is a scoped patch, not an atomic
multi-repository transaction: callers coordinating multiple repositories must
record each result independently and stop the remaining batch after a failure.
There is no automatic retry after a transport failure or an incomplete
mutation response. The helper performs a fresh read-back and reports
`applied` only when the persisted ruleset matches the reviewed payload;
otherwise it reports `ambiguous_mutation` and requires a new observation before
any retry. A saved preimage can be used to prepare a separate rollback review,
which is also rejected if the target has drifted since that review.

The ruleset API's current write/read fields and inherited behavior should be
checked against GitHub's [REST ruleset endpoints](https://docs.github.com/en/rest/repos/rules),
rather than treating a successful HTTP response as proof that all intended
fields persisted.
