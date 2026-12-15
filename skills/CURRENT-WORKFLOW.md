# Workflow

Use `$AGENTS_ROOT/COMMON-AGENTS.md` and the target project's instructions.
Load only the relevant guides below. Paths are relative to `AGENTS_ROOT`.

- In Codex start routine work while Devin plans. Act on feedback as it arrives. Guarded operations and final review remain synchronous. Independent technical review remains separate. See `docs/supervision.md`.
- For independent work run `python3 -m harness delegate --kind KIND --workspace DIR --prompt-file FILE --accept CRITERION` from the Agents checkout. Research and writing use Luna, implementation and separate read-only review use Sol. Preview with `--plan`. Batch related research only. Keep tiny or inseparable steps with the lead. Give workers the smallest useful inputs and verify their evidence. No recursive delegation without a user request. See `docs/harness-quality.md` for provider overrides, quota, usage and recovery.
- For Git delivery follow `policies/repository-delivery.md`. In the two-branch workflow a reviewed task goes directly to `main` after local static checks. Only promotion from `main` to `release` uses a PR and CI. Only the owner merges release PRs manually. Apply the public repository setup in that policy at creation. Check repository authority first.
- Before designing a new screen or redesign, apply `policies/product-design.md` and its official Product Design skill. Record options and the selection before implementing. For mobile development, testing or handoff read `policies/mobile-testing.md` and, for Expo or React Native, `policies/mobile-sdk-compatibility.md` before starting. Verify the device SDK, project and served manifest at start and handoff. Report physical-device results only after observing startup and interaction.
- For X search use the Hermes bridge with subscribed Grok OAuth. Keep the search tool's access distinct from the inference provider. A request received by Hermes stays with Hermes.
- For managed tasks and background work see `policies/work-tracking.md` and `docs/background-service.md`. Record separate discoveries locally for later issue creation. A timeout or quota delay does not abandon a task. Reconcile uncertain effects before retrying.
