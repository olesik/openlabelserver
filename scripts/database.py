#!/usr/bin/env python3
"""Back up, restore, migrate and prune the OpenLabelServer SQLite database."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import maintenance, storage  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Back up, restore, migrate and prune the SQLite database."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    backup = commands.add_parser("backup", help="copy a database with SQLite backup")
    backup.add_argument("database", help="database file to copy")
    backup.add_argument("output", help="backup file to create")

    restore = commands.add_parser("restore", help="replace a database with a backup")
    restore.add_argument("backup", help="backup file to restore")
    restore.add_argument("database", help="database file to replace")
    restore.add_argument(
        "--force", action="store_true", help="replace the database if it already exists"
    )

    migrate = commands.add_parser("migrate", help="apply schema migrations to a database")
    migrate.add_argument("database", help="database file to migrate")

    prune = commands.add_parser("prune", help="remove rows past the retention policy")
    prune.add_argument("database", help="database file to prune")
    prune.add_argument(
        "--job-days",
        type=int,
        default=maintenance.DEFAULT_JOB_RETENTION_DAYS,
        help="remove finished jobs older than this many days",
    )
    prune.add_argument(
        "--asset-days",
        type=int,
        default=maintenance.DEFAULT_ASSET_RETENTION_DAYS,
        help="remove unreferenced assets older than this many days",
    )
    prune.add_argument(
        "--dry-run", action="store_true", help="report counts without deleting rows"
    )
    return parser


def _existing_database(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"database does not exist: {path}")
    return path


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        if arguments.command == "backup":
            path = maintenance.backup_database(arguments.database, arguments.output)
            print(json.dumps({"backup": str(path)}, sort_keys=True))
        elif arguments.command == "restore":
            path = maintenance.restore_database(
                arguments.backup, arguments.database, force=arguments.force
            )
            print(json.dumps({"database": str(path)}, sort_keys=True))
        elif arguments.command == "migrate":
            path = _existing_database(arguments.database)
            database = storage.Database(path)
            print(json.dumps({"schema_version": database.schema_version}, sort_keys=True))
        elif arguments.command == "prune":
            path = _existing_database(arguments.database)
            database = storage.Database(path)
            result = maintenance.prune_database(
                database,
                job_days=arguments.job_days,
                asset_days=arguments.asset_days,
                dry_run=arguments.dry_run,
            )
            print(json.dumps(result.as_dict(), sort_keys=True))
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
