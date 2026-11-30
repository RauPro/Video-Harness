---
name: creative-memory
description: Search and curate published video records, decide callbacks, and continue the numbered fake ending without guessing.
---

# Creative memory

Use before writing and before preparing a description. Read the actual JSON records, not just search scores.
The editable library is `memory/videos/`; the index is disposable.

```
vh memory search "Bangkok buffet Destroyer" --limit 5
vh memory check <project>/script.md
vh memory add <published-id> --title "<published title>" --url "<public URL>"
vh memory import-tiktok "https://www.tiktok.com/@raul.guillen.h" --limit 20
vh memory reindex
```

| Field | Meaning |
| --- | --- |
| `id`, `url`, `date` | Stable ID, public link, publication date (ISO date), not shoot date |
| `title`, `description` | Searchable title and the actual published caption, including the bit/hashtags |
| `topic`, `place`, `tags` | Subject, geography and compact search handles |
| `hook` | Opening line as published; leave empty if unknown |
| `facts` | Claims made in that video; historical references, not verified current advice |
| `jokes`, `punchlines` | Comic setup/contrast vs the reveal or closing line |
| `recurring_bits` | Identifiable running gag/persona, not every one-off joke |
| `notes` | Context, corrections, source/scope or what couldn't be reviewed |

Reuse a recognizable bit only if it adds a new payoff or rewards a returning viewer without confusing a
new one. For example, the Iberia comparison calls back to Avianca (7593829758828367115); the same “todo
roto” opening on unrelated luggage footage is an accidental repeat, not a callback. Log confirmed repeats
and their disposition with record ID; re-angle accidental ones, review deliberate ones, and tell the owner
before changing their supplied wording. Search is advisory and can miss overlaps.

## Numbered fake ending

Opt in when it fits the post; many real records omit it. Inspect published descriptions for the specific
pattern “[ordinal] y último tiktok, disfruten 🍷🗿”. Use the highest defensible ordinal plus one, not record
count, view order, or upload date alone. Historical “Cuerto,” “Dieciseisavos,” “Dieciochoavo,” and
“Diecinueveavo” need context; missing or misspelled entries do not reset the sequence. The seeded records
reach 19 (7594531074202471736), so the next is “Vigésimo” **if no newer published number is found**.
Never reserve a number by writing a mock or draft record. If running competing drafts, or if the series is
ambiguous, confirm against the channel at release. Do not silently reuse a number.

## After publication

Create the real record once; fill in the actual date, caption, hook, claims and comedic bits. Import is
optional and requires yt-dlp and public access; it imports listing metadata, never overwrites curated
records, and cannot infer jokes from a title. Curate unknown fields by reviewing the published video.
Reindex after edits; use the local index for dry runs. Search/check may surface lexical or semantic
similarity, neither is proof of factual accuracy or intentional copying.
