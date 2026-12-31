""".github/workflows/quality.yml: checks only (it can read, nothing more),
every tool pinned, the same runner and Node as test.yml, and the scripts it
starts are there and agree with the app (port, cookie, guard marks)."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
FLOW = ROOT / ".github" / "workflows" / "quality.yml"
SCRIPTS = ROOT / ".github" / "scripts"
TEXT = FLOW.read_text(encoding="utf-8")


def test_quality_checks_only_read_and_use_pinned_tools():
    # Every action at a full commit, with its version beside it.
    uses = re.findall(r"uses: (\S+)(.*)", TEXT)
    assert uses and all(re.search(r"@[0-9a-f]{40}$", u) and re.match(r" # v\d", note) for u, note in uses), (
        uses
    )
    # Every tool image at a digest.
    images = re.findall(r"(?:ghcr\.io|semgrep)/\S+", TEXT)
    assert images and all(re.search(r":[\w.]+@sha256:[0-9a-f]{64}$", i) for i in images), images
    # It can only read; no job asks for more.
    assert "permissions:\n  contents: read\n" in TEXT and TEXT.count("permissions:") == 1
    assert "persist-credentials: false" in TEXT and "secrets." not in TEXT
    # The tools for the browser checks come from a lockfile, outside the app.
    assert TEXT.count("npm ci --ignore-scripts") == 2 and "schemathesis==" in TEXT


def test_every_job_runs_only_in_the_public_repo_unless_started_by_hand():
    jobs = yaml.safe_load(TEXT)["jobs"]
    assert set(jobs) == {
        "gitleaks",
        "semgrep",
        "image",
        "trivy",
        "routes",
        "schemathesis",
        "zap",
        "browser",
        "lighthouse",
    }
    for name, job in jobs.items():
        assert job["if"] == (
            "github.repository == 'mrjustinstudio/arcadarr' || github.event_name == 'workflow_dispatch'"
        ), name
        assert job["runs-on"] == "ubuntu-24.04", name


def test_the_same_node_as_test_yml():
    tests = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    pinned = set(re.findall(r"node-version: '(\d+\.\d+\.\d+)'", tests))
    assert set(re.findall(r"node-version: '([^']+)'", TEXT)) == pinned and len(pinned) == 1


def test_the_scripts_are_there_and_agree_with_the_app():
    from arcadarr import security
    from arcadarr.config import settings

    for name in ("ci_people.py", "ci_seed.py", "route_guard_check.py", "still_admin.py"):
        ast.parse((SCRIPTS / name).read_text(encoding="utf-8"))
    start = (SCRIPTS / "start_copy.sh").read_bytes()
    assert b"\r\n" not in start and start.startswith(b"#!/usr/bin/env bash\n")
    assert f"127.0.0.1:{settings.port}" in start.decode()
    cookie = security.SESSION_COOKIE
    for text in (
        TEXT,
        (SCRIPTS / "ci_people.py").read_text(encoding="utf-8"),
        (SCRIPTS / "route_guard_check.py").read_text(encoding="utf-8"),
        (SCRIPTS / "still_admin.py").read_text(encoding="utf-8"),
        (ROOT / "quality" / "lighthouse.mjs").read_text(encoding="utf-8"),
    ):
        assert re.findall(r"\b\w+_session\b", text) and set(re.findall(r"\b\w+_session\b", text)) == {cookie}
    assert "x-admin-only" in (SCRIPTS / "route_guard_check.py").read_text(encoding="utf-8")


def test_the_browser_tools_are_pinned_and_kept_out_of_the_app():
    pkg = json.loads((ROOT / "quality" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "quality" / "package-lock.json").read_text(encoding="utf-8"))
    assert pkg["private"] is True and "dependencies" not in pkg
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in pkg["devDependencies"].values())
    assert lock["name"] == pkg["name"] and lock["packages"][""]["devDependencies"] == pkg["devDependencies"]
    app = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    # Never something the app itself ships.
    assert not set(pkg["devDependencies"]) & set(app.get("dependencies", {}))
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert all(
        f"quality/{d}/" in ignored for d in ("node_modules", "state", "results", "report", "lighthouse")
    )


def test_security_checks_are_pinned_read_only_and_public_only():
    text = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    uses = re.findall(r"uses: (\S+)(.*)", text)
    assert uses and all(re.search(r"@[0-9a-f]{40}$", u) and re.match(r" # v\d", note) for u, note in uses), (
        uses
    )
    assert "permissions:\n  contents: read\n" in text and "secrets." not in text
    flow = yaml.safe_load(text)
    assert set(flow["jobs"]) == {"audit", "codeql"}
    for name, job in flow["jobs"].items():
        assert "github.repository == 'mrjustinstudio/arcadarr'" in job["if"], name
        assert "workflow_dispatch" in job["if"] and job["runs-on"] == "ubuntu-24.04", name
    codeql = flow["jobs"]["codeql"]
    assert codeql["strategy"]["matrix"]["language"] == ["javascript-typescript", "python"]
    # Findings are read here, not uploaded; one nobody reviewed fails the job.
    assert "upload: never" in text and "codeql_check.py" in text
    ast.parse((SCRIPTS / "codeql_check.py").read_text(encoding="utf-8"))


def test_each_scan_checks_it_ended_up_and_signed_in():
    """A scan that restarted the copy or signed the admin out would pass on
    errors and 401s: still_admin.py runs after each, ZAP's only as a warning
    (its crawler clicks Sign out). Restart comes back by the restart policy."""
    flow = yaml.safe_load(TEXT)
    for job, call in (("schemathesis", "still_admin.py Schemathesis"), ("zap", "still_admin.py ZAP --warn")):
        runs = [step.get("run", "") for step in flow["jobs"][job]["steps"]]
        assert any(call in r for r in runs), job
    script = (SCRIPTS / "still_admin.py").read_text(encoding="utf-8")
    assert "/api/security/status" in script and "/api/system/health" in script
    assert "--restart unless-stopped" in (SCRIPTS / "start_copy.sh").read_text(encoding="utf-8")


def test_codeql_fails_when_it_wrote_no_results():
    script = (SCRIPTS / "codeql_check.py").read_text(encoding="utf-8")
    assert "No CodeQL results" in script and "sys.exit(1)" in script


def test_the_scan_reads_the_full_api_and_leaves_out_what_the_odd_input_test_covers():
    """Schemathesis scans every route the copy serves, admin ones included,
    but those that could end or weaken its own admin; tests/test_odd_input.py
    tries exactly those. It fails when Schemathesis says sign-in failed."""
    from tests.test_odd_input import LEFT_OUT, SCAN_LEAVES_OUT

    flow = yaml.safe_load(TEXT)
    run = next(
        step["run"] for step in flow["jobs"]["schemathesis"]["steps"] if "st/bin/st" in step.get("run", "")
    )
    assert '"$ARCADARR_URL/openapi.json"' in run and "docs/openapi.json" not in run
    assert "set -o pipefail" in run and "Authentication failed" in run and "exit 1" in run
    paths = set(re.findall(r"--exclude-path '?([^'\s]+)'?", run))
    names = {tuple(n.split(" ", 1)) for n in re.findall(r"--exclude-name '([^']+)'", run)}
    names = {(m.lower(), p) for m, p in names}
    for method, path in SCAN_LEAVES_OUT | LEFT_OUT:
        assert path in paths or (method, path) in names, (method, path)
    wanted = {p for _, p in SCAN_LEAVES_OUT | LEFT_OUT}
    assert paths <= wanted, paths - wanted
    assert names <= SCAN_LEAVES_OUT, names - SCAN_LEAVES_OUT


def test_a_failed_check_prints_every_problem_in_the_copys_log():
    # Not only the last few hundred lines: the traceback behind a 500 was
    # usually gone by then (Schemathesis, Dec 30).
    text = (ROOT / ".github" / "workflows" / "quality.yml").read_text(encoding="utf-8")
    assert "tail -300" not in text and "tail -200" not in text
    assert text.count("python3 .github/scripts/log_problems.py") == 3
    import subprocess
    import sys

    log = (
        "INFO a\nERROR arcadarr: boom\nTraceback (most recent call last):\n  File x\nValueError: v\nINFO b\n"
    )
    out = subprocess.run(
        [sys.executable, str(ROOT / ".github" / "scripts" / "log_problems.py")],
        input=log,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert (
        "2: ERROR arcadarr: boom" in out
        and "ValueError: v" in out
        and "2 problem lines or tracebacks." in out
    )


def test_zap_rules_only_note_and_scope_one_rule_to_the_log_page():
    """No ZAP rule is switched off for the whole site. Private IP Disclosure
    is out of scope on the admin's log page only, where it's expected."""
    import re

    lines = [
        line.split("\t")
        for line in (ROOT / ".github" / "zap" / "rules.tsv").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    assert all(len(parts) == 3 for parts in lines)
    assert {parts[1] for parts in lines} <= {"INFO", "OUTOFSCOPE"}
    scoped = [parts for parts in lines if parts[1] == "OUTOFSCOPE"]
    assert [p[0] for p in scoped] == ["2"]
    pattern = re.compile(scoped[0][2])
    assert pattern.match("http://127.0.0.1:6502/api/system/logs")
    assert pattern.match("http://127.0.0.1:6502/api/system/logs/files?x=1")
    assert not pattern.match("http://127.0.0.1:6502/api/system/status")
    assert not pattern.match("http://127.0.0.1:6502/")
