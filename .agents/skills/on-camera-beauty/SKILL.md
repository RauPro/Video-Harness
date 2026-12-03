---
name: on-camera-beauty
description: Recreate Raúl's subtle CapCut face look on shots where he appears on camera.
---

# On-camera beauty

Review the shot first. Add `"beauty": {}` to a shot in `timeline.json` only when Raúl's face is visible
and would benefit from the adjustment. Leave it off b-roll. The filter affects the whole shot; it does
not track faces or blur skin.

The CapCut-style defaults lower contrast to soften the appearance of blemishes, then add light and
a small exposure lift. Override only the controls the shot needs:

| Control | Default | Range | Effect |
| --- | --- | --- | --- |
| `contrast` | 0.9 | 0.5–1.5 | Below 1 softens contrast. |
| `brightness` | 1.08 | 0.5–1.5 | Above 1 adds light. |
| `exposure` | 0.1 | −0.5–0.5 | Extra light as a brightness multiplier of `1 + exposure`; 0 is neutral. |

After conforming the footage, run `vh still <project> --at 1.5` with a time inside the shot.
Compare the same frame with and without the beauty block. Check that the face still looks natural and
that highlights on the face and in the background aren't blown out. If they are, reduce brightness or
exposure and check again. Keep the existing grade in both previews.
