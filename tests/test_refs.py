import json
import subprocess
from datetime import date

import pytest
from typer.testing import CliRunner

from vh import refs, style_analyze
from vh.catalog import Catalog
from vh.cli import app
from vh.ffmpeg import ProbeInfo

runner = CliRunner()


def test_virality_is_monotone_in_each_signal():
    today = date(2025, 1, 11)
    baseline = {
        "upload_date": "20250101",
        "view_count": 10_000,
        "like_count": 300,
        "comment_count": 100,
        "channel_follower_count": 20_000,
    }
    score, metrics = refs.score_virality(baseline, today=today)
    assert 0 < score < 100
    assert metrics["views_per_day"] == 1000
    assert metrics["engagement"] == 0.04
    assert metrics["outlier_ratio"] == 0.5
    for update in (
        {"upload_date": "20250110"},
        {"like_count": 1200},
        {"comment_count": 1000},
        {"channel_follower_count": 5000},
    ):
        assert refs.score_virality({**baseline, **update}, today=today)[0] > score
    saturated = {
        **baseline,
        "upload_date": "20250111",
        "view_count": 500_000,
        "like_count": 100_000,
        "channel_follower_count": 100,
    }
    assert refs.score_virality(saturated, today=today)[0] == 100


def test_virality_handles_missing_fields_and_partial_counts():
    score, metrics = refs.score_virality({})
    assert score == 0
    assert all(value is None for value in metrics.values())
    score, metrics = refs.score_virality(
        {"view_count": 100, "like_count": 5, "channel_follower_count": 0, "upload_date": "not a date"}
    )
    assert score > 0
    assert metrics["engagement"] == 0.05
    assert metrics["comment_count"] is None
    assert metrics["outlier_ratio"] is None
    assert metrics["views_per_day"] is None
    assert (
        refs.score_virality({"timestamp": 1735689600, "view_count": 100}, today=date(2025, 1, 1))[1]["views_per_day"]
        == 100
    )


def _clip(catalog, tmp_path, clip_id, description, *, online=True, rating=None, kind="video"):
    file = tmp_path / f"{clip_id}.mp4"
    if online:
        file.touch()
    catalog.upsert({"id": clip_id, "path": str(file), "description": description, "rating": rating, "kind": kind})


def test_coverage_counts_query_hits_and_identifies_available_clips(tmp_path):
    catalog = Catalog(tmp_path / "catalog.db")
    try:
        _clip(catalog, tmp_path, "c_food", "Comida callejera pupusas comal", rating=4)
        _clip(catalog, tmp_path, "c_raw", "curtido", kind="insv_raw")
        _clip(catalog, tmp_path, "c_offline", "mercado", online=False)
        _clip(catalog, tmp_path, "c_unusable", "quesillo", rating=1)
        report = refs.catalog_coverage(
            catalog, "comida callejera", "Pupusas de mercado #Shorts", "Curtido en comal con quesillo"
        )
        assert report["heuristic"]
        assert report["matched_clip_ids"] == ["c_food"]
        assert report["matched_queries"] == 3
        assert report["total_queries"] == 6
        assert report["score"] == 50
    finally:
        catalog.close()


def test_coverage_finds_available_clips_after_the_catalog_default_limit(tmp_path):
    catalog = Catalog(tmp_path / "catalog.db")
    try:
        for i in range(31):
            _clip(catalog, tmp_path, f"c_offline{i}", "Pupusas", online=False, rating=5)
        for i in range(6):
            _clip(catalog, tmp_path, f"c_local{i}", "Pupusas", rating=4)
        report = refs.catalog_coverage(catalog, "pupusas", "", "")
        assert report["score"] == 100
        assert len(report["matched_clip_ids"]) == 5
        assert all(clip_id.startswith("c_local") for clip_id in report["matched_clip_ids"])
    finally:
        catalog.close()


