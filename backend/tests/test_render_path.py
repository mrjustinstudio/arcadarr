"""render_path — pure template tests."""

from __future__ import annotations

from pathlib import Path

from arcadarr.organize.rename import (
    DEFAULT_TEMPLATE,
    SAFE_FALLBACK_TEMPLATE,
    render_path,
)


def _tokens(**overrides):
    base = {
        "platform_folder": "Nintendo - Super Nintendo Entertainment System",
        "title": "Chrono Trigger",
        "year": "1995",
        "region": "USA",
        "revision": "",
        "publisher": "Square",
        "developer": "Square",
        "verification": "verified_nointro",
        "ext": ".sfc",
    }
    base.update(overrides)
    return base


def test_default_template():
    p = render_path(DEFAULT_TEMPLATE, _tokens())
    assert p == Path("Nintendo - Super Nintendo Entertainment System") / "Chrono Trigger (1995) [USA].sfc"


def test_no_template_uses_default():
    p = render_path(None, _tokens())
    assert ".sfc" in str(p)


def test_no_template_uses_default_empty_string():
    p = render_path("", _tokens())
    assert ".sfc" in str(p)


def test_missing_year_collapses_parens():
    p = render_path(DEFAULT_TEMPLATE, _tokens(year=""))
    assert "()" not in str(p)
    assert "Chrono Trigger" in str(p)


def test_missing_region_collapses_brackets():
    p = render_path(DEFAULT_TEMPLATE, _tokens(region=""))
    assert "[]" not in str(p)


def test_unknown_token_falls_back():
    p = render_path("{platform_folder}/{title} {bogus}{ext}", _tokens())
    # Fallback template is used → no "{bogus}" in output.
    assert "{bogus}" not in str(p)
    assert ".sfc" in str(p)


def test_strips_invalid_filesystem_chars():
    p = render_path(DEFAULT_TEMPLATE, _tokens(title="Bad: <name>?"))
    assert ":" not in str(p)
    assert "<" not in str(p)
    assert "?" not in str(p)


def test_slashes_inside_a_token_dont_create_directories():
    p = render_path(DEFAULT_TEMPLATE, _tokens(title="Folder/Title"))
    parts = p.parts
    # Two components total: platform folder + filename.
    assert len(parts) == 2
    assert "Folder" in parts[1]
    assert "Title" in parts[1]


def test_revision_token_present_when_supplied():
    template = "{platform_folder}/{title} ({year}) [{region}] [{revision}]{ext}"
    p = render_path(template, _tokens(revision="Rev A"))
    assert "[Rev A]" in str(p)


def test_revision_token_collapses_when_missing():
    template = "{platform_folder}/{title} ({year}) [{region}] [{revision}]{ext}"
    p = render_path(template, _tokens(revision=""))
    assert "[]" not in str(p)


def test_pathological_empty_template_falls_back_to_title():
    p = render_path("/", _tokens())
    # Pathological template → at minimum the title with extension.
    assert p.name.endswith(".sfc")


def test_extension_appended_when_template_omits_ext():
    p = render_path("{platform_folder}/{title}", _tokens())
    # Without {ext} in the template, render_path adds it so we don't
    # produce extension-less files.
    assert str(p).endswith(".sfc")


def test_safe_fallback_template_definition_renders():
    """The fallback template itself shouldn't produce broken paths."""
    p = render_path(SAFE_FALLBACK_TEMPLATE, _tokens())
    assert p.suffix == ".sfc"


def test_returns_relative_path():
    p = render_path(DEFAULT_TEMPLATE, _tokens())
    assert not p.is_absolute()
