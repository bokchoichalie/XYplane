"""Tests for interactive DOE & Reliability walkthrough guides, screenshots, Help menu, and web docs."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.ui.guides import GUIDES, GuidesDialog, guides_dir
from xyplane.ui.mainwindow import MainWindow

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_all_guide_screenshots_exist_and_load(qapp):
    folder = guides_dir()
    assert folder.is_dir()
    for topic, spec in GUIDES.items():
        assert len(spec["steps"]) == 4, topic
        for step in spec["steps"]:
            path = folder / step["file"]
            assert path.is_file(), f"Missing guide screenshot {path}"
            pix = QPixmap(str(path))
            assert not pix.isNull(), f"Unreadable pixmap {path}"
            assert pix.width() >= 800 and pix.height() >= 500


def test_guides_dialog_topic_steps_and_autoplay(qapp):
    dlg = GuidesDialog(autoplay=True)
    try:
        assert dlg.topic == "doe"
        assert dlg.step_index == 0
        assert dlg.is_playing and dlg._timer.isActive()
        assert dlg.play_button.text() == "Pause"
        assert not dlg._pixmap.isNull()

        dlg.next_step()
        assert dlg.step_index == 1
        assert "2." in dlg.counter_label.text() or "Step 2 of 4" == dlg.counter_label.text()

        dlg.prev_step()
        dlg.prev_step()
        assert dlg.step_index == 3

        dlg.set_topic("reliability")
        assert dlg.topic == "reliability"
        assert dlg.step_index == 0
        assert "Reliability" in dlg.menu_label.text() or "Book" in dlg.menu_label.text()

        dlg.set_step(2)
        assert dlg.step_index == 2
        assert dlg.counter_label.text() == "Step 3 of 4"

        dlg.set_playing(False)
        assert not dlg.is_playing and not dlg._timer.isActive()
        assert dlg.play_button.text() == "Play"
    finally:
        dlg.close()


def test_help_guides_command_menu_web_and_spec(qapp):
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", [Column("A", role="X"), Column("B")])])])))
    try:
        action = w.commands.action("help.guides")
        assert action is not None
        assert "Guides" in action.text()
        help_menu = w.menu("Help")
        assert action in help_menu.actions()
    finally:
        w.setWindowModified(False)
        w.close()

    html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    for spec in GUIDES.values():
        for step in spec["steps"]:
            assert f"img/guides/{step['file']}" in html

    spec_text = (ROOT / "packaging" / "xyplane.spec").read_text(encoding="utf-8")
    assert '"docs"' in spec_text and '"guides"' in spec_text
