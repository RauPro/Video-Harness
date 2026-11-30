---
name: video-qa
description: Verify a vh render (out/qa.json, contact sheet, overlay frames) and fix issues before delivering a video.
---

# Video QA

`vh build` ends with `vh qa`; run `vh qa <project>` again after any re-render. It writes `out/qa.json`,
`out/qa/sheet.jpg` (frames across the video) and `out/qa/overlay_<type>_<t>.jpg` (one frame per overlay).

Checks: resolution, duration vs timeline/voice, integrated loudness (-14 LUFS ±2) and true peak (warning above -0.5 dBTP),
missing audio, black segments, text in the vertical-video UI zones (bottom 18%, right 12%).

Then **look** at the images. Checklist:

- Hook frame (t≈0.5 s) is readable without sound and visually strong.
- No caption collides with an overlay or a face; nothing cut off at edges.
- Shot content matches what the narration says at that moment.
- No near-duplicate consecutive shots; no static shot longer than the style's `maxShotSeconds`.
- Highlights/prices are on the right words; numbers in overlays match the script.
- Horizontal sources in vertical use `fit: blur` or a deliberate crop (`zoom.focusX`) that keeps the subject.

Fix in `timeline.json`, then `vh conform` (only changed shots are redone) and `vh render`. For a single
overlay, `vh still <p> --at <s>` is enough. A technical OK is not creative sign-off. Use the
[publish-package](../publish-package/SKILL.md) checklist; watch muted for the two-second promise, then with sound for timing, punchline
and payoff. Confirm the script, overlay and description claim the same thing, and send unresolved items to
REVIEW. Check the 360 subject and horizon on rendered frames, not only the flat contact sheet.
