import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QItemSelection, QItemSelectionModel, QPoint, QPointF, Qt
from PySide6.QtGui import QKeySequence, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xyplane.model import Board, Book, Column, Folder, Graph, Note, Project, Sheet
from xyplane.plot import settings as st
from xyplane.ui import board as board_mod
from xyplane.ui import graph as graph_mod
from xyplane.ui import sheet as sheet_mod
from xyplane.ui import statusbar, theme
from xyplane.ui.mainwindow import MainWindow

HEADER = sheet_mod.HEADER_ROWS


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(qapp):
    x = np.arange(1.0, 11.0)
    sheet = Sheet("Sheet1", [Column("A", x, role="X"), Column("B", x ** 2)])
    graph = Graph("G1", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "B",
                                    "kind": "line", "style": {}}]})
    nodes = dict(book=Book("Book1", [sheet]), graph=graph, board=Board("Board 1"), note=Note("Note 1"))
    w = MainWindow(Project(Folder("Project", list(nodes.values()))))
    graph_mod.install(w)
    sheet_mod.install(w)
    board_mod.install(w)
    statusbar.install(w)
    w.show()
    w.nodes = nodes
    yield w
    w.setWindowModified(False)
    w.close()


def open_tab(window, key):
    window.open_item(window.nodes[key])
    QApplication.processEvents()
    return window.current_editor()


def press(window, key):
    QTest.keyClick(window, key, Qt.ControlModifier)
    # keyClick leaves Ctrl down in the offscreen platform, which would turn later clicks into Ctrl-clicks.
    QTest.keyRelease(window, Qt.Key_Control)


def select(editor, top, left, bottom, right):
    m = editor.model
    editor.view.selectionModel().select(QItemSelection(m.index(top, left), m.index(bottom, right)),
                                        QItemSelectionModel.ClearAndSelect)


def percent(window):
    return window.status_items.zoom_value.text()


def test_buttons_change_sheet_zoom(window):
    editor = open_tab(window, "book")
    items = window.status_items
    assert items.zoom_box.isVisible() and percent(window) == "100%"
    items.in_button.click()
    assert editor.zoom_factor() == 1.25 and percent(window) == "125%"
    assert editor.view.verticalHeader().defaultSectionSize() == 30
    base, now = editor._base_font, editor.view.font()
    if base.pointSizeF() > 0:
        assert now.pointSizeF() == pytest.approx(base.pointSizeF() * 1.25)
    else:
        assert now.pixelSize() == round(base.pixelSize() * 1.25)
    items.out_button.click()
    items.out_button.click()
    assert percent(window) == "75%"
    items.fit_button.click()
    assert editor.zoom_factor() == 1.0 and percent(window) == "100%"


def test_sheet_zoom_stays_in_25_to_400(window):
    editor = open_tab(window, "book")
    for _ in range(20):
        window.status_items.in_button.click()
    assert percent(window) == "400%"
    for _ in range(20):
        window.status_items.out_button.click()
    assert percent(window) == "25%"


def test_shortcuts_change_zoom(window):
    editor = open_tab(window, "book")
    press(window, Qt.Key_Equal)
    assert editor.zoom_factor() == 1.25
    press(window, Qt.Key_Minus)
    press(window, Qt.Key_Minus)
    assert editor.zoom_factor() == 0.75
    press(window, Qt.Key_1)
    assert editor.zoom_factor() == 1.0
    press(window, Qt.Key_Equal)
    press(window, Qt.Key_0)
    assert editor.zoom_factor() == 1.0


def test_ctrl_wheel_zooms_sheet_and_graph(window):
    editor = open_tab(window, "book")

    def wheel(widget, dy):
        pos = QPointF(widget.width() / 2, widget.height() / 2)
        event = QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), QPoint(0, 0), QPoint(0, dy),
                            Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False)
        QApplication.sendEvent(widget, event)

    wheel(editor.view.viewport(), 120)
    assert editor.zoom_factor() > 1.0
    graph = open_tab(window, "graph")
    before = graph.zoom_factor()
    wheel(graph.view, 120)
    assert graph.zoom_factor() > before
    assert percent(window) == f"{round(graph.zoom_factor() * 100)}%"


