---
name: wrangler
description: Develop, configure, troubleshoot or deploy Cloudflare Workers and their bindings with the Wrangler CLI. Use for Wrangler commands, migrations, environment selection and deployment checks.
---

# Wrangler

## Identify the actual target

- Read the project's package scripts, lockfile, Worker configuration and
  workspace root. Use the pinned local binary and the project package manager.
  Check `wrangler --version` and `wrangler <command> --help`. Do not install
  or upgrade a CLI to answer a question.
- Match the account, Worker, environment, route and resource to the request.
  A login or API token alone does not identify the intended target. Keep
  credentials and secret values out of commands, commits and reports.
- Consult the installed `node_modules/wrangler/config-schema.json` and
  [command reference](https://developers.cloudflare.com/workers/wrangler/commands/)
  for the exact version and subcommand. Preserve the existing config format.

## Develop and verify

1. Trace each binding from its declaration through the environment-specific
   configuration to the consuming code. Verify environment overrides, names
   and resource IDs against the [configuration reference](https://developers.cloudflare.com/workers/wrangler/configuration/).
   Keep compatibility dates and flags stable unless their effects are tested.
2. For local work, inspect remote bindings first. A local Worker can use a
   real remote resource. Prefer isolated fixtures and inspect [local development](https://developers.cloudflare.com/workers/development-testing/)
   before exercising a write. In particular distinguish local and remote D1
   migrations, KV/R2 data, queue consumers and Durable Object migrations.
3. Regenerate bindings with `wrangler types` when appropriate, check the diff,
   and run the project's type checks and behavior tests. Exercise the public
   request path and a failure such as a missing binding or rejected input.
4. For a requested deploy, verify the selected environment and bundle with the
   [`wrangler deploy --dry-run`](https://developers.cloudflare.com/workers/wrangler/commands/workers/) option in the project CLI. Confirm the previous version
   and the rollback path. A code rollback does not restore migrated data.
   Apply only authorized changes. Read back the version, traffic allocation
   and public behavior at the intended URL. Keep preview and production
   results separate.

## Diagnose a failure

Check project root, CLI version and effective environment before changing
configuration. Distinguish build errors from account permissions, missing
bindings, route conflicts and runtime exceptions. Compare logs with one
reproducible request, redacting private fields. Never create a replacement
resource just because the current account cannot see it.
