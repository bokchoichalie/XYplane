import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QItemSelection, QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog

from xyplane import xypfile
from xyplane.model import Book, Column, Sheet
from xyplane.ui.commands import CommandButton
from xyplane.ui.mainwindow import MainWindow
from xyplane.ui.sheet import HEADER_ROWS, UNIT_ROW, SheetEditor, install


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = MainWindow()
    install(w)
    w.show()
    yield w
    w.setWindowModified(False)
    w.close()


@pytest.fixture
def editor(window):
    node = window.new_item("book")
    window.close_item(node)
    node.sheets[0].columns = [
        Column("A", np.arange(1.0, 6.0), role="X"),
        Column("B", np.array([2.0, 4.0, 6.0, 8.0, 10.0])),
        Column("C", np.array(["a", "b", "c", "d", "e"])),
    ]
    widget = window.open_item(node)
    assert isinstance(widget, SheetEditor)
    return widget


def select(editor, top, left, bottom, right):
    m = editor.model
    sm = editor.view.selectionModel()
    sm.select(QItemSelection(m.index(top, left), m.index(bottom, right)), QItemSelectionModel.ClearAndSelect)
    sm.setCurrentIndex(m.index(top, left), QItemSelectionModel.NoUpdate)


def shown(window, button):
    window._toolbar.layout().activate()
    return button.isVisible()


def test_panel_ignores_signals_after_the_view_is_deleted(editor):
    import shiboken6
    panel = editor.panel
    shiboken6.delete(editor.view)
    panel.long_name.editingFinished.emit()
    panel.name.editingFinished.emit()


def data_row(i):
    return HEADER_ROWS + i


def test_install_registers_editor_commands_menu_toolbar(window):
    for command_id in ("data.add_sheet", "data.add_column", "data.insert_rows", "data.set_x", "data.set_y",
                       "data.set_z", "data.set_yerr", "data.set_label", "data.set_values", "data.recalculate"):
        assert command_id in window.commands
        assert window.commands.action(command_id) in window.menu("Data").actions()
    toolbar_actions = [b.defaultAction() for b in window.findChildren(type(window.add_to_toolbar("data.set_x")))]
    assert window.commands.action("data.set_z") in toolbar_actions
    assert not window.commands.action("data.set_x").isEnabled()
    node = window.new_item("book")
    editor = window.open_item(node)
    assert editor.editor_kind == "book"
    assert window.commands.action("data.set_x").isEnabled()


def test_book_opens_with_sheet_tabs_and_properties(window):
    window.new_item("book")
    editor = window.current_editor()
    assert editor.tabs.count() == 1 and editor.tabs.tabText(0) == "Sheet1"
    assert window._properties.widget is editor.panel
    window.new_item("note")
    assert window._properties.widget is not editor.panel


def test_edit_numeric_and_text_cells(editor):
    m = editor.model
    assert m.data(m.index(data_row(0), 0)) == "1"
    assert m.setData(m.index(data_row(1), 0), "2.5")
    assert editor.sheet.columns[0].values[1] == 2.5
    m.setData(m.index(data_row(0), 1), "")
    assert np.isnan(editor.sheet.columns[1].values[0])
    m.setData(m.index(data_row(0), 2), "a much longer text")
    assert editor.sheet.columns[2].values[0] == "a much longer text"
    # Text in a numeric column turns the column into text.
    m.setData(m.index(data_row(2), 1), "n/a")
    col_b = editor.sheet.columns[1]
    assert not col_b.is_numeric and col_b.values[2] == "n/a" and col_b.values[1] == "4"
    # Header rows.
    m.setData(m.index(0, 0), "Strain")
    m.setData(m.index(1, 0), "%")
    m.setData(m.index(2, 0), "note")
    c = editor.sheet.columns[0]
    assert (c.long_name, c.unit, c.comments) == ("Strain", "%", "note")
    assert editor.window.isWindowModified()


