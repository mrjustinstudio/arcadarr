"""Monitoring helpers."""

from __future__ import annotations


def is_monitored(game) -> bool:
    return bool(getattr(game, "monitored", False))