def test_each_tab_keeps_its_zoom(window):
    book = open_tab(window, "book")
    window.status_items.in_button.click()
    graph = open_tab(window, "graph")
    window.status_items.fit_button.click()
    fitted = graph.zoom_factor()
    window.status_items.in_button.click()
    zoomed = graph.zoom_factor()
    assert zoomed > fitted
    window.open_item(window.nodes["book"])
    assert window.current_editor() is book
    assert book.zoom_factor() == 1.25 and percent(window) == "125%"
    window.open_item(window.nodes["graph"])
    assert window.current_editor() is graph
    assert graph.zoom_factor() == zoomed and percent(window) == f"{round(zoomed * 100)}%"


def test_graph_fit_fits_page_to_window(window):
    graph = open_tab(window, "graph")
    window.status_items.in_button.click()
    window.status_items.fit_button.click()
    assert graph.view.zoom == 1.0 and graph.view.offset == QPointF(0, 0)


def test_board_uses_its_zoom_api_in_free_layout(window):
    board = open_tab(window, "board")
    assert not window.status_items.zoom_box.isVisible()
    board.set_layout(mode="free")
    QApplication.processEvents()
    assert window.status_items.zoom_box.isVisible()
    window.status_items.in_button.click()
    assert board.zoom == pytest.approx(1.25) and percent(window) == "125%"
    window.status_items.out_button.click()
    assert board.zoom == pytest.approx(1.0)
    window.status_items.fit_button.click()
    assert percent(window) == f"{round(board.zoom * 100)}%"


def test_note_tab_hides_zoom(window):
    open_tab(window, "book")
    assert window.status_items.zoom_box.isVisible()
    note = open_tab(window, "note")
    assert not hasattr(note, "set_zoom")
    assert not window.status_items.zoom_box.isVisible()
    window.status_items.step(True)
    assert not window.status_items.zoom_active()
    assert not window.status_items.stats_label.isVisible()
    open_tab(window, "book")
    assert window.status_items.zoom_box.isVisible()


def test_selection_stats_match_numpy(window):
    editor = open_tab(window, "book")
    editor.sheet.columns[1].values[2] = np.nan
    editor.model.refresh()
    select(editor, HEADER, 0, HEADER + 9, 1)
    values = np.concatenate([editor.sheet.columns[0].values, editor.sheet.columns[1].values])
    values = values[np.isfinite(values)]
    label = window.status_items.stats_label
    assert label.isVisible()
    assert label.text() == (f"Count: {values.size}   Mean: {values.mean():.6g}   SD: {values.std(ddof=1):.6g}")
    assert editor.last_stats["n"] == values.size
    assert editor.last_stats["sd"] == pytest.approx(values.std(ddof=1))
    assert window.statusBar().currentMessage() == ""


def test_selection_stats_skip_text_cells(window):
    editor = open_tab(window, "book")
    select(editor, 0, 0, HEADER + 2, 0)
    x = editor.sheet.columns[0].values[:3]
    assert editor.last_stats["n"] == 3
    assert editor.last_stats["mean"] == pytest.approx(x.mean())


def test_large_selection_computes_after_a_delay(window):
    n = sheet_mod.LAZY_STATS_CELLS // 2 + 10
    big = np.arange(float(n))
    sheet = Sheet("Big", [Column("A", big, role="X"), Column("B", big * 2)])
    window.project.root.children.append(Book("Book2", [sheet]))
    window.refresh_tree()
    editor = open_tab_by_node(window, window.project.root.children[-1])
    select(editor, HEADER, 0, HEADER + n - 1, 1)
    assert window.status_items.stats_label.text() == "Count: ..."
    for _ in range(40):
        QTest.qWait(50)
        if window.status_items.stats_label.text() != "Count: ...":
            break
    values = np.concatenate([big, big * 2])
    assert window.status_items.stats_label.text() == (
        f"Count: {values.size}   Mean: {values.mean():.6g}   SD: {values.std(ddof=1):.6g}")


