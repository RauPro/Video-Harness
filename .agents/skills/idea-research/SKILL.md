---
name: idea-research
description: Turn owned footage into ten candidate ideas and rank them with YouTube references and a shot-gap review.
---

# Idea research

1. **Inventory the footage.** Search the local catalog and open the contact sheets from `vh show <id>`.
   Follow [footage-search](../footage-search/SKILL.md) when clips need descriptions. Note the clip IDs
   and source ranges that could prove a hook or payoff.
2. **Draft ten candidate ideas.** For each, write a one-line hook, an honest promise, and the owned clips
   that can show it. Distinguish supporting b-roll from real evidence. If the footage cannot support
   ten distinct ideas, flag the gap rather than inventing shots or repeating a premise.
3. **Research each idea, or the strongest ones first.** Run
   `vh refs "<idea>" --limit 10 --analyze 3 --name <slug>`. Shorts bias is on by default; use
   `vh refs "<idea>" --no-shorts --analyze 0` for a long-form metadata-only pass. Read
   `references/ideas/<slug>/refs.md` for the shortlist and `refs.json` for raw metrics, analysis,
   and matched clip IDs. Virality (0–100) ranks candidates from views/day, engagement and views
   per follower. Missing signals contribute no points. Coverage is a catalog-query heuristic,
   not a count of confirmed shots and not a promise that the idea is ready.
4. **Study the references.** Review the top references' contact sheets and transcripts. Note
   timecodes for the first frame and hook, shot types/planos (wide, close-up, detail, reaction),
   cut rhythm, escalation, and payoff. Confirm rhythm or sound details in the video before claiming
   them. Use references as inspiration; never copy or reuse their footage, scripts, or dialogue.
5. **Write `references/ideas/<slug>/report.md` for each idea.** Include:
   - Reference links and virality scores, with missing or unreliable metrics marked.
   - Hook, shot types, pacing, structure, and payoff in the references.
   - What we have: verified clip IDs and time ranges for our hook, evidence, and payoff.
   - What's missing: specific shots to film, facts to verify, and whether they block the idea.
   - What we'd improve versus the reference, and how Raúl tells it differently. Use
     [script-writing](../script-writing/SKILL.md) for voice, [content-formats](../content-formats/SKILL.md)
     for the structure, and [creative-memory](../creative-memory/SKILL.md) to avoid accidental repeats.
6. **Rank and hand off.** Prioritize ideas that can deliver their hook and payoff with verified footage.
   Weigh virality against evidence, filming effort, and the strength of Raúl's angle. Mark unresearched
   ideas or blocked references explicitly, then hand the strongest supported idea and its report to
   [make-video](../make-video/SKILL.md).
