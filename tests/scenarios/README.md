# Creative workflow mocks

These are synthetic excerpts, not posting packages or source material from Raúl's catalog. Each folder
contains a brief, a script, a timeline and the expected creative findings. Captions are deterministic
mock word timings; sine audio stands in for the production mix. The `test_creative_scenarios_build` cases
generate clips and exercise the actual conform → Remotion → mastering → QA path as previews. The 2:1 test
pattern exercises projection; it is not a real stitched Insta360 export. Mocks select only relevant seed
records so real future posts don't change the expected ordinal.

| Case | Expected outcome |
| --- | --- |
| Price comparison | Scoped price per bag, word-synced price/SFX, next ordinal from seeded memory |
| Silent POV | Sound-independent hook and several static views of one equirectangular source |
| Visa guide | Valid edit structure; hold on an unsourced practical claim |
| Lodging review | Valid edit structure; hold when the room-view file is missing |
| Airline review | Hold for unreviewed repeated hook; pass once a deliberate callback is documented |

## Manual dry run: “¿Ese caldo sigue hirviendo?”

Fresh brief: a short about returning to Wattana Panich, with no production footage or current price
supplied. Followed the skills in order: memory search found the older soup hook (7600835496176061704),
selected the food-challenge card, and drafted a new first-person angle (“Al chile, primero lo pruebo.
Después le pregunto la edad.”). Memory check reported no repeated hooks or facts. A search in an isolated
catalog for the exact shop and equirect footage returned no clips; the age and price were not reused
as current facts. Result: **REVIEW**, no voice generation or render; request the exact pot/bowl shots and
a dated price source if the new cut needs one.

The workflow originally sent missing-footage drafts toward the timeline gate even when there was no
honest shot to place, and it could incur voice costs before checking the essential shots. Updated
`auto-production` and `make-video` to stop before those steps in that situation. A missing source in an
already-authored timeline is still a machine-checkable hold.
