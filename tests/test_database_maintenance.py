"""Tests for database backup, restore, retention and the maintenance CLI."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import maintenance, migrations, storage  # noqa: E402


def _set_times(path: Path, statements: list[tuple[str, tuple[object, ...]]]) -> None:
    with closing(sqlite3.connect(path)) as connection:
        for statement, parameters in statements:
            connection.execute(statement, parameters)
        connection.commit()


def _row_ids(path: Path, table: str, column: str = "id") -> list[str]:
    with closing(sqlite3.connect(path)) as connection:
        return [row[0] for row in connection.execute(f"SELECT {column} FROM {table}")]


def _cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "database.py"), *arguments],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_backup_and_restore_round_trip_a_database(tmp_path: Path) -> None:
    source = tmp_path / "catalog.sqlite"
    backup = tmp_path / "backups" / "catalog.sqlite"
    original = storage.Database(source)
    original.store("templates", "template").insert("tpl", {"id": "tpl", "name": "Label"})
    original.assets().insert("ast_logo", "logo", "image/png", b"png")

    assert maintenance.backup_database(source, backup) == backup
    assert backup.is_file()
    restored_original = storage.Database(backup)
    assert restored_original.store("templates", "template").get("tpl") is not None
    assert restored_original.assets().get("ast_logo") is not None

    original.store("templates", "template").delete("tpl")
    original.store("templates", "template").insert("new", {"id": "new", "name": "New"})
    original.engine.dispose()

    assert maintenance.restore_database(backup, source, force=True) == source
    restored = storage.Database(source)
    assert restored.store("templates", "template").get("tpl") is not None
    assert restored.store("templates", "template").get("new") is None
    assert restored.assets().get("ast_logo") is not None


def test_backup_and_restore_refuse_overwrites_and_invalid_backups(tmp_path: Path) -> None:
    source = tmp_path / "catalog.sqlite"
    backup = tmp_path / "catalog.backup.sqlite"
    storage.Database(source).store("templates", "template").insert(
        "tpl", {"id": "tpl", "name": "Label"}
    )
    maintenance.backup_database(source, backup)

    with pytest.raises(FileExistsError, match="already exists"):
        maintenance.backup_database(source, backup)
    with pytest.raises(FileNotFoundError, match="does not exist"):
        maintenance.backup_database(tmp_path / "missing.sqlite", tmp_path / "out.sqlite")
    with pytest.raises(FileExistsError, match="use force"):
        maintenance.restore_database(backup, source)

    invalid = tmp_path / "not-a-database.sqlite"
    invalid.write_text("not sqlite", encoding="utf-8")
    with pytest.raises(ValueError, match="not a valid SQLite database"):
        maintenance.restore_database(invalid, tmp_path / "new.sqlite")
    assert not (tmp_path / "new.sqlite").exists()

    newer = tmp_path / "newer.sqlite"
    with closing(sqlite3.connect(newer)) as connection:
        connection.execute(f"PRAGMA user_version = {migrations.SCHEMA_VERSION + 1}")
        connection.commit()
    with pytest.raises(ValueError, match="newer than this build supports"):
        maintenance.restore_database(newer, tmp_path / "newer-target.sqlite")


def test_prune_database_removes_only_expired_rows(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    database = storage.Database(path)
    old = "2026-01-01T00:00:00.000000Z"
    recent = "2026-05-25T00:00:00.000000Z"
    newer = "2026-05-31T23:00:00.000000Z"

    database.store("templates", "template").insert(
        "tpl",
        {
            "id": "tpl",
            "name": "Label",
            "assets": [{"id": "logo", "source": "/v1/assets/ast_used/content"}],
        },
    )
    for asset_id in ("ast_used", "ast_pending", "ast_orphan_old", "ast_orphan_recent"):
        database.assets().insert(asset_id, asset_id, "image/png", asset_id.encode())

    render_jobs = database.jobs()
    render_jobs.insert("rnd_old", {"template_id": "tpl", "output": {"format": "pdf", "dpi": 300}})
    render_jobs.transition("rnd_old", "processing")
    render_jobs.transition("rnd_old", "completed", output=b"old-output")
    render_jobs.insert("rnd_recent", {"template_id": "tpl", "output": {"format": "pdf", "dpi": 300}})
    render_jobs.transition("rnd_recent", "processing")
    render_jobs.transition("rnd_recent", "completed", output=b"recent-output")
    render_jobs.insert(
        "rnd_active",
        {
            "document": {
                "id": "active",
                "name": "Active",
                "assets": [{"id": "pending", "source": "/v1/assets/ast_pending/content"}],
            },
            "output": {"format": "pdf", "dpi": 300},
        },
    )

    print_jobs = database.print_jobs()
    print_jobs.insert(
        "prt_old", {"template_id": "tpl", "printer_id": "printer-1", "copies": 1}
    )
    print_jobs.transition("prt_old", "rendering")
    print_jobs.transition("prt_old", "printing")
    print_jobs.identify("prt_old", 42)
    print_jobs.transition("prt_old", "completed")
    print_jobs.insert(
        "prt_active", {"template_id": "tpl", "printer_id": "printer-1", "copies": 1}
    )

    expired_token = database.tokens().issue("prn_owner").token
    live_token = database.tokens().issue("prn_owner").token
    database.idempotency().record("old-key", "fp", "ast_used")
    database.idempotency().record("recent-key", "fp", "ast_used")

    _set_times(
        path,
        [
            ("UPDATE assets SET created_at = ? WHERE id = 'ast_orphan_recent'", (recent,)),
            ("UPDATE assets SET created_at = ? WHERE id != 'ast_orphan_recent'", (old,)),
            (
                "UPDATE render_jobs SET created_at = ?, updated_at = ?, completed_at = ?"
                " WHERE id = 'rnd_old'",
                (old, old, old),
            ),
            (
                "UPDATE render_jobs SET created_at = ?, updated_at = ?, completed_at = ?"
                " WHERE id = 'rnd_recent'",
                (old, recent, recent),
            ),
            ("UPDATE render_jobs SET created_at = ? WHERE id = 'rnd_active'", (old,)),
            (
                "UPDATE print_jobs SET created_at = ?, updated_at = ?, completed_at = ?"
                " WHERE id = 'prt_old'",
                (old, old, old),
            ),
            ("UPDATE print_jobs SET created_at = ? WHERE id = 'prt_active'", (old,)),
            ("UPDATE tokens SET expires_at = ? WHERE token = ?", ("2026-05-01T00:00:00.000000Z", expired_token)),
            ("UPDATE idempotency SET created_at = ? WHERE key = 'old-key'", (old,)),
            ("UPDATE idempotency SET created_at = ? WHERE key = 'recent-key'", (newer,)),
        ],
    )

    result = maintenance.prune_database(
        database, job_days=30, asset_days=30, now=datetime(2026, 6, 1, tzinfo=UTC)
    )

    assert result.as_dict() == {
        "dry_run": False,
        "expired_idempotency": 1,
        "expired_tokens": 1,
        "job_outputs": 1,
        "orphan_assets": 1,
        "print_job_tracking": 1,
        "print_jobs": 1,
        "render_jobs": 1,
    }
    assert set(_row_ids(path, "render_jobs")) == {"rnd_recent", "rnd_active"}
    assert _row_ids(path, "job_outputs", "job_id") == ["rnd_recent"]
    assert _row_ids(path, "print_jobs") == ["prt_active"]
    assert _row_ids(path, "print_job_tracking", "job_id") == []
    assert set(_row_ids(path, "assets")) == {"ast_used", "ast_pending", "ast_orphan_recent"}
    assert _row_ids(path, "tokens", "token") == [live_token]
    assert _row_ids(path, "idempotency", "key") == ["recent-key"]


def test_prune_database_dry_run_reports_without_deleting(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    database = storage.Database(path)
    database.jobs().insert("rnd_old", {"template_id": "tpl", "output": {"format": "pdf", "dpi": 300}})
    database.jobs().transition("rnd_old", "processing")
    database.jobs().transition("rnd_old", "completed", output=b"old-output")
    database.assets().insert("ast_old", "old", "image/png", b"old")
    old = "2026-01-01T00:00:00.000000Z"
    _set_times(
        path,
        [
            (
                "UPDATE render_jobs SET created_at = ?, updated_at = ?, completed_at = ?"
                " WHERE id = 'rnd_old'",
                (old, old, old),
            ),
            ("UPDATE assets SET created_at = ? WHERE id = 'ast_old'", (old,)),
        ],
    )

    result = maintenance.prune_database(
        database, dry_run=True, now=datetime(2026, 6, 1, tzinfo=UTC)
    )

    assert result.dry_run is True
    assert result.render_jobs == 1
    assert result.job_outputs == 1
    assert result.orphan_assets == 1
    assert _row_ids(path, "render_jobs") == ["rnd_old"]
    assert _row_ids(path, "job_outputs", "job_id") == ["rnd_old"]
    assert _row_ids(path, "assets") == ["ast_old"]


def test_database_cli_runs_migrate_backup_prune_and_restore(tmp_path: Path) -> None:
    database = tmp_path / "legacy.sqlite"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute(
            "CREATE TABLE templates (id TEXT PRIMARY KEY, document TEXT NOT NULL,"
            " created_at TEXT NOT NULL, updated_at TEXT)"
        )
        connection.execute(
            "INSERT INTO templates (id, document, created_at, updated_at)"
            " VALUES ('legacy', '{\"id\": \"legacy\", \"name\": \"Legacy\"}',"
            " '2026-01-01T00:00:00.000000Z', NULL)"
        )
        connection.commit()

    migrated = _cli("migrate", str(database))
    assert migrated.returncode == 0, migrated.stderr
    assert json.loads(migrated.stdout) == {"schema_version": migrations.SCHEMA_VERSION}

    backup = tmp_path / "legacy.backup.sqlite"
    backed_up = _cli("backup", str(database), str(backup))
    assert backed_up.returncode == 0, backed_up.stderr
    assert json.loads(backed_up.stdout) == {"backup": str(backup)}

    pruned = _cli("prune", str(database), "--dry-run")
    assert pruned.returncode == 0, pruned.stderr
    assert json.loads(pruned.stdout)["dry_run"] is True

    restored = _cli("restore", str(backup), str(database), "--force")
    assert restored.returncode == 0, restored.stderr
    assert json.loads(restored.stdout) == {"database": str(database)}

    missing = _cli("prune", str(tmp_path / "missing.sqlite"))
    assert missing.returncode == 1
    assert "database does not exist" in missing.stderr
