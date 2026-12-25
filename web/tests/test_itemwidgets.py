"""List, tree and table widgets: items, signals, selection by mouse and keyboard, expansion, editing, scrolling."""

from PySide6.QtCore import QMimeData, QPoint, QSize, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QAbstractItemView, QLabel, QListWidget, QListWidgetItem, QStyle, QStyleOptionViewItem, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem,
)

SHIFT, CTRL = 1, 2


def where(view, rect, dx=5, dy=5):
    point = view.viewport().mapToGlobal(QPoint(rect.x() + dx, rect.y() + dy))
    return point.x(), point.y()


def make_list(session, count=6):
    view = QListWidget()
    for number in range(count):
        view.addItem("item %d" % number)
    view.resize(200, 160)
    view.show()
    session.pump()
    return view


def make_tree(session):
    tree = QTreeWidget()
    tree.setHeaderHidden(True)
    for number in range(3):
        top = QTreeWidgetItem(["top %d" % number])
        tree.addTopLevelItem(top)
        for child in range(2):
            QTreeWidgetItem(top, ["child %d.%d" % (number, child)])
    tree.resize(220, 200)
    tree.show()
    session.pump()
    return tree


def test_list_items_and_signals(session):
    view = make_list(session)
    events = []
    view.currentItemChanged.connect(lambda cur, prev: events.append(("item", cur and cur.text(), prev and prev.text())))
    view.currentRowChanged.connect(lambda row: events.append(("row", row)))
    view.itemSelectionChanged.connect(lambda: events.append("selection"))
    view.setCurrentRow(2)
    assert events == ["selection", ("item", "item 2", None), ("row", 2)]
    assert view.currentItem().text() == "item 2" and view.currentRow() == 2
    assert [i.text() for i in view.selectedItems()] == ["item 2"]
    view.item(2).setText("renamed")
    assert view.item(2).text() == "renamed"
    assert view.findItems("renam", Qt.MatchContains)[0] is view.item(2)
    taken = view.takeItem(2)
    assert taken.text() == "renamed" and view.count() == 5
    view.clear()
    assert view.count() == 0 and view.currentItem() is None


def test_list_click_and_keys_move_current(session):
    view = make_list(session)
    session.click(*where(view, view.visualItemRect(view.item(1))))
    session.pump()
    assert view.currentRow() == 1 and view.item(1).isSelected()
    session.key("ArrowDown", code="ArrowDown")
    session.key("ArrowDown", code="ArrowDown")
    assert view.currentRow() == 3
    session.key("End", code="End")
    assert view.currentRow() == 5
    session.key("Home", code="Home")
    assert view.currentRow() == 0


def test_list_extended_selection_with_modifiers(session):
    view = make_list(session)
    view.setSelectionMode(QAbstractItemView.ExtendedSelection)
    session.click(*where(view, view.visualItemRect(view.item(1))))
    session.click(*where(view, view.visualItemRect(view.item(4))), mods=SHIFT)
    session.pump()
    assert [i.text() for i in view.selectedItems()] == ["item 1", "item 2", "item 3", "item 4"]
    session.advance(600)
    session.click(*where(view, view.visualItemRect(view.item(2))), mods=CTRL)
    session.pump()
    assert [i.text() for i in view.selectedItems()] == ["item 1", "item 3", "item 4"]


def test_list_check_boxes_emit_item_changed(session):
    view = QListWidget()
    item = QListWidgetItem("a")
    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
    item.setCheckState(Qt.Unchecked)
    view.addItem(item)
    view.resize(160, 80)
    view.show()
    session.pump()
    seen = []
    view.itemChanged.connect(lambda i: seen.append(i.checkState()))
    session.click(*where(view, view.visualItemRect(item), 12, 12))
    session.pump()
    assert seen and item.checkState() == Qt.Checked


def test_list_size_hint_and_geometry(session):
    view = QListWidget()
    first = QListWidgetItem("tall")
    first.setSizeHint(QSize(0, 32))
    view.addItem(first)
    view.addItem("plain")
    view.resize(200, 120)
    view.show()
    session.pump()
    assert view.visualItemRect(first).height() == 32
    assert view.visualItemRect(view.item(1)).y() == 32
    assert view.itemAt(QPoint(10, 40)) is view.item(1)


def test_list_scrolls_to_item_and_moves_item_widgets(session):
    view = make_list(session, 30)
    label = QLabel("w")
    view.setItemWidget(view.item(20), label)
    session.pump()
    view.scrollToItem(view.item(20))
    session.pump()
    rect = view.visualItemRect(view.item(20))
    assert 0 <= rect.y() < view.viewport().height()
    assert view.verticalScrollBar().value() > 0
    assert label.geometry().y() == rect.y()
    assert view.itemWidget(view.item(20)) is label


def test_list_removing_the_current_item_moves_current(session):
    view = make_list(session)
    view.setCurrentRow(2)
    view.takeItem(2)
    assert view.currentRow() == 1 and view.currentItem().text() == "item 1"


