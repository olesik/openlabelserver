"""Forward-only schema migrations for the SQLite database (B2 — Storage).

The schema version is SQLite's ``PRAGMA user_version``. A new database starts at
version 0 and runs every migration in order; a database a previous build wrote keeps
its rows and gains only what later migrations add. The application migrates when
``backend.storage.Database`` opens the file, so an upgrade needs no separate step.

Migrations are append-only: never edit one that has shipped. To change the schema,
add a function to ``MIGRATIONS`` and raise ``SCHEMA_VERSION`` with it. A database whose
version is newer than this build knows is refused rather than opened and damaged.
"""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from backend.models import Base


def _baseline(connection: Connection) -> None:
    """Create the tables and columns this version's models declare.

    ``create_all`` checks for each table first, so an unversioned database an earlier
    build wrote keeps its rows while gaining the tables it does not have yet.
    """

    Base.metadata.create_all(connection)


# Index 0 migrates version 0 to 1, index 1 migrates 1 to 2, and so on.
MIGRATIONS: tuple[Callable[[Connection], None], ...] = (_baseline,)
SCHEMA_VERSION = len(MIGRATIONS)


def schema_version(connection: Connection) -> int:
    """The database's recorded schema version."""

    return int(connection.exec_driver_sql("PRAGMA user_version").scalar_one())


def migrate(engine: Engine) -> int:
    """Bring `engine` to `SCHEMA_VERSION` and answer the version it now holds.

    Each step runs inside the transaction that also records its version, so a failed
    migration leaves the database at the version it started at rather than half done.
    """

    with engine.begin() as connection:
        current = schema_version(connection)
        if current < 0 or current > SCHEMA_VERSION:
            raise RuntimeError(
                f"database schema version {current} is not supported by this build, "
                f"which supports up to version {SCHEMA_VERSION}"
            )
        for version in range(current + 1, SCHEMA_VERSION + 1):
            MIGRATIONS[version - 1](connection)
            connection.execute(text(f"PRAGMA user_version = {version:d}"))
    return SCHEMA_VERSION


__all__ = ["MIGRATIONS", "SCHEMA_VERSION", "migrate", "schema_version"]
