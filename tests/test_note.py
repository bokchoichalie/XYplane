"""Tests for the Note tab editor, properties panel, undo/redo, and .xyp round-trip."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from xyplane import xypfile
from xyplane.app import build_window
from xyplane.model import Book, Column, Folder, Note, Project, Sheet
from xyplane.ui import note as note_mod
from xyplane.ui.mainwindow import MainWindow, iter_nodes


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_build_window_registers_note_editor_and_new_note_opens(qapp):
    w = build_window()
    try:
        n = Note("Lab Notes", "Initial entry")
        w.push_add_nodes([n], "Add Note")
        ed = w.open_item(n)
        assert isinstance(ed, note_mod.NoteEditor)
        assert ed.editor_kind == "note"
        assert ed.edit.toPlainText() == "Initial entry"
        assert ed.properties_widget() is ed.properties
    finally:
        w.setWindowModified(False)
        w.close()


def test_note_editing_timestamp_stats_and_undo_redo(qapp):
    n = Note("Experiment 1")
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", [Column("A", role="X"), Column("B")])]), n])))
    note_mod.install(w)
    try:
        ed = w.open_item(n)
        ed.edit.setPlainText("Line one\nLine two here")
        assert n.text == "Line one\nLine two here"
        assert w.isWindowModified()
        assert ed.properties.lines_label.text() == "2"
        assert ed.properties.words_label.text() == "5"
        assert ed.properties.chars_label.text() == str(len("Line one\nLine two here"))

        ed.insert_timestamp()
        after_stamp = n.text
        assert "Line one\nLine two here" in after_stamp
        assert len(after_stamp) > len("Line one\nLine two here")

        # Timestamp insertion is a separate undo step (merge_key=None)
        w.undo_stack.undo()
        assert n.text == "Line one\nLine two here"
        assert ed.edit.toPlainText() == "Line one\nLine two here"

        w.undo_stack.undo()
        assert n.text == ""
        assert ed.edit.toPlainText() == ""

        w.undo_stack.redo()
        assert n.text == "Line one\nLine two here"
    finally:
        w.setWindowModified(False)
        w.close()


def test_note_formatting_controls_stay_in_sync(qapp):
    n = Note("Format Test", "Hello world")
    w = MainWindow(Project(Folder("Project", [n])))
    note_mod.install(w)
    try:
        ed = w.open_item(n)
        assert not ed.mono_btn.isChecked()
        assert ed.wrap_btn.isChecked()
        assert ed.edit.lineWrapMode() == QPlainTextEdit.WidgetWidth

        ed.mono_btn.setChecked(True)
        assert ed.properties.font_combo.currentData() is True
        assert ed.edit.font().pointSize() == note_mod.DEFAULT_FONT_SIZE

        ed.properties.size_spin.setValue(16)
        assert ed.edit.font().pointSize() == 16

        ed.properties.wrap_box.setChecked(False)
        assert not ed.wrap_btn.isChecked()
        assert ed.edit.lineWrapMode() == QPlainTextEdit.NoWrap

        ed.copy_all()
        assert QApplication.clipboard().text() == "Hello world"
    finally:
        w.setWindowModified(False)
        w.close()


def test_note_persists_across_xyp_save_and_reload(qapp, tmp_path):
    n = Note("Saved Note", "Sample 1: 42.5 MPa\nSample 2: 44.1 MPa")
    w = build_window(Project(Folder("Project", [n])))
    try:
        ed = w.open_item(n)
        ed.edit.setPlainText("Updated summary\nB10 = 310 h")
        out_path = tmp_path / "notes.xyp"
        assert w.save_project(out_path)
    finally:
        w.setWindowModified(False)
        w.close()

    reloaded = xypfile.load(out_path)
    rn = next(node for node in iter_nodes(reloaded.root) if isinstance(node, Note))
    assert rn.name == "Saved Note"
    assert rn.text == "Updated summary\nB10 = 310 h"
