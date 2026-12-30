"""ROM verification — hash a file, look it up against loaded dat files,
classify the result.

Module-level cache of loaded dat indexes is populated by
``load_all_dats(dats_dir)`` (called from the FastAPI lifespan). Tests
and ad-hoc CLI use can pass indexes directly to ``verify_rom``.
"""

from __future__ import annotations

import hashlib
import zlib
from dataclasses import dataclass
from pathlib import Path

from ..models import VerificationStatus
from .dats import DatEntry, DatIndex, load_dats_dir, parse_dat_file

CHUNK_SIZE = 1024 * 1024  # 1 MB


@dataclass
class VerificationResult:
    status: VerificationStatus
    sha1: str
    crc32: str
    matched_title: str | None = None
    dat_source: str | None = None  # "nointro" / "redump" / "unknown"
    dat_name: str | None = None


# ---------- module cache ----------

_indexes: list[DatIndex] = []


def load_all_dats(dats_dir: Path) -> list[DatIndex]:
    """Reload the module-level dat cache from ``dats_dir``."""
    global _indexes
    _indexes = load_dats_dir(dats_dir)
    return _indexes


def loaded_dats() -> list[DatIndex]:
    """Snapshot of currently loaded dat indexes (read-only view)."""
    return list(_indexes)


def clear_cache() -> None:
    """Reset the module cache. Used by tests."""
    global _indexes
    _indexes = []


# ---------- hashing ----------


def hash_file(path: Path) -> tuple[str, str]:
    """Return ``(sha1_hex, crc32_hex)`` for a file. Streams in 1 MB chunks
    so big ISOs don't blow memory."""
    # (No-Intro/Redump dats list SHA-1; verification has to match it, it protects nothing)
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    sha = hashlib.sha1(usedforsecurity=False)
    crc = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(CHUNK_SIZE)
            if not chunk:
                break
            sha.update(chunk)
            crc = zlib.crc32(chunk, crc)
    return sha.hexdigest(), f"{crc & 0xFFFFFFFF:08x}"


# ---------- verification ----------


def verify_rom(
    path: Path,
    *,
    indexes: list[DatIndex] | None = None,
) -> VerificationResult:
    """Hash ``path`` and resolve it against the dat cache (or supplied
    ``indexes``). Returns an :class:`VerificationResult` whose
    ``status`` is one of:

    - ``BAD_DUMP`` — file matches an entry flagged as a bad dump
    - ``VERIFIED_NOINTRO`` — match in a No-Intro classified dat
    - ``VERIFIED_REDUMP`` — match in a Redump classified dat
    - ``UNVERIFIED`` — no match (or unclassified-source match)
    """
    sha1, crc32 = hash_file(path)
    chain = indexes if indexes is not None else _indexes

    matched: tuple[DatIndex, DatEntry] | None = None
    for idx in chain:
        entry = idx.lookup_sha1(sha1) or idx.lookup_crc32(crc32)
        if entry is not None:
            matched = (idx, entry)
            # Don't break — if a later, classified dat would also match, prefer
            # nointro/redump over an unknown-source dat.
            if idx.source in {"nointro", "redump"}:
                break

    if matched is None:
        return VerificationResult(
            status=VerificationStatus.UNVERIFIED,
            sha1=sha1,
            crc32=crc32,
        )

    idx, entry = matched

    if entry.is_bad_dump:
        return VerificationResult(
            status=VerificationStatus.BAD_DUMP,
            sha1=sha1,
            crc32=crc32,
            matched_title=entry.title,
            dat_source=idx.source,
            dat_name=idx.name,
        )

    if idx.source == "nointro":
        status = VerificationStatus.VERIFIED_NOINTRO
    elif idx.source == "redump":
        status = VerificationStatus.VERIFIED_REDUMP
    else:
        # Match in an unclassified-source dat — better than nothing for
        # the operator, but we don't claim a No-Intro / Redump stamp.
        status = VerificationStatus.UNVERIFIED

    return VerificationResult(
        status=status,
        sha1=sha1,
        crc32=crc32,
        matched_title=entry.title,
        dat_source=idx.source,
        dat_name=idx.name,
    )


__all__ = [
    "DatEntry",
    "DatIndex",
    "VerificationResult",
    "clear_cache",
    "hash_file",
    "load_all_dats",
    "loaded_dats",
    "parse_dat_file",
    "verify_rom",
]
