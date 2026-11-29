import json
import shutil

import pytest
from conftest import make_clip, needs_ffmpeg
from typer.testing import CliRunner

from vh.catalog import Catalog
from vh.cli import app
from vh.paths import RENDERER_DIR
from vh.timeline import Timeline, VideoClip, load_timeline, save_timeline


@needs_ffmpeg
@pytest.mark.skipif(
    not shutil.which("npx") or not (RENDERER_DIR / "node_modules" / "remotion").exists(),
    reason="Remotion renderer not installed",
)
def test_build_from_ingested_clip_id(tmp_path):
    runner = CliRunner()
    footage = make_clip(tmp_path / "footage" / "shot.mp4", "320x180")
    result = runner.invoke(app, ["ingest", str(footage.parent), "--no-scenes"])
    assert result.exit_code == 0, result.exception
    catalog = Catalog()
    (clip_id,) = catalog.all_ids()
    catalog.close()

    project = tmp_path / "project"
    project.mkdir()
    timeline_path = project / "timeline.json"
    timeline = Timeline(
        format="horizontal",
        video=[VideoClip(id="shot", source=clip_id, start=0, duration=1, sourceIn=0.5, volume=1)],
    )
    save_timeline(timeline, timeline_path)

    result = runner.invoke(app, ["build", str(project), "--preview"], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    (clip,) = load_timeline(timeline_path).video
    assert clip.source == clip_id
    assert clip.src and (project / clip.src).is_file()
    assert (project / "out" / "preview.mp4").is_file()
    assert json.loads((project / "out" / "qa.json").read_text())["ok"]
