---
name: orchestrator-start
description: Handle an explicit request to start the current Agents execution service; never reactivate a retired harness from ordinary work or a skill-name invocation alone.
user-invocable: true
category: Dev
status: active
updated: 2026-12-13
---

# orchestrator-start

## Explicit service start

Read the requested outcome and current service installation/state. Start the current Agents service only if installation/start is explicitly requested or already included in the session scope. Use the documented current service CLI after its configuration, roots and subscription-only provider path are verified. Reuse an existing matching service/task instead of starting duplicate workers. Record actual service/process identity and recovery evidence.

See `$AGENTS_ROOT/docs/background-service.md` for service commands and recovery. A status check alone never starts an agent or changes login settings.
