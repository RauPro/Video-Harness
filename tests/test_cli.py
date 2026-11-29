import subprocess

from typer.testing import CliRunner

from vh import render
from vh.cli import app

runner = CliRunner()


def test_preview_uses_project_props_and_media(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "my project"
    props = project / "out" / "props.json"
    props.parent.mkdir(parents=True)
    props.write_text("{}")
    monkeypatch.setattr(render, "_npx", lambda: ["npx", "--no-install", "remotion"])
    calls = []

    def run(cmd, *, cwd):
        calls.append((cmd, cwd))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(render.subprocess, "run", run)

    result = runner.invoke(app, ["preview", project.name])

    assert result.exit_code == 0, result.output
    assert calls == [
        (
            [
                "npx",
                "--no-install",
                "remotion",
                "studio",
                "src/index.ts",
                "--force-new",
                f"--props={props}",
                f"--public-dir={project}",
            ],
            render.RENDERER_DIR,
        )
    ]


def test_preview_requires_rendered_props(tmp_path):
    result = runner.invoke(app, ["preview", str(tmp_path)])

    assert result.exit_code == 1
    assert "props.json not found" in result.output
    assert "vh build" in result.output
