"""import_lists — custom JSON URL and another Arcadarr. HTTP is mocked."""

from __future__ import annotations

import json

import httpx
import pytest

from arcadarr import import_lists, runtime_config
from arcadarr.import_lists import arcadarr_instance, custom
from arcadarr.import_lists.base import ImportListError, normalise_entries

_RealClient = httpx.Client


@pytest.fixture
def http(monkeypatch):
    """Route every httpx.Client through a handler; records requests.

    All modules share one httpx module object, so patching it once here
    covers custom and arcadarr_instance alike."""
    state = {"handler": None, "requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        state["requests"].append(request)
        return state["handler"](request)

    def factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _RealClient(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "Client", factory)
    return state


def _json(data, status=200):
    return lambda request: httpx.Response(status, content=json.dumps(data).encode())


# ---------- normalise_entries ----------


def test_normalise_accepts_export_object_and_bare_array():
    assert normalise_entries({"games": [{"platform_slug": "snes", "title": "A"}]}) == [
        {"platform_slug": "snes", "title": "A"}
    ]
    assert normalise_entries([{"platform": "SNES", "title": " B ", "igdb_id": "12"}]) == [
        {"platform_slug": "snes", "title": "B", "igdb_id": 12}
    ]


def test_normalise_drops_bad_items_and_fields():
    rows = normalise_entries(
        [
            {"title": "No platform"},
            {"platform_slug": "snes"},
            "not an object",
            {"platform_slug": "snes", "title": "Ok", "igdb_id": "x", "monitored": False, "evil": 1},
        ]
    )
    assert rows == [{"platform_slug": "snes", "title": "Ok"}]


def test_normalise_rejects_wrong_shape():
    with pytest.raises(ImportListError):
        normalise_entries({"items": []})


# ---------- custom list ----------


def test_custom_unconfigured():
    assert custom.CustomList.from_config() is None
    assert import_lists.test_list("custom") == (False, "Custom list (JSON URL) isn't set up yet")


def test_custom_sync_adds_new_games(client, http):
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/rpgs.json")
    runtime_config.set_value(custom.AUTH_KEY, "Bearer t0ken")
    http["handler"] = _json(
        [
            {"platform_slug": "snes", "title": "Chrono Trigger", "igdb_id": 1234},
            {"platform_slug": "n64", "title": "Ocarina"},
            {"platform_slug": "nosuch", "title": "Ghost"},
        ]
    )

    summary = import_lists.sync()

    assert summary["added"] == 2 and summary["errors"] == 0
    row = summary["results"][0]
    assert row["list"] == "custom" and row["found"] == 3 and row["skipped"] == 1
    req = http["requests"][0]
    assert str(req.url) == "https://lists.example/rpgs.json"
    assert req.headers["Authorization"] == "Bearer t0ken"

    games = client.get("/api/games").json()
    items = games["items"] if isinstance(games, dict) else games
    by_title = {g["title"]: g for g in items}
    assert by_title["Chrono Trigger"]["monitored"] is True
    assert "Ocarina" in by_title


def test_custom_sync_is_additive_and_idempotent(client, http):
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    http["handler"] = _json({"games": [{"platform_slug": "snes", "title": "Chrono Trigger"}]})
    assert import_lists.sync()["added"] == 1
    again = import_lists.sync()
    assert again["added"] == 0
    assert again["results"][0]["already_had"] == 1


def test_monitor_setting_off_adds_unmonitored(client, http):
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    runtime_config.set_value(import_lists.MONITOR_KEY, "false")
    http["handler"] = _json([{"platform_slug": "snes", "title": "Chrono Trigger"}])
    import_lists.sync()
    games = client.get("/api/games").json()
    items = games["items"] if isinstance(games, dict) else games
    assert items[0]["monitored"] is False


def test_dry_run_adds_nothing(client, http):
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    http["handler"] = _json([{"platform_slug": "snes", "title": "Chrono Trigger"}])
    summary = import_lists.sync(dry_run=True)
    assert summary["added"] == 1 and summary["dry_run"] is True
    games = client.get("/api/games").json()
    items = games["items"] if isinstance(games, dict) else games
    assert items == []


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(500), "HTTP 500"),
        (httpx.Response(401), "check the API key"),
        (httpx.Response(200, content=b"<html>"), "isn't valid JSON"),
        (httpx.Response(200, content=b'{"nope": 1}'), "Expected a JSON array"),
    ],
)
def test_custom_errors_are_readable(http, response, message):
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    http["handler"] = lambda request: response
    ok, msg = import_lists.test_list("custom")
    assert ok is False and message in msg


def test_custom_network_error(http):
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")

    def boom(request):
        raise httpx.ConnectError("refused")

    http["handler"] = boom
    ok, msg = import_lists.test_list("custom")
    assert ok is False and "Could not reach" in msg


def test_custom_size_cap(http, monkeypatch):
    from arcadarr.import_lists import base

    monkeypatch.setattr(base, "MAX_BYTES", 10)
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    http["handler"] = lambda request: httpx.Response(200, content=b"[" + b" " * 100 + b"]")
    ok, msg = import_lists.test_list("custom")
    assert ok is False and "larger than" in msg


def test_custom_rejects_non_http_url(http):
    runtime_config.set_value(custom.URL_KEY, "file:///etc/passwd")
    ok, msg = import_lists.test_list("custom")
    assert ok is False and "http://" in msg
    assert http["requests"] == []