@pytest.fixture
def youtube(monkeypatch):
    low, high, long = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"
    metadata = [
        {"id": low, "title": "Low result", "duration": 45, "view_count": 50},
        {"id": long, "title": "Long result", "duration": 120, "view_count": 1000},
        {"id": high, "title": "Pupusas | mercado", "duration": 60, "view_count": 500},
        {"id": high},
        {"id": "../../escape"},
    ]
    calls = []

    def run(args, *, capture_output, text):
        calls.append(args)
        assert capture_output and text
        assert "--dump-json" in args and "--skip-download" in args
        if args[-1].startswith("ytsearch"):
            assert "--flat-playlist" in args
            return subprocess.CompletedProcess(args, 0, "\n".join(json.dumps(row) for row in metadata), "")
        assert "--flat-playlist" not in args
        video_id = args[-1].split("=")[-1]
        if video_id == low:
            return subprocess.CompletedProcess(args, 1, "", "video unavailable")
        entry = next(row for row in metadata if row["id"] == video_id)
        full = {
            **entry,
            "upload_date": "20250101",
            "view_count": 300_000 if video_id == high else 10_000,
            "like_count": 50_000 if video_id == high else 100,
            "comment_count": 500,
            "channel_follower_count": 100_000,
        }
        return subprocess.CompletedProcess(args, 0, json.dumps(full) + "\n", "")

    monkeypatch.setattr(refs, "require_ytdlp", lambda: "yt-dlp")
    monkeypatch.setattr(refs.subprocess, "run", run)
    return calls


def test_search_metadata_ranks_shorts_and_keeps_partial_matches(youtube):
    ranked = refs.search_youtube("comida callejera", limit=5)
    assert len(youtube) == 4
    assert youtube[0][-1] == "ytsearch5:comida callejera #shorts"
    assert [row["id"] for row in ranked] == ["bbbbbbbbbbb", "aaaaaaaaaaa"]
    assert ranked[0]["metrics"]["view_count"] == 300_000
    assert ranked[1]["metrics"]["view_count"] == 50
    assert ranked[1]["errors"] == ["Metadata: video unavailable"]
    kept = refs.search_youtube("comida callejera", shorts=False)
    assert youtube[4][-1] == "ytsearch10:comida callejera"
    assert len(kept) == 3


def test_refs_cli_writes_reports_and_analyzes_top_results(tmp_path, monkeypatch, youtube):
    monkeypatch.setattr("vh.paths.REPO_ROOT", tmp_path)
    media = tmp_path / "source.mp4"
    media.touch()
    calls = []

    def fetch(url, folder):
        calls.append((url, folder))
        return media

    def analyze(video, folder, *, transcribe):
        assert video == media and transcribe and folder.name == "bbbbbbbbbbb"
        return {
            "transcript": "comal",
            "cuts_per_minute": 30.0,
            "sheets": [str(folder / "sheet_00.jpg")],
            "loudness": {"integrated_lufs": float("-inf"), "true_peak_db": float("-inf"), "lra": 0.0},
        }

    monkeypatch.setattr(refs, "fetch", fetch)
    monkeypatch.setattr(refs, "analyze", analyze)
    catalog = Catalog()
    _clip(catalog, tmp_path, "c_food", "Comida callejera Pupusas mercado comal")
    catalog.close()
    result = runner.invoke(app, ["refs", "comida callejera", "--limit", "5", "--analyze", "1", "--name", "mi-idea"])
    assert result.exit_code == 0, result.output
    out = tmp_path / "references" / "ideas" / "mi-idea"
    assert len(calls) == 1 and calls[0][1] == out / "bbbbbbbbbbb"
    report = json.loads((out / "refs.json").read_text())
    top, second = report["results"]
    assert top["coverage"]["score"] == 100 and top["analysis"]["transcript"] == "comal"
    assert top["analysis"]["loudness"] == {"integrated_lufs": None, "true_peak_db": None, "lra": 0.0}
    assert second["analysis"] is second["coverage"] is None
    md = (out / "refs.md").read_text()
    assert "Pupusas \\| mercado" in md and "Coverage (heuristic)" in md
    assert "Virality" in result.output and "video unavailable" in result.stderr


def test_research_writes_reports_after_one_analysis_fails(tmp_path, monkeypatch, youtube):
    def analyze_reference(result, out_dir):
        if result["id"] == "bbbbbbbbbbb":
            raise IndexError("no audio stream")
        return {"cuts_per_minute": 30.0, "transcript": "comal"}

    monkeypatch.setattr(refs, "_analyze_reference", analyze_reference)
    refs.research("comida callejera", tmp_path, analyze_count=2)
    failed, completed = json.loads((tmp_path / "refs.json").read_text())["results"]
    assert failed["analysis"] is None
    assert failed["analysis_error"] == "IndexError: no audio stream"
    assert completed["analysis"]["transcript"] == "comal"
    assert completed["analysis_error"] is None
    assert "Analysis: IndexError: no audio stream" in (tmp_path / "refs.md").read_text()


