"""Telegram, Gotify, Apprise, Pushbullet, Signal, Notifiarr, Join, Prowl,
Pushcut, Pushsafer, Simplepush, Mailgun, SendGrid and Custom Script.

HTTP is answered by an httpx.MockTransport swapped into each channel's
module; nothing leaves the machine. The custom script is a real script in
tmp_path.
"""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import parse_qs

import httpx
import pytest

from arcadarr import notifications, runtime_config
from arcadarr.notifications import (
    apprise,
    custom_script,
    gotify,
    join,
    mailgun,
    notifiarr,
    prowl,
    pushbullet,
    pushcut,
    pushsafer,
    sendgrid,
    signal_cli,
    simplepush,
    telegram,
)

CTX = {"title": "Chrono Trigger", "region": "USA", "platform": "snes"}


class Capture:
    def __init__(self, response=None):
        self.requests: list[httpx.Request] = []
        self.response = response or httpx.Response(200, json={})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]

    def json(self):
        return json.loads(self.last.content)

    def form(self):
        return {k: v[0] if len(v) == 1 else v for k, v in parse_qs(self.last.content.decode()).items()}


def _mock(monkeypatch, module, cap: Capture):
    real = httpx.Client
    monkeypatch.setattr(module.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(cap), **kw))


def _configure(values: dict):
    for k, v in values.items():
        runtime_config.set_value(k, v)


# (module, class, settings, expected-response) for the HTTP channels
CASES = [
    (telegram, {"notifications.telegram.bot_token": "123:abc", "notifications.telegram.chat_id": "-1001"}),
    (gotify, {"notifications.gotify.url": "http://gotify.test", "notifications.gotify.app_token": "tok"}),
    (
        apprise,
        {"notifications.apprise.url": "http://apprise.test", "notifications.apprise.config_key": "arc"},
    ),
    (pushbullet, {"notifications.pushbullet.access_token": "o.abc"}),
    (
        signal_cli,
        {
            "notifications.signal.url": "http://signal.test:8080",
            "notifications.signal.sender_number": "+15550001",
            "notifications.signal.recipients": "+15550002, +15550003",
        },
    ),
    (
        notifiarr,
        {"notifications.notifiarr.api_key": "key", "notifications.notifiarr.discord_channel": "123456"},
    ),
    (join, {"notifications.join.api_key": "jk"}),
    (prowl, {"notifications.prowl.api_key": "pk"}),
    (
        pushcut,
        {"notifications.pushcut.api_key": "pc", "notifications.pushcut.notification_name": "Arcadarr Alert"},
    ),
    (pushsafer, {"notifications.pushsafer.private_key": "ps"}),
    (simplepush, {"notifications.simplepush.key": "sp"}),
    (
        mailgun,
        {
            "notifications.mailgun.api_key": "mg",
            "notifications.mailgun.domain": "mg.example.com",
            "notifications.mailgun.from_addr": "arcadarr@example.com",
            "notifications.mailgun.to_addr": "me@example.com",
        },
    ),
    (
        sendgrid,
        {
            "notifications.sendgrid.api_key": "SG.x",
            "notifications.sendgrid.from_addr": "arcadarr@example.com",
            "notifications.sendgrid.to_addr": "me@example.com, you@example.com",
        },
    ),
]

OK_BODIES = {
    prowl: httpx.Response(
        200, text='<?xml version="1.0"?><prowl><success code="200" remaining="999"/></prowl>'
    ),
    pushsafer: httpx.Response(200, json={"status": 1, "success": "message transmitted"}),
    simplepush: httpx.Response(200, json={"status": "OK"}),
    join: httpx.Response(200, json={"success": True}),
    sendgrid: httpx.Response(202),
}


def _channel_class(module):
    return next(c for c in notifications.CHANNEL_CLASSES if c.__module__ == module.__name__)


def test_registry_has_twenty_channels():
    assert len(notifications.CHANNELS) == 20
    for name in (
        "telegram",
        "gotify",
        "apprise",
        "pushbullet",
        "signal",
        "notifiarr",
        "join",
        "prowl",
        "pushcut",
        "pushsafer",
        "simplepush",
        "mailgun",
        "sendgrid",
        "custom_script",
    ):
        assert name in notifications.CHANNELS


def test_secrets_are_masked_and_writable():
    from arcadarr.api.settings import SECRET_KEYS, WRITABLE_KEYS

    for module, values in CASES:
        for key in values:
            assert key in WRITABLE_KEYS
        for key in module.SECRET_SETTINGS:
            assert key in SECRET_KEYS
    assert "notifications.custom_script.path" in WRITABLE_KEYS


