"""Streaming dat parser — large-file equivalence."""

from __future__ import annotations

from textwrap import dedent

from arcadarr.verification.dats import parse_dat_file


def test_streaming_parser_handles_large_dat(tmp_path):
    """Synthesise a 10k-entry dat file and confirm the streaming
    parser indexes every entry. Memory bounds aren't asserted because
    ``ru_maxrss`` is process-wide and gets poisoned by earlier tests
    — the functional equivalence is what we actually care about."""
    path = tmp_path / "big.dat"
    with path.open("w") as f:
        f.write(
            '<?xml version="1.0"?>\n<datafile>\n'
            '<header><name>Big</name><homepage>https://no-intro.org</homepage></header>\n'
        )
        for i in range(10_000):
            sha = f"{i:040x}"[:40]
            f.write(
                f'<game name="Game {i}"><rom name="r{i}" size="0" '
                f'crc="{i:08x}" sha1="{sha}"/></game>\n'
            )
        f.write("</datafile>\n")

    idx = parse_dat_file(path)
    assert idx.source == "nointro"
    assert idx.entry_count == 10_000
    assert idx.lookup_sha1("0" * 40) is not None
    assert idx.lookup_sha1(f"{9999:040x}"[:40]) is not None


def test_streaming_parser_preserves_classification(tmp_path):
    blob = dedent("""\
        <?xml version="1.0"?>
        <datafile>
          <header>
            <name>Sega Saturn</name>
            <homepage>http://redump.org</homepage>
          </header>
          <game name="Game (USA)">
            <rom name="x" size="0" crc="aabbccdd"
                 sha1="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"/>
          </game>
        </datafile>
        """)
    p = tmp_path / "redump.dat"
    p.write_text(blob)
    idx = parse_dat_file(p)
    assert idx.source == "redump"
    assert idx.lookup_sha1("a" * 40) is not None


def test_streaming_parser_picks_up_bad_dump_marker(tmp_path):
    blob = dedent("""\
        <?xml version="1.0"?>
        <datafile>
          <header><name>Test</name><homepage>https://no-intro.org</homepage></header>
          <game name="Bad Game [b]">
            <rom name="x" size="0" crc="00000001"
                 sha1="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"/>
          </game>
        </datafile>
        """)
    p = tmp_path / "bad.dat"
    p.write_text(blob)
    idx = parse_dat_file(p)
    entry = idx.lookup_sha1("b" * 40)
    assert entry is not None
    assert entry.is_bad_dump is True
