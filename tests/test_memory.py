import json
import sqlite3
import subprocess
from contextlib import closing
from datetime import date

import numpy as np
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from vh import memory, memory_tiktok, paths
from vh.cli import app
from vh.memory import MemoryIndex, VideoRecord, load_records, write_record


def _video(**fields):
    return VideoRecord(
        id="songkran", title="Songkran: una guerra de agua", topic="Fiesta del agua", place="Bangkok", **fields
    )


def test_editable_record_round_trip_and_validation(tmp_path):
    record = _video(url="https://example.com/uno", date=date(2026, 4, 13), notes="Se pronuncia Songkran.")
    file = write_record(tmp_path, record)
    assert file.name == "songkran.json"
    assert "pronuncia Songkran" in file.read_text()
    assert load_records(tmp_path) == {"songkran": record}
    with pytest.raises(FileExistsError):
        write_record(tmp_path, record)
    with pytest.raises(ValidationError):
        VideoRecord(id="../songkran", title="Songkran")
    with pytest.raises(ValidationError):
        _video(url="xyz")
    (tmp_path / "wrong.json").write_text(file.read_text())
    with pytest.raises(ValueError, match="file name must match"):
        load_records(tmp_path)


def test_index_caches_vectors_and_refreshes_edited_and_deleted_records(tmp_path, monkeypatch):
    directory = tmp_path / "videos"
    db_path = tmp_path / "index.db"
    record = _video(description="Pistolas de plástico y ropa ligera.")
    file = write_record(directory, record)
    write_record(directory, VideoRecord(id="roma", title="El Coliseo de Roma"))
    index = MemoryIndex(directory, db_path=db_path, rebuild=True)
    assert index.search("pistolas plastico")[0].record.id == "songkran"
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT count(*) FROM vectors").fetchone() == (3,)

    with monkeypatch.context() as patch:
        original = memory._lexical_vectors
        calls = []

        def track(texts):
            calls.append(texts)
            return original(texts)

        patch.setattr(memory, "_lexical_vectors", track)
        assert MemoryIndex(directory, db_path=db_path).search("coliseo")[0].record.id == "roma"
        assert calls == [["coliseo"]]

    record.description = "Gafas protectoras"
    file.write_text(record.model_dump_json())
    (directory / "roma.json").unlink()
    refreshed = MemoryIndex(directory, db_path=db_path)
    assert not refreshed.search("pistolas plástico")
    assert not refreshed.search("Coliseo")
    assert refreshed.search("gafas protectoras")[0].record.id == "songkran"


def test_check_flags_near_duplicate_script_beats_not_comments(tmp_path):
    directory = tmp_path / "videos"
    write_record(
        directory,
        _video(
            hook="Bienvenidos a la batalla de agua más grande del mundo",
            facts=["Las festividades se celebran del 13 al 15 de abril", "La policía también se moja"],
            recurring_bits=["Último tiktok, disfruten"],
        ),
    )
    write_record(directory, VideoRecord(id="roma", title="Roma", facts=["El Coliseo es de Roma"]))
    index = MemoryIndex(directory, db_path=tmp_path / "index.db")
    repeats, related = index.check(
        """# Título
Bienvenidos a la guerra de agua más grande del mundo

Las festividades se celebran del 13 al 15 de abril
<!-- Nota para edición:
La policía también se moja
-->
"""
    )
    assert {repeat.kind for repeat in repeats} == {"hook", "fact"}
    assert len(repeats) == 2
    assert related[0].record.recurring_bits == ["Último tiktok, disfruten"]
    assert index.check("# Notes only\n> Info to verify")[0] == []


def test_check_flags_verbatim_multi_sentence_beats(tmp_path):
    hook = "¿Te atreves a probar escorpiones? El mercado nocturno abre a medianoche."
    fact = "El ferry cuesta diez baht. El último barco zarpa al atardecer."
    directory = tmp_path / "videos"
    write_record(directory, _video(hook=hook, facts=[fact]))
    index = MemoryIndex(directory, db_path=tmp_path / "index.db")
    wrapped_fact = fact.replace(". ", ".\n")
    draft = (
        "Hoy viajamos con poco equipaje. "
        f"{hook}\nPrimero pasamos por el hotel.\n"
        f"{wrapped_fact}\nPor la mañana visitamos el templo."
    )

    repeats, _ = index.check(draft)

    assert {(repeat.kind, repeat.draft) for repeat in repeats} == {("hook", hook), ("fact", fact)}


