---
name: ai-video-stack
description: >-
  Plan, make or improve original films, animations, music videos and shorts (動画を作って、動画制作の振り返り、絵コンテ、動きや曲のつながりを改善). Choose, verify or connect AI video tools, models and MCP servers. Use for a video generation map (動画生成マップ), tool comparisons, reference-quality feasibility, budget estimates and workflows combining generated footage, original music, 3D, frame-accurate editing and delivery. Skip standalone media inspection, file conversion, posting and existing JSON/PNG short-animation-harness renders.
user-invocable: true
allowed-tools: Read, Grep, Bash, WebSearch, WebFetch
category: Utility
created: 2026-12-12
status: active
purpose: Choose the smallest practical production workflow and test its hardest shot before scaling up.
---

# AI video production map

Answer the feasibility question first. State which requested effect can be achieved here, which needs a model, footage or an artist, and what has actually been tested. Set the scope from the request. A comparison ends with a recommendation, a connection request includes setup and a read-only check, and a retrospective ends with evidence and workflow changes in scope. Keep a planning request at the planning stage. For a new film, advance to the next agreed review.

## 1. Define what the viewer should see and hear

- Extract subject, action, duration, format, intended audience, originality, available assets, limits on sharing, budget and delivery environment. Honor the requested crop. For a screen filmed in a room, inspect the inner picture across multiple timestamps. Track changing bounds and exclude the device, surrounding room and UI unless requested. Distinguish the recording's resolution from the picture inside it.
- For video references, inspect only the intended picture inside any device or player, sample motion around cuts, listen when audio is in scope and accessible and timestamp the evidence. Say which streams were accessible. A still cannot establish cadence, music or movement. Use the reference to identify qualities such as weight transfer and timing. Design a new scene, cast, choreography and score for an original piece.
- Identify the hardest observable moment. Set a pass condition for motion, identity, lighting, composition and sound. Record assumptions instead of blocking on minor details.

## 2. Agree on the film before scaling production

For new creative work, read [continuity and reviews](references/continuity.md). Ask about missing choices that change the film, with a recommendation. At the first discussion, tell the user when they will direct the film. Name all three reviews in order, even when showing only the outline. **Show each deliverable and wait for explicit acceptance before starting the next dependent stage.** Silence or a change request grants no approval. Preserve partial approvals and resubmit the outstanding items. Honor an explicit change to this process and reuse approvals for unchanged material. A straight render, authorized scoped repair or tool inquiry needs no new design approvals. A repair preserves any pending decisions for dependent work. For silent films use silent timing throughout all three reviews and skip music and listening tasks. For sound without music, review the intended audio in place of a song.

1. Propose the complete timed story in roughly 2–3 second beats, with camera, movement through cuts, musical arc or silent timing and a plan to test the hardest transition. Wait before making boards or music.
2. Show numbered pose sheets together with a playable continuous full-length music draft and cue map, or the specified sound design or silent timing. Wait for both picture and timing or audio to be accepted before animating.
3. After review 2, test motion across the hardest cut. Include that test in the full timed animatic with the approved sound or silence. Wait for explicit acceptance of the animatic before producing the remaining finished shots and master.

In the initial proposal, state the beat length and, when given a recording, describe the picture within its screen. For repair requests, distinguish isolated frames from a broken path across a cut. State which neighbors to preserve and which motion to rebuild. For a fragmented score, check source mapping, gain automation, overlapping clip sound and tails even if the hits line up. Listen to the full score alone and then in the mix, or disclose listening limits.

Use the technical checks below within the applicable stage. Verify feasibility and permissions early. A successful technical test never grants creative approval.

### When animating approved illustrations

Preserve character identity first, then illustration quality, natural movement, cue sync, camera work and effects, in that order. Simplify a camera move or effect to protect the performance and approved timing.

