"""CSV cells a spreadsheet won't run as formulas.

Names in Arcadarr's CSVs (what a move-over left out, the game list export,
the library list) come from other apps and scrapers. A cell starting with
= + - @ tab or CR gets a ' in front, so Excel, LibreOffice and Sheets show
it as text instead of running it. Reading our own CSV back takes the ' off
again (plain_cell); The Vault does the same with export.csv.
"""

from __future__ import annotations

_RUNS = ("=", "+", "-", "@", "\t", "\r")


def spreadsheet_cell(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in _RUNS else s


def spreadsheet_row(row) -> list[str]:
    return [spreadsheet_cell(v) for v in row]


def plain_cell(v):
    """A cell as it was before spreadsheet_cell."""
    if isinstance(v, str) and len(v) > 1 and v[0] == "'" and v[1] in _RUNS:
        return v[1:]
    return v
