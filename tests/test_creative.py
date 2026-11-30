import json
import shutil
from pathlib import Path

import pytest
from conftest import make_clip, needs_ffmpeg
from typer.testing import CliRunner

from vh.cli import app
from vh.creative import check_project, ordinal_findings
from vh.ffmpeg import probe
from vh.paths import RENDERER_DIR, REPO_ROOT
from vh.timeline import load_timeline, resolve_overlay_starts

SCENARIOS = REPO_ROOT / "tests" / "scenarios"
CASES = sorted(path.name for path in SCENARIOS.iterdir() if path.is_dir())
RENDER_CASES = ("price-comparison", "pov-equirect")


@pytest.fixture(autouse=True)
def seed_memory(tmp_path, monkeypatch):
    directory = tmp_path / "mock-memory"
    directory.mkdir()
    for record_id in ("7521713037783354680", "7584519537672850744", "7594531074202471736"):
        shutil.copy2(REPO_ROOT / "memory" / "videos" / f"{record_id}.json", directory)
    monkeypatch.setattr("vh.creative.records_dir", lambda: directory)


def prepare_case(tmp_path: Path, case: str) -> tuple[Path, dict]:
    project = tmp_path / case
    shutil.copytree(SCENARIOS / case, project)
    expected = json.loads((project / "expected.json").read_text())
    for i, (name, size) in enumerate(expected["sources"].items()):
        make_clip(project / name, size=size, seconds=3.5, color=("testsrc2", "rgbtestsrc")[i % 2])
    return project, expected


@needs_ffmpeg
@pytest.mark.parametrize("case", CASES)
def test_creative_scenarios_validate_and_follow_the_gate(tmp_path, case):
    project, expected = prepare_case(tmp_path, case)
    runner = CliRunner()
    result = runner.invoke(app, ["validate", str(project)], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["creative-check", str(project)], catch_exceptions=False)
    assert result.exit_code == (2 if expected["findings"] else 0), result.output
    assert sorted({finding.code for finding in check_project(project)}) == expected["findings"]
    if "resolvedPriceStart" in expected:
        timeline = resolve_overlay_starts(load_timeline(project / "timeline.json"), project)
        (price,) = [overlay for overlay in timeline.overlays if overlay.type == "priceStamp"]
        assert price.start == pytest.approx(expected["resolvedPriceStart"])


@needs_ffmpeg
def test_preflight_detects_bad_timing_layout_and_reframe(tmp_path):
    project, _ = prepare_case(tmp_path, "pov-equirect")
    path = project / "timeline.json"
    tl = json.loads(path.read_text())
    tl["overlays"][0].update(start=1.9, position="bottom")
    tl["video"][0].pop("reframe")
    tl["video"][0]["duration"] = 5.2
    path.write_text(json.dumps(tl))
    codes = {finding.code for finding in check_project(project)}
    assert codes >= {"hook", "safe-zone", "reframe", "shot-pacing", "timeline", "invalid-footage"}


@needs_ffmpeg
@pytest.mark.parametrize(("length", "expected"), [(0.7, []), (0.6999, ["hook"])])
def test_preflight_hook_minimum_allows_only_rounding_noise(tmp_path, length, expected):
    project, _ = prepare_case(tmp_path, "pov-equirect")
    path = project / "timeline.json"
    tl = json.loads(path.read_text())
    tl["overlays"][0].update(start=0.6, duration=length)
    path.write_text(json.dumps(tl))
    assert [finding.code for finding in check_project(project)] == expected


@needs_ffmpeg
def test_preflight_requires_caption_file_when_captions_are_enabled(tmp_path):
    project, _ = prepare_case(tmp_path, "pov-equirect")
    path = project / "timeline.json"
    tl = json.loads(path.read_text())
    tl["captions"] = {}
    path.write_text(json.dumps(tl))
    result = CliRunner().invoke(app, ["creative-check", str(project)], catch_exceptions=False)
    assert result.exit_code == 2
    assert "missing-captions:" in result.output and "captions.json" in result.output

    tl["captions"]["preset"] = "none"
    path.write_text(json.dumps(tl))
    assert not check_project(project)


@needs_ffmpeg
@pytest.mark.parametrize("missing_src", ["missing.jpg", "c_missing"])
def test_preflight_checks_insert_source_using_build_resolution(tmp_path, missing_src):
    project, _ = prepare_case(tmp_path, "pov-equirect")
    path = project / "timeline.json"
    tl = json.loads(path.read_text())
    insert = {"type": "imageInsert", "start": 4, "duration": 1, "src": missing_src}
    tl["overlays"].append(insert)
    path.write_text(json.dumps(tl))
    assert [finding.code for finding in check_project(project)] == ["missing-insert"]

    insert["src"] = "sphere.mp4"
    path.write_text(json.dumps(tl))
    assert not check_project(project)


