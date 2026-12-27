"""verify_rom — hashes a real file, looks up via DatIndex, classifies."""

from __future__ import annotations

import hashlib
import zlib
from textwrap import dedent

import pytest

from arcadarr import verification
from arcadarr.models import VerificationStatus
from arcadarr.verification.dats import parse_dat_file


def _write_with_known_hash(path, payload: bytes):
    path.write_bytes(payload)
    sha1 = hashlib.sha1(payload).hexdigest()
    crc = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
    return sha1, crc


def _make_dat(folder, *, sha1: str, crc: str, source: str = "nointro", bad: bool = False):
    title = "Test Game [b]" if bad else "Test Game (USA)"
    homepage = "https://www.no-intro.org" if source == "nointro" else "http://redump.org"
    folder.mkdir(parents=True, exist_ok=True)
    dat = folder / f"{source}.dat"
    dat.write_text(dedent(f"""\
        <?xml version="1.0"?>
        <datafile>
          <header>
            <name>Test Set</name>
            <homepage>{homepage}</homepage>
          </header>
          <game name="{title}">
            <rom name="rom.bin" size="32" crc="{crc}" sha1="{sha1}"/>
          </game>
        </datafile>
        """))
    return parse_dat_file(dat)


@pytest.fixture(autouse=True)
def clear_module_cache():
    verification.clear_cache()
    yield
    verification.clear_cache()


def test_hash_file_returns_correct_sha1_and_crc32(tmp_path):
    payload = b"arcadarr-test"
    f = tmp_path / "x.bin"
    sha1, crc = _write_with_known_hash(f, payload)
    out_sha, out_crc = verification.hash_file(f)
    assert out_sha == sha1
    assert out_crc == crc


def test_verify_rom_unverified_with_no_dats(tmp_path):
    f = tmp_path / "rom.bin"
    f.write_bytes(b"\x00" * 64)
    res = verification.verify_rom(f)
    assert res.status == VerificationStatus.UNVERIFIED
    assert res.matched_title is None
    assert len(res.sha1) == 40


def test_verify_rom_matches_nointro(tmp_path):
    f = tmp_path / "rom.bin"
    sha1, crc = _write_with_known_hash(f, b"\x42" * 32)
    idx = _make_dat(tmp_path / "dats", sha1=sha1, crc=crc, source="nointro")
    res = verification.verify_rom(f, indexes=[idx])
    assert res.status == VerificationStatus.VERIFIED_NOINTRO
    assert res.matched_title == "Test Game (USA)"
    assert res.dat_source == "nointro"


def test_verify_rom_matches_redump(tmp_path):
    f = tmp_path / "rom.bin"
    sha1, crc = _write_with_known_hash(f, b"\x99" * 32)
    idx = _make_dat(tmp_path / "dats", sha1=sha1, crc=crc, source="redump")
    res = verification.verify_rom(f, indexes=[idx])
    assert res.status == VerificationStatus.VERIFIED_REDUMP


def test_verify_rom_flags_bad_dump(tmp_path):
    f = tmp_path / "rom.bin"
    sha1, crc = _write_with_known_hash(f, b"\xaa" * 32)
    idx = _make_dat(tmp_path / "dats", sha1=sha1, crc=crc, source="nointro", bad=True)
    res = verification.verify_rom(f, indexes=[idx])
    assert res.status == VerificationStatus.BAD_DUMP
    assert "[b]" in res.matched_title


def test_verify_rom_uses_module_cache(tmp_path):
    f = tmp_path / "rom.bin"
    sha1, crc = _write_with_known_hash(f, b"\x77" * 32)
    dats_dir = tmp_path / "dats"
    _make_dat(dats_dir, sha1=sha1, crc=crc)
    verification.load_all_dats(dats_dir)
    res = verification.verify_rom(f)
    assert res.status == VerificationStatus.VERIFIED_NOINTRO


def test_verify_rom_falls_back_to_crc(tmp_path):
    """Even if SHA-1 doesn't match, a CRC hit still verifies."""
    f = tmp_path / "rom.bin"
    sha1, crc = _write_with_known_hash(f, b"\x55" * 32)
    # Build a dat that has the right CRC but a deliberately wrong SHA-1.
    bogus_sha = "0" * 40
    idx = _make_dat(tmp_path / "dats", sha1=bogus_sha, crc=crc)
    res = verification.verify_rom(f, indexes=[idx])
    assert res.status == VerificationStatus.VERIFIED_NOINTRO


def test_load_all_dats_clears_old(tmp_path):
    dats_dir = tmp_path / "dats"
    _make_dat(dats_dir, sha1="a" * 40, crc="00000001")
    verification.load_all_dats(dats_dir)
    assert len(verification.loaded_dats()) == 1

    other = tmp_path / "other"
    verification.load_all_dats(other)
    assert verification.loaded_dats() == []


def test_unknown_source_match_does_not_claim_verified(tmp_path):
    """If the dat source is 'unknown' we don't claim a No-Intro / Redump
    stamp, even on a hash match."""
    f = tmp_path / "rom.bin"
    sha1, crc = _write_with_known_hash(f, b"x")
    folder = tmp_path / "misc"
    folder.mkdir()
    dat = folder / "x.dat"
    dat.write_text(dedent(f"""\
        <?xml version="1.0"?>
        <datafile>
          <header><name>Misc</name></header>
          <game name="x"><rom name="x" size="1" crc="{crc}" sha1="{sha1}"/></game>
        </datafile>
        """))
    idx = parse_dat_file(dat)
    assert idx.source == "unknown"
    res = verification.verify_rom(f, indexes=[idx])
    assert res.status == VerificationStatus.UNVERIFIED
    # Still records the matched title for the operator's benefit.
    assert res.matched_title == "x"
