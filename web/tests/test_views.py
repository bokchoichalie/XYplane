"""Item views: selection, editing, scrolling, header resizing and model signals of QTableView."""

from PySide6.QtCore import (
    QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, QPersistentModelIndex, QPoint, Qt,
)
from PySide6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QMenu, QTableView

SHIFT, CTRL = 1, 2


class Grid(QAbstractTableModel):
    def __init__(self, rows=20, columns=6):
        super().__init__()
        self.rows, self.columns, self.cells = rows, columns, {}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.rows

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.columns

    def data(self, index, role=Qt.DisplayRole):
        if role in (Qt.DisplayRole, Qt.EditRole):
            return self.cells.get((index.row(), index.column()), f"v{index.row()}{index.column()}")
        return None

    def setData(self, index, value, role=Qt.EditRole):
        self.cells[(index.row(), index.column())] = str(value)
        self.dataChanged.emit(index, index)
        return True

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return chr(65 + section) if orientation == Qt.Horizontal else str(section + 1)
        return None

    def flags(self, index):
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable

    def add_rows(self, at, count):
        self.beginInsertRows(QModelIndex(), at, at + count - 1)
        self.rows += count
        self.endInsertRows()

    def drop_rows(self, at, count):
        self.beginRemoveRows(QModelIndex(), at, at + count - 1)
        self.rows -= count
        self.endRemoveRows()


def make(session, rows=20, columns=6):
    table = QTableView()
    table.setModel(Grid(rows, columns))
    table.resize(360, 220)
    table.show()
    session.pump()
    return table


def spot(table, row, column, dx=5, dy=5):
    """Page coordinates inside a cell."""
    rect = table.visualRect(table.model().index(row, column))
    point = table.viewport().mapToGlobal(QPoint(rect.x() + dx, rect.y() + dy))
    return point.x(), point.y()


def cells(table):
    return sorted((i.row(), i.column()) for i in table.selectedIndexes())


def test_geometry_of_a_plain_table(session):
    table = make(session)
    assert table.horizontalHeader().geometry().height() == 20
    assert table.verticalHeader().geometry().width() == 18
    assert table.viewport().geometry().topLeft() == QPoint(19, 21)
    assert table.visualRect(table.model().index(1, 1)).getRect() == (100, 30, 99, 29)
    assert table.columnAt(150) == 1 and table.rowAt(35) == 1
    assert table.horizontalScrollBar().maximum() == 3 and table.verticalScrollBar().maximum() == 14


def test_click_selects_and_ctrl_click_toggles(session):
    table = make(session)
    session.click(*spot(table, 1, 1))
    assert cells(table) == [(1, 1)] and table.currentIndex().row() == 1
    session.click(*spot(table, 2, 0), mods=CTRL)
    session.pump()
    assert cells(table) == [(1, 1), (2, 0)]
    session.advance(600)
    session.click(*spot(table, 2, 0), mods=CTRL)
    session.pump()
    assert cells(table) == [(1, 1)]


def test_drag_and_shift_click_select_ranges(session):
    table = make(session)
    table.setSelectionMode(QAbstractItemView.ExtendedSelection)
    x1, y1 = spot(table, 0, 0)
    x2, y2 = spot(table, 2, 1)
    session.drag(x1, y1, x2, y2)
    session.pump()
    assert cells(table) == [(r, c) for r in range(3) for c in range(2)]
    session.click(*spot(table, 4, 3), mods=SHIFT)
    session.pump()
    assert cells(table) == [(r, c) for r in range(5) for c in range(4)]


def test_keyboard_navigation_and_shift_selection(session):
    table = make(session)
    session.click(*spot(table, 1, 1))
    session.key("ArrowDown", code="ArrowDown")
    session.key("ArrowRight", code="ArrowRight")
    assert (table.currentIndex().row(), table.currentIndex().column()) == (2, 2)
    session.key("ArrowDown", code="ArrowDown", mods=SHIFT)
    assert cells(table) == [(2, 2), (3, 2)]
    session.key("Home", code="Home", mods=CTRL)
    assert (table.currentIndex().row(), table.currentIndex().column()) == (0, 0)
    session.key("End", code="End", mods=CTRL)
    assert (table.currentIndex().row(), table.currentIndex().column()) == (19, 5)
    session.key("Tab", code="Tab")
    assert (table.currentIndex().row(), table.currentIndex().column()) == (0, 0)


