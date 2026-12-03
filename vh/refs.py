"""Research YouTube references and compare them with the local footage catalog."""

from __future__ import annotations

import json
import math
import re
import subprocess
import unicodedata
from collections import Counter
from contextlib import closing
from datetime import UTC, date, datetime
from hashlib import sha256
from html import escape
from itertools import islice
from pathlib import Path

from .catalog import Catalog
from .style_analyze import analyze, fetch, reference_json, require_ytdlp
from .transcribe import normalize_word

VIDEO_ID = re.compile(r"[\w-]{11}", re.ASCII)
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SHORTS_MAX_SECONDS = 90
COVERAGE_METHOD = (
    "Heuristic: percent of distinct idea/title/transcript queries with at least one catalog full-text match "
    "to an available local clip (excluding raw Insta360 and clips rated below 3, except unrated clips)."
)
COLUMNS = (
    "Reference",
    "Virality /100",
    "Views/day",
    "Engagement",
    "Views/follower",
    "Cuts/min",
    "Coverage (heuristic)",
)
STOP_WORDS = frozenset(
    (
        "antes aqui bien cada como con contra cual cuando donde desde despues dice dije ella ellos entonces era eres "
        "esta estas este estos eso esos esto fue fuera habia hace hacen hacer hacia hasta hay hola hoy inicia les "
        "lleva los las mas menos meta mia mientras mismo muy nada nos nuestro otra otro para parece parte pero podeis "
        "porque por puede puedes pues que quien quiero sea ser sera siempre sino sobre solo sus tambien tanto tiene "
        "tienen toda todas todo todos tras tres tus una uno unos unas vamos van veces ver vez video videos vlog "
        "youtuber short shorts tiktok youtube viral like follow subscribete suscribete suscribir canal cuenta "
        "gente mundo about after also and are before been but can could did does doing each "
        "for from got had has have here how "
        "into its just like look looks make more most much not now only other out over really see she some than that "
        "the their them then there these they thing this those through too very want was watch well were what when "
        "where which who will with would you your"
    ).split()
)


def idea_slug(idea: str, name: str = "") -> str:
    if name:
        if not SLUG.fullmatch(name):
            raise ValueError("name must be a lowercase slug (e.g. comida-callejera)")
        if len(name) > 100:
            raise ValueError("name must be at most 100 characters")
        return name
    normalized = " ".join(unicodedata.normalize("NFC", idea).split())
    slug = "-".join(re.findall(r"[a-z0-9]+", "_".join(_tokens(normalized)))) or "idea"
    digest = sha256(normalized.encode()).hexdigest()[:12]
    return f"{slug[:87].rstrip('-')}-{digest}"


def _number(value: object) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return float(value) if 0 <= value and math.isfinite(value) else None


def _uploaded(metadata: dict) -> date | None:
    raw = metadata.get("upload_date")
    if isinstance(raw, str) and re.fullmatch(r"[0-9]{8}", raw):
        try:
            return datetime.strptime(raw, "%Y%m%d").date()
        except ValueError:
            pass
    timestamp = _number(metadata.get("timestamp"))
    if timestamp is not None:
        try:
            return datetime.fromtimestamp(timestamp, tz=UTC).date()
        except (ValueError, OSError, OverflowError):
            pass
    return None


def score_virality(metadata: dict, *, today: date | None = None) -> tuple[float, dict]:
    """Score 0–100: 50% views/day, 25% engagement, 25% views per follower.

    Each component is log1p(value * scale) / log1p(cap * scale), capped at 1.
    The caps are 100k views/day, 20% engagement (scaled as percent), and 10 views
    per follower. Missing components earn zero points; raw counts and unavailable
    ratios (null) distinguish missing data from observed zeros.
    """
    today = today or datetime.now(UTC).date()
    counts = {
        field: _number(metadata.get(field))
        for field in ("view_count", "like_count", "comment_count", "channel_follower_count")
    }
    views, likes, comments, followers = counts.values()
    uploaded = _uploaded(metadata)
    age = max(1, (today - uploaded).days) if uploaded else None
    views_per_day = views / age if views is not None and age else None
    engagement = (
        ((likes or 0) + (comments or 0)) / views if views and (likes is not None or comments is not None) else None
    )
    outlier_ratio = views / followers if views is not None and followers else None

    def component(value: float | None, cap: float, scale: float = 1) -> float:
        return math.log1p(min(value or 0, cap) * scale) / math.log1p(cap * scale)

    score = (
        50 * component(views_per_day, 100_000)
        + 25 * component(engagement, 0.2, 100)
        + 25 * component(outlier_ratio, 10)
    )
    metrics = {
        **counts,
        "upload_date": uploaded.isoformat() if uploaded else None,
        "age_days": age,
        "views_per_day": views_per_day,
        "engagement": engagement,
        "outlier_ratio": outlier_ratio,
    }
    return round(score, 2), metrics


