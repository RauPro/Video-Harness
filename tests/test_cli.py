import shutil
import subprocess

import pytest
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
    monkeypatch.setattr(render, "RENDERER_DIR", tmp_path / "my renderer")
    monkeypatch.setenv("NODE_OPTIONS", "--no-warnings")
    calls = []

    def run(cmd, *, cwd, env):
        calls.append((cmd, cwd, env["NODE_OPTIONS"]))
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
            f'--no-warnings --require="{(render.RENDERER_DIR / "studio-loopback.cjs").resolve().as_posix()}"',
        )
    ]


def test_preview_requires_rendered_props(tmp_path):
    result = runner.invoke(app, ["preview", str(tmp_path)])

    assert result.exit_code == 1
    assert "props.json not found" in result.output
    assert "vh build" in result.output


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
