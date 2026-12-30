"""Archive extraction with feature detection.

Native, always-on:
- ``.zip`` via the stdlib :mod:`zipfile`
- ``.tar`` / ``.tar.gz`` / ``.tgz`` via stdlib :mod:`tarfile`

Feature-detected (best-effort, optional dependencies):
- ``.7z`` via ``py7zr`` if installed
- ``.zst`` / ``.tar.zst`` via ``zstandard`` if installed
- ``.rar`` via ``rarfile`` (which itself shells out to ``unrar``) if both
  the python package and the binary are present

Goal: an operator who installs nothing extra still gets ZIP/TAR support
for free; power users with the optional packages installed get every
common ROM bundle format. Calls return :class:`ExtractResult` whose
``ok`` flag is False with a human-readable ``error`` rather than
raising on missing-dependency cases — the importer can then surface a
single, calm "install py7zr to import .7z files" message in Settings.
"""

from __future__ import annotations

import shutil
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from ..words import tr

ARCHIVE_EXTENSIONS = (".zip", ".tar", ".tar.gz", ".tgz", ".7z", ".rar", ".zst", ".tar.zst")


@dataclass
class ExtractResult:
    """Outcome of an extract attempt."""

    ok: bool
    target_dir: Path | None = None
    files: list[Path] = field(default_factory=list)
    format: str | None = None  # "zip" | "tar" | "7z" | "rar" | "zst"
    error: str | None = None


def is_archive(path: Path) -> bool:
    name = path.name.lower()
    return any(name.endswith(ext) for ext in ARCHIVE_EXTENSIONS)


def detect_format(path: Path) -> str | None:
    """Return a coarse format string used by ``extract`` and the
    importer's "what went wrong" surface. Falls back to None for
    anything we wouldn't try to extract."""
    name = path.name.lower()
    if name.endswith(".zip"):
        return "zip"
    if name.endswith((".tar.gz", ".tgz", ".tar")):
        return "tar"
    if name.endswith(".tar.zst"):
        return "tar.zst"
    if name.endswith(".7z"):
        return "7z"
    if name.endswith(".rar"):
        return "rar"
    if name.endswith(".zst"):
        return "zst"
    return None


def _outside(target: Path, resolved: Path) -> bool:
    """An entry that would land anywhere but strictly inside ``target``. A
    plain prefix check let ``../.extracted-ab/x`` past ``.extracted-a``."""
    root = target.resolve()
    return resolved == root or root not in resolved.parents


# ---------- Native ----------


def _extract_zip(path: Path, target: Path) -> ExtractResult:
    try:
        with zipfile.ZipFile(path) as zf:
            # Reject path traversal — never trust archive entry names.
            for name in zf.namelist():
                resolved = (target / name).resolve()
                if _outside(target, resolved):
                    return ExtractResult(
                        ok=False,
                        format="zip",
                        error=tr("Refusing to extract unsafe entry {name}.", name=repr(name)),
                    )
            zf.extractall(target)
    except zipfile.BadZipFile as e:
        return ExtractResult(ok=False, format="zip", error=tr("Bad ZIP: {e}", e=e))
    return _result(target, "zip")


def _extract_tar(path: Path, target: Path) -> ExtractResult:
    try:
        with tarfile.open(path) as tf:
            for member in tf.getmembers():
                resolved = (target / member.name).resolve()
                if _outside(target, resolved):
                    return ExtractResult(
                        ok=False,
                        format="tar",
                        error=tr("Refusing to extract unsafe entry {name}.", name=repr(member.name)),
                    )
            # ``filter='data'`` is the post-CVE-2025 safe default.
            tf.extractall(target, filter="data")
    except tarfile.TarError as e:
        return ExtractResult(ok=False, format="tar", error=tr("Bad TAR: {e}", e=e))
    return _result(target, "tar")


# ---------- Optional ----------


def _extract_7z(path: Path, target: Path) -> ExtractResult:
    try:
        import py7zr  # type: ignore[import-not-found]
    except ImportError:
        return ExtractResult(
            ok=False,
            format="7z",
            error=tr("7z support requires py7zr. Install with: pip install py7zr"),
        )
    try:
        with py7zr.SevenZipFile(path, "r") as sz:
            for name in sz.getnames():
                if _outside(target, (target / name).resolve()):
                    return ExtractResult(
                        ok=False,
                        format="7z",
                        error=tr("Refusing to extract unsafe entry {name}.", name=repr(name)),
                    )
            sz.extractall(path=target)
    except Exception as e:  # py7zr raises a variety; treat all the same
        return ExtractResult(ok=False, format="7z", error=tr("Bad 7z: {e}", e=e))
    return _result(target, "7z")


