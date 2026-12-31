"""``arcadarr`` CLI subcommands.

Stdlib argparse only — no new top-level dependency. ``main.run()``
dispatches into this module so ``arcadarr backup`` etc. work without
the operator starting the FastAPI server.

Each subcommand is a small ``cmd_<name>`` function. Add a new one by:

1. Writing ``cmd_foo(args) -> int`` that returns an exit code.
2. Registering it in ``COMMANDS`` below.
3. Wiring its argparse parser in ``build_parser``.

CLI commands run with the same ``settings`` + ``init_db`` setup as the
server, so they see the operator's existing config + database.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable

from . import outside_json
from .config import settings
from .db import SessionLocal, init_db


def _bootstrap(*, for_restore: bool = False) -> None:
    """Make sure the DB exists before any subcommand runs queries. A
    database Arcadarr can't open (from a newer Arcadarr, or an upgrade that
    couldn't back up or finish) stops the command with the reason, except
    for ``restore``, which is how to get out of that."""
    from . import migrations

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    try:
        init_db()
    except migrations.StartupProblem as exc:
        if for_restore:
            return
        print(f"{exc.title}. {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


# ---------- backup ----------


def cmd_backup(args) -> int:
    _bootstrap()
    from .services import backup

    summary = backup.run_backup()
    if summary.get("skipped"):
        print(f"Backup skipped: {summary.get('skip_reason') or 'no db yet'}")
        return 0
    print(
        f"Wrote {summary['path']} ({summary['size_bytes']} bytes, "
        f"{'encrypted' if summary['encrypted'] else 'plain'})"
    )
    if summary.get("webhook_ok"):
        print("Webhook delivery: ok")
    return 0


# ---------- platforms ----------


def cmd_platforms(args) -> int:
    _bootstrap()
    from sqlalchemy import select

    from .models import Platform

    if args.enable or args.disable:
        target = args.enable or args.disable
        with SessionLocal() as s:
            row = s.scalar(select(Platform).where(Platform.slug == target))
            if row is None:
                print(f"Unknown platform: {target}", file=sys.stderr)
                return 2
            row.enabled = bool(args.enable)
            s.commit()
            verb = "Enabled" if args.enable else "Disabled"
            print(f"{verb} {row.slug} ({row.name})")
        return 0

    with SessionLocal() as s:
        rows = s.scalars(select(Platform).order_by(Platform.name)).all()
        for r in rows:
            mark = " " if r.enabled is False else "✓"
            print(f"{mark}  {r.slug:<14}  {r.name}")
    return 0


# ---------- add ----------


def cmd_add(args) -> int:
    _bootstrap()
    from sqlalchemy import select

    from . import metadata
    from .api.games import create_game  # noqa: F401  (import-time side-effects)
    from .models import Platform

    # Sanity: confirm the platform exists if specified.
    if args.platform:
        with SessionLocal() as s:
            if s.scalar(select(Platform).where(Platform.slug == args.platform)) is None:
                print(f"Unknown platform: {args.platform}", file=sys.stderr)
                return 2

    from .models import MAX_TITLE, title_fits

    if args.manual and not title_fits(args.title):
        print(f"A game's title can be at most {MAX_TITLE} characters.", file=sys.stderr)
        return 2

    candidates = metadata.search_metadata(args.title, platform_slug=args.platform)
    if not candidates:
        print("No metadata candidates. Use --manual to create without provider linkage.", file=sys.stderr)
        if not args.manual:
            return 1

    if args.manual:
        if not args.platform:
            print("--manual requires --platform", file=sys.stderr)
            return 2
        from . import runtime_config  # noqa: F401
        from .db import SessionLocal as _SL
        from .models import Game

        with _SL() as s:
            slug = _slugify(args.title)
            g = Game(title=args.title, slug=slug, platform_id=_platform_id(s, args.platform))
            s.add(g)
            s.commit()
            print(f"Created game id={g.id} slug={g.slug}")
        return 0

    # Take the highest-scoring candidate when --yes; otherwise show
    # the top 5 and prompt.
    pick = candidates[0]
    if not args.yes:
        print("Top metadata candidates:")
        for i, c in enumerate(candidates[:5], 1):
            year = (c.release_date or "")[:4]
            print(
                f"  {i}. [{c.provider}] {c.title}"
                + (f" ({year})" if year else "")
                + (f"  {c.platform_slug}" if c.platform_slug else "")
            )
        choice = input("Pick a number (default 1, or q to abort): ").strip()
        if choice.lower() == "q":
            return 0
        try:
            pick = candidates[int(choice or "1") - 1]
        except (ValueError, IndexError):
            print("Bad choice.", file=sys.stderr)
            return 2

    # Defer to the same code path the API uses.
    from fastapi.testclient import TestClient

    from .main import create_app

    with TestClient(create_app()) as client:
        res = client.post(
            "/api/games",
            json={
                "provider": pick.provider,
                "provider_id": pick.provider_id,
                "platform_slug": pick.platform_slug or args.platform,
                "title": pick.title,
            },
        )
        if res.status_code >= 300:
            print(f"Add failed: HTTP {res.status_code} {res.text}", file=sys.stderr)
            return 1
        body = outside_json.of(res)
        print(f"Added: id={body['id']} title={body['title']}")
    return 0


def _platform_id(session, slug: str) -> int:
    from sqlalchemy import select

    from .models import Platform

    p = session.scalar(select(Platform).where(Platform.slug == slug))
    if p is None:
        raise SystemExit(f"Unknown platform: {slug}")
    return p.id


def _slugify(text: str) -> str:
    import re

    out = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return out or "untitled"


# ---------- search ----------


def cmd_search(args) -> int:
    _bootstrap()
    from . import metadata

    candidates = metadata.search_metadata(args.title, platform_slug=args.platform)
    if args.json:
        out = [
            {
                "provider": c.provider,
                "provider_id": c.provider_id,
                "title": c.title,
                "platform_slug": c.platform_slug,
                "release_date": c.release_date,
                "developer": c.developer,
                "publisher": c.publisher,
            }
            for c in candidates
        ]
        print(json.dumps(out, indent=2))
        return 0
    if not candidates:
        print("No matches.")
        return 1
    for c in candidates[:20]:
        year = (c.release_date or "")[:4]
        print(
            f"[{c.provider:<14}] {c.title}"
            + (f" ({year})" if year else "")
            + (f"  {c.platform_slug}" if c.platform_slug else "")
        )
    return 0


# ---------- queue ----------


def cmd_queue(args) -> int:
    _bootstrap()
    from sqlalchemy import select

    from .models import Grab, GrabStatus

    states = (GrabStatus.GRABBED, GrabStatus.DOWNLOADING, GrabStatus.IMPORTING)
    with SessionLocal() as s:
        rows = s.scalars(
            select(Grab).where(Grab.status.in_(states)).order_by(Grab.created_at.desc()),
        ).all()
        if not rows:
            print("Queue is empty.")
            return 0
        for r in rows:
            print(f"[{r.status.value:<11}] {r.release_title}")
    return 0


# ---------- lists export ----------


def cmd_lists_export(args) -> int:
    _bootstrap()
    from .api.lists import _build_export

    with SessionLocal() as s:
        payload = _build_export(s, monitored_only=args.monitored_only)
    print(json.dumps(payload, indent=2 if args.pretty else None))
    return 0


# ---------- settings ----------


def cmd_settings(args) -> int:
    _bootstrap()
    from . import runtime_config
    from .api.settings import SECRET_KEYS, WRITABLE_KEYS

    if args.action == "get":
        if args.key:
            value = runtime_config.get_with_fallback(args.key)
            if args.key in SECRET_KEYS and value:
                print("***")
            else:
                print(value if value is not None else "")
            return 0
        # Dump all visible keys.
        for key in sorted(WRITABLE_KEYS):
            value = runtime_config.get_with_fallback(key)
            if value is None:
                continue
            shown = "***" if key in SECRET_KEYS else value
            print(f"{key} = {shown}")
        return 0

    # set
    if not args.key or args.value is None:
        print("`settings set` requires --key and --value", file=sys.stderr)
        return 2
    if args.key not in WRITABLE_KEYS:
        print(f"Refusing to write non-allowlisted key: {args.key}", file=sys.stderr)
        return 2
    runtime_config.set_value(args.key, args.value)
    print(f"Saved {args.key}")
    return 0


# ---------- migrate-db ----------


def cmd_migrate_db(args) -> int:
    """Copy every table from the current SQLite DB into a target URL.

    Useful for moving an existing install onto Postgres without losing
    history. The destination must be reachable + accept connections;
    we ``Base.metadata.create_all`` on it first, then copy rows in
    topological order so foreign keys land valid.
    """
    from sqlalchemy import create_engine, insert
    from sqlalchemy.orm import Session as _Session

    from . import db as db_module
    from .models import Base

    if not args.to:
        print("--to is required (target SQLAlchemy URL).", file=sys.stderr)
        return 2

    # Source = current settings (typically SQLite at ARCADARR_DATA_DIR).
    _bootstrap()
    source_engine = db_module.get_engine()
    source_url = str(source_engine.url)

    if args.to == source_url:
        print("--to URL matches the current database. Nothing to do.")
        return 0

    from sqlalchemy.engine import make_url

    try:
        shown_target = make_url(args.to).render_as_string(hide_password=True)
    except Exception:
        shown_target = "(an address that can't be read)"
    print(f"Source: {source_url}")
    print(f"Target: {shown_target}")  # never the password

    try:
        from .db import ENGINE_ARGS

        target_engine = create_engine(args.to, **ENGINE_ARGS)
    except Exception as e:
        print(f"Could not build engine for target URL: {e}", file=sys.stderr)
        return 1

    from sqlalchemy import func, select

    from . import migrations

    # Look at the target before changing anything in it.
    try:
        held = _what_the_target_holds(target_engine)
    except Exception as e:
        print(f"Could not reach the target database: {db_module.error_words(e)}", file=sys.stderr)
        return 1
    if held["foreign"]:
        print(
            "The target has tables with Arcadarr's names but isn't an Arcadarr database: "
            + ", ".join(held["foreign"])
            + ".\nIt belongs to something else. Nothing was changed. Give an empty database.",
            file=sys.stderr,
        )
        return 1
    replace = bool(getattr(args, "replace", False))
    if held["rows"] and not replace:
        print(
            "The target already holds an Arcadarr database: "
            + _counts_in_words(held["rows"])
            + ".\nNothing was changed. To empty it and copy this one over it, run again with --replace.",
            file=sys.stderr,
        )
        return 1
    if not args.yes:
        question = (
            f"Empty the target ({_counts_in_words(held['rows'])}) and copy this database over it? [y/N] "
            if held["rows"]
            else "Copy this database to the target? [y/N] "
        )
        if input(question).strip().lower() not in ("y", "yes"):
            print("Aborted. Nothing was changed.")
            return 0

    # Create schema on the target.
    print("Creating schema on target…")
    try:
        Base.metadata.create_all(target_engine)
        db_module._add_missing_columns(target_engine)
        migrations._meta.create_all(target_engine)
    except Exception as e:
        print(f"Could not reach the target database: {db_module.error_words(e)}", file=sys.stderr)
        return 1

    # Copy in dependency order so foreign keys resolve. The migrations' own
    # table goes too: without it the first start on the target would run
    # every migration again over the copied rows.
    tables_in_order = list(Base.metadata.sorted_tables) + [migrations.schema_migrations]

    with _Session(source_engine) as src:
        source_rows = {t.name: [dict(r) for r in src.execute(t.select()).mappings()] for t in tables_in_order}

    # Every value checked against the target's own columns first: SQLite
    # keeps text of any length, a NUL and any whole number, where Postgres
    # refuses them. Nothing is copied when one doesn't fit.
    problems = _values_that_dont_fit(target_engine, tables_in_order, source_rows)
    if problems:
        print("\nThese values don't fit the target database:", file=sys.stderr)
        for line in problems[:30]:
            print(f"  {line}", file=sys.stderr)
        if len(problems) > 30:
            print(f"  … and {len(problems) - 30} more", file=sys.stderr)
        print("Nothing was copied. Change those in Arcadarr first, then run this again.", file=sys.stderr)
        return 1

    summary: dict[str, int] = {}
    with _Session(target_engine) as dst:
        # Only with --replace does the target hold rows here. Children before
        # parents, or a foreign key refuses the delete. One transaction with
        # the copy: a run that stops part way leaves the target as it was.
        if held["rows"]:
            for table in reversed(tables_in_order):
                dst.execute(table.delete())
        for table in tables_in_order:
            rows = source_rows[table.name]
            if rows:
                dst.execute(insert(table), rows)
            summary[table.name] = len(rows)
            if rows:
                print(f"  {table.name}: {len(rows)} rows")
        dst.commit()

    # Every table holds what the source held.
    with _Session(target_engine) as dst:
        wrong = [
            f"{t.name}: {got} of {summary[t.name]}"
            for t in tables_in_order
            if (got := dst.scalar(select(func.count()).select_from(t))) != summary[t.name]
        ]
    if wrong:
        print("\nThe row counts don't match after copying:", file=sys.stderr)
        for line in wrong:
            print(f"  {line}", file=sys.stderr)
        return 1

    # Postgres tables with serial PKs need their sequences bumped past
    # the highest copied id so subsequent INSERTs don't collide.
    if target_engine.dialect.name == "postgresql":
        print("Adjusting Postgres sequences…")
        with target_engine.begin() as conn:
            for table in tables_in_order:
                if "id" not in table.c:
                    continue
                conn.execute(_pg_seq_reset_sql(table.name))

    print(
        f"\nDone. Migrated {sum(summary.values())} rows across "
        f"{sum(1 for v in summary.values() if v)} tables."
    )
    print("\nNext steps:")
    # Not the address itself: it holds the password.
    print("  1. Set ARCADARR_DATABASE_URL to the address you gave --to.")
    print("  2. Restart Arcadarr.")
    print("  3. (Optional) Verify by browsing the UI; the live row counts should match.")
    return 0


# Tables every Arcadarr database has had since its first version.
_ALWAYS_THERE = ("platform", "game", "edition", "grab", "setting", "quality_profile")


def _what_the_target_holds(engine) -> dict:
    """What's in the target already, before anything is made there.

    ``foreign``: tables with Arcadarr's names that aren't Arcadarr's: never
    touched, not even by --replace or create_all. ``rows``: our tables that
    hold rows, by name, in an Arcadarr database.

    The name alone proves nothing (Rails, golang-migrate and dbmate keep a
    ``schema_migrations`` too, and ``users`` is common). An Arcadarr database
    has our migrations table with exactly its columns and every table of
    ours from the first version; its other tables may have fewer columns (an
    older version). Without our migrations table, only what a first run that
    stopped part way leaves goes on: our tables with exactly our columns,
    all empty."""
    from sqlalchemy import func, inspect, select

    from . import migrations
    from .models import Base

    ours = {t.name: t for t in [*Base.metadata.sorted_tables, migrations.schema_migrations]}
    insp = inspect(engine)
    present = sorted(n for n in insp.get_table_names() if n in ours)
    if not present:
        return {"foreign": [], "rows": {}}
    columns = {n: {c["name"] for c in insp.get_columns(n)} for n in present}
    rows: dict[str, int] = {}
    with engine.connect() as conn:
        for name in present:
            n = conn.scalar(select(func.count()).select_from(ours[name]))
            if n:
                rows[name] = n

    marker = migrations.schema_migrations.name
    arcadarr_db = (
        marker in present
        and columns[marker] == set(migrations.schema_migrations.c.keys())
        and all(t in present for t in _ALWAYS_THERE)
    )
    if arcadarr_db:
        rows.pop(marker, None)
        return {"foreign": [], "rows": rows}
    half_made = (
        marker not in present and not rows and all(columns[n] == set(ours[n].c.keys()) for n in present)
    )
    if half_made:
        return {"foreign": [], "rows": {}}
    return {"foreign": present, "rows": {}}


def _counts_in_words(rows: dict[str, int]) -> str:
    first = ("game", "edition", "grab", "platform", "users")
    named = [f"{rows[t]} {t} rows" for t in first if t in rows]
    rest = sum(v for k, v in rows.items() if k not in first)
    if rest:
        named.append(f"{rest} rows in other tables")
    return ", ".join(named) or "no rows"


_INT_RANGE = {"SMALLINT": 2**15, "INTEGER": 2**31, "BIGINT": 2**63}


def _values_that_dont_fit(target_engine, tables, source_rows: dict[str, list[dict]]) -> list[str]:
    """Each source value the target's column would refuse, in words: text
    longer than the column (unless the model cuts it, models.Clipped), text
    with a NUL on Postgres, or a whole number past the column's range."""
    from sqlalchemy import inspect

    from .models import Clipped

    insp = inspect(target_engine)
    postgres = target_engine.dialect.name == "postgresql"
    out: list[str] = []
    for table in tables:
        rows = source_rows[table.name]
        if not rows:
            continue
        live = {c["name"]: c["type"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            kind = live.get(col.name)
            if kind is None:
                continue
            length = getattr(kind, "length", None)
            if isinstance(col.type, Clipped) or not postgres:
                length = None  # cut to fit on the way in; SQLite keeps any length
            limit = _INT_RANGE.get(type(kind).__name__.upper()) if postgres else None
            for row in rows:
                v = row.get(col.name)
                where = f"{table.name}.{col.name} (row {row.get('id', '?')})"
                if isinstance(v, str):
                    if length and len(v) > length:
                        out.append(f"{where}: {len(v)} characters; the column holds {length}")
                    if postgres and "\x00" in v:
                        out.append(f"{where}: has a NUL character, which Postgres can't hold")
                elif isinstance(v, int) and not isinstance(v, bool) and limit and not -limit <= v < limit:
                    out.append(f"{where}: {v} is past what the column holds")
    return out


def _pg_seq_reset_sql(table_name: str):
    """Return a SQL text() that bumps a Postgres sequence past the
    table's max id. Idempotent and safe on tables whose sequences are
    already healthy."""
    from sqlalchemy import text

    # pg_get_serial_sequence returns the canonical sequence name even
    # when the operator's schema search-path is non-default.
    # (table_name is only ever a table of Arcadarr's own models, from
    # Base.metadata.sorted_tables in cmd_migrate_db; nothing typed reaches it)
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    return text(
        f"""
        SELECT setval(
            pg_get_serial_sequence('"{table_name}"', 'id'),
            COALESCE((SELECT MAX(id) FROM "{table_name}"), 1),
            true
        )
        """
    )


# ---------- decrypt-backup ----------


def cmd_decrypt_backup(args) -> int:
    """Decrypt an encrypted backup (.enc) back to the plain .db.gz.
    The passphrase comes from ARCADARR_BACKUP_PASSPHRASE or a prompt."""
    import getpass
    import os
    from pathlib import Path

    from .services import backup

    src = Path(args.file)
    if not src.is_file():
        print(f"No such file: {src}", file=sys.stderr)
        return 1
    passphrase = os.environ.get("ARCADARR_BACKUP_PASSPHRASE") or getpass.getpass("Backup passphrase: ")
    try:
        plain = backup.decrypt_blob(src.read_bytes(), passphrase)
    except Exception:
        print("Could not decrypt: wrong passphrase, or not an Arcadarr backup.", file=sys.stderr)
        return 1
    if args.output:
        Path(args.output).write_bytes(plain)
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        sys.stdout.buffer.write(plain)
        sys.stdout.buffer.flush()
    return 0


# ---------- restore ----------


def cmd_restore(args) -> int:
    """Replace the database with a backup. Takes a fresh backup of the
    current one first. Stop Arcadarr before running it, and start it after.
    An encrypted backup's passphrase comes from --passphrase-env's variable
    (ARCADARR_BACKUP_PASSPHRASE by default), the passphrase saved in
    Settings, or a prompt."""
    import getpass
    import os
    from pathlib import Path

    from .services import backup

    src = Path(args.file)
    if not src.is_file():
        print(f"No such file: {src}", file=sys.stderr)
        return 1
    print(
        "Restoring replaces everything in Arcadarr (games, settings, keys) with the backup.\n"
        "A backup contains your keys and passwords: keep backup files private.\n"
        "Stop Arcadarr first; a fresh backup of the current database is taken before restoring.",
        file=sys.stderr,
    )
    if not args.yes:
        answer = input(f"Restore {src.name}? Type yes to continue: ")
        if answer.strip().lower() != "yes":
            print("Nothing changed.", file=sys.stderr)
            return 1
    _bootstrap(for_restore=True)
    blob = src.read_bytes()
    passphrase = os.environ.get(args.passphrase_env) or None
    try:
        result = backup.restore_bytes(blob, passphrase)
    except backup.RestoreError as exc:
        if "Enter its passphrase" in str(exc) or "Wrong passphrase" in str(exc):
            passphrase = getpass.getpass("Backup passphrase: ")
            try:
                result = backup.restore_bytes(blob, passphrase)
            except backup.RestoreError as exc2:
                print(f"Not restored: {exc2}", file=sys.stderr)
                return 1
        else:
            print(f"Not restored: {exc}", file=sys.stderr)
            return 1
    safety = result.get("safety_backup")
    print(f"Restored {src.name}.", file=sys.stderr)
    if safety:
        print(f"The database from before is saved as {safety} in the backups folder.", file=sys.stderr)
    print("Start Arcadarr again.", file=sys.stderr)
    return 0


# ---------- dispatcher ----------


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "backup": cmd_backup,
    "platforms": cmd_platforms,
    "add": cmd_add,
    "search": cmd_search,
    "queue": cmd_queue,
    "lists-export": cmd_lists_export,
    "settings": cmd_settings,
    "migrate-db": cmd_migrate_db,
    "decrypt-backup": cmd_decrypt_backup,
    "restore": cmd_restore,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="arcadarr")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("serve", help="Run the FastAPI server (default).")
    p_ra = sub.add_parser("reset-auth", help="Let one admin set a new password (others keep theirs).")
    p_ra.add_argument("--name", help="The admin to reset (default: the first admin).")

    sub.add_parser("backup", help="Take a backup right now (skips on non-SQLite).")

    p_dec = sub.add_parser("decrypt-backup", help="Decrypt an encrypted backup (.enc) to .db.gz.")
    p_dec.add_argument("file", help="The .db.gz.enc file.")
    p_dec.add_argument("-o", "--output", help="Write here instead of to standard output.")

    p_res = sub.add_parser(
        "restore",
        help="Replace the database with a backup (contains your keys, keep private).",
    )
    p_res.add_argument("file", help="A backup: .db.gz, .db.gz.enc, or a bare .db.")
    p_res.add_argument("--yes", "-y", action="store_true", help="Don't ask for confirmation.")
    p_res.add_argument(
        "--passphrase-env",
        default="ARCADARR_BACKUP_PASSPHRASE",
        metavar="VAR",
        help="Environment variable holding an encrypted backup's passphrase.",
    )

    p_pl = sub.add_parser("platforms", help="List platforms or toggle enabled.")
    p_pl.add_argument("--enable", metavar="SLUG", help="Enable a platform.")
    p_pl.add_argument("--disable", metavar="SLUG", help="Disable a platform.")

    p_add = sub.add_parser("add", help="Search metadata + create a game.")
    p_add.add_argument("title")
    p_add.add_argument("--platform", metavar="SLUG", help="Restrict search.")
    p_add.add_argument("--yes", "-y", action="store_true", help="Use top candidate without prompting.")
    p_add.add_argument(
        "--manual", action="store_true", help="Skip metadata search; create with title + platform only."
    )

    p_search = sub.add_parser("search", help="Search metadata providers.")
    p_search.add_argument("title")
    p_search.add_argument("--platform", metavar="SLUG")
    p_search.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    sub.add_parser("queue", help="List active grabs.")

    p_le = sub.add_parser("lists-export", help="Export library as JSON.")
    p_le.add_argument("--monitored-only", action="store_true")
    p_le.add_argument("--pretty", action="store_true")

    p_set = sub.add_parser("settings", help="Get / set operator settings.")
    p_set.add_argument("action", choices=["get", "set"])
    p_set.add_argument("--key", help="Setting key.")
    p_set.add_argument("--value", help="Setting value (string).")

    p_mig = sub.add_parser(
        "migrate-db",
        help="Copy every table from the current DB into a target SQLAlchemy URL.",
    )
    p_mig.add_argument(
        "--to",
        required=True,
        metavar="URL",
        help="Target URL, e.g. postgresql+psycopg://user:pw@host/arcadarr",
    )
    p_mig.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip the confirmation prompt. Never empties a target that holds rows.",
    )
    p_mig.add_argument(
        "--replace",
        action="store_true",
        help="EMPTY the target first when it already holds an Arcadarr database, then copy over it.",
    )

    return parser


def dispatch(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cmd = args.cmd
    if cmd in COMMANDS:
        return COMMANDS[cmd](args)
    return -1  # signal "fall back to main.run's handling"
