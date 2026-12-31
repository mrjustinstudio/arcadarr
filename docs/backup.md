# Backups

The `backup` loop snapshots Arcadarr's SQLite database on a configurable
interval (default 24 h). Optionally encrypts and ships off-host.

> **A backup contains your keys and passwords** (API keys, indexer and
> download-client keys, the sign-in password hash). Keep backup files
> private, and set a passphrase if they leave the machine.

## System > Backups

The web app lists every backup with its date, size, the Arcadarr version
that made it, and whether it's encrypted. From there:

- **Back up now** takes one straight away.
- **Download** saves a backup to your computer.
- **Delete** removes one.
- **Restore** replaces everything in Arcadarr with a listed backup, after
  a confirm step. **Restore from file…** does the same with a backup you
  upload (`.db.gz`, `.db.gz.enc`, or a bare `.db`).

Restore always takes a fresh backup of the current database first, and
names it when it's done, so you can go back. An encrypted backup asks for
its passphrase (empty uses the one saved in Settings > Security). The page
reloads afterwards, because sign-in and settings come from the restored
database.

> Backups are **SQLite-only**. On Postgres, back up with `pg_dump` (see
> [Moving to PostgreSQL](migrating-to-postgres.md)). Arcadarr makes no
> backup there and says so: the scheduled job's line reads "no backup made",
> Back up now and Restore are off, System > Status shows no last backup, and
> an upgrade goes ahead with a warning in the log that no backup was taken.
> Backup files from before a move off SQLite are still listed, marked as
> copies of the old SQLite database.

## What gets backed up

- The full `arcadarr.db` file as captured by SQLite's online backup API
  (`sqlite3.Connection.backup`). This is consistent regardless of
  in-flight transactions; you don't have to stop the app first.

What's *not* in the file:

- Cover art (`$ARCADARR_DATA_DIR/covers/`).
- Companion files / artwork uploads.
- Dat files (`$ARCADARR_DATA_DIR/dats/`).
- Cardigann YAML indexers (`$ARCADARR_DATA_DIR/indexers/`).

These are bulky and either re-fetchable (covers, dats) or operator-
managed (companions, artwork, custom indexers). Snapshot
`$ARCADARR_DATA_DIR` at the filesystem layer if you want a complete
recovery image.

## File format

Two flavours, picked by whether `security.backup_passphrase` is set:

### Plain — `arcadarr-<timestamp>-v<version>.db.gz`

```
arcadarr-20260507T143022Z-v0.12.0.db.gz
└── gzip-deflated SQLite database
```

The version is the Arcadarr version that made the backup. Backups from
before 0.12 have no version in their name; they list and restore the same.

Decompress with stock tools:

```sh
gunzip -k arcadarr-20260507T143022Z.db.gz
sqlite3 arcadarr-20260507T143022Z.db .schema
```

### Encrypted — `arcadarr-<timestamp>-v<version>.db.gz.enc`

```
arcadarr-20260507T143022Z.db.gz.enc
├── salt        (16 bytes)
├── nonce       (12 bytes)
└── ciphertext  (gzip-then-AES-256-GCM, includes 16-byte auth tag)
```

Cipher:
- **AES-256-GCM** (authenticated encryption — tampered files fail
  to decrypt).
- Key derived via **PBKDF2-SHA256**, 200 000 iterations, 32 B output.
- Salt and nonce are random per backup (`secrets.token_bytes`).

The salt + nonce are written in the clear at the start of the file —
that's standard for AEAD. The ciphertext is gzip(SQLite) under the
key, with the 16-byte GCM auth tag appended automatically by
`cryptography.hazmat.primitives.ciphers.aead.AESGCM.encrypt`.

## Configuring

1. Settings → Schedules → Backup: turn it on and set the interval.
2. Settings → Security → Backups:
   - **Passphrase** (optional) encrypts new backups.
   - **Send each backup to** (optional) is the webhook address.
   - **Authorization header** (optional) goes with it, for example
     `Bearer abc`.
3. Click **Save**. Saved secrets show as `***` and are kept while left so.
   If you change the webhook's address, type the header again: a saved one
   never goes to a new address.

The same settings can be set from the command line:

```
arcadarr settings set --key security.backup_webhook_auth_header --value "Bearer abc"
# in Docker: docker exec -it -u "$PUID:$PGID" arcadarr arcadarr settings set ...
```