def test_one_failing_list_does_not_stop_the_other(client, http):
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    runtime_config.set_value(arcadarr_instance.URL_KEY, "http://other:6502")
    runtime_config.set_value(arcadarr_instance.API_KEY_KEY, "k" * 40)

    def handler(request):
        if request.url.host == "lists.example":
            return httpx.Response(503)
        return httpx.Response(200, json={"games": [{"platform_slug": "snes", "title": "Chrono Trigger"}]})

    http["handler"] = handler
    summary = import_lists.sync()
    assert summary["errors"] == 1 and summary["added"] == 1


# ---------- another Arcadarr ----------


def test_arcadarr_needs_url_and_key():
    runtime_config.set_value(arcadarr_instance.URL_KEY, "http://other:6502")
    assert arcadarr_instance.ArcadarrList.from_config() is None


def test_arcadarr_reads_export_with_api_key(client, http):
    runtime_config.set_value(arcadarr_instance.URL_KEY, "http://other:6502/")
    runtime_config.set_value(arcadarr_instance.API_KEY_KEY, "a" * 40)
    runtime_config.set_value(arcadarr_instance.PLATFORMS_KEY, "snes, gba")
    http["handler"] = _json(
        {
            "version": 1,
            "games": [
                {"platform_slug": "snes", "slug": "chrono-trigger", "title": "Chrono Trigger"},
                {"platform_slug": "gba", "title": "Golden Sun", "collections": ["RPGs"]},
                {"platform_slug": "n64", "title": "Ocarina"},
            ],
        }
    )

    summary = import_lists.sync(only="arcadarr")

    assert summary["added"] == 2
    req = http["requests"][0]
    assert req.url.path == "/api/lists/export"
    assert req.url.params["monitored_only"] == "true"
    assert req.headers["X-Api-Key"] == "a" * 40
    # Collections from the other instance are not copied over.
    assert client.get("/api/collections").json() in ([], {"items": []})


def test_arcadarr_monitored_only_off(http):
    runtime_config.set_value(arcadarr_instance.URL_KEY, "http://other:6502")
    runtime_config.set_value(arcadarr_instance.API_KEY_KEY, "a" * 40)
    runtime_config.set_value(arcadarr_instance.MONITORED_ONLY_KEY, "false")
    http["handler"] = _json({"games": []})
    assert import_lists.test_list("arcadarr") == (True, "Found 0 games")
    assert http["requests"][0].url.params["monitored_only"] == "false"


def test_arcadarr_not_an_arcadarr(http):
    runtime_config.set_value(arcadarr_instance.URL_KEY, "http://other:6502")
    runtime_config.set_value(arcadarr_instance.API_KEY_KEY, "a" * 40)
    http["handler"] = _json([{"platform_slug": "snes", "title": "x"}])
    ok, msg = import_lists.test_list("arcadarr")
    assert ok is False and "didn't answer like Arcadarr" in msg


def test_arcadarr_against_a_real_export(client, http):
    """Round trip: this instance's own export, read as another Arcadarr's."""
    client.post("/api/games", json={"title": "Chrono Trigger", "platform_slug": "snes"})
    exported = client.get("/api/lists/export?monitored_only=true").json()
    assert [g["title"] for g in exported["games"]] == ["Chrono Trigger"]
    entries = normalise_entries(exported)
    assert entries[0]["platform_slug"] == "snes" and entries[0]["slug"] == "chrono-trigger"


# ---------- API, settings, loop ----------


def test_api_sources_test_and_sync(client, http):
    rows = {r["name"]: r for r in client.get("/api/lists/sources").json()}
    assert rows["custom"]["configured"] is False and rows["arcadarr"]["configured"] is False

    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    http["handler"] = _json([{"platform_slug": "snes", "title": "Chrono Trigger"}])
    assert client.post("/api/lists/sources/custom/test").json() == {"ok": True, "message": "Found 1 game"}
    assert client.post("/api/lists/sources/nosuch/test").status_code == 404

    body = client.post("/api/lists/sources/sync?dry_run=true").json()
    assert body["dry_run"] is True and body["added"] == 1
    assert client.post("/api/lists/sources/sync").json()["added"] == 1


def test_settings_api_key_is_secret(client):
    res = client.put(
        "/api/settings",
        json={
            "values": {
                arcadarr_instance.URL_KEY: "http://other:6502",
                arcadarr_instance.API_KEY_KEY: "secret-value",
                custom.AUTH_KEY: "Bearer secret",
                "schedules.import_lists": "3600",
                "loops.import_lists.enabled": "true",
            }
        },
    )
    assert res.status_code == 200
    values = client.get("/api/settings").json()["values"]
    assert values[arcadarr_instance.URL_KEY] == "http://other:6502"
    assert values[arcadarr_instance.API_KEY_KEY] != "secret-value"
    assert values[custom.AUTH_KEY] != "Bearer secret"


def test_loop_listed_and_runnable(client, http):
    names = {r["name"] for r in client.get("/api/system/loops").json()}
    assert "import_lists" in names
    runtime_config.set_value(custom.URL_KEY, "https://lists.example/a.json")
    http["handler"] = _json([{"platform_slug": "snes", "title": "Chrono Trigger"}])
    run = client.post("/api/system/loops/import_lists/run").json()
    assert run["ok"] is True
    assert "added 1" in run["message"]
