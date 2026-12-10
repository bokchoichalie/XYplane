"""Shared pytest fixtures: isolate persistent QSettings from user settings."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings

from xyplane import prefs


@pytest.fixture(autouse=True)
def isolated_prefs(tmp_path, monkeypatch):
    """Redirect xyplane.prefs.app_settings() to a per-test INI file."""
    ini_path = str(tmp_path / "xyplane_prefs.ini")

    def _app_settings():
        return QSettings(ini_path, QSettings.IniFormat)

    monkeypatch.setattr(prefs, "app_settings", _app_settings)
    return _app_settings
