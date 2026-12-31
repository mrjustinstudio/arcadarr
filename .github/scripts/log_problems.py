"""Print every problem in the throwaway copy's log: each ERROR and WARNING
line and every traceback in full, from the whole log, then its last lines.

A failed check used to show only the log's last few hundred lines, and a
fuzzer writes thousands, so the traceback behind a 500 was usually gone.
Reads the log on stdin: docker logs arcadarr 2>&1 | python3 log_problems.py
"""

import re
import sys

TAIL = 100
PROBLEM = re.compile(r"\b(ERROR|CRITICAL|WARNING)\b|Exception in ASGI application")

lines = sys.stdin.read().splitlines()
print(f"::group::Problems in the copy's log ({len(lines)} lines in all)")
found = 0
in_trace = False
for n, line in enumerate(lines, 1):
    if (
        line.startswith("Traceback (most recent call last)")
        or "Exception Group Traceback" in line
    ):
        in_trace = True
        found += 1
        print(f"--- line {n}")
    if in_trace:
        print(line)
        # A traceback ends with its first line that isn't indented (the
        # exception itself), unless that line joins two tracebacks.
        joins = ("Traceback", "During handling", "The above", "Exception Group")
        if line and not line[0].isspace() and not line.startswith(joins):
            in_trace = False
        continue
    if PROBLEM.search(line):
        found += 1
        print(f"{n}: {line}")
print("::endgroup::")
print(f"{found} problem lines or tracebacks.")
print(f"::group::The log's last {TAIL} lines")
print("\n".join(lines[-TAIL:]))
print("::endgroup::")
