"""Sanity tests — confirm the package imports and the FastAPI app boots."""

from __future__ import annotations


def test_package_imports():
    import arcadarr  # noqa: F401

    assert arcadarr.__version__


def test_app_boots():
    from arcadarr.main import create_app

    app = create_app()
    assert app.title == "Arcadarr"
