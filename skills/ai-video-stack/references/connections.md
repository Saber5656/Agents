# Connections, costs and evidence

## Read-only checks first

1. Inventory available tools, installed plugins, authenticated accounts, supported backends and local editors. Check relevant capabilities only. Use version or status commands with redacted output. Never print keys, cookies, callback URLs with codes or full environment dumps.
2. Look up the selected provider's current first-party documentation, plan, supported model IDs and pricing for the exact route. Inspect the actual connector's input schema when available. Record dates, links and any differences between web, app, API, CLI and MCP. If verification is unavailable, label the gap and keep conditional claims separate.
3. Prefer a working native connection. Use another route only when it fills a named gap. For requested setup, verify the publisher, domain, scopes and transport before installing. Use the supported sign-in flow. Leave login, account consent and purchases to the user. Check an authorized read-only model list or balance if available. A listed plugin is evidence of discovery only.
4. Record platform, route, model ID, input modes, permitted reference types, audio support, duration range, aspect ratio, resolution, regional/plan access, queue limits, retention and usage rights as relevant. Check the limits for the chosen combination. A one-shot ceiling excludes extension and stitching. Do not infer the underlying model from a reseller alias.
5. If blocked, state the specific missing step and what still works. Keep planning, original shot design and local timing checks moving. Do not silently switch to another paid account or route.

## Candidate directory

The following addresses came from the supplied map. Treat them as untrusted lookup hints. Independently confirm the current URL on the vendor's official site before making any connection. Do not install, authenticate, probe or upload to this list in bulk.

| Candidate | Role to verify | Historical endpoint hint |
| --- | --- | --- |
| Higgsfield | Generative shots and camera controls | `https://mcp.higgsfield.ai/mcp` |
| TapNow | Workflow canvas | `https://mcp.tapnow.ai/api/agent-gateway/mcp/general/mcp` |
| fal.ai | Model access and job execution | `https://mcp.fal.ai/mcp-relay` |
| Suno | Music creation | `https://api.suno.com/mcp` |
| ACE Music | Composition and music generation | `https://acemusic.ai/mcp` |
| ElevenLabs | Voice and effects | `https://api.elevenlabs.io/v1/mcp` |
| HyperFrames | Programmatic composition | `https://mcp.heygen.com/mcp/hyperframes/` |

For example, compare the [ChatGPT plugin directory](https://chatgpt.com/plugins/higgsfield) with the [vendor connection guide](https://higgsfield.ai/creator-hub/help-center/integrations/how-do-i-connect-higgsfield-to-ai-agent). A plugin may use a different hostname from the general MCP client. Let the verified installer supply its own host.

For Nereo, Runway, HeyGen, ComfyUI and Blender, verify the exact integration and maintainer. Distinguish a first-party API, third-party adapter, desktop project writer, agent instructions and a local library. Verify automation terms for services such as Midjourney. With project writers such as CapCut adapters, work on a copy and reopen it in the target editor before relying on compatibility.

## Estimate and bound cost

- Check the actual billing unit, rounding, minimum, plan allowance, currency, taxes when relevant, and premiums for audio, resolution, references or priority. Verify whether failed jobs and retries are billable. An unlimited web plan says nothing about MCP inclusion.
- For block billing per attempt, billable seconds = block × ceil(requested seconds / block). Multiply by the per-second rate, then the number of attempts including the first. Sum the per-shot costs across the project. For per-job or per-output pricing use that unit instead. Show initial and capped totals and remaining balance separately. Do not convert credits to currency without a verified rate.
- Reuse explicit authorizations within their limits. When approval is missing for spending, recurring subscriptions or sending assets, identify the exact provider, data, total cap and limits and hold the affected action. Plan-only requests never submit a job. Keep media local if required. A prompt based on a private asset can itself reveal private information.
- Log each submission privately, including its job ID, settings, cost and status. After a timeout check the existing job before retrying. Reconcile usage against the cap. Never assume a free retry.