def test_formula_row_calculates_and_shows_errors(editor):
    m = editor.model
    m.setData(m.index(3, 1), "A * 2 + 1")
    b = editor.sheet.columns[1]
    assert np.allclose(b.values, [3, 5, 7, 9, 11])
    assert b.id not in editor.errors
    m.setData(m.index(1, 0), "x")
    # Editing a source cell recalculates the formula column.
    m.setData(m.index(data_row(0), 0), "10")
    assert b.values[0] == 21
    # Formula columns are locked for cell edits.
    assert not m.flags(m.index(data_row(0), 1)) & Qt.ItemIsEditable
    assert m.flags(m.index(3, 1)) & Qt.ItemIsEditable
    m.setData(m.index(data_row(0), 1), "999")
    assert b.values[0] == 21
    # Errors are reported per column.
    m.setData(m.index(3, 1), "nope(A)")
    assert editor.errors[b.id] == "unknown function"
    assert m.data(m.index(3, 1), Qt.ToolTipRole) == "unknown function"
    m.setData(m.index(3, 1), "B")
    assert editor.errors[b.id] == "circular reference"
    m.setData(m.index(3, 1), "")
    assert b.id not in editor.errors


def test_panel_error_line_shows_only_with_an_error(editor):
    m = editor.model
    b = editor.sheet.columns[1]
    editor.view.setCurrentIndex(m.index(data_row(0), 1))
    m.setData(m.index(3, 1), "nope(A)")
    editor.panel.update_from_editor()
    assert editor.panel.error.text() == "unknown function" and not editor.panel.error.isHidden()
    m.setData(m.index(3, 1), "")
    editor.panel.update_from_editor()
    assert b.id not in editor.errors and editor.panel.error.isHidden()


def test_formula_error_in_text_column_and_dependency(editor):
    m = editor.model
    m.setData(m.index(3, 1), "C + 1")
    assert "text" in editor.errors[editor.sheet.columns[1].id]


def test_undo_redo_cell_formula_and_columns(editor, window):
    m = editor.model
    stack = window.undo_stack
    original = editor.sheet.columns[0].values.copy()

    m.setData(m.index(data_row(0), 0), "99")
    assert editor.sheet.columns[0].values[0] == 99
    stack.undo()
    assert np.array_equal(editor.sheet.columns[0].values, original)
    stack.redo()
    assert editor.sheet.columns[0].values[0] == 99
    stack.undo()

    m.setData(m.index(3, 1), "A * 3")
    assert editor.sheet.columns[1].values[1] == 6
    stack.undo()
    assert editor.sheet.columns[1].formula == "" and editor.sheet.columns[1].values[1] == 4.0
    assert not editor.errors

    select(editor, 0, 1, 3, 1)
    assert editor.add_column()
    assert [c.name for c in editor.sheet.columns] == ["A", "B", "D", "C"]
    assert editor.model.columnCount() == 4
    stack.undo()
    assert [c.name for c in editor.sheet.columns] == ["A", "B", "C"] and editor.model.columnCount() == 3
    stack.redo()
    assert editor.model.columnCount() == 4

    select(editor, 0, 2, 0, 2)
    assert editor.delete_columns()
    assert [c.name for c in editor.sheet.columns] == ["A", "B", "C"]
    stack.undo()
    assert [c.name for c in editor.sheet.columns] == ["A", "B", "D", "C"]


def test_noop_edit_pushes_nothing(editor, window):
    count = window.undo_stack.count()
    editor.model.setData(editor.model.index(data_row(0), 0), "1")
    assert window.undo_stack.count() == count


def test_rows_insert_delete_paste_copy(editor, window):
    select(editor, data_row(1), 0, data_row(2), 0)
    assert editor.insert_rows()
    assert editor.row_count() == 7
    assert np.isnan(editor.sheet.columns[0].values[1]) and editor.sheet.columns[0].values[3] == 2
    assert editor.sheet.columns[2].values[1] == ""
    window.undo_stack.undo()
    assert editor.row_count() == 5

    select(editor, data_row(0), 0, data_row(1), 0)
    assert editor.delete_rows()
    assert list(editor.sheet.columns[0].values) == [3, 4, 5]

    window.undo_stack.undo()
    select(editor, data_row(3), 0, data_row(3), 0)
    assert editor.paste_text("7\t70\tx\ty\n8\t80\tz\tw\n")
    cols = editor.sheet.columns
    assert editor.row_count() == 5
    assert cols[0].values[3] == 7 and cols[0].values[4] == 8
    assert cols[1].values[3] == 70
    assert cols[2].values[3] == "x"
    # The fourth pasted value went into a new column.
    assert len(cols) == 4 and cols[3].values[3] == "y"
    assert len(cols[3].values) == editor.row_count()

    select(editor, data_row(0), 0, data_row(1), 1)
    text = editor.copy_selection()
    assert text == "1\t2\n2\t4"
    assert QApplication.clipboard().text() == text


