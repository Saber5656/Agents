---
name: ai-video-stack
description: >-
  Choose, verify or connect AI video generation tools, models and MCP servers for a film, music video, product, science animation or social short. Use for a video generation map (動画生成マップ), tool comparisons, reference-quality feasibility, budget estimates and workflows combining generated footage, original music, 3D, frame-accurate editing and delivery. Skip standalone analysis, file conversion, posting and existing JSON/PNG short-animation-harness renders.
user-invocable: true
allowed-tools: Read, Grep, Bash, WebSearch, WebFetch
category: Utility
created: 2026-12-12
status: active
purpose: Choose the smallest practical production workflow and test its hardest shot before scaling up.
---

# AI video production map

Answer the feasibility question first. State which requested effect can be achieved here, which needs a model, footage or an artist, and what has actually been tested. Set the scope from the request. A comparison ends with a recommendation, a connection request includes setup and a read-only check, and authorized production continues through delivery.

## 1. Define what the viewer should see and hear

- Extract subject, action, duration, format, intended audience, originality, available assets, limits on sharing, budget and delivery environment. Honor the requested crop. For a screen filmed in a room, inspect the inner picture across multiple timestamps. Track changing bounds and exclude the device, surrounding room and UI unless requested. Distinguish the recording's resolution from the picture inside it.
- For video references, sample motion around cuts, listen to audio when possible and timestamp the evidence. Say which streams were accessible. A still cannot establish cadence, music or movement. Use the reference to identify qualities such as weight transfer and timing. Design a new scene, cast, choreography and score for an original piece.
- Identify the hardest observable moment. Set a pass condition for motion, identity, lighting, composition and sound. Record assumptions instead of blocking on minor details.

## 2. Choose the minimum tools

Use [the production map](references/map.md) for the layers, genre routes and special cases. Select one primary route and a fallback only where a real risk exists. Reuse the user's connected services and working local stack. State one reason for each new dependency.

- Photoreal acting and contact need suitable footage, a tested video model or rigged characters with animation and rendering resources. Do not promise this quality from a still, a moving crop or generic procedural effects.
- Use deterministic rendering for exact geometry and timing. Use high-quality generated shots where the subject's performance matters, then place cuts, text, effects and sound on an explicit timeline.
- Route prepared image, subtitle and episode JSON renders to the existing `short-video` workflow when available. For simple transcodes or analysis alone, use the appropriate local media or inspection tool and stop there.

## 3. Verify before committing resources

Read [connections and cost](references/connections.md) before choosing a live provider, installing anything, quoting a price or submitting a job. Treat catalog names, model versions and durations as leads. Keep discovery, installation, authentication, model access, tested generation and artistic acceptance separate.

Report the least expensive test that can answer the question, including billable duration and any retry ceiling. A local or synthetic rehearsal can validate timing while access is pending. Label that rehearsal accurately. Never send private media or spend credits beyond the user's authorization.

## 4. Test one difficult shot, then edit

1. Use the shortest supported interval that contains anticipation, movement, contact and recovery, often 4–6 seconds. Start with original inputs. Keep character, wardrobe, location, lens, lighting, movement direction and end pose in a shot log. Store job identifiers and settings privately for reproducibility.
2. Inspect at normal speed and around contact frame by frame. Check anatomy, gaze, inertia, occlusion, continuity and a visible reaction. If motion fails, simplify the beat or split on action. Change one variable per retry, track the actual cost and stop at the approved ceiling.
3. Mark music cues from the waveform and listening. Align contact with the audible attack, allow space before the strongest drop, and check bass on headphones and small speakers. Use the [shot and delivery checks](references/production.md) for frame math, mix and export.
4. Expand after the test passes. Carry the chosen format, frame rate, duration, audio and hardest-shot criteria into export. Check the final file against them. Watch the full cut at normal speed with sound, including the first and last beats. Revisit transitions, character continuity and sync across shot boundaries. Record the export identity and any unverified portion. Keep originals and edit decisions separate from exports.

## 5. Report the decision or result

Lead with the achievable quality and the remaining gap. Give the chosen tools by role, verified connection state, cost range or unknowns, and the smallest next action. For a production request, include the playable file, observed checks and unresolved defects. Clearly distinguish a plan, a test clip and a finished film.
