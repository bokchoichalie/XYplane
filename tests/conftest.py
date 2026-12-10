"""Shared pytest fixtures: isolate persistent QSettings from user settings."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings

from xyplane import crashlog, prefs, recovery


@pytest.fixture(autouse=True)
def isolated_prefs(tmp_path, monkeypatch):
    """Redirect persistent QSettings, crash logs, and recovery backups to per-test tmp_path."""
    ini_path = str(tmp_path / "xyplane_prefs.ini")

    def _app_settings():
        return QSettings(ini_path, QSettings.IniFormat)

    monkeypatch.setattr(prefs, "app_settings", _app_settings)
    monkeypatch.setattr(crashlog, "logs_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(recovery, "recovery_dir", lambda: tmp_path / "recovery")
    return _app_settings
