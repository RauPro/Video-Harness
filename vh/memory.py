"""Editable creative memory records and their disposable local vector index."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date as Date
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError

from . import paths
from .transcribe import narration_from_script

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
INDEX_VERSION = 1
Backend = Literal["lexical", "semantic"]
_STOP_WORDS = frozenset(
    "a al con de del el en es la las lo los o para por que se un una y the an and for in of on or to".split()
)


class VideoRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    url: HttpUrl | None = None
    date: Date | None = None
    title: str = Field(min_length=1)
    topic: str = ""
    place: str = ""
    description: str = ""
    hook: str = ""
    facts: list[str] = Field(default_factory=list)
    jokes: list[str] = Field(default_factory=list)
    punchlines: list[str] = Field(default_factory=list)
    recurring_bits: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    notes: str = ""


def records_dir() -> Path:
    return paths.REPO_ROOT / "memory" / "videos"


def index_path(directory: Path) -> Path:
    key = hashlib.sha256(str(directory.resolve()).encode()).hexdigest()[:16]
    return paths.data_dir() / f"memory-{key}.db"


def load_records(directory: Path) -> dict[str, VideoRecord]:
    records = {}
    for path in sorted(directory.glob("*.json")):
        try:
            record = VideoRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise ValueError(f"{path}: {exc}") from exc
        if path.stem != record.id:
            raise ValueError(f"{path}: file name must match record ID {record.id!r}")
        records[record.id] = record
    return records


def write_record(directory: Path, record: VideoRecord) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record.id}.json"
    with path.open("x", encoding="utf-8") as file:
        file.write(record.model_dump_json(indent=2) + "\n")
    return path


def _lexical_vectors(texts: Sequence[str]) -> np.ndarray:
    vectors = np.zeros((len(texts), 4096), dtype=np.float32)
    for vector, text in zip(vectors, texts, strict=True):
        normalized = unicodedata.normalize("NFKD", text.casefold())
        normalized = "".join(c for c in normalized if not unicodedata.combining(c))
        terms = re.findall(r"[^\W_]+", normalized)
        for term in set(terms) - _STOP_WORDS:
            features = [(f"w:{term}", 2.0)]
            if len(term) >= 4:
                features += [(f"g:{term[i : i + 3]}", 0.5) for i in range(len(term) - 2)]
            for feature, weight in features:
                digest = hashlib.blake2b(feature.encode(), digest_size=4).digest()
                slot = int.from_bytes(digest, "little")
                vector[slot % len(vector)] += weight if slot & 4096 else -weight
    return vectors


class _Embedder:
    def __init__(self, backend: Backend, cache_dir: Path):
        self.model = None
        if backend == "semantic":
            from fastembed import TextEmbedding

            self.model = TextEmbedding(MODEL, cache_dir=str(cache_dir))

    def vectors(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, 0), dtype=np.float32)
        vectors = (
            np.array(list(self.model.embed(list(texts))), dtype=np.float32) if self.model else _lexical_vectors(texts)
        )
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms > 0, norms, 1)


@dataclass(frozen=True)
class _Entry:
    video_id: str
    kind: str
    text: str


def _segments(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def _sentences(text: str) -> list[str]:
    return [sentence for paragraph in re.split(r"\n\s*\n", text) for sentence in _segments(" ".join(paragraph.split()))]


def _entries(records: Sequence[VideoRecord]) -> list[_Entry]:
    return [
        _Entry(record.id, kind, value)
        for record in records
        for kind, values in (
            ("context", [" ".join(filter(None, [record.title, record.topic, record.place, *record.tags]))]),
            ("context", _segments(record.description) + _segments(record.notes)),
            ("hook", [record.hook]),
            ("fact", record.facts),
            ("joke", record.jokes),
            ("punchline", record.punchlines),
            ("recurring bit", record.recurring_bits),
        )
        for value in values
        if value
    ]


@dataclass(frozen=True)
class Match:
    record: VideoRecord
    score: float


@dataclass(frozen=True)
class Repeat:
    record: VideoRecord
    kind: str
    original: str
    draft: str
    score: float


class MemoryIndex:
    def __init__(
        self, directory: Path, *, db_path: Path | None = None, backend: Backend | None = None, rebuild: bool = False
    ):
        self.records = load_records(directory)
        db_path = db_path or index_path(directory)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.warning = ""
        with closing(sqlite3.connect(db_path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY, backend TEXT, signature TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS vectors (video_id TEXT, kind TEXT, text TEXT, vector BLOB)")
            saved = db.execute("SELECT backend, signature FROM metadata WHERE id = 1").fetchone()
            requested = backend or ("semantic" if saved and saved[0] == "semantic" else "lexical")
            self.backend: Backend = requested
            try:
                self._embedder = _Embedder(requested, db_path.parent / "memory-models")
            except Exception as exc:
                if requested != "semantic":
                    raise
                self.warning = (
                    f"Semantic model unavailable ({type(exc).__name__}); using lexical matching. "
                    "Run with `uv run --with fastembed vh memory …` and ensure the model can download."
                )
                self.backend = "lexical"
                self._embedder = _Embedder("lexical", db_path.parent / "memory-models")
            signature = self._signature(directory)
            if not rebuild and saved == (self.backend, signature):
                rows = db.execute("SELECT video_id, kind, text, vector FROM vectors ORDER BY rowid").fetchall()
                self._entries = [_Entry(video_id, kind, value) for video_id, kind, value, _ in rows]
                self._vectors = np.array([np.frombuffer(row[3], dtype=np.float32) for row in rows])
            else:
                self._entries = _entries(list(self.records.values()))
                self._vectors = self._embedder.vectors([entry.text for entry in self._entries])
                if not self.warning or rebuild:
                    with db:
                        db.execute("DELETE FROM vectors")
                        db.executemany(
                            "INSERT INTO vectors VALUES (?, ?, ?, ?)",
                            (
                                (entry.video_id, entry.kind, entry.text, vector.tobytes())
                                for entry, vector in zip(self._entries, self._vectors, strict=True)
                            ),
                        )
                        db.execute(
                            "REPLACE INTO metadata VALUES (1, ?, ?)",
                            (self.backend, signature),
                        )

    def _signature(self, directory: Path) -> str:
        payload = json.dumps(
            [
                INDEX_VERSION,
                str(directory.resolve()),
                MODEL if self.backend == "semantic" else None,
                [record.model_dump(mode="json") for record in self.records.values()],
            ]
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def _scores(self, queries: list[str], entry_indices: list[int] | None = None) -> np.ndarray:
        vectors = self._vectors if entry_indices is None else self._vectors[entry_indices]
        if not queries or not len(vectors):
            return np.zeros((len(queries), len(vectors)))
        return self._embedder.vectors(queries) @ vectors.T

    def _rank(self, scores: np.ndarray, limit: int) -> list[Match]:
        by_video: dict[str, float] = {}
        for entry, score in zip(self._entries, scores, strict=True):
            if score > (0.40 if self.backend == "semantic" else 0.15):
                by_video[entry.video_id] = max(by_video.get(entry.video_id, 0), float(score))
        ranked = sorted(by_video.items(), key=lambda item: (-item[1], item[0]))[:limit]
        return [Match(self.records[video_id], score) for video_id, score in ranked]

    def search(self, query: str, limit: int = 5) -> list[Match]:
        return self._rank(self._scores([query])[0], limit) if query.strip() else []

    def check(self, draft: str, *, threshold: float | None = None, limit: int = 5) -> tuple[list[Repeat], list[Match]]:
        sentences = _sentences(narration_from_script(draft, preserve_lines=True))
        if not sentences or not self._entries:
            return [], []
        singles = list(dict.fromkeys(sentences))
        single_scores = self._scores(singles)
        related_scores = single_scores.max(axis=0)
        by_sentence_count: dict[int, list[int]] = {}
        for i, entry in enumerate(self._entries):
            if entry.kind in ("hook", "fact"):
                length = len(_sentences(entry.text))
                if 0 < length <= len(sentences):
                    by_sentence_count.setdefault(length, []).append(i)

        threshold = threshold if threshold is not None else (0.82 if self.backend == "semantic" else 0.76)
        repeats = []
        for length, indices in by_sentence_count.items():
            if length == 1:
                queries, scores = singles, single_scores[:, indices]
            else:
                queries = list(
                    dict.fromkeys(
                        " ".join(sentences[start : start + length]) for start in range(len(sentences) - length + 1)
                    )
                )
                scores = self._scores(queries, indices)
                related_scores[indices] = np.maximum(related_scores[indices], scores.max(axis=0))
            for column, i in enumerate(indices):
                best = int(scores[:, column].argmax())
                score = float(scores[best, column])
                if score >= threshold:
                    entry = self._entries[i]
                    repeats.append(Repeat(self.records[entry.video_id], entry.kind, entry.text, queries[best], score))
        return sorted(repeats, key=lambda repeat: -repeat.score), self._rank(related_scores, limit)
