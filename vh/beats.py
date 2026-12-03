"""Detect musical transients and section changes from mono PCM."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Literal, get_args

import numpy as np
from pydantic import Field

from .ffmpeg import FFmpegError, require
from .timeline import Model, Timeline, VideoClip

Kind = Literal["beat", "onset", "bump"]
KINDS = get_args(Kind)
SAMPLE_RATE = 22050
HOP = 220
WINDOW = 1024
STEP = HOP / SAMPLE_RATE
MIN_SHOT = 0.25


class Event(Model):
    time: float = Field(ge=0, allow_inf_nan=False)
    strength: float = Field(ge=0, le=1)
    kind: Kind


class BeatMap(Model):
    tempo: float | None = Field(None, gt=0, allow_inf_nan=False)
    events: list[Event] = Field(default_factory=list)


def _decode(path: Path) -> np.ndarray:
    result = subprocess.run(
        [
            require("ffmpeg"),
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-f",
            "f32le",
            "-",
        ],  # fmt: skip
        capture_output=True,
    )
    if result.returncode:
        raise FFmpegError(result.stderr.decode(errors="replace").strip())
    return np.frombuffer(result.stdout, dtype="<f4")


def _features(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    padded = np.pad(samples, (WINDOW // 2, WINDOW // 2))
    frames = np.lib.stride_tricks.sliding_window_view(padded, WINDOW)[::HOP]
    window = np.hanning(WINDOW)
    bands = np.searchsorted(np.fft.rfftfreq(WINDOW, 1 / SAMPLE_RATE), [0, 150, 500, 2000, 5000])
    flux = np.zeros(len(frames))
    energies = np.empty((len(frames), len(bands)))
    previous = np.zeros(WINDOW // 2 + 1)
    for start in range(0, len(frames), 2048):
        spectrum = np.abs(np.fft.rfft(frames[start : start + 2048] * window))
        compressed = np.log1p(spectrum)
        flux[start : start + len(spectrum)] = np.maximum(
            0, np.diff(compressed, axis=0, prepend=previous[None, :])
        ).mean(axis=1)
        energies[start : start + len(spectrum)] = np.add.reduceat(spectrum**2, bands, axis=1) / (
            WINDOW * (window**2).sum()
        )
        previous = compressed[-1]
    return flux, energies


def _peaks(signal: np.ndarray, threshold: float, spacing: float) -> list[int]:
    if len(signal) < 3:
        return []
    candidates = (
        np.flatnonzero((signal[1:-1] >= threshold) & (signal[1:-1] > signal[:-2]) & (signal[1:-1] >= signal[2:])) + 1
    )
    blocked = np.zeros(len(signal), dtype=bool)
    distance = round(spacing / STEP)
    peaks = []
    for i in sorted(candidates, key=lambda i: (-signal[i], i)):
        if not blocked[i]:
            peaks.append(int(i))
            blocked[max(0, i - distance) : i + distance + 1] = True
    return sorted(peaks)


def _grid(flux: np.ndarray, peaks: list[int], duration: float) -> tuple[float | None, list[Event]]:
    if len(peaks) < 4:
        return None, []
    pulse = np.zeros_like(flux)
    pulse[peaks] = np.sqrt(flux[peaks] / max(flux[peaks]))
    pulse = np.convolve(pulse, [0.25, 0.5, 1, 0.5, 0.25], mode="same")
    low = round(60 / (200 * STEP))
    high = min(round(60 / (60 * STEP)), len(flux) // 3)
    if high < low:
        return None, []
    energy = pulse @ pulse
    scores = {lag: float(pulse[:-lag] @ pulse[lag:]) / energy for lag in range(low - 1, high + 2)}
    lag = max(range(low, high + 1), key=scores.__getitem__)
    if scores[lag] < 0.25:
        return None, []
    left, mid, right = scores[lag - 1], scores[lag], scores[lag + 1]
    curvature = left - 2 * mid + right
    period = (lag + (0.5 * (left - right) / curvature if curvature < 0 and mid >= max(left, right) else 0)) * STEP
    weights = flux[peaks]
    phase_vector = np.sum(weights * np.exp(2j * np.pi * np.asarray(peaks) * STEP / period))
    if abs(phase_vector) < 0.25 * weights.sum():
        return None, []
    phase = float(np.angle(phase_vector) * period / (2 * np.pi)) % period
    if phase > period - STEP:
        phase = 0.0
    scale = max(weights)
    beats = []
    for time in np.arange(phase, duration, period):
        center = round(time / STEP)
        attack = flux[max(0, center - 3) : center + 4].max(initial=0)
        beats.append(Event(time=round(float(time), 4), strength=min(1.0, max(mid, float(attack / scale))), kind="beat"))
    return round(60 / period, 1), beats


def _bumps(energies: np.ndarray) -> np.ndarray:
    window = round(0.5 / STEP)
    novelty = np.zeros(len(energies))
    if len(energies) <= 2 * window:
        return novelty
    cumulative = np.vstack((np.zeros(energies.shape[1]), energies.cumsum(axis=0)))
    centers = np.arange(window, len(energies) - window)
    before = (cumulative[centers] - cumulative[centers - window]) / window
    after = (cumulative[centers + window] - cumulative[centers]) / window
    before_total, after_total = before.sum(axis=1), after.sum(axis=1)
    floor = max(float(energies.sum(axis=1).max()) * 1e-4, 1e-10)
    level = np.abs(10 * np.log10((after_total + floor) / (before_total + floor)))
    shape = np.abs(after / (after_total[:, None] + floor) - before / (before_total[:, None] + floor))
    audible = np.minimum(before_total, after_total) >= floor
    novelty[centers] = np.maximum(level / 6, np.where(audible, shape.sum(axis=1) / 0.7, 0))
    return novelty


def analyze(path: Path, timeline: Timeline | None = None, *, duration: float | None = None) -> BeatMap:
    samples = _decode(path)
    offset = 0.0
    if timeline is not None and timeline.music is not None:
        music = timeline.music
        fps = timeline.fps
        source_frame = math.floor(music.sourceIn * fps + 0.5)
        if source_frame < 0:
            raise ValueError("music.sourceIn cannot be negative")
        offset = math.floor(music.start * fps + 0.5) / fps
        samples = samples[round(source_frame * SAMPLE_RATE / fps) :]
    if len(samples) < WINDOW:
        return BeatMap()
    length = len(samples) / SAMPLE_RATE
    flux, energies = _features(samples)
    peaks = _peaks(flux, max(1e-5, float(np.median(flux)) * 2.5, float(flux.max()) * 0.08), 0.075)
    tempo, events = _grid(flux, peaks, length)
    events.extend(Event(time=i * STEP, strength=float(flux[i] / flux.max()), kind="onset") for i in peaks)
    novelty = _bumps(energies)
    events.extend(
        Event(time=i * STEP, strength=min(1.0, float(novelty[i] / 3)), kind="bump")
        for i in _peaks(novelty, max(0.85, float(np.median(novelty)) * 2), 0.8)
    )
    if timeline is not None and duration is not None and events:
        cycles = range(max(0, math.ceil((duration - offset) / length)))
        timed = (
            e.model_copy(update={"time": offset + cycle * length + e.time})
            for cycle in cycles
            for e in events
            if e.time < length
        )
        events = [e for e in timed if 0 <= e.time and round(e.time, 4) < duration]
    for event in events:
        event.time = round(event.time, 4)
        event.strength = round(event.strength, 4)
    return BeatMap(tempo=tempo, events=sorted(events, key=lambda event: (event.time, event.kind)))


def _retime(clip: VideoClip, start: float, end: float) -> VideoClip | None:
    duration = end - start
    if duration < min(MIN_SHOT, clip.duration) - 1e-9:
        return None
    delta = start - clip.start
    source_in = clip.sourceIn if clip.kind == "image" else clip.sourceIn + delta * clip.speed
    if source_in < -1e-9:
        return None
    punches = [round(p - delta, 9) for p in clip.punchIns]
    if any(not 0 <= p < duration for p in punches):
        return None
    return clip.model_copy(
        update={
            "start": start,
            "duration": duration,
            "sourceIn": max(0.0, source_in),
            "punchIns": punches,
            "src": None,
            "srcIn": None,
        }
    )


def snap_boundaries(
    timeline: Timeline,
    beats: BeatMap,
    *,
    tolerance: float = 0.25,
    kinds: frozenset[Kind] = frozenset({"bump", "beat"}),
    phrase_edges: tuple[float, ...] = (),
) -> tuple[Timeline, list[tuple[str, str, float, Event]]]:
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be finite and non-negative")
    ordered = sorted(timeline.video, key=lambda clip: clip.start)
    events = [event for event in beats.events if event.kind in kinds]
    updated: dict[str, VideoClip] = {}
    changes = []
    for left, right in zip(ordered, ordered[1:], strict=False):
        if abs(left.end - right.start) > 1 / timeline.fps + 1e-9:
            raise ValueError(f"{left.id} and {right.id} are not contiguous; fix the timeline before snapping")
        before = right.start
        anchor = min(phrase_edges, key=lambda t: abs(t - before), default=before)
        if abs(anchor - before) > tolerance:
            anchor = before
        nearby = sorted(
            (
                event
                for event in events
                if abs(event.time - before) <= tolerance + 1e-9 and abs(event.time - anchor) <= tolerance + 1e-9
            ),
            key=lambda event: (event.kind != "bump", abs(event.time - before), -event.strength, event.time),
        )
        current_left = updated.get(left.id, left)
        for event in nearby:
            if math.isclose(event.time, before, rel_tol=0, abs_tol=1e-9):
                break
            a = _retime(current_left, current_left.start, event.time)
            b = _retime(right, event.time, right.end)
            if a is None or b is None:
                continue
            updated.update({left.id: a, right.id: b})
            changes.append((left.id, right.id, before, event))
            break
    return timeline.model_copy(update={"video": [updated.get(clip.id, clip) for clip in timeline.video]}), changes
