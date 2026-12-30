"""Ids in batches. SQLite takes at most 32,766 values in one query, so a
list of ids that comes from outside (a selection, a whole library) is
looked up a batch at a time."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

BATCH = 5000


def chunks(ids: Iterable[int], size: int = BATCH) -> Iterator[list[int]]:
    items = list(dict.fromkeys(ids))
    for i in range(0, len(items), size):
        yield items[i : i + size]
