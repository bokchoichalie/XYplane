"""Behaviour that differs on macOS. The platform is faked, so these also run on Windows."""

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from xyplane import mcp_stdio
from xyplane.ui.commands import Command, is_delete_key, shortcut_text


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
