"""The Postgres driver comes with the image and the `postgres` extra, and CI
can't hang: every job has a time limit, and the Postgres job ends
transactions left open and prints the stacks of a stuck test."""

from __future__ import annotations

import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _jobs():
    return yaml.safe_load((ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8"))["jobs"]


def test_every_ci_job_has_a_time_limit():
    for name, job in _jobs().items():
        assert 0 < job.get("timeout-minutes", 0) <= 60, name


def test_the_postgres_job_ends_open_transactions_and_shows_a_stuck_test():
    job = _jobs()["backend-postgres"]
    assert "idle_in_transaction_session_timeout" in job["env"]["PGOPTIONS"]
    runs = [step.get("run", "") for step in job["steps"]]
    assert any("'.[dev,postgres]'" in r for r in runs), runs
    assert any(r.startswith("pytest") and "faulthandler_timeout=" in r for r in runs), runs


def test_the_driver_is_pinned_and_in_the_image():
    project = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    (pin,) = project["optional-dependencies"]["postgres"]
    assert pin.startswith("psycopg[binary]==")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert 'pip install --no-cache-dir -e "/app/backend[postgres]"' in dockerfile


def test_the_postgres_job_runs_in_two_halves_that_cover_every_file_and_list_skips():
    import importlib.util

    job = _jobs()["backend-postgres"]
    assert job["strategy"]["matrix"]["shard"] == [1, 2]
    (run,) = [s["run"] for s in job["steps"] if s.get("run", "").startswith("pytest")]
    assert " -rs " in run and "--shard ${{ matrix.shard }}/2" in run

    spec = importlib.util.spec_from_file_location("split_tests", ROOT / "scripts" / "split_tests.py")
    split = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(split)
    files = split.test_files()
    halves = split.make_groups(files, split.load_times(), 2)
    assert sorted(halves[0] + halves[1]) == files and not set(halves[0]) & set(halves[1])
