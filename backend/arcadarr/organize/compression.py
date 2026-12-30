"""Optional post-import compression.

Disc-based platforms produce huge ROM files (PSX 700 MB / GC 1.4 GB
each), but the retro-emulation community has standard formats that
shrink them dramatically and play in every modern emulator:

- ``.chd`` — produced by ``chdman`` (MAME). Used for PSX, Saturn,
  Dreamcast, PSP, 3DO, etc.
- ``.rvz`` — produced by ``DolphinTool``. Used for GameCube and Wii.

Both binaries are external. We *never* assume they're installed.
:func:`available_tools` reports presence; :func:`compress` does
nothing when the required tool is missing (and returns a
:class:`CompressionResult` with ``skipped=True``). The import pipeline
calls into this module after a successful import; if compression
succeeds, the original file is removed and the Edition row is updated
to point at the compressed copy.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..words import tr

# Per-platform default compression. Operators can override by setting
# QualityProfile.compress_format = "chd" | "rvz" | "none" (None falls
# back to the platform default).

PLATFORM_DEFAULT_FORMAT: dict[str, str] = {
    # Disc-based: CHD wins.
    "psx": "chd",
    "ps2": "chd",
    "saturn": "chd",
    "dreamcast": "chd",
    "psp": "chd",
    "3do": "chd",
    "tg-cd": "chd",
    "pcecd": "chd",
    "pc-fx": "chd",
    "neogeo-cd": "chd",
    "cdi": "chd",
    "amiga-cd32": "chd",
    # Nintendo discs: RVZ wins.
    "gamecube": "rvz",
    "wii": "rvz",
}


@dataclass
class CompressionResult:
    ok: bool
    skipped: bool = False
    output_path: Path | None = None
    format: str | None = None
    bytes_in: int = 0
    bytes_out: int = 0
    error: str | None = None


# ---------- Capability probe ----------


def _which(name: str) -> str | None:
    return shutil.which(name)


def available_tools() -> dict[str, dict]:
    """Report which compression backends are installed. The Settings
    UI surfaces this on the Quality page, so the operator knows
    whether their selected format will actually run."""
    chdman = _which("chdman")
    dolphin = _which("DolphinTool") or _which("dolphin-tool") or _which("dolphintool")
    return {
        "chd": {
            "available": chdman is not None,
            "binary": chdman,
            "hint": None if chdman else tr("Install MAME's chdman (mame-tools / brew install rom-tools)."),
        },
        "rvz": {
            "available": dolphin is not None,
            "binary": dolphin,
            "hint": None if dolphin else tr("Install Dolphin emulator's DolphinTool (dolphin-tool)."),
        },
    }


def format_for(platform_slug: str | None, profile_format: str | None) -> str | None:
    """Resolve the format to use for a given platform.

    Order of precedence:
    1. Quality profile override (``"none"`` disables compression).
    2. The platform's default from :data:`PLATFORM_DEFAULT_FORMAT`.
    3. ``None`` (no compression).
    """
    if profile_format and profile_format.lower() == "none":
        return None
    if profile_format:
        return profile_format.lower()
    if platform_slug and platform_slug.lower() in PLATFORM_DEFAULT_FORMAT:
        return PLATFORM_DEFAULT_FORMAT[platform_slug.lower()]
    return None


# ---------- Backends ----------


def _run_chdman(source: Path, target: Path, *, timeout: int) -> CompressionResult:
    binary = _which("chdman")
    if binary is None:
        return CompressionResult(
            ok=False,
            skipped=True,
            format="chd",
            error=tr("chdman not found on PATH (skipping compression)."),
        )
    # ``chdman createcd`` for cue/iso, ``createdvd`` for DVD images.
    # We sniff the source extension; .iso/.cue → createcd, .gcm/.iso
    # for big-disc → createdvd.
    src_ext = source.suffix.lower()
    sub = "createcd"
    if src_ext in (".gcm", ".wbfs", ".dvd"):
        sub = "createdvd"
    cmd = [binary, sub, "-i", str(source), "-o", str(target), "-f"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CompressionResult(
            ok=False,
            format="chd",
            error=tr("chdman timed out after {timeout}s", timeout=timeout),
        )
    if proc.returncode != 0:
        return CompressionResult(
            ok=False,
            format="chd",
            error=(proc.stderr or proc.stdout or "chdman failed")[:500],
        )
    if not target.exists():
        return CompressionResult(
            ok=False,
            format="chd",
            error=tr("chdman exited 0 but output file is missing."),
        )
    return CompressionResult(
        ok=True,
        format="chd",
        output_path=target,
        bytes_in=source.stat().st_size,
        bytes_out=target.stat().st_size,
    )


def _run_dolphin(source: Path, target: Path, *, timeout: int) -> CompressionResult:
    binary = _which("DolphinTool") or _which("dolphin-tool") or _which("dolphintool")
    if binary is None:
        return CompressionResult(
            ok=False,
            skipped=True,
            format="rvz",
            error=tr("DolphinTool not found on PATH (skipping compression)."),
        )
    cmd = [
        binary,
        "convert",
        "--input",
        str(source),
        "--output",
        str(target),
        "--format=rvz",
        "--block_size=131072",
        "--compression=zstd",
        "--compression_level=5",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CompressionResult(
            ok=False,
            format="rvz",
            error=tr("DolphinTool timed out after {timeout}s", timeout=timeout),
        )
    if proc.returncode != 0:
        return CompressionResult(
            ok=False,
            format="rvz",
            error=(proc.stderr or proc.stdout or "DolphinTool failed")[:500],
        )
    if not target.exists():
        return CompressionResult(
            ok=False,
            format="rvz",
            error=tr("DolphinTool exited 0 but output file is missing."),
        )
    return CompressionResult(
        ok=True,
        format="rvz",
        output_path=target,
        bytes_in=source.stat().st_size,
        bytes_out=target.stat().st_size,
    )


# ---------- Top-level ----------


def compress(
    source: Path,
    *,
    fmt: str,
    output_dir: Path | None = None,
    timeout: int = 600,
) -> CompressionResult:
    """Compress ``source`` to ``fmt`` (``"chd"`` or ``"rvz"``).

    The output is written next to ``source`` (or in ``output_dir`` if
    given) with the requested extension. The operator's ROM file on
    disk is untouched — the import pipeline performs the swap only
    after this call returns ``ok=True``.
    """
    if not source.exists():
        return CompressionResult(ok=False, format=fmt, error=tr("Source not found: {source}", source=source))

    fmt = fmt.lower()
    if fmt not in ("chd", "rvz"):
        return CompressionResult(
            ok=False,
            format=fmt,
            error=tr("Unsupported compression format: {fmt}", fmt=repr(fmt)),
        )

    out_dir = output_dir if output_dir is not None else source.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{source.stem}.{fmt}"

    if fmt == "chd":
        return _run_chdman(source, target, timeout=timeout)
    return _run_dolphin(source, target, timeout=timeout)
