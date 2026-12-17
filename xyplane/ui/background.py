"""Runs a pure calculation on a worker thread while the caller waits, so a long job does not freeze the window.

run_with_progress(parent, label, fn, *args) returns fn(*args), or raises what fn raised, or raises Cancelled.
The caller stays synchronous: it waits in a local event loop. fn must not touch Qt objects or the project, because
a cancelled job keeps running until it ends and its result is dropped.
"""

import threading

from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication, QProgressDialog, QWidget

# Short jobs finish before this, so they show nothing.
SHOW_AFTER_MS = 500


class Cancelled(Exception):
    pass


class _Done(QObject):
    done = Signal()


class _Reaper(QObject):
    """Lives on the GUI thread. Notifiers wait here until their done signal arrives as a queued call, so a cancelled
    job's worker thread never holds the last reference and never destroys a GUI-thread QObject."""

    def __init__(self):
        super().__init__()
        self.live = set()

    def adopt(self, notice):
        self.live.add(notice)
        notice.done.connect(self._release)

    def _release(self):
        self.live.discard(self.sender())


_reaper = None


class _Job:
    def __init__(self, fn, args):
        self.fn, self.args = fn, args
        self.result = None
        self.error = None
        self.finished = threading.Event()
        self.notice = _Done()

    def run(self):
        try:
            self.result = self.fn(*self.args)
        except BaseException as e:
            self.error = e
        finally:
            self.fn = self.args = None
            self.finished.set()
            try:
                self.notice.done.emit()
            except RuntimeError:
                # Interpreter or Qt shutdown already deleted the notifier.
                pass

    def start(self):
        # A daemon thread does not hold the process open when a cancelled job is still running at exit. The thread
        # references the job, so the notifier stays alive until the job ends.
        threading.Thread(target=self.run, daemon=True).start()

def _on_gui_thread():
    app = QApplication.instance()
    return app is not None and QThread.currentThread() is app.thread()


_INPUT = {QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick, QEvent.Wheel,
          QEvent.KeyPress, QEvent.KeyRelease, QEvent.ShortcutOverride, QEvent.Shortcut, QEvent.ContextMenu,
          QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd}


class _InputBlock(QObject):
    """Drops user input while no dialog is visible, so no command can start during the first wait. Qt's own
    ExcludeUserInputEvents flag does not cover input that is already posted to a widget."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Close and isinstance(obj, QWidget) and obj.isWindow():
            # Closing a window here would let the caller write the result into a closed window's project.
            event.ignore()
            return True
        return event.type() in _INPUT


def _wait(job, parent, label):
    """Returns True when the user cancelled."""
    first = QEventLoop()
    job.notice.done.connect(first.quit)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(first.quit)
    timer.start(SHOW_AFTER_MS)
    block = _InputBlock()
    QApplication.instance().installEventFilter(block)
    try:
        if not job.finished.is_set():
            first.exec()
    finally:
        QApplication.instance().removeEventFilter(block)
    timer.stop()
    job.notice.done.disconnect(first.quit)
    if job.finished.is_set():
        return False

    dialog = QProgressDialog(label, "Cancel", 0, 0, parent)
    dialog.setWindowTitle("XYplane")
    # Parentless detached windows are not blocked by a window-modal dialog, and they could edit the project mid-job.
    dialog.setWindowModality(Qt.ApplicationModal)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    second = QEventLoop()
    state = {"cancelled": False}

    def cancel():
        state["cancelled"] = True
        second.quit()

    dialog.canceled.connect(cancel)
    job.notice.done.connect(second.quit)
    dialog.show()
    try:
        if not job.finished.is_set():
            second.exec()
    finally:
        job.notice.done.disconnect(second.quit)
        dialog.canceled.disconnect(cancel)
        dialog.close()
        dialog.deleteLater()
    return state["cancelled"] and not job.finished.is_set()


def run_with_progress(parent, label, fn, *args):
    if not _on_gui_thread():
        return fn(*args)
    global _reaper
    if _reaper is None:
        _reaper = _Reaper()
    job = _Job(fn, args)
    _reaper.adopt(job.notice)
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        job.start()
        cancelled = _wait(job, parent, label)
    finally:
        QApplication.restoreOverrideCursor()
    if cancelled:
        raise Cancelled()
    if job.error is not None:
        raise job.error
    return job.result