def test_check_joins_lines_hard_wrapped_inside_sentences(tmp_path):
    hook = (
        "Guisamos escorpiones crujientes, grillos picantes y larvas gigantes con chocolate. "
        "Vendedores nocturnos ofrecen seis dulces exóticos por monedas."
    )
    directory = tmp_path / "videos"
    write_record(directory, _video(hook=hook))
    index = MemoryIndex(directory, db_path=tmp_path / "index.db")

    repeats, _ = index.check(hook.replace("con chocolate", "con\nchocolate"))

    assert [(repeat.kind, repeat.draft) for repeat in repeats] == [("hook", hook)]


def test_check_does_not_combine_sentences_to_match_single_sentence_fact(tmp_path):
    directory = tmp_path / "videos"
    write_record(
        directory,
        _video(
            hook="¿Listos para una aventura? Acompáñame a esta laguna.",
            facts=["El mercado nocturno vende escorpiones crujientes."],
        ),
    )
    index = MemoryIndex(directory, db_path=tmp_path / "index.db")

    repeats, _ = index.check("Los escorpiones son crujientes. El mercado nocturno vende sombreros.")

    assert not repeats


def test_semantic_index_and_fallback(tmp_path, monkeypatch):
    directory = tmp_path / "videos"
    db_path = tmp_path / "index.db"
    write_record(directory, VideoRecord(id="seul", title="Escala en Seúl", hook="Por culpa de una ducha"))

    def embeddings(self, texts):
        return np.array([[1, 0] if "ducha" in text or "asearme" in text else [0, 1] for text in texts], dtype="float32")

    with monkeypatch.context() as patch:
        patch.setattr(memory._Embedder, "__init__", lambda *_: None)
        patch.setattr(memory._Embedder, "vectors", embeddings)
        assert MemoryIndex(directory, db_path=db_path, backend="semantic").backend == "semantic"
        index = MemoryIndex(directory, db_path=db_path)
        assert index.search("Por intentar asearme")[0].record.id == "seul"
        assert index.check("Por intentar asearme")[0][0].kind == "hook"

    original = memory._Embedder.__init__

    def unavailable(self, backend, cache_dir):
        if backend == "semantic":
            raise ImportError
        original(self, backend, cache_dir)

    monkeypatch.setattr(memory._Embedder, "__init__", unavailable)
    fallback = MemoryIndex(directory, db_path=db_path)
    assert fallback.backend == "lexical"
    assert "Semantic model unavailable" in fallback.warning
    assert fallback.search("Escala en Seul")[0].record.id == "seul"
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT backend FROM metadata").fetchone() == ("semantic",)


def test_cli_workflow_and_import_preserves_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "REPO_ROOT", tmp_path)
    monkeypatch.setenv("VH_DATA", str(tmp_path / "cache"))
    runner = CliRunner()
    url = "https://www.tiktok.com/@raul.guillen.h"
    entries = [
        {"id": "1234", "title": "Songkran", "description": "Fiesta del agua #Tailandia #Tailandia", "timestamp": 0},
        {"id": "5678", "title": "Ruta por Roma", "upload_date": "20260102"},
        {"id": "na"},
        {"id": "9012", "url": "https://www.tiktok.com/@another/video/9012"},
    ]

    def run(command, **kwargs):
        assert command[-3:] == ["--playlist-end", "3", url]
        assert "--skip-download" in command
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"entries": entries}))

    monkeypatch.setattr(memory_tiktok.subprocess, "run", run)
    result = runner.invoke(app, ["memory", "import-tiktok", url, "--limit", "3"])
    assert result.exit_code == 0, result.output
    assert "Imported 2 record(s)" in result.output
    records = load_records(memory.records_dir())
    assert records["1234"].tags == ["Tailandia"]
    assert records["1234"].date == date(1970, 1, 1)
    assert records["5678"].date == date(2026, 1, 2)
    assert not records["1234"].hook
    result = runner.invoke(app, ["memory", "add", "barcelona", "--title", "Barcelona"])
    assert result.exit_code == 0, result.output
    record = records["1234"]
    record.hook = "¡Nadie se salva de la guerra de agua!"
    record.recurring_bits = ["Último tiktok, disfruten"]
    (memory.records_dir() / "1234.json").write_text(record.model_dump_json())
    result = runner.invoke(app, ["memory", "import-tiktok", url, "--limit", "3"])
    assert "skipped 2 existing" in result.output
    result = runner.invoke(app, ["memory", "reindex"])
    assert "Indexed 3 video(s) (lexical)" in result.output
    result = runner.invoke(app, ["memory", "search", "fiesta del agua", "--limit", "1"])
    assert "Songkran [1234]" in result.output
    assert "Ruta por Roma" not in result.output
    draft = tmp_path / "idea.md"
    draft.write_text(record.hook)
    result = runner.invoke(app, ["memory", "check", str(draft)])
    assert result.exit_code == 0, result.output
    assert "Possible repeated hook" in result.output
    assert "Reusable recurring bit" in result.output
