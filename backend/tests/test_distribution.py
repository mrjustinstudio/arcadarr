"""Distribution-asset lint tests.

Cheap parse-only checks that catch typos in dist/ + scripts/ + .github
without actually pushing a release. Each file we ship to a third-party
ecosystem (Helm, Homebrew, Umbrel, CasaOS, Unraid) is parsed in its
target format; bash scripts are syntax-checked via ``bash -n``.

These tests run alongside the rest of the suite so a typo trips CI
before tag time, not after.
"""

from __future__ import annotations

import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DIST_DIR = REPO_ROOT / "dist"
SCRIPTS_DIR = REPO_ROOT / "scripts"
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"


# ---------- Helm ----------


def test_helm_chart_yaml_valid():
    chart = yaml.safe_load((DIST_DIR / "helm/arcadarr/Chart.yaml").read_text())
    assert chart["name"] == "arcadarr"
    assert chart["apiVersion"] == "v2"
    assert chart["version"]
    assert chart["appVersion"]


def test_helm_values_yaml_valid():
    values = yaml.safe_load((DIST_DIR / "helm/arcadarr/values.yaml").read_text())
    assert values["image"]["repository"] == "ghcr.io/mrjustinstudio/arcadarr"
    assert values["service"]["port"] == 6502
    assert values["env"]["ARCADARR_DATA_DIR"] == "/data"


