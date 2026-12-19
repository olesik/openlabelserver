"""SQLite storage for the stored resources (API Spec §7.1, §8.3 to §8.7).

`Database` owns the SQLite file the API's catalogs live in, opens it through the
forward-only migrations in `backend/migrations.py`, and holds the tables the SQLAlchemy
models `backend/models.py` declares (B2 — Storage). `DocumentStore` is one
catalog of that file: templates, stocks and calibration profiles are each a catalog of
domain documents, keyed by the identity API §9.3 normalizes. `AssetStore` is the
`assets` table of the same file: an asset is a file rather than a domain document, so
its row carries the bytes and the metadata OpenAPI's `Asset` schema publishes instead.
`IdempotencyStore` is the `idempotency` table, which remembers the response each API
§10 key already answered. A database rather than a process-local dictionary is what
lets a stored resource outlive the process that created it: `create_app` takes the path
and `OPENLABEL_DATABASE` supplies it in a deployment. With neither, the database is
process-local (`:memory:`), which is a configuration default rather than a durability
claim.

A domain document's row is only the identity, the document and the two §7.1
timestamps. `object` is derived, because the catalog is the resource type (API §7.2).
A render job is neither a document nor a file: `JobStore` keeps the submission API
§8.7 accepted, the status it has reached and the §5.5 error of a failure. The file a
completed job serves is the `job_outputs` table's row, beside the job rather than in
it, so reading a job never reads a file. A print job is the same record under the
§8.8 lifecycle, so one store serves both tables, and `PrinterStore` is the `printers`
table: the printers the Printing subsystem's
discovery reported, which is the set a print job's `printer_id` has to name.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import URL, Engine, create_engine, delete, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend import auth, migrations
from backend.models import (
    ApiKeyRecord,
    AssetRecord,
    CalibrationRecord,
    CatalogRecord,
    IdempotencyRecord,
    JobOutputRecord,
    PrintJobRecord,
    PrintJobTrackingRecord,
    PrinterRecord,
    RenderJobRecord,
    StockRecord,
    TemplateRecord,
    TokenRecord,
)

if TYPE_CHECKING:
    from printing.discovery import DiscoveredQueue

# The database path setting CHECKLIST.md's Persistence section plans.
DATABASE_ENV = "OPENLABEL_DATABASE"
DEFAULT_DATABASE = ":memory:"

# API §10: a duplicated key replays the original response for a day, and is free after.
IDEMPOTENCY_WINDOW = timedelta(hours=24)

# API §8.3 to §8.5: one catalog per resource type, so one model per table. The table a
# store serves is fixed here rather than looked up from the request, because the catalog
# a resource belongs to is the resource type (API §7.2).
_CATALOGS: dict[str, type[CatalogRecord]] = {
    "templates": TemplateRecord,
    "stocks": StockRecord,
    "calibrations": CalibrationRecord,
}

# API §8.7 and §8.8: a job starts `queued` and moves forward only — a queued job cannot
# skip to a result and a terminal status is final. Each table's transitions are the
# whole lifecycle its resource publishes, so they are the only place a status can come
# from.
JOB_QUEUED = "queued"
JOB_TERMINAL_STATUSES = ("completed", "failed", "cancelled")


@dataclass(frozen=True)
class JobLifecycle:
    """One job table's shape: its row, the resource type it publishes and its states.

    Both job tables have the same columns, so they share a store; what differs is the
    lifecycle a job moves through and the submission fields the resource publishes
    back, and those are the members here.
    """

    record: type[RenderJobRecord] | type[PrintJobRecord]
    kind: str
    transitions: dict[str, tuple[str, ...]]
    published: tuple[str, ...]
    # The table holding the scheduler's id for a job, where the lifecycle has one.
    tracking: type[PrintJobTrackingRecord] | None = None


# API §8.7: a render job's lifecycle, which has no `rendering` or `printing` step.
RENDER_JOB = JobLifecycle(
    RenderJobRecord,
    "render_job",
    {
        "queued": ("processing", "cancelled"),
        "processing": ("completed", "failed", "cancelled"),
        "completed": (),
        "failed": (),
        "cancelled": (),
    },
    ("template_id", "stock_id", "output"),
)

# API §8.8: a print job renders and then prints, so its lifecycle has both steps and
# none of the render job's single `processing` one.
PRINT_JOB = JobLifecycle(
    PrintJobRecord,
    "print_job",
    {
        "queued": ("rendering", "cancelled"),
        "rendering": ("printing", "failed", "cancelled"),
        "printing": ("completed", "failed", "cancelled"),
        "completed": (),
        "failed": (),
        "cancelled": (),
    },
    ("template_id", "stock_id", "printer_id", "calibration_id", "copies"),
    PrintJobTrackingRecord,
)


def _timestamp(moment: datetime) -> str:
    """An ISO 8601 UTC timestamp (API §7.1), spelled with the `Z` the examples use."""

    return moment.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _now() -> str:
    return _timestamp(datetime.now(UTC))


@dataclass(frozen=True)
class StoredDocument:
    """One catalog row: the identity, the domain document and its §7.1 timestamps."""

    kind: str
    id: str
    document: dict[str, Any]
    created_at: str
    updated_at: str | None

    def resource(self) -> dict[str, Any]:
        """The body OpenAPI's `Template`, `Stock` or `Calibration` schema describes."""

        resource: dict[str, Any] = {
            "id": self.id,
            "object": self.kind,
            "created_at": self.created_at,
            "document": self.document,
        }
        if self.updated_at is not None:
            resource["updated_at"] = self.updated_at
        return resource


