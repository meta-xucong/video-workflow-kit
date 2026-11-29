# Preserve the approved look and pace when automating product reviews

A correct timestamp is not the same as a readable edit. The paced lane adds independent checks without changing legacy projects or silently applying a different subtitle preset.

- Keep one recognizable opening subject through the entire opening scene (at least 2.7 seconds). A fast first-frame flash does not count as a hold. Keep body scenes at least two seconds in this profile; these are fail-safe floors rather than targets.
- Own visual emphasis separately from subtitles. Identify a known phrase at the **start** of a timed caption, then use its frame as a cue. If the desired phrase is in the middle of a caption, hold the current composition and use the next independently timed phrase. Keep each emphasis for at least 1.7 seconds. Use a gentle accent on the active card without dimming the rest of the layout.
- One monotonic clock per scene. Motion tracks cover the entire shot with strictly increasing frame indices, nondecreasing phase, and no phase slope faster than 2×. Interpolate between those samples in the composition, not in wall-clock time. Do not jump ahead and then revert.
- Keep the approved caption renderer and stylesheet. For timed captions painted in Remotion, compile the pacing sidecar and route the authored scenes through the paced reference assembler. It bypasses ASS rather than rebuilding or double-drawing captions. Only distinct, untrimmed, authored scene clips tied to their original destination are accepted in this lane. If the edit requires shifting or trimming captioned shots, rerender from the trusted visual template rather than trim baked text. The authoring adapter must render the project caption cues with the verified stylesheet and bind the resulting file hashes into the project. This mechanism protects the frozen inputs; it is not visual OCR assurance.

## Pacing sidecar

Place `pacing.json` next to `project.json`; For revisions with an approved baseline, require it with `--require-pacing` on review or `"require_pacing": true` in the batch job; absence must not silently fall back. Existing jobs opt out by default. Example shape:

```json
{
  "caption_style": {"path": "assets/approved-style.css", "sha256": "<64 lowercase hex characters>"},
  "opening": {"shot": "scene-01", "visible_frames": 108},
  "focus": {
    "scene-02": [
      {"card": 0, "caption": 2, "phrase": "First, open the settings"}
    ]
  },
  "motion": {
    "scene-01": [{"frame": 0, "phase": 0}, {"frame": 107, "phase": 107}]
  }
}
```

Caption indices are zero-based across all locked, chronologically ordered narration cues. Motion keyframes are shot-local; emit none for a simple linear clock. Run `python -m product_video.pacing manifest.json pacing-timeline.json` before the visual render. The build snapshot must bind that compiled plan, the exact approved stylesheet, and the authored output clips. See [Automatic cut planning](AUTOMATIC-CUT.md) for the batch and review steps. The paced review does not change default caption rendering for projects that do not opt in.

Before promoting, compare the actual phone-size encode against the approved baseline: opening across the resolution of the hook (not just frame zero), a long caption, all changed emphasis transitions, and the late product reveal. Check the digit or package is legible for the whole intended hold. A passing check does not prove the audience has finished reading; aesthetic or semantic QA is separate from this deterministic gate.