def test_helm_templates_load():
    """Templates contain Go templating so we can't yaml-parse them, but
    they must at least open without errors and reference _helpers."""
    template_dir = DIST_DIR / "helm/arcadarr/templates"
    files = list(template_dir.glob("*.yaml")) + list(template_dir.glob("*.tpl"))
    assert files, "no Helm templates found"
    for f in files:
        contents = f.read_text()
        assert contents.strip(), f"{f.name} is empty"
    # Helpers file referenced by every template.
    helpers = (template_dir / "_helpers.tpl").read_text()
    assert 'define "arcadarr.fullname"' in helpers
    assert 'define "arcadarr.labels"' in helpers


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm CLI not installed")
def test_helm_lint_passes():
    """If helm is available, run `helm lint` for real schema validation."""
    res = subprocess.run(
        ["helm", "lint", str(DIST_DIR / "helm/arcadarr")],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr


# ---------- Homebrew ----------


def test_homebrew_formula_has_required_fields():
    formula = (DIST_DIR / "homebrew/arcadarr.rb").read_text()
    assert "class Arcadarr < Formula" in formula
    assert "url" in formula
    assert "sha256" in formula
    assert "license" in formula
    assert 'depends_on "python@3.11"' in formula


# ---------- Umbrel ----------


def test_umbrel_app_yml_valid():
    data = yaml.safe_load((DIST_DIR / "umbrel/arcadarr/umbrel-app.yml").read_text())
    assert data["id"] == "arcadarr"
    assert data["port"] == 6502
    assert data["category"]
    assert data["manifestVersion"] == 1


def test_umbrel_compose_valid():
    data = yaml.safe_load((DIST_DIR / "umbrel/arcadarr/docker-compose.yml").read_text())
    assert "services" in data
    assert "web" in data["services"]
    web = data["services"]["web"]
    assert "ghcr.io/mrjustinstudio/arcadarr" in web["image"]
    assert web["environment"]["ARCADARR_DATA_DIR"] == "/data"


def test_umbrel_exports_is_executable_bash():
    f = DIST_DIR / "umbrel/arcadarr/exports.sh"
    assert f.read_text().startswith("#!")
    res = subprocess.run(["bash", "-n", str(f)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


# ---------- CasaOS ----------


def test_casaos_yml_valid():
    data = yaml.safe_load((DIST_DIR / "casaos/arcadarr.yml").read_text())
    assert data["name"] == "arcadarr"
    assert "services" in data
    assert "arcadarr" in data["services"]
    casa_extra = data["services"]["arcadarr"]["x-casaos"]
    assert casa_extra["port_map"] == "6502"


# ---------- Unraid ----------


def test_unraid_xml_parses_and_has_expected_shape():
    tree = ET.parse(DIST_DIR / "unraid/arcadarr.xml")
    root = tree.getroot()
    assert root.tag == "Container"
    assert root.findtext("Name") == "arcadarr"
    repository = root.findtext("Repository") or ""
    assert "ghcr.io/mrjustinstudio/arcadarr" in repository
    # WebUI port template must reference 6502.
    webui = root.findtext("WebUI") or ""
    assert "6502" in webui


# ---------- scripts ----------


@pytest.mark.parametrize("script", ["verify-release.sh", "make-public.sh", "public-tree.sh"])
def test_script_bash_syntax(script):
    res = subprocess.run(
        ["bash", "-n", str(SCRIPTS_DIR / script)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("script", ["verify-release.sh", "make-public.sh", "public-tree.sh"])
def test_script_help_runs(script):
    """--help should print without exiting nonzero or hanging."""
    res = subprocess.run(
        ["bash", str(SCRIPTS_DIR / script), "--help"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert res.returncode == 0
    assert "Usage" in res.stdout or "scripts/" in res.stdout


# ---------- workflows ----------


def test_release_workflow_yaml_valid():
    workflow = yaml.safe_load((WORKFLOWS_DIR / "release.yml").read_text())
    # PyYAML parses the YAML shorthand `on:` as Python True. Either spelling is fine.
    triggers = workflow.get("on") or workflow.get(True)
    assert triggers is not None
    jobs = workflow["jobs"]
    expected = {
        "check",
        "test",
        "docker",
        "manifest",
        "github-release",
        "sdist",
        "homebrew",
        "helm",
        "manifests",
        "verify",
        "smoke-install",
    }
    assert expected.issubset(jobs.keys())


def test_test_workflow_yaml_valid():
    yaml.safe_load((WORKFLOWS_DIR / "test.yml").read_text())  # parses


def test_homebrew_template_has_no_placeholder_resources():
    # The release job writes the resource blocks; a hand-written one with a
    # dummy checksum would fail to fetch.
    formula = (DIST_DIR / "homebrew/arcadarr.rb").read_text()
    import re

    assert not re.search(r'^\s*resource "', formula, re.M)
    assert formula.count("0" * 64) == 1  # only the sdist's, filled in at release


def test_release_builds_nothing_before_tests_and_version_check():
    workflow = yaml.safe_load((WORKFLOWS_DIR / "release.yml").read_text())
    jobs = workflow["jobs"]
    assert jobs["test"]["uses"] == "./.github/workflows/test.yml"
    assert jobs["docker"]["needs"] == ["check", "test"]
    # Everything else waits for the GitHub release, which waits for the
    # signed image, which waits for the tests.
    for name in ("sdist", "helm", "manifests"):
        assert "github-release" in jobs[name]["needs"], name
    steps = " ".join(str(s.get("run", "")) for s in jobs["sdist"]["steps"])
    assert "npm run build" in steps
    assert "static/index.html" in steps


def test_ci_runs_on_pull_requests_and_builds_the_image_classically():
    text = (WORKFLOWS_DIR / "test.yml").read_text()
    workflow = yaml.safe_load(text)
    triggers = workflow.get("on") or workflow.get(True)
    assert "pull_request" in triggers
    assert "workflow_call" in triggers
    docker = workflow["jobs"]["docker"]
    build = next(s for s in docker["steps"] if "docker build" in str(s.get("run", "")))
    assert build["env"]["DOCKER_BUILDKIT"] == "0"
    assert "allowance" not in text.lower()


def test_python_package_carries_the_web_app():
    import tomllib

    data = tomllib.loads((REPO_ROOT / "backend/pyproject.toml").read_text())
    targets = data["tool"]["hatch"]["build"]["targets"]
    assert "arcadarr/static/" in targets["sdist"]["artifacts"]
    assert "arcadarr/static/" in targets["wheel"]["artifacts"]
    assert "shared-data" not in targets["wheel"]


def _bash_works() -> bool:
    try:
        return subprocess.run(["bash", "-c", "true"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not _bash_works(), reason="needs a working bash")
def test_public_tree_keeps_executable_bits(tmp_path):
    # A fresh repo made on Windows records every file as 100644 unless the
    # script copies the modes over; CI then can't run the .sh files.
    out = tmp_path / "public"
    res = subprocess.run(
        ["bash", str(SCRIPTS_DIR / "public-tree.sh"), str(out)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert res.returncode == 0, res.stderr

    def executables(*git_args):
        lines = subprocess.run(
            ["git", *git_args], capture_output=True, text=True, check=True
        ).stdout.splitlines()
        return {ln.split("\t", 1)[1] for ln in lines if ln.startswith("100755")}

    want = executables("-C", str(REPO_ROOT), "ls-tree", "-r", "HEAD") - {".public-exclude"}
    assert want, "the private repo has executable scripts"
    assert executables("-C", str(out), "ls-tree", "-r", "HEAD") == want


def test_prerelease_tags_leave_homebrew_and_helm_alone():
    # A pre-release must not move the Homebrew formula or the Helm chart
    # index, the same as :latest; an older fix doesn't move the formula
    # either. The helm job itself still runs (verify and smoke-install need
    # it); only its index step is skipped.
    workflow = yaml.safe_load((WORKFLOWS_DIR / "release.yml").read_text())
    jobs = workflow["jobs"]
    assert jobs["homebrew"]["if"] == (
        "${{ needs.check.outputs.final == 'true' && contains(needs.manifest.outputs.tags, 'latest') }}"
    )
    assert "if" not in jobs["helm"]
    index = [s for s in jobs["helm"]["steps"] if s.get("name") == "Add it to the chart index"]
    assert len(index) == 1 and index[0]["if"] == "${{ needs.check.outputs.final == 'true' }}"
    script = (REPO_ROOT / "scripts" / "verify-release.sh").read_text()
    assert "is a pre-release" in script  # verify skips the formula check


def test_a_beta_finds_its_python_package():
    # Python writes 0.12.0-beta.1 as 0.12.0b1, so the package's file name
    # comes from the build, and verify-release turns the tag into it.
    workflow = yaml.safe_load((WORKFLOWS_DIR / "release.yml").read_text())
    jobs = workflow["jobs"]
    assert jobs["smoke-install"]["env"]["FILENAME"] == "${{ needs.sdist.outputs.filename }}"
    run = " ".join(str(s.get("run", "")) for s in jobs["smoke-install"]["steps"])
    assert '--pattern "${FILENAME}"' in run
    assert 'arcadarr.__version__ == "${VERSION}"' in run
    script = (REPO_ROOT / "scripts" / "verify-release.sh").read_text()
    line = next(ln for ln in script.splitlines() if ln.startswith("SDIST_VERSION="))
    expr = line.split("sed -E ", 1)[1].split(")", 1)[0].strip("'")
    import re

    def sdist(version: str) -> str:
        out = version
        for part in expr.split("; "):
            _, pat, rep, _ = part.split("/")
            out = re.sub(pat, rep, out, count=1)
        return out

    assert sdist("0.12.0-beta.1") == "0.12.0b1"
    assert sdist("0.12.0-rc.2") == "0.12.0rc2"
    assert sdist("0.12.0-alpha.3") == "0.12.0a3"
    assert sdist("0.12.0") == "0.12.0"


def test_dist_files_name_versions_without_a_v():
    # Image tags have no "v", and Umbrel's file has no made-up digest: the
    # release stamps the real one.
    compose = (DIST_DIR / "umbrel/arcadarr/docker-compose.yml").read_text()
    assert "arcadarr:v" not in compose and "0" * 64 not in compose
    for f in ("casaos/arcadarr.yml", "unraid/arcadarr.xml", "helm/arcadarr/values.yaml"):
        assert "arcadarr:v" not in (DIST_DIR / f).read_text(), f


def test_icons_follow_light_and_dark():
    public = REPO_ROOT / "frontend" / "public"
    favicon = (public / "favicon.svg").read_text()
    assert "prefers-color-scheme: dark" in favicon
    for name in (
        "icon-light.svg",
        "icon-dark.svg",
        "icon-light-192.png",
        "icon-light-512.png",
        "icon-dark-192.png",
        "icon-dark-512.png",
        "maskable-512.png",
        "apple-touch-icon.png",
    ):
        assert (public / "icons" / name).is_file(), name
    html = (REPO_ROOT / "frontend" / "index.html").read_text()
    assert 'href="/icons/icon-light.svg" media="(prefers-color-scheme: light)"' in html
    assert 'href="/icons/icon-dark.svg" media="(prefers-color-scheme: dark)"' in html
    import json

    manifest = json.loads((public / "manifest.webmanifest").read_text(encoding="utf-8"))
    purposes = {i["purpose"] for i in manifest["icons"]}
    assert {"any", "maskable"} <= purposes
