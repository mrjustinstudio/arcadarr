"""Quality profile CRUD."""

from __future__ import annotations


def test_default_seeded(client):
    res = client.get("/api/quality").json()
    assert len(res) >= 1
    defaults = [p for p in res if p["is_default"]]
    assert len(defaults) == 1


def test_create_profile(client):
    res = client.post(
        "/api/quality",
        json={
            "name": "Strict EU",
            "categories": ["home_console"],
            "region_order": ["Europe", "USA", "Japan"],
            "min_size_bytes": 1024,
            "require_verified": True,
            "cutoff": 80,
            "reject_regex": [r"\(Beta\)"],
            "prefer_regex": [r"\(No-Intro\)"],
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["region_order"][0] == "Europe"
    assert body["require_verified"] is True


def test_create_rejects_duplicate_name(client):
    body = {"name": "Foo", "region_order": ["USA"]}
    assert client.post("/api/quality", json=body).status_code == 201
    assert client.post("/api/quality", json=body).status_code == 409


def test_promote_to_default_demotes_others(client):
    res = client.post("/api/quality", json={"name": "New", "region_order": ["USA"]}).json()
    client.patch(f"/api/quality/{res['id']}", json={"is_default": True})

    rows = client.get("/api/quality").json()
    defaults = [p for p in rows if p["is_default"]]
    assert len(defaults) == 1
    assert defaults[0]["id"] == res["id"]


def test_patch_profile_fields(client):
    rows = client.get("/api/quality").json()
    pid = rows[0]["id"]
    res = client.patch(
        f"/api/quality/{pid}",
        json={"cutoff": 90, "require_verified": True, "region_order": ["Japan"]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["cutoff"] == 90
    assert body["require_verified"] is True
    assert body["region_order"] == ["Japan"]


def test_patch_rejects_name_clash(client):
    a = client.post("/api/quality", json={"name": "A", "region_order": ["USA"]}).json()
    client.post("/api/quality", json={"name": "B", "region_order": ["USA"]})
    res = client.patch(f"/api/quality/{a['id']}", json={"name": "B"})
    assert res.status_code == 409


def test_delete_non_default(client):
    res = client.post("/api/quality", json={"name": "Deletable", "region_order": ["USA"]}).json()
    assert client.delete(f"/api/quality/{res['id']}").status_code == 204
    assert client.get(f"/api/quality/{res['id']}").status_code == 404


def test_cannot_delete_default_with_others_present(client):
    rows = client.get("/api/quality").json()
    default = next(p for p in rows if p["is_default"])
    client.post("/api/quality", json={"name": "Other", "region_order": ["USA"]})
    res = client.delete(f"/api/quality/{default['id']}")
    assert res.status_code == 400


def test_get_404(client):
    assert client.get("/api/quality/9999").status_code == 404
