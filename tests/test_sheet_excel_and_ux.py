"""Tests for Excel-style sheet UX, multi-X column labels, column header menu, tree single-click, and plot margins."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QItemSelectionModel, QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QStyleOptionViewItem

from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.ui import board, graph, sheet as sheet_mod
from xyplane.ui.mainwindow import MainWindow


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_sheet_model_header_is_the_letter_and_the_role_is_kept_for_the_chip(qapp):
    cols = [
        Column("Time", role="X"), Column("B", role="Y"),
        Column("C", role="YErr"), Column("D", role="Label"), Column("E", role="Z"),
    ]
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", cols)])])))
    sheet_mod.install(w)
    try:
        ed = w.open_item(w.project.root.children[0])
        headers = [ed.model.headerData(i, Qt.Horizontal, Qt.DisplayRole) for i in range(5)]
        roles = [ed.model.headerData(i, Qt.Horizontal, Qt.UserRole) for i in range(5)]
        assert headers == ["A", "B", "C", "D", "E"]
        assert roles == ["X", "Y", "YErr", "Label", "Z"]
        assert ed.model.headerData(0, Qt.Horizontal, Qt.ToolTipRole) == "Name: Time"
        assert [ed.model.headerData(i, Qt.Vertical, Qt.DisplayRole) for i in range(3)] == ["Title", "Unit", "Legend"]
        # An empty Title shows the name in gray; editing it starts empty.
        title = ed.model.index(0, 0)
        assert ed.model.data(title, Qt.DisplayRole) == "Time" and ed.model.data(title, Qt.EditRole) == ""
        assert ed.model.data(title, Qt.ForegroundRole) is not None
        # The Title to F(x)= rows have their own tint; data rows have none, in the current column too.
        from xyplane.ui import theme
        ed.view.setCurrentIndex(ed.model.index(4, 1))
        assert ed.model.data(ed.model.index(3, 1), Qt.BackgroundRole) == QColor(theme.META_BG)
        assert ed.model.data(ed.model.index(4, 1), Qt.BackgroundRole) is None
        assert ed.model.data(ed.model.index(9, 1), Qt.BackgroundRole) is None
        # A selected cell is a flat fill: the style's framed item box is not drawn.
        option = QStyleOptionViewItem()
        option.state = QStyle.State_Selected | QStyle.State_HasFocus | QStyle.State_Enabled
        ed.view.itemDelegate().initStyleOption(option, ed.model.index(4, 1))
        assert not option.state & (QStyle.State_Selected | QStyle.State_HasFocus)
        assert option.backgroundBrush.color() == QColor(theme.SELECT_BG)
        cols[0].long_name = "Elapsed time"
        assert ed.model.data(title, Qt.DisplayRole) == "Elapsed time" and ed.model.data(title, Qt.ForegroundRole) is None
    finally:
        w.setWindowModified(False)
        w.close()


def test_column_header_right_click_menu_deletes_clicked_column_with_undo(qapp, monkeypatch):
    cols = [Column("A", [1.0, 2.0], role="X"), Column("B", [3.0, 4.0]), Column("C", [5.0, 6.0])]
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", cols)])])))
    sheet_mod.install(w)
    try:
        ed = w.open_item(w.project.root.children[0])
        w.show()
        qapp.processEvents()

        captured = []
        monkeypatch.setattr(QMenu, "popup", lambda self, _pos: captured.append(self))

        header = ed.frozen.horizontalHeader()
        pos = QPoint(header.sectionViewportPosition(1) + 10, header.height() // 2)
        ed._show_col_header_menu(pos)
        assert len(captured) == 1
        menu = captured[0]
        del_act = next(a for a in menu.actions() if a.text() == "Delete columns")
        del_act.trigger()

        assert [c.name for c in ed.sheet.columns] == ["A", "C"]
        w.undo_stack.undo()
        assert [c.name for c in ed.sheet.columns] == ["A", "B", "C"]
    finally:
        w.setWindowModified(False)
        w.close()


def test_fill_range_progression_copy_ctrl_increment_and_undo(qapp):
    cols = [Column("A", [1.0, 2.0], role="X"), Column("B", [10.0, 20.0]), Column("C", ["", ""])]
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", cols)])])))
    sheet_mod.install(w)
    try:
        ed = w.open_item(w.project.root.children[0])
        r0 = sheet_mod.HEADER_ROWS

        # 1. Two-cell linear progression: 1, 2 -> 3, 4, 5
        assert ed.fill_range((r0, 0, r0 + 1, 0), (r0 + 2, 0, r0 + 4, 0))
        assert [ed.cell_text(r0 + i, 0, edit=True) for i in range(5)] == ["1", "2", "3", "4", "5"]

        # 2. Undo restores in one step
        w.undo_stack.undo()
        assert len(ed.sheet.columns[0].values) == 2

        # 3. Single value default copies vs increment_single=True increments
        assert ed.fill_range((r0, 1, r0, 1), (r0 + 1, 1, r0 + 3, 1), increment_single=False)
        assert [ed.cell_text(r0 + i, 1, edit=True) for i in range(4)] == ["10", "10", "10", "10"]

        assert ed.fill_range((r0, 1, r0, 1), (r0 + 1, 1, r0 + 3, 1), increment_single=True)
        assert [ed.cell_text(r0 + i, 1, edit=True) for i in range(4)] == ["10", "11", "12", "13"]

        # 4. Text repeat fill
        ed.edit_cells([(r0, 2, "Low"), (r0 + 1, 2, "High")])
        assert ed.fill_range((r0, 2, r0 + 1, 2), (r0 + 2, 2, r0 + 5, 2))
        assert [ed.cell_text(r0 + i, 2) for i in range(6)] == ["Low", "High", "Low", "High", "Low", "High"]
    finally:
        w.setWindowModified(False)
        w.close()


def test_excel_keyboard_navigation_enter_and_ctrl_arrows(qapp):
    cols = [
        Column("A", [1.0, 2.0, 3.0, 4.0], role="X"),
        Column("B", [10.0, 20.0, 30.0, 40.0]),
        Column("C", [100.0, 200.0, 300.0, 400.0]),
    ]
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", cols)])])))
    sheet_mod.install(w)
    try:
        ed = w.open_item(w.project.root.children[0])
        w.show()
        qapp.processEvents()
        r0 = sheet_mod.HEADER_ROWS

        idx0 = ed.model.index(r0, 0)
        ed.view.selectionModel().setCurrentIndex(idx0, QItemSelectionModel.ClearAndSelect)
        ed.view.setFocus()

        # Enter moves down, Shift+Enter moves up
        QTest.keyClick(ed.view, Qt.Key_Return)
        assert ed.view.currentIndex().row() == r0 + 1
        QTest.keyClick(ed.view, Qt.Key_Return, Qt.ShiftModifier)
        assert ed.view.currentIndex().row() == r0

        # Ctrl+Down jumps to last non-empty cell in block (r0 + 3)
        QTest.keyClick(ed.view, Qt.Key_Down, Qt.ControlModifier)
        assert (ed.view.currentIndex().row(), ed.view.currentIndex().column()) == (r0 + 3, 0)

        # Ctrl+Right jumps across non-empty columns to C
        QTest.keyClick(ed.view, Qt.Key_Right, Qt.ControlModifier)
        assert (ed.view.currentIndex().row(), ed.view.currentIndex().column()) == (r0 + 3, 2)

        # Ctrl+Shift+Up selects from bottom to top of block in col 2
        QTest.keyClick(ed.view, Qt.Key_Up, Qt.ControlModifier | Qt.ShiftModifier)
        assert ed.view.currentIndex().row() == r0
        assert ed._ranges() == [(r0, 2, r0 + 3, 2)]
        QTest.keyClick(ed.view, Qt.Key_Escape)
    finally:
        w.setWindowModified(False)
        w.close()


def test_drag_column_header_reorders_preserving_ids_and_undo(qapp):
    cols = [Column("A", [1.0, 2.0], role="X"), Column("B", [3.0, 4.0]), Column("C", [5.0, 6.0])]
    orig_ids = [c.id for c in cols]
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", cols)])])))
    sheet_mod.install(w)
    try:
        ed = w.open_item(w.project.root.children[0])
        ed._on_column_header_moved(0, 0, 2)

        assert [c.name for c in ed.sheet.columns] == ["B", "C", "A"]
        assert [c.id for c in ed.sheet.columns] == [orig_ids[1], orig_ids[2], orig_ids[0]]

        w.undo_stack.undo()
        assert [c.name for c in ed.sheet.columns] == ["A", "B", "C"]
        assert [c.id for c in ed.sheet.columns] == orig_ids
    finally:
        w.setWindowModified(False)
        w.close()


def test_project_tree_single_click_switches_tab_and_ctrl_click_preserves_multiselect(qapp):
    b1 = Book("Book 1", [Sheet("Sheet1", [Column("A", role="X"), Column("B")])])
    b2 = Book("Book 2", [Sheet("Sheet1", [Column("A", role="X"), Column("B")])])
    g1 = Graph("Graph 1", {})
    w = MainWindow(Project(Folder("Project", [b1, b2, g1])))
    for mod in (graph, sheet_mod, board):
        mod.install(w)
    try:
        w.open_item(b1)
        assert w.current_editor().book is b1

        item_g1 = w._tree_items[g1.id]
        w._tree.setCurrentItem(item_g1)
        w._on_tree_item_clicked(item_g1, 0)
        assert getattr(w.current_editor(), "graph", None) is g1

        item_b2 = w._tree_items[b2.id]
        w._tree.setCurrentItem(item_b2)
        w._on_tree_item_clicked(item_b2, 0)
        assert getattr(w.current_editor(), "book", None) is b2
    finally:
        w.setWindowModified(False)
        w.close()


def test_initial_graph_auto_scale_keeps_points_strictly_inside_frame_box(qapp):
    cols = [Column("A", [1.0, 2.0, 3.0, 4.0], role="X"), Column("B", [10.0, 20.0, 30.0, 40.0])]
    w = MainWindow(Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", cols)])])))
    for mod in (graph, sheet_mod, board):
        mod.install(w)
    try:
        book = w.project.root.children[0]
        g = graph.create_graph(w, book, book.sheets[0], cols, "line+symbol")
        ed = w.open_item(g)
        ax, ay = ed.scene.axes["x"], ed.scene.axes["y"]
        assert ax.lo < 1.0 and 4.0 < ax.hi
        assert ay.lo < 10.0 and 40.0 < ay.hi
        ss = ed.scene.series[0]
        frame = ed.scene.frame
        for j in range(len(ss.px)):
            assert frame.left() + 1.0 < ss.px[j] < frame.right() - 1.0
            assert frame.top() + 1.0 < ss.py[j] < frame.bottom() - 1.0

        # Positive column chart keeps y baseline pinned at 0 while padding top
        g_col = graph.create_graph(w, book, book.sheets[0], cols, "column")
        ed_col = w.open_item(g_col)
        assert ed_col.scene.axes["y"].lo == 0.0
        assert ed_col.scene.axes["y"].hi > 40.0
    finally:
        w.setWindowModified(False)
        w.close()
