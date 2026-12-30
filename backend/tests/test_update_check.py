"""The daily "new version available" check. HTTP is mocked: no test reaches
GitHub."""

from __future__ import annotations

import httpx
import pytest

from arcadarr import runtime_config
from arcadarr.services import update_check


def _client(body=None, status=200, seen=None, exc=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if exc is not None:
            raise exc
        return httpx.Response(status, json=body or {})

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def current(monkeypatch):
    monkeypatch.setattr(update_check, "__version__", "0.11.0")
    return "0.11.0"


def test_newer_release_is_offered(client, current):
    seen = []
    st = update_check.check_now(
        _client({"tag_name": "v0.12.0", "html_url": "https://example.test/r/v0.12.0"}, seen=seen)
    )
    assert st["update_available"] is True
    assert st["latest"] == "v0.12.0" and st["url"] == "https://example.test/r/v0.12.0"
    assert st["checked_at"]
    [req] = seen
    assert str(req.url) == update_check.RELEASES_URL
    # Nothing about this install goes out: no auth, no version.
    assert "authorization" not in req.headers
    assert req.headers["user-agent"] == "Arcadarr"
    assert not req.url.query
    # The API and the banner read the same state.
    assert client.get("/api/system/update").json()["update_available"] is True


@pytest.mark.parametrize(
    "body",
    [
        {"tag_name": "v1.0.0-rc1", "html_url": "x"},
        {"tag_name": "v1.0.0", "html_url": "x", "prerelease": True},
        {"tag_name": "v1.0.0", "html_url": "x", "draft": True},
    ],
)
def test_pre_releases_are_never_offered(client, current, body):
    assert update_check.check_now(_client(body))["update_available"] is False
    assert update_check.state()["latest"] is None


def test_same_or_older_is_not_offered(client, current):
    assert update_check.check_now(_client({"tag_name": "v0.11.0"}))["update_available"] is False
    assert update_check.check_now(_client({"tag_name": "v0.10.2"}))["update_available"] is False


def test_offline_fails_quietly_and_keeps_the_last_answer(client, current):
    update_check.check_now(_client({"tag_name": "v0.12.0", "html_url": "u"}))
    st = update_check.check_now(_client(exc=httpx.ConnectError("offline")))
    assert st["update_available"] is True and st["latest"] == "v0.12.0"
    st = update_check.check_now(_client(status=403))  # rate-limited
    assert st["latest"] == "v0.12.0"


def test_turned_off_sends_nothing(client, current):
    runtime_config.set_value(update_check.ENABLED_KEY, "false")
    seen = []
    st = update_check.check_now(_client({"tag_name": "v9.0.0"}, seen=seen))
    assert seen == [] and st["enabled"] is False and st["update_available"] is False
    # A version found before is not offered while the check is off.
    runtime_config.set_value(update_check.LATEST_TAG_KEY, "v9.0.0")
    assert update_check.state()["update_available"] is False


def test_setting_is_writable(client):
    res = client.put("/api/settings", json={"values": {"updates.check_enabled": "false"}})
    assert res.status_code == 200
    assert update_check.is_enabled() is False


@pytest.mark.parametrize(
    "latest,current,newer",
    [
        ("v1.0.0", "1.0.0-rc1", True),
        ("v1.0.0", "1.0.0", False),
        ("v0.12", "0.11.9", True),
        ("v0.11.10", "0.11.9", True),
        ("garbage", "0.11.0", False),
        # A beta of the next version is told about its own full release, never
        # about the older one it came after (Python would write 0.12.0b1;
        # Arcadarr keeps the tag's form).
        ("v0.12.0", "0.12.0-beta.1", True),
        ("v0.11.1", "0.12.0-beta.1", False),
    ],
)
def test_version_order(latest, current, newer):
    assert update_check.is_newer(latest, current) is newer


def test_notification_goes_out_once_per_version(client, current, monkeypatch):
    sent = []
    from arcadarr.services import notifications

    monkeypatch.setattr(notifications, "emit", lambda event, **ctx: sent.append((event, ctx)))
    st = update_check.check_now(_client({"tag_name": "v0.12.0", "html_url": "u"}))
    update_check._notify_once(st)
    update_check._notify_once(update_check.state())
    assert [e for e, _ in sent] == ["update_available"]
    assert sent[0][1]["latest"] == "v0.12.0"


def test_first_check_waits_after_start():
    # A restart never sends a request straight away (and tests never do).
    assert update_check.FIRST_CHECK_DELAY_SECONDS >= 300


# --- System > Updates: the release notes list --------------------------------

RELEASES = [
    {
        "tag_name": "v0.11.0",
        "name": "0.11.0",
        "body": "## Added\n- First public",
        "html_url": "u11",
        "published_at": "2026-12-01T00:00:00Z",
    },
    {"tag_name": "v0.12.0-beta.1", "prerelease": True, "body": "beta"},
    {
        "tag_name": "v0.12.0",
        "name": "0.12.0",
        "body": "## Fixed\n- Things",
        "html_url": "u12",
        "published_at": "2026-12-20T00:00:00Z",
    },
    {"tag_name": "v0.13.0", "draft": True},
]


def _list_client(body, status=200, seen=None, exc=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if exc is not None:
            raise exc
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_releases_lists_full_releases_newest_first(client, current):
    seen: list = []
    out = update_check.releases(_list_client(RELEASES, seen=seen))
    assert [r["version"] for r in out["releases"]] == ["0.12.0", "0.11.0"]
    assert out["releases"][0]["notes"].startswith("## Fixed")
    assert out["current"] == "0.11.0" and out["error"] is False
    req = seen[0]
    assert str(req.url) == update_check.RELEASES_LIST_URL
    # Anonymous: nothing about this install goes with it.
    assert req.headers["User-Agent"] == "Arcadarr"
    assert "authorization" not in req.headers and "0.11.0" not in str(req.url)


def test_releases_are_kept_and_not_refetched_while_fresh(client, current):
    update_check.releases(_list_client(RELEASES))
    seen: list = []
    out = update_check.releases(_list_client([], seen=seen))
    assert seen == [] and len(out["releases"]) == 2
    out = update_check.releases(_list_client([], seen=seen), force=True)
    assert len(seen) == 1 and out["releases"] == []


def test_releases_offline_keeps_the_last_list(client, current):
    update_check.releases(_list_client(RELEASES))
    out = update_check.releases(_list_client(None, exc=httpx.ConnectError("offline")), force=True)
    assert out["error"] is True and len(out["releases"]) == 2
    out = update_check.releases(_list_client({"message": "rate limited"}, status=403), force=True)
    assert out["error"] is True and len(out["releases"]) == 2


def test_releases_not_fetched_with_the_check_off(client, current):
    runtime_config.set_value(update_check.ENABLED_KEY, "false")
    seen: list = []
    out = update_check.releases(_list_client(RELEASES, seen=seen), force=True)
    assert seen == [] and out["enabled"] is False and out["releases"] == []


def test_releases_endpoint(client, current, monkeypatch):
    monkeypatch.setattr(update_check, "releases", lambda force=False: {"releases": [], "force": force})
    assert client.get("/api/system/update/releases?refresh=true").json()["force"] is True


def test_releases_mark_newer_and_a_beta_is_older_than_its_final(client, monkeypatch):
    monkeypatch.setattr(update_check, "__version__", "0.12.0-beta.1")
    out = update_check.releases(_list_client(RELEASES))
    assert [(r["version"], r["newer"]) for r in out["releases"]] == [("0.12.0", True), ("0.11.0", False)]