def test_page_down_scrolls_the_view_to_the_current_cell(session):
    table = make(session)
    session.click(*spot(table, 0, 0))
    session.key("PageDown", code="PageDown")
    assert table.currentIndex().row() > 3
    assert table.verticalScrollBar().value() > 0
    assert table.visualRect(table.currentIndex()).bottom() <= table.viewport().height()


def test_header_click_selects_the_column_and_the_row(session):
    table = make(session)
    header = table.horizontalHeader()
    point = header.viewport().mapToGlobal(QPoint(150, 10))
    session.click(point.x(), point.y())
    session.pump()
    assert cells(table) == [(r, 1) for r in range(20)]
    point = table.verticalHeader().viewport().mapToGlobal(QPoint(5, 45))
    session.click(point.x(), point.y())
    session.pump()
    assert cells(table) == [(1, c) for c in range(6)]


def test_corner_button_selects_all(session):
    table = make(session)
    point = table.mapToGlobal(QPoint(8, 10))
    session.click(point.x(), point.y())
    session.pump()
    assert len(table.selectedIndexes()) == 120


def test_editing_commits_with_enter_and_cancels_with_escape(session):
    table = make(session)
    session.click(*spot(table, 1, 1))
    session.key("F2", code="F2")
    assert table.state() == QAbstractItemView.EditingState
    session.key("a", code="KeyA", text="a")
    session.type("bc")
    session.key("Enter", code="Enter")
    session.advance(50)
    assert table.model().cells[(1, 1)].endswith("abc")
    assert table.state() == QAbstractItemView.NoState
    session.key("F2", code="F2")
    session.type("zz")
    session.key("Escape", code="Escape")
    session.advance(50)
    assert not table.model().cells[(1, 1)].endswith("zz")
    assert table.state() == QAbstractItemView.NoState


def test_typing_starts_the_editor_and_double_click_opens_it(session):
    table = make(session)
    session.double_click(*spot(table, 2, 2))
    session.pump()
    assert table.state() == QAbstractItemView.EditingState
    session.key("Escape", code="Escape")
    session.advance(50)
    session.click(*spot(table, 3, 3))
    session.type("q")
    assert table.state() == QAbstractItemView.EditingState
    session.key("Escape", code="Escape")
    session.advance(50)


def test_an_input_method_starts_the_editor_of_the_current_cell(session):
    table = make(session)
    session.click(*spot(table, 3, 3))
    del session.host.commands[:]
    session.send({"e": "ime"})
    assert table.state() == QAbstractItemView.EditingState
    editor = QApplication.focusWidget()
    focus = [c for c in session.host.commands if c.get("c") == "focus"]
    assert focus and focus[-1]["id"] == editor._id
    session.send({"e": "text", "id": editor._id, "text": "\ud55c\uae00", "s": 2, "end": 2})
    session.key("Enter", code="Enter")
    session.advance(50)
    assert table.model().cells[(3, 3)] == "\ud55c\uae00"
    assert table.state() == QAbstractItemView.NoState


def test_an_input_method_opens_no_editor_where_typing_does_not(session):
    table = make(session)
    table.setEditTriggers(QAbstractItemView.DoubleClicked)
    session.click(*spot(table, 3, 3))
    session.send({"e": "ime"})
    assert table.state() == QAbstractItemView.NoState


def test_an_input_method_starts_no_editor_under_an_open_menu(session):
    table = make(session)
    session.click(*spot(table, 3, 3))
    menu = QMenu(table)
    menu.addAction("One")
    menu.popup(table.mapToGlobal(table.rect().center()))
    session.pump()
    session.send({"e": "ime"})
    assert table.state() == QAbstractItemView.NoState
    menu.close()


def test_wheel_and_scroll_bars_move_the_view(session):
    table = make(session)
    bar = table.verticalScrollBar()
    session.wheel(*spot(table, 3, 1), -120)
    session.pump()
    assert bar.value() == 0
    session.wheel(*spot(table, 3, 1), 120)
    session.pump()
    assert bar.value() == 3
    assert table.rowAt(0) == 3
    bar.setValue(7)
    assert table.rowAt(0) == 7
    assert table.verticalHeader().offset() == 7 * 30 or table.verticalHeader().offset() > 0


def test_per_pixel_scrolling_offsets_the_headers(session):
    table = make(session)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    table.horizontalHeader().setDefaultSectionSize(96)
    session.pump()
    bar = table.horizontalScrollBar()
    assert bar.maximum() == 96 * 6 - table.viewport().width()
    bar.setValue(50)
    assert table.horizontalHeader().offset() == 50
    assert table.columnViewportPosition(1) == 96 - 50


