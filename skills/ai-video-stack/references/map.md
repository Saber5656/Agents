# Production map

This is a routing guide derived from a December 2026 planning inventory. Entries are candidates for investigation. Inclusion makes no claim about current versions, availability, ownership, API status or pricing.

## Start with the creative constraint

| Use case | Minimal route | Most useful first check |
| --- | --- | --- |
| Cinematic action | Original key image if needed, one video provider, original score and effects, frame-based edit in Resolve or FFmpeg | Can the same performer turn, make contact and recover with believable weight? |
| Music video | Original track or stems, beat sheet, one visual route, timeline editor | Play through the loudest transition and check the moment the visual lands |
| VTuber or recurring animated cast | Live2D or a rigged 3D character, voice and facial tracking, compositing | Silhouette, expressions, lip sync and stable clothing over several angles |
| Science, space or engineering | Existing simulation or Three.js/Blender scene, accurate labels, deterministic render, mux | Compare paths and labels with the underlying data at sampled frames |
| Product or service film | Approved product assets, controlled 3D or live footage, composited copy and sound | Inspect product geometry, brand, claims and every glyph at delivery size |
| Social short | Existing footage or image assets, timeline renderer, optional captions, FFmpeg | First second, crop, safe areas, readability and final audio on a phone |

## Choose by function

| Layer | Job | Candidates |
| --- | --- | --- |
| L0 | Plan, coordinate, inspect and automate through native tools, CLI, API or MCP | ChatGPT, Codex, Claude, Gemini |
| L1 | Access models and manage assets or node graphs | Higgsfield, Nereo, TapNow, Runway, fal.ai, Freepik, Krea, ComfyUI, OpenArt, Pollo AI, LTX Studio, Adobe Firefly, Replicate |
| L2 image | Character sheets, composition, backgrounds and start or end frames | GPT Image, FLUX, Midjourney, Nano Banana, Seedream, Ideogram, Recraft, Kling Image, Grok Imagine |
| L2 video | Animate an original performance or a scene from text, images or approved video | Seedance, Kling, Veo, Wan, HappyWan, Hailuo, MiniMax, Grok Imagine, Gemini Omni, MAGI, PixVerse, Vidu, Runway, Luma Dream Machine, Midjourney Video, HunyuanVideo, LTX-Video |
| L2 audio | Compose, synthesize, record, separate and transcribe | See the audio choices below |
| L2 3D | Model, rig, animate, simulate and render | Blender, Three.js, Unreal Engine, Unity, Meshy, Tripo |
| L3 | Compose layers and synchronize the timeline | Remotion, HyperFrames, Motion Canvas, After Effects, TouchDesigner, GSAP, p5.js, Houdini, Cinema 4D, Manim |
| L4 | Assemble, grade, master, inspect and encode | DaVinci Resolve, Premiere Pro, Final Cut Pro, CapCut, Descript, Auto-Editor, FFmpeg, Topaz Video AI |

One product can cover multiple layers. A platform's model catalog does not establish access through its connector. A model with the same marketing name can have different settings by route.

## Historical version and duration leads

The submitted inventory attributed these single-generation ceilings to a Nereo catalog snapshot. These are **unverified historical claims**. Do not quote them as current limits or calculate a budget from them. Confirm the exact provider, model ID, mode, region and supported parameters first.

| Reported maximum | Names as supplied |
| --- | --- |
| 45 s | HappyWan |
| 30 s | Seedance 2.5, Kling 4.0, Wan 3.0, MAGI-2, Grok Imagine 1.5 |
| 15 s | MiniMax H3, Gemini Omni |
| 8 s | Veo 3.1 |

Other search terms from the inventory include Nano Banana 3, Nano Banana Pro, Seedream, Recraft and Kling Image. Check provider documentation before assuming any of these labels identify live products. Treat a newer version printed on an aggregator page as a claim until the route returns a matching identifier.

## Audio and specialist tasks

- **Composition** — check existing licensed stems or compose locally. Consider Suno, Udio, ACE Music, Lyria, Stable Audio or MusicGen for new material. Verify ACE Music v1, its Preview or Flash variants and ACE-Step independently. Inspect weights, license, memory and compatible backend before recommending local execution.
- **Voice and effects** — consider recorded foley, synthesis, ElevenLabs or Seed Audio. Use Whisper for transcription and Demucs for source separation where appropriate. Mix and master in REAPER, Ableton Live, Audacity or an existing editor.
- **Character and space** — evaluate HeyGen, Synthesia or D-ID for presenters, MuseTalk, LatentSync or Sync Labs for lip sync, Move AI, DeepMotion or Rokoko for motion capture, Spine for 2D rigs and World Labs for spatial scenes. Obtain rights for voice and likeness use.
- **Finishing** — consider Real-ESRGAN or Topaz for detail, RIFE or FILM for interpolation, OpusClip, Vizard or Captions for repurposing, and TouchDesigner or Resolume for live sound-reactive work. Inspect faces, hard cuts and fast motion again after processing.

## Adopt tools in order of need

Start by checking FFmpeg and the existing editing environment. Choose Remotion or HyperFrames when repeatable timeline construction helps. Add one video provider only for missing motion, one music route only for missing score, and other tools only for specific failures. A music-first piece may reverse this order.

Three.js draws a controllable 3D scene. Blender adds modeling, rigging and offline rendering. Remotion schedules frames and can host a scene if the installed versions support it. An existing command-line workflow may already solve the task. Confirm local accelerator support with a small real render before committing to a local model.
