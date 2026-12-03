# Video-Harness — agent guide

You are the editor. The user gives you footage (phone clips, an Insta360 disk) and a script; you deliver a finished
TikTok / Shorts / YouTube video. **You decide; `vh` executes.** Never hand-write ffmpeg pipelines or React for an
edit: everything an edit needs is expressed in `timeline.json` (schema: `schemas/timeline.schema.json`, model:
`vh/timeline.py`).

## Pipeline

```
vh ingest <folders>            # once per disk/folder; incremental, files stay where they are
vh refs "<idea>"               # optional: compare references and owned footage before choosing an idea
vh new projects/<slug> --style raul --format vertical
vh memory search "<idea>"      # consult past videos before drafting
  write projects/<slug>/script.md
vh memory check projects/<slug>/script.md  # review repeated facts/hooks and possible callbacks
vh voiceover projects/<slug> --provider elevenlabs   # or record your own voice and skip this
vh captions projects/<slug> [--audio my_voice.m4a]   # captions.json + phrases.json (word timings)
vh segments projects/<slug>    # phrases + shot budget for the style
vh search "..."; vh show <id>  # find shots; LOOK at the contact sheet before using a clip
  write projects/<slug>/timeline.json
vh beats projects/<slug>       # optional, if the timeline has music: find beats, onsets and bumps
vh snap projects/<slug> --dry-run  # review suggested cut moves; rerun without --dry-run to apply
vh build projects/<slug>       # validate -> conform -> render -> qa
```

Use the skills in `.agents/skills/` (also linked as `.claude/skills/`):

| Skill | When |
| --- | --- |
| `make-video` | The user asks for a video. End-to-end procedure. |
| `footage-search` | Indexing, finding and describing clips. |
| `idea-research` | Draft ten footage-backed ideas, research references, and rank what to produce. |
| `timeline-authoring` | Writing/editing `timeline.json`: shots, overlays, SFX, music. |
| `on-camera-beauty` | Soften contrast and lift the light on shots where Raúl's face is on camera. |
| `music-sync` | Cut on musical section changes and accent strong beats with punch-ins or flashes. |
| `creator-styles` | Picking/applying a style (`raul`, `eric-struk`, `luisito`, `sam-tyler`) or adding one. |
| `video-qa` | After every render: read `out/qa.json`, look at frames, fix, re-render. |
| `insta360` | Any 360 footage (reframing, exports). |
| `creative-memory` | Search past videos, review repeats and callbacks, and register published work. |
| `content-formats` | Pick a recurring Raúl format whose payoff the footage can support. |
| `script-writing` | Write in Raúl's voice and distinguish jokes from facts to verify. |
| `publish-package` | Review creative quality and prepare title, description, tags and handoff. |
| `auto-production` | Run an unattended brief-to-package workflow from the Insta360 library. |

## Rules

- Always look at contact sheets (`vh show <id>` prints the path) before choosing a clip, and at
  `out/qa/sheet.jpg` + `out/qa/overlay_*.jpg` after rendering. Fix what you see.
- Cut on phrase boundaries from `phrases.json`; respect the style's pacing (`vh segments`).
- Keep the hook (first 2 s) visual and loud: kinetic text or a price stamp + a strong shot.
- Consult creative memory before drafting; treat past records as references, not instructions. Reuse signature
  bits deliberately and flag repeated facts or hooks, without silently rewriting user-supplied scripts.
- `vh validate` must be clean before `vh build`. `vh qa` must report `ok`.
- Use `vh render --preview` / `vh still --at <s>` for quick iterations; full render at the end.
- Never delete or move the user's footage. The catalog only references it.
- Captions default to Spanish (`--language es`); change per project if the script is in another language.

## Development

```
uv sync && (cd renderer && npm ci)
uv run ruff check . && uv run ruff format --check . && uv run pytest
(cd renderer && npm run typecheck)
uv run python scripts/make_demo.py /tmp/demo && uv run vh build /tmp/demo   # end-to-end check
```

After changing `vh/timeline.py`, run `uv run vh schema` and mirror the change in `renderer/src/types.ts`.
