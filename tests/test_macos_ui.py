"""Behaviour that differs on macOS. The platform is faked, so these also run on Windows."""

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from xyplane import mcp_stdio
from xyplane.ui import kit
from xyplane.ui.commands import Command, is_delete_key, shortcut_text
from xyplane.ui.properties import ElidedLabel


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("platform, key, deletes", [
    ("win32", Qt.Key_Delete, True), ("win32", Qt.Key_Backspace, False),
    ("darwin", Qt.Key_Delete, True), ("darwin", Qt.Key_Backspace, True), ("darwin", Qt.Key_A, False)])
def test_delete_key(monkeypatch, platform, key, deletes):
    monkeypatch.setattr(sys, "platform", platform)
    assert is_delete_key(QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier)) is deletes


def test_shortcuts_are_written_the_way_the_system_does(qapp):
    keys = "⌘K" if sys.platform == "darwin" else "Ctrl+K"
    assert shortcut_text("Ctrl+K") == keys
    assert Command("x", "Search", shortcut="Ctrl+K").tip_lines()[0] == f"Search   {keys}"


@pytest.mark.parametrize("platform, name", [("win32", "XYplane.exe"), ("darwin", "XYplane")])
def test_app_command_names_the_window_program_beside_the_console_one(monkeypatch, tmp_path, platform, name):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "xyplane-cli"))
    assert mcp_stdio.app_command(Path("a.xyp")) == [str(tmp_path / name), "a.xyp"]


class FractionalMetrics:
    """Glyph widths as on macOS: 55.4 px wide, so the rounded advance is 55."""

    def horizontalAdvance(self, text):
        return 55

    def elidedText(self, text, mode, width):
        return text if width >= 55.4 else "Overvi…"


def test_a_text_in_a_widget_of_its_own_width_keeps_its_end():
    assert kit.fit_text(FractionalMetrics(), "Overview", 55) == "Overview"
    assert kit.fit_text(FractionalMetrics(), "Overview", 54) == "Overvi…"


def test_the_menu_bars_have_a_parent_before_they_leave_the_system_menu():
    source = (Path(__file__).resolve().parents[1] / "xyplane" / "ui" / "mainwindow.py").read_text(encoding="utf-8")
    assert "QMenuBar()" not in source


def test_an_elided_label_paints(qapp, monkeypatch):
    # An error in a paint event does not reach the caller; it only goes to the hook.
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
    label = ElidedLabel("Line width")
    label.resize(label.sizeHint())
    label.grab()
    assert errors == []
