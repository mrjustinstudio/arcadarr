"""No-Intro source filter for the dat cache.

Most callers should use :func:`verification.verify_rom` directly — that
already searches all loaded dats and classifies by source. This module
exists for places that specifically want only No-Intro matches.
"""

from __future__ import annotations

from . import loaded_dats
from .dats import DatIndex


def nointro_indexes() -> list[DatIndex]:
    return [idx for idx in loaded_dats() if idx.source == "nointro"]
