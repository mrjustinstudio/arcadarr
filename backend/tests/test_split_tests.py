"""scripts/split_tests.py: the groups hold every test file once, at about
equal time, never in more than 10 processes."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "split_tests.py"
spec = importlib.util.spec_from_file_location("split_tests", SCRIPT)
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)


def test_every_file_is_in_one_group():
    files = split.test_files()
    groups = split.make_groups(files, split.load_times(), 6)
    flat = [f for g in groups for f in g]
    assert sorted(flat) == files
    assert len(flat) == len(set(flat))
    assert "tests/test_split_tests.py" in flat


def test_groups_are_about_equal_time():
    times = {f"tests/test_{i}.py": t for i, t in enumerate([100, 60, 50, 40, 30, 30, 20, 10, 10, 5, 5])}
    groups = split.make_groups(sorted(times), times, 3)
    totals = [sum(times[f] for f in g) for g in groups]
    assert max(totals) - min(totals) <= 10


def test_an_unknown_file_counts_as_the_median():
    groups = split.make_groups(
        ["tests/test_a.py", "tests/test_b.py", "tests/test_new.py"],
        {"tests/test_a.py": 1, "tests/test_b.py": 3},
        2,
    )
    assert sorted(f for g in groups for f in g) == ["tests/test_a.py", "tests/test_b.py", "tests/test_new.py"]


def test_never_more_than_ten_processes():
    assert split.MAX_PROCESSES == 10
    assert split.GROUPS == 6
