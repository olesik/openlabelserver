"""SQLAlchemy models of the tables the stored resources live in (B2 — Storage).

The row shape is the one API §7.1 and §8.3 to §8.7 publish: a catalogs row is only the
identity, the domain document and the two timestamps, an asset row adds the metadata
OpenAPI's `Asset` schema names beside its bytes, and a render job row keeps the
submission §8.7 accepted and the status it has reached. `backend/storage.py` creates
these tables in SQLite and is the only code that reads or writes them, so the models
are the storage layer's schema rather than a second description of the API.

A catalog keeps one table per resource type instead of one table with a `kind` column,
because the `templates`, `stocks` and `calibrations` tables an existing
`OPENLABEL_DATABASE` already holds stay readable without a migration. Their rows have
the same four columns, which `CatalogRecord` declares once.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Integer, LargeBinary, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """The metadata every table of the storage layer is created from."""


class CatalogRecord(Base):
    """One catalog row: the identity, the domain document and its §7.1 timestamps.

    The document is the JSON text the client submitted, stored as text rather than as
    a database-native type so a row reads back exactly as it was written.
    """

    __abstract__ = True

    id: Mapped[str] = mapped_column(String, primary_key=True)
    document: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String, nullable=True)


class TemplateRecord(CatalogRecord):
    """The `templates` catalog (API §8.3)."""

    __tablename__ = "templates"


class StockRecord(CatalogRecord):
    """The `stocks` catalog (API §8.4)."""

    __tablename__ = "stocks"


class CalibrationRecord(CatalogRecord):
    """The `calibrations` catalog (API §8.5)."""

    __tablename__ = "calibrations"


class AssetRecord(Base):
    """The `assets` table: a file with the metadata API §8.6 publishes about it.

    The bytes are stored as uploaded, and the size and digest are computed from those
    same bytes, so a row cannot describe something other than what it serves.
    """

    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    content_type: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class RenderJobRecord(Base):
    """The `render_jobs` table: an accepted submission and the status it reached.

    §5.5's `error` is JSON text of the failure detail, present only once a job fails,
    and `completed_at` is the moment a terminal status was stored. The rendered file
    is not a member of this row: `JobOutputRecord` holds it, so reading a job never
    reads a file.
    """

    __tablename__ = "render_jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    request: Mapped[str] = mapped_column(Text, nullable=False)
    progress: Mapped[int] = mapped_column(Integer, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String, nullable=True)
    completed_at: Mapped[str | None] = mapped_column(String, nullable=True)


class IdempotencyRecord(Base):
    """The `idempotency` table: which response each §10 key already answered.

    A row records a fingerprint of the request body and the id the response named, not
    the response itself, so a replay is rebuilt from the resource that exists.
    """

    __tablename__ = "idempotency"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    resource_id: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class TokenRecord(Base):
    """The `tokens` table: the access tokens API §4.3 issued (API §4.3).

    A token is stored rather than signed, so a restart keeps the tokens a deployment
    issued and revoking one is deleting its row; the principal it names is configured,
    so the roles a token admits stay in the configuration. The refresh token is the
    pair's second half and is single-use.
    """

    __tablename__ = "tokens"

    token: Mapped[str] = mapped_column(String, primary_key=True)
    principal_id: Mapped[str] = mapped_column(String, nullable=False)
    refresh_token: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    expires_at: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class ApiKeyRecord(Base):
    """The `api_keys` table: the keys API §4.4 issued, as their digest.

    The raw key is the creation response's own and is never stored, so a row cannot
    hand back a secret nobody was meant to read twice; the prefix is the part of the
    key the listing shows to identify it.
    """

    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    principal_id: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    prefix: Mapped[str] = mapped_column(String, nullable=False)
    secret_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    last_used_at: Mapped[str | None] = mapped_column(String, nullable=True)


class PrintJobRecord(Base):
    """The `print_jobs` table: an accepted print submission and the status it reached.

    It has the row shape of `render_jobs` — the submission, the progress, the §5.5
    failure and the timestamps — because a print job is the same kind of record with a
    different lifecycle (API §8.8) and the two resources publish the same members.
    """

    __tablename__ = "print_jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    request: Mapped[str] = mapped_column(Text, nullable=False)
    progress: Mapped[int] = mapped_column(Integer, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String, nullable=True)
    completed_at: Mapped[str | None] = mapped_column(String, nullable=True)


class PrintJobTrackingRecord(Base):
    """The `print_job_tracking` table: the scheduler job a print job became (API §8.8).

    The printer's job id is the scheduler's, and §8.8 publishes no field for it, so it
    is kept beside the job rather than in its row: the resource cannot expose it by
    accident, and a database an earlier version wrote gains the table without a
    migration.
    """

    __tablename__ = "print_job_tracking"

    job_id: Mapped[str] = mapped_column(String, primary_key=True)
    printer_job_id: Mapped[int] = mapped_column(Integer, nullable=False)


class JobOutputRecord(Base):
    """The `job_outputs` table: the rendered file a completed job serves (API §8.7).

    The file is its own row rather than a column of the job, so a database an earlier
    version wrote gains the table without a migration and a job list, which never
    serves a file, does not read one. A job has at most one output, because only a
    `completed` job keeps one and a terminal status is final.
    """

    __tablename__ = "job_outputs"

    job_id: Mapped[str] = mapped_column(String, primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class PrinterRecord(Base):
    """The `printers` table: the printers the API treats as discovered (API §8.9).

    Discovery is the Printing subsystem's (CUPS/IPP), so this table is where a
    discovered printer and the capabilities it published are recorded. Which printers
    are in it is what decides §5.4's `printer-not-found`; the columns beside the
    identity carry what the `Printer` resource publishes, and `capabilities` is the
    `PrinterCapabilities` document as the mapper produced it, kept as text so a row
    reads back exactly as it was written.
    """

    __tablename__ = "printers"

    identifier: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    connection: Mapped[str | None] = mapped_column(String, nullable=True)
    make_and_model: Mapped[str | None] = mapped_column(String, nullable=True)
    is_accepting_jobs: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    capabilities: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str | None] = mapped_column(String, nullable=True)