def test_header_drag_resizes_a_column_and_double_click_fits_it(session):
    table = make(session)
    header = table.horizontalHeader()
    point = header.viewport().mapToGlobal(QPoint(99, 10))
    session.drag(point.x(), point.y(), point.x() + 30, point.y())
    session.pump()
    assert header.sectionSize(0) == 130 and table.columnWidth(0) == 130
    assert table.visualRect(table.model().index(0, 1)).x() == 130
    seen = []
    header.sectionHandleDoubleClicked.connect(seen.append)
    point = header.viewport().mapToGlobal(QPoint(129, 10))
    session.double_click(point.x(), point.y())
    assert seen == [0]


def test_header_sections_hide_move_and_stretch(session):
    table = make(session)
    header = table.horizontalHeader()
    header.hideSection(1)
    assert table.columnViewportPosition(2) == 100 and header.isSectionHidden(1)
    header.showSection(1)
    assert table.columnViewportPosition(2) == 200
    moved = []
    header.sectionMoved.connect(lambda logical, old, new: moved.append((logical, old, new)))
    header.moveSection(0, 2)
    assert moved == [(0, 0, 2)] and header.logicalIndex(2) == 0 and header.visualIndex(0) == 2
    header.moveSection(2, 0)
    header.setSectionResizeMode(QHeaderView.Stretch)
    assert sum(header.sectionSize(i) for i in range(6)) == table.viewport().width()


def test_model_signals_keep_the_view_in_step(session):
    table = make(session)
    model = table.model()
    table.verticalHeader().resizeSection(2, 50)
    persistent = QPersistentModelIndex(model.index(5, 1))
    model.add_rows(1, 2)
    assert table.verticalHeader().count() == 22 and persistent.row() == 7
    assert table.verticalHeader().sectionSize(4) == 50
    model.drop_rows(0, 1)
    assert table.verticalHeader().count() == 21 and persistent.row() == 6
    model.setData(model.index(0, 0), "x")
    assert model.cells[(0, 0)] == "x"
    model.beginResetModel()
    model.rows = 5
    model.endResetModel()
    assert table.verticalHeader().count() == 5 and not persistent.isValid()
    assert table.verticalScrollBar().maximum() == 0


def test_selection_follows_row_removal(session):
    table = make(session)
    table.selectionModel().select(QItemSelection(table.model().index(2, 1), table.model().index(4, 2)),
                                  QItemSelectionModel.ClearAndSelect)
    table.model().drop_rows(0, 1)
    assert cells(table) == [(r, c) for r in (1, 2, 3) for c in (1, 2)]
    table.model().add_rows(0, 2)
    assert cells(table) == [(r, c) for r in (3, 4, 5) for c in (1, 2)]


def test_selection_model_commands(session):
    model = Grid()
    selection = QItemSelectionModel(model)
    selection.select(QItemSelection(model.index(0, 0), model.index(2, 2)), QItemSelectionModel.ClearAndSelect)
    selection.select(model.index(1, 1), QItemSelectionModel.Toggle)
    assert not selection.isSelected(model.index(1, 1)) and selection.isSelected(model.index(1, 2))
    selection.select(model.index(4, 3), QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
    assert selection.isRowSelected(4, QModelIndex()) and len(selection.selectedIndexes()) == 6
    assert selection.columnIntersectsSelection(3, QModelIndex())
    seen = []
    selection.selectionChanged.connect(lambda selected, deselected: seen.append((len(selected), len(deselected))))
    selection.clearSelection()
    assert seen and not selection.hasSelection()


def test_hidden_rows_are_skipped_by_the_keyboard(session):
    table = make(session)
    table.hideRow(2)
    session.click(*spot(table, 1, 1))
    session.key("ArrowDown", code="ArrowDown")
    assert table.currentIndex().row() == 3


def test_the_last_section_ends_at_the_edge_at_the_end_of_a_scroll_bar(session):
    table = make(session)
    for bar, header, extent in ((table.horizontalScrollBar(), table.horizontalHeader(), table.viewport().width()),
                                (table.verticalScrollBar(), table.verticalHeader(), table.viewport().height())):
        bar.setValue(bar.maximum())
        session.pump()
        assert header.offset() == header.length() - extent
        bar.setValue(bar.maximum() - 1)
        session.pump()
        assert header.offset() == header.sectionPosition(bar.maximum() - 1)