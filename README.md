# Video-Harness

AI-driven video editing harness. An agent (Claude Code or Codex) turns your raw footage (phone clips, an
Insta360 disk) and a script into a finished TikTok / Shorts / YouTube video: it searches the footage, writes the
edit as a `timeline.json`, and `vh` renders it with captions, transitions, animated overlays, SFX, music ducking
and loudness mastering.

```
footage ──vh ingest──▶ catalog (SQLite, files stay in place)
idea ──vh memory search──▶ script draft ──vh memory check──▶ script.md
script.md ──vh voiceover──▶ voice ──vh captions──▶ word timings + phrases
agent: vh search / vh show (contact sheets) ──▶ timeline.json
vh build: validate ─▶ conform (ffmpeg: cut, crop, 360 reframe, H.264) ─▶ render (Remotion) ─▶ qa
```

Styles are modeled on the editing grammar of Eric Struk, Luisito Comunica and Sam Tyler (pacing measured from
their videos), plus a `raul` house style that mixes them. See `.agents/skills/creator-styles/SKILL.md`.

## Install

Requirements: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js 20+ (22 recommended), ffmpeg.
Optional: `espeak-ng` (offline placeholder voice), `ELEVENLABS_API_KEY` / `OPENAI_API_KEY` for real TTS.

```
git clone https://github.com/RauPro/Video-Harness && cd Video-Harness
uv sync
uv run vh setup     # renderer npm deps + built-in SFX
uv run vh doctor
```

Run it on the computer the footage disk is plugged into. The catalog lives in `~/.vh/` (override with
`VH_DATA`, `VH_CATALOG`, `VH_CACHE`).

## Use with an agent

Open the repo in Claude Code or Codex and ask, for example:

> Make a 60 s vertical video in my style from projects/bangkok/script.md using my footage in
> /Volumes/Insta360/2026-thailand and ~/Phone/DCIM.

The agent follows `AGENTS.md` (Claude Code reads it via `CLAUDE.md`) and the skills in `.agents/skills/`
(symlinked to `.claude/skills/`): `make-video`, `footage-search`, `timeline-authoring`, `creator-styles`,
`video-qa`, `insta360`.

## Creative memory

Before drafting, search past videos for a similar topic or angle. After drafting, check for likely repeated
hooks and facts; related videos can also suggest jokes, punchlines and recurring bits worth calling back to.
In an outline without sentence punctuation, separate beats with blank lines.

```sh
uv run vh memory reindex
uv run vh memory search "comida curiosa en Bangkok"
uv run vh memory check projects/bangkok/script.md
```

The editable source of truth is one JSON file per published video in [`memory/videos/`](memory/videos/).
Files contain an ID, URL, publication date, title, topic, place, public description, hook, facts, jokes,
punchlines, recurring bits, tags and notes. Edit and commit the records, not the generated index. Search and
check refresh the index when records change. The database lives under `~/.vh/` (or `VH_DATA`).
Overlap flags are suggestions, not errors. A recorded price, visa rule, or other claim is what the video said,
not verification that it was or still is true.

```sh
# Create a record without replacing an existing one, then edit the JSON it prints.
uv run vh memory add cafe-bangkok --title "Café en Bangkok" --url "https://example.com/video"

# Import the public channel's listing metadata without replacing curated records.
uv run --extra download vh memory import-tiktok 'https://www.tiktok.com/@raul.guillen.h'
```

The initial set includes 46 videos returned by the public TikTok listing. We used public Spanish captions
to annotate 23 of those records and used descriptions and hashtags for the rest. Blank creative fields mean
they weren't verified, not that the video had no jokes or hooks.

Default matching works offline using words and character n-grams. For search by meaning, build the index with
the optional multilingual embedding model and include FastEmbed on subsequent memory queries. The first build
downloads the model; it runs locally after that. If it's unavailable, matching falls back to lexical search.

```sh
uv run --with fastembed vh memory reindex --semantic
uv run --with fastembed vh memory search "qué hacer en una conexión larga"
uv run --with fastembed vh memory check projects/bangkok/script.md
```

## Use by hand

```
uv run vh ingest /Volumes/Insta360 ~/Phone/DCIM --transcribe
uv run vh new projects/bangkok --style raul --format vertical
uv run vh memory search "comida curiosa en Bangkok"
$EDITOR projects/bangkok/script.md
uv run vh memory check projects/bangkok/script.md
uv run vh voiceover projects/bangkok --provider elevenlabs
uv run vh captions projects/bangkok
uv run vh segments projects/bangkok
uv run vh search "street food night" --orientation vertical
$EDITOR projects/bangkok/timeline.json
uv run vh build projects/bangkok          # -> projects/bangkok/out/final.mp4
uv run vh preview projects/bangkok        # open the rendered project in Remotion Studio
```

Run `uv run vh preview <project>` after `vh build` or `vh render`. Studio loads the project's
`out/props.json` and serves its media from the project directory. Use the **Local** URL printed by
Studio; `vh preview` is reachable only from the local machine, even if Studio also prints a Network URL.
To open the built-in overlay demo instead, run `cd renderer && npm run studio`.
`uv run vh --help` lists all commands.

## Demo

```
uv run python scripts/make_demo.py /tmp/demo   # synthetic footage + offline voice + auto timeline
uv run vh build /tmp/demo
```

The demo's `$300` badge and cash sound use `"start": {"word": "trescientos"}` to start on the spoken price.
See [timeline authoring](.agents/skills/timeline-authoring/SKILL.md#overlays-overlays-all-with-start-duration-optional-sfx)
for repeated words and timing offsets.

## Development

```
uv run ruff check . && uv run ruff format --check . && uv run pytest
cd renderer && npm run typecheck
```

`vh/timeline.py` is the source of truth for the timeline format; after changing it run `uv run vh schema` and
update `renderer/src/types.ts`.

## Notes

- Use music and footage you have rights to. Platform library sounds (TikTok/YouTube) can't be embedded; add
  them in the app after upload if needed.
- Remotion is free for individuals and small teams; larger companies need a
  [company license](https://www.remotion.dev/license).