def _metadata(binary: str, target: str, *options: str) -> list[dict]:
    process = subprocess.run(
        [
            binary,
            "--ignore-config",
            "--dump-json",
            "--skip-download",
            "--socket-timeout",
            "15",
            "--retries",
            "0",
            "--extractor-retries",
            "0",
            *options,
            "--",
            target,
        ],  # fmt: skip
        capture_output=True,
        text=True,
    )
    if process.returncode:
        raise RuntimeError(process.stderr.strip() or f"yt-dlp exited with code {process.returncode}")
    entries = []
    for line in process.stdout.splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as e:
            raise RuntimeError("yt-dlp returned invalid metadata JSON") from e
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def search_youtube(idea: str, *, limit: int = 10, shorts: bool = True) -> list[dict]:
    binary = require_ytdlp()
    query = f"{idea} #shorts" if shorts else idea
    flat = _metadata(binary, f"ytsearch{limit}:{query}", "--flat-playlist")
    seen = set()
    results = []
    today = datetime.now(UTC).date()
    for entry in flat:
        video_id = entry.get("id")
        if not isinstance(video_id, str) or not VIDEO_ID.fullmatch(video_id) or video_id in seen:
            continue
        seen.add(video_id)
        url = f"https://www.youtube.com/watch?v={video_id}"
        errors = []
        try:
            full = next((item for item in _metadata(binary, url, "--no-playlist") if item.get("id") == video_id), None)
            if full is None:
                raise RuntimeError("yt-dlp returned no matching video metadata")
            entry = {**entry, **{key: value for key, value in full.items() if value is not None}}
        except RuntimeError as e:
            errors.append(f"Metadata: {e}")
        duration = _number(entry.get("duration"))
        if shorts and duration is not None and duration > SHORTS_MAX_SECONDS:
            continue
        score, metrics = score_virality(entry, today=today)
        results.append(
            {
                "id": video_id,
                "url": url,
                "title": entry.get("title") or video_id,
                "channel": entry.get("channel") or entry.get("uploader"),
                "duration": duration,
                "score": score,
                "metrics": metrics,
                "analysis": None,
                "analysis_error": None,
                "coverage": None,
                "errors": errors,
            }
        )
    return sorted(results, key=lambda result: -result["score"])


def _analyze_reference(result: dict, out_dir: Path) -> dict:
    folder = out_dir / result["id"]
    return analyze(fetch(result["url"], folder), folder, transcribe=True)


def _tokens(text: str) -> list[str]:
    return [normalize_word(token) for token in re.findall(r"[^\W_]+", text)]


def catalog_coverage(catalog: Catalog, idea: str, title: str, transcript: str) -> dict:
    queries = [idea] if _tokens(idea) else []
    seen = {" ".join(_tokens(idea))}
    for text in (title, transcript):
        terms = Counter(
            token for token in _tokens(text) if token.isalpha() and len(token) >= 4 and token not in STOP_WORDS
        )
        for term, _ in terms.most_common(4):
            if term not in seen:
                queries.append(term)
                seen.add(term)
    matches = []
    for query in queries:
        available_ids = (
            clip.id
            for clip in catalog.search(query, limit=-1)
            if not (clip.rating and clip.rating < 3) and clip.kind != "insv_raw" and Path(clip.path).is_file()
        )
        matches.append({"query": query, "clip_ids": list(islice(available_ids, 5))})
    hits = sum(bool(match["clip_ids"]) for match in matches)
    return {
        "heuristic": True,
        "score": round(100 * hits / len(queries), 2) if queries else 0,
        "matched_queries": hits,
        "total_queries": len(queries),
        "matched_clip_ids": list(dict.fromkeys(clip_id for match in matches for clip_id in match["clip_ids"])),
        "queries": matches,
    }


def summary_row(result: dict) -> tuple[str, ...]:
    metrics = result["metrics"]
    analysis = result["analysis"]
    coverage = result["coverage"]
    views, engagement, outlier = (metrics[key] for key in ("views_per_day", "engagement", "outlier_ratio"))
    return (
        result["title"],
        f"{result['score']:.2f}",
        f"{views:,.1f}" if views is not None else "—",
        f"{engagement:.1%}" if engagement is not None else "—",
        f"{outlier:.2f}×" if outlier is not None else "—",
        f"{analysis['cuts_per_minute']:.1f}" if analysis else "—",
        f"{coverage['score']:.1f}%" if coverage else "—",
    )


def _markdown_label(value: str) -> str:
    value = escape(" ".join(value.split()), quote=False)
    return re.sub(r"([\\|\[\]])", r"\\\1", value)


def _write_reports(out_dir: Path, idea: str, results: list[dict], *, shorts: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"idea": idea, "shorts": shorts, "coverage_method": COVERAGE_METHOD, "results": results}
    (out_dir / "refs.json").write_text(reference_json(report) + "\n", encoding="utf-8")
    lines = [
        f"# References: {_markdown_label(idea)}",
        "",
        "Virality is a relative research signal, not a forecast. Missing metrics add no points.",
        COVERAGE_METHOD,
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "| " + " | ".join("---" for _ in COLUMNS) + " |",
    ]
    for result in results:
        title, *metrics = summary_row(result)
        lines.append("| " + " | ".join([f"[{_markdown_label(title)}]({result['url']})", *metrics]) + " |")
    if not results:
        lines.extend(["", "No matching videos found."])
    errors = [(result["id"], error) for result in results for error in result["errors"]]
    if errors:
        lines.extend(
            ["", "## Unavailable data", "", *[f"- {video}: {_markdown_label(error)}" for video, error in errors]]
        )
    (out_dir / "refs.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def research(idea: str, out_dir: Path, *, limit: int = 10, analyze_count: int = 3, shorts: bool = True) -> list[dict]:
    if not idea.strip():
        raise ValueError("idea cannot be blank")
    results = search_youtube(idea.strip(), limit=limit, shorts=shorts)
    if analyze_count and results:
        with closing(Catalog()) as catalog:
            for result in results[:analyze_count]:
                try:
                    analysis = _analyze_reference(result, out_dir)
                except Exception as e:
                    result["analysis_error"] = f"{type(e).__name__}: {e}"
                    result["errors"].append(f"Analysis: {result['analysis_error']}")
                    continue
                result["analysis"] = analysis
                result["coverage"] = catalog_coverage(catalog, idea, result["title"], analysis["transcript"])
    _write_reports(out_dir, idea, results, shorts=shorts)
    return results