@needs_ffmpeg
def test_preflight_requires_a_word_anchor_for_spoken_price(tmp_path):
    project, _ = prepare_case(tmp_path, "price-comparison")
    path = project / "timeline.json"
    tl = json.loads(path.read_text())
    tl["overlays"][1]["start"] = 2.533
    path.write_text(json.dumps(tl))
    assert [finding.code for finding in check_project(project)] == ["price-anchor"]


@needs_ffmpeg
@pytest.mark.parametrize("timing", ["captions", "voiceover"])
def test_preflight_prefers_measured_narration_over_word_estimate(tmp_path, timing):
    project, _ = prepare_case(tmp_path, "price-comparison")
    (project / "script.md").write_text("Corto donde termina la prueba. " * 5)
    if timing == "voiceover":
        path = project / "timeline.json"
        tl = json.loads(path.read_text())
        tl["voiceover"] = {"src": "take.mp4"}
        tl["captions"] = None
        tl["overlays"] = [overlay for overlay in tl["overlays"] if overlay["type"] != "priceStamp"]
        path.write_text(json.dumps(tl))
        (project / "captions.json").unlink()
        make_clip(project / "take.mp4", "180x320", seconds=7.5)
    assert not check_project(project)

    if timing == "voiceover":
        make_clip(project / "take.mp4", "180x320", seconds=9)
    else:
        path = project / "captions.json"
        words = json.loads(path.read_text())
        words[-1]["endMs"] = 9000
        path.write_text(json.dumps(words))
    assert [finding.code for finding in check_project(project)] == ["narration-timing"]


@needs_ffmpeg
def test_preflight_does_not_count_trailing_voiceover_silence(tmp_path):
    project, _ = prepare_case(tmp_path, "price-comparison")
    path = project / "timeline.json"
    tl = json.loads(path.read_text())
    tl["voiceover"] = {"src": "take.mp4"}
    path.write_text(json.dumps(tl))
    make_clip(project / "take.mp4", "180x320", seconds=9, audio="sine=f=440:d=7.4,apad")

    assert not check_project(project)

    path = project / "captions.json"
    words = json.loads(path.read_text())
    words[-1]["endMs"] = 7900
    path.write_text(json.dumps(words))
    assert [finding.code for finding in check_project(project)] == ["narration-timing"]


@needs_ffmpeg
def test_preflight_uses_word_budget_for_untimed_drafts(tmp_path):
    project, _ = prepare_case(tmp_path, "pov-equirect")
    (project / "script.md").write_text("Corto donde termina la prueba. " * 5)
    path = project / "creative.json"
    manifest = json.loads(path.read_text())
    manifest["narration"] = "spoken"
    path.write_text(json.dumps(manifest))
    assert [finding.code for finding in check_project(project)] == ["word-budget"]


@needs_ffmpeg
def test_preflight_accepts_documented_callback(tmp_path):
    project, _ = prepare_case(tmp_path, "airline-repeated")
    path = project / "creative.json"
    creative = json.loads(path.read_text())
    creative["repeats_reviewed"] = [
        {"record_id": "7584519537672850744", "kind": "hook", "reason": "Avianca quote sets up a new economy contrast"}
    ]
    path.write_text(json.dumps(creative))
    assert not check_project(project)


def test_ordinal_continues_highest_published_number_and_flags_ambiguity():
    ending = " y último tiktok, disfruten 🍷🗿"
    published = ["Diecinueveavo" + ending, "algo sin ordinal", "Vigésimo" + ending, "Quinto" + ending]
    assert not ordinal_findings("Vigésimo primer" + ending, published)
    assert ordinal_findings("Vigésimo" + ending, published)[0].code == "ordinal"
    assert ordinal_findings("Vigésimo primer" + ending, [*published, "Otro" + ending])[0].code == "ordinal"
    assert ordinal_findings("Vigésimo primer y último tiktok", published)[0].code == "ordinal"


@needs_ffmpeg
@pytest.mark.skipif(
    not shutil.which("npx") or not (RENDERER_DIR / "node_modules" / "remotion").exists(),
    reason="Remotion renderer not installed",
)
@pytest.mark.parametrize("case", RENDER_CASES)
def test_creative_scenarios_build(tmp_path, case):
    project, expected = prepare_case(tmp_path, case)
    result = CliRunner().invoke(app, ["build", str(project), "--preview"], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    assert (project / "out" / "preview.mp4").is_file()
    report = json.loads((project / "out" / "qa.json").read_text())
    assert report["ok"] and Path(report["sheet"]).is_file()
    assert all(Path(frame).is_file() for frame in report["overlay_frames"])
    props = json.loads((project / "out" / "props.json").read_text())
    if "resolvedPriceStart" in expected:
        (price,) = [overlay for overlay in props["timeline"]["overlays"] if overlay["type"] == "priceStamp"]
        assert price["start"] == props["timeline"]["sfx"][0]["start"] == pytest.approx(expected["resolvedPriceStart"])
    else:
        timeline = load_timeline(project / "timeline.json")
        for clip in timeline.video:
            info = probe(project / clip.src)
            assert info.display_size == timeline.size and clip.reframe is not None