@dataclass(frozen=True)
class StoredAsset:
    """One asset row: the metadata OpenAPI's `Asset` describes and the bytes it serves."""

    id: str
    name: str
    content_type: str
    size_bytes: int
    sha256: str
    content: bytes
    created_at: str

    def resource(self, url: str) -> dict[str, Any]:
        """The body OpenAPI's `Asset` schema describes, `url` naming the content."""

        return {
            "id": self.id,
            "object": "asset",
            "name": self.name,
            "content_type": self.content_type,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "url": url,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class StoredJob:
    """One job row: the submission the API accepted and the status it has reached."""

    kind: str
    id: str
    status: str
    request: dict[str, Any]
    progress: int
    error: dict[str, Any] | None
    created_at: str
    updated_at: str | None
    completed_at: str | None
    published: tuple[str, ...] = ()

    def resource(self) -> dict[str, Any]:
        """The body OpenAPI's `RenderJob` or `PrintJob` schema describes.

        The submission is echoed only as far as the resource publishes it — a render
        job names its template, stock and output options, a print job also its printer,
        calibration and copies — never the document it will render. The §5.5 `error`
        and the completion time appear once the job has one.
        """

        resource: dict[str, Any] = {
            "id": self.id,
            "object": self.kind,
            "created_at": self.created_at,
            "status": self.status,
            "progress": self.progress,
        }
        for name in self.published:
            if name in self.request:
                resource[name] = self.request[name]
        if self.updated_at is not None:
            resource["updated_at"] = self.updated_at
        if self.completed_at is not None:
            resource["completed_at"] = self.completed_at
        if self.error is not None:
            resource["error"] = self.error
        return resource


def _create_engine(database: str) -> Engine:
    """An engine for `database`, sharing one connection when it is process-local.

    A `:memory:` database lives in its connection, so every session has to reach the
    same one or each would find an empty copy; a file database gets the default pool,
    whose connections all read the same file.
    """

    url = URL.create("sqlite+pysqlite", database=database)
    if database == DEFAULT_DATABASE:
        return create_engine(
            url, connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    return create_engine(url, connect_args={"check_same_thread": False})


class Database:
    """The SQLite database every catalog shares.

    The application answers requests on several threads and a SQLite connection is
    not thread-safe unless it is serialized, so every store operation holds one lock
    rather than opening a connection per request — and one engine for all the catalogs,
    so a write to one cannot find another holding the file.
    """

    def __init__(self, database: str | Path = DEFAULT_DATABASE) -> None:
        self.engine = _create_engine(str(database))
        self.lock = threading.Lock()
        with self.lock:
            # Forward-only migrations bring a file an earlier build wrote to this
            # build's schema and preserve its rows (`backend/migrations.py`).
            self.schema_version = migrations.migrate(self.engine)

    def session(self) -> Session:
        """A unit of work on this database; the caller holds `lock` around it.

        Committing does not expire the loaded rows, so a store returns the values it
        just wrote: a replace reads the row it stored instead of re-selecting it, and
        no caller reads a row after `commit` only to have it reload behind them.
        """

        return Session(self.engine, expire_on_commit=False)

    def store(self, table: str, kind: str) -> DocumentStore:
        """The catalog in `table`, whose resources are of type `kind` (API §7.2)."""

        record = _CATALOGS.get(table)
        if record is None:
            raise ValueError(f"{table} is not a catalog table")
        return DocumentStore(self, record, kind)

    def assets(self) -> AssetStore:
        """The binary asset catalog the `assets` table holds (API §8.6)."""

        return AssetStore(self)

    def jobs(self) -> JobStore:
        """The render job catalog the `render_jobs` table holds (API §8.7)."""

        return JobStore(self)

    def print_jobs(self) -> JobStore:
        """The print job catalog the `print_jobs` table holds (API §8.8)."""

        return JobStore(self, PRINT_JOB)

    def tokens(self) -> TokenStore:
        """The access tokens this server issued (API §4.3)."""

        return TokenStore(self)

    def api_keys(self) -> ApiKeyStore:
        """The API keys this server issued (API §4.4)."""

        return ApiKeyStore(self)

    def printers(self) -> PrinterStore:
        """The printers the `printers` table holds, as discovery reported them (§8.9)."""

        return PrinterStore(self)

    def idempotency(self) -> IdempotencyStore:
        """The record of the response each `Idempotency-Key` already answered (§10)."""

        return IdempotencyStore(self)


class DocumentStore:
    """One catalog of domain documents, keyed by the id API §9.3 normalizes."""

    def __init__(
        self, database: Database, record: type[CatalogRecord], kind: str
    ) -> None:
        self._database = database
        self._record = record
        self._kind = kind

    def _document(self, row: CatalogRecord) -> StoredDocument:
        return StoredDocument(
            self._kind, row.id, json.loads(row.document), row.created_at, row.updated_at
        )

    def all(self) -> list[StoredDocument]:
        """Every stored document, in the catalog's own order: creation, then id."""

        with self._database.lock, self._database.session() as session:
            rows = session.scalars(
                select(self._record).order_by(self._record.created_at, self._record.id)
            ).all()
            return [self._document(row) for row in rows]

    def get(self, resource_id: str) -> StoredDocument | None:
        """The stored document named `resource_id`, or `None`."""

        with self._database.lock, self._database.session() as session:
            row = session.get(self._record, resource_id)
            return None if row is None else self._document(row)

    def insert(self, resource_id: str, document: dict[str, Any]) -> StoredDocument | None:
        """Store a new document; `None` when its id is already in the catalog (AR-104)."""

        stored = StoredDocument(self._kind, resource_id, document, _now(), None)
        with self._database.lock, self._database.session() as session:
            session.add(
                self._record(
                    id=stored.id,
                    document=json.dumps(document),
                    created_at=stored.created_at,
                )
            )
            try:
                session.commit()
            except IntegrityError:
                # A rejected duplicate rolls back its own write rather than leaving a
                # transaction holding the database.
                session.rollback()
                return None
        return stored

    def replace(self, resource_id: str, document: dict[str, Any]) -> StoredDocument | None:
        """Overwrite the stored document and stamp `updated_at`; `None` when absent."""

        with self._database.lock, self._database.session() as session:
            row = session.get(self._record, resource_id)
            if row is None:
                return None
            row.document = json.dumps(document)
            row.updated_at = _now()
            session.commit()
            return self._document(row)

    def delete(self, resource_id: str) -> bool:
        """Remove a document; `False` when it was not stored."""

        with self._database.lock, self._database.session() as session:
            row = session.get(self._record, resource_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True


class AssetStore:
    """The `assets` table: file bytes with the metadata API §8.6 publishes about them.

    The bytes are stored exactly as uploaded, so a download is the file the client sent
    rather than a re-encoding of it; the size and digest are computed from those same
    bytes, so a row cannot describe something other than what it serves.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    def insert(
        self, asset_id: str, name: str, content_type: str, content: bytes
    ) -> StoredAsset:
        """Store one uploaded file and return the row that now holds it.

        Asset ids are the server's to choose (§8.6), so unlike a catalog insert there
        is no client-supplied identity to report as a duplicate.
        """

        stored = StoredAsset(
            asset_id,
            name,
            content_type,
            len(content),
            hashlib.sha256(content).hexdigest(),
            content,
            _now(),
        )
        with self._database.lock, self._database.session() as session:
            session.add(
                AssetRecord(
                    id=stored.id,
                    name=stored.name,
                    content_type=stored.content_type,
                    size_bytes=stored.size_bytes,
                    sha256=stored.sha256,
                    content=stored.content,
                    created_at=stored.created_at,
                )
            )
            session.commit()
        return stored

    @staticmethod
    def _asset(row: AssetRecord) -> StoredAsset:
        return StoredAsset(
            row.id,
            row.name,
            row.content_type,
            row.size_bytes,
            row.sha256,
            row.content,
            row.created_at,
        )

    def all(self, content_type: str | None = None) -> list[StoredAsset]:
        """Stored assets, newest first, optionally only those of `content_type`.

        Newest first is the order every §6.1 collection answers with by default, and
        the id breaks a tie so a page boundary can neither repeat nor skip a row.
        """

        statement = select(AssetRecord)
        if content_type is not None:
            statement = statement.where(AssetRecord.content_type == content_type)
        statement = statement.order_by(AssetRecord.created_at.desc(), AssetRecord.id.desc())
        with self._database.lock, self._database.session() as session:
            rows = session.scalars(statement).all()
            return [self._asset(row) for row in rows]

    def get(self, asset_id: str) -> StoredAsset | None:
        """The stored asset named `asset_id`, or `None`."""

        with self._database.lock, self._database.session() as session:
            row = session.get(AssetRecord, asset_id)
            return None if row is None else self._asset(row)

    def delete(self, asset_id: str) -> bool:
        """Remove an asset; `False` when it was not stored."""

        with self._database.lock, self._database.session() as session:
            row = session.get(AssetRecord, asset_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True


@dataclass(frozen=True)
class IdempotentRequest:
    """One §10 key: the body it first answered and the resource that response named."""

    key: str
    fingerprint: str
    resource_id: str
    created_at: str


class IdempotencyStore:
    """The `idempotency` table: which response each `Idempotency-Key` already answered.

    A row records a fingerprint of the request body and the id the response named, not
    the response itself: a replay is rebuilt from the stored resource, so it answers the
    resource that exists rather than a copy of it that could drift.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    @staticmethod
    def _request(row: IdempotencyRecord) -> IdempotentRequest:
        return IdempotentRequest(row.key, row.fingerprint, row.resource_id, row.created_at)

    @staticmethod
    def _live_since() -> str:
        """The oldest `created_at` a key still answers for: §10's 24 hours, as a stamp."""

        return _timestamp(datetime.now(UTC) - IDEMPOTENCY_WINDOW)

    def find(self, key: str) -> IdempotentRequest | None:
        """The live record for `key`, or `None` when it is unused or its day is past."""

        with self._database.lock, self._database.session() as session:
            row = session.get(IdempotencyRecord, key)
            if row is None or row.created_at < self._live_since():
                return None
            return self._request(row)

    def record(
        self, key: str, fingerprint: str, resource_id: str
    ) -> IdempotentRequest | None:
        """Claim `key` for this response; the record that already holds it when it cannot."""

        with self._database.lock, self._database.session() as session:
            # A row past its day is not a claim, and no sweeper runs: dropping every
            # expired row here keeps a key that is never reused from staying for good.
            session.execute(
                delete(IdempotencyRecord).where(
                    IdempotencyRecord.created_at < self._live_since()
                )
            )
            statement = (
                sqlite_insert(IdempotencyRecord)
                .values(
                    key=key,
                    fingerprint=fingerprint,
                    resource_id=resource_id,
                    created_at=_now(),
                )
                .on_conflict_do_nothing()
            )
            claimed = session.execute(statement).rowcount == 1
            session.commit()
            row = session.get(IdempotencyRecord, key)
        if claimed or row is None:
            return None
        return self._request(row)

    def forget(self, key: str) -> None:
        """Release `key`, for a record whose resource no longer exists."""

        with self._database.lock, self._database.session() as session:
            session.execute(delete(IdempotencyRecord).where(IdempotencyRecord.key == key))
            session.commit()


# API §4.3: the lifetime the token response publishes, in seconds.
TOKEN_LIFETIME = 3600

# API §4.4: the prefix a key id carries, so `KeyId`'s published pattern matches it.
API_KEY_ID_PREFIX = "key_"


@dataclass(frozen=True)
class StoredToken:
    """One issued access token: what a client presents and what it is good for."""

    token: str
    refresh_token: str
    expires_at: str
    lifetime: int


class TokenStore:
    """The `tokens` table: the access tokens §4.3 issues and a request presents.

    A token is stored rather than signed, so the rows outlive the process that issued
    them and revoking one is deleting it; the principal it names stays configured, so
    the roles a token admits are never a copy that could drift from configuration.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    def issue(self, principal_id: str, *, lifetime: int = TOKEN_LIFETIME) -> StoredToken:
        """Issue an access and refresh pair for `principal_id`, good for `lifetime`."""

        token = "ols_at_" + secrets.token_urlsafe(32)
        refresh = "rt_" + secrets.token_urlsafe(32)
        issued = datetime.now(UTC)
        expires_at = _timestamp(issued + timedelta(seconds=lifetime))
        with self._database.lock, self._database.session() as session:
            # A token past its life is not a token, and no sweeper runs: dropping every
            # expired row here keeps a pairing nobody refreshes from staying for good.
            session.execute(delete(TokenRecord).where(TokenRecord.expires_at < _now()))
            session.add(
                TokenRecord(
                    token=token,
                    principal_id=principal_id,
                    refresh_token=refresh,
                    expires_at=expires_at,
                    created_at=_timestamp(issued),
                )
            )
            session.commit()
        return StoredToken(token, refresh, expires_at, lifetime)

    def principal(self, token: str, *, now: str | None = None) -> str | None:
        """The principal `token` names, or `None` when it is unknown or has expired."""

        with self._database.lock, self._database.session() as session:
            row = session.get(TokenRecord, token)
            if row is None or row.expires_at <= (now or _now()):
                return None
            return row.principal_id

    def rotate(self, refresh_token: str) -> StoredToken | None:
        """Replace the pair `refresh_token` belongs to; `None` when it names none.

        The pair being replaced stops working, so a refresh token is single-use: a
        replay of it names no token this server holds (§4.3's rotation).
        """

        with self._database.lock, self._database.session() as session:
            row = session.scalars(
                select(TokenRecord).where(TokenRecord.refresh_token == refresh_token)
            ).first()
            if row is None or row.expires_at <= _now():
                return None
            principal_id = row.principal_id
            session.delete(row)
            session.commit()
        return self.issue(principal_id)


@dataclass(frozen=True)
class StoredApiKey:
    """One §4.4 key as the API publishes it: the secret is not a member."""

    id: str
    name: str
    prefix: str
    created_at: str
    last_used_at: str | None

    def resource(self) -> dict[str, Any]:
        """The `ApiKey` OpenAPI publishes, without the secret the creation answered."""

        resource: dict[str, Any] = {
            "id": self.id,
            "object": "api_key",
            "created_at": self.created_at,
            "name": self.name,
            "prefix": self.prefix,
        }
        if self.last_used_at is not None:
            resource["last_used_at"] = self.last_used_at
        return resource


class ApiKeyStore:
    """The `api_keys` table: the §4.4 keys this server issued.

    A key is stored as its digest, so a row cannot hand back a secret nobody was meant
    to see twice; the prefix identifies it in a listing, and the raw key is the
    creation response's own. Presenting a key stamps `last_used_at`, which is the one
    published member that is about a use rather than the key.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    @staticmethod
    def _key(row: ApiKeyRecord) -> StoredApiKey:
        return StoredApiKey(row.id, row.name, row.prefix, row.created_at, row.last_used_at)

    @staticmethod
    def _digest(secret: str) -> str:
        return hashlib.sha256(secret.encode("utf-8")).hexdigest()

    def create(self, principal_id: str, name: str) -> tuple[StoredApiKey, str]:
        """Issue a key for `principal_id`; the secret is answered once and stored hashed."""

        secret = auth.API_KEY_PREFIX + secrets.token_urlsafe(24)
        row = ApiKeyRecord(
            id=API_KEY_ID_PREFIX + secrets.token_urlsafe(12),
            principal_id=principal_id,
            name=name,
            prefix=secret[:8],
            secret_hash=self._digest(secret),
            created_at=_now(),
            last_used_at=None,
        )
        with self._database.lock, self._database.session() as session:
            session.add(row)
            session.commit()
        return self._key(row), secret

    def all(self) -> list[StoredApiKey]:
        """Every issued key, in the store's own order: creation, then id."""

        with self._database.lock, self._database.session() as session:
            rows = session.scalars(
                select(ApiKeyRecord).order_by(ApiKeyRecord.created_at, ApiKeyRecord.id)
            ).all()
            return [self._key(row) for row in rows]

    def revoke(self, key_id: str) -> bool:
        """Remove a key; `False` when no key has that id."""

        with self._database.lock, self._database.session() as session:
            row = session.get(ApiKeyRecord, key_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    def principal(self, secret: str) -> str | None:
        """The principal a presented key belongs to, stamping the use; `None` otherwise."""

        digest = self._digest(secret)
        with self._database.lock, self._database.session() as session:
            row = session.scalars(
                select(ApiKeyRecord).where(ApiKeyRecord.secret_hash == digest)
            ).first()
            if row is None:
                return None
            row.last_used_at = _now()
            principal_id = row.principal_id
            session.commit()
        return principal_id


class JobStore:
    """One job table: accepted submissions and the status each has reached.

    Both job tables have the same row shape, so one store serves them, parameterized by
    the lifecycle its rows follow (API §8.7, §8.8). A job is stored when the API accepts
    it and moves only along that lifecycle's transitions, so its status is a fact of the
    store rather than a value a caller can write over.
    """

    def __init__(self, database: Database, lifecycle: JobLifecycle = RENDER_JOB) -> None:
        self._database = database
        self._lifecycle = lifecycle

    def _job(self, row: RenderJobRecord | PrintJobRecord) -> StoredJob:
        return StoredJob(
            self._lifecycle.kind,
            row.id,
            row.status,
            json.loads(row.request),
            row.progress,
            None if row.error is None else json.loads(row.error),
            row.created_at,
            row.updated_at,
            row.completed_at,
            self._lifecycle.published,
        )

    def all(self) -> list[StoredJob]:
        """Every accepted job, in the store's own order: creation, then id."""

        record = self._lifecycle.record
        with self._database.lock, self._database.session() as session:
            rows = session.scalars(select(record).order_by(record.created_at, record.id)).all()
            return [self._job(row) for row in rows]

    def get(self, job_id: str) -> StoredJob | None:
        """The job named `job_id`, or `None`."""

        with self._database.lock, self._database.session() as session:
            row = session.get(self._lifecycle.record, job_id)
            return None if row is None else self._job(row)

    def insert(self, job_id: str, request: dict[str, Any]) -> StoredJob:
        """Store an accepted submission as a `queued` job.

        The id is the server's to choose (§8.7, §8.8), so there is no client-supplied
        identity to report as a duplicate and no insert that can lose the race.
        """

        job = StoredJob(
            self._lifecycle.kind,
            job_id,
            JOB_QUEUED,
            request,
            0,
            None,
            _now(),
            None,
            None,
            self._lifecycle.published,
        )
        with self._database.lock, self._database.session() as session:
            session.add(
                self._lifecycle.record(
                    id=job.id,
                    status=job.status,
                    request=json.dumps(request),
                    progress=job.progress,
                    error=None,
                    created_at=job.created_at,
                )
            )
            session.commit()
        return job

    def identify(self, job_id: str, printer_job_id: int) -> StoredJob | None:
        """Record the scheduler's id for a print job the scheduler now holds.

        Only a job still `printing` takes an id: a job that ended while it was being
        submitted keeps the status that ended it, and a render job table has no
        tracking to write.
        """

        record = self._lifecycle.tracking
        if record is None:
            raise ValueError("this job table has no printer-side tracking")
        with self._database.lock, self._database.session() as session:
            row = session.get(self._lifecycle.record, job_id)
            if row is None or row.status != "printing":
                return None
            tracking = session.get(record, job_id)
            if tracking is None:
                session.add(record(job_id=job_id, printer_job_id=printer_job_id))
            else:
                tracking.printer_job_id = printer_job_id
            session.commit()
            return self._job(row)

    def tracked(self, job_id: str) -> int | None:
        """The scheduler's id for `job_id`, when one was recorded, else `None`."""

        record = self._lifecycle.tracking
        if record is None:
            raise ValueError("this job table has no printer-side tracking")
        with self._database.lock, self._database.session() as session:
            row = session.get(record, job_id)
            return None if row is None else row.printer_job_id

    def advance(self, job_id: str, *, progress: int | None = None) -> StoredJob | None:
        """Record progress on a running job without moving its status.

        A job that ended while the scheduler was being asked keeps the terminal
        status that ended it, so an answer that arrives late cannot reopen it.
        """

        with self._database.lock, self._database.session() as session:
            row = session.get(self._lifecycle.record, job_id)
            if row is None or row.status in JOB_TERMINAL_STATUSES:
                return None
            stored = self._job(row)
            row.progress = stored.progress if progress is None else max(0, min(100, progress))
            row.updated_at = _now()
            session.commit()
            return self._job(row)

    def discard(self, job_id: str) -> None:
        """Drop a job this request stored but does not keep, so one §10 key names one job.

        Only the replay uses it: when two requests race for one key, the loser's row is
        removed and the answer is the job the key already named.
        """

        with self._database.lock, self._database.session() as session:
            row = session.get(self._lifecycle.record, job_id)
            if row is not None:
                session.delete(row)
                session.commit()

    def transition(
        self,
        job_id: str,
        status: str,
        *,
        progress: int | None = None,
        error: dict[str, Any] | None = None,
        output: bytes | None = None,
    ) -> StoredJob | None:
        """Move a job to `status`; `None` when no job has that id.

        A status the current one cannot reach raises `ValueError` instead of being
        stored, so the table's lifecycle is the transitions rather than a convention. A
        terminal status also stamps `completed_at`, because that is when the job
        stopped, only a `failed` job keeps `error` — the §5.5 detail it exposes — and
        only a `completed` one keeps `output`, the file §8.7's download serves, stored
        in `job_outputs` beside the job rather than in its row.
        """

        with self._database.lock, self._database.session() as session:
            row = session.get(self._lifecycle.record, job_id)
            if row is None:
                return None
            stored = self._job(row)
            if status not in self._lifecycle.transitions[stored.status]:
                raise ValueError(f"a {stored.status} job cannot become {status}")
            now = _now()
            job = StoredJob(
                stored.kind,
                stored.id,
                status,
                stored.request,
                100
                if status == "completed"
                else (stored.progress if progress is None else progress),
                error if status == "failed" else None,
                stored.created_at,
                now,
                now if status in JOB_TERMINAL_STATUSES else None,
                stored.published,
            )
            row.status = job.status
            row.progress = job.progress
            row.error = None if job.error is None else json.dumps(job.error)
            row.updated_at = job.updated_at
            row.completed_at = job.completed_at
            if output is not None and status == "completed":
                # Beside the job in the transaction that made it `completed`, so a file
                # exists exactly for a job whose status says it is served. The moment is
                # the row's `completed_at`, which is the same write.
                session.add(JobOutputRecord(job_id=job_id, content=output))
            session.commit()
        return job

    def output(self, job_id: str) -> bytes | None:
        """The rendered file a completed job holds, or `None` when it holds none.

        A job that has not completed never has one, because `transition` stores a file
        only with the status that serves it.
        """

        with self._database.lock, self._database.session() as session:
            row = session.get(JobOutputRecord, job_id)
            return None if row is None else row.content


@dataclass(frozen=True)
class StoredPrinter:
    """One `printers` row: a printer a print job's `printer_id` may name (API §8.9)."""

    identifier: str
    name: str
    state: str
    created_at: str
    connection: str | None = None
    make_and_model: str | None = None
    is_accepting_jobs: bool | None = None
    capabilities: dict[str, Any] | None = None
    updated_at: str | None = None

    def resource(self) -> dict[str, Any]:
        """The body OpenAPI's `Printer` schema describes.

        CUPS reports make and model as one string, so it is published as `model`: the
        schema has no field for a combined description, and dividing the string into
        `make` and `model` would report a split no specification defines.
        """

        resource: dict[str, Any] = {
            "id": self.identifier,
            "object": "printer",
            "created_at": self.created_at,
            "identifier": self.identifier,
            "name": self.name,
            "state": self.state,
        }
        if self.connection is not None:
            resource["connection"] = self.connection
        if self.make_and_model is not None:
            resource["model"] = self.make_and_model
        if self.is_accepting_jobs is not None:
            resource["is_accepting_jobs"] = self.is_accepting_jobs
        if self.updated_at is not None:
            resource["updated_at"] = self.updated_at
        return resource

    def capability_resource(self) -> dict[str, Any]:
        """The body OpenAPI's `PrinterCapabilities` schema describes.

        A capability the printer never reported is left out rather than answered with
        a default: the schema publishes the two flags as booleans, so `false` would
        claim something no printer said, and a media name that states no size keeps its
        name alone because the dimensions are optional.
        """

        document = self.capabilities or {}
        body: dict[str, Any] = {
            "printer_id": self.identifier,
            "media_sizes": [
                {key: value for key, value in size.items() if value is not None}
                for size in document.get("media_sizes", ())
            ],
            "resolutions": list(document.get("resolutions", ())),
        }
        for name in ("color_supported", "duplex_supported"):
            if document.get(name) is not None:
                body[name] = document[name]
        return body


@dataclass(frozen=True)
class PrinterReconciliation:
    """What one discovery pass changed: the queues it found, added and removed."""

    discovered: int
    added: tuple[StoredPrinter, ...]
    removed: tuple[str, ...]

    def resource(self) -> dict[str, Any]:
        """The body OpenAPI's `PrinterDiscoveryResult` schema describes."""

        return {
            "discovered": self.discovered,
            "added": [printer.resource() for printer in self.added],
            "removed": list(self.removed),
        }


def _discovered_fields(queue: DiscoveredQueue) -> dict[str, Any]:
    """One discovered queue as its row's values, with its capabilities as JSON text."""

    capabilities = queue.capabilities
    document = {
        "media_sizes": [
            {"name": size.name, "width_mm": size.width_mm, "height_mm": size.height_mm}
            for size in capabilities.media_sizes
        ],
        "resolutions": list(capabilities.resolutions),
        "color_supported": capabilities.color_supported,
        "duplex_supported": capabilities.duplex_supported,
    }
    printer = queue.printer
    return {
        "name": printer.name,
        "state": printer.state,
        "connection": printer.connection,
        "make_and_model": printer.make_and_model,
        "is_accepting_jobs": printer.is_accepting_jobs,
        # Sorted so an unchanged printer serializes to the same text it stored, which
        # is what lets `reconcile` tell a changed answer from a repeated one.
        "capabilities": json.dumps(document, sort_keys=True),
    }


class PrinterStore:
    """The `printers` table: the printers the API treats as discovered (API §8.9).

    Print job submission reads this table to answer §5.4's `printer-not-found`, and
    §8.9's discovery operation is what fills it: `reconcile` records every queue a CUPS
    server reported with the capabilities it published, updates a queue whose answer
    changed, and removes one the server no longer reports. One transaction is what keeps
    a concurrent listing from reading a half-reconciled table.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    @staticmethod
    def _printer(row: PrinterRecord) -> StoredPrinter:
        return StoredPrinter(
            row.identifier,
            row.name,
            row.state,
            row.created_at,
            row.connection,
            row.make_and_model,
            row.is_accepting_jobs,
            None if row.capabilities is None else json.loads(row.capabilities),
            row.updated_at,
        )

    def all(self) -> list[StoredPrinter]:
        """Every discovered printer, ordered by identifier: an identity is unique."""

        with self._database.lock, self._database.session() as session:
            rows = session.scalars(
                select(PrinterRecord).order_by(PrinterRecord.identifier)
            ).all()
            return [self._printer(row) for row in rows]

    def get(self, identifier: str) -> StoredPrinter | None:
        """The discovered printer named `identifier`, or `None`."""

        with self._database.lock, self._database.session() as session:
            row = session.get(PrinterRecord, identifier)
            return None if row is None else self._printer(row)

    def insert(self, identifier: str, name: str, state: str = "unknown") -> StoredPrinter | None:
        """Record a printer known another way; `None` when the identifier is taken.

        Discovery records a printer through `reconcile`, so this write leaves empty the
        fields only a CUPS answer fills rather than inventing them for the printer.
        """

        stored = StoredPrinter(identifier, name, state, _now())
        with self._database.lock, self._database.session() as session:
            session.add(
                PrinterRecord(
                    identifier=stored.identifier,
                    name=stored.name,
                    state=stored.state,
                    created_at=stored.created_at,
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return None
        return stored

    def reconcile(self, queues: Iterable[DiscoveredQueue]) -> PrinterReconciliation:
        """Write what discovery found and answer what changed (API §8.9).

        A pass leaves the table agreeing with the server rather than only adding to it,
        so a queue the server stopped reporting is removed. A queue whose answer differs
        is rewritten and stamped with §7.1's `updated_at`; one that answers what the row
        already holds is left alone, because a timestamp that moved on every refresh
        would say a printer changed when none did.
        """

        found = {queue.printer.identifier: queue for queue in queues}
        now = _now()
        added: list[StoredPrinter] = []
        removed: list[str] = []
        with self._database.lock, self._database.session() as session:
            rows = {row.identifier: row for row in session.scalars(select(PrinterRecord)).all()}
            for identifier in sorted(set(rows) - set(found)):
                session.delete(rows[identifier])
                removed.append(identifier)
            for identifier in sorted(found):
                fields = _discovered_fields(found[identifier])
                row = rows.get(identifier)
                if row is None:
                    session.add(PrinterRecord(identifier=identifier, created_at=now, **fields))
                    added.append(
                        StoredPrinter(
                            identifier,
                            fields["name"],
                            fields["state"],
                            now,
                            fields["connection"],
                            fields["make_and_model"],
                            fields["is_accepting_jobs"],
                            json.loads(fields["capabilities"]),
                        )
                    )
                elif any(getattr(row, name) != value for name, value in fields.items()):
                    for name, value in fields.items():
                        setattr(row, name, value)
                    row.updated_at = now
            session.commit()
        return PrinterReconciliation(len(found), tuple(added), tuple(removed))

