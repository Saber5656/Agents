---
name: review-security
description: >-
  Run a security-scoped read-only review through the local harness with the
  explicit tech-security role and evidence-backed results.
disable-model-invocation: true
user-invocable: true
category: Security
status: active
updated: 2026-12-13
---
# Security review

Use `python -m harness.runner review` with `--role tech-security` for this
security preset. A bounded `python3 -m harness delegate --kind review` can
inspect a stated security question using the supplied brief. The named role
file is loaded only by the role-based command. On a Codex-only host add
`--provider codex --codex-model gpt-6.2-sol` to that command. Reuse a
matching review. Do not start an extra bot or a retired workflow.

The provider receives a read-only surface. Do not edit files, execute mutation
commands, change credentials/configuration, publish findings, or start extra
agents. Return the shared JSON result with `verdict`, `findings`, and
`limitations`; every finding has `severity`, `file`, `issue`, and non-empty
`evidence`. Missing, malformed, question-only, or provider-success-only output
is `incomplete`, never approval.

The main agent owns finding disposition and any repair. Installed copies are
consuming surfaces with their own provenance; a canonical source edit remains
deployment-pending until preserving installation and effective read-back are
performed.
