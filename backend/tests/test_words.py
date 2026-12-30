"""The server's replies in each person's language (arcadarr/words.py):
every language file has every word the code asks for, nothing stale, and
each translation keeps the English's {values}."""

from __future__ import annotations

import json

import pytest

from arcadarr import languages, words
from arcadarr.words import LOCALES, VALUE, keys_in_code

LANGS = tuple(c for c in languages.CODES if c != "en")


def _values(text: str) -> set[str]:
    return set(VALUE.findall(text))


def test_the_code_has_words_to_translate():
    assert len(keys_in_code()) > 50


@pytest.mark.parametrize("code", LANGS)
def test_each_file_has_every_word_and_the_same_values(code):
    keys = keys_in_code()
    have = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    assert sorted(k for k in keys if not have.get(k)) == [], f"python scripts/i18n_check.py --write {code}"
    assert sorted(k for k in have if k not in keys) == []
    for key, value in have.items():
        if "|" in key:
            one, other = key.split("|")
            assert set(value) >= {"one", "other"}, key
            for form, text in value.items():
                english = one if form == "one" else other
                assert _values(text) <= _values(english) | {"n"}, (code, key, form)
                assert _values(text) >= _values(english) - {"n"}, (code, key, form)
        else:
            assert _values(value) == _values(key), (code, key)


def test_the_file_for_a_language():
    assert words.file_for(None) is None
    assert words.file_for("en-GB") is None
    assert words.file_for("es-MX") == "es"
    assert words.file_for("pt") == "pt-BR"
    assert words.file_for("ja") is None


def test_a_reply_comes_in_the_language_asked_for(client):
    english = client.put("/api/users/me/language", json={"language": "xx"}).json()["detail"]
    assert english == "Arcadarr doesn't come in that language yet."
    for code in LANGS:
        r = client.put("/api/users/me/language", json={"language": "xx"}, headers={"Accept-Language": code})
        assert r.json()["detail"] != english, code
    r = client.put("/api/users/me/language", json={"language": "xx"}, headers={"Accept-Language": "ja"})
    assert r.json()["detail"] == english


@pytest.mark.parametrize(
    ("code", "n", "shown"),
    [
        # The same as the browser's toLocaleString for each language.
        (None, 1234567, "1,234,567"),
        ("es", 1234, "1234"),
        ("es", 12345, "12.345"),
        ("fr", 1234, "1\u202f234"),
        ("de", 1234, "1.234"),
        ("pt-BR", 1234567, "1.234.567"),
        ("de", 999, "999"),
    ],
)
def test_numbers_are_written_as_the_website_writes_them(code, n, shown):
    from arcadarr.words import number

    assert number(code, n) == shown
