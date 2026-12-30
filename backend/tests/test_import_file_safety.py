"""Files from other apps: a DOCTYPE in any encoding is refused, and names
that look like formulas are written so a spreadsheet won't run them."""

from __future__ import annotations

import csv
import io

import pytest

from arcadarr.csvsafe import plain_cell, spreadsheet_cell
from arcadarr.services import moving_over as mo
from arcadarr.services.moving_over.safe_files import UnsafeFile, read_entries

EVIL = (
    '<?xml version="1.0" encoding="{enc}"?>\n'
    '<!DOCTYPE gameList [<!ENTITY x "expanded">]>\n'
    "<gameList><game><name>&x;</name></game></gameList>"
)
PLAIN = '<?xml version="1.0" encoding="{enc}"?>\n<gameList><game><name>Mario</name></game></gameList>'

ENCODINGS = [
    ("utf-8", "UTF-8", b""),
    ("utf-16-le", "UTF-16", b"\xff\xfe"),
    ("utf-16-be", "UTF-16", b"\xfe\xff"),
    ("utf-16", "UTF-16", b""),  # Python's own: adds its byte-order mark
]


@pytest.mark.parametrize("codec,decl,bom", ENCODINGS)
def test_a_doctype_is_refused_in_any_encoding(tmp_path, codec, decl, bom):
    f = tmp_path / "gamelist.xml"
    f.write_bytes(bom + EVIL.format(enc=decl).encode(codec))
    with pytest.raises(UnsafeFile, match="DOCTYPE"):
        read_entries(f, {"game"}, {"name"})


@pytest.mark.parametrize("codec,decl,bom", ENCODINGS)
def test_a_plain_list_is_read_in_any_encoding(tmp_path, codec, decl, bom):
    f = tmp_path / "gamelist.xml"
    f.write_bytes(bom + PLAIN.format(enc=decl).encode(codec))
    assert [e.findtext("name") for e in read_entries(f, {"game"}, {"name"})] == ["Mario"]


@pytest.mark.parametrize("name", ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"])
def test_formula_names_are_written_as_text_and_read_back(name):
    cell = spreadsheet_cell(name)
    assert cell == "'" + name
    assert plain_cell(cell) == name


def test_ordinary_names_are_left_alone():
    for name in ["Mario", "'quoted'", "", "1+1"]:
        assert spreadsheet_cell(name) == name and plain_cell(name) == name


def test_leftovers_csv_guards_names():
    text = mo.leftovers_csv([{"title": "=1+1", "system": "snes", "what": "save", "value": "-x", "why": "ok"}])
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[1][:2] == ["'=1+1", "snes"] and rows[1][3] == "'-x"


def test_export_csv_guards_names(client, sample_platform):
    assert client.post("/api/games", json={"title": "=1+1", "platform_slug": "snes"}).status_code in (
        200,
        201,
    )
    rows = list(csv.reader(io.StringIO(client.get("/api/moving-over/export.csv").text)))
    names = [r[1] for r in rows[1:]]
    assert "'=1+1" in names
    # The Vault reads this file and takes the ' off the same way.
    assert plain_cell("'=1+1") == "=1+1"


def test_the_library_csv_round_trips_a_formula_name(client, sample_platform):
    client.post("/api/games", json={"title": "=1+1", "platform_slug": "snes"})
    text = client.get("/api/lists/export?fmt=csv").text
    assert "'=1+1" in text
    r = client.post("/api/lists/import-csv", json={"csv_text": text, "update_existing": True})
    assert r.status_code == 200, r.text
    titles = [g["title"] for g in client.get("/api/games").json()]
    assert titles.count("=1+1") == 1 and "'=1+1" not in titles


# ---- big or odd files --------------------------------------------------------------


def test_only_the_asked_fields_are_kept(tmp_path):
    f = tmp_path / "gamelist.xml"
    junk = "".join(f"<x{i}>{'y' * 50}</x{i}>" for i in range(200))
    f.write_text(f"<gameList><other>{junk}</other><game><name>Mario</name>{junk}</game></gameList>")
    [game] = read_entries(f, {"game"}, {"name"})
    assert [c.tag for c in game] == ["name"]


def test_too_deep_or_too_many_is_refused(tmp_path, monkeypatch):
    from arcadarr.services.moving_over import safe_files

    deep = tmp_path / "deep.xml"
    deep.write_text("<a>" * 40 + "</a>" * 40)
    with pytest.raises(UnsafeFile, match="too deep"):
        read_entries(deep, {"game"}, {"name"})
    monkeypatch.setattr(safe_files, "MAX_XML_ELEMENTS", 50)
    many = tmp_path / "many.xml"
    many.write_text("<gameList>" + "<game><name>a</name></game>" * 40 + "</gameList>")
    with pytest.raises(UnsafeFile, match="too many"):
        read_entries(many, {"game"}, {"name"})


@pytest.mark.parametrize("module", ["esde", "launchbox"])
def test_a_play_count_of_inf_is_zero(module):
    import importlib

    m = importlib.import_module(f"arcadarr.services.moving_over.{module}")
    assert m._int("inf") == 0 and m._int("-inf") == 0 and m._int("nan") == 0 and m._int("7") == 7


@pytest.mark.parametrize(
    "body,why",
    [
        ("".join(f"<t{i}/>" for i in range(2_100)), "different tags"),
        ("<game><name>A</name>" + "<f/>" * 600 + "</game>", "too many fields"),
        ("".join(f'<game a{i}="1"/>' for i in range(2_100)), "different attributes"),
        ("<game " + " ".join(f'a{i}="1"' for i in range(20)) + "/>", "too many attributes"),
        ("<!--" + "x" * (1024**2 + 10) + "-->", "too long"),
        ('<game name="' + "x" * (1024**2 + 10) + '"/>', "too long"),
        ("<game><name>" + "x" * (1024**2 + 10) + "</name></game>", "too long"),
    ],
)
def test_shapes_that_cost_memory_are_refused(tmp_path, body, why):
    # The parser keeps every tag and attribute name it has seen, and a giant
    # tag or comment whole: these are refused in the cheap first pass.
    f = tmp_path / "gamelist.xml"
    f.write_text(f"<gameList>{body}</gameList>")
    with pytest.raises(UnsafeFile, match=why):
        read_entries(f, {"game"}, {"name"})


def test_a_real_sized_launchbox_game_still_reads(tmp_path):
    fields = "".join(f"<Field{i}>value</Field{i}>" for i in range(150))
    f = tmp_path / "Platform.xml"
    f.write_text("<LaunchBox>" + f"<Game><Title>A</Title>{fields}</Game>" * 300 + "</LaunchBox>")
    assert len(read_entries(f, {"Game"}, {"Title"})) == 300
