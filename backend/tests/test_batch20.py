"""B20 — ROM patching, archive extraction, compression dispatch."""

from __future__ import annotations

import io
import tarfile
import zipfile
import zlib
from pathlib import Path

import pytest


# ---------- IPS ----------


def _make_ips(records: list[tuple[int, bytes]]) -> bytes:
    """Build a minimal IPS patch from a list of (offset, payload).
    Used to test pure-Python apply_ips."""
    out = bytearray(b"PATCH")
    for offset, payload in records:
        out += offset.to_bytes(3, "big") + len(payload).to_bytes(2, "big") + payload
    out += b"EOF"
    return bytes(out)


def test_ips_apply_basic():
    from arcadarr.organize.patching import apply_ips

    src = b"AAAAAAAAAA"  # 10 A's
    patch = _make_ips([(2, b"BC"), (7, b"XY")])
    out = apply_ips(src, patch)
    assert out == b"AABCAAAXYA"


def test_ips_apply_extends_output():
    from arcadarr.organize.patching import apply_ips

    src = b"ABCD"
    patch = _make_ips([(8, b"ZZZZ")])
    out = apply_ips(src, patch)
    assert len(out) == 12
    assert out[8:] == b"ZZZZ"


def test_ips_rle_record():
    from arcadarr.organize.patching import apply_ips

    # RLE: offset=0, size=0, rle_size=4, byte=0xFF
    patch = (
        b"PATCH" + (0).to_bytes(3, "big") + (0).to_bytes(2, "big") + (4).to_bytes(2, "big") + b"\xff" + b"EOF"
    )
    out = apply_ips(b"\x00\x00\x00\x00\x00\x00", patch)
    assert out == b"\xff\xff\xff\xff\x00\x00"


def test_ips_rejects_bad_header():
    from arcadarr.organize.patching import PatchError, apply_ips

    with pytest.raises(PatchError):
        apply_ips(b"X", b"NOPE")


# ---------- BPS ----------


def _vlv(val: int) -> bytes:
    """Encode a BPS/UPS variable-length value."""
    out = bytearray()
    while True:
        x = val & 0x7F
        val >>= 7
        if val == 0:
            out.append(x | 0x80)
            break
        out.append(x)
        val -= 1
    return bytes(out)


def test_bps_apply_target_read_only():
    from arcadarr.organize.patching import apply_bps

    src = b"ABCD"
    target = b"WXYZ"

    # All TargetRead actions: 4 bytes worth.
    body = bytearray(b"BPS1")
    body += _vlv(len(src))  # source size
    body += _vlv(len(target))  # target size
    body += _vlv(0)  # metadata size
    # TargetRead, length=4 → cmd = ((4-1) << 2) | 1 = 13
    body += _vlv(((4 - 1) << 2) | 1)
    body += target

    src_crc = zlib.crc32(src) & 0xFFFFFFFF
    tgt_crc = zlib.crc32(target) & 0xFFFFFFFF
    trailer_no_self = src_crc.to_bytes(4, "little") + tgt_crc.to_bytes(4, "little")
    self_crc = zlib.crc32(bytes(body) + trailer_no_self) & 0xFFFFFFFF
    patch = bytes(body) + trailer_no_self + self_crc.to_bytes(4, "little")

    out = apply_bps(src, patch)
    assert out == target


def test_bps_rejects_wrong_source():
    from arcadarr.organize.patching import PatchError, apply_bps

    body = b"BPS1" + _vlv(4) + _vlv(4) + _vlv(0) + _vlv(((4 - 1) << 2) | 1) + b"WXYZ"
    src_crc = zlib.crc32(b"ABCD") & 0xFFFFFFFF
    tgt_crc = zlib.crc32(b"WXYZ") & 0xFFFFFFFF
    trailer = src_crc.to_bytes(4, "little") + tgt_crc.to_bytes(4, "little")
    self_crc = zlib.crc32(body + trailer) & 0xFFFFFFFF
    patch = body + trailer + self_crc.to_bytes(4, "little")

    with pytest.raises(PatchError, match="source CRC"):
        apply_bps(b"WRONG", patch)


# ---------- Format detection ----------


def test_detect_format():
    from arcadarr.organize.patching import detect_format

    assert detect_format(b"PATCH...") == "ips"
    assert detect_format(b"UPS1...") == "ups"
    assert detect_format(b"BPS1...") == "bps"


