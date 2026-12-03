import json

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from vh.cli import app
from vh.paths import SCHEMA_PATH
from vh.render import resolve_props
from vh.timeline import CaptionAnchorError, Timeline, VideoClip, lint_timeline, load_timeline, save_timeline


def clip(i, start, dur, **kw):
    return VideoClip(id=f"s{i}", source="a.mp4", start=start, duration=dur, **kw)


def test_roundtrip(tmp_path):
    tl = Timeline(
        title="t",
        video=[clip(0, 0, 2)],
        overlays=[
            {"type": "priceStamp", "start": 0.5, "duration": 1, "amount": "$10"},
            {"type": "lowerThird", "start": 0, "duration": 1, "title": "Bangkok"},
        ],
    )
    p = tmp_path / "timeline.json"
    save_timeline(tl, p)
    back = load_timeline(p)
    assert back == tl
    assert back.overlays[0].type == "priceStamp"
    assert back.size == (1080, 1920)


def test_formats():
    assert Timeline(format="horizontal").size == (1920, 1080)
    assert Timeline(format="square").size == (1080, 1080)


def test_beauty_is_opt_in_with_defaults():
    assert clip(0, 0, 1).beauty is None
    assert clip(0, 0, 1, beauty=None).beauty is None
    assert clip(0, 0, 1, beauty={}).beauty.model_dump() == {
        "contrast": 0.9,
        "brightness": 1.08,
        "exposure": 0.1,
    }
    assert clip(0, 0, 1, beauty={"exposure": 0}).beauty.model_dump() == {
        "contrast": 0.9,
        "brightness": 1.08,
        "exposure": 0,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("contrast", 0.49),
        ("contrast", 1.51),
        ("brightness", 0.49),
        ("brightness", 1.51),
        ("exposure", -0.51),
        ("exposure", 0.51),
    ],
)
def test_beauty_rejects_out_of_range_controls(field, value):
    with pytest.raises(ValidationError, match=rf"beauty\.{field}"):
        clip(0, 0, 1, beauty={field: value})


def test_rejects_unknown_overlay_and_fields():
    with pytest.raises(ValidationError):
        Timeline(overlays=[{"type": "nope", "start": 0, "duration": 1}])
    with pytest.raises(ValidationError):
        Timeline.model_validate({"video": [{"id": "a", "source": "x", "start": 0, "duration": 1, "bogus": 1}]})


def test_duplicate_clip_ids():
    with pytest.raises(ValidationError):
        Timeline(video=[clip(0, 0, 1), clip(0, 1, 1)])


def test_lint_gaps_overlaps_and_voice():
    tl = Timeline(video=[clip(0, 0, 2), clip(1, 2.5, 2), clip(2, 4, 1)])
    w = "\n".join(lint_timeline(tl, voice_duration=9))
    assert "gap" in w and "overlaps" in w and "voiceover" in w
    assert lint_timeline(Timeline(video=[clip(0, 0, 2), clip(1, 2, 2)]), voice_duration=4) == []


def test_lint_punch_and_overlay_bounds():
    tl = Timeline(
        duration=2, video=[clip(0, 0, 2, punchIns=[3])], overlays=[{"type": "flash", "start": 1.5, "duration": 2}]
    )
    w = "\n".join(lint_timeline(tl))
    assert "punchIn" in w and "ends after" in w


def test_committed_schema_is_current():
    assert json.loads(SCHEMA_PATH.read_text()) == Timeline.model_json_schema(), "run `vh schema`"


def test_lint_errors_only_blocking():
    from vh.timeline import lint_errors

    assert lint_errors(Timeline(video=[clip(0, 0, 2), clip(1, 3, 2)])) and not lint_errors(
        Timeline(video=[clip(0, 0, 20)])
    )