def test_paste_into_header_rows_and_formula_row(editor):
    select(editor, 0, 0, 0, 0)
    editor.paste_text("Strain\nunit\ncomment\n=A * 2")
    c = editor.sheet.columns[0]
    assert (c.long_name, c.unit, c.comments, c.formula) == ("Strain", "unit", "comment", "A * 2")
    assert c.id in editor.errors  # refers to its own column


def test_clear_selection_and_cut(editor):
    select(editor, data_row(0), 0, data_row(1), 1)
    editor.cut_selection()
    assert np.isnan(editor.sheet.columns[0].values[:2]).all()
    assert QApplication.clipboard().text() == "1\t2\n2\t4"


def test_roles_and_properties_panel(editor, window):
    select(editor, 0, 1, 0, 1)
    assert editor.panel.name.text() == "B" and editor.panel.role.currentText() == "Y"
    window.commands.run("data.set_z")
    assert editor.sheet.columns[1].role == "Z"
    assert editor.panel.role.currentText() == "Z"
    window.undo_stack.undo()
    assert editor.sheet.columns[1].role == "Y"

    editor.panel.unit.setText("MPa")
    editor.panel.unit.edit.editingFinished.emit()
    assert editor.sheet.columns[1].unit == "MPa"
    editor.panel.name.setText("C")
    editor.panel.name.editingFinished.emit()
    assert editor.sheet.columns[1].name == "B"  # duplicate name rejected
    editor.panel.name.setText("Stress")
    editor.panel.name.editingFinished.emit()
    assert editor.sheet.columns[1].name == "Stress"
    editor.panel.format.setCurrentText("Text")
    editor.panel.format.activated.emit(1)
    assert not editor.sheet.columns[1].is_numeric
    editor.panel.format.setCurrentText("Number")
    editor.panel.format.activated.emit(0)
    assert editor.sheet.columns[1].is_numeric and editor.sheet.columns[1].values[0] == 2
    editor.panel.decimals.setCurrentText("2")
    editor.panel.decimals.activated.emit(3)
    assert editor.model.data(editor.model.index(data_row(0), 1)) == "2.00"


def test_decimals_live_on_the_column_and_undo(editor, window):
    select(editor, 0, 1, 0, 1)
    editor.panel.decimals.setCurrentText("2")
    editor.panel.decimals.activated.emit(3)
    assert editor.sheet.columns[1].decimals == 2
    assert editor.panel.decimals.currentText() == "2"
    window.undo_stack.undo()
    assert editor.sheet.columns[1].decimals is None
    assert editor.model.data(editor.model.index(data_row(0), 1)) == "2"
    assert editor.panel.decimals.currentText() == "Auto"
    window.undo_stack.redo()
    assert editor.model.data(editor.model.index(data_row(0), 1)) == "2.00"
    assert editor.set_decimals(1, 2) is False


def test_undo_refreshes_reopened_and_split_editors(editor, window):
    from xyplane.ui.sheet import refresh_book_editors

    book = editor.book
    editor.add_column()
    editor.add_sheet()
    window.close_item(book)
    reopened = window.open_item(book)
    assert reopened is not editor and reopened.tabs.count() == 2
    window.undo_stack.undo()  # drops the second sheet
    assert reopened.tabs.count() == 1
    assert reopened.model.shape == (reopened.model.rowCount(), reopened.model.columnCount())
    window.undo_stack.undo()  # drops the added column
    assert reopened.model.columnCount() == 3 == len(book.sheets[0].columns)
    window.undo_stack.redo()
    assert reopened.model.columnCount() == 4

    other = SheetEditor(book, window)
    window._tabs.addTab(other, "Second view")
    detached = window.detach_tab(reopened)
    assert detached.parent() is None
    assert set(window.all_editors("book")) == {other, reopened}
    book.sheets[0].columns.pop()
    refresh_book_editors(window, book)
    assert other.model.columnCount() == reopened.model.columnCount() == 3