The webhook receives the freshly-written backup file as
`multipart/form-data`. Any reasonable receiver works:

- Backblaze B2's S3-compatible POST endpoint.
- A self-hosted `webhook` daemon that pipes into `aws s3 cp -`.
- A Discord webhook (yes, really — small libraries fit).

## Before an upgrade

Every time a new Arcadarr version opens an existing database (and
whenever numbered migrations are waiting), it backs the database up
first, before changing anything:

```
arcadarr-<timestamp>-v0.11.0-before-0.12.0.db.gz
```

The first version is the one that last opened the database (left out
when it isn't known, as for databases from before this was added); the
second is the version about to upgrade it. System > Backups lists it
with "Before the upgrade to 0.12.0". It is encrypted like the others
when a passphrase is set, but not sent to the webhook, so a slow
webhook never holds up a start.

If that backup can't be made (a full disk, a backups folder Arcadarr
can't write to), nothing is changed and Arcadarr doesn't start: every
page shows "Arcadarr couldn't back up its database before upgrading it",
with what to do. If an upgrade step fails, the page names the backup to
go back to. A database from a **newer** Arcadarr is left untouched and
the page says so. In each case the reason is in the logs, and the
health endpoint answers 503 with `"status": "error"`. To go back,
stop Arcadarr and run `arcadarr restore <backup file>` (it works even
when the database can't be opened), then start it again.

A start after a failed upgrade reuses the backup from the first attempt
rather than backing up the half-upgraded database again. Restoring an
older backup from System > Backups runs the same upgrade; if it can't
(its backup or a migration fails), the restore is undone and the
database is as it was.

Postgres and other external databases skip this backup (with a warning
in the log): back those up with their own tools before upgrading.

## Rotation

`backup.KEEP = 7`. After each successful backup, anything older than
the 7th most recent regular file in `$ARCADARR_DATA_DIR/backups/` is
unlinked. Backups from before an upgrade are counted apart: the newest
3 are kept, so a week of daily backups never pushes them out.
Bump `KEEP` in `services/backup.py` if you want longer retention; or
just have your webhook receiver archive externally and let Arcadarr
keep a small local rolling buffer.

## Restoring

From the web app: System > Backups > Restore (see above).

From the command line, with Arcadarr stopped:

```sh
arcadarr restore /path/to/arcadarr-20260507T143022Z-v0.12.0.db.gz
# Docker: stop the container, then run the command in a one-off one:
docker compose run --rm arcadarr arcadarr restore /data/backups/arcadarr-20260507T143022Z-v0.12.0.db.gz
```

It asks you to type `yes` (`--yes` skips that), takes a fresh backup of
the current database, then restores. An encrypted backup's passphrase
comes from `ARCADARR_BACKUP_PASSPHRASE`, the passphrase saved in
Settings, or a prompt. Start Arcadarr again afterwards.

A backup made by an older version is brought up to date when it's
restored and at the next start.

To only decrypt an encrypted backup (to inspect it, say):

```sh
arcadarr decrypt-backup arcadarr-<stamp>.db.gz.enc -o arcadarr-<stamp>.db.gz
```

If you've lost the passphrase, **the backup is unrecoverable.** The
PBKDF2 cost factor and AES-GCM authentication were chosen with that
property in mind; no shortcut.

## Verifying a backup is good

```sh
gunzip -t arcadarr-<stamp>.db.gz                # gzip integrity
sqlite3 arcadarr-<stamp>.db "PRAGMA integrity_check;"
```

For encrypted files, decrypt first, then run the same two commands.

## Recovery drills

Recommended cadence:

1. **Monthly** — pull a backup down to a workstation, decrypt,
   open in `sqlite3`, sample-query a few games. Confirms the
   passphrase still works and the file isn't subtly corrupt.
2. **After each upgrade** — Arcadarr keeps the backup it made before
   the upgrade (the newest 3 of those are kept); copy it somewhere safe
   until the new version has run cleanly for a week.

## Cross-references

- [`auth.md`](auth.md) — `security.backup_passphrase` is masked in
  the API and never shown in the UI after first set.
- [`architecture.md`](architecture.md) — backup runs as one of the
  eight asyncio loops.
