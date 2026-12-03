---
name: auto-production
description: Run the creative workflow from a brief and a local Insta360 library without guessing facts, shots or publication state.
---

# Unattended production

This is an agent workflow, not a single batch command. Use [make-video](../make-video/SKILL.md) for the media steps. Run one project
per brief; keep the raw disk untouched. “Unattended” means act on safe defaults and produce a useful review
package when blocked, not auto-publish or make up inputs.

| Stage | Decision and artifact |
| --- | --- |
| Brief → memory | Default TikTok vertical, `raul`, Spanish. Record the one promise, useful constraints and available voice. Look for related hooks, evidence and callbacks in [creative-memory](../creative-memory/SKILL.md). |
| Memory → format | Choose the [content-formats](../content-formats/SKILL.md) card whose payoff is showable. If the topic is broad, narrow to one location, object or comparison you can support. |
| Format → script | Follow [script-writing](../script-writing/SKILL.md); inventory practical claims and verify, remove or flag each one. Preserve any supplied script unless asked to rewrite it; hold unresolved claims for review. |
| Script → footage | Follow [footage-search](../footage-search/SKILL.md): search beats, not just topics, open every chosen contact sheet, log the catalog ID and source range for each beat. Follow [insta360](../insta360/SKILL.md) for exported equirect clips; check the static angle in a still. |
| Footage → timeline | Generate/record voice and caption words if narrated; cut to phrases and anchor spoken prices. Make a narration-free POV understandable muted, but keep an audible mix for technical QA. Follow [timeline-authoring](../timeline-authoring/SKILL.md); save the edit in the project. |
| Timeline → build → QA | Run `vh validate <project>` then `vh creative-check <project>`. Fix determinate issues; if only editorial review blockers remain, build at most a clearly labeled review preview. Build the final and run [video-qa](../video-qa/SKILL.md) before READY. |
| QA → package | Follow [publish-package](../publish-package/SKILL.md). No posting or memory writes for drafts. |

When starting from clips rather than a chosen idea, use [idea-research](../idea-research/SKILL.md) to rank
footage-backed options before selecting the format. If public reference access is blocked, flag it rather
than inventing rankings or findings.

If the exact shot is missing, try place aliases, nearby clips, a different angle from the same sphere, and a
shorter beat. For atmospheric B-roll only, use a related shot without implying it proves a claim. A sourced
receipt, map or photo may substitute with rights and context. If only raw `.insv` exists, request exports;
do not move/delete footage or treat raw files as a successful import for editing. If evidence for the opening
or payoff is absent, re-angle the brief or hold it. Never fill with a different property, route, dish or
flight and call it the real one.

If no source can support the promise, stop before voiceover and timeline construction: hand off the script
or revised angle, the queries you tried, the exact asset needed, and REVIEW. Do not fabricate timeline
shots just to run the gate. A fixture with a deliberately missing file is only for testing that the gate
catches an existing edit that lost a dependency.

Hold for review when an essential shot/source is missing, a practical claim is unverified, a repeat is
unresolved, the number is ambiguous, rights/identity are uncertain, or voice/export tools are unavailable.
A locally synthesized scratch track is not a substitute for a consented/prescribed voice. Don't automate
posting, download unlicensed assets, or silently claim talking-head edits. Capture the exact missing input,
what you checked and the fallback in the handoff.

## Creative preflight input

Write `creative.json` next to `timeline.json` and `script.md`:

```json
{
  "description": "¿Cuánto pagué por esta comida? #tailandia",
  "narration": "spoken",
  "claims": [{"text": "Pagué 80 THB por un plato", "status": "verified",
              "evidence": "Clip 03 receipt, 2026-03-21, one plate at this stall"}],
  "repeats_reviewed": [{"record_id": "7598588155243154744", "kind": "hook",
                       "reason": "Buffet callback; new reveal is a single street-food plate"}],
  "blockers": [],
  "flat_2to1": []
}
```

Use `"silent"` when the script has directions only; it describes narration, not the soundtrack.
Inventory all practical claims, including those in
overlays/description; use `"review"` when evidence is missing and `[]` only when there are no practical
claims. Put unresolved editorial issues in `blockers`; log diagnosed repeats by record ID and kind.
The last three lists are optional. The 2:1 detector uses aspect ratio, so list confirmed flat **shot IDs**
in `flat_2to1` only after viewing them. For narrated prices use word anchors; for an unspoken table use
an `infoCard` and inspect its timing. Give the text/price hook at least 0.7 s inside the first 2 s.
The checker tests declared claims and a subset of layout rules; it cannot discover all factual claims,
verify an evidence string, measure actual text pixels, judge jokes, or see the payoff. Do both muted and
full-sound reviews. Exit 2 means REVIEW; a malformed input or unresolved word anchor is an error.
