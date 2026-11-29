import shutil
import subprocess

import pytest
from typer.testing import CliRunner

from vh import render
from vh.cli import app

runner = CliRunner()


@pytest.fixture
def studio_cli(tmp_path, monkeypatch):
    renderer_dir = tmp_path / "my renderer"
    cli = renderer_dir / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
    cli.parent.mkdir(parents=True)
    cli.touch()
    shutil.copyfile(render.RENDERER_DIR / "studio-loopback.cjs", renderer_dir / "studio-loopback.cjs")
    monkeypatch.setattr(render, "RENDERER_DIR", renderer_dir)
    return cli


def test_preview_uses_project_props_and_media(tmp_path, monkeypatch, studio_cli):
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "my project"
    props = project / "out" / "props.json"
    props.parent.mkdir(parents=True)
    props.write_text("{}")
    monkeypatch.setattr(render.shutil, "which", lambda name: name)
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
                "node",
                "--require",
                str((render.RENDERER_DIR / "studio-loopback.cjs").resolve()),
                str(studio_cli.resolve()),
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


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_preview_binds_to_loopback_with_npm_node_options(tmp_path, monkeypatch, studio_cli):
    props = tmp_path / "out" / "props.json"
    props.parent.mkdir()
    props.write_text("{}")
    script = """
const assert = require('node:assert/strict');
const server = require('node:net').createServer();
server.listen({port: 0, host: '0.0.0.0'}, () => {
  assert.equal(server.address().address, '127.0.0.1');
  server.close();
});
"""
    studio_cli.write_text(script)
    monkeypatch.setenv("npm_config_node_options", "--no-warnings")

    result = runner.invoke(app, ["preview", str(tmp_path)])

    assert result.exit_code == 0, result.output


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_studio_preload_limits_tcp_to_loopback():
    script = """
const assert = require('node:assert/strict');
const net = require('node:net');
const os = require('node:os');
const check = (options, expected) => new Promise((resolve, reject) => {
  const server = net.createServer().on('error', reject);
  server.listen(options, () => {
    assert.equal(server.address().address, expected);
    server.close(resolve);
  });
});
const main = async () => {
  await check(undefined, '127.0.0.1');
  await check(0, '127.0.0.1');
  await check({port: 0}, '127.0.0.1');
  await check({port: 0, host: '0.0.0.0'}, '127.0.0.1');
  if (Object.values(os.networkInterfaces()).flat().some(({address}) => address === '::1')) {
    await check({port: 0, host: '::'}, '::1');
  }
  assert.throws(() => net.createServer().listen({fd: 3}), /bind to loopback/);
};
main().catch((error) => { console.error(error); process.exitCode = 1; });
"""
    subprocess.run(
        ["node", "--require", str(render.RENDERER_DIR / "studio-loopback.cjs"), "-e", script],
        check=True,
        timeout=10,
    )
