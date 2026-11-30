"""Resolve a project into Remotion input props and render it."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .catalog import Catalog
from .conform import conform_insert
from .ffmpeg import FFmpegError, ffmpeg, loudness, media_duration
from .paths import RENDERER_DIR, SFX_DIR
from .sfx import LIBRARY
from .sfx import generate as generate_sfx
from .styles import load_theme
from .timeline import ImageInsert, Timeline, lint_timeline, load_caption_words, resolve_overlay_starts
from .transcribe import speech_regions


class RenderError(RuntimeError):
    pass


def _sfx_src(project: Path, name: str) -> str:
    if name in LIBRARY:
        dest = project / "sfx" / f"{name}.wav"
        if not dest.exists():
            generate_sfx(SFX_DIR)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SFX_DIR / f"{name}.wav", dest)
        return f"sfx/{name}.wav"
    if not (project / name).exists():
        raise RenderError(f"sfx {name!r} is neither a library sound ({', '.join(LIBRARY)}) nor a project file")
    return name


def shows_captions(tl: Timeline, theme: dict) -> bool:
    return tl.captions is not None and (tl.captions.preset or theme["captions"]["preset"]) != "none"


def _render_inputs(tl: Timeline, project: Path) -> tuple[Timeline, dict, list[dict], bool]:
    theme = load_theme(tl.style)
    show = shows_captions(tl, theme)
    try:
        words = load_caption_words(tl, project, required=show)
    except FileNotFoundError as e:
        raise RenderError(f"{e.args[0]} missing; run `vh captions {project}`") from e
    return resolve_overlay_starts(tl, project, words=words), theme, words, show


def resolve_props(tl: Timeline, project: Path) -> dict:
    tl, theme, words, show = _render_inputs(tl, project)
    return _resolve_props(tl, project, theme, words, show)


def _resolve_props(tl: Timeline, project: Path, theme: dict, words: list[dict], show: bool) -> dict:
    missing = [c.id for c in tl.video if not c.src or not (project / c.src).exists()]
    if missing:
        raise RenderError(f"clips not conformed: {missing}; run `vh conform {project}` first")
    for ov in tl.overlays:
        if isinstance(ov, ImageInsert):  # re-resolve from src so an edited src never renders stale media (cached)
            try:
                conform_insert(ov, project, Catalog())
            except FileNotFoundError as e:  # source offline (e.g. disk unplugged): reuse media made from this src
                cached = project / ov.media if ov.media and ov.mediaSrc == ov.src else None
                if not (cached and cached.exists()):
                    raise RenderError(str(e)) from e
                if cached.suffix == ".mp4" and (media_duration(cached) or 0) < ov.duration - 0.05:
                    raise RenderError(f"{e}; cached {ov.media} is shorter than the insert's {ov.duration}s") from e
    captions = words if show else []
    if words:
        speech = speech_regions(words)
    elif tl.voiceover:  # no word timings: duck under the whole voiceover
        vd = voice_duration(tl, project)
        speech = [[round(tl.voiceover.start * 1000), round(vd * 1000)]] if vd else []  # vd includes start
    else:
        speech = []
    sfx = [{**s.model_dump(), "src": _sfx_src(project, s.src)} for s in tl.sfx]
    for ov in tl.overlays:
        if ov.sfx:
            sfx.append({"src": _sfx_src(project, ov.sfx), "start": ov.start, "volume": 0.6})
    w, h = tl.size
    duration = tl.computed_duration()
    data = tl.model_dump(mode="json", exclude_none=True)
    data["sfx"] = sfx
    for clip, d in zip(tl.video, data["video"], strict=True):  # footage left after the cut, for transition overlap
        d["tailMax"] = max(0.0, round(media_duration(project / clip.src) - (clip.srcIn or 0) - clip.duration, 4))
    return {
        "timeline": data,
        "theme": theme,
        "captions": captions,
        "speech": speech,
        "width": w,
        "height": h,
        "fps": tl.fps,
        "durationInFrames": max(1, round(duration * tl.fps)),
    }


def _npx() -> list[str]:
    if not (RENDERER_DIR / "node_modules" / "remotion").exists():
        raise RenderError(f"renderer deps missing; run `vh setup` (npm install in {RENDERER_DIR})")
    npx = shutil.which("npx")
    if not npx:
        raise RenderError("npx not found; install Node.js 20+")
    return [npx, "--no-install", "remotion"]


def write_props(props: dict, project: Path) -> Path:
    path = project / "out" / "props.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(props))
    return path


def preview(project: Path) -> None:
    project = project.resolve()
    props = project / "out" / "props.json"
    if not props.is_file():
        raise RenderError("out/props.json not found; run `vh build` or `vh render` for this project first")
    cli = RENDERER_DIR / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
    if not cli.is_file():
        raise RenderError(f"renderer deps missing; run `vh setup` (npm install in {RENDERER_DIR})")
    node = shutil.which("node")
    if not node:
        raise RenderError("node not found; install Node.js 20+")
    cmd = [
        node,
        "--require",
        str((RENDERER_DIR / "studio-loopback.cjs").resolve()),
        str(cli.resolve()),
        "studio",
        "src/index.ts",
        "--force-new",
        f"--props={props}",
        f"--public-dir={project}",
    ]
    if subprocess.run(cmd, cwd=RENDERER_DIR).returncode != 0:
        raise RenderError("remotion studio failed (see output above)")


def render(
    tl: Timeline,
    project: Path,
    out: Path,
    *,
    preview: bool = False,
    master: bool = True,
    concurrency: int | None = None,
) -> Path:
    tl, theme, words, show = _render_inputs(tl, project)
    for w in lint_timeline(tl):
        print(f"warning: {w}")
    props = write_props(_resolve_props(tl, project, theme, words, show), project)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = out.with_name(out.stem + ".raw.mp4") if master else out
    cmd = [
        *_npx(),
        "render",
        "src/index.ts",
        "Main",
        str(raw.resolve()),
        f"--props={props.resolve()}",
        f"--public-dir={project.resolve()}",
        "--codec=h264",
        "--audio-codec=aac",
        "--audio-bitrate=256k",
        f"--crf={23 if preview else 16}",
        "--log=error",
    ]
    if preview:
        cmd += ["--scale=0.5", "--jpeg-quality=70"]
    if concurrency:
        cmd.append(f"--concurrency={concurrency}")
    proc = subprocess.run(cmd, cwd=RENDERER_DIR, env={**os.environ, "BROWSER": "none"})
    if proc.returncode != 0:
        raise RenderError("remotion render failed (see output above)")
    if master:
        master_audio(raw, out)
        raw.unlink(missing_ok=True)
    return out


def master_audio(src: Path, out: Path, target: float = -14.0) -> Path:
    """Normalize to platform loudness (-14 LUFS, -1 dBTP); video stream is copied.

    When the true peak leaves room, a plain gain hits the target exactly. Otherwise loudnorm limits peaks; it
    attenuates inputs shorter than its 3 s window instead of normalizing them, so the audio is padded with
    silence (gated out of the measurement) to 3 s and trimmed back afterwards.
    """
    m = loudness(src)
    if not m or m["integrated_lufs"] < -60:
        shutil.copy2(src, out)
        return out
    gain = target - m["integrated_lufs"]
    if m["true_peak_db"] + gain <= -1:
        af = f"volume={gain:.2f}dB"
    else:
        af = (
            f"apad=whole_dur=3,"
            f"loudnorm=I={target}:TP=-1:LRA=11:measured_I={m['integrated_lufs']}:measured_TP={m['true_peak_db']}"
            f":measured_LRA={m['lra']}:linear=true,"
            f"atrim=end={media_duration(src):.3f}"
        )
    try:
        _encode_audio(src, out, af)
        if not af.startswith("volume"):
            # loudnorm's dynamic mode can drift a dB or two; trim the residual with a peak-safe gain.
            m = loudness(out)
            fix = min(target - m["integrated_lufs"], -1 - m["true_peak_db"]) if m else 0.0
            if abs(fix) > 0.3:
                fd, name = tempfile.mkstemp(suffix=out.suffix, dir=out.parent)
                os.close(fd)
                tmp = Path(name)
                try:
                    _encode_audio(out, tmp, f"volume={fix:.2f}dB")
                    shutil.copymode(out, tmp)
                    tmp.replace(out)
                finally:
                    tmp.unlink(missing_ok=True)
    except FFmpegError:
        shutil.copy2(src, out)
    return out


def _encode_audio(src: Path, out: Path, af: str) -> None:
    ffmpeg(
        "-i",
        str(src),
        "-c:v",
        "copy",
        "-af",
        af,
        "-ar",
        "48000",
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-movflags",
        "+faststart",
        str(out),
    )


def still(tl: Timeline, project: Path, at: float, out: Path) -> Path:
    data = resolve_props(tl, project)
    props = write_props(data, project)
    frame = min(round(at * tl.fps), data["durationInFrames"] - 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        *_npx(),
        "still",
        "src/index.ts",
        "Main",
        str(out.resolve()),
        f"--props={props.resolve()}",
        f"--public-dir={project.resolve()}",
        f"--frame={max(0, frame)}",
        "--log=error",
        "--scale=0.5",
    ]
    if subprocess.run(cmd, cwd=RENDERER_DIR).returncode != 0:
        raise RenderError("remotion still failed")
    return out


def voice_duration(tl: Timeline, project: Path) -> float | None:
    if tl.voiceover and (project / tl.voiceover.src).exists():
        return media_duration(project / tl.voiceover.src) + tl.voiceover.start
    return None
