"""run_with_progress: the worker thread, errors, Cancel, input blocking and the quiet fast path."""

import threading

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt, QThread, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QProgressDialog, QPushButton, QWidget

from xyplane.ui import background
from xyplane.ui.background import Cancelled, run_with_progress


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def parent(app):
    widget = QWidget()
    widget.show()
    yield widget
    widget.close()
    widget.deleteLater()
    app.processEvents()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture(autouse=True)
def quick_dialog(monkeypatch):
    monkeypatch.setattr(background, "SHOW_AFTER_MS", 50)


def test_returns_result_from_worker_thread(parent):
    main = QThread.currentThread()
    seen = []

    def job(a, b):
        seen.append(QThread.currentThread())
        return a + b

    assert run_with_progress(parent, "Working", job, 2, 3) == 5
    assert seen and seen[0] is not main


def test_exception_is_raised_in_caller(parent):
    def boom():
        raise KeyError("bad")

    with pytest.raises(KeyError, match="bad"):
        run_with_progress(parent, "Working", boom)


def test_fast_job_makes_no_dialog(parent, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("dialog created")

    monkeypatch.setattr(background, "SHOW_AFTER_MS", 5000)
    monkeypatch.setattr(background, "QProgressDialog", forbidden)
    assert run_with_progress(parent, "Working", lambda: 7) == 7
    assert QApplication.overrideCursor() is None


def test_cancel_raises_and_drops_result(parent):
    release = threading.Event()
    finished = threading.Event()

    def slow():
        release.wait(5)
        finished.set()
        return 1

    def press_cancel():
        dialogs = parent.findChildren(QProgressDialog)
        assert len(dialogs) == 1
        assert dialogs[0].labelText() == "Working"
        dialogs[0].canceled.emit()

    QTimer.singleShot(400, press_cancel)
    with pytest.raises(Cancelled):
        run_with_progress(parent, "Working", slow)
    assert QApplication.overrideCursor() is None
    release.set()
    assert finished.wait(5)
    # The next call works normally.
    assert run_with_progress(parent, "Working", lambda: 2) == 2


def test_dialog_is_application_modal(parent):
    release = threading.Event()
    seen = []

    def look():
        dialogs = parent.findChildren(QProgressDialog)
        seen.extend(d.windowModality() for d in dialogs)
        release.set()

    QTimer.singleShot(400, look)
    run_with_progress(parent, "Working", lambda: release.wait(5))
    assert seen == [Qt.ApplicationModal]


def test_no_command_runs_while_waiting(parent, monkeypatch):
    # Before the dialog shows, queued mouse clicks must wait until the call returns.
    monkeypatch.setattr(background, "SHOW_AFTER_MS", 3000)
    button = QPushButton("Run", parent)
    button.setGeometry(0, 0, 80, 30)
    button.show()
    clicks = []
    button.clicked.connect(lambda: clicks.append(1))
    release = threading.Event()

    def click():
        point = QPointF(10, 10)
        for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
            QApplication.postEvent(button, QMouseEvent(kind, point, point, Qt.LeftButton, buttons, Qt.NoModifier))
        QTimer.singleShot(150, release.set)

    QTimer.singleShot(50, click)
    assert run_with_progress(parent, "Working", lambda: (release.wait(5), "done")[1]) == "done"
    assert clicks == []
    assert QApplication.overrideCursor() is None


def test_window_close_is_ignored_while_waiting(parent, monkeypatch):
    monkeypatch.setattr(background, "SHOW_AFTER_MS", 3000)
    release = threading.Event()
    closed = []

    def close_window():
        closed.append(parent.close())
        QTimer.singleShot(100, release.set)

    QTimer.singleShot(50, close_window)
    run_with_progress(parent, "Working", lambda: release.wait(5))
    assert closed == [False]
    assert parent.isVisible()


def test_progress_dialog_close_still_cancels(parent):
    release = threading.Event()

    def close_dialog():
        parent.findChildren(QProgressDialog)[0].close()

    QTimer.singleShot(400, close_dialog)
    with pytest.raises(Cancelled):
        run_with_progress(parent, "Working", lambda: release.wait(5))
    release.set()


def test_notifier_is_released_on_gui_thread(parent, app, monkeypatch):
    # Notifiers of earlier tests may still wait for their own release.
    monkeypatch.setattr(background, "_reaper", None)
    monkeypatch.setattr(background, "RELEASE_AFTER_MS", 0)
    run_with_progress(parent, "Working", lambda: 1)
    for _ in range(5):
        app.processEvents()
    assert background._reaper.live == set()


def test_runs_directly_off_the_gui_thread(app):
    seen = []

    def worker():
        seen.append(run_with_progress(None, "Working", threading.current_thread))

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join(5)
    assert seen == [thread]

def test_cancelled_job_runs_on_daemon_thread_and_ends_quietly(parent, app):
    # A non-daemon worker would hold the process open at exit after Cancel.
    release = threading.Event()
    seen = []

    def slow():
        seen.append(threading.current_thread())
        release.wait(5)
        return 1

    def press_cancel():
        parent.findChildren(QProgressDialog)[0].canceled.emit()

    QTimer.singleShot(400, press_cancel)
    with pytest.raises(Cancelled):
        run_with_progress(parent, "Working", slow)
    worker = seen[0]
    assert worker.is_alive() and worker.daemon
    release.set()
    worker.join(5)
    assert not worker.is_alive()
    app.processEvents()
