"""Tests for xyplane.prefs, SettingsDialog, Open Recent, last_dir, and window state persistence."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from xyplane import app as app_mod, prefs, xypfile
from xyplane.model import Project
from xyplane.ui import assistant, board, graph, sheet
from xyplane.ui.mainwindow import MainWindow
from xyplane.ui.settings_dialog import SettingsDialog


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def full_window(qapp, tmp_path, monkeypatch):
    assistant_ini = str(tmp_path / "assistant.ini")
    monkeypatch.setattr(assistant, "QSettings", lambda *_: QSettings(assistant_ini, QSettings.IniFormat))
    w = MainWindow()
    for module in (graph, sheet):
        module.install(w)
    graph.install_kind_buttons(w)
    for module in (board, assistant):
        module.install(w)
    yield w
    w.setWindowModified(False)
    w.close()


def test_prefs_defaults_roundtrip_and_clamping(tmp_path):
    assert prefs.default_font() == "Arial"
    assert prefs.default_export_format() == "png"
    assert prefs.default_export_dpi() == 300
    assert prefs.autosave_enabled() is True
    assert prefs.autosave_interval_min() == 5
    assert prefs.last_dir() == ""

    prefs.set_default_font("Calibri")
    assert prefs.default_font() == "Calibri"

    prefs.set_default_export_format("svg")
    assert prefs.default_export_format() == "svg"
    prefs.set_default_export_format("invalid_fmt")
    assert prefs.default_export_format() == "png"

    prefs.set_default_export_dpi(600)
    assert prefs.default_export_dpi() == 600
    prefs.set_default_export_dpi(0)
    assert prefs.default_export_dpi() == 1
    prefs.set_default_export_dpi(9999)
    assert prefs.default_export_dpi() == 2400

    prefs.set_autosave_enabled(False)
    assert prefs.autosave_enabled() is False
    prefs.set_autosave_enabled(True)
    assert prefs.autosave_enabled() is True

    prefs.set_autosave_interval_min(15)
    assert prefs.autosave_interval_min() == 15
    prefs.set_autosave_interval_min(0)
    assert prefs.autosave_interval_min() == 1
    prefs.set_autosave_interval_min(500)
    assert prefs.autosave_interval_min() == 120

    folder = tmp_path / "projects"
    folder.mkdir()
    prefs.set_last_dir(str(folder))
    assert prefs.last_dir() == str(folder)


def test_recent_files_dedup_order_cap_prune_and_clear(tmp_path):
    files = []
    for i in range(12):
        p = tmp_path / f"proj_{i:02d}.xyp"
        xypfile.save(Project(), p)
        files.append(p)
        prefs.add_recent_file(p)

    recent = prefs.recent_files()
    assert len(recent) == prefs.MAX_RECENT_FILES == 10
    assert Path(recent[0]) == files[11].resolve()
    assert Path(recent[-1]) == files[2].resolve()

    # Adding an existing file moves it to the front without duplicating it.
    prefs.add_recent_file(files[5])
    recent = prefs.recent_files()
    assert len(recent) == 10
    assert Path(recent[0]) == files[5].resolve()
    assert recent.count(str(files[5].resolve())) == 1

    # Deleting a file causes prune_recent_files to drop it.
    files[5].unlink()
    pruned = prefs.prune_recent_files()
    assert str(files[5].resolve()) not in pruned
    assert len(pruned) == 9

    prefs.clear_recent_files()
    assert prefs.recent_files() == []


def test_open_recent_menu_and_start_dir(full_window, tmp_path):
    w = full_window
    recent_menu = w._recent_menu
    assert recent_menu is not None
    actions = recent_menu.actions()
    assert len(actions) == 1 and actions[0].text() == "(No recent projects)" and not actions[0].isEnabled()

    sub = tmp_path / "lab"
    sub.mkdir()
    p1 = sub / "alpha.xyp"
    p2 = sub / "beta.xyp"
    assert w.save_project(p1)
    assert w.save_project(p2)

    w._rebuild_recent_menu()
    actions = recent_menu.actions()
    labels = [a.text() for a in actions]
    assert labels[:2] == ["1. beta.xyp", "2. alpha.xyp"]
    assert "Clear Recent" in labels

    # Untitled new project uses last_dir
    w._set_project(Project(), None)
    assert Path(w._start_dir()) == sub

    # Triggering entry 2 opens alpha.xyp
    actions[1].trigger()
    assert w.project_path == p1

    # Deleting beta.xyp and reopening menu prunes it cleanly
    p2.unlink()
    w._rebuild_recent_menu()
    labels_after = [a.text() for a in recent_menu.actions()]
    assert labels_after[0] == "1. alpha.xyp"
    assert all("beta.xyp" not in lbl for lbl in labels_after)

    # Clear Recent empties menu
    clear_action = next(a for a in recent_menu.actions() if a.text() == "Clear Recent")
    clear_action.trigger()
    actions = recent_menu.actions()
    assert len(actions) == 1 and actions[0].text() == "(No recent projects)"


def test_window_state_save_and_restore(qapp):
    w1 = MainWindow()
    w1.resize(1160, 700)
    w1.move(40, 50)
    w1._normal_panel_widths = (260, 310)
    w1._split.setSizes([260, 590, 310])
    w1.save_window_state()
    expected_geo = w1.saveGeometry()
    w1.close()

    stored = prefs.app_settings().value("window/geometry")
    assert bytes(stored) == bytes(expected_geo)

    w2 = MainWindow()
    assert w2.height() == 800
    w2.restore_window_state()
    assert w2.height() == 700
    assert w2._normal_panel_widths == (260, 310)
    w2.show()
    w2.resize(1280, 700)
    qapp.processEvents()
    assert not w2._compact_panels
    assert w2._split.sizes()[0] == 260
    assert w2._split.sizes()[2] == 310
    w2.close()


def test_maximized_state_restored(qapp):
    w1 = MainWindow()
    w1.setWindowState(w1.windowState() | Qt.WindowMaximized)
    w1.save_window_state()
    w1.close()

    w2 = MainWindow()
    w2.restore_window_state()
    assert bool(w2.windowState() & Qt.WindowMaximized)
    w2.close()


def test_settings_dialog_saves_general_autosave_and_applies_to_new_items(full_window):
    w = full_window
    cmd = w.commands.get("file.settings")
    assert cmd.is_enabled()

    dialog = SettingsDialog(w)
    assert [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())] == [
        "General", "Numbers", "Export", "Autosave", "Assistant"]
    dialog.font_combo.setCurrentFont(QFont("Times New Roman"))
    idx = dialog.export_format.findData("pdf")
    dialog.export_format.setCurrentIndex(idx)
    dialog.export_dpi.setValue(600)
    dialog.autosave_enabled.setChecked(False)
    dialog.autosave_interval.setValue(12)

    # Accepting without editing Assistant tab must succeed without requiring an API key.
    dialog.accept()
    assert dialog.result() == SettingsDialog.Accepted
    dialog.deleteLater()

    assert prefs.default_font() == dialog.font_combo.currentFont().family()
    assert prefs.default_export_format() == "pdf"
    assert prefs.default_export_dpi() == 600
    assert prefs.autosave_enabled() is False
    assert prefs.autosave_interval_min() == 12

    g = w.new_item("graph")
    ed = w.open_item(g)
    assert g.settings["text"]["family"] == prefs.default_font()
    assert ed.export_format == "pdf"
    assert ed.export_dpi == 600

    b = w.new_item("board")
    ex = board.export_settings(b.settings)
    assert ex["format"] == "pdf"
    assert ex["dpi"] == 600


def test_settings_dialog_assistant_tab_validation_and_key_clearing(full_window):
    w = full_window
    dialog = SettingsDialog(w)
    chat = dialog.chat
    assert chat is not None

    # Mark Assistant dirty with missing key -> should stay open and focus Assistant tab
    dialog.provider.setCurrentText("Google")
    dialog.model.setText("gemini-2.5-flash")
    dialog.key.setText("")
    dialog._mark_assistant_dirty()
    dialog.accept()
    assert dialog.result() != SettingsDialog.Accepted
    assert dialog.tabs.currentWidget() is dialog._assistant_tab
    assert "Enter a model" in dialog.assistant_hint.text()

    # Supply valid key -> saves and clears line edit on close
    dialog.key.setText("sk-test-secret")
    dialog.accept()
    assert dialog.result() == SettingsDialog.Accepted
    assert chat.provider == "Google"
    assert chat.profile("Google")[0] == "gemini-2.5-flash"
    assert chat.keys[("Google", chat.profile("Google")[1])] == "sk-test-secret"
    assert dialog.key.text() == ""
    dialog.deleteLater()
