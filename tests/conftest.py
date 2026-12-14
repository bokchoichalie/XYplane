"""Shared pytest fixtures: isolate persistent QSettings from user settings."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings

from xyplane import credentials, crashlog, prefs, recovery


@pytest.fixture(autouse=True)
def isolated_prefs(tmp_path, monkeypatch):
    """Redirect persistent QSettings, crash logs, and recovery backups to per-test tmp_path."""
    ini_path = str(tmp_path / "xyplane_prefs.ini")

    def _app_settings():
        return QSettings(ini_path, QSettings.IniFormat)

    monkeypatch.setattr(prefs, "app_settings", _app_settings)
    monkeypatch.setattr(crashlog, "logs_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(recovery, "recovery_dir", lambda: tmp_path / "recovery")
    monkeypatch.setattr(recovery, "kept_dir", lambda: tmp_path / "kept")
    # Test backups use made-up process ids, which may belong to a real process on this machine.
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: False)
    # A key saved on the developer's machine would change the Assistant's start state in tests.
    monkeypatch.setattr(credentials, "_load", lambda: None)
    return _app_settings