def test_compile_word_anchor_with_hidden_captions_and_voice_delay(tmp_path):
    (tmp_path / "words.json").write_text(
        json.dumps(
            [
                {"text": "dólares", "startMs": 100, "endMs": 350},
                {"text": " ¡DÓLARES!", "startMs": 1200, "endMs": 1600},
            ]
        )
    )
    (tmp_path / "cash.wav").touch()
    tl = Timeline.model_validate(
        {
            "voiceover": {"src": "voice.wav", "start": 0.4},
            "captions": {"src": "words.json", "preset": "none"},
            "overlays": [
                {"type": "flash", "start": 0.25, "duration": 0.25},
                {
                    "type": "priceStamp",
                    "start": {"word": "dolares", "occurrence": 2, "offset": -0.1},
                    "duration": 1,
                    "amount": "$300",
                    "sfx": "cash.wav",
                },
            ],
        }
    )
    props = resolve_props(tl, tmp_path)
    assert props["captions"] == []
    assert [o["start"] for o in props["timeline"]["overlays"]] == [0.25, 1.5]
    assert props["timeline"]["sfx"] == [{"src": "cash.wav", "start": 1.5, "volume": 0.6}]
    assert props["durationInFrames"] == 75
    assert tl.overlays[1].start.word == "dolares"


def test_word_anchor_distinguishes_currencies(tmp_path):
    (tmp_path / "captions.json").write_text(
        json.dumps(
            [
                {"text": " £300", "startMs": 400, "endMs": 600},
                {"text": " (€300)!", "startMs": 800, "endMs": 1000},
            ]
        )
    )
    tl = Timeline(
        overlays=[{"type": "flash", "start": {"word": word}, "duration": 0.5} for word in ("€300", "£300", "300")]
    )
    props = resolve_props(tl, tmp_path)
    assert [o["start"] for o in props["timeline"]["overlays"]] == [0.8, 0.4, 0.4]


def test_word_anchor_uses_voiceover_render_frame(tmp_path):
    (tmp_path / "captions.json").write_text(json.dumps([{"text": "Price", "startMs": 190, "endMs": 400}]))
    (tmp_path / "cash.wav").touch()
    tl = Timeline.model_validate(
        {
            "fps": 30,
            "voiceover": {"src": "voice.wav", "start": 0.35},
            "captions": {},
            "overlays": [
                {"type": "flash", "start": {"word": "price"}, "duration": 0.5, "sfx": "cash.wav"},
            ],
        }
    )
    props = resolve_props(tl, tmp_path)
    start = props["timeline"]["overlays"][0]["start"]
    assert start == pytest.approx(11 / 30 + 0.19)
    assert props["captions"][0]["startMs"] == pytest.approx(start * 1000)
    assert props["timeline"]["sfx"][0]["start"] == start


@pytest.mark.parametrize(
    ("anchor", "message"),
    [
        ({"word": "pool"}, "caption word 'pool' occurrence 1 not found"),
        ({"word": "price", "occurrence": 2}, "occurrence 2 not found"),
        ({"word": "price", "offset": -1}, "resolves to an invalid start"),
    ],
)
def test_validate_rejects_unresolvable_word_anchors(tmp_path, anchor, message):
    (tmp_path / "captions.json").write_text(json.dumps([{"text": " price.", "startMs": 400, "endMs": 600}]))
    tl = Timeline(
        video=[clip(0, 0, 2)],
        overlays=[{"type": "flash", "start": anchor, "duration": 0.5}],
    )
    save_timeline(tl, tmp_path / "timeline.json")
    result = CliRunner().invoke(app, ["validate", str(tmp_path)], catch_exceptions=False)
    assert result.exit_code == 1
    assert message in " ".join(result.output.split())


def test_word_anchor_requires_a_transcript(tmp_path):
    tl = Timeline(overlays=[{"type": "flash", "start": {"word": "price"}, "duration": 0.5}])
    with pytest.raises(CaptionAnchorError, match=r"captions\.json missing for caption-word overlay starts"):
        resolve_props(tl, tmp_path)