def test_refs_cli_empty_search_and_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("vh.paths.REPO_ROOT", tmp_path)
    monkeypatch.setattr(refs, "require_ytdlp", lambda: "yt-dlp")
    monkeypatch.setattr(refs.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "\n", ""))
    result = runner.invoke(app, ["refs", "¿Pupúsas—en el mercado?", "--analyze", "0"])
    assert result.exit_code == 0, result.output
    out = tmp_path / "references" / "ideas" / refs.idea_slug("¿Pupúsas—en el mercado?")
    assert json.loads((out / "refs.json").read_text())["results"] == []
    assert "No matching videos" in result.output
    result = runner.invoke(app, ["refs", "food", "--name", "../../elsewhere"])
    assert result.exit_code == 1
    assert "name must be a lowercase slug" in result.output

    monkeypatch.setattr(
        refs.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 1, "", "YouTube blocked")
    )
    result = runner.invoke(app, ["refs", "food"])
    assert result.exit_code == 1
    assert "YouTube blocked" in result.output
    assert not (out.parent / refs.idea_slug("food")).exists()


def test_default_idea_slug_keeps_symbol_variants_separate():
    first = refs.idea_slug("¿Pupúsas—en el mercado?")
    assert first.startswith("pupusas-en-el-mercado-")
    assert first == refs.idea_slug("  ¿Pupu\u0301sas—en  el mercado?  ")
    assert first != refs.idea_slug("¡Pupúsas—en el mercado!")
    assert refs.idea_slug("$500") != refs.idea_slug("€500")
    assert len(refs.idea_slug("x" * 200)) == 100
    assert refs.idea_slug("¿Pupúsas—en el mercado?", "mi-idea") == "mi-idea"


def test_invalid_search_json_and_missing_dependency(monkeypatch):
    monkeypatch.setattr(
        refs.subprocess, "run", lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "not JSON", "")
    )
    with pytest.raises(RuntimeError, match="invalid metadata JSON"):
        refs._metadata("yt-dlp", "ytsearch1:idea")
    monkeypatch.setattr(style_analyze.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="uv sync --extra download"):
        refs.search_youtube("idea")


def test_style_analysis_exports_full_transcript(tmp_path, monkeypatch):
    text = " ".join(f"word{i}" for i in range(42))
    monkeypatch.setattr("vh.transcribe.transcribe", lambda *args, **kwargs: ([{"text": text}], "es"))
    monkeypatch.setattr(
        style_analyze, "probe", lambda path: ProbeInfo(duration=5, width=160, height=280, has_audio=True)
    )
    monkeypatch.setattr(style_analyze, "detect_scenes", lambda *args, **kwargs: [])
    monkeypatch.setattr(style_analyze, "contact_sheet", lambda video, sheet, **kwargs: sheet)
    monkeypatch.setattr(style_analyze, "loudness", lambda path: {"integrated_lufs": float("-inf")})
    monkeypatch.setattr(style_analyze.subprocess, "run", lambda *args, **kwargs: None)
    result = style_analyze.analyze(tmp_path / "video.mp4", tmp_path, transcribe=True)
    assert "word41" not in result["hook_text"]
    report = json.loads((tmp_path / "analysis.json").read_text())
    assert report["transcript"] == text
    assert report["loudness"]["integrated_lufs"] is None


def test_style_analysis_skips_transcription_without_audio(tmp_path, monkeypatch):
    def transcribe(*args, **kwargs):
        pytest.fail("video without audio must not reach speech recognition")

    monkeypatch.setattr("vh.transcribe.transcribe", transcribe)
    monkeypatch.setattr(style_analyze, "probe", lambda path: ProbeInfo(duration=5, width=160, height=280))
    monkeypatch.setattr(style_analyze, "detect_scenes", lambda *args, **kwargs: [])
    monkeypatch.setattr(style_analyze, "contact_sheet", lambda video, sheet, **kwargs: sheet)
    monkeypatch.setattr(style_analyze, "loudness", lambda path: {})
    monkeypatch.setattr(style_analyze.subprocess, "run", lambda *args, **kwargs: None)
    result = style_analyze.analyze(tmp_path / "video.mp4", tmp_path, transcribe=True)
    assert result["transcript"] == ""
    assert result["language"] is None
    assert result["words_per_minute"] == 0
