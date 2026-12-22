"""Database backup, restore and retention operations (B2 — Storage).

These are operator functions, not API operations: the REST contract publishes none
of them. `backup_database` uses SQLite's online backup API to copy a consistent
snapshot of a live database; `restore_database` copies a backup into a temporary file,
checks it, and only then replaces the target; `prune_database` removes expired rows
from the retention policy described in docs/development/database.md.
"""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from backend import storage
from backend.migrations import SCHEMA_VERSION
from backend.models import (
    AssetRecord,
    IdempotencyRecord,
    JobOutputRecord,
    PrintJobRecord,
    PrintJobTrackingRecord,
    RenderJobRecord,
    TemplateRecord,
    TokenRecord,
)

DEFAULT_JOB_RETENTION_DAYS = 30
DEFAULT_ASSET_RETENTION_DAYS = 30
SIDECAR_SUFFIXES = ("-journal", "-shm", "-wal")
_ASSET_ID = re.compile(r"\bast_[A-Za-z0-9_-]+\b")


@dataclass(frozen=True)
class RetentionResult:
    """How many rows the retention pass removed, or would remove in a dry run."""

    render_jobs: int
    print_jobs: int
    job_outputs: int
    print_job_tracking: int
    expired_tokens: int
    expired_idempotency: int
    orphan_assets: int
    dry_run: bool

    def as_dict(self) -> dict[str, int | bool]:
        return asdict(self)


def _sqlite_path(value: str | Path, label: str) -> Path:
    text = str(value)
    if text == storage.DEFAULT_DATABASE or text.startswith("file:"):
        raise ValueError(f"{label} must be a filesystem path, not {text!r}")
    return Path(text).expanduser()


def _check_integrity(path: Path) -> int:
    """Check `path` is a sound SQLite database and answer its schema version."""

    try:
        with closing(sqlite3.connect(path)) as connection:
            rows = connection.execute("PRAGMA integrity_check").fetchall()
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.Error as error:
        raise ValueError(f"not a valid SQLite database: {path} ({error})") from error
    if rows != [("ok",)]:
        detail = rows[0][0] if rows else "no result"
        raise ValueError(f"SQLite integrity check failed for {path}: {detail}")
    return version


def _temporary_sibling(target: Path) -> Path:
    descriptor, name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    os.close(descriptor)
    return Path(name)


