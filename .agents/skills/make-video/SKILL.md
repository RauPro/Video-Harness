---
name: make-video
description: End-to-end procedure to turn the user's script + footage into a finished TikTok/Shorts/YouTube video with vh. Use whenever the user asks for a video.
---

# Make a video

1. **Brief.** Get: script (or topic to write one), platform/format (`vertical` 1080x1920 for TikTok/Shorts/Reels,
   `horizontal` for YouTube), style (default `raul`), voice (TTS provider or the user's own recording), footage
   folders. Ask only for what you can't infer. In unattended work, gate on essential footage before paying
   for voiceover: check the opening and payoff immediately after the draft. If the user supplies footage
   but hasn't picked an idea, follow [idea-research](../idea-research/SKILL.md) first.
2. **Footage.** `vh stats`. If the folders aren't indexed: `vh ingest <folders> --transcribe` (see [footage-search](../footage-search/SKILL.md)).
3. **Project.** `vh new projects/<slug> --style <style> --format <format> --title "<title>"`.
4. **Script.** Use [creative-memory](../creative-memory/SKILL.md) before drafting, [content-formats](../content-formats/SKILL.md) to choose a provable payoff, and
   [script-writing](../script-writing/SKILL.md) for the script template and fact-vs-joke check. Resolve or flag memory overlaps without
   silently rewriting a supplied script. For unattended work, follow the [auto-production](../auto-production/SKILL.md) decision rules.
5. **Voice.** `vh voiceover <p> --provider elevenlabs` or `vh voiceover <p> --provider openai` (needs
   `ELEVENLABS_API_KEY`/`OPENAI_API_KEY`;
   `espeak` is an offline placeholder only). If the user recorded their voice, copy it to `<p>/audio/` and set
   `voiceover.src` in `timeline.json`. For talking-to-camera, manually choose ranges with `sourceIn`, `duration`
   and native `volume`; no auto-silence removal, talking-head jump-cut generation or automatic caption
   retiming against edited native audio. If needed, supply a separately prepared audio/caption track
   aligned to the edit; don't mix the same speech twice. A narration-free POV can skip voice and captions,
   but keep audible ambience, music or SFX and check the mix against [video-qa](../video-qa/SKILL.md).
6. **Captions.** `vh captions <p>` → `captions.json` (word timings, script spelling) and `phrases.json`.
   If skipping captions, set `"captions": null` in the timeline; new projects enable captions by default.
   Any word-anchored overlay still needs word timings.
7. **Plan shots.** `vh segments <p>` lists phrases and the shot budget. For each beat, `vh search` for footage, open
   contact sheets, pick the best moment (`sourceIn`). Prefer clips with motion; match what the narration says.
8. **Timeline.** Use [timeline-authoring](../timeline-authoring/SKILL.md), [creator-styles](../creator-styles/SKILL.md) and [insta360](../insta360/SKILL.md) as needed. Run `vh validate <p>`
   before the creative gate in [auto-production](../auto-production/SKILL.md). If the edit has music, use
   [music-sync](../music-sync/SKILL.md) to review nearby beat or section-change cuts without overriding narration.
9. **Iterate fast.** `vh still <p> --at <s>` for overlays, `vh conform <p> && vh render <p> --preview` for timing.
10. **Final.** `vh build <p>` → `out/final.mp4`. Follow [video-qa](../video-qa/SKILL.md) until `vh qa` is clean and the frames look right.
11. **Deliver.** Follow [publish-package](../publish-package/SKILL.md) for metadata, creative sign-off and a READY or REVIEW label.
