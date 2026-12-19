# Database migrations, backup and retention

OpenLabelServer keeps its catalogs, assets, jobs, tokens and discovered printers in
one SQLite file named by `OPENLABEL_DATABASE`. These operations are for operators;
the REST API publishes none of them.

## Schema version and migrations

The database schema version is SQLite's `PRAGMA user_version`. The current version is
`SCHEMA_VERSION` in `backend/migrations.py`.

Every `backend.storage.Database` opens the file through `migrations.migrate`:

- A new file starts at version 0 and receives every migration in order.
- An older file keeps its rows and receives only the migrations it has not had.
- A file whose version is newer than this build supports is refused with an error
  instead of being opened and changed.

Migrations are forward-only. To change the schema, append a migration function to
`MIGRATIONS` in `backend/migrations.py`, leave the shipped entries unchanged, and add
tests in `tests/test_database_migrations.py`. Back up the database before a schema
upgrade, as for any deployment change.

An existing file can be migrated without starting the API:

```bash
python3 scripts/database.py migrate catalog.sqlite
```

## Backup and restore

`scripts/database.py backup` uses SQLite's online backup API. It writes a consistent
snapshot of a running database. The target must not already exist, and the backup is
checked with `PRAGMA integrity_check` before it is named at the target path:

```bash
python3 scripts/database.py backup catalog.sqlite backups/catalog-2026-12-19.sqlite
```

Restore stops the API, replaces the database, and starts the API again. The backup is
checked before the target changes. The restored copy is written to a temporary file,
checked, and then moved into place; existing `-journal`, `-shm` and `-wal` files are
removed beside it. An existing database needs `--force`. A backup whose schema version
is newer than this build supports is refused:

```bash
python3 scripts/database.py restore backups/catalog-2026-12-19.sqlite catalog.sqlite --force
```

## Retention

`scripts/database.py prune` removes rows past the retention policy. The default is 30
days for finished jobs and unreferenced assets:

- Terminal render and print jobs whose completion time is older than `--job-days` are
  removed. Their output rows and printer tracking rows go with them. Queued and running
  jobs stay.
- Assets older than `--asset-days` are removed only when no stored template and no
  active job names them. A recent asset stays even when nothing references it yet.
- Expired access tokens and idempotency records older than their windows are removed.

Use `--dry-run` to see the counts without changing the file:

```bash
python3 scripts/database.py prune catalog.sqlite --job-days 30 --asset-days 30 --dry-run
python3 scripts/database.py prune catalog.sqlite --job-days 30 --asset-days 30
```

Run the prune command on a schedule, for example from a daily cron job or systemd
timer. Back up the database before the first prune, or when a longer history is
needed. The command prints a JSON object with the rows removed or, in a dry run, the
rows that would be removed.