- **Review 2.** Distinguish layout sketches from artwork approved for the screen. Keep each approved illustration as a key drawing. Map its ID and source to an output frame and cue. Preserve the face, eyes, hair, hands, proportions, clothing, linework and palette. Explain the difference and obtain explicit agreement before changing the look or medium, including replacing 2D drawings with a 3D character. Permission to finish grants no such change.
- **Review 3.** Use the intended final drawing and compositing process for the hardest passage, typically 3–5 seconds including the approach and recovery. Draw the intervening poses and verify the character performs the action before adding camera moves and effects. Include this passage in the full animatic. A timing preview alone cannot validate a different production method. Repair failures before expanding.
- **Delivery.** Check motion and cues at speed. Decode every mapped frame from the export and compare it side by side with its source for pose, framing, expression and hand structure. Inspect intermediate stills in every interval. Step frame by frame through turns, contact and the reappearance of hands or faces. Matching keys cannot excuse identity drift or broken anatomy between them. Withhold completion, repair and recheck the affected passage and its neighbors after export. Retain paired images and intermediate samples and disclose gaps.

## 3. Choose the minimum tools

Use [the production map](references/map.md) for the layers, genre routes and special cases. Select one primary route and a fallback only where a real risk exists. Reuse the user's connected services and working local stack. State one reason for each new dependency.

- Photoreal acting and contact need suitable footage, a tested video model or rigged characters with animation and rendering resources. Do not promise this quality from a still, a moving crop or generic procedural effects.
- Use deterministic rendering for exact geometry and timing. Use high-quality generated shots where the subject's performance matters, then place cuts, text, effects and sound on an explicit timeline.
- Route prepared image, subtitle and episode JSON renders to the existing `short-video` workflow when available. For simple transcodes or analysis alone, use the appropriate local media or inspection tool and stop there.

## 4. Verify before committing resources

Read [connections and cost](references/connections.md) before choosing a live provider, installing anything, quoting a price or submitting a job. Treat catalog names, model versions and durations as leads. Keep discovery, installation, authentication, model access, tested generation and artistic acceptance separate.

Report the least expensive test that can answer the question, including billable duration and any retry ceiling. A local or synthetic rehearsal can validate timing while access is pending. Label that rehearsal accurately. Never send private media or spend credits beyond the user's authorization.

## 5. Test one difficult transition, then edit

1. For a new film, prepare the motion test after review 2. Include the outgoing and incoming actions across the cut. Use the shortest supported interval that contains anticipation, movement, contact and recovery, often 4–6 seconds. Start with original inputs. Keep character, wardrobe, location, lens, lighting, movement direction and end pose in a shot log. Store job identifiers and settings privately for reproducibility.
2. Inspect at normal speed and around contact frame by frame. Check anatomy, gaze, inertia, occlusion, continuity and a visible reaction. If motion fails, simplify the beat or split on action. Change one variable per retry, track the actual cost and stop at the approved ceiling.
3. For projects with audio, mark the intended cues by listening and inspecting the waveform. Align any planned contact sound to the action. For a score, allow space before the strongest drop and check bass on headphones and small speakers. Report playback limits. Use the [shot and delivery checks](references/production.md) for frame math, mix and export.
4. For new creative work, expand once review 3 is accepted and the test passes. Only an explicit waiver can excuse a specific unavailable check. Report it as unverified and repair any observed failures. For an authorized scoped fix, recheck the affected edit in context. Carry the chosen format, frame rate, duration, audio and hardest-shot criteria into export. Check the final file against them. Watch the full cut at normal speed with the agreed audio or silence, including the first and last beats. Revisit transitions, character continuity and sync across shot boundaries. Record the export identity and any unverified portion. Keep originals and edit decisions separate from exports.

## 6. Report the decision or result

Lead with the achievable quality and the remaining gap. Give the chosen tools by role, verified connection state, cost range or unknowns, and the smallest next action. At a review, identify the version, pending decision and what will change. At delivery include the playable file, observed checks and unresolved defects. Clearly distinguish a plan, a test clip and a finished film.