@pytest.mark.parametrize("module,values", CASES, ids=[m.__name__.rsplit(".", 1)[1] for m, _ in CASES])
def test_unconfigured_then_configured(module, values):
    cls = _channel_class(module)
    assert cls.from_config() is None
    _configure(values)
    assert cls.from_config() is not None


@pytest.mark.parametrize("module,values", CASES, ids=[m.__name__.rsplit(".", 1)[1] for m, _ in CASES])
def test_send_and_test_button(module, values, monkeypatch):
    _configure(values)
    cap = Capture(OK_BODIES.get(module))
    _mock(monkeypatch, module, cap)
    ch = _channel_class(module).from_config()
    assert ch.send("imported", CTX) is True
    ok, _ = ch.test()
    assert ok
    assert len(cap.requests) == 2


@pytest.mark.parametrize("module,values", CASES, ids=[m.__name__.rsplit(".", 1)[1] for m, _ in CASES])
def test_http_error_fails_test_button(module, values, monkeypatch):
    _configure(values)
    _mock(monkeypatch, module, Capture(httpx.Response(401, text="bad key")))
    ok, msg = _channel_class(module).from_config().test()
    assert not ok and "401" in msg


def test_dispatch_reaches_new_channels(monkeypatch):
    _configure(CASES[0][1])
    _configure(CASES[1][1])
    cap = Capture()
    _mock(monkeypatch, telegram, cap)  # every channel shares the httpx module
    assert notifications.dispatch("imported", CTX) == {"telegram": True, "gotify": True}


def test_test_endpoint_for_new_channel(client, monkeypatch):
    _configure(CASES[1][1])
    _mock(monkeypatch, gotify, Capture())
    r = client.post("/api/notifications/test/gotify")
    assert r.json()["ok"] is True
    assert any(c["name"] == "gotify" and c["configured"] for c in client.get("/api/notifications").json())


# ---------- request shapes ----------


def test_telegram_request(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, telegram, cap)
    telegram.TelegramChannel("123:abc", "-1001", topic_id="7").send(
        "grab_failed", {"title": "X", "reason": "r"}
    )
    assert str(cap.last.url) == "https://api.telegram.org/bot123:abc/sendMessage"
    body = cap.json()
    assert body["chat_id"] == "-1001" and body["message_thread_id"] == 7
    assert body["disable_notification"] is False
    assert "Grab failed" in body["text"]


def test_gotify_request(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, gotify, cap)
    gotify.GotifyChannel("http://g.test/", "tok", priority=4).send("bad_dump_detected", CTX)
    assert str(cap.last.url) == "http://g.test/message"
    assert cap.last.headers["x-gotify-key"] == "tok"
    assert cap.json()["priority"] == 8


def test_apprise_stateless_urls(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, apprise, cap)
    apprise.AppriseChannel("http://a.test", notify_urls="tgram://x/y", tags="games").send("imported", CTX)
    assert str(cap.last.url) == "http://a.test/notify"
    assert cap.json() | {} == {
        "title": "Game imported",
        "body": "Imported: Chrono Trigger (USA)",
        "type": "success",
        "tag": "games",
        "urls": "tgram://x/y",
    }


def test_pushbullet_request(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, pushbullet, cap)
    pushbullet.PushbulletChannel("o.abc", device_iden="dev1").send("imported", CTX)
    assert cap.last.headers["access-token"] == "o.abc"
    assert cap.json()["type"] == "note" and cap.json()["device_iden"] == "dev1"


def test_signal_request(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, signal_cli, cap)
    signal_cli.SignalChannel("http://s.test", "+1", ["+2", "group.abc"]).send("imported", CTX)
    assert str(cap.last.url) == "http://s.test/v2/send"
    assert cap.json()["recipients"] == ["+2", "group.abc"] and cap.json()["number"] == "+1"


def test_notifiarr_request(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, notifiarr, cap)
    notifiarr.NotifiarrChannel("key", "123").send("imported", CTX)
    assert cap.last.headers["x-api-key"] == "key"
    assert cap.json()["discord"]["ids"]["channel"] == 123


def test_join_request(monkeypatch):
    cap = Capture(OK_BODIES[join])
    _mock(monkeypatch, join, cap)
    join.JoinChannel("jk", "dev1,dev2").send("imported", CTX)
    form = cap.form()
    assert form["apikey"] == "jk" and form["deviceIds"] == "dev1,dev2"


def test_join_refusal(monkeypatch):
    _mock(
        monkeypatch, join, Capture(httpx.Response(200, json={"success": False, "errorMessage": "no device"}))
    )
    ok, msg = join.JoinChannel("jk").test()
    assert not ok and "no device" in msg


