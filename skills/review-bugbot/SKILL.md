---
name: review-bugbot
description: >-
  Run a bug-focused read-only review through the local harness without a
  separate bot or agent.
disable-model-invocation: true
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---
# Bug-focused review

Give a bounded bug investigation to `python3 -m harness delegate --kind review`
with the failing scenario and evidence. Use `python -m harness.runner review`
with `--role tech-reviewer` to load the named role. On a Codex-only host
add `--provider codex --codex-model gpt-6.2-sol` to the role command.
Choose one route, reuse unchanged evidence and avoid external bots.

Keep this review read-only. Do not edit, run mutations, publish findings or
start another agent. Return the current review JSON schema with `verdict`, `findings`, and `limitations`.
Each finding must include `severity`, `file`, `issue`, and non-empty `evidence`.
The main agent owns disposition and repair.

If the provider returns a question, malformed JSON, missing evidence, or an
unverified success string, report `incomplete` and retain the raw bounded
record. Do not treat an installed-only legacy skill or bot name as proof that
the provider exists.