def backup_database(source: str | Path, target: str | Path) -> Path:
    """Write a consistent copy of `source` to `target` and answer `target`."""

    source_path = _sqlite_path(source, "source database")
    target_path = _sqlite_path(target, "backup path")
    if not source_path.is_file():
        raise FileNotFoundError(f"database does not exist: {source_path}")
    if target_path.exists():
        raise FileExistsError(f"backup already exists: {target_path}")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_sibling(target_path)
    try:
        with (
            closing(sqlite3.connect(source_path, timeout=30)) as source_connection,
            closing(sqlite3.connect(temporary)) as target_connection,
        ):
            source_connection.execute("PRAGMA busy_timeout = 30000")
            source_connection.backup(target_connection)
            target_connection.commit()
        _check_integrity(temporary)
        os.replace(temporary, target_path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return target_path


def restore_database(
    backup: str | Path, target: str | Path, *, force: bool = False
) -> Path:
    """Replace `target` with `backup` and answer `target`.

    The backup is verified before the target changes, and the target is replaced only
    after the restored copy passes the same check. An existing target needs `force`.
    Stop the service that uses the target before restoring over it.
    """

    backup_path = _sqlite_path(backup, "backup")
    target_path = _sqlite_path(target, "database path")
    if not backup_path.is_file():
        raise FileNotFoundError(f"backup does not exist: {backup_path}")
    if backup_path.resolve() == target_path.resolve():
        raise ValueError("the backup and the target database must be different files")
    if target_path.exists() and not force:
        raise FileExistsError(f"database already exists: {target_path} (use force to replace it)")
    version = _check_integrity(backup_path)
    if version > SCHEMA_VERSION:
        raise ValueError(
            f"backup schema version {version} is newer than this build supports "
            f"(version {SCHEMA_VERSION})"
        )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_sibling(target_path)
    try:
        with (
            closing(sqlite3.connect(backup_path)) as source_connection,
            closing(sqlite3.connect(temporary)) as target_connection,
        ):
            source_connection.backup(target_connection)
            target_connection.commit()
        _check_integrity(temporary)
        os.replace(temporary, target_path)
        for suffix in SIDECAR_SUFFIXES:
            Path(f"{target_path}{suffix}").unlink(missing_ok=True)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return target_path


def _stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _days(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _referenced_assets(session: Session) -> set[str]:
    """Asset ids named by any stored template or any active job."""

    referenced: set[str] = set()
    for document in session.scalars(select(TemplateRecord.document)).all():
        referenced.update(_ASSET_ID.findall(document))
    for record in (RenderJobRecord, PrintJobRecord):
        active_requests = session.scalars(
            select(record.request).where(record.status.notin_(storage.JOB_TERMINAL_STATUSES))
        ).all()
        for request in active_requests:
            referenced.update(_ASSET_ID.findall(request))
    return referenced


def _expired_job_ids(
    session: Session,
    record: type[RenderJobRecord] | type[PrintJobRecord],
    cutoff: str,
) -> list[str]:
    return list(
        session.scalars(
            select(record.id).where(
                record.status.in_(storage.JOB_TERMINAL_STATUSES),
                func.coalesce(record.completed_at, record.updated_at, record.created_at)
                < cutoff,
            )
        ).all()
    )


def _count_rows(session: Session, record: type[Any], condition: ColumnElement[bool]) -> int:
    return int(session.scalar(select(func.count()).select_from(record).where(condition)) or 0)


def prune_database(
    database: storage.Database,
    *,
    job_days: int = DEFAULT_JOB_RETENTION_DAYS,
    asset_days: int = DEFAULT_ASSET_RETENTION_DAYS,
    dry_run: bool = False,
    now: datetime | None = None,
) -> RetentionResult:
    """Apply the retention policy to `database`.

    Terminal render and print jobs older than `job_days` are removed, together with
    their output and printer-job rows. Expired tokens and expired idempotency records
    are removed. Assets older than `asset_days` that no stored template and no active
    job references are removed. Active jobs, referenced assets and recent rows stay.
    With `dry_run`, the counts are the rows that would be removed and nothing changes.
    """

    job_days = _days(job_days, "job_days")
    asset_days = _days(asset_days, "asset_days")
    moment = datetime.now(UTC) if now is None else now
    if moment.tzinfo is None:
        raise ValueError("now must include a timezone")
    moment = moment.astimezone(UTC)
    job_cutoff = _stamp(moment - timedelta(days=job_days))
    asset_cutoff = _stamp(moment - timedelta(days=asset_days))
    token_cutoff = _stamp(moment)
    idempotency_cutoff = _stamp(moment - storage.IDEMPOTENCY_WINDOW)

    with database.lock, database.session() as session:
        render_ids = _expired_job_ids(session, RenderJobRecord, job_cutoff)
        print_ids = _expired_job_ids(session, PrintJobRecord, job_cutoff)
        output_count = (
            _count_rows(session, JobOutputRecord, JobOutputRecord.job_id.in_(render_ids))
            if render_ids
            else 0
        )
        tracking_count = (
            _count_rows(
                session,
                PrintJobTrackingRecord,
                PrintJobTrackingRecord.job_id.in_(print_ids),
            )
            if print_ids
            else 0
        )
        token_condition = TokenRecord.expires_at < token_cutoff
        idempotency_condition = IdempotencyRecord.created_at < idempotency_cutoff
        token_count = _count_rows(session, TokenRecord, token_condition)
        idempotency_count = _count_rows(session, IdempotencyRecord, idempotency_condition)
        referenced = _referenced_assets(session)
        old_assets = session.scalars(
            select(AssetRecord.id).where(AssetRecord.created_at < asset_cutoff)
        ).all()
        orphan_ids = [asset_id for asset_id in old_assets if asset_id not in referenced]

        if not dry_run:
            if orphan_ids:
                session.execute(delete(AssetRecord).where(AssetRecord.id.in_(orphan_ids)))
            if render_ids:
                session.execute(
                    delete(JobOutputRecord).where(JobOutputRecord.job_id.in_(render_ids))
                )
                session.execute(
                    delete(RenderJobRecord).where(RenderJobRecord.id.in_(render_ids))
                )
            if print_ids:
                session.execute(
                    delete(PrintJobTrackingRecord).where(
                        PrintJobTrackingRecord.job_id.in_(print_ids)
                    )
                )
                session.execute(
                    delete(PrintJobRecord).where(PrintJobRecord.id.in_(print_ids))
                )
            session.execute(delete(TokenRecord).where(token_condition))
            session.execute(delete(IdempotencyRecord).where(idempotency_condition))
            session.commit()

    return RetentionResult(
        render_jobs=len(render_ids),
        print_jobs=len(print_ids),
        job_outputs=output_count,
        print_job_tracking=tracking_count,
        expired_tokens=token_count,
        expired_idempotency=idempotency_count,
        orphan_assets=len(orphan_ids),
        dry_run=dry_run,
    )


__all__ = [
    "DEFAULT_ASSET_RETENTION_DAYS",
    "DEFAULT_JOB_RETENTION_DAYS",
    "RetentionResult",
    "backup_database",
    "prune_database",
    "restore_database",
]
