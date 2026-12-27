"""Logiqx dat parser + DatIndex lookups."""

from __future__ import annotations

from textwrap import dedent

import pytest

from arcadarr.verification.dats import (
    DatIndex,
    load_dats_dir,
    parse_dat_file,
)


NOINTRO_SAMPLE = dedent(
    """\
    <?xml version="1.0"?>
    <datafile>
      <header>
        <name>Nintendo - Super Nintendo Entertainment System</name>
        <description>Nintendo - Super Nintendo Entertainment System (Test)</description>
        <version>20240501</version>
        <homepage>https://www.no-intro.org</homepage>
      </header>
      <game name="Super Mario World (USA)">
        <description>Super Mario World (USA)</description>
        <rom name="Super Mario World (USA).sfc" size="524288"
             crc="b19ed489"
             md5="cdd3c8c37322978ca8669b34bc89c804"
             sha1="6b47bb75d16514b6a476aa0c73a683a2a4c18765"/>
      </game>
      <game name="Chrono Trigger (USA)">
        <description>Chrono Trigger (USA)</description>
        <rom name="Chrono Trigger (USA).sfc" size="4194304"
             crc="2d206bf7"
             sha1="de28488ef93e2eb38ab95cf3c7ad7e9aebcf4bb1"/>
      </game>
      <game name="Some Hack [b]">
        <description>Some Hack [b]</description>
        <rom name="badhack.sfc" size="524288"
             crc="deadbeef"
             sha1="1111111111111111111111111111111111111111"/>
      </game>
    </datafile>
    """
)

REDUMP_SAMPLE = dedent(
    """\
    <?xml version="1.0"?>
    <datafile>
      <header>
        <name>Sony - PlayStation</name>
        <version>20240601</version>
        <homepage>http://redump.org</homepage>
      </header>
      <game name="Final Fantasy VII (USA)">
        <rom name="Final Fantasy VII (USA) (Disc 1).bin" size="734003200"
             crc="ab12cd34"
             sha1="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"/>
      </game>
    </datafile>
    """
)


@pytest.fixture
def dats_dir(tmp_path):
    d = tmp_path / "dats"
    d.mkdir()
    (d / "snes_no-intro.dat").write_text(NOINTRO_SAMPLE)
    (d / "ps1_redump.dat").write_text(REDUMP_SAMPLE)
    return d


def test_parse_classifies_nointro_via_homepage(dats_dir):
    idx = parse_dat_file(dats_dir / "snes_no-intro.dat")
    assert idx.source == "nointro"
    assert idx.version == "20240501"
    assert "Super Nintendo" in idx.name


def test_parse_classifies_redump_via_homepage(dats_dir):
    idx = parse_dat_file(dats_dir / "ps1_redump.dat")
    assert idx.source == "redump"


def test_parse_classifies_via_folder(tmp_path):
    folder = tmp_path / "dats" / "no-intro"
    folder.mkdir(parents=True)
    # Header doesn't mention no-intro at all — folder name should classify.
    minimal = dedent("""\
        <?xml version="1.0"?>
        <datafile>
          <header><name>X</name></header>
          <game name="x"><rom name="x" size="0" crc="00000000" sha1="0000000000000000000000000000000000000000"/></game>
        </datafile>
        """)
    (folder / "x.dat").write_text(minimal)
    idx = parse_dat_file(folder / "x.dat")
    assert idx.source == "nointro"


def test_parse_returns_unknown_when_unclassifiable(tmp_path):
    blob = dedent("""\
        <?xml version="1.0"?>
        <datafile>
          <header><name>Misc</name></header>
          <game name="x"><rom name="x" size="0" crc="00000000" sha1="0000000000000000000000000000000000000000"/></game>
        </datafile>
        """)
    f = tmp_path / "misc.dat"
    f.write_text(blob)
    assert parse_dat_file(f).source == "unknown"


def test_parse_rejects_non_logiqx(tmp_path):
    f = tmp_path / "bogus.xml"
    f.write_text("<not_a_datafile/>")
    with pytest.raises(ValueError):
        parse_dat_file(f)


def test_lookup_by_sha1(dats_dir):
    idx = parse_dat_file(dats_dir / "snes_no-intro.dat")
    entry = idx.lookup_sha1("6b47bb75d16514b6a476aa0c73a683a2a4c18765")
    assert entry is not None
    assert entry.title == "Super Mario World (USA)"
    assert entry.size == 524288


def test_lookup_by_crc32(dats_dir):
    idx = parse_dat_file(dats_dir / "snes_no-intro.dat")
    entry = idx.lookup_crc32("b19ed489")
    assert entry is not None
    assert entry.title == "Super Mario World (USA)"


def test_lookup_uppercase_sha1_normalized(dats_dir):
    idx = parse_dat_file(dats_dir / "snes_no-intro.dat")
    upper = "6B47BB75D16514B6A476AA0C73A683A2A4C18765"
    assert idx.lookup_sha1(upper) is not None


def test_lookup_returns_none_for_unknown_hash(dats_dir):
    idx = parse_dat_file(dats_dir / "snes_no-intro.dat")
    assert idx.lookup_sha1("0" * 40) is None
    assert idx.lookup_crc32("00000000") is None
    assert idx.lookup_sha1("") is None


def test_bad_dump_marker_in_name(dats_dir):
    idx = parse_dat_file(dats_dir / "snes_no-intro.dat")
    e = idx.lookup_sha1("1111111111111111111111111111111111111111")
    assert e is not None
    assert e.is_bad_dump is True


def test_load_dats_dir_returns_all(dats_dir):
    indexes = load_dats_dir(dats_dir)
    sources = {i.source for i in indexes}
    assert sources == {"nointro", "redump"}


def test_load_dats_dir_skips_malformed(dats_dir):
    (dats_dir / "broken.dat").write_text("<not even xml")
    indexes = load_dats_dir(dats_dir)
    # Two valid files still load.
    assert len(indexes) == 2


def test_load_dats_dir_handles_missing_dir(tmp_path):
    assert load_dats_dir(tmp_path / "nope") == []
