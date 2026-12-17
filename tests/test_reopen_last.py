"""Tests for reopening the last project at startup."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import zipfile

import pytest
from PySide6.QtWidgets import QApplication

from xyplane import app as app_mod, prefs, xypfile
from xyplane.model import Book, Folder, Project
from xyplane.ui.mainwindow import iter_nodes


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _window(qapp, monkeypatch):
    """Read the last project first, then build the window, the way main() does."""
    last = app_mod.last_recent_path()
    window = app_mod.build_window()
    messages = []
    monkeypatch.setattr(window, "status_message", lambda text, *a, **k: messages.append(text))
    monkeypatch.setattr(
        window, "show_error", lambda *a, **k: pytest.fail("startup must not show a dialog")
    )
    return window, messages, last


def _book_names(window):
    return [n.name for n in iter_nodes(window.project.root) if isinstance(n, Book)]


def _save(path, name):
    xypfile.save(Project(Folder("Project", [Book(name)])), path)
    return path


def test_first_run_keeps_starter(qapp, monkeypatch):
    window, messages, last = _window(qapp, monkeypatch)
    assert last is None
    assert app_mod.reopen_last_project(window, last) is False
    assert _book_names(window) == ["Book 1"]
    assert messages == []


def test_reopens_first_recent_xyp(qapp, tmp_path, monkeypatch):
    path = _save(tmp_path / "last.xyp", "LastBook")
    prefs.add_recent_file(path)
    window, _, last = _window(qapp, monkeypatch)
    assert app_mod.reopen_last_project(window, last) is True
    assert window.project_path == path
    assert _book_names(window) == ["LastBook"]


def test_missing_last_file_does_not_open_an_older_project(qapp, tmp_path, monkeypatch):
    older = _save(tmp_path / "older.xyp", "Older")
    prefs.add_recent_file(older)
    prefs.add_recent_file(tmp_path / "gone.xyp")
    window, messages, last = _window(qapp, monkeypatch)
    # Building the window pruned the missing file from the list.
    assert prefs.recent_files() == [str(older.resolve())]
    assert app_mod.reopen_last_project(window, last) is False
    assert _book_names(window) == ["Book 1"]
    assert messages and "gone.xyp" in messages[-1]


def test_broken_file_reports_in_status_bar(qapp, tmp_path, monkeypatch):
    path = tmp_path / "broken.xyp"
    path.write_text("not a project", encoding="utf-8")
    prefs.add_recent_file(path)
    window, messages, last = _window(qapp, monkeypatch)
    assert app_mod.reopen_last_project(window, last) is False
    assert _book_names(window) == ["Book 1"]
    assert messages and "broken.xyp" in messages[-1]


def test_any_read_failure_reports_in_status_bar(qapp, tmp_path, monkeypatch):
    path = _save(tmp_path / "odd.xyp", "Odd")
    prefs.add_recent_file(path)
    window, messages, last = _window(qapp, monkeypatch)

    def fail(_path):
        raise RuntimeError("File is encrypted")

    monkeypatch.setattr(xypfile, "load_with_report", fail)
    assert app_mod.reopen_last_project(window, last) is False
    assert _book_names(window) == ["Book 1"]
    assert len(messages) == 1 and "odd.xyp" in messages[0] and "encrypted" in messages[0]


def test_corrupt_deflate_stream_reports_in_status_bar(qapp, tmp_path, monkeypatch):
    path = _save(tmp_path / "bad.xyp", "Bad")
    raw = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as zf:
        info = zf.getinfo(xypfile.PROJECT_JSON)
    start = info.header_offset + 30 + len(info.filename) + 4
    for i in range(start, start + 40):
        raw[i] ^= 0xFF
    path.write_bytes(bytes(raw))
    prefs.add_recent_file(path)
    window, messages, last = _window(qapp, monkeypatch)
    assert app_mod.reopen_last_project(window, last) is False
    assert _book_names(window) == ["Book 1"]
    assert len(messages) == 1 and "bad.xyp" in messages[0]


def test_project_is_read_once(qapp, tmp_path, monkeypatch):
    path = _save(tmp_path / "once.xyp", "Once")
    prefs.add_recent_file(path)
    window, _, last = _window(qapp, monkeypatch)
    calls = []
    real = xypfile.load_with_report
    monkeypatch.setattr(xypfile, "load_with_report", lambda p: calls.append(p) or real(p))
    assert app_mod.reopen_last_project(window, last) is True
    assert len(calls) == 1


def test_data_file_is_not_reopened(qapp, tmp_path, monkeypatch):
    path = tmp_path / "data.csv"
    path.write_text("x,y\n1,2\n", encoding="utf-8")
    prefs.add_recent_file(path)
    window, messages, last = _window(qapp, monkeypatch)
    assert app_mod.reopen_last_project(window, last) is False
    assert _book_names(window) == ["Book 1"]
    assert messages == []


# Start-up priority: command line, recovery, last project.

def _startup(qapp, tmp_path, monkeypatch, *, recovered=False):
    last_file = _save(tmp_path / "last.xyp", "LastBook")
    prefs.add_recent_file(last_file)
    window, messages, last = _window(qapp, monkeypatch)
    asked = []

    def check():
        asked.append(True)
        if recovered:
            window._set_project(Project(Folder("Project", [Book("Recovered")])), None)
        return recovered

    monkeypatch.setattr(window, "check_recovery", check)
    return window, last, asked, last_file


def test_command_line_file_wins_over_recovery_and_last_project(qapp, tmp_path, monkeypatch):
    window, last, asked, _ = _startup(qapp, tmp_path, monkeypatch)
    arg = _save(tmp_path / "arg.xyp", "ArgBook")
    assert app_mod.open_startup_project(window, ["XYplane.exe", str(arg)], last) is True
    assert _book_names(window) == ["ArgBook"] and asked == []


def test_failed_command_line_file_does_not_open_the_last_project(qapp, tmp_path, monkeypatch):
    window, last, asked, _ = _startup(qapp, tmp_path, monkeypatch)
    monkeypatch.setattr(window, "show_error", lambda *a, **k: None)
    assert app_mod.open_startup_project(window, ["XYplane.exe", str(tmp_path / "none.xyp")], last) is False
    assert _book_names(window) == ["Book 1"] and asked == []


def test_recovered_project_wins_over_the_last_project(qapp, tmp_path, monkeypatch):
    window, last, asked, _ = _startup(qapp, tmp_path, monkeypatch, recovered=True)
    assert app_mod.open_startup_project(window, ["XYplane.exe"], last) is True
    assert _book_names(window) == ["Recovered"] and asked == [True]


def test_new_project_window_keeps_the_starter_project(qapp, tmp_path, monkeypatch):
    window, last, asked, _ = _startup(qapp, tmp_path, monkeypatch, recovered=True)
    assert app_mod.open_startup_project(window, ["XYplane.exe", "--new"], last) is False
    assert _book_names(window) == ["Book 1"] and asked == [] and window.project_path is None


def test_last_project_opens_when_nothing_is_recovered(qapp, tmp_path, monkeypatch):
    window, last, asked, last_file = _startup(qapp, tmp_path, monkeypatch, recovered=False)
    assert app_mod.open_startup_project(window, ["XYplane.exe"], last) is True
    assert asked == [True] and window.project_path == last_file
    assert _book_names(window) == ["LastBook"]