def test_prowl_request_and_refusal(monkeypatch):
    cap = Capture(OK_BODIES[prowl])
    _mock(monkeypatch, prowl, cap)
    prowl.ProwlChannel("pk").send("import_failed", {"title": "X", "reason": "y"})
    assert cap.form()["priority"] == "1" and cap.form()["application"] == "Arcadarr"
    _mock(
        monkeypatch, prowl, Capture(httpx.Response(200, text='<prowl><error code="401">bad</error></prowl>'))
    )
    assert prowl.ProwlChannel("pk").test()[0] is False


def test_pushcut_request(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, pushcut, cap)
    pushcut.PushcutChannel("pc", "Arcadarr Alert").send("imported", CTX)
    assert cap.last.url.raw_path == b"/v1/notifications/Arcadarr%20Alert"
    assert cap.last.headers["api-key"] == "pc"


def test_pushsafer_refusal(monkeypatch):
    _mock(monkeypatch, pushsafer, Capture(httpx.Response(200, json={"status": 0, "error": "invalid key"})))
    ok, msg = pushsafer.PushsaferChannel("bad").test()
    assert not ok and "invalid key" in msg


def test_simplepush_request(monkeypatch):
    cap = Capture(OK_BODIES[simplepush])
    _mock(monkeypatch, simplepush, cap)
    simplepush.SimplepushChannel("sp", event="games").send("imported", CTX)
    assert cap.json() == {
        "key": "sp",
        "title": "Game imported",
        "msg": "Imported: Chrono Trigger (USA)",
        "event": "games",
    }


def test_mailgun_request(monkeypatch):
    cap = Capture()
    _mock(monkeypatch, mailgun, cap)
    mailgun.MailgunChannel("mg", "mg.example.com", "a@example.com", "b@example.com", eu=True).send(
        "imported", CTX
    )
    assert str(cap.last.url) == "https://api.eu.mailgun.net/v3/mg.example.com/messages"
    assert cap.last.headers["authorization"].startswith("Basic ")
    assert cap.form()["subject"] == "[Arcadarr] Game imported"


def test_sendgrid_request(monkeypatch):
    cap = Capture(OK_BODIES[sendgrid])
    _mock(monkeypatch, sendgrid, cap)
    sendgrid.SendGridChannel("SG.x", "a@example.com", "b@example.com, c@example.com").send("imported", CTX)
    assert cap.last.headers["authorization"] == "Bearer SG.x"
    assert cap.json()["personalizations"][0]["to"] == [{"email": "b@example.com"}, {"email": "c@example.com"}]


# ---------- custom script ----------


@pytest.fixture
def script(tmp_path):
    out = tmp_path / "out.json"
    if os.name == "nt":
        path = tmp_path / "hook.cmd"
        path.write_text(f'@"{sys.executable}" "{tmp_path / "hook.py"}"\n')
    else:
        path = tmp_path / "hook.sh"
        path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path / "hook.py"}"\n')
        path.chmod(0o755)
    (tmp_path / "hook.py").write_text(
        "import json, os, sys\n"
        f"open(r'{out}', 'w').write(json.dumps({{k: v for k, v in os.environ.items() if k.lower().startswith('arcadarr_')}}))\n"
        "sys.exit(int(os.environ.get('arcadarr_title') == 'FAIL'))\n"
    )
    return path, out


def test_custom_script_gets_environment(script):
    path, out = script
    ch = custom_script.CustomScriptChannel(str(path))
    assert ch.send("bad_dump_detected", {"title": "Game", "platform": "nes", "path": "/lib/g.nes", "x": None})
    env = {k.lower(): v for k, v in json.loads(out.read_text()).items()}
    assert env["arcadarr_eventtype"] == "BadDumpDetected"
    assert env["arcadarr_title"] == "Game" and env["arcadarr_path"] == "/lib/g.nes"
    assert "arcadarr_x" not in env
    assert ch.test() == (True, "The script ran and exited with 0.")


def test_custom_script_failure_and_bad_paths(script, tmp_path):
    path, _ = script
    with pytest.raises(RuntimeError, match="exited with 1"):
        custom_script.CustomScriptChannel(str(path)).send("imported", {"title": "FAIL"})
    assert (
        custom_script.CustomScriptChannel("relative/hook.sh").test()[1] == "The script path must be absolute."
    )
    assert "No such file" in custom_script.CustomScriptChannel(str(tmp_path / "missing")).test()[1]


def test_custom_script_from_config(script):
    path, _ = script
    assert custom_script.CustomScriptChannel.from_config() is None
    runtime_config.set_value("notifications.custom_script.path", str(path))
    assert custom_script.CustomScriptChannel.from_config().path == str(path)
