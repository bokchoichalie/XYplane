"""Closing something must also delete it, on the GUI thread. Leftovers pile up over a long session and can crash it."""

import gc
import threading
import time
from collections import Counter

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog, QMenu

import livewidgets
from xyplane import guigc, headless
from xyplane.app import build_window
from xyplane.ui import analysis, analysis_samples, background, graph
from xyplane.ui.mainwindow import MENU_NAMES


@pytest.fixture
def window():
    QApplication.instance() or QApplication([])
    sample = analysis_samples.build(analysis.OPS["fit.nl"])
    win = build_window(sample.project, autostart_mcp=False)
    win.book = sample.book
    win.show()
    win.open_item(win.book)
    win.sheet = win.book.sheets[0]
    win.graph = graph.create_graph(win, win.book, win.sheet, list(win.sheet.columns[:2]), "scatter")
    close_tabs(win)
    yield win
    win.setWindowModified(False)
    win.close()


def close_tabs(win):
    for tabs in list(win.tab_areas):
        for index in reversed(range(tabs.count())):
            win._close_tab(index, tabs)


def settle():
    for _ in range(3):
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def census():
    return Counter(type(w).__name__ for w in livewidgets.all_widgets())


def left_behind(action, times=3):
    """The widgets that `times` runs of `action` leave, after one run to build what is made once."""
    action()
    settle()
    before = census()
    for _ in range(times):
        action()
        settle()
    return census() - before


def test_closing_a_tab_deletes_its_editor_and_properties(window):
    for node in (window.graph, window.book):
        def open_and_close():
            window.open_item(node)
            QApplication.processEvents()
            close_tabs(window)
        assert not left_behind(open_and_close), node.name


@pytest.mark.parametrize("kind", ["graph", "book", "board", "note"])
def test_undoing_a_new_item_deletes_its_editor(window, kind):
    def make_and_undo():
        window.new_item(kind)
        QApplication.processEvents()
        window.undo_stack.undo()
    assert not left_behind(make_and_undo)


def test_a_tab_detaches_again_after_its_window_closed(window):
    def detach_and_return():
        window.open_item(window.graph)
        win = window.detach_tab(window.current_editor())
        QApplication.processEvents()
        assert [a.text() for a in win.menuBar().actions()] == list(MENU_NAMES)
        win.close()
        settle()
        close_tabs(window)
    assert not left_behind(detach_and_return)
    # The menus are shared; the main window keeps them when a detached window goes.
    for name in MENU_NAMES:
        assert window.menu(name).title() == name


def test_context_menus_are_deleted_when_they_close(window):
    window.open_item(window.book)
    editor = window.current_editor()

    def use_menus():
        for show in (lambda: window._tree_menu(QPoint(20, 10)), lambda: editor._show_tab_menu(QPoint(5, 5)),
                     lambda: editor._show_col_header_menu(QPoint(20, 5)),
                     lambda: window.tab_menu(window._active_tabs, 0).popup(QPoint(5, 5))):
            show()
            shown = [m for m in window.findChildren(QMenu) if m.isVisible()]
            assert shown
            for menu in shown:
                menu.close()
    assert not left_behind(use_menus)


def test_plot_picker_and_guides_do_not_pile_up(window):
    window.open_item(window.book)

    def use_dialogs():
        graph.open_picker(window).close()
        QTimer.singleShot(0, lambda: QApplication.activeModalWidget().reject())
        window._show_guides()
    assert not left_behind(use_dialogs)
    assert len([d for d in window.findChildren(QDialog) if d.objectName() == "PlotPicker"]) == 1


def test_a_closed_headless_session_leaves_no_window():
    def use_session():
        with headless.Session() as session:
            session.add_book("Data", {"x": [1, 2, 3], "y": [1, 4, 9]})
            session.commands()
    use_session()
    before = census()
    use_session()
    # Nothing here runs an event loop, as in the stdio MCP server.
    assert not census() - before


@pytest.fixture
def collector():
    enabled = gc.isenabled()
    yield
    if enabled:
        gc.enable()


def _record_death(obj, seen):
    obj.destroyed.connect(lambda *_: seen.append(threading.current_thread()), Qt.DirectConnection)


def test_a_busy_worker_thread_never_deletes_qt_objects(collector):
    app = QApplication.instance() or QApplication([])
    gc.collect()
    timer = guigc.install(app)
    try:
        seen = []
        lost = QObject()
        lost.me = lost
        _record_death(lost, seen)
        del lost

        def churn():
            # Enough cycles to start several automatic collections of every generation.
            for _ in range(400_000):
                item = []
                item.append(item)

        worker = threading.Thread(target=churn)
        worker.start()
        worker.join()
        assert seen == []
        for _ in range(200):
            guigc.collect_due()
            if seen:
                break
        assert seen == [threading.main_thread()]
    finally:
        timer.stop()
        timer.deleteLater()


def test_the_event_loop_collects(collector, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(guigc, "INTERVAL_MS", 1)
    timer = guigc.install(app)
    try:
        assert not gc.isenabled()
        junk = [[] for _ in range(gc.get_threshold()[0] + 100)]
        for item in junk:
            item.append(item)
        del junk, item
        assert gc.get_count()[0] > gc.get_threshold()[0]
        end = time.monotonic() + 5
        while gc.get_count()[0] > gc.get_threshold()[0] and time.monotonic() < end:
            app.processEvents()
        assert gc.get_count()[0] <= gc.get_threshold()[0]
    finally:
        timer.stop()
        timer.deleteLater()


class _Notice(QObject):
    last = Signal()


class _SlowToReturn(QRunnable):
    """A worker that is still inside run() after the GUI thread has handled its last signal."""

    def __init__(self, go):
        super().__init__()
        self.notice, self.go = _Notice(), go

    def run(self):
        self.notice.last.emit()
        self.go.wait(5)


def test_a_worker_notifier_dies_on_the_gui_thread(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(background, "RELEASE_AFTER_MS", 200)
    go, seen, handled = threading.Event(), [], []
    job = _SlowToReturn(go)
    _record_death(job.notice, seen)
    job.notice.last.connect(lambda: handled.append(1), Qt.QueuedConnection)
    background.keep_on_gui_thread(job.notice, job.notice.last)
    QThreadPool.globalInstance().start(job)
    del job
    end = time.monotonic() + 5
    while not handled and time.monotonic() < end:
        app.processEvents()
    go.set()
    QThreadPool.globalInstance().waitForDone()
    while not seen and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert seen == [threading.main_thread()]