def test_edit_in_one_editor_refreshes_the_other(editor, window):
    other = SheetEditor(editor.book, window)
    window._tabs.addTab(other, "Second view")
    editor.model.setData(editor.model.index(data_row(0), 0), "42")
    assert other.model.data(other.model.index(data_row(0), 0)) == "42"


def test_double_clicking_a_sheet_tab_renames_it(editor, window):
    from PySide6.QtTest import QTest

    editor.show()
    QApplication.processEvents()
    tab = editor.tabs._tabs[0]
    QTest.mouseDClick(tab, Qt.LeftButton)
    edit = editor.tabs.findChild(type(editor.panel.name))
    assert edit is not None and edit.text() == "Sheet1"
    edit.setText("Raw")
    edit.editingFinished.emit()
    assert editor.tabs.tabText(0) == "Raw"


def test_panel_title_names_the_column_and_its_path(editor):
    select(editor, 0, 1, 0, 1)
    panel = editor.panel
    assert panel.title.text() == "Column B"
    assert panel.path.text().startswith(f"{editor.book.name} › {editor.sheet.name}")
    assert not hasattr(panel, "sheet_name")


def test_sheet_tabs_add_rename_delete_undo(editor, window):
    assert editor.add_sheet()
    assert editor.tabs.count() == 2 and editor.sheet_index == 1 and editor.sheet.name == "Sheet2"
    assert editor.model.columnCount() == 2
    assert editor.rename_sheet(1, "Fit data")
    assert editor.tabs.tabText(1) == "Fit data"
    assert not editor.rename_sheet(1, "Sheet1")
    window.undo_stack.undo()
    assert editor.tabs.tabText(1) == "Sheet2"
    window.undo_stack.undo()
    assert editor.tabs.count() == 1 and editor.sheet_index == 0
    window.undo_stack.redo()
    editor.tabs.setCurrentIndex(0)
    assert editor.sheet.name == "Sheet1" and editor.model.columnCount() == 3
    assert editor.delete_sheet(0)
    assert editor.sheet.name == "Sheet2"
    assert not editor.delete_sheet(0)


def test_sheet_tab_fits_its_bold_name_and_keeps_its_width(editor, window):
    from PySide6.QtGui import QFontMetrics

    assert editor.add_sheet()
    QApplication.processEvents()
    for index in (0, 1):
        editor.tabs.setCurrentIndex(index)
        QApplication.processEvents()
        tab = editor.tabs._tabs[index]
        assert tab.isChecked()
        room = tab.width() - 2 * tab.look.pad - 2
        assert QFontMetrics(tab._text_font()).horizontalAdvance(tab.text()) <= room
    widths = [t.width() for t in editor.tabs._tabs]
    editor.tabs.setCurrentIndex(0)
    QApplication.processEvents()
    assert [t.width() for t in editor.tabs._tabs] == widths


def test_statistics_in_status_bar(editor, window):
    select(editor, data_row(0), 1, data_row(4), 1)
    stats = editor.selection_stats()
    assert stats["n"] == 5 and stats["mean"] == 6.0
    assert stats["sd"] == pytest.approx(np.std([2, 4, 6, 8, 10], ddof=1))
    assert editor.stats_text().startswith("Count: 5   Mean: 6   SD: 3.16228")
    assert editor.last_stats["n"] == 5
    # The editor sends no sticky message: the status bar label shows the statistics.
    assert window.statusBar().currentMessage() == ""
    # Text cells and header rows are not counted.
    select(editor, 0, 0, data_row(1), 2)
    assert editor.selection_stats()["n"] == 4
    select(editor, data_row(0), 2, data_row(0), 2)
    assert editor.selection_stats()["n"] == 0
    assert editor.stats_text() == "Count: 0"
    select(editor, data_row(0), 0, data_row(0), 0)
    assert np.isnan(editor.selection_stats()["sd"])
    assert editor.stats_text() == "Count: 1   Mean: 1"