def test_apply_patch_dispatches():
    from arcadarr.organize.patching import apply_patch

    src = b"AAAA"
    patch = _make_ips([(0, b"B")])
    out = apply_patch(src, patch)
    assert out == b"BAAA"


# ---------- Archive extraction ----------


def test_extract_zip(tmp_path):
    from arcadarr.organize.archives import extract

    archive = tmp_path / "rom.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("game.sfc", b"ROMDATA")

    target = tmp_path / "out"
    result = extract(archive, target)
    assert result.ok
    assert result.format == "zip"
    assert (target / "game.sfc").read_bytes() == b"ROMDATA"


def test_extract_zip_rejects_traversal(tmp_path):
    from arcadarr.organize.archives import extract

    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../escape.sfc", b"BAD")

    result = extract(archive, tmp_path / "out")
    assert not result.ok
    assert "unsafe" in (result.error or "").lower()


def test_extract_tar(tmp_path):
    from arcadarr.organize.archives import extract

    archive = tmp_path / "rom.tar"
    with tarfile.open(archive, "w") as tf:
        info = tarfile.TarInfo("game.sfc")
        data = b"TARROM"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))

    result = extract(archive, tmp_path / "out")
    assert result.ok
    assert result.format == "tar"
    assert (tmp_path / "out" / "game.sfc").read_bytes() == b"TARROM"


def test_extract_unknown_format(tmp_path):
    from arcadarr.organize.archives import extract

    f = tmp_path / "thing.weird"
    f.write_bytes(b"x")
    result = extract(f, tmp_path / "out")
    assert not result.ok


def test_archive_capabilities_reports_zip_native():
    from arcadarr.organize.archives import capabilities

    caps = capabilities()
    assert caps["zip"]["available"] is True
    assert caps["zip"]["kind"] == "native"
    assert caps["tar"]["available"] is True
    # 7z/rar/zst depend on optional packages — just assert the keys exist.
    for key in ("7z", "rar", "zst"):
        assert key in caps


def test_archive_extension_detection():
    from arcadarr.organize.archives import detect_format

    assert detect_format(Path("a.zip")) == "zip"
    assert detect_format(Path("a.tar.gz")) == "tar"
    assert detect_format(Path("a.tar.zst")) == "tar.zst"
    assert detect_format(Path("a.zst")) == "zst"
    assert detect_format(Path("a.7z")) == "7z"
    assert detect_format(Path("a.rar")) == "rar"
    assert detect_format(Path("a.bin")) is None


# ---------- Importer integration ----------


def test_pick_rom_extracts_from_zip(tmp_path, sample_platform, session):
    """Download landed as a .zip whose extension is NOT a ROM ext —
    importer should extract and pick the inner ROM."""
    from arcadarr.services.import_pipeline import _pick_rom_file

    inner = b"ROMDATA"
    download = tmp_path / "download"
    download.mkdir()
    archive = download / "Chrono Trigger (USA).zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("Chrono Trigger.sfc", inner)

    rom = _pick_rom_file(download, session)
    assert rom is not None
    assert rom.suffix == ".sfc"
    assert rom.read_bytes() == inner


def test_pick_rom_passes_through_mame_zip(tmp_path, session):
    """MAME platforms (.zip is the ROM extension) should NOT be
    extracted — the .zip is itself the ROM."""
    from arcadarr.models import Platform
    from arcadarr.services.import_pipeline import _pick_rom_file

    p = Platform(
        slug="arcade",
        name="Arcade",
        short_name="MAME",
        manufacturer="Various",
        rom_extensions=[".zip"],
        folder_name="MAME",
    )
    session.add(p)
    session.commit()

    download = tmp_path / "dl"
    download.mkdir()
    rom = download / "sf2.zip"
    with zipfile.ZipFile(rom, "w") as zf:
        zf.writestr("sf2.bin", b"x")

    picked = _pick_rom_file(download, session)
    assert picked == rom


# ---------- Compression dispatch ----------


def test_compression_capabilities_returns_keys():
    from arcadarr.organize.compression import available_tools

    tools = available_tools()
    assert "chd" in tools
    assert "rvz" in tools
    assert "available" in tools["chd"]


def test_format_for_uses_platform_default():
    from arcadarr.organize.compression import format_for

    assert format_for("psx", None) == "chd"
    assert format_for("gamecube", None) == "rvz"
    assert format_for("nes", None) is None


def test_format_for_profile_override_wins():
    from arcadarr.organize.compression import format_for

    assert format_for("psx", "none") is None
    assert format_for("nes", "chd") == "chd"


