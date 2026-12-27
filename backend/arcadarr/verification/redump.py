"""Redump source filter for the dat cache.

Most callers should use :func:`verification.verify_rom` directly. This
module exists for places that specifically want only Redump matches.
"""

from __future__ import annotations

from . import loaded_dats
from .dats import DatIndex


def redump_indexes() -> list[DatIndex]:
    return [idx for idx in loaded_dats() if idx.source == "redump"]
