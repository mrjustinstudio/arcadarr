"""Cached health checks come in each reader's language, not the language of
whoever filled the cache."""

from __future__ import annotations

import json

from arcadarr import words
from arcadarr.services import health_checks


class _DownProwlarr:
    def test_connection(self):
        return False, "timeout"


def test_a_cached_check_is_in_each_readers_language(monkeypatch):
    from arcadarr.indexers import prowlarr

    monkeypatch.setattr(prowlarr.ProwlarrIndexer, "from_config", classmethod(lambda cls: _DownProwlarr()))
    health_checks.clear_cache()
    german = json.loads((words.LOCALES / "de.json").read_text(encoding="utf-8"))[
        "Can't reach Prowlarr: {msg}"
    ]
    french = json.loads((words.LOCALES / "fr.json").read_text(encoding="utf-8"))[
        "Can't reach Prowlarr: {msg}"
    ]

    def prowlarr_message(language):
        token = words.LANGUAGE.set(language)
        try:
            return {c["id"]: c for c in health_checks._live_cached(False)}["prowlarr"]["message"]
        finally:
            words.LANGUAGE.reset(token)

    try:
        assert prowlarr_message("de") == german.replace("{msg}", "timeout")  # fills the cache
        assert prowlarr_message(None) == "Can't reach Prowlarr: timeout"  # from the cache
        assert prowlarr_message("fr") == french.replace("{msg}", "timeout")
    finally:
        health_checks.clear_cache()