def test_stats_clear_when_selection_goes_away(editor, window):
    seen = []
    editor.stats_changed.connect(seen.append)
    select(editor, data_row(0), 1, data_row(4), 1)
    assert editor.last_stats is not None
    editor.view.selectionModel().clearSelection()
    assert editor.last_stats is None and seen[-1] == {}
    # A pending large computation is cancelled by a cleared selection.
    editor._stats_timer.start()
    editor.view.selectionModel().clearSelection()
    editor._on_selection()
    assert not editor._stats_timer.isActive() and editor.last_stats is None
    select(editor, data_row(0), 1, data_row(4), 1)
    editor._reset_model(keep=False)
    assert editor.last_stats is None and seen[-1] == {}


def test_frozen_metadata_stays_editable_and_aligned_after_scrolling(editor, window, qapp):
    editor.sheet.columns = [Column(str(i), np.arange(200.0)) for i in range(24)]
    editor.after_restore()
    window.detach_tab(editor)
    qapp.processEvents()
    body, frozen = editor.view, editor.frozen
    body.scrollToBottom()
    body.horizontalScrollBar().setValue(350)
    assert body.rowAt(0) > HEADER_ROWS
    assert frozen.rowAt(0) == 0
    assert frozen.rowAt(frozen.viewport().height() - 1) == HEADER_ROWS - 1
    assert body.columnViewportPosition(8) == frozen.columnViewportPosition(8)
    assert body.viewport().mapToGlobal(body.visualRect(editor.model.index(199, 8)).topLeft()).x() == (
        frozen.viewport().mapToGlobal(frozen.visualRect(editor.model.index(0, 8)).topLeft()).x())
    frozen.setColumnWidth(8, 180)
    assert body.columnWidth(8) == 180
    body.setCurrentIndex(editor.model.index(199, 8))
    assert frozen.rowAt(0) == 0
    index = editor.model.index(0, 8)
    frozen.setCurrentIndex(index)
    assert editor.model.setData(index, "Temperature")
    assert editor.sheet.columns[8].long_name == "Temperature"
    window.undo_stack.undo()
    assert editor.sheet.columns[8].long_name == ""
    window.undo_stack.redo()
    assert editor.sheet.columns[8].long_name == "Temperature"
    editor.set_zoom(1.5)
    assert frozen.rowAt(frozen.viewport().height() - 1) == HEADER_ROWS - 1


def test_zoom_keeps_user_column_widths(editor):
    header = editor.view.horizontalHeader()
    header.resizeSection(1, 300)
    editor.set_zoom(2.0)
    assert header.sectionSize(1) == 600
    assert header.sectionSize(1) > header.sectionSize(0) == header.defaultSectionSize()
    editor.set_zoom(1.0)
    assert header.sectionSize(1) == 300


def test_unit_menu_converts_temperature_in_detached_sheet(editor, window, qapp, monkeypatch, tmp_path):
    column = editor.sheet.columns[0]
    column.unit = "°C"
    column.values = np.array([-40.0, 0.0, 100.0, np.nan])
    editor.after_restore()
    window.detach_tab(editor)
    index = editor.model.index(UNIT_ROW, 0)
    qapp.processEvents()
    rect = editor.frozen.visualRect(index)
    QTest.mouseClick(editor.frozen.viewport(), Qt.LeftButton, pos=QPoint(rect.right() - 4, rect.center().y()))
    menu = qapp.activePopupWidget()
    assert menu is not None
    temperature = next(action.menu() for action in menu.actions() if action.text() == "Temperature")
    monkeypatch.setattr(editor, "_confirm_unit_conversion", lambda *_: "convert")
    next(action for action in temperature.actions() if action.text() == "K").trigger()
    menu.close()
    assert column.unit == "K"
    assert column.values == pytest.approx([233.15, 273.15, 373.15, np.nan], nan_ok=True)
    window.undo_stack.undo()
    assert column.unit == "°C" and column.values[0] == -40
    window.undo_stack.redo()
    assert column.unit == "K" and column.values[0] == pytest.approx(233.15)
    path = tmp_path / "converted.xyp"
    assert window.save_project(path)
    assert window.open_project(path)
    reopened = window.project.root.children[0].children[0].sheets[0].columns[0]
    assert reopened.unit == "K" and reopened.values[1] == pytest.approx(273.15)