def test_zoom_commands_are_registered_with_shortcuts(window):
    names = {"view.zoom_in": "Zoom in", "view.zoom_out": "Zoom out", "view.zoom_fit": "Zoom to fit",
             "view.zoom_100": "Actual size (100%)"}
    for cid, text in names.items():
        assert window.commands.get(cid).text == text
        assert window.commands.action(cid) in window.actions()
    assert window.commands.action("view.zoom_in").shortcuts() == [QKeySequence("Ctrl+="), QKeySequence("Ctrl++")]


def test_zoom_shortcuts_work_in_a_detached_window(window):
    editor = open_tab(window, "book")
    window.detach_tab(editor)
    win = window.detached_window_of(editor)
    assert win is not None
    assert window.commands.action("view.zoom_in") in win.actions()


def test_graph_zoom_follows_page_size(window):
    graph = open_tab(window, "graph")
    seen = []
    graph.zoom_changed.connect(seen.append)
    before = graph.zoom_factor()
    width = st.effective(graph.graph.settings)["page"]["width_mm"]
    graph.set_value(("page", "width_mm"), width * 2, "Change page size")
    QApplication.processEvents()
    assert graph.zoom_factor() != pytest.approx(before)
    assert seen and seen[-1] == pytest.approx(graph.zoom_factor())
    assert percent(window) == f"{round(graph.zoom_factor() * 100)}%"
    seen.clear()
    graph._on_graph_changed(graph.graph)
    assert seen == []


def test_graph_wheel_zoom_stays_in_25_to_400(window):
    graph = open_tab(window, "graph")
    center = QPointF(graph.view.width() / 2, graph.view.height() / 2)
    graph.view.zoom_at(center, 1e6)
    assert graph.zoom_factor() == pytest.approx(4.0)
    graph.view.zoom_at(center, 1e-6)
    assert graph.zoom_factor() == pytest.approx(0.25)


def test_actual_size_ignores_fit_and_next_zoom_never_reverses(window):
    graph = open_tab(window, "graph")
    window.status_items.fit_button.click()
    window.status_items.set_zoom(1.0)
    assert graph.zoom_factor() == pytest.approx(1.0)
    assert statusbar.next_zoom(5.0, True) >= 5.0
    assert statusbar.next_zoom(0.1, False) <= 0.1


def test_selection_cleared_hides_stats_label(window):
    editor = open_tab(window, "book")
    select(editor, HEADER, 0, HEADER + 2, 0)
    assert window.status_items.stats_label.isVisible()
    editor.view.selectionModel().clearSelection()
    assert not window.status_items.stats_label.isVisible()


def test_large_selection_then_clear_leaves_no_pending_count(window):
    n = sheet_mod.LAZY_STATS_CELLS // 2 + 10
    big = np.arange(float(n))
    sheet = Sheet("Big", [Column("A", big, role="X"), Column("B", big * 2)])
    window.project.root.children.append(Book("Book2", [sheet]))
    window.refresh_tree()
    editor = open_tab_by_node(window, window.project.root.children[-1])
    select(editor, HEADER, 0, HEADER + n - 1, 1)
    assert window.status_items.stats_label.text() == "Count: ..."
    editor.view.selectionModel().clearSelection()
    QTest.qWait(sheet_mod.LAZY_STATS_MS * 3)
    assert not window.status_items.stats_label.isVisible()
    assert editor.last_stats is None


def open_tab_by_node(window, node):
    window.open_item(node)
    QApplication.processEvents()
    return window.current_editor()


def test_status_bar_shows_project_filename_and_overview_syncs_tree(window, tmp_path):
    assert window.status_items.file_label.text() == "Untitled"
    path = tmp_path / "sample.xyp"
    assert window.save_project(path)
    assert window.status_items.file_label.text() == "sample.xyp"

    window._tree.setCurrentItem(window._tree.topLevelItem(0))
    assert window._tree.selectedItems()
    window.set_overview(True)
    assert window._tree.currentItem() is None and not window._tree.selectedItems()


