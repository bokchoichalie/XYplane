"""Tests for crash logging and autosave/crash recovery."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox

from xyplane import __version__, crashlog, prefs, recovery
from xyplane.model import Book, Folder, Project
from xyplane.ui.mainwindow import MainWindow, iter_nodes


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = MainWindow()
    yield w
    w.setWindowModified(False)
    w.close()


def test_write_crash_log_content_and_pruning():
    # Create 22 crash logs; only MAX_LOG_FILES (20) newest should remain.
    for i in range(22):
        try:
            raise RuntimeError(f"boom-{i}")
        except RuntimeError:
            p = crashlog.write_crash_log(*sys.exc_info(), context=f"ctx-{i}")
        # Ensure strictly increasing mtimes so pruning order is deterministic.
        mtime = 1_700_000_000 + i
        os.utime(p, (mtime, mtime))

    logs = sorted(crashlog.logs_dir().glob("crash-*.log"), key=lambda p: p.stat().st_mtime)
    assert len(logs) == crashlog.MAX_LOG_FILES == 20
    oldest_text = logs[0].read_text(encoding="utf-8")
    newest_text = logs[-1].read_text(encoding="utf-8")
    assert "boom-2" in oldest_text
    assert "boom-21" in newest_text
    assert f"XYplane: {__version__}" in newest_text
    assert "Context: ctx-21" in newest_text
    assert "RuntimeError: boom-21" in newest_text


def test_install_hooks_records_sys_and_thread_exceptions(monkeypatch):
    seen_sys = []
    seen_thread = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: seen_sys.append(args))
    monkeypatch.setattr(threading, "excepthook", lambda args: seen_thread.append(args))

    crashlog.install_hooks()

    try:
        raise ValueError("unhandled-main")
    except ValueError:
        exc = sys.exc_info()
        sys.excepthook(*exc)

    assert len(seen_sys) == 1
    assert any("unhandled-main" in p.read_text(encoding="utf-8") for p in crashlog.logs_dir().glob("crash-*.log"))

    t_done = []

    def worker():
        raise ZeroDivisionError("unhandled-thread")

    def wrapped_thread_hook(args):
        t_done.append(args.exc_type.__name__)

    # Trigger installed threading hook directly via an ExceptHookArgs-like run in a real thread
    t = threading.Thread(target=worker, name="TestWorker")
    t.start()
    t.join()

    logs = list(crashlog.logs_dir().glob("crash-*.log"))
    assert len(logs) == 2
    assert any("thread:TestWorker" in p.read_text(encoding="utf-8") for p in logs)


def test_open_logs_folder_creates_dir_and_opens_url(window, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)

    expected_dir = crashlog.logs_dir()
    assert not expected_dir.exists()
    window.commands.action("help.logs").trigger()

    assert expected_dir.is_dir()
    assert len(opened) == 1
    assert opened[0] == QUrl.fromLocalFile(str(expected_dir))


def test_recovery_backup_roundtrip_ordering_and_cleanup(tmp_path):
    p1 = Project(Folder("Project", [Book("Alpha")]))
    p2 = Project(Folder("Project", [Book("Beta")]))
    source_path = tmp_path / "beta.xyp"

    xyp1 = recovery.save_backup("session-100-aaaa", p1, None)
    xyp2 = recovery.save_backup("session-200-bbbb", p2, source_path)
    os.utime(xyp1, (1_700_000_010, 1_700_000_010))
    os.utime(xyp2, (1_700_000_020, 1_700_000_020))

    all_entries = recovery.pending_backups()
    assert [e.session_id for e in all_entries] == ["session-200-bbbb", "session-100-aaaa"]
    assert all_entries[0].title == "beta.xyp"
    assert all_entries[0].source_path == str(source_path)
    assert all_entries[1].title == "Untitled"
    assert all_entries[1].source_path is None

    filtered = recovery.pending_backups(exclude_session_id="session-200-bbbb")
    assert [e.session_id for e in filtered] == ["session-100-aaaa"]

    recovery.discard_backup(all_entries[0])
    assert not xyp2.exists() and not all_entries[0].meta_path.exists()

    recovery.clear_backup("session-100-aaaa")
    assert recovery.pending_backups() == []


def test_mainwindow_autosave_cleared_on_save_new_and_clean_close(window, tmp_path):
    assert window.save_recovery_backup() is None

    window.new_item("book")
    assert window.isWindowModified()
    backup_path = window.save_recovery_backup()
    assert backup_path is not None and backup_path.is_file()
    assert len(recovery.pending_backups()) == 1

    # Saving clears the recovery backup
    dest = tmp_path / "saved.xyp"
    assert window.save_project(dest)
    assert recovery.pending_backups() == []

    # Dirty again -> backup written -> opening a project (discard) clears it
    window.new_item("graph")
    assert window.save_recovery_backup() is not None
    window.mark_modified(False)
    assert window.open_project(dest)
    assert recovery.pending_backups() == []

    # Dirty again -> backup written -> clean close clears it
    window.new_item("note")
    assert window.save_recovery_backup() is not None
    window.mark_modified(False)
    window.close()
    assert recovery.pending_backups() == []


def test_mainwindow_autosave_timer_follows_settings(window, monkeypatch):
    window.start_autosave()
    assert window._autosave_timer.isActive()
    assert window._autosave_timer.interval() == 5 * 60_000

    prefs.set_autosave_interval_min(2)
    window._refresh_autosave_timer()
    assert window._autosave_timer.interval() == 2 * 60_000

    prefs.set_autosave_enabled(False)
    window._refresh_autosave_timer()
    assert not window._autosave_timer.isActive()


def test_recover_backup_and_check_recovery_choices(qapp, monkeypatch):
    crashed_project = Project(Folder("Project", [Book("RecoveredBook")]))
    recovery.save_backup("session-999-crashed", crashed_project, Path("D:/fake/original.xyp"))

    # 1. Later leaves backups untouched
    def _click_label(label):
        def _exec(box):
            box._test_clicked = next(b for b in box.buttons() if b.text() == label)
            return 0
        return _exec

    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self._test_clicked)

    w1 = MainWindow()
    monkeypatch.setattr(QMessageBox, "exec", _click_label("Later"))
    assert not w1.check_recovery()
    assert len(recovery.pending_backups(exclude_session_id=w1._session_id)) == 1
    w1.close()

    # 2. Recover loads project as unsaved (project_path is None, modified True) and deletes backup
    w2 = MainWindow()
    monkeypatch.setattr(QMessageBox, "exec", _click_label("Recover"))
    assert w2.check_recovery()
    assert w2.project_path is None
    assert w2.isWindowModified()
    assert any(isinstance(n, Book) and n.name == "RecoveredBook" for n in iter_nodes(w2.project.root))
    assert recovery.pending_backups(exclude_session_id=w2._session_id) == []
    w2.setWindowModified(False)
    w2.close()

    # 3. Discard removes all pending backups without opening
    recovery.save_backup("session-888-old1", crashed_project, None)
    recovery.save_backup("session-888-old2", crashed_project, None)
    w3 = MainWindow()
    monkeypatch.setattr(QMessageBox, "exec", _click_label("Discard"))
    assert not w3.check_recovery()
    assert recovery.pending_backups(exclude_session_id=w3._session_id) == []
    assert not w3.isWindowModified()
    w3.close()