def test_unit_conversion_preserves_formula_and_supports_label_only(editor, window, monkeypatch):
    column = editor.sheet.columns[1]
    column.unit = "N"
    editor.model.setData(editor.model.index(3, 1), "A * 2000")
    index = editor.model.index(UNIT_ROW, 1)
    monkeypatch.setattr(editor, "_confirm_unit_conversion", lambda *_: "convert")
    assert editor.model.setData(index, "kN")
    assert column.values == pytest.approx([2, 4, 6, 8, 10])
    editor.model.setData(editor.model.index(data_row(0), 0), "8")
    assert column.values[0] == pytest.approx(16)
    monkeypatch.setattr(editor, "_confirm_unit_conversion", lambda *_: "label")
    assert editor.model.setData(index, "N")
    assert column.unit == "N" and column.values[0] == pytest.approx(16)
    window.undo_stack.undo()
    assert column.unit == "kN"


def test_different_quantity_requires_a_formula_for_a_new_column(editor, window, monkeypatch):
    source = editor.sheet.columns[0]
    source.unit = "N"
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: ("A / 2", True))
    assert editor.change_unit(0, "MPa")
    assert source.unit == "N" and source.values == pytest.approx([1, 2, 3, 4, 5])
    target = editor.sheet.columns[-1]
    assert target.unit == "MPa" and target.formula == "A / 2"
    assert target.values == pytest.approx([0.5, 1, 1.5, 2, 2.5])
    window.undo_stack.undo()
    assert len(editor.sheet.columns) == 3
    window.undo_stack.redo()
    assert editor.sheet.columns[-1] is target


def test_selected_columns(editor):
    book, sheet, cols = editor.selected_columns()
    assert book is editor.book and sheet is editor.sheet
    editor.view.clearSelection()
    editor.view.setCurrentIndex(editor.model.index(0, 0))
    editor.view.selectionModel().clearSelection()
    assert [c.name for c in editor.selected_columns()[2]] == ["A", "B", "C"]
    select(editor, data_row(1), 1, data_row(2), 2)
    assert [c.name for c in editor.selected_columns()[2]] == ["B", "C"]
    editor.view.selectColumn(0)
    assert [c.name for c in editor.selected_columns()[2]] == ["A"]
    assert editor.selected_columns()[2][0] is editor.sheet.columns[0]


def test_roundtrip_through_xyp(window, tmp_path):
    node = window.new_item("book")
    window.close_item(node)
    node.sheets[0].columns = [Column("A", np.arange(1.0, 21.0), role="X"), Column("B", np.arange(20.0)),
                              Column("C", np.array(["x"] * 20), role="Label")]
    editor = window.open_item(node)
    editor.model.setData(editor.model.index(3, 1), "A ^ 2")
    editor.model.setData(editor.model.index(0, 0), "Strain")
    editor.add_sheet()
    path = tmp_path / "book.xyp"
    assert window.save_project(path)
    loaded = xypfile.load(path)
    book = loaded.root.children[0].children[0]
    assert isinstance(book, Book) and [s.name for s in book.sheets] == ["Sheet1", "Sheet2"]
    a, b, c = book.sheets[0].columns
    assert a.long_name == "Strain" and b.formula == "A ^ 2" and c.role == "Label"
    assert np.allclose(b.values, np.arange(1.0, 21.0) ** 2)

    assert window.open_project(path)
    reopened = window.open_item(window.project.root.children[0].children[0])
    assert isinstance(reopened, SheetEditor)
    assert reopened.tabs.count() == 2
    assert reopened.model.data(reopened.model.index(data_row(2), 1)) == "9"
    assert not reopened.errors


def test_empty_book_gets_a_sheet(window):
    node = window.new_item("book")
    window.close_item(node)
    node.sheets.clear()
    editor = window.open_item(node)
    assert len(node.sheets) == 1 and editor.model.columnCount() == 2
    assert isinstance(node.sheets[0], Sheet)


def test_book_toolbar_buttons_show_only_on_book_tabs(window):
    button = next(b for b in window.findChildren(CommandButton)
                  if b.defaultAction() is window.commands.action("data.set_z"))
    assert not shown(window, button)
    node = window.new_item("book")
    assert shown(window, button)
    window.new_item("note")
    assert not shown(window, button)
    window.open_item(node)
    assert shown(window, button)


