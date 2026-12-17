import json
import os

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from xyplane import filelock, recovery
from xyplane.ui.mainwindow import MainWindow


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = MainWindow()
    w.show()
    yield w
    w.setWindowModified(False)
    w.close()


def write_lock(project, pid, session_id):
    filelock.lock_path(project).write_text(json.dumps({"pid": pid, "session_id": session_id}), encoding="utf-8")


def test_acquire_writes_lock_next_to_project(tmp_path):
    project = tmp_path / "a.xyp"
    assert filelock.acquire(project, "session-1-aa") is None
    assert (tmp_path / "a.xyp.lock").is_file()
    data = json.loads((tmp_path / "a.xyp.lock").read_text(encoding="utf-8"))
    assert data == {"pid": os.getpid(), "session_id": "session-1-aa"}


def test_dead_pid_lock_is_taken_over(tmp_path, monkeypatch):
    project = tmp_path / "a.xyp"
    write_lock(project, 4242, "session-4242-bb")
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: False)
    assert filelock.acquire(project, "session-1-aa") is None
    assert json.loads(filelock.lock_path(project).read_text(encoding="utf-8"))["session_id"] == "session-1-aa"


def test_live_other_pid_is_returned_and_lock_kept(tmp_path, monkeypatch):
    project = tmp_path / "a.xyp"
    write_lock(project, 4242, "session-4242-bb")
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: True)
    holder = filelock.acquire(project, "session-1-aa")
    assert holder == {"pid": 4242, "session_id": "session-4242-bb"}
    assert json.loads(filelock.lock_path(project).read_text(encoding="utf-8"))["session_id"] == "session-4242-bb"


def test_own_session_reacquires(tmp_path, monkeypatch):
    project = tmp_path / "a.xyp"
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: True)
    assert filelock.acquire(project, "session-1-aa") is None
    assert filelock.acquire(project, "session-1-aa") is None


def test_release_removes_only_own_lock(tmp_path):
    project = tmp_path / "a.xyp"
    write_lock(project, 4242, "session-4242-bb")
    filelock.release(project, "session-1-aa")
    assert filelock.lock_path(project).is_file()
    filelock.release(project, "session-4242-bb")
    assert not filelock.lock_path(project).exists()
    filelock.release(project, "session-4242-bb")


def test_broken_lock_file_has_no_owner(tmp_path, monkeypatch):
    project = tmp_path / "a.xyp"
    filelock.lock_path(project).write_text("not json", encoding="utf-8")
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: True)
    assert filelock.acquire(project, "session-1-aa") is None
    assert json.loads(filelock.lock_path(project).read_text(encoding="utf-8"))["session_id"] == "session-1-aa"


def test_unwritable_lock_is_ignored(tmp_path):
    assert filelock.acquire(tmp_path / "missing" / "a.xyp", "session-1-aa") is None


def test_save_asks_when_file_changed_outside(window, tmp_path, monkeypatch):
    path = tmp_path / "work.xyp"
    window.new_item("book")
    assert window.save_project(path)
    path.write_bytes(path.read_bytes() + b"x")

    asked = []

    def fake_exec(box):
        asked.append(box.text())
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: None)
    before = path.read_bytes()
    window.new_item("note")
    assert not window.save_project()
    assert asked == ["work.xyp was changed on disk after you opened it."]
    assert path.read_bytes() == before


def test_save_overwrites_when_user_chooses_overwrite(window, tmp_path, monkeypatch):
    path = tmp_path / "work.xyp"
    window.new_item("book")
    assert window.save_project(path)
    path.write_bytes(path.read_bytes() + b"x")

    def fake_exec(box):
        box.chosen = next(b for b in box.buttons() if b.text() == "Overwrite")
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: box.chosen)
    assert window.save_project()
    assert (tmp_path / "work.xyp.bak").is_file()


def test_save_does_not_ask_when_file_is_gone(window, tmp_path, monkeypatch):
    path = tmp_path / "work.xyp"
    window.new_item("book")
    assert window.save_project(path)
    path.unlink()
    monkeypatch.setattr(QMessageBox, "exec", lambda box: pytest.fail("asked"))
    assert window.save_project()


def _answer(monkeypatch, label, asked):
    def fake_exec(box):
        asked.append((box.text(), box.informativeText()))
        box.chosen = next((b for b in box.buttons() if b.text() == label), None)
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: box.chosen)


def test_save_as_asks_when_other_window_has_the_file(window, tmp_path, monkeypatch):
    target = tmp_path / "other.xyp"
    write_lock(target, 4242, "session-4242-bb")
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: True)
    window.new_item("book")
    asked = []
    _answer(monkeypatch, "Cancel", asked)
    assert not window.save_project(target)
    assert asked == [("other.xyp is open in another XYplane window.",
                      "Saving here can overwrite changes saved there.")]
    assert not target.exists()

    _answer(monkeypatch, "Save Anyway", asked)
    assert window.save_project(target)
    assert target.is_file()


def test_save_as_does_not_ask_when_lock_is_stale(window, tmp_path, monkeypatch):
    target = tmp_path / "other.xyp"
    write_lock(target, 4242, "session-4242-bb")
    monkeypatch.setattr(recovery, "_pid_alive", lambda pid: False)
    monkeypatch.setattr(QMessageBox, "exec", lambda box: pytest.fail("asked"))
    window.new_item("book")
    assert window.save_project(target)


def test_closing_window_removes_lock_file(qapp, tmp_path):
    path = tmp_path / "work.xyp"
    w = MainWindow()
    w.show()
    w.new_item("book")
    assert w.save_project(path)
    assert filelock.lock_path(path).is_file()
    w.setWindowModified(False)
    w.close()
    assert not filelock.lock_path(path).exists()
