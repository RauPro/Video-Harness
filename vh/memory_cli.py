from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from .memory import Backend, Match, MemoryIndex, VideoRecord, records_dir, write_record

app = typer.Typer(help="Remember past videos, find similar ideas and check drafts.", no_args_is_help=True)
Limit = Annotated[int, typer.Option(min=1)]


def _error(exc: Exception) -> NoReturn:
    typer.echo(f"error: {exc}", err=True)
    raise typer.Exit(1)


def _index(*, backend: Backend | None = None, rebuild: bool = False) -> MemoryIndex:
    try:
        index = MemoryIndex(records_dir(), backend=backend, rebuild=rebuild)
    except (OSError, ValueError) as exc:
        _error(exc)
    if index.warning:
        typer.echo(index.warning, err=True)
    return index


def _print_matches(matches: list[Match]) -> None:
    for match in matches:
        record = match.record
        typer.echo(f"{match.score:.2f}  {record.title} [{record.id}]")
        details = " · ".join(filter(None, [str(record.date or ""), record.topic, record.place]))
        if details:
            typer.echo(f"      {details}")
        if record.url:
            typer.echo(f"      {record.url}")
        if record.hook:
            typer.echo(f"      Hook: {record.hook}")
        typer.echo(f"      {records_dir() / (record.id + '.json')}")


@app.command()
def add(
    video_id: Annotated[str, typer.Argument(help="Short unique ID used as the record file name.")],
    title: Annotated[str, typer.Option(help="Published title or a short working title.")],
    url: Annotated[str | None, typer.Option(help="Public video URL.")] = None,
) -> None:
    """Create an editable record without overwriting an existing one."""
    try:
        record = VideoRecord.model_validate({"id": video_id, "title": title, "url": url})
        path = write_record(records_dir(), record)
    except (OSError, ValueError) as exc:
        _error(exc)
    typer.echo(f"Created {path}; edit it to add the video's creative details.")


@app.command("import-tiktok")
def import_tiktok(
    url: Annotated[str, typer.Argument(help="Public TikTok channel URL (https://www.tiktok.com/@handle).")],
    limit: Annotated[int | None, typer.Option(min=1, help="Maximum number of listed videos to inspect.")] = None,
) -> None:
    """Import public listing metadata without overwriting curated records."""
    from .memory_tiktok import import_tiktok as run

    try:
        added, skipped = run(url, records_dir(), limit=limit)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        _error(exc)
    typer.echo(
        f"Imported {added} record(s); skipped {skipped} existing. Fill in creative fields after reviewing clips."
    )


@app.command()
def reindex(
    semantic: Annotated[bool, typer.Option(help="Use the optional multilingual embedding model.")] = False,
) -> None:
    """Rebuild the local vector index from the editable record files."""
    index = _index(backend="semantic" if semantic else "lexical", rebuild=True)
    typer.echo(f"Indexed {len(index.records)} video(s) ({index.backend}).")


@app.command()
def search(query: Annotated[str, typer.Argument(help="A topic, idea or excerpt.")], limit: Limit = 5) -> None:
    """Find similar past videos and their editable sources."""
    index = _index()
    matches = index.search(query, limit)
    if matches:
        typer.echo(f"Similar past videos ({index.backend}):")
        _print_matches(matches)
    else:
        typer.echo("No similar past videos found." if index.records else "No past videos in memory.")


@app.command()
def check(
    draft: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, readable=True, help="Draft script or idea file.")
    ],
    threshold: Annotated[
        float | None, typer.Option(min=0.0, max=1.0, help="Minimum cosine score for a repeated hook or fact.")
    ] = None,
    limit: Limit = 5,
) -> None:
    """Flag likely repeated hooks and facts; suggest reusable creative bits."""
    index = _index()
    if not index.records:
        typer.echo("No past videos in memory.")
        return
    try:
        text = draft.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        _error(exc)
    repeats, matches = index.check(text, threshold=threshold, limit=limit)
    typer.echo(f"Creative memory check ({index.backend}):")
    if repeats:
        for repeat in repeats:
            typer.echo(
                f"Possible repeated {repeat.kind} ({repeat.score:.2f}) — {repeat.record.title} [{repeat.record.id}]"
            )
            typer.echo(f"  Past:  {repeat.original}")
            typer.echo(f"  Draft: {repeat.draft}")
    else:
        typer.echo("No repeated hooks or facts flagged.")
    if matches:
        typer.echo("Related videos:")
        _print_matches(matches)
    seen = set()
    for match in matches:
        record = match.record
        for label, values in (
            ("Recurring bit", record.recurring_bits),
            ("Joke", record.jokes),
            ("Punchline", record.punchlines),
        ):
            for text in values:
                if (label, text) not in seen:
                    typer.echo(f"Reusable {label.lower()} [{record.id}]: {text}")
                    seen.add((label, text))