def test_closing_a_book_tab_keeps_properties_of_the_other(window):
    first = window.new_item("book")
    second = window.new_item("book")
    ed_first, ed_second = window._open[first.id], window._open[second.id]
    assert window._properties.widget is ed_second.panel
    window.close_item(second)
    assert window._properties.widget is ed_first.panel


def test_snapshot_book_keeps_units_and_restores_them(window):
    from xyplane.ui.sheet import restore_book, snapshot_book

    book = Book("B", [Sheet("S", [Column("A", np.array([1.0, 2.0]), unit="s", long_name="Time")])])
    snap = snapshot_book(book)
    col = book.sheets[0].columns[0]
    col.unit, col.values, book.sheets[0].name = "ms", np.array([9.0]), "T"
    restore_book(book, snap)
    assert (col.unit, col.long_name, list(col.values), book.sheets[0].name) == ("s", "Time", [1.0, 2.0], "S")


def test_plain_sheet_has_no_source_line(editor):
    assert editor.source_bar.isHidden()


def test_snapshot_book_keeps_the_origin_of_a_result_sheet(window):
    from xyplane.ui.sheet import restore_book, snapshot_book

    sheet = Sheet("S", [Column("A", np.array([1.0]))])
    sheet.origin = {"owner": "g", "record": "r"}
    book = Book("B", [sheet])
    snap = snapshot_book(book)
    sheet.origin = None
    restore_book(book, snap)
    assert sheet.origin == {"owner": "g", "record": "r"}
    sheet.origin = {"owner": "x", "record": "y"}
    assert snap[0][3] == {"owner": "g", "record": "r"}


def test_new_book_shows_editable_blank_rows_below_headers(window):
    from xyplane.ui.sheet import MIN_DATA_ROWS

    book = window.new_item("book")
    editor = window._open[book.id]
    assert editor.row_count() == 0
    assert editor.model.rowCount() == HEADER_ROWS + MIN_DATA_ROWS
    assert editor.model.headerData(HEADER_ROWS, Qt.Vertical) == "1"
    # Committing an empty string on a virtual blank row does not grow data or dirty the project.
    window.mark_modified(False)
    assert not editor.model.setData(editor.model.index(HEADER_ROWS, 0), "")
    assert editor.row_count() == 0 and len(editor.sheet.columns[0].values) == 0
    assert not window.isWindowModified()
    # Typing a value in row 1 commits data and supports Undo/Redo.
    assert editor.model.setData(editor.model.index(HEADER_ROWS, 0), "12.5")
    assert list(editor.sheet.columns[0].values) == [12.5]
    assert editor.row_count() == 1
    window.undo_stack.undo()
    assert editor.row_count() == 0 and len(editor.sheet.columns[0].values) == 0
    window.undo_stack.redo()
    assert list(editor.sheet.columns[0].values) == [12.5]


def test_column_panel_formula_role_buttons_and_statistics(window):
    book = Book("B", [Sheet("S", [
        Column("A", np.array([1.0, 2.0, 3.0, 4.0]), role="X"),
        Column("B", np.array([10.0, 20.0, 30.0, 40.0]), role="Y"),
    ])])
    window.add_nodes(None, [book])
    editor = window.open_item(book)
    editor.view.setCurrentIndex(editor.model.index(HEADER_ROWS, 1))
    panel = editor.panel

    assert panel.stat_n.text() == "4"
    assert panel.stat_mean.text() == "25"
    assert panel.stat_min.text() == "10"
    assert panel.stat_max.text() == "40"
    assert panel.role.currentText() == "Y"

    panel.role.setCurrentText("Z")
    panel.role.activated.emit(2)
    assert editor.sheet.columns[1].role == "Z"
    assert panel.role.currentText() == "Z"

    panel.formula.setText("A * 2")
    panel.formula.editingFinished.emit()
    assert editor.sheet.columns[1].formula == "A * 2"
    assert list(editor.sheet.columns[1].values) == [2.0, 4.0, 6.0, 8.0]
    assert panel.stat_mean.text() == "5"
