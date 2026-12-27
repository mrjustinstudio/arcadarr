"""Settings API — allowlist + secret masking."""

from __future__ import annotations


def test_get_settings_returns_writable_keys(client):
    res = client.get("/api/settings").json()
    assert "metadata.igdb.client_id" in res["values"]
    assert "metadata.igdb.client_secret" in res["values"]


def test_secrets_masked_when_set(client):
    client.put("/api/settings", json={"values": {"metadata.igdb.client_secret": "supersecret"}})
    res = client.get("/api/settings").json()
    assert res["values"]["metadata.igdb.client_secret"] == "***"


def test_secrets_null_when_unset(client):
    res = client.get("/api/settings").json()
    assert res["values"]["metadata.igdb.client_secret"] is None


def test_put_rejects_unknown_keys(client):
    res = client.put("/api/settings", json={"values": {"not.in.allowlist": "x"}})
    assert res.status_code == 400


def test_put_persists_non_secret_keys(client):
    client.put(
        "/api/settings",
        json={"values": {"metadata.igdb.client_id": "my-client"}},
    )
    res = client.get("/api/settings").json()
    assert res["values"]["metadata.igdb.client_id"] == "my-client"


def test_put_with_mask_value_does_not_clobber_secret(client):
    # Initial set.
    client.put("/api/settings", json={"values": {"metadata.igdb.client_secret": "real"}})
    # Submit the mask back, simulating "edit form, leave secret untouched".
    client.put("/api/settings", json={"values": {"metadata.igdb.client_secret": "***"}})
    # The real secret should still be in place — verify via behavior:
    # configuring igdb with this secret should yield a real provider instance.
    from arcadarr.metadata.igdb import IGDBProvider

    client.put("/api/settings", json={"values": {"metadata.igdb.client_id": "id"}})
    p = IGDBProvider.from_config()
    assert p is not None
    assert p.client_secret == "real"


def test_put_empty_string_clears_value(client):
    client.put("/api/settings", json={"values": {"metadata.igdb.client_id": "abc"}})
    client.put("/api/settings", json={"values": {"metadata.igdb.client_id": ""}})
    res = client.get("/api/settings").json()
    assert res["values"]["metadata.igdb.client_id"] is None


def test_session_secret_never_exposed(client):
    # Cause a session secret to be minted.
    from arcadarr.security import get_or_create_session_secret

    get_or_create_session_secret()
    res = client.get("/api/settings").json()
    # The session secret key isn't in the writable allowlist at all.
    assert "security.session_secret" not in res["values"]