def test_compress_rejects_unsupported_format(tmp_path):
    from arcadarr.organize.compression import compress

    src = tmp_path / "x.iso"
    src.write_bytes(b"x")
    r = compress(src, fmt="bogus")
    assert not r.ok


def test_compress_skipped_when_binary_missing(tmp_path, monkeypatch):
    from arcadarr.organize import compression

    src = tmp_path / "x.iso"
    src.write_bytes(b"x")
    monkeypatch.setattr(compression, "_which", lambda _: None)
    r = compression.compress(src, fmt="chd")
    assert not r.ok
    assert r.skipped


# ---------- Processing API ----------


def test_capabilities_endpoint(client):
    r = client.get("/api/processing/capabilities")
    assert r.status_code == 200
    body = r.json()
    assert "archives" in body
    assert "compression" in body
    assert body["patching"] == {"ips": True, "ups": True, "bps": True}


def test_apply_patch_endpoint(client, tmp_path, sample_game, session):
    """End-to-end: upload an IPS patch as a companion, then call
    /api/editions/{id}/apply-patch."""
    from arcadarr.models import Edition, VerificationStatus

    # Stage a fake source ROM on disk so the endpoint can read it.
    rom_path = tmp_path / "rom.sfc"
    rom_path.write_bytes(b"AAAAAAAA")
    e = Edition(
        game_id=sample_game.id,
        file_path=str(rom_path),
        file_size=8,
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=50,
    )
    session.add(e)
    session.commit()
    session.refresh(e)

    patch_bytes = _make_ips([(0, b"B")])
    r = client.post(
        f"/api/games/{sample_game.id}/companions?kind=patch",
        files={"file": ("hack.ips", io.BytesIO(patch_bytes), "application/octet-stream")},
    )
    assert r.status_code == 201, r.text
    cid = r.json()["id"]

    r = client.post(
        f"/api/editions/{e.id}/apply-patch",
        json={"companion_id": cid},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["format"] == "ips"
    assert Path(body["output_path"]).read_bytes() == b"BAAAAAAA"


def test_apply_patch_writes_only_a_plain_name_beside_the_rom(client, tmp_path, sample_game, session):
    """The patched file's name is typed: a folder in it, or the ROM's own
    name, is refused, so nothing is written outside the ROM's folder and the
    original is never replaced."""
    from arcadarr.models import Edition, VerificationStatus

    rom_dir = tmp_path / "roms"
    rom_dir.mkdir()
    rom_path = rom_dir / "rom.sfc"
    rom_path.write_bytes(b"AAAAAAAA")
    e = Edition(
        game_id=sample_game.id,
        file_path=str(rom_path),
        file_size=8,
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=50,
    )
    session.add(e)
    session.commit()
    session.refresh(e)
    r = client.post(
        f"/api/games/{sample_game.id}/companions?kind=patch",
        files={"file": ("hack.ips", io.BytesIO(_make_ips([(0, b"B")])), "application/octet-stream")},
    )
    cid = r.json()["id"]
    outside = tmp_path / "outside.sfc"
    for name in ("../outside.sfc", str(outside), "sub/x.sfc", "..\\outside.sfc", "rom.sfc", "..", "a\0b"):
        r = client.post(f"/api/editions/{e.id}/apply-patch", json={"companion_id": cid, "output_name": name})
        assert r.status_code == 400, (name, r.status_code, r.text)
    assert not outside.exists()
    assert rom_path.read_bytes() == b"AAAAAAAA"
    r = client.post(f"/api/editions/{e.id}/apply-patch", json={"companion_id": cid, "output_name": "Hack: v2.sfc"})
    assert r.status_code == 200, r.text
    assert Path(r.json()["output_path"]).parent == rom_dir


def test_apply_patch_rejects_non_patch_companion(client, sample_game, session):
    from arcadarr.models import Edition, VerificationStatus

    e = Edition(
        game_id=sample_game.id,
        file_path="/nonexistent",
        file_size=0,
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=0,
    )
    session.add(e)
    session.commit()
    session.refresh(e)

    r = client.post(
        f"/api/games/{sample_game.id}/companions?kind=save",
        files={"file": ("save.sav", io.BytesIO(b"x"), "application/octet-stream")},
    )
    cid = r.json()["id"]

    r = client.post(
        f"/api/editions/{e.id}/apply-patch",
        json={"companion_id": cid},
    )
    assert r.status_code == 400
    assert "patch" in r.json()["detail"].lower()
