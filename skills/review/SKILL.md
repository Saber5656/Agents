---
name: review
description: >-
  Run one explicit, read-only code review through the local review harness and
  return evidence-backed findings to the main agent.
disable-model-invocation: true
user-invocable: true
category: Dev
status: active
updated: 2026-09-08
---
# Review

Use one read-only execution per review scope. For a bounded review, use
`python3 -m harness delegate --kind review` with the workspace, short brief,
acceptance criterion and any required `--evidence-file` inputs. For a named
role or explicit model settings use `python -m harness.runner review` with
`--role tech-reviewer` or the requested role, such as `tech-security`.
Both routes use the same runner. Select one route and reuse the result for
unchanged evidence, including incomplete responses.

The lead selects the scope and checks findings independently of the author.
Use the configured Claude-first route with quota-only fallback, or record the
reason for direct Codex selection. Preserve explicit provider limits. Avoid
extra reviewers, workspace edits, mutation commands and external posts during
the review.

The worker may read the selected workspace through the provider's read-only
surface. Its terminal output must be one JSON object:

```json
{
  "verdict": "approve|request_changes|incomplete",
  "findings": [
    {
      "severity": "high|medium|low",
      "file": "path:line",
      "issue": "impact and rationale",
      "evidence": ["observed diff or command result"]
    }
  ],
  "limitations": []
}
```

An approval requires an empty findings list. A finding requires severity,
one `path:line` with a single positive line number, issue, and non-empty evidence. Empty, malformed, question-only, or
provider-success text is `incomplete`. The main agent decides whether a
finding is adopted, rejected, or separated and performs any repair.

The source copies under `.agents/skills` or another installed surface may be
older or locally customized. Reconcile and preserve those copies before
installation; source changes alone do not claim installed behavior.
