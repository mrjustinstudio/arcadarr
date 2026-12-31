# Migrating an existing install to Postgres

> **This doesn't work yet.** No Arcadarr release includes a Postgres driver
> (`psycopg`), so the Docker image and the installs from a release can't
> connect to Postgres. Stay on SQLite. This page is kept for when a release
> adds the driver.

Arcadarr ships with SQLite by default — that's the right choice for
~95 % of self-hosted installs. Move to Postgres if any of these apply:

- Your library is large enough that SQLite contention matters
  (~100k+ games, sustained background loops).
- You already run a managed Postgres for other *arr apps and want one
  fewer thing to back up.
- You want point-in-time recovery via `pg_dump` / WAL-E /
  cloud-managed PITR rather than Arcadarr's per-file SQLite backups.

This guide walks the move with zero downtime past the restart.

## What changes

- The DB engine. Everything else — covers, dat files, indexers,
  companion files, the library itself — stays on disk under
  `$ARCADARR_DATA_DIR`.
- The built-in **backups**: Arcadarr backs up only its SQLite file, so on
  Postgres it makes none, and says so (System > Backups, System > Status,
  the scheduled job's line, the log before an upgrade). You are
  responsible for `pg_dump` from this point on, before every upgrade too.

## What doesn't change

- All operator settings (API keys, indexer creds, quality profiles)
  carry over byte-for-byte.
- Game / Edition / Grab / Collection / Franchise / Webhook / Audit
  history — all preserved.
- The forward-only column migration (`_add_missing_columns`) and the
  numbered migrations (`migrations.py`) work on Postgres exactly the way
  they do on SQLite. The copied database starts at schema 0 and is
  brought up to date at Arcadarr's first start.

## Prerequisites

- A reachable Postgres instance. 14+ recommended; tested on 16.
- A database created for Arcadarr (`CREATE DATABASE arcadarr;`).
- A user with full rights on it (`GRANT ALL ON DATABASE arcadarr TO ...;`).
- The Python `psycopg` driver available wherever you run the migration:

  ```sh
  # In your Arcadarr install:
  pip install 'psycopg[binary]'
  ```

  Docker users: the published image already includes it.

## Step 1 — back up first

Always.

```sh
docker exec arcadarr arcadarr backup
# Or, if running bare-metal:
arcadarr backup
```

Confirm the file exists in `$ARCADARR_DATA_DIR/backups/` before
proceeding. If anything goes wrong below, you restore from this.

## Step 2 — run the migration

Stop the running Arcadarr container so background loops aren't
mutating the SQLite DB while we copy out of it. (Read-while-writing
*technically* works because of the `arcadarr migrate-db` connection
opening the source read-only, but it's noisier than just stopping the
process for 30 seconds.)

```sh
docker stop arcadarr
```

Run the migration. The CLI subcommand:

1. Reads from your current SQLite database under `$ARCADARR_DATA_DIR`.
2. Creates schema on the Postgres side (`Base.metadata.create_all` +
   forward-only column migration).
3. Copies every table in dependency order.
4. Bumps Postgres sequences so the next INSERT picks up where the
   last id left off.

```sh
docker run --rm \
  -v /path/to/arcadarr/data:/data \
  -e ARCADARR_DATA_DIR=/data \
  ghcr.io/mrjustinstudio/arcadarr:latest \
  arcadarr migrate-db \
    --to "postgresql+psycopg://arcadarr:<pw>@<host>:5432/arcadarr" \
    --yes
```

Or, if running bare-metal:

```sh
arcadarr migrate-db --to "postgresql+psycopg://arcadarr:<pw>@<host>:5432/arcadarr" --yes
```

You'll see a per-table row count printed:

```
Source: sqlite:///data/arcadarr.db
Target: postgresql+psycopg://arcadarr:***@db.lan:5432/arcadarr
Creating schema on target…
  platform: 45 rows
  game: 312 rows
  edition: 280 rows
  grab: 41 rows
  collection: 4 rows
  ...
Adjusting Postgres sequences…
Done. Migrated 1241 rows across 23 tables.
```

If the destination is empty, this is straightforward. If the
destination already has rows (a previous attempt that you're
re-running), the command **deletes them first** before inserting —
the source SQLite DB is the source of truth.

## Step 3 — point Arcadarr at Postgres

Set the env var and restart. With Docker:

```sh
docker run -d \
  --name arcadarr \
  -p 6502:6502 \
  -v /path/to/arcadarr/data:/data \
  -e ARCADARR_DATA_DIR=/data \
  -e ARCADARR_DATABASE_URL='postgresql+psycopg://arcadarr:<pw>@<host>:5432/arcadarr' \
  ghcr.io/mrjustinstudio/arcadarr:latest
```

Or in `docker-compose.yml`:

```yaml
services:
  arcadarr:
    image: ghcr.io/mrjustinstudio/arcadarr:latest
    environment:
      - ARCADARR_DATA_DIR=/data
      - ARCADARR_DATABASE_URL=postgresql+psycopg://arcadarr:${POSTGRES_PASSWORD}@db:5432/arcadarr
    volumes:
      - ./data:/data
```

Restart, open the UI, and confirm:

- Library page shows your games.
- Settings → Schedules → Backup is still toggleable, but its next run
  reads "no backup made: Postgres is backed up with its own tools
  (pg_dump)". That's expected.
- Settings → Maintenance → Verification dats still loads.

## Step 4 — set up Postgres backups

Arcadarr no longer takes SQLite snapshots once you're on Postgres. Use
your normal Postgres workflow:

```sh
# Daily dump
pg_dump --format=custom --file=/backups/arcadarr-$(date -u +%Y%m%dT%H%M%SZ).pgdump \
  postgresql://arcadarr:<pw>@db:5432/arcadarr
```

Or use a managed-DB feature (RDS automated backups, Supabase PITR,
etc.).

## Rolling back

If anything goes wrong:

1. Stop Arcadarr.
2. Unset `ARCADARR_DATABASE_URL`.
3. Restart. Arcadarr falls back to the original SQLite DB at
   `$ARCADARR_DATA_DIR/arcadarr.db`. You're back where you started.

The Postgres database is left intact in case you want to retry.

## Caveats

- **The migration doesn't touch the filesystem.** Covers, dats,
  companion files, artwork — those stay where they are. Make sure
  `$ARCADARR_DATA_DIR` is mounted on the new container too.
- **No reverse migration tool.** `arcadarr migrate-db` only goes
  forward (current DB → target URL). If you need to move *back* from
  Postgres to SQLite, you'd run it again with a SQLite target and
  set `ARCADARR_DATABASE_URL=postgresql://...` so the source resolves
  to Postgres.
- **Connection pool.** Postgres mode opens a small SQLAlchemy pool
  (size 5, overflow 5, `pool_pre_ping`). Tune via SQLAlchemy URL
  query string parameters if your environment needs it.
- **JSON columns.** SQLAlchemy's `JSON` type maps to PG's `JSONB`
  (auto). Existing rows round-trip cleanly; no schema drift.

## See also

- [`architecture.md`](architecture.md) — the engine factory and
  forward-only migration logic.
- [`backup.md`](backup.md) — what the backup loop does (and doesn't
  do) in Postgres mode.
