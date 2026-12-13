# From a test shot to a master

For new work follow [the three reviews](continuity.md) before expanding. Keep one timeline across every generation and revision.

## Shot card

Record a beat ID, panel IDs, source rights, output frame range, source in/out, speed, duration, start and end poses, screen direction, camera, lens, light, action, reaction, sound cue, take, model or renderer settings, cost and acceptance decision. Preserve identity references across shots. Use an edit-friendly tail on both sides of the chosen moment.

**Example** — In a flooded observatory, an original courier pivots as a mechanical pursuer charges. Its feet slide across the wet floor. A low musical hit coincides with its collapse, then the room falls quiet. One continuous camera move should reveal the face, the slide and the reflection. Reject a take if the foot floats, the face changes or the pursuer falls before the turn.

## Timing

- For constant frame rate use zero-based frame = nearest integer to (cue seconds × frames per second). Use the actual rational rate, e.g. 30000/1001. At 24 fps, 2.5 s is frame 60 and 6.0 s is frame 144. For variable-rate sources inspect presentation timestamps before converting to the delivery rate.
- For a fixed tempo, beat interval in seconds = 60 / BPM. For changing tempo mark onsets by ear and waveform. Keep the audio at sample accuracy, then align the visible peak to the nearest frame. Record any deliberate offset. Check the encoded result within one frame unless a different tolerance was requested.
- Separate score, dialogue, ambience, transient and sub-bass. Shape competing layers around the phrase. Check for abrupt gain resets, clipped tails and unplanned silence across the full mix. Check mono compatibility, clipping, dialogue and audibility on a small speaker. Select loudness targets for the actual destination.

## Delivery

Inspect the actual output with the available media tools. Examples use a local master.

```sh
ffprobe -v error -show_entries 'format=duration:stream=index,codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,r_frame_rate,start_time,duration,sample_rate,channels,channel_layout' -of json master.mp4
ffmpeg -nostdin -v error -xerror -i master.mp4 -map 0:v:0 -map '0:a:0?' -f null -
ffmpeg -nostdin -hide_banner -i master.mp4 -vn -af ebur128=peak=true -f null -
```

Run the loudness pass only for audio-bearing projects. Confirm expected streams, dimensions, duration, cadence, channel layout and A/V offsets. Watch the cut at speed and inspect frames around action, first and last frames, crop, artifacts, legibility, fades and remaining UI. Listen for the intended onset and tails. A clean decode alone cannot establish artistic quality. Supply a playable master and any requested editable assets with their provenance.