def _extract_rar(path: Path, target: Path) -> ExtractResult:
    try:
        import rarfile  # type: ignore[import-not-found]
    except ImportError:
        return ExtractResult(
            ok=False,
            format="rar",
            error=tr("RAR support requires rarfile. Install with: pip install rarfile"),
        )
    if shutil.which("unrar") is None and shutil.which("unar") is None:
        return ExtractResult(
            ok=False,
            format="rar",
            error=tr("RAR support also requires the 'unrar' (or 'unar') binary on PATH."),
        )
    try:
        with rarfile.RarFile(path) as rf:
            for name in rf.namelist():
                resolved = (target / name).resolve()
                if _outside(target, resolved):
                    return ExtractResult(
                        ok=False,
                        format="rar",
                        error=tr("Refusing to extract unsafe entry {name}.", name=repr(name)),
                    )
            rf.extractall(target)
    except rarfile.Error as e:
        return ExtractResult(ok=False, format="rar", error=tr("Bad RAR: {e}", e=e))
    return _result(target, "rar")


def _extract_zst(path: Path, target: Path) -> ExtractResult:
    """Plain .zst is a single-file compressor — decompress to
    ``target / <stem>``. .tar.zst is a tar inside, decompress and then
    untar."""
    try:
        import zstandard as zstd  # type: ignore[import-not-found]
    except ImportError:
        return ExtractResult(
            ok=False,
            format="zst",
            error=tr("Zstd support requires zstandard. Install with: pip install zstandard"),
        )

    is_tar = path.name.lower().endswith(".tar.zst")
    out_name = path.name[: -len(".zst")] if path.name.lower().endswith(".zst") else path.name
    out_path = target / out_name

    try:
        dctx = zstd.ZstdDecompressor()
        with path.open("rb") as src, out_path.open("wb") as dst:
            dctx.copy_stream(src, dst)
    except zstd.ZstdError as e:
        return ExtractResult(ok=False, format="zst", error=tr("Bad zstd: {e}", e=e))

    if is_tar:
        # Replace the intermediate tar with the untarred contents.
        tar_result = _extract_tar(out_path, target)
        out_path.unlink(missing_ok=True)
        if not tar_result.ok:
            return tar_result
        return _result(target, "tar.zst")
    return _result(target, "zst")


# ---------- Top-level dispatch ----------


def extract(path: Path, target_dir: Path) -> ExtractResult:
    """Extract ``path`` into ``target_dir``. ``target_dir`` is created
    if necessary. Never raises on supported-but-unavailable formats —
    returns a result with ``ok=False`` and a human message instead."""
    if not path.exists():
        return ExtractResult(ok=False, error=tr("Archive not found: {path}", path=path))
    target_dir.mkdir(parents=True, exist_ok=True)
    fmt = detect_format(path)
    if fmt is None:
        return ExtractResult(
            ok=False,
            error=tr("Not a supported archive format: {name}", name=path.name),
        )
    if fmt == "zip":
        return _extract_zip(path, target_dir)
    if fmt == "tar":
        return _extract_tar(path, target_dir)
    if fmt == "7z":
        return _extract_7z(path, target_dir)
    if fmt == "rar":
        return _extract_rar(path, target_dir)
    if fmt in ("zst", "tar.zst"):
        return _extract_zst(path, target_dir)
    return ExtractResult(ok=False, error=tr("Unsupported format: {fmt}", fmt=fmt))


def _result(target: Path, fmt: str) -> ExtractResult:
    # Links an archive made are left out: one could point anywhere.
    files = [p for p in target.rglob("*") if p.is_file() and not p.is_symlink()]
    return ExtractResult(ok=True, target_dir=target, files=files, format=fmt)


# ---------- Capability probe (for Settings UI) ----------


def capabilities() -> dict[str, dict]:
    """Report which formats this install can handle. The Settings UI
    (B20) renders a row per format with availability + install hint."""
    out: dict[str, dict] = {
        "zip": {"available": True, "kind": "native"},
        "tar": {"available": True, "kind": "native"},
    }

    try:
        import py7zr  # type: ignore[import-not-found]  # noqa: F401

        out["7z"] = {"available": True, "kind": "optional"}
    except ImportError:
        out["7z"] = {
            "available": False,
            "kind": "optional",
            "hint": "pip install py7zr",
        }

    try:
        import rarfile  # type: ignore[import-not-found]  # noqa: F401

        bin_present = shutil.which("unrar") is not None or shutil.which("unar") is not None
        out["rar"] = {
            "available": bin_present,
            "kind": "optional",
            "hint": None if bin_present else tr("Install the 'unrar' or 'unar' binary"),
        }
    except ImportError:
        out["rar"] = {
            "available": False,
            "kind": "optional",
            "hint": "pip install rarfile + 'unrar' binary",
        }

    try:
        import zstandard  # type: ignore[import-not-found]  # noqa: F401

        out["zst"] = {"available": True, "kind": "optional"}
    except ImportError:
        out["zst"] = {
            "available": False,
            "kind": "optional",
            "hint": "pip install zstandard",
        }

    return out
