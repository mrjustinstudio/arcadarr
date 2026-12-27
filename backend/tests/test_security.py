"""Auth primitives — passwords, API keys, signed sessions."""

from __future__ import annotations

from arcadarr import security


def test_hash_password_format():
    h = security.hash_password("hunter2")
    parts = h.split("$")
    assert len(parts) == 4
    assert parts[0] == "pbkdf2_sha256"
    assert int(parts[1]) >= 100_000
    # salt + derived are hex
    bytes.fromhex(parts[2])
    bytes.fromhex(parts[3])


def test_hash_password_uses_unique_salt():
    h1 = security.hash_password("same-password")
    h2 = security.hash_password("same-password")
    assert h1 != h2


def test_verify_password_correct():
    h = security.hash_password("correct horse")
    assert security.verify_password("correct horse", h) is True


def test_verify_password_wrong():
    h = security.hash_password("correct horse")
    assert security.verify_password("battery staple", h) is False


def test_verify_password_handles_malformed_hash():
    assert security.verify_password("x", "garbage") is False
    assert security.verify_password("x", "") is False
    assert security.verify_password("x", "a$b$c") is False


def test_generate_api_key_length_and_hex():
    k = security.generate_api_key()
    assert len(k) == 40
    int(k, 16)  # raises if non-hex


def test_generate_api_key_unique():
    keys = {security.generate_api_key() for _ in range(20)}
    assert len(keys) == 20


def test_sign_and_verify_session_roundtrip():
    secret = "s" * 32
    token = security.sign_session({"user": "admin"}, secret)
    payload = security.verify_session(token, secret)
    assert payload == {"user": "admin"}


def test_verify_session_rejects_tampered_signature():
    secret = "s" * 32
    token = security.sign_session({"user": "admin"}, secret)
    body, _sig = token.split(".")
    bad = body + "." + "A" * 43
    assert security.verify_session(bad, secret) is None


def test_verify_session_rejects_tampered_body():
    secret = "s" * 32
    token = security.sign_session({"user": "admin"}, secret)
    _body, sig = token.split(".")
    bad = security._b64u_encode(b'{"p":{"user":"hacker"},"exp":9999999999}') + "." + sig
    assert security.verify_session(bad, secret) is None


def test_verify_session_rejects_wrong_secret():
    token = security.sign_session({"user": "admin"}, "secret-a" * 4)
    assert security.verify_session(token, "secret-b" * 4) is None


def test_verify_session_rejects_expired_token():
    secret = "s" * 32
    token = security.sign_session({"user": "admin"}, secret, ttl_seconds=10, now=1000)
    assert security.verify_session(token, secret, now=2000) is None


def test_verify_session_returns_none_for_garbage():
    assert security.verify_session(None, "x") is None
    assert security.verify_session("", "x") is None
    assert security.verify_session("no-dot-here", "x") is None


def test_get_or_create_session_secret_is_stable():
    s1 = security.get_or_create_session_secret()
    s2 = security.get_or_create_session_secret()
    assert s1 == s2
    assert len(s1) >= 32
