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

# Taken at import, before the shared fixture replaces it for every test.
REAL_PID_ALIVE = recovery._pid_alive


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


def test_hook_calls_on_error_with_the_log_path_and_survives_a_failing_callback(monkeypatch):
    monkeypatch.setattr(sys, "excepthook", lambda *args: None)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    calls = []
    crashlog.install_hooks(on_error=lambda path, t, v: calls.append((path, t, v)))
    try:
        raise ValueError("shown-to-user")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    path, exc_type, exc_value = calls[0]
    assert exc_type is ValueError and str(exc_value) == "shown-to-user"
    assert "shown-to-user" in path.read_text(encoding="utf-8")

    def broken(path, t, v):
        raise RuntimeError("callback failed")

    crashlog.install_hooks(on_error=broken)
    try:
        raise ValueError("again")
    except ValueError:
        sys.excepthook(*sys.exc_info())


def test_thread_hook_does_not_call_on_error(monkeypatch):
    monkeypatch.setattr(sys, "excepthook", lambda *args: None)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    calls = []
    crashlog.install_hooks(on_error=lambda *a: calls.append(a))

    def worker():
        raise ZeroDivisionError("in-thread")

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert calls == []


def test_open_and_recover_return_false_on_any_load_error(window, monkeypatch, tmp_path):
    from xyplane import xypfile

    def broken(path):
        raise RuntimeError("corrupt")

    shown = []
    monkeypatch.setattr(xypfile, "load", broken)
    monkeypatch.setattr(xypfile, "load_with_report", broken)
    monkeypatch.setattr(window, "show_error", lambda text, details="": shown.append((text, details)))
    target = tmp_path / "bad.xyp"
    target.write_bytes(b"x")
    assert window.open_project(target) is False
    assert shown[-1] == ("Could not open bad.xyp.", "The file is damaged or not an XYplane project.")
    assert any("corrupt" in p.read_text(encoding="utf-8") for p in crashlog.logs_dir().glob("crash-*.log"))

    entry = type("Entry", (), {"xyp_path": target, "title": "Backup"})()
    assert window.recover_backup(entry) is False
    assert shown[-1][0] == "Could not recover Backup."


def test_open_and_recover_report_failed_structure_conversion(window, monkeypatch, tmp_path):
    from xyplane import xypfile
    from xyplane.ui import mainwindow

    target = tmp_path / "ok.xyp"
    xypfile.save(Project(Folder("P", [])), target)

    def broken(project):
        raise RuntimeError("bad structure")

    shown = []
    errors = []
    monkeypatch.setattr(mainwindow, "keep_items_in_folders", broken)
    monkeypatch.setattr(window, "show_error", lambda text, details="": shown.append((text, details)))
    monkeypatch.setattr(window, "_set_project", lambda *a: pytest.fail("project replaced"))
    assert window.open_project(target) is False
    assert shown[-1] == ("Could not open ok.xyp.", "The file is damaged or not an XYplane project.")
    assert window.open_project(target, on_error=lambda p, t: errors.append(t)) is False
    assert errors == ["bad structure"]
    entry = type("Entry", (), {"xyp_path": target, "title": "Backup"})()
    assert window.recover_backup(entry) is False
    assert shown[-1] == ("Could not recover Backup.", "The backup is damaged.")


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


def test_each_change_writes_a_backup_soon_after(window, monkeypatch):
    written = []
    monkeypatch.setattr(window, "save_recovery_backup", lambda: written.append(1))
    window._backup_soon.timeout.disconnect()
    window._backup_soon.timeout.connect(window.save_recovery_backup)
    window.new_item("book")
    assert not window._backup_soon.isActive()
    window.start_autosave()
    window.new_item("book")
    window.new_item("graph")
    assert window._backup_soon.isActive() and window._backup_soon.isSingleShot()
    window._backup_soon.timeout.emit()
    assert written == [1]
    # A change kept off the undo stack, such as an analysis record, waits the same short time.
    window.mark_modified()
    assert window._backup_soon.isActive()
    window._backup_soon.stop()
    prefs.set_autosave_enabled(False)
    window._refresh_autosave_timer()
    window.new_item("note")
    assert not window._backup_soon.isActive()