def test_zoom_group_is_the_kit_cluster_and_fit_stays_marked_until_the_zoom_changes(window):
    from xyplane.ui import kit
    open_tab(window, "book")
    items = window.status_items
    assert isinstance(items.zoom, kit.ZoomCluster) and items.zoom_value is items.zoom.level
    assert items.fit_button.height() == items.out_button.height() == items.zoom_value.height() == 18
    items.fit_button.click()
    assert items.fit_button.isChecked()
    items.in_button.click()
    assert not items.fit_button.isChecked()


def test_zoom_level_button_lists_the_steps(window):
    open_tab(window, "book")
    window.status_items.in_button.click()
    window.status_items._pick_level()
    menu = window.status_items.zoom_value.findChild(statusbar.QMenu)
    labels = [a.text() for a in menu.actions()]
    assert labels[0] == "25%" and labels[-1] == "400%"
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["125%"]
    next(a for a in menu.actions() if a.text() == "200%").trigger()
    assert percent(window) == "200%"
    menu.close()


def test_message_shows_in_a_pill_and_keeps_the_other_status_widgets(window):
    bar = window.statusBar()
    window.status_message("Saved", 0)
    QApplication.processEvents()
    assert bar.pill.isVisible() and bar.pill.text() == "Saved" and bar.currentMessage() == "Saved"
    assert window.status_items.file_label.isVisible()
    bar.clearMessage()
    assert not bar.pill.isVisible() and bar.currentMessage() == ""
    window.status_message("Later", 30)
    QTest.qWait(120)
    assert bar.currentMessage() == ""


def test_detached_book_shows_its_selection_stats_in_its_own_bar(window):
    book = open_tab(window, "book")
    win = window.detach_tab(book)
    select(book, HEADER, 0, HEADER + 2, 0)
    QApplication.processEvents()
    assert win.status_items.stats_label.isVisible() and not window.status_items.stats_label.isVisible()
    assert win.status_items.stats_label.text().startswith("Count: 3")


def test_detached_window_has_its_own_zoom(window):
    book = open_tab(window, "book")
    graph = open_tab(window, "graph")
    win = window.detach_tab(graph)
    items = win.status_items
    assert items is not window.status_items and win.statusBar().isAncestorOf(items.zoom_box)
    graph.set_zoom(1.0)
    assert items.zoom_box.isVisible() and items.zoom_value.text() == "100%"
    # The main bar keeps the tab of the main window; the detached editor is current for the app.
    assert window.current_editor() is graph and window.status_items._editor is book
    items.in_button.click()
    assert graph.zoom_factor() == pytest.approx(1.25) and items.zoom_value.text() == "125%"
    assert book.zoom_factor() == 1.0 and percent(window) == "100%"
    press(window, Qt.Key_Equal)
    assert graph.zoom_factor() == pytest.approx(1.5) and book.zoom_factor() == 1.0
    window.return_to_main(win)
    assert items._editor is None
    assert window.status_items._editor is graph and percent(window) == f"{round(graph.zoom_factor() * 100)}%"


def test_message_follows_the_active_window(window):
    book = open_tab(window, "book")
    win = window.detach_tab(book)
    assert window.active_detached_window is win
    window.status_message("From detached", 0)
    assert win.statusBar().currentMessage() == "From detached" and window.statusBar().currentMessage() == ""
    # The user goes back to the main window: its messages stay there.
    QApplication.sendEvent(window, QEvent(QEvent.WindowActivate))
    assert window.active_detached_window is None
    window.status_message("Saved x.xyp", 0)
    assert window.statusBar().currentMessage() == "Saved x.xyp"
    assert win.statusBar().currentMessage() == "From detached"
    QApplication.sendEvent(win, QEvent(QEvent.WindowActivate))
    assert window.active_detached_window is win


def test_closing_a_detached_item_retires_its_status_items(window):
    graph = open_tab(window, "graph")
    win = window.detach_tab(graph)
    items = win.status_items
    window.close_item(window.nodes["graph"])
    assert window.detached_windows == [] and window.active_detached_window is None
    assert items._editor is None
    items.file_label.setText("stale")
    window.project_changed.emit(window.project)
    assert items.file_label.text() == "stale"
    assert window.status_items._editor is window.current_editor()
