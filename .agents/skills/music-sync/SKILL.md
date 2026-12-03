---
name: music-sync
description: Find CapCut-style music beats and highlights and use them for cuts and visual accents.
---

# Music sync

1. Set the music track in `timeline.json`. Run `vh beats <project>` to write `beats.json` with a tempo
   estimate and events in output seconds. The project scan accounts for the music's start, trim, and loops.
   To inspect a file before choosing it, run `vh beats <audio>` for `<audio stem>.beats.json` in source seconds,
   or `vh beats <audio> --out -` to print the JSON. The default file scan leaves the project beat map alone.
2. Listen around the strongest **bumps** first: they flag large changes in loudness or frequency, such as
   a drop, entrance, or section change. Save those for meaningful cut points or changes of angle.
   **Beats** are the estimated pulse; **onsets** flag individual attacks. Not every attack or beat needs a cut.
3. Run `vh snap <project> --tolerance 0.25 --kinds bump,beat --dry-run` to review cut moves.
   The command prefers bumps, then nearby beats, without moving overlays or the first shot start.
   It skips moves that would make a shot shorter than 0.25 s or shorten an existing shot below that minimum.
   Check that the outgoing clip has enough source footage for any extension. Apply only after reviewing:
   `vh snap <project>`. Regenerate the beat map if you change the music or its timing.
4. Accent selected strong beats that don't warrant a cut. Set a shot-relative `punchIns` time
   (beat time minus shot start), or place a short `flash` overlay at the beat in output seconds.
   Build and watch the marked cuts with sound; also check any visuals tied to narration.

For narrated edits, cut to phrases and the words the images illustrate first. Use music only where
it reinforces a phrase boundary; try a smaller tolerance if a cut starts to feel early or late.
For music-only edits, let a strong bump drive the shot change, then use the beat grid for smaller accents.
If no regular pulse is detected, use the bumps as suggestions and listen for the actual cut points.
