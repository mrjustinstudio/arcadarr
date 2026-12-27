# Backups

The `backup` loop snapshots Arcadarr's SQLite database on a configurable
interval (default 24 h). Optionally encrypts and ships off-host.

> Backups are **SQLite-only**. Postgres / external-database deployments
> use `pg_dump` out-of-band — Arcadarr's backup loop quietly skips with
> `skip_reason: "external database"` in that case.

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

### Plain — `arcadarr-<timestamp>.db.gz`

```
arcadarr-20260507T143022Z.db.gz
└── gzip-deflated SQLite database
```

Decompress with stock tools:

```sh
gunzip -k arcadarr-20260507T143022Z.db.gz
sqlite3 arcadarr-20260507T143022Z.db .schema
```

### Encrypted — `arcadarr-<timestamp>.db.gz.enc`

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

```
Settings → Schedules → Backup → enable + set interval
Settings → Security → Backup passphrase → enter (optional)
Settings → Security → Backup webhook URL → enter (optional)
```

The webhook's auth header (for example `Bearer abc`) has no field in the
web app yet. Set it from the command line:

```
arcadarr settings set --key security.backup_webhook_auth_header --value "Bearer abc"
# in Docker: docker exec -it -u "$PUID:$PGID" arcadarr arcadarr settings set ...
```

The webhook receives the freshly-written backup file as
`multipart/form-data`. Any reasonable receiver works:

- Backblaze B2's S3-compatible POST endpoint.
- A self-hosted `webhook` daemon that pipes into `aws s3 cp -`.
- A Discord webhook (yes, really — small libraries fit).

## Rotation

`backup.KEEP = 7`. After each successful backup, anything older than
the 7th most recent file in `$ARCADARR_DATA_DIR/backups/` is unlinked.
Bump `KEEP` in `services/backup.py` if you want longer retention; or
just have your webhook receiver archive externally and let Arcadarr
keep a small local rolling buffer.

## Restoring

### Plain backup

```sh
gunzip -k arcadarr-20260507T143022Z.db.gz
mv arcadarr-20260507T143022Z.db /var/lib/arcadarr/arcadarr.db
docker restart arcadarr
```

The next startup runs `_add_missing_columns` against the restored
DB, so a backup taken at v0.5.0 boots fine on a v0.7+ image — the
forward-only column migration brings the schema up to date.

### Encrypted backup

Use the built-in command:

```sh
docker exec -it arcadarr arcadarr decrypt-backup \
    /data/backups/arcadarr-20260507T143022Z.db.gz.enc \
    -o /data/backups/arcadarr-20260507T143022Z.db.gz
```

You'll be prompted for the passphrase (or set
`ARCADARR_BACKUP_PASSPHRASE`). Without `-o` it writes to standard output.
Then proceed as for the plain case.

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
2. **After each upgrade** — keep the pre-upgrade backup until the
   new version has been running cleanly for at least a week.

## Cross-references

- [`auth.md`](auth.md) — `security.backup_passphrase` is masked in
  the API and never shown in the UI after first set.
- [`architecture.md`](architecture.md) — backup runs as one of the
  eight asyncio loops.
