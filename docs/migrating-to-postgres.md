# Using PostgreSQL

Arcadarr keeps its database in SQLite by default, in one file
(`$ARCADARR_DATA_DIR/arcadarr.db`). That's the right choice for almost
every install. PostgreSQL is an option if you already run one for other
apps and want Arcadarr's data there too.

> **How sure we are:** Arcadarr's whole test suite runs against a real
> PostgreSQL 19 on every change. Nobody has yet run a real install on
> PostgreSQL by hand, so treat it as new.

## What changes

- **Only the database moves.** Covers, dat files, companion files,
  artwork, backups and your ROM library stay on disk under
  `$ARCADARR_DATA_DIR` and your library folders, so keep those mounted.
- **Backups are yours.** Arcadarr backs up only its own SQLite file. On
  PostgreSQL it makes none, and says so: System > Backups (Back up now and
  Restore are off), System > Status ("None: Arcadarr doesn't back up
  Postgres"), the scheduled Backup job ("no backup made"), System >
  Updates, and the log before an upgrade. Use `pg_dump` (step 5), and run
  it before every upgrade too.
- **Upgrades** work the same way: a new version brings the database up to
  date when it starts, and refuses a database made by a newer version.

## What you need

1. A PostgreSQL server Arcadarr can reach.
2. An empty database for Arcadarr and a user who owns it:

   ```sql
   CREATE USER arcadarr WITH PASSWORD 'choose-a-password';
   CREATE DATABASE arcadarr OWNER arcadarr;
   ```

3. Its address, in this form:
   `postgresql+psycopg://arcadarr:<password>@<host>:5432/arcadarr`.
   A password with `@`, `:` or `/` in it must be written URL-encoded
   (`@` is `%40`).

The Docker image includes the PostgreSQL driver. For a pip install, add
it with `pip install 'arcadarr[postgres]'`.

## A new install on PostgreSQL

Set `ARCADARR_DATABASE_URL` before the first start. With Docker Compose,
a PostgreSQL next to Arcadarr:

```yaml
services:
  arcadarr:
    image: ghcr.io/mrjustinstudio/arcadarr:latest
    restart: unless-stopped
    ports:
      - "6502:6502"
    environment:
      ARCADARR_DATA_DIR: /data
      ARCADARR_DATABASE_URL: postgresql+psycopg://arcadarr:${POSTGRES_PASSWORD}@db:5432/arcadarr
    volumes:
      - ./data:/data
    depends_on:
      db:
        condition: service_healthy

  db:
    image: postgres:19
    restart: unless-stopped
    environment:
      POSTGRES_USER: arcadarr
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DB: arcadarr
    volumes:
      - ./postgres:/var/lib/postgresql
    healthcheck:
      test: ["CMD", "pg_isready", "-U", "arcadarr"]
      interval: 10s
      retries: 5
```

Put `POSTGRES_PASSWORD=...` in a `.env` file next to it, never in the
compose file itself.

The `postgres` folder is mounted at `/var/lib/postgresql`, as PostgreSQL
18 and newer expect (they refuse to start with anything mounted at
`/var/lib/postgresql/data`). With PostgreSQL 17 or older, mount it at
`/var/lib/postgresql/data` instead.

## Moving an existing install from SQLite

### Step 1: back up

1. Run `docker exec arcadarr arcadarr backup` (bare metal: `arcadarr backup`).
2. Check that the new file is in `$ARCADARR_DATA_DIR/backups/`.

### Step 2: stop Arcadarr

Stop it so nothing changes while the rows are copied:

```sh
docker stop arcadarr
```

### Step 3: copy the database

```sh
docker run --rm \
  -v /path/to/arcadarr/data:/data \
  -e ARCADARR_DATA_DIR=/data \
  ghcr.io/mrjustinstudio/arcadarr:latest \
  arcadarr migrate-db \
    --to "postgresql+psycopg://arcadarr:<password>@<host>:5432/arcadarr" \
    --yes
```

Bare metal: `arcadarr migrate-db --to "postgresql+psycopg://..." --yes`.

`migrate-db`:

1. Looks at the target before changing anything. It refuses, and changes
   nothing, when:
   - the target has tables with Arcadarr's names but isn't an Arcadarr
     database (another app's: Rails, for one, also has `schema_migrations`
     and `users`). It names those tables and never changes them, empty or
     not. An Arcadarr database has Arcadarr's own migrations table and its
     main tables. Give it an empty database.
   - the target already holds an Arcadarr database with rows in it, for
     example the one you moved to weeks ago. It says how many games and
     so on are in it.
2. Makes Arcadarr's tables in PostgreSQL.
3. Reads every row from SQLite and checks each value fits PostgreSQL's
   columns first: text longer than its column, a NUL character (which
   PostgreSQL can't hold), or a number too big. If any doesn't fit, it
   lists them (up to 30) and copies **nothing**; change those in Arcadarr
   and run it again.
4. Copies every table, the record of which migrations ran included, all
   in one go: a run that stops part way leaves the target as it was, and
   you can simply run it again.
5. Checks every table holds as many rows as SQLite did.
6. Moves PostgreSQL's id counters past the copied ids.

It prints each table's row count, and the target with its password as
`***`. It never prints the password.

**`--replace` empties the target.** Only when the target holds an
Arcadarr database you want to throw away (a test move you're redoing),
add `--replace`: it **deletes everything in that Arcadarr database**,
then copies this one over it. `--yes` never does that by itself, and
without `--yes` the question says the target will be emptied.
`--replace` never touches another app's database.

### Step 4: point Arcadarr at PostgreSQL

1. Add `ARCADARR_DATABASE_URL` with the same address to Arcadarr's
   environment (see the compose example above).
2. Start Arcadarr.
3. Check that the Games page shows your games, and that System > Status
   shows `postgresql` as the database.

The SQLite file stays where it was. Its old backups stay listed on
System > Backups, marked as copies of the SQLite database from before the
move.

### Step 5: back up PostgreSQL

Arcadarr won't back it up. With the compose example above, run this
(it uses the `pg_dump` inside the database's own container, which always
matches the server's version):

```sh
docker compose exec -T db pg_dump -U arcadarr --format=custom arcadarr \
  > arcadarr-$(date -u +%Y%m%dT%H%M%SZ).pgdump
```

For a PostgreSQL elsewhere, run `pg_dump` against its address; it must be
the same version as the server or newer.

**Restoring replaces what's in the database.** To restore a dump, stop
Arcadarr first, then:

```sh
docker compose exec -T db pg_restore -U arcadarr --clean --if-exists \
  --dbname=arcadarr < arcadarr-20270101T000000Z.pgdump
```

`--clean` deletes everything in the database before restoring the dump,
so anything changed since that dump is lost. A managed PostgreSQL's own
backups work too.

## Going back to SQLite

1. Stop Arcadarr.
2. Remove `ARCADARR_DATABASE_URL`.
3. Start Arcadarr. It opens the SQLite file from before the move.

Anything changed while on PostgreSQL isn't in that file. To bring it
along, copy the other way first: with `ARCADARR_DATABASE_URL` still set,
run `arcadarr migrate-db --to "sqlite:////data/arcadarr-from-postgres.db" --yes`
(a new file; an existing Arcadarr file with rows is refused), then put
that file in place of `arcadarr.db` (keep the old one).

## Not tested by hand yet

Each of these is covered by automated tests, but nobody has run it on a
real install:

- A new install on PostgreSQL, in Docker or with pip.
- Moving from SQLite with `migrate-db`, its refusals, and `--replace`.
- Going back to SQLite, either way.
- PostgreSQL versions other than 19 (the tests' version), and managed
  PostgreSQL (RDS, Supabase and the like).
- Backing up with `pg_dump` and restoring with `pg_restore`.

## Details

- **Connections.** Arcadarr keeps up to 10 connections open, and up to
  50 when busy. A write waits up to 10 seconds for another one holding
  the same rows, then answers "busy, try again" (503).
- **Settings in `PGOPTIONS`** are kept: Arcadarr adds its own
  `lock_timeout` and leaves the rest.
- **Errors** in the log leave out the values being saved and PostgreSQL's
  `DETAIL` lines, so a saved password or key never lands in the log.

## See also

- [`backup.md`](backup.md): what Backups does, on SQLite and on PostgreSQL.
