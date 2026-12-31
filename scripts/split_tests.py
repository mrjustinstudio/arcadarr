"""Run the backend tests as 6 pytest processes at once: the same tests as one
``pytest tests/`` run, in about a sixth of the time. No new package.

The test files are put in 6 groups of about equal time, from the seconds per
file in ``scripts/test_times.json`` (a file it doesn't know counts as the
median). Each group gets its own ``--basetemp``, cache folder and data folder,
so they share nothing. Every run writes the new times back (it runs with
``--durations=0``), so the groups stay even as tests change.

Run it from the repository root (one at a time; it uses 6 cores):

    python scripts/split_tests.py              # run the 6 groups, then sum up
    python scripts/split_tests.py --check      # collected tests equal one full run's
    python scripts/split_tests.py --groups     # print the groups and their time
    python scripts/split_tests.py --shard 1/2  # print part 1 of 2's files (CI's Postgres job)

It exits 1 when a test fails, a group can't start, or ``--check`` finds a
difference. Each group's output is kept in ``<temp>/arcadarr-split/group-N.txt``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
TIMES = Path(__file__).resolve().parent / "test_times.json"
GROUPS = 6
# Never more than this many cores, whatever --groups-count says.
MAX_PROCESSES = 10
DURATION = re.compile(r"^\s*([\d.]+)s\s+(?:setup|call|teardown)\s+(tests/[^:\s]+\.py)")
SUMMARY = re.compile(
    r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected)"
)


def test_files() -> list[str]:
    return sorted(
        p.relative_to(BACKEND).as_posix() for p in (BACKEND / "tests").glob("test_*.py")
    )


def load_times() -> dict[str, float]:
    try:
        return {
            k: float(v)
            for k, v in json.loads(TIMES.read_text(encoding="utf-8")).items()
        }
    except (OSError, ValueError):
        return {}


def make_groups(
    files: list[str], times: dict[str, float], count: int
) -> list[list[str]]:
    """Longest first, each into the group with the least time so far."""
    known = [times[f] for f in files if f in times]
    default = statistics.median(known) if known else 1.0
    groups: list[list[str]] = [[] for _ in range(count)]
    totals = [0.0] * count
    for f in sorted(files, key=lambda f: (-times.get(f, default), f)):
        i = totals.index(min(totals))
        groups[i].append(f)
        totals[i] += times.get(f, default)
    return [sorted(g) for g in groups]


def _pytest(args: list[str], env: dict[str, str], out) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", "pytest", *args],
        cwd=BACKEND,
        env=env,
        stdout=out,
        stderr=subprocess.STDOUT,
    )


def _env(work: Path, i: int) -> dict[str, str]:
    env = dict(os.environ)
    env["ARCADARR_DATA_DIR"] = str(work / f"data-{i}")
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONPATH", str(BACKEND))
    return env


def _args(work: Path, i: int) -> list[str]:
    return [
        "-q",
        "-rf",
        f"--basetemp={work / f'tmp-{i}'}",
        "-o",
        f"cache_dir={work / f'cache-{i}'}",
        "-o",
        "faulthandler_timeout=120",
    ]


def collected(files: list[str], env: dict[str, str]) -> list[str]:
    out = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            *files,
        ],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout
    return [line for line in out.splitlines() if "::" in line]


def check(groups: list[list[str]], work: Path) -> int:
    env = _env(work, 0)
    whole = collected(["tests/"], env)
    parts = [t for g in groups for t in collected(g, env)]
    print(
        f"One run collects {len(whole)} tests; the {len(groups)} groups collect {len(parts)}."
    )
    if sorted(whole) != sorted(parts):
        missing = sorted(set(whole) - set(parts))
        extra = sorted(set(parts) - set(whole))
        for t in missing[:20]:
            print(f"  only in the full run: {t}")
        for t in extra[:20]:
            print(f"  only in a group: {t}")
        return 1
    print("The same tests.")
    return 0


def run(groups: list[list[str]], work: Path) -> int:
    started = time.monotonic()
    procs = []
    for i, files in enumerate(groups, 1):
        out = open(work / f"group-{i}.txt", "w", encoding="utf-8")  # noqa: SIM115 - closed below
        procs.append(
            (
                i,
                out,
                _pytest([*_args(work, i), "--durations=0", *files], _env(work, i), out),
            )
        )
    totals: dict[str, int] = defaultdict(int)
    failed: list[str] = []
    new_times: dict[str, float] = defaultdict(float)
    bad = False
    for i, out, proc in procs:
        code = proc.wait()
        out.close()
        text = (work / f"group-{i}.txt").read_text(encoding="utf-8", errors="replace")
        last = [line for line in text.splitlines() if SUMMARY.search(line)]
        if code not in (0, 1) or not last:
            bad = True
            print(f"Group {i} stopped (exit {code}); see {work / f'group-{i}.txt'}")
        for n, word in SUMMARY.findall(last[-1] if last else ""):
            totals[word.rstrip("s") if word.startswith("error") else word] += int(n)
        failed += [
            line for line in text.splitlines() if line.startswith(("FAILED ", "ERROR "))
        ]
        for line in text.splitlines():
            m = DURATION.match(line)
            if m:
                new_times[m.group(2)] += float(m.group(1))
        print(f"Group {i}: {last[-1].strip('= ') if last else 'no summary'}")
    if new_times:
        merged = {**load_times(), **{k: round(v, 2) for k, v in new_times.items()}}
        known = set(test_files())
        TIMES.write_text(
            json.dumps({k: merged[k] for k in sorted(merged) if k in known}, indent=1)
            + "\n",
            encoding="utf-8",
        )
    print()
    for line in failed:
        print(line)
    summary = ", ".join(f"{n} {w}" for w, n in sorted(totals.items()))
    print(f"\nAll groups: {summary} in {time.monotonic() - started:.0f}s")
    return 1 if bad or failed or totals.get("failed") or totals.get("error") else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--check",
        action="store_true",
        help="compare the groups' tests with one full run's",
    )
    ap.add_argument("--groups", action="store_true", help="print the groups and stop")
    ap.add_argument(
        "--groups-count",
        type=int,
        default=GROUPS,
        help=f"how many processes (at most {MAX_PROCESSES})",
    )
    ap.add_argument(
        "--shard",
        metavar="N/M",
        help="print the test files of part N of M, by time, and stop (one CI job each)",
    )
    args = ap.parse_args(argv)
    if args.shard:
        n, m = (int(x) for x in args.shard.split("/"))
        if not 1 <= n <= m:
            ap.error("--shard is N/M with 1 <= N <= M")
        print(" ".join(make_groups(test_files(), load_times(), m)[n - 1]))
        return 0
    count = max(1, min(args.groups_count, MAX_PROCESSES, os.cpu_count() or 1))
    times = load_times()
    groups = make_groups(test_files(), times, count)
    if args.groups:
        default = statistics.median(times.values()) if times else 1.0
        for i, g in enumerate(groups, 1):
            print(
                f"Group {i}: {len(g)} files, about {sum(times.get(f, default) for f in g):.0f}s"
            )
        return 0
    work = Path(tempfile.gettempdir()) / "arcadarr-split"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    return check(groups, work) if args.check else run(groups, work)


if __name__ == "__main__":
    sys.exit(main())