def test_list_editing_by_double_click(session):
    view = make_list(session)
    item = view.item(1)
    item.setFlags(item.flags() | Qt.ItemIsEditable)
    session.double_click(*where(view, view.visualItemRect(item)))
    session.pump()
    session.type("new")
    session.key("Enter", code="Enter")
    session.pump()
    assert item.text().endswith("new") or item.text() == "new"


def test_tree_structure_and_expansion_signals(session):
    tree = make_tree(session)
    seen = []
    tree.itemExpanded.connect(lambda i: seen.append(("exp", i.text(0))))
    tree.itemCollapsed.connect(lambda i: seen.append(("col", i.text(0))))
    top = tree.topLevelItem(0)
    assert tree.topLevelItemCount() == 3 and top.childCount() == 2 and not top.isExpanded()
    top.setExpanded(True)
    top.setExpanded(True)
    top.setExpanded(False)
    tree.expandItem(tree.topLevelItem(1))
    assert seen == [("exp", "top 0"), ("col", "top 0"), ("exp", "top 1")]
    assert tree.visualItemRect(tree.topLevelItem(1).child(0)).height() > 0
    assert tree.visualItemRect(top.child(0)).isNull()


def test_tree_click_arrow_and_double_click_toggle(session):
    tree = make_tree(session)
    top = tree.topLevelItem(0)
    rect = tree.visualItemRect(top)
    session.click(*where(tree, rect, -8, 10))
    session.pump()
    assert top.isExpanded()
    session.click(*where(tree, rect, -8, 10))
    session.pump()
    assert not top.isExpanded()
    session.advance(600)
    session.double_click(*where(tree, rect, 20, 10))
    session.pump()
    assert top.isExpanded()


def test_tree_keyboard_navigation(session):
    tree = make_tree(session)
    tree.setCurrentItem(tree.topLevelItem(0))
    session.click(*where(tree, tree.visualItemRect(tree.topLevelItem(0))))
    session.key("ArrowRight", code="ArrowRight")
    assert tree.topLevelItem(0).isExpanded()
    session.key("ArrowRight", code="ArrowRight")
    assert tree.currentItem() is tree.topLevelItem(0).child(0)
    session.key("ArrowLeft", code="ArrowLeft")
    assert tree.currentItem() is tree.topLevelItem(0)
    session.key("ArrowLeft", code="ArrowLeft")
    assert not tree.topLevelItem(0).isExpanded()
    session.key("ArrowDown", code="ArrowDown")
    assert tree.currentItem() is tree.topLevelItem(1)


def test_tree_current_and_selection_signals(session):
    tree = make_tree(session)
    events = []
    tree.currentItemChanged.connect(lambda cur, prev: events.append((cur and cur.text(0), prev and prev.text(0))))
    tree.itemSelectionChanged.connect(lambda: events.append("sel"))
    tree.itemClicked.connect(lambda i, c: events.append(("click", i.text(0), c)))
    first = tree.topLevelItem(0)
    session.click(*where(tree, tree.visualItemRect(first)))
    session.pump()
    assert events[:2] == [("top 0", None), "sel"] and ("click", "top 0", 0) in events
    assert tree.selectedItems() == [first] and first.isSelected()


def test_tree_hidden_and_removed_items(session):
    tree = make_tree(session)
    top = tree.topLevelItem(1)
    top.setHidden(True)
    assert tree.itemBelow(tree.topLevelItem(0)) is tree.topLevelItem(2)
    top.setHidden(False)
    assert tree.itemBelow(tree.topLevelItem(0)) is top
    tree.setCurrentItem(top)
    tree.takeTopLevelItem(1)
    assert tree.topLevelItemCount() == 2 and tree.currentItem() is tree.topLevelItem(0)


def test_tree_item_changes_and_check_state_signal(session):
    tree = QTreeWidget()
    tree.setColumnCount(2)
    item = QTreeWidgetItem(["a", "b"])
    tree.addTopLevelItem(item)
    seen = []
    tree.itemChanged.connect(lambda i, c: seen.append((i.text(0), c)))
    item.setText(1, "c")
    item.setCheckState(0, Qt.Checked) if item.flags() & Qt.ItemIsUserCheckable else None
    assert seen[0] == ("a", 1)
    assert tree.columnCount() == 2 and tree.findItems("a", Qt.MatchExactly)[0] is item


class DropCounter(QTreeWidget):
    drops = 0

    def dropEvent(self, event):
        self.drops += 1
        event.acceptProposedAction()


