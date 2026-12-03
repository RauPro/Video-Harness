import json
import wave

import numpy as np
import pytest
from conftest import needs_ffmpeg
from typer.testing import CliRunner

from vh.beats import SAMPLE_RATE, BeatMap, Event, analyze, snap_boundaries
from vh.cli import app
from vh.timeline import Timeline, VideoClip, WordAnchor, load_timeline, save_timeline

runner = CliRunner()


def write_wave(path, samples):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        out.writeframes((samples * 32767).astype("<i2").tobytes())


@pytest.fixture
def music(tmp_path):
    t = np.arange(12 * SAMPLE_RATE) / SAMPLE_RATE
    samples = np.sin(2 * np.pi * 120 * t) * np.where(t < 6, 0.035, 0.22)
    click = 0.65 * np.sin(2 * np.pi * 2800 * t[:300]) * np.exp(-t[:300] * 500)
    for time in np.arange(0.25, 12, 0.5):
        i = round(time * SAMPLE_RATE)
        samples[i : i + len(click)] += click
    path = tmp_path / "music.wav"
    write_wave(path, samples)
    return path


@needs_ffmpeg
def test_beats_detects_click_tempo_and_loudness_jump(music):
    report = analyze(music)
    assert report.tempo == pytest.approx(120, abs=2)
    assert any(e.kind == "beat" and abs(e.time - 2.25) < 0.045 for e in report.events)
    assert any(e.kind == "onset" and abs(e.time - 2.25) < 0.045 for e in report.events)
    assert any(e.kind == "bump" and abs(e.time - 6) < 0.12 and e.strength > 0.5 for e in report.events)
    assert not [e for e in report.events if e.kind == "bump" and 1 < e.time < 5]


@needs_ffmpeg
def test_beats_detects_frequency_change_at_constant_level(tmp_path):
    t = np.arange(6 * SAMPLE_RATE) / SAMPLE_RATE
    path = tmp_path / "bands.wav"
    write_wave(path, 0.2 * np.sin(2 * np.pi * np.where(t < 3, 110, 3500) * t))
    report = analyze(path)
    assert report.tempo is None
    assert [e.time for e in report.events if e.kind == "bump"] == pytest.approx([3], abs=0.08)


@needs_ffmpeg
def test_beats_cli_project_offsets_and_loops(music):
    project = music.parent
    save_timeline(
        Timeline(duration=22, music={"src": music.name, "sourceIn": 2, "start": 1}), project / "timeline.json"
    )
    result = runner.invoke(app, ["beats", str(project)])
    assert result.exit_code == 0, result.output
    assert "BPM" in result.output
    data = BeatMap.model_validate_json((project / "beats.json").read_text())
    assert data.tempo == pytest.approx(120, abs=2)
    assert [e.time for e in data.events if e.kind == "bump"] == pytest.approx([5, 15], abs=0.12)
    assert all(1 <= e.time < 22 for e in data.events)

    result = runner.invoke(app, ["beats", str(music), "--out", "-"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["tempo"] == pytest.approx(120, abs=2)
    assert "Top bumps" in result.stderr


@needs_ffmpeg
def test_beats_file_scan_preserves_project_beat_map(music):
    project = music.parent
    save_timeline(Timeline(duration=12, music={"src": music.name, "start": 1}), project / "timeline.json")
    result = runner.invoke(app, ["beats", str(project)])
    assert result.exit_code == 0, result.output
    project_map = project / "beats.json"
    before = project_map.read_bytes()

    result = runner.invoke(app, ["beats", str(music)])
    assert result.exit_code == 0, result.output
    assert project_map.read_bytes() == before
    source_map = BeatMap.model_validate_json(music.with_suffix(".beats.json").read_text())
    assert any(e.kind == "bump" and abs(e.time - 6) < 0.12 for e in source_map.events)


@needs_ffmpeg
def test_beats_empty_and_cli_errors(tmp_path):
    silent = tmp_path / "silence.wav"
    write_wave(silent, np.zeros(SAMPLE_RATE))
    assert analyze(silent) == BeatMap()
    result = runner.invoke(app, ["beats", str(tmp_path / "missing.wav"), "--out", "-"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "missing.wav" in result.stderr
    save_timeline(Timeline(), tmp_path / "timeline.json")
    result = runner.invoke(app, ["beats", str(tmp_path)])
    assert result.exit_code == 1
    assert "timeline has no music" in result.output


def shot(id, start, duration, **kw):
    return VideoClip(id=id, source="clip.mp4", start=start, duration=duration, **kw)


def events(*pairs):
    return BeatMap(events=[Event(time=time, strength=0.8, kind=kind) for time, kind in pairs])


def test_snap_prefers_bumps_and_keeps_source_and_overlays():
    right = shot("b", 1, 1, speed=2, sourceIn=2, punchIns=[0.4], src="b.mp4", srcIn=0.2)
    left = shot("a", 0, 1, sourceIn=0.4, src="a.mp4", srcIn=0.1)
    anchor = WordAnchor(word="hola")
    timeline = Timeline(video=[right, left], overlays=[{"type": "flash", "start": anchor, "duration": 0.2}])
    updated, changes = snap_boundaries(timeline, events((1.02, "beat"), (1.15, "bump"), (1.22, "bump")))
    b, a = updated.video
    assert (a.id, b.id) == ("a", "b")
    assert a.start == left.start == 0
    assert a.end == b.start == changes[0][3].time == 1.15
    assert b.end == right.end
    assert b.sourceIn == pytest.approx(2.3)
    assert a.sourceIn == left.sourceIn
    assert b.start + b.punchIns[0] == pytest.approx(right.start + right.punchIns[0])
    assert a.src is b.src is a.srcIn is b.srcIn is None
    assert timeline.video == [right, left]
    assert updated.overlays[0].start == anchor


def test_snap_keeps_phrase_tolerance_and_skips_unsafe_candidates():
    timeline = Timeline(video=[shot("a", 0, 1), shot("b", 1, 0.35), shot("c", 1.35, 1)])
    updated, changes = snap_boundaries(
        timeline,
        events((0.9, "bump"), (1.2, "bump"), (1.05, "beat")),
        phrase_edges=(0.92,),
    )
    assert len(changes) == 1
    assert updated.video[1].start == 1.05
    assert updated.video[1].duration == pytest.approx(0.30)
    assert snap_boundaries(timeline, events((1.2, "bump")))[1] == []
    assert snap_boundaries(timeline, BeatMap())[1] == []
    with pytest.raises(ValueError, match="not contiguous"):
        snap_boundaries(Timeline(video=[shot("a", 0, 1), shot("b", 2, 1)]), BeatMap())


def test_snap_cli_dry_run_and_write(tmp_path):
    path = tmp_path / "timeline.json"
    save_timeline(Timeline(video=[shot("a", 0, 1), shot("b", 1, 1)]), path)
    before = path.read_text()
    result = runner.invoke(app, ["snap", str(tmp_path)])
    assert result.exit_code == 1
    assert "beats.json not found" in " ".join(result.output.split())
    (tmp_path / "beats.json").write_text(events((1.16, "bump"), (1.08, "beat")).model_dump_json())
    result = runner.invoke(app, ["snap", str(tmp_path), "--kinds", "beat", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "1.000s -> 1.080s (beat" in result.output
    assert path.read_text() == before
    result = runner.invoke(app, ["snap", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert load_timeline(path).video[1].start == 1.16
