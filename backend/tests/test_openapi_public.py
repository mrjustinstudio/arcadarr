"""docs/openapi.json must match the running app.

When this fails after changing a route, regenerate the file:

    cd backend && python -m arcadarr.openapi_public
"""

from __future__ import annotations

import json

from arcadarr import openapi_public
from arcadarr.main import app


def test_docs_openapi_json_is_current():
    have = openapi_public.DEFAULT_OUT.read_text(encoding="utf-8")
    assert have == openapi_public.current_text(), (
        "docs/openapi.json is stale. Run: cd backend && python -m arcadarr.openapi_public"
    )


def test_every_public_route_exists_and_is_described():
    spec = openapi_public.build_spec(app.openapi())
    ops = [(m, p, o) for p, v in spec["paths"].items() for m, o in v.items()]
    assert len(ops) == len(openapi_public.PUBLIC)
    for _, _, op in ops:
        assert op["summary"] and op["description"]
        assert op["tags"][0] in {t["name"] for t in openapi_public.TAGS}


def test_internal_routes_are_left_out():
    paths = openapi_public.build_spec(app.openapi())["paths"]
    assert not any(p.startswith("/api/couch") for p in paths)
    assert "/api/settings" not in paths
    assert "/api/security/api-keys" not in paths


def test_auth_is_described():
    spec = openapi_public.build_spec(app.openapi())
    schemes = spec["components"]["securitySchemes"]
    assert schemes["ApiKeyHeader"]["name"] == "X-Api-Key"
    assert schemes["ApiKeyQuery"]["name"] == "api_key"
    assert spec["paths"]["/api/system/health"]["get"]["security"] == [{}]
    assert "X-Api-Key" in spec["info"]["description"]


def test_unused_schemas_are_dropped():
    spec = openapi_public.build_spec(app.openapi())
    text = json.dumps(spec["paths"]) + json.dumps(spec["components"]["schemas"])
    for name in spec["components"]["schemas"]:
        assert f"#/components/schemas/{name}" in text


def test_check_mode_reports_stale_file(tmp_path, capsys):
    out = tmp_path / "openapi.json"
    out.write_text("{}\n", encoding="utf-8")
    assert openapi_public.main(["--check", "--out", str(out)]) == 1
    assert openapi_public.main(["--out", str(out)]) == 0
    assert openapi_public.main(["--check", "--out", str(out)]) == 0
