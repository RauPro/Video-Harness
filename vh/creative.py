"""Preflight for agent-authored shorts; findings don't replace factual or rendered editorial review."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .catalog import Catalog
from .conform import resolve_insert_source
from .ffmpeg import FFmpegError, ProbeInfo, probe
from .ingest import IMAGE_EXTS
from .memory import MemoryIndex, index_path, records_dir
from .qa import safe_zone_warnings
from .render import shows_captions, voice_duration
from .styles import load_theme
from .timeline import (
    ImageInsert,
    Timeline,
    WordAnchor,
    lint_errors,
    load_caption_words,
    load_timeline,
    resolve_overlay_starts,
)
from .transcribe import narration_from_script

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NARRATION_TAIL = 0.3


class ManifestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Claim(ManifestModel):
    text: NonBlank
    status: Literal["verified", "review"]
    evidence: NonBlank | None = None


class RepeatReview(ManifestModel):
    record_id: NonBlank
    kind: Literal["hook", "fact"]
    reason: NonBlank


class CreativeManifest(ManifestModel):
    description: str
    narration: Literal["spoken", "silent"]
    claims: list[Claim]
    repeats_reviewed: list[RepeatReview] = Field(default_factory=list)
    blockers: list[NonBlank] = Field(default_factory=list)
    flat_2to1: list[NonBlank] = Field(default_factory=list)


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    blocking: bool = True


_ENDING = re.compile(r"\b(?:el\s+)?([\w.º°]+(?:[ -][\w.º°]+)?)\s+y último tiktok\b", re.I)
_FULL_ENDING = re.compile(r"\by último tiktok, disfruten 🍷🗿", re.I)
_UNITS = ("", "primero", "segundo", "tercero", "cuarto", "quinto", "sexto", "séptimo", "octavo", "noveno")
_TENS = ("", "décimo", "vigésimo", "trigésimo", "cuadragésimo", "quincuagésimo", "sexagésimo", "septuagésimo",
         "octogésimo", "nonagésimo")  # fmt: skip


def _fold(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c))


def _ordinal_token(match: re.Match[str]) -> int | None:
    token = _fold(match[1]).strip()
    # In published descriptions punctuation is sometimes missing before the ordinal. Try the suffix too.
    for part in (token, token.rsplit(" ", 1)[-1]):
        compact = part.replace(" ", "").replace("-", "")
        if numeric := re.fullmatch(r"(\d+)\.?[º°o]?", part):
            return int(numeric[1])
        for tens, prefix in enumerate(_TENS):
            for units, suffix in enumerate(_UNITS):
                if compact == _fold(prefix + suffix) and (tens or units):
                    return tens * 10 + units
                if units in (1, 3) and compact == _fold(prefix + suffix).removesuffix("o"):
                    return tens * 10 + units
    return None


_HISTORICAL = {
    "cuerto": 10,  # In the seed sequence, between Noveno and Onceavo.
    **dict(
        zip(
            (
                "onceavo",
                "doceavo",
                "treceavo",
                "catorceavo",
                "quinceavo",
                "dieciseisavos",
                "diecisieteavo",
                "dieciochoavo",
                "diecinueveavo",
            ),
            range(11, 20),
            strict=True,
        )
    ),
}


def ordinal_findings(description: str, published: Iterable[str]) -> list[Finding]:
    if not re.search(r"\by último tiktok\b", description, re.I):
        return []
    numbers = []
    for old in published:
        for match in _ENDING.finditer(old):
            number = _ordinal_token(match) or _HISTORICAL.get(_fold(match[1]).split()[-1])
            if number:
                numbers.append(number)
            else:
                return [Finding("ordinal", f"Review ambiguous published ending: {match[0]!r}")]
    if not numbers:
        return [Finding("ordinal", "No published ordinal found; confirm the series before opting in")]
    expected = max(numbers) + 1
    endings = list(_ENDING.finditer(description))
    if len(endings) != 1 or _ordinal_token(endings[0]) != expected or not _FULL_ENDING.search(description):
        return [Finding("ordinal", f"Use ordinal {expected} in '[ordinal] y último tiktok, disfruten 🍷🗿'")]
    return []


def _source_findings(tl: Timeline, project: Path, flat_2to1: list[str]) -> list[Finding]:
    findings = []
    inspected: dict[Path, ProbeInfo] = {}
    with closing(Catalog()) as catalog:
        for clip in tl.video:
            try:
                path = project / catalog.resolve(clip.source)
                if not path.is_file():
                    raise FileNotFoundError(clip.source)
            except (KeyError, FileNotFoundError):
                findings.append(Finding("missing-footage", f"{clip.id}: {clip.source} is unavailable"))
                continue
            if path.suffix.lower() == ".insv":
                findings.append(Finding("raw-insta360", f"{clip.id}: export raw footage in Insta360 Studio"))
                continue
            if clip.kind == "image" or path.suffix.lower() in IMAGE_EXTS:
                continue
            try:
                if path not in inspected:
                    inspected[path] = probe(path)
            except FFmpegError as exc:
                findings.append(Finding("invalid-footage", f"{clip.id}: {exc}"))
                continue
            info = inspected[path]
            if not info.has_video or clip.sourceIn + clip.duration * clip.speed > info.duration + 1 / tl.fps:
                findings.append(Finding("invalid-footage", f"{clip.id}: source lacks video for the requested range"))
            if info.orientation == "equirect" and clip.reframe is None and clip.id not in flat_2to1:
                findings.append(Finding("reframe", f"{clip.id}: a 2:1 video needs a reframe or confirmed flat framing"))
            elif clip.reframe is not None and info.orientation != "equirect":
                findings.append(Finding("reframe", f"{clip.id}: reframe expects an exported 2:1 video"))
        for overlay in tl.overlays:
            if isinstance(overlay, ImageInsert):
                try:
                    resolve_insert_source(overlay, project, catalog)
                except (KeyError, FileNotFoundError):
                    findings.append(Finding("missing-insert", f"imageInsert source {overlay.src!r} is unavailable"))
    return findings


def check_project(project: Path) -> list[Finding]:
    manifest = CreativeManifest.model_validate_json((project / "creative.json").read_text(encoding="utf-8"))
    script = (project / "script.md").read_text(encoding="utf-8")
    spoken = narration_from_script(script)
    tl = load_timeline(project / "timeline.json")
    theme = load_theme(tl.style)
    show = shows_captions(tl, theme)
    findings = []
    try:
        words = load_caption_words(tl, project, required=show)
    except FileNotFoundError as exc:
        words = []
        findings.append(Finding("missing-captions", f"{exc.args[0]} is required when captions are enabled"))
    resolved = resolve_overlay_starts(tl, project, words=words)
    duration = resolved.computed_duration()
    findings.extend(Finding("timeline", error) for error in lint_errors(resolved))
    findings.extend(Finding("editorial-review", reason) for reason in manifest.blockers)
    findings.extend(_source_findings(tl, project, manifest.flat_2to1))
    has_hook = any(
        overlay.type in ("kineticText", "priceStamp", "questionCard")
        and (getattr(overlay, "text", "") or getattr(overlay, "amount", "")).strip()
        and min(overlay.end, duration, 2) - overlay.start >= 0.7 - 1e-9
        for overlay in resolved.overlays
    )
    if not has_hook:
        findings.append(Finding("hook", "Show a text/price hook for at least 0.7 s within the first 2 s"))
    max_shot = theme["pacing"]["maxShotSeconds"]
    for clip in tl.video:
        if clip.duration > max_shot + 1 / tl.fps:
            findings.append(Finding("shot-pacing", f"{clip.id}: {clip.duration:g}s exceeds the {max_shot:g}s budget"))
    if tl.video and duration / len(tl.video) > theme["pacing"]["avgShotSeconds"]:
        findings.append(Finding("avg-pacing", "Average shot exceeds the style target; inspect rhythm", blocking=False))
    findings.extend(Finding("safe-zone", warning) for warning in safe_zone_warnings(resolved))
    if tl.format == "vertical" and tl.captions and show:
        if (tl.captions.position or theme["captions"]["position"]) == "bottom":
            findings.append(Finding("safe-zone", "Captions use the bottom TikTok UI zone"))
    if bool(spoken) != (manifest.narration == "spoken"):
        findings.append(Finding("narration", "script.md spoken text does not match the declared narration mode"))
    if spoken and words:
        caption_end = max(word["endMs"] for word in words) / 1000
        if caption_end + NARRATION_TAIL > duration + 1 / tl.fps:
            findings.append(
                Finding(
                    "narration-timing", f"Leave {NARRATION_TAIL:g}s after the last caption word at {caption_end:.2f}s"
                )
            )
    elif spoken:
        try:
            timed_end = voice_duration(tl, project)
        except FFmpegError as exc:
            findings.append(Finding("narration-timing", f"Could not measure the voiceover: {exc}"))
        else:
            if timed_end is not None:
                if timed_end > duration + 1 / tl.fps:
                    findings.append(Finding("narration-timing", f"Narration ends at {timed_end:.2f}s after the cut"))
            elif len(spoken.split()) > math.ceil(duration * 150 / 60):
                findings.append(
                    Finding("word-budget", "Draft exceeds 150 words/minute; time the take and trim or extend")
                )
    if manifest.narration == "spoken":
        for overlay in tl.overlays:
            if overlay.type == "priceStamp" and not isinstance(overlay.start, WordAnchor):
                findings.append(Finding("price-anchor", f"Anchor spoken price {overlay.amount!r} to a caption word"))
    for claim in manifest.claims:
        if claim.status != "verified" or not claim.evidence:
            findings.append(Finding("fact-review", f"Needs dated/scoped evidence: {claim.text}"))
    directory = records_dir()
    memory = MemoryIndex(directory, db_path=index_path(directory).with_suffix(".creative.db"), backend="lexical")
    repeats, _ = memory.check(script)
    reviewed = {(repeat.record_id, repeat.kind) for repeat in manifest.repeats_reviewed}
    for repeat in repeats:
        if (repeat.record.id, repeat.kind) not in reviewed:
            findings.append(
                Finding("repeat-review", f"Possible repeated {repeat.kind} [{repeat.record.id}]: {repeat.draft}")
            )
    findings.extend(ordinal_findings(manifest.description, (record.description for record in memory.records.values())))
    return findings
