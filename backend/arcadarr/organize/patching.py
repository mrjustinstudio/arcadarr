"""Pure-Python implementations of IPS, BPS, and UPS patch formats.

These are small, well-documented binary formats used in the ROM hacking
community. We implement them in-process rather than shelling out to
external tools because:

- Each format is < 200 lines of code.
- It avoids a moving binary dependency on the host.
- Patches are tiny (almost always under 1 MB) so the perf cost of a
  Python loop is negligible.

References:
- IPS: https://zerosoft.zophar.net/ips.php
- UPS: Byuu's UPS spec (the format used by SNES-related tools).
- BPS: byuu / bsnes spec — beat patch.

All three apply pure functions: ``apply_X(source: bytes, patch: bytes)
-> bytes``. Errors raise :class:`PatchError`.
"""

from __future__ import annotations

import hashlib
import zlib
from pathlib import Path

from ..words import tr


class PatchError(ValueError):
    """Raised when a patch file is malformed or cannot apply cleanly."""


# ---------- IPS ----------

# Layout: "PATCH" header, repeated records of (3-byte BE offset, 2-byte
# BE size, [size] bytes of payload). When size is 0, an "RLE" record
# follows: 2-byte BE rle_size, 1-byte payload byte. Terminator is "EOF".
# A trailing 3-byte truncation offset is allowed in IPS32-ish variants
# but we ignore it for the basic spec.

_IPS_HEADER = b"PATCH"
_IPS_TERMINATOR = b"EOF"


def apply_ips(source: bytes, patch: bytes) -> bytes:
    if not patch.startswith(_IPS_HEADER):
        raise PatchError(tr("Not an IPS patch (missing PATCH header)."))

    out = bytearray(source)
    i = len(_IPS_HEADER)
    end = len(patch)

    while i < end:
        if patch[i : i + 3] == _IPS_TERMINATOR:
            i += 3
            break
        if i + 5 > end:
            raise PatchError(tr("Truncated IPS record header."))
        offset = int.from_bytes(patch[i : i + 3], "big")
        size = int.from_bytes(patch[i + 3 : i + 5], "big")
        i += 5
        if size == 0:
            # RLE
            if i + 3 > end:
                raise PatchError(tr("Truncated IPS RLE record."))
            rle_size = int.from_bytes(patch[i : i + 2], "big")
            byte = patch[i + 2]
            i += 3
            payload = bytes([byte]) * rle_size
        else:
            if i + size > end:
                raise PatchError(tr("Truncated IPS payload."))
            payload = patch[i : i + size]
            i += size

        # Extend output if patch writes past current end.
        end_offset = offset + len(payload)
        if end_offset > len(out):
            out.extend(b"\x00" * (end_offset - len(out)))
        out[offset:end_offset] = payload

    return bytes(out)


# ---------- UPS ----------

# Layout: "UPS1" header, two variable-length-encoded sizes
# (source_size, target_size), repeated (offset_delta_vlv, xor_payload
# terminated by 0x00). Trailer: 12 bytes — source CRC, target CRC,
# patch CRC (each little-endian 32-bit).

_UPS_HEADER = b"UPS1"


def _read_vlv(buf: bytes, idx: int) -> tuple[int, int]:
    """Read a variable-length value from ``buf`` starting at ``idx``.
    Returns (value, new_idx)."""
    val = 0
    shift = 0
    n = len(buf)
    while True:
        if idx >= n:
            raise PatchError(tr("Truncated VLV in patch."))
        x = buf[idx]
        idx += 1
        val += (x & 0x7F) << shift
        if x & 0x80:
            break
        shift += 7
        val += 1 << shift  # spec quirk
    return val, idx