def test_tree_drag_does_not_remove_rows_after_move(session):
    tree = DropCounter()
    for number in range(3):
        QTreeWidgetItem(tree, ["top %d" % number])
    tree.setHeaderHidden(True)
    tree.resize(220, 200)
    tree.show()
    session.pump()
    tree.setDragEnabled(True)
    tree.setDragDropMode(QAbstractItemView.DragDrop)
    tree.setDefaultDropAction(Qt.MoveAction)
    first = tree.topLevelItem(0)
    rect = tree.visualItemRect(first)
    x1, y1 = where(tree, rect)
    x2, y2 = where(tree, tree.visualItemRect(tree.topLevelItem(2)), 5, 20)
    session.move(x1, y1)
    session.mouse("down", x1, y1)
    # The drag runs its own loop inside the first move, so every later event is queued before it.
    for step in range(1, 7):
        x, y = round(x1 + (x2 - x1) * step / 6), round(y1 + (y2 - y1) * step / 6)
        session.host.push({"e": "mouse", "type": "move", "x": x, "y": y, "b": 0, "bs": 1, "m": 0})
    session.host.push({"e": "mouse", "type": "up", "x": x2, "y": y2, "b": 1, "bs": 0, "m": 0})
    session.mouse("move", x1, y1 + 8, 0)
    session.advance(100)
    assert tree.drops == 1
    assert tree.topLevelItemCount() == 3


def test_table_items_and_signals(session):
    table = QTableWidget(3, 2)
    table.resize(260, 140)
    table.show()
    session.pump()
    seen = []
    table.cellChanged.connect(lambda r, c: seen.append((r, c)))
    table.itemChanged.connect(lambda i: seen.append(i.text()))
    table.setItem(1, 1, QTableWidgetItem("x"))
    table.item(1, 1).setText("y")
    assert (1, 1) in seen and "y" in seen
    assert table.rowCount() == 3 and table.columnCount() == 2
    table.setHorizontalHeaderLabels(["A", "B"])
    assert table.horizontalHeaderItem(1).text() == "B"
    table.setRowCount(5)
    table.setColumnCount(4)
    assert table.rowCount() == 5 and table.columnCount() == 4
    table.clear()
    assert table.item(1, 1) is None


def test_table_selection_and_current(session):
    table = QTableWidget(4, 3)
    for row in range(4):
        for column in range(3):
            table.setItem(row, column, QTableWidgetItem("%d%d" % (row, column)))
    table.resize(300, 160)
    table.show()
    session.pump()
    seen = []
    table.currentCellChanged.connect(lambda r, c, pr, pc: seen.append((r, c, pr, pc)))
    session.click(*where(table, table.visualItemRect(table.item(1, 1))))
    session.pump()
    assert table.currentRow() == 1 and table.currentColumn() == 1 and seen[-1][:2] == (1, 1)
    assert [i.text() for i in table.selectedItems()] == ["11"]
    session.click(*where(table, table.visualItemRect(table.item(2, 2))), mods=SHIFT)
    session.pump()
    ranges = table.selectedRanges()
    assert len(ranges) == 1 and (ranges[0].topRow(), ranges[0].leftColumn()) == (1, 1)
    assert (ranges[0].bottomRow(), ranges[0].rightColumn()) == (2, 2)


def test_table_without_edit_triggers_and_selection(session):
    table = QTableWidget(2, 2)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.NoSelection)
    table.setItem(0, 0, QTableWidgetItem("a"))
    table.resize(200, 100)
    table.show()
    session.pump()
    session.double_click(*where(table, table.visualItemRect(table.item(0, 0))))
    session.pump()
    assert table.selectedItems() == [] and table.item(0, 0).text() == "a"
    assert table.state() != QAbstractItemView.EditingState


def _item_option(view):
    option = QStyleOptionViewItem()
    view.initViewItemOption(option)
    return option


def test_the_option_of_a_view_leaves_focus_to_the_item_that_has_it(session):
    tree, other = make_tree(session), make_list(session)
    tree.activateWindow()
    tree.setFocus()
    session.pump()
    assert tree.hasFocus()
    assert not _item_option(tree).state & QStyle.State_HasFocus
    assert _item_option(tree).state & QStyle.State_Active
    other.activateWindow()
    other.setFocus()
    session.pump()
    assert not _item_option(tree).state & QStyle.State_Active


def _focus_frames(tree):
    tree.setCurrentItem(tree.topLevelItem(1))
    tree.activateWindow()
    tree.setFocus()
    color = tree.palette().color(QPalette.Highlight).darker(125).name().lower()
    return str(tree.viewport()._render()).lower().count(color)


def test_only_the_current_item_of_a_focused_view_gets_the_focus_frame(session):
    tree = make_tree(session)
    session.pump()
    assert _focus_frames(tree) == 1


def test_a_sheet_that_sets_the_outline_draws_no_focus_frame(session):
    tree = make_tree(session)
    tree.setStyleSheet("QTreeWidget { outline: 0; }")
    session.pump()
    assert _focus_frames(tree) == 0


def test_the_font_of_an_item_changes_only_what_was_set_on_it(session):
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QTableWidget, QTableWidgetItem
    table = QTableWidget(1, 1)
    table.setFont(QFont("Consolas", 10))
    item = QTableWidgetItem("Time")
    font = item.font()
    font.setBold(True)
    item.setFont(font)
    table.setItem(0, 0, item)
    table.show()
    session.pump()
    option = QStyleOptionViewItem()
    table.initViewItemOption(option)
    table.itemDelegate().initStyleOption(option, table.model().index(0, 0))
    assert (option.font.family(), option.font.pointSizeF(), option.font.bold()) == ("Consolas", 10.0, True)