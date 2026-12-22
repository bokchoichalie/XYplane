"""Shared pytest fixtures: isolate persistent QSettings from user settings."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The offscreen platform finds no fonts on Windows without this. Text then measures 12 px high, and layout tests
# pass only when a module that sets it happens to be imported before the QApplication is made.
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog

import livewidgets
from xyplane import credentials, crashlog, prefs, recovery


@pytest.fixture(autouse=True)
def close_leftover_dialogs():
    """A dialog a test leaves open stays on top of later windows and takes the events that QTest.mouseMove
    routes by cursor position, so hover tests fail only when run after it."""
    yield
    app = QApplication.instance()
    if app is None:
        return
    for widget in livewidgets.top_level_widgets():
        if isinstance(widget, QDialog) and widget.isVisible():
            widget.close()
    app.processEvents()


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
