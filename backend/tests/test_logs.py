"""Logs page: redaction, the in-memory buffer, log files and the API."""

from __future__ import annotations

import logging

import pytest

from arcadarr.services import logbuffer
from arcadarr.services.logbuffer import BufferHandler, redact


@pytest.mark.parametrize(
    "text, hidden",
    [
        ("GET http://prowlarr:9696/1/download?apikey=abc123def&link=x", "abc123def"),
        ("api_key=SECRETVALUE", "SECRETVALUE"),
        ('{"api_key": "k-123456"}', "k-123456"),
        ("X-Api-Key: madeupkeyforthetest", "madeupkeyforthetest"),
        ("password=hunter2 user=bob", "hunter2"),
        ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload", "eyJhbGciOiJIUzI1NiJ9.payload"),
        ("tracker https://t.example/announce/madeuppasskeyforthetest", "madeuppasskeyforthetest"),
        ("cookie mam_id=abcDEF123", "abcDEF123"),
    ],
)
def test_redact_hides_secrets(text, hidden):
    out = redact(text)
    assert hidden not in out
    assert "***" in out


def test_redact_leaves_plain_text():
    s = "Imported Super Mario 64 (USA) into /library/n64"
    assert redact(s) == s
    assert redact("") == ""


def _record(level, msg, name="arcadarr.test", exc_info=None):
    return logging.LogRecord(name, level, __file__, 1, msg, None, exc_info)


def test_buffer_filters_newest_first_and_pages():
    h = BufferHandler(capacity=100)
    h.emit(_record(logging.INFO, "first info"))
    h.emit(_record(logging.WARNING, "a warning about Zelda"))
    h.emit(_record(logging.ERROR, "an error", name="arcadarr.services.grab_sweep"))
    h.emit(_record(logging.DEBUG, "debug detail"))

    all_rows = h.query()
    assert [r["message"] for r in all_rows] == [
        "debug detail",
        "an error",
        "a warning about Zelda",
        "first info",
    ]
    assert all_rows[0]["id"] > all_rows[-1]["id"]

    assert [r["level"] for r in h.query(level="warning")] == ["ERROR", "WARNING"]
    assert [r["message"] for r in h.query(q="ZELDA")] == ["a warning about Zelda"]
    assert [r["message"] for r in h.query(q="grab_sweep")] == ["an error"]

    page1 = h.query(limit=2)
    page2 = h.query(limit=2, before_id=page1[-1]["id"])
    assert [r["message"] for r in page1 + page2] == [r["message"] for r in all_rows]

    assert h.counts()["WARNING"] == 1
    assert h.clear() == 4
    assert h.query() == []


def test_buffer_drops_oldest_at_capacity_and_redacts():
    h = BufferHandler(capacity=3)
    for i in range(5):
        h.emit(_record(logging.INFO, f"line {i} apikey=SECRET{i}"))
    rows = h.query()
    assert [r["message"].split(" apikey")[0] for r in rows] == ["line 4", "line 3", "line 2"]
    assert all("SECRET" not in r["message"] for r in rows)


def test_buffer_keeps_exception_text():
    h = BufferHandler()
    try:
        raise ValueError("bad token=madeuptoken")
    except ValueError:
        import sys

        h.emit(_record(logging.ERROR, "import failed", exc_info=sys.exc_info()))
    row = h.query()[0]
    assert "ValueError" in row["exception"]
    assert "madeuptoken" not in row["exception"]


@pytest.fixture
def logs_dir(tmp_path):
    logbuffer.uninstall()
    yield tmp_path / "logs"
    logbuffer.uninstall()


def test_install_writes_redacted_file_and_is_idempotent(logs_dir):
    d = logbuffer.install(logs_dir.parent)
    assert d == logs_dir
    assert logbuffer.install(logs_dir.parent) == logs_dir
    root = logging.getLogger()
    assert root.handlers.count(logbuffer.buffer) == 1

    old_level = root.level
    root.setLevel(logging.INFO)
    try:
        logging.getLogger("arcadarr.test").warning("grabbed with apikey=TOPSECRET")
    finally:
        root.setLevel(old_level)
    for h in root.handlers:
        h.flush()
    text = (logs_dir / "arcadarr.log").read_text(encoding="utf-8")
    assert "grabbed with apikey=***" in text
    assert "TOPSECRET" not in text
    assert [f["name"] for f in logbuffer.list_files()] == ["arcadarr.log"]


def test_file_path_rejects_other_names(logs_dir):
    logbuffer.install(logs_dir.parent)
    (logs_dir / "notes.txt").write_text("x")
    assert logbuffer.file_path("arcadarr.log") is not None
    for bad in ["notes.txt", "../arcadarr.db", "arcadarr.log/../../x", "arcadarr.log.0", ""]:
        assert logbuffer.file_path(bad) is None


def test_logs_api(logs_dir, client):
    logging.getLogger("arcadarr.test").error("api test line password=abc12345")
    r = client.get("/api/system/logs", params={"level": "error", "q": "api test line"})
    assert r.status_code == 200
    body = r.json()
    assert body["files_on"] is True
    assert body["entries"][0]["message"] == "api test line password=***"
    assert body["entries"][0]["level"] == "ERROR"

    assert client.get("/api/system/logs", params={"level": "loud"}).status_code == 400

    files = client.get("/api/system/logs/files").json()["files"]
    assert files and files[0]["name"] == "arcadarr.log"
    dl = client.get("/api/system/logs/files/arcadarr.log")
    assert dl.status_code == 200
    assert "abc12345" not in dl.text
    assert client.get("/api/system/logs/files/arcadarr.db").status_code == 404

    assert client.delete("/api/system/logs").json()["cleared"] >= 1


def test_app_info_lines_are_kept_and_shown_on_the_console(logs_dir, capsys):
    """Arcadarr never set a log level, so its INFO lines were dropped. install()
    gives the app logger one and keeps a console line for the container log."""
    root_level = logging.getLogger().level
    logbuffer.install(logs_dir.parent)
    logbuffer.install(logs_dir.parent)
    assert logging.getLogger("arcadarr").getEffectiveLevel() <= logging.INFO
    # Other libraries keep their own (quieter) level: install() leaves root alone.
    assert logging.getLogger().level == root_level
    logging.getLogger("arcadarr.services.grab_sweep").info("grabbed Mario token=SECRET99")
    assert logbuffer.buffer.query(q="grabbed Mario")[0]["message"] == "grabbed Mario token=***"
    err = capsys.readouterr().err
    assert err.count("grabbed Mario token=***") == 1
    assert "SECRET99" not in err