def apply_ups(source: bytes, patch: bytes) -> bytes:
    if not patch.startswith(_UPS_HEADER):
        raise PatchError(tr("Not a UPS patch (missing UPS1 header)."))
    if len(patch) < len(_UPS_HEADER) + 12:
        raise PatchError(tr("UPS patch too short for trailer."))

    body = patch[:-12]
    trailer = patch[-12:]
    src_crc = int.from_bytes(trailer[0:4], "little")
    tgt_crc = int.from_bytes(trailer[4:8], "little")
    patch_crc = int.from_bytes(trailer[8:12], "little")

    if zlib.crc32(patch[:-4]) & 0xFFFFFFFF != patch_crc:
        raise PatchError(tr("UPS patch self-CRC mismatch (corrupt patch)."))
    if zlib.crc32(source) & 0xFFFFFFFF != src_crc:
        raise PatchError(tr("UPS source CRC mismatch (wrong source ROM)."))

    idx = len(_UPS_HEADER)
    src_size, idx = _read_vlv(body, idx)
    tgt_size, idx = _read_vlv(body, idx)

    out = bytearray(source)
    if len(out) < tgt_size:
        out.extend(b"\x00" * (tgt_size - len(out)))
    elif len(out) > tgt_size:
        # Output may legitimately shrink relative to source.
        out = bytearray(source[:tgt_size]) if tgt_size <= len(source) else out

    pos = 0
    body_end = len(body)
    while idx < body_end:
        delta, idx = _read_vlv(body, idx)
        pos += delta
        while idx < body_end:
            b = body[idx]
            idx += 1
            if b == 0:
                pos += 1
                break
            if pos >= len(out):
                out.extend(b"\x00" * (pos - len(out) + 1))
            src_byte = source[pos] if pos < len(source) else 0
            out[pos] = src_byte ^ b
            pos += 1

    if len(out) != tgt_size:
        # Trim or pad to the spec'd target size.
        if len(out) > tgt_size:
            out = out[:tgt_size]
        else:
            out.extend(b"\x00" * (tgt_size - len(out)))

    if zlib.crc32(bytes(out)) & 0xFFFFFFFF != tgt_crc:
        raise PatchError(tr("UPS target CRC mismatch (apply produced wrong output)."))
    return bytes(out)


# ---------- BPS ----------

# Layout: "BPS1" header, three VLV sizes (source, target, metadata),
# metadata bytes, action stream, 12-byte trailer with source/target/
# patch CRC32 (little-endian).

_BPS_HEADER = b"BPS1"

_BPS_SOURCE_READ = 0
_BPS_TARGET_READ = 1
_BPS_SOURCE_COPY = 2
_BPS_TARGET_COPY = 3


def apply_bps(source: bytes, patch: bytes) -> bytes:
    if not patch.startswith(_BPS_HEADER):
        raise PatchError(tr("Not a BPS patch (missing BPS1 header)."))
    if len(patch) < len(_BPS_HEADER) + 12:
        raise PatchError(tr("BPS patch too short for trailer."))

    trailer = patch[-12:]
    src_crc = int.from_bytes(trailer[0:4], "little")
    tgt_crc = int.from_bytes(trailer[4:8], "little")
    patch_crc = int.from_bytes(trailer[8:12], "little")

    if zlib.crc32(patch[:-4]) & 0xFFFFFFFF != patch_crc:
        raise PatchError(tr("BPS patch self-CRC mismatch."))
    if zlib.crc32(source) & 0xFFFFFFFF != src_crc:
        raise PatchError(tr("BPS source CRC mismatch (wrong source ROM)."))

    actions_end = len(patch) - 12
    idx = len(_BPS_HEADER)

    src_size, idx = _read_vlv(patch[:actions_end], idx)
    tgt_size, idx = _read_vlv(patch[:actions_end], idx)
    meta_size, idx = _read_vlv(patch[:actions_end], idx)
    idx += meta_size  # skip metadata

    out = bytearray(tgt_size)
    out_pos = 0
    src_rel = 0
    tgt_rel = 0

    body = patch[:actions_end]
    while idx < actions_end:
        cmd, idx = _read_vlv(body, idx)
        action = cmd & 0x3
        length = (cmd >> 2) + 1

        if action == _BPS_SOURCE_READ:
            for _ in range(length):
                out[out_pos] = source[out_pos]
                out_pos += 1
        elif action == _BPS_TARGET_READ:
            if idx + length > actions_end:
                raise PatchError(tr("Truncated BPS TargetRead."))
            out[out_pos : out_pos + length] = body[idx : idx + length]
            out_pos += length
            idx += length
        elif action == _BPS_SOURCE_COPY:
            offset_v, idx = _read_vlv(body, idx)
            sign = -1 if (offset_v & 1) else 1
            src_rel += sign * (offset_v >> 1)
            for _ in range(length):
                out[out_pos] = source[src_rel]
                out_pos += 1
                src_rel += 1
        elif action == _BPS_TARGET_COPY:
            offset_v, idx = _read_vlv(body, idx)
            sign = -1 if (offset_v & 1) else 1
            tgt_rel += sign * (offset_v >> 1)
            for _ in range(length):
                out[out_pos] = out[tgt_rel]
                out_pos += 1
                tgt_rel += 1

    if out_pos != tgt_size:
        raise PatchError(
            tr("BPS apply ended at {out_pos}, expected {tgt_size}.", out_pos=out_pos, tgt_size=tgt_size),
        )
    if zlib.crc32(bytes(out)) & 0xFFFFFFFF != tgt_crc:
        raise PatchError(tr("BPS target CRC mismatch (apply produced wrong output)."))
    return bytes(out)


