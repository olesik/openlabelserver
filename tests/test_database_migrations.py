"""Tests for schema versioning and migrations (B2 — Storage)."""

from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import migrations, storage  # noqa: E402

LEGACY_TEMPLATES = """
CREATE TABLE templates (
    id TEXT PRIMARY KEY,
    document TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT
)
"""


def _user_version(path: Path) -> int:
    with closing(sqlite3.connect(path)) as connection:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


def test_a_new_database_records_the_current_schema_version(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    database = storage.Database(path)

    assert database.schema_version == migrations.SCHEMA_VERSION
    assert _user_version(path) == migrations.SCHEMA_VERSION


def test_an_unversioned_database_migrates_and_keeps_its_rows(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    document = {"metadata": {"id": "legacy-label", "name": "Legacy label"}}
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(LEGACY_TEMPLATES)
        connection.execute(
            "INSERT INTO templates (id, document, created_at, updated_at)"
            " VALUES (?, ?, ?, ?)",
            ("legacy-label", json.dumps(document), "2026-01-01T00:00:00.000000Z", None),
        )
        connection.commit()

    database = storage.Database(path)
    assert database.schema_version == migrations.SCHEMA_VERSION
    assert _user_version(path) == migrations.SCHEMA_VERSION

    stored = database.store("templates", "template").get("legacy-label")
    assert stored is not None
    assert stored.document == document
    with closing(sqlite3.connect(path)) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert {"templates", "assets", "render_jobs", "print_jobs", "printers"} <= tables


def test_opening_a_migrated_database_again_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    first = storage.Database(path)
    first.store("templates", "template").insert("tpl", {"id": "tpl", "name": "Label"})

    second = storage.Database(path)

    assert second.schema_version == migrations.SCHEMA_VERSION
    assert second.store("templates", "template").get("tpl") is not None


def test_a_database_newer_than_this_build_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(f"PRAGMA user_version = {migrations.SCHEMA_VERSION + 1}")
        connection.commit()

    with pytest.raises(RuntimeError, match="schema version"):
        storage.Database(path)