def test_one_typed_value_in_a_never_saved_project_comes_back_after_a_crash(qapp, monkeypatch):
    from xyplane.app import build_window

    w = build_window()
    w.start_autosave()
    assert w.project_path is None
    editor = w.current_editor()
    model = editor.view.model()
    from xyplane.ui.sheet import HEADER_ROWS
    assert model.setData(model.index(HEADER_ROWS, 1), "3.5")
    assert w.isWindowModified() and w._backup_soon.isActive()
    w._backup_soon.timeout.emit()
    # A crash leaves the backup: the window goes without the clean close that would delete it.
    w._backup_soon.stop()
    w._autosave_timer.stop()

    monkeypatch.setattr(QMessageBox, "exec", lambda box: setattr(
        box, "_test_clicked", next(b for b in box.buttons() if b.text() == "Recover")) or 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self._test_clicked)
    again = MainWindow()
    assert again.check_recovery()
    book = next(n for n in iter_nodes(again.project.root) if isinstance(n, Book))
    assert book.sheets[0].columns[1].values[0] == 3.5
    again.setWindowModified(False)
    again.close()
    w.setWindowModified(False)
    w.close()


def test_backups_of_ended_sessions_are_kept_by_name_and_time(qapp, monkeypatch, tmp_path):
    p = Project(Folder("Project", [Book("Alpha")]))
    named = recovery.save_backup("session-100-aaaa", p, tmp_path / "Tensile tests.xyp")
    untitled = recovery.save_backup("session-200-bbbb", p, None)
    stamp = 1_797_235_200  # local time read back below, so the zone does not matter
    os.utime(named, (stamp, stamp))
    os.utime(untitled, (stamp + 61, stamp + 61))
    when = lambda t: time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(t))

    monkeypatch.setattr(QMessageBox, "exec", lambda box: setattr(
        box, "_test_clicked", next(b for b in box.buttons() if b.text() == "Discard")) or 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self._test_clicked)
    w = MainWindow()
    assert not w.check_recovery()
    assert recovery.pending_backups(exclude_session_id=w._session_id) == []
    kept = sorted(f.name for f in recovery.kept_dir().iterdir())
    assert kept == sorted([f"Tensile tests {when(stamp)}.xyp", f"{when(stamp + 61)}.xyp"])
    from xyplane import xypfile
    again = xypfile.load(recovery.kept_dir() / kept[0])
    assert any(isinstance(n, Book) and n.name == "Alpha" for n in iter_nodes(again.root))

    # Asking again later adds no second copy.
    recovery.save_backup("session-200-bbbb", p, None)
    os.utime(recovery.recovery_dir() / "session-200-bbbb.xyp", (stamp + 61, stamp + 61))
    w.check_recovery()
    assert len(list(recovery.kept_dir().iterdir())) == 2
    w.close()


def test_a_running_window_keeps_its_backup_out_of_recovery(monkeypatch):
    import subprocess
    monkeypatch.setattr(recovery, "_pid_alive", REAL_PID_ALIVE)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        p = Project(Folder("Project", [Book("Alpha")]))
        recovery.save_backup(f"session-{child.pid}-cccc", p, None)
        assert REAL_PID_ALIVE(child.pid)
        assert recovery.pending_backups() == []
    finally:
        child.kill()
        child.wait()
    assert not REAL_PID_ALIVE(child.pid)
    assert [e.session_id for e in recovery.pending_backups()] == [f"session-{child.pid}-cccc"]


def test_open_recovered_folder_command(window, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    window.commands.action("file.recovered").trigger()
    assert opened == [QUrl.fromLocalFile(str(recovery.kept_dir()))] and recovery.kept_dir().is_dir()


def test_native_crash_log_is_removed_after_a_normal_run():
    path = crashlog.enable_native_log()
    assert path.is_file() and path.name.startswith("crash-native-")
    crashlog.close_native_log()
    assert not path.exists()


def test_native_crash_log_keeps_what_was_written():
    import faulthandler
    path = crashlog.enable_native_log()
    faulthandler.dump_traceback(crashlog._native["handle"])
    crashlog.close_native_log()
    assert "test_native_crash_log_keeps_what_was_written" in path.read_text(encoding="utf-8")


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