# ---------- Dispatch ----------


def detect_format(patch: bytes) -> str:
    if patch.startswith(_IPS_HEADER):
        return "ips"
    if patch.startswith(_UPS_HEADER):
        return "ups"
    if patch.startswith(_BPS_HEADER):
        return "bps"
    raise PatchError(tr("Unknown patch format (not IPS / UPS / BPS)."))


def detect_format_by_path(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".")
    if suffix in {"ips", "ups", "bps"}:
        return suffix
    return detect_format(path.read_bytes())


def apply_patch(source: bytes, patch: bytes, *, fmt: str | None = None) -> bytes:
    """Apply ``patch`` to ``source`` and return the patched output.
    ``fmt`` may be set explicitly, otherwise the format is sniffed
    from the patch header."""
    if fmt is None:
        fmt = detect_format(patch)
    fmt = fmt.lower()
    if fmt == "ips":
        return apply_ips(source, patch)
    if fmt == "ups":
        return apply_ups(source, patch)
    if fmt == "bps":
        return apply_bps(source, patch)
    raise PatchError(tr("Unsupported patch format: {fmt}", fmt=repr(fmt)))


def apply_patch_file(
    source_path: Path,
    patch_path: Path,
    output_path: Path,
    *,
    expected_sha1: str | None = None,
) -> dict:
    """File-level helper. Returns a small summary dict.

    If ``expected_sha1`` is supplied, the SHA-1 of the patched output
    is compared and a :class:`PatchError` is raised on mismatch — this
    is how the pipeline confirms a hack matches a known dat record.
    """
    src = source_path.read_bytes()
    pat = patch_path.read_bytes()
    fmt = detect_format(pat)
    out = apply_patch(src, pat, fmt=fmt)
    # (Its one caller (api/processing.py apply_patch, admin only) makes
    # output_path a plain file name beside the ROM: no folder, not the ROM.)
    # codeql[py/path-injection]
    output_path.write_bytes(out)

    # (checks the patched ROM against the SHA-1 the dat or patch gives; not for security)
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    sha1 = hashlib.sha1(out, usedforsecurity=False).hexdigest()
    if expected_sha1 and sha1.lower() != expected_sha1.lower():
        raise PatchError(
            tr(
                "Patched output SHA-1 {sha1} did not match expected {expected_sha1}.",
                sha1=sha1,
                expected_sha1=expected_sha1,
            ),
        )
    return {
        "format": fmt,
        "output_size": len(out),
        "output_sha1": sha1,
        "output_path": str(output_path),
    }
