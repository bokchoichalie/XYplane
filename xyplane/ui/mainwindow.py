import copy
import logging
import re
import sys
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import (
    QEvent, QMimeData, QObject, QPoint, QPointF, QProcess, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor, QCursor, QDesktopServices, QDrag, QFont, QFontMetrics, QGuiApplication, QIcon, QMouseEvent,
    QPainter, QPainterPath, QPen,
    QPixmap, QUndoCommand, QUndoStack,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMenu, QMenuBar,
    QMessageBox, QPushButton, QSizePolicy, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTabBar, QTabWidget, QToolBar, QToolTip, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from shiboken6 import isValid

from xyplane import __version__, crashlog, filelock, prefs, recovery, updater, xypfile
from xyplane.model import Board, Book, Column, Folder, Graph, Note, Project, Sheet, keep_items_in_folders
from xyplane.ui import kit, statusbar, theme
from xyplane.ui.commands import (
    Command, CommandButton, CommandPalette, CommandRegistry, TipButton, is_delete_key, shortcut_text,
)
from xyplane.ui.kit import KitButton
from xyplane.ui.statusbar import StatusBar

log = logging.getLogger(__name__)

EDITOR_KINDS = ("book", "graph", "board", "note")
NODE_MIME = "application/x-xyplane-node"
MENU_NAMES = ("File", "Data", "Plot", "Analyze", "Statistics", "DOE", "Reliability", "Help")
FILE_FILTER = "XYplane project (*.xyp)"
STATUS_BAR_HEIGHT = 24
BACKUP_DELAY_MS = 10_000
QWIDGETSIZE_MAX = 16777215
BADGE_PX = 16
BADGE_GAP_PX = 4
TREE_INDENT_PX = 8
OVERVIEW_ON_BG = theme.OVERVIEW_ON_BG
OVERVIEW_ON_BORDER = theme.OVERVIEW_ON_BORDER

# kind -> (class, tree icon, label used in names and menus)
_KINDS = {
    "folder": (Folder, "Folder", "Folder"),
    "book": (Book, "Book", "Book"),
    "graph": (Graph, "Graph", "Graph"),
    "board": (Board, "Board", "Board"),
    "note": (Note, "Note", "Note"),
}

COPYRIGHT = "Copyright (C) 2026 bokchoichalie"
NEW_FLAG = "--new"


def _disk_stamp(path):
    """(mtime_ns, size) of a file, or None when it does not exist. A change of it means another program wrote the file."""
    try:
        st = Path(path).stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def new_instance_command():
    """The program and arguments that start another XYplane with the starter project."""
    if getattr(sys, "frozen", False):
        return sys.executable, [NEW_FLAG]
    exe = Path(sys.executable)
    # python.exe would open a console window next to the program.
    windowed = exe.with_name("pythonw.exe")
    return str(windowed if windowed.is_file() else exe), ["-m", "xyplane", NEW_FLAG]


def about_text():
    place = "in the disk image and in the app's Contents/Resources folder" if sys.platform == "darwin" \
        else "next to the program"
    # GPL-3.0 section 5(d): an interactive program shows the copyright, the license and the absence of warranty.
    return (f"{theme.APP_NAME} {__version__}\nScientific graphing & analysis\n\n{COPYRIGHT}\n\n"
            "This program is free software: you can redistribute it and/or modify it under the terms of the "
            "GNU General Public License as published by the Free Software Foundation, either version 3 of the "
            "License, or (at your option) any later version.\n\n"
            "This program is distributed WITHOUT ANY WARRANTY. See LICENSE.txt and THIRD_PARTY_NOTICES.txt "
            f"{place} for details.")


def kind_of(node):
    for kind, (cls, _, _) in _KINDS.items():
        if isinstance(node, cls):
            return kind
    raise TypeError(f"not a project item: {type(node).__name__}")


def _escape_pressed():
    """Whether Esc was pressed since the last call. The drag loop of the system takes the key event away from Qt,
    so the key state is read from the system. Other platforms report False."""
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8001)


def tab_drag_cancelled(escape_pressed, buttons):
    """Whether a tab drag that ended without a drop was cancelled: Esc was pressed, or the left button is still
    down (a release ends a drag by a drop)."""
    return bool(escape_pressed) or bool(buttons & Qt.LeftButton)


def iter_nodes(folder):
    for child in folder.children:
        yield child
        if isinstance(child, Folder):
            yield from iter_nodes(child)


def result_parents(root):
    """{id of a result graph: the graph whose analysis made it}, for result graphs still in the project."""
    graphs = {n.id: n for n in iter_nodes(root) if isinstance(n, Graph)}
    parents = {}
    for graph in graphs.values():
        for record in graph.settings.get("analyses", []):
            child = (record.get("outputs") or {}).get("graph")
            if child in graphs and child != graph.id:
                parents.setdefault(child, graph)
    # A loop can only come from a hand-edited file; its graphs stay in their folder.
    for child in list(parents):
        seen, walk = {child}, parents.get(child)
        while walk is not None and walk.id not in seen:
            seen.add(walk.id)
            walk = parents.get(walk.id)
        if walk is not None:
            parents.pop(child, None)
    return parents


def draw_badge(p, rect, badge):
    """A board number square: `badge` is (number, selected)."""
    number, selected = badge
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.ORANGE if selected else theme.ACCENT))
    p.drawRect(rect)
    font = QFont(p.font())
    font.setBold(True)
    font.setPixelSize(10 if number < 100 else 8)
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(rect, Qt.AlignCenter, str(number))
    p.restore()


def _make_node(kind, name):
    if kind == "book":
        return Book(name, [Sheet("Sheet1", [Column("A", role="X"), Column("B")])])
    if kind == "graph":
        font = prefs.default_font()
        return Graph(name, {"text": {"family": font}} if font != "Arial" else {})
    return _KINDS[kind][0](name)


def _clone_node(node, name=None):
    """Deep-copy a project node with fresh IDs and copied column arrays."""
    label = node.name if name is None else name
    if isinstance(node, Folder):
        return Folder(label, [_clone_node(child) for child in node.children])
    if isinstance(node, Book):
        sheets = []
        for s in node.sheets:
            cols = [
                Column(c.name, c.values.copy(), long_name=c.long_name, unit=c.unit, role=c.role,
                       comments=c.comments, formula=c.formula, decimals=c.decimals)
                for c in s.columns
            ]
            sheets.append(Sheet(s.name, cols))
        return Book(label, sheets, meta=copy.deepcopy(node.meta))
    if isinstance(node, Graph):
        return Graph(label, copy.deepcopy(node.settings))
    if isinstance(node, Board):
        return Board(label, copy.deepcopy(node.settings))
    if isinstance(node, Note):
        return Note(label, node.text)
    raise TypeError(f"not a project item: {type(node).__name__}")


_LOOKS = {}


def _toolbar_looks():
    """The kit looks of the toolbar buttons. Read from kit parts, so the toolbar follows the kit. Built on first
    use because a widget needs a QApplication."""
    if not _LOOKS:
        _LOOKS["icon"] = kit.toolbar_button("").look
        _LOOKS["text"] = kit.tool_text_button("").look
        _LOOKS["overview"] = kit.overview_toggle().look
        _LOOKS["history"] = kit.icon_button("", size=24, icon_size=18).look
    return _LOOKS


class _KitCommandButton(CommandButton):
    """A command button that the kit paints. It is still a CommandButton: it follows its action (icon, enabled,
    checked) and shows the command tip. A button with text beside the icon takes the boxed look and grows with
    its text, which keeps a fixed width that is too small from cutting the label.

    It takes the painting and sizing of KitButton as plain functions. A class with both bases crashes Shiboken
    when it paints."""

    look = KitButton.look
    set_look = KitButton.set_look
    sizeHint = KitButton.sizeHint
    minimumSizeHint = KitButton.minimumSizeHint
    paintEvent = KitButton.paintEvent
    _weight = KitButton._weight
    _text_font = KitButton._text_font
    _has_icon = KitButton._has_icon
    _content_width = KitButton._content_width
    _background = KitButton._background
    _border = KitButton._border
    _foreground = KitButton._foreground
    _paint_box = KitButton._paint_box
    _paint_content = KitButton._paint_content

    def __init__(self, registry, command_id, history=False, parent=None):
        size = 24 if history else 32
        looks = _toolbar_looks()
        super().__init__(registry, command_id, size, looks["history" if history else "icon"].icon, parent)
        self._look = looks["history" if history else "icon"]
        self._min_width = 0
        self._shrink = False
        self._height = size
        self._size = size
        self.setMinimumSize(0, 0)
        self.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        self.setFixedSize(size, size)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def _labeled(self):
        return self.toolButtonStyle() == Qt.ToolButtonTextBesideIcon

    def text(self):
        return super().text() if self._labeled() else ""

    def setToolButtonStyle(self, style):
        super().setToolButtonStyle(style)
        if not hasattr(self, "_size"):
            return
        if self._labeled():
            self.set_look(_toolbar_looks()["text"])
            self.setMinimumWidth(0)
            self.setMaximumWidth(QWIDGETSIZE_MAX)
        else:
            self.set_look(_toolbar_looks()["icon"])
            super().setFixedWidth(self._size)

    def setFixedWidth(self, width):
        if self._labeled():
            width = max(width, self.sizeHint().width())
        super().setFixedWidth(width)


class _SearchBox(QPushButton):
    """The command search box of the menu row: icon, text and the shortcut chip, with the 6 px gaps of the design."""

    def __init__(self, text, shortcut, parent=None):
        super().__init__(parent)
        self.setObjectName("SearchButton")
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName(text)
        # The global rule sets a min width of 260 px on the content box, which adds 18 px of padding and border.
        self.setStyleSheet("QPushButton#SearchButton { min-width: 262px; max-width: 262px; }")
        self.setFixedSize(280, 22)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 8, 0)
        row.setSpacing(6)
        icon = QLabel()
        icon.setPixmap(theme.icon("Command_Search").pixmap(16, 16))
        self.label = QLabel(text)
        chip = QLabel(shortcut)
        chip.setStyleSheet(
            f"border: 1px solid {theme.LINE2}; border-radius: 3px; padding: 0 4px;"
            f" background: {theme.WORK}; font-size: 11px; color: {theme.TEXT2};")
        self.label.setStyleSheet(f"color: {theme.TEXT2};")
        for part in (icon, self.label, chip):
            part.setAttribute(Qt.WA_TransparentForMouseEvents)
        icon.setStyleSheet("background: transparent;")
        row.addWidget(icon)
        row.addWidget(self.label, 1)
        row.addWidget(chip)



class _Panel(QWidget):
    """A titled side panel: a 32 px header row over a body."""

    def __init__(self, title, parent=None, margins=(12, 8), foldable=False):
        super().__init__(parent)
        self.setObjectName("Panel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = kit.PanelHeader(title, foldable=foldable, left=margins[0], right=margins[1])
        self.title = self.header.title
        outer.addWidget(self.header)
        self._outer = outer
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        outer.addLayout(self.body, 1)


class _RenameDelegate(QStyledItemDelegate):
    """Hands the typed name to the window instead of writing the row, so the rename is one undo step and an
    empty name leaves the row as it was."""

    def setModelData(self, editor, model, index):
        tree = self.parent()
        tree.renamed.emit(tree.itemFromIndex(index).data(0, Qt.UserRole), editor.text())

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        tree = self.parent()
        item = tree.itemFromIndex(index)
        if not getattr(tree, "_measuring", False) and tree.arrow_after_name(item):
            option.text = tree.shown_name(item)

    def eventFilter(self, editor, event):
        # Opening an item can move window activation for a moment; the name field stays open through it and
        # gets the focus back with the window.
        if event.type() == QEvent.FocusOut and event.reason() == Qt.ActiveWindowFocusReason:
            return False
        return super().eventFilter(editor, event)


class _ProjectTree(QTreeWidget):
    """The project tree. Items can be dragged out, or onto a folder to move them there; the mime data lists the
    ids of the dragged nodes."""

    delete_requested = Signal()
    nodes_dropped = Signal(list, object)
    rename_requested = Signal()
    empty_clicked = Signal()
    renamed = Signal(object, str)

    LINK_GAP = 4.5
    WORK_DOT = 3
    BRANCH_GAP = 7
    NAME_ARROW_GAP = 8
    NAME_ARROW_WIDTH = 8

    def __init__(self):
        super().__init__()
        # The rows start 8 px in, so the fold arrow of the top row fits left of its icon with the narrow indent.
        self.setObjectName("ProjectTree")
        self.setItemDelegate(_RenameDelegate(self))
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        # The folder that takes the drop is outlined instead of the line drawn between rows.
        self.setDropIndicatorShown(False)
        self._drop_row = None
        # The design pads the list 6 px above and below the rows.
        self.setViewportMargins(0, 6, 0, 6)
        self.items_by_id = {}
        self.work_folder_id = None
        self.links = []
        self.badges = {}

    def set_marks(self, work_folder_id, links):
        """Mark the working folder and draw a bracket from each (node id, linked ids) row to its linked rows."""
        self.work_folder_id = work_folder_id
        self.links = links
        self.viewport().update()

    def drawRow(self, painter, option, index):
        selected = self.selectionModel().isSelected(index)
        item = self.itemFromIndex(index)
        node = item.data(0, Qt.UserRole)
        super().drawRow(painter, option, index)
        if item is not None and item is self._drop_row:
            painter.save()
            painter.setPen(QPen(QColor(theme.ACCENT), 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
            painter.restore()
        # QSS cannot draw a bar on one side of a row.
        if selected:
            painter.fillRect(QRect(0, option.rect.top(), 2, option.rect.height()), QColor(theme.ACCENT))
        if self.arrow_after_name(item):
            arrow = self.name_arrow_rect(item)
            self._draw_arrow(painter, item, arrow.right(), option.rect.center().y() + 0.5)
        badge = self.badges.get(node.id) if node is not None else None
        if badge is not None:
            # A graph row has no arrow, so its number square takes the free indent left of the icon.
            right = self.icon_rect(item).left() - BADGE_GAP_PX
            draw_badge(painter, QRect(right - BADGE_PX, option.rect.center().y() - BADGE_PX // 2 + 1,
                                      BADGE_PX, BADGE_PX), badge)
        if node is not None and node.id == self.work_folder_id:
            # A dot after the name, not a row color: orange already marks the graphs picked on a board.
            x = self.text_rect(item).left() + self.fontMetrics().horizontalAdvance(item.text(0)) + 9 + self.WORK_DOT
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(QPointF(x, option.rect.center().y() + 0.5), self.WORK_DOT, self.WORK_DOT)
            painter.restore()

    def drawBranches(self, painter, rect, index):
        # The style centers the arrow in the indent; drawn at the right of it, the gap to the icon matches the gap
        # from the icon to the name. A graph keeps that indent for its board badge: its arrow follows the name.
        item = self.itemFromIndex(index)
        if item is None or item.childCount() == 0 or self.arrow_after_name(item):
            return
        self._draw_arrow(painter, item, self.arrow_right(item), rect.center().y() + 0.5)

    @staticmethod
    def _draw_arrow(painter, item, x, y):
        """The fold arrow whose right end is at `x`."""
        if item.isExpanded():
            points = [QPointF(x - 8, y - 2), QPointF(x, y - 2), QPointF(x - 4, y + 2.5)]
        else:
            points = [QPointF(x - 5.5, y - 4), QPointF(x - 1, y), QPointF(x - 5.5, y + 4)]
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.TEXT2))
        painter.drawPolygon(points)
        painter.restore()

    def arrow_right(self, item):
        return self.icon_rect(item).left() - self.BRANCH_GAP

    @staticmethod
    def arrow_after_name(item):
        return item is not None and item.childCount() > 0 and isinstance(item.data(0, Qt.UserRole), Graph)

    def shown_name(self, item):
        """The name as the row shows it: a graph with result graphs cuts its name short enough to leave room for
        the arrow after it."""
        text = item.text(0)
        if not self.arrow_after_name(item):
            return text
        # The delegate asks for this name while the text rect is measured; the rect does not depend on it.
        self._measuring = True
        try:
            area = self.text_rect(item)
        finally:
            self._measuring = False
        width = area.width() - self.NAME_ARROW_GAP - self.NAME_ARROW_WIDTH
        return self.fontMetrics().elidedText(text, Qt.ElideRight, max(width, 0))

    def name_arrow_rect(self, item):
        """Where the arrow after the name of a graph with result graphs sits, in viewport coordinates."""
        text = self.text_rect(item)
        left = text.left() + self.fontMetrics().horizontalAdvance(self.shown_name(item)) + self.NAME_ARROW_GAP
        return QRect(left, text.center().y() - 6, self.NAME_ARROW_WIDTH, 12)

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item is None:
            self.empty_clicked.emit()
        if (item is not None and item.childCount() and not self.arrow_after_name(item)
                and event.button() == Qt.LeftButton
                and self.arrow_right(item) - 11 <= event.position().x() <= self.arrow_right(item) + 3):
            # The row padding puts the drawn arrow past the strip Qt takes as the branch, so its press is caught
            # here.
            item.setExpanded(not item.isExpanded())
            event.accept()
            return
        if self.arrow_after_name(item) and event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            if self.name_arrow_rect(item).adjusted(-4, -6, 4, 6).contains(pos):
                item.setExpanded(not item.isExpanded())
                event.accept()
                return
            if pos.x() < self.icon_rect(item).left():
                # The indent of a graph row holds no arrow, so a press there picks the row as a press on its icon.
                event = QMouseEvent(event.type(), QPointF(self.icon_rect(item).center().x(), event.position().y()),
                                    event.globalPosition(), event.button(), event.buttons(), event.modifiers())
        super().mousePressEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip:
            item = self.itemAt(event.pos())
            node = item.data(0, Qt.UserRole) if item is not None else None
            if node is not None and node.id == self.work_folder_id:
                QToolTip.showText(event.globalPos(), "Working folder\nNew items go here", self.viewport())
                return True
        return super().viewportEvent(event)

    def text_rect(self, item):
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        option.rect = self.visualItemRect(item)
        self.itemDelegate().initStyleOption(option, self.indexFromItem(item))
        return self.style().subElementRect(QStyle.SE_ItemViewItemText, option, self)

    def icon_rect(self, item):
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        option.rect = self.visualItemRect(item)
        index = self.indexFromItem(item)
        self.itemDelegate().initStyleOption(option, index)
        return self.style().subElementRect(QStyle.SE_ItemViewItemDecoration, option, self)

    def link_x(self, rows):
        """The x of the link line: left of the icon of the outermost row, between that icon and the fold arrow of
        a folder at its depth."""
        outer = min(rows, key=self._depth)
        return self.icon_rect(outer).left() - self.LINK_GAP

    @staticmethod
    def _depth(item):
        depth, parent = 0, item.parent()
        while parent is not None:
            depth, parent = depth + 1, parent.parent()
        return depth

    def shown_item(self, item):
        """The row that shows `item`: the item, or its outermost folded folder."""
        shown, parent = item, item.parent()
        while parent is not None:
            if not parent.isExpanded():
                shown = parent
            parent = parent.parent()
        return shown

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.links:
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(theme.ACCENT), 1.25)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        for node_id, linked_ids in self.links:
            anchor = self.items_by_id.get(node_id)
            if anchor is None:
                continue
            rows = [anchor]
            for nid in linked_ids:
                item = self.items_by_id.get(nid)
                shown = self.shown_item(item) if item is not None else None
                if shown is not None and all(shown is not r for r in rows):
                    rows.append(shown)
            if len(rows) < 2:
                continue
            x = self.link_x(rows)
            icons = [self.icon_rect(r) for r in rows]
            ys = [r.center().y() + 0.5 for r in icons]
            p.drawLine(QPointF(x, min(ys)), QPointF(x, max(ys)))
            for r, y in zip(icons, ys):
                p.drawLine(QPointF(x, y), QPointF(r.left() - 1, y))
        p.end()

    def mouseDoubleClickEvent(self, event):
        # One click already opens an item, so a double click renames it where it stands. Folders still open and
        # close with their arrow. The top row is the project, which takes the name of its file.
        item = self.itemAt(event.position().toPoint())
        if (item is None or event.button() != Qt.LeftButton or item.data(0, Qt.UserRole) is None
                or item.parent() is None):
            super().mouseDoubleClickEvent(event)
            return
        on_folder_arrow = (item.childCount() and not self.arrow_after_name(item)
                           and self.arrow_right(item) - 11 <= event.position().x() <= self.arrow_right(item) + 3)
        if on_folder_arrow or self.arrow_after_name(item) and self.name_arrow_rect(item).adjusted(
                -4, -6, 4, 6).contains(event.position().toPoint()):
            # Two quick clicks on the arrow fold and unfold; they are not a rename.
            item.setExpanded(not item.isExpanded())
            self._skip_release = True
            event.accept()
            return
        self.start_rename(item)
        self._skip_release = True
        event.accept()

    def mouseReleaseEvent(self, event):
        # The release that ends a double click would count as a click and open the item, and the opened tab
        # takes the focus that the name field needs.
        if getattr(self, "_skip_release", False):
            self._skip_release = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def start_rename(self, item):
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        self.setCurrentItem(item)
        self.editItem(item, 0)

    def keyPressEvent(self, event):
        if is_delete_key(event) and self.selectedItems():
            self.delete_requested.emit()
            event.accept()
            return
        if event.key() == Qt.Key_F2 and len(self.selectedItems()) == 1:
            self.rename_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def mimeData(self, items):
        data = QMimeData()
        nodes = [item.data(0, Qt.UserRole) for item in items]
        ids = [node.id for node in nodes if node is not None]
        if ids:
            data.setData(NODE_MIME, "\n".join(ids).encode("utf-8"))
        return data

    def mimeTypes(self):
        return [NODE_MIME]

    # Moving rows into another folder

    def drop_folder(self, pos):
        """The folder a drop at viewport `pos` goes into: the folder under it, or the folder of the item under
        it; the project root over the empty part of the tree."""
        item = self.itemAt(pos)
        if item is None:
            root = self.topLevelItem(0)
            return root.data(0, Qt.UserRole) if root is not None else None
        return self.folder_item_of(item).data(0, Qt.UserRole) if self.folder_item_of(item) is not None else None

    @staticmethod
    def folder_item_of(item):
        """The row of the folder that holds `item` (the item itself for a folder); a result graph row sits under
        a graph row, inside the same folder."""
        while item is not None and not isinstance(item.data(0, Qt.UserRole), Folder):
            item = item.parent()
        return item

    def _drop_target(self, event):
        if event.source() is not self or not dragged_node_ids(event.mimeData()):
            return None
        folder = self.drop_folder(event.position().toPoint())
        if folder is None or not self.can_move(dragged_node_ids(event.mimeData()), folder):
            return None
        return folder

    def dragEnterEvent(self, event):
        if event.source() is self and dragged_node_ids(event.mimeData()):
            event.setDropAction(Qt.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        # The base class scrolls the list near its edges; the drop itself is decided here.
        super().dragMoveEvent(event)
        folder = self._drop_target(event)
        self._set_drop_row(self._tree_item(folder))
        if folder is None:
            event.ignore()
        else:
            event.setDropAction(Qt.MoveAction)
            event.accept()

    def dragLeaveEvent(self, event):
        self._set_drop_row(None)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        folder = self._drop_target(event)
        self._set_drop_row(None)
        if folder is None:
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction)
        event.accept()
        # Moving the rows inside this drop handler would pull items out from under the running drag.
        ids = dragged_node_ids(event.mimeData())
        QTimer.singleShot(0, lambda: self.nodes_dropped.emit(ids, folder))

    def _tree_item(self, node):
        return self.items_by_id.get(node.id) if node is not None else None

    def _set_drop_row(self, item):
        if item is not self._drop_row:
            self._drop_row = item
            self.viewport().update()

    def can_move(self, ids, folder):
        """True when the nodes of `ids` may move into `folder`: books, graphs and the other items go into a
        folder, not the project root; a folder never goes into itself or a folder inside it; and something
        must change place."""
        moved = False
        root = self.topLevelItem(0)
        for node_id in ids:
            item = self.items_by_id.get(node_id)
            if item is None or item is root:
                return False
            node = item.data(0, Qt.UserRole)
            if isinstance(item.parent().data(0, Qt.UserRole) if item.parent() else None, Graph):
                # A result graph goes only with the graph it sits under.
                above = item.parent()
                while above is not None and isinstance(above.data(0, Qt.UserRole), Graph):
                    if above.data(0, Qt.UserRole).id in ids:
                        break
                    above = above.parent()
                if above is None or not isinstance(above.data(0, Qt.UserRole), Graph):
                    return False
                continue
            target = self.items_by_id.get(folder.id)
            if not isinstance(node, Folder) and target is root:
                return False
            walk = target
            while walk is not None:
                if walk is item:
                    return False
                walk = walk.parent()
            if item.parent() is not target:
                moved = True
        return moved


def dragged_node_ids(mime):
    """The node ids in the mime data of a Project tree drag; empty for any other drag."""
    if mime is None or not mime.hasFormat(NODE_MIME):
        return []
    return bytes(mime.data(NODE_MIME)).decode("utf-8").split("\n")


TAB_MIME = "application/x-xyplane-tab"
MAX_TAB_AREAS = 4
EDGE_FRACTION = 0.25
DETACH_PX = 24
TAB_TOP_GAP = 5
SPLIT_EDGES = {"left": "left", "right": "right", "up": "top", "down": "bottom"}


def drop_edge(size, pos, bar_h=0, fraction=EDGE_FRACTION):
    """Where a dragged tab lands in an area of QSize `size`: 'left', 'right', 'top', 'bottom' within `fraction`
    of that side, otherwise 'center'. The tab bar strip (`bar_h` px) always means 'center'."""
    w, h = size.width(), size.height() - bar_h
    if pos.y() < bar_h or w <= 0 or h <= 0:
        return "center"
    fx, fy = pos.x() / w, (pos.y() - bar_h) / h
    dist = {"left": fx, "right": 1 - fx, "top": fy, "bottom": 1 - fy}
    edge = min(dist, key=dist.get)
    return edge if dist[edge] < fraction else "center"


def drop_zone(edge, size):
    """The part of an area that shows where a dropped tab goes: the half on `edge`, or all for 'center'."""
    w, h = size.width(), size.height()
    return {"left": QRect(0, 0, w // 2, h), "right": QRect(w - w // 2, 0, w // 2, h),
            "top": QRect(0, 0, w, h // 2), "bottom": QRect(0, h - h // 2, w, h // 2)}.get(edge, QRect(0, 0, w, h))


class _TabBar(QTabBar):
    """Draws each tab's icon and name like a Project tree row: a 16 px icon centered on the capital letters
    and a fixed gap to the name. The style would center the name in the room left after the icon, which
    gives a wider gap and an icon that sits higher than the text."""

    context_requested = Signal(int, QPoint)
    drag_requested = Signal(int)
    PAD = 10
    ICON = 16
    ICON_GAP = 6
    CLOSE = 18

    def __init__(self):
        super().__init__()
        self._press = None
        # While a tab is dragged along the bar the style draws it and slides the others, so it also draws the
        # labels then.
        self._moving = False

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if not self._moving:
            option.text = ""
            option.icon = QIcon()

    def _label_font(self, selected):
        font = QFont(self.font())
        if selected:
            font.setWeight(QFont.DemiBold)
        return font

    def tabSizeHint(self, index):
        hint = super().tabSizeHint(index)
        # The wider of the two weights for every tab, so a tab does not change width when it is chosen.
        text = max(QFontMetrics(self._label_font(s)).horizontalAdvance(self.tabText(index)) for s in (False, True))
        icon = self.ICON + self.ICON_GAP if not self.tabIcon(index).isNull() else 0
        close = self.PAD + self.CLOSE if self.tabsClosable() else 0
        return QSize(self.PAD + icon + text + close + self.PAD, hint.height())

    def minimumTabSizeHint(self, index):
        return self.tabSizeHint(index)

    def label_layout(self, index):
        """(icon rect or None, text x, baseline, room for the text, font) of a tab's label."""
        rect = self.tabRect(index)
        selected = index == self.currentIndex()
        font = self._label_font(selected)
        cap = QFontMetrics(font).capHeight()
        # The selected tab has a 3 px top border; the others a 1 px top and a 1 px bottom line.
        top, bottom = (3, 0) if selected else (1, 1)
        middle = (rect.top() + top + rect.bottom() + 1 - bottom) / 2
        baseline = round(middle + cap / 2)
        x = rect.left() + self.PAD
        icon = None
        if not self.tabIcon(index).isNull():
            icon = QRect(x, round(baseline - cap / 2 - self.ICON / 2), self.ICON, self.ICON)
            x += self.ICON + self.ICON_GAP
        right = rect.right() - self.PAD - (self.CLOSE + self.PAD if self.tabsClosable() else 0)
        return icon, x, baseline, right - x + 1, font

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._moving:
            return
        p = QPainter(self)
        current = self.currentIndex()
        if current >= 0 and self.tabRect(current).intersects(event.rect()):
            self._paint_top_line(p, self.tabRect(current))
        for index in range(self.count()):
            if not self.tabRect(index).intersects(event.rect()):
                continue
            icon, x, baseline, room, font = self.label_layout(index)
            if icon is not None:
                self.tabIcon(index).paint(p, icon)
            p.setFont(font)
            p.setPen(QColor(theme.INK if index == self.currentIndex() else theme.TEXT2))
            p.drawText(x, baseline, kit.fit_text(QFontMetrics(font), self.tabText(index), room))
        p.end()

    TOP_LINE = 3
    RADIUS = 4

    def _paint_top_line(self, p, rect):
        """Redraw the current tab's top line. The style follows the round corners with the line's lower edge too,
        so the line bends down at both ends; here only its outer edge is round."""
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(rect.left(), rect.top(), rect.width(), self.RADIUS * 3), self.RADIUS, self.RADIUS)
        p.setClipPath(outline)
        left, top, width = rect.left(), rect.top(), rect.width()
        below = self.RADIUS + 2 - self.TOP_LINE
        # Each band ends on pixels of its own color, so no seam shows at a fractional scale.
        p.fillRect(QRectF(left, top, width, self.TOP_LINE), QColor(theme.ACCENT))
        p.fillRect(QRectF(left + 1, top + self.TOP_LINE, width - 2, below), QColor(theme.WORK))
        p.fillRect(QRectF(left, top + self.TOP_LINE, 1, below), QColor(theme.ACCENT))
        p.fillRect(QRectF(left + width - 1, top + self.TOP_LINE, 1, below), QColor(theme.ACCENT))
        p.restore()

    def mousePressEvent(self, event):
        self._press = event.position().toPoint() if event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press is not None and event.buttons() & Qt.LeftButton and not self._moving and self.isMovable():
            if (event.position().toPoint() - self._press).manhattanLength() >= QApplication.startDragDistance():
                self._moving = True
                self.update()
        if self._press is not None and event.buttons() & Qt.LeftButton:
            pos = event.position().toPoint()
            index = self.tabAt(self._press)
            if index >= 0 and not self.rect().adjusted(0, -DETACH_PX, 0, DETACH_PX).contains(pos):
                self._press = None
                # The movable-tab code must see the button go up, or it keeps the tab grabbed.
                QApplication.sendEvent(self, QMouseEvent(
                    QEvent.MouseButtonRelease, event.position(), event.globalPosition(), Qt.LeftButton, Qt.NoButton,
                    event.modifiers()))
                self.drag_requested.emit(index)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._press = None
        super().mouseReleaseEvent(event)
        if self._moving:
            # The slide back into place ends after the release; draw the labels again once it is done.
            QTimer.singleShot(300, self._end_move)

    def _end_move(self):
        if self._press is None:
            self._moving = False
            self.update()

    def contextMenuEvent(self, event):
        index = self.tabAt(event.pos())
        if index >= 0:
            self.context_requested.emit(index, event.globalPos())
            event.accept()
        else:
            super().contextMenuEvent(event)


class _DropShield(QWidget):
    """Covers a tab area while a tab is dragged. An editor inside the area could swallow the drag events;
    the shield takes them first and shows where the tab will land."""

    def __init__(self, area):
        super().__init__(area)
        self.area, self.zone = area, None
        self.setAcceptDrops(True)
        self.hide()

    def _update_zone(self, event):
        edge = self.area.edge_at(event.position().toPoint())
        zone = edge if self.area.can_drop(event.mimeData().data(TAB_MIME).data().decode("utf-8"), edge) else None
        if zone != self.zone:
            self.zone = zone
            self.update()
        return zone

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(TAB_MIME):
            event.acceptProposedAction()
            self._update_zone(event)

    def dragMoveEvent(self, event):
        if self._update_zone(event) is None:
            event.ignore()
        else:
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.zone = None
        self.update()

    def dropEvent(self, event):
        zone = self._update_zone(event)
        if zone is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self.area.tab_dropped.emit(event.mimeData().data(TAB_MIME).data().decode("utf-8"), zone)

    def paintEvent(self, event):
        if self.zone is None:
            return
        p = QPainter(self)
        color = QColor(theme.ACCENT)
        p.setPen(QPen(color, 2))
        fill = QColor(color)
        fill.setAlpha(50)
        p.setBrush(fill)
        p.drawRect(drop_zone(self.zone, self.size()).adjusted(1, 1, -1, -1))


class _EditorTabs(QTabWidget):
    """One tab area of the center."""

    tab_dropped = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.setTabBar(_TabBar())
        # A framed pane: the current tab opens into the frame of its page, so it reads as one sheet of paper.
        self.setObjectName("EditorTabs")
        self.setDocumentMode(False)
        self.setMovable(True)
        self.setTabsClosable(True)
        # The design draws the tab strip without a base line; the pane has its own top rule.
        self.tabBar().setDrawBase(False)
        self.drop_policy = lambda node_id, edge: False
        self._shield = _DropShield(self)

    def edge_at(self, pos):
        return drop_edge(self.size(), pos, self.tabBar().height())

    def can_drop(self, node_id, edge):
        return bool(self.drop_policy(node_id, edge))

    def arm_drop(self, on):
        self._shield.zone = None
        self._shield.setGeometry(self.rect())
        self._shield.setVisible(on)
        if on:
            self._shield.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._shield.setGeometry(self.rect())


class ProjectPanel(_Panel):
    def __init__(self, commands, add_ids, parent=None):
        super().__init__("Project", parent, margins=(12, 8))
        # The buttons sit flush, so they read as one group at the right end of the header.
        group = QWidget()
        row = QHBoxLayout(group)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.add_buttons = [CommandButton(commands, cid, size=24, icon_size=16) for cid in add_ids]
        for button in self.add_buttons:
            row.addWidget(button)
        self.header.add_action(group)

        self.tree = _ProjectTree()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(16, 16))
        # An item's icon starts under the middle of its folder's icon.
        self.tree.setIndentation(TREE_INDENT_PX)
        self.tree.setEditTriggers(QTreeWidget.NoEditTriggers)
        self.tree.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.body.addWidget(self.tree)


class AssistantPanel(_Panel):

    collapsed_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__("Assistant", parent, foldable=True)
        self._toggle = self.header.fold
        self._toggle.setAccessibleName("Show or hide Assistant")
        self._toggle.set_tip("Show or hide Assistant")
        self.header.toggled.connect(lambda open: self.set_collapsed(not open))
        self._hint = QLabel("Configure a provider in Settings to start.")
        self._hint.setObjectName("EmptyHint")
        self._hint.setAlignment(Qt.AlignCenter)
        self.body.addWidget(self._hint, 1)
        self.content = self._hint
        self.header.installEventFilter(self)
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._collapsed = False
        self.set_collapsed(True)

    def eventFilter(self, obj, event):
        if obj is self.header and event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self.set_collapsed(not self.collapsed)
            return True
        return super().eventFilter(obj, event)

    @property
    def collapsed(self):
        return self._collapsed

    def set_collapsed(self, collapsed):
        changed = collapsed != self._collapsed
        self._collapsed = collapsed
        self.header.set_open(not collapsed)
        self.content.setVisible(not collapsed)
        self.setMaximumHeight(self.header.height() if collapsed else 16777215)
        self.setMinimumHeight(self.header.height() if collapsed else 120)
        if changed:
            self.collapsed_changed.emit(collapsed)


class PropertiesPanel(_Panel):
    """The PROPERTIES slot. It folds like Analysis; in a board workspace the header sits below the Layout panels,
    so folding hides only what is under it there."""

    collapsed_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__("Properties", parent, margins=(14, 8), foldable=True)
        self.header.fold.setAccessibleName("Show or hide Properties")
        self.header.fold.set_tip("Show or hide Properties")
        self.header.toggled.connect(lambda open: self.set_collapsed(not open))
        self._empty = QLabel("Nothing selected")
        self._empty.setObjectName("EmptyHint")
        self._empty.setAlignment(Qt.AlignCenter)
        self.body.addWidget(self._empty, 1)
        # Under a folded header with room left (Analysis folded too) this keeps the header at the top.
        self._fold_room = QWidget()
        self._fold_room.hide()
        self.body.addWidget(self._fold_room, 1)
        self._widget = None
        self._header_in = None
        self._collapsed = False

    @property
    def widget(self):
        return self._widget

    @property
    def collapsed(self):
        return self._collapsed

    @property
    def folds_alone(self):
        """True when folding shrinks the whole panel; False in a board workspace, where the Layout panels above
        the header stay."""
        return self._header_in is None

    def set_widget(self, widget):
        if widget is self._widget:
            return
        alone = self.folds_alone
        if self._widget is not None:
            self._restore_header()
            self._widget.hide()
            self.body.removeWidget(self._widget)
            self._widget.setParent(None)
        self._widget = widget
        if widget is not None:
            self.body.addWidget(widget, 1)
            widget.show()
            self._place_header(widget)
        self._sync_body()
        if self._collapsed and alone != self.folds_alone:
            # Folded, the panel shrinks to its header outside a board and keeps its height in one: the column
            # sizes change.
            self.collapsed_changed.emit(True)

    def set_collapsed(self, collapsed):
        changed = collapsed != self._collapsed
        self._collapsed = collapsed
        self.header.set_open(not collapsed)
        self._sync_body()
        if changed:
            self.collapsed_changed.emit(collapsed)

    def _sync_body(self):
        alone = self.folds_alone
        folded = self._collapsed and alone
        self._empty.setVisible(self._widget is None and not folded)
        self._fold_room.setVisible(folded)
        if self._widget is not None and alone:
            self._widget.setVisible(not folded)
        elif self._widget is not None:
            self._widget.set_properties_open(not self._collapsed)
        # No maximum height when folded: with Analysis folded too, a capped column would cap the whole window
        # row. The splitter gives this panel its header height, or the room left under two folded headers.
        self.setMinimumHeight(self.header.height() if folded else 0)

    def _place_header(self, widget):
        """A board workspace lists its Layout panels first and the Properties of the selected graph last, so the
        PROPERTIES header moves down to that boundary."""
        panel = getattr(widget, "options_panel", None)
        inner = widget.layout()
        if panel is not None and inner is not None and inner.indexOf(panel) >= 0:
            inner.insertWidget(inner.indexOf(panel) + 1, self.header)
            self._header_in = widget

    def _restore_header(self):
        if self._header_in is not None:
            self._header_in.layout().removeWidget(self.header)
            self._outer.insertWidget(0, self.header)
            self._header_in = None


class AnalysisPanel(_Panel):
    """Slot above PROPERTIES for the analysis of the current tab. It starts collapsed.
    The caller owns the widget it puts in."""

    collapsed_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__("Analysis & Statistics", parent, margins=(14, 8), foldable=True)
        self._toggle = self.header.fold
        self._toggle.setAccessibleName("Show or hide Analysis & Statistics")
        self._toggle.set_tip("Show or hide Analysis & Statistics")
        self.header.toggled.connect(lambda open: self.set_collapsed(not open))
        self._empty = QLabel("No analyses yet. Use the Analyze or Statistics menu.")
        self._empty.setObjectName("EmptyHint")
        self._empty.setAlignment(Qt.AlignCenter)
        self._empty.setWordWrap(True)
        self.body.addWidget(self._empty, 1)
        self._widget = None
        self._collapsed = False
        self.set_collapsed(True)

    @property
    def collapsed(self):
        return self._collapsed

    @property
    def widget(self):
        return self._widget

    def set_widget(self, widget):
        if widget is self._widget:
            return
        if self._widget is not None:
            self._widget.hide()
            self.body.removeWidget(self._widget)
            self._widget.setParent(None)
        self._widget = widget
        if widget is not None:
            self.body.addWidget(widget, 1)
        self._sync_body()

    def set_collapsed(self, collapsed):
        changed = collapsed != self._collapsed
        self._collapsed = collapsed
        self.header.set_open(not collapsed)
        self.setMaximumHeight(self.header.height() if collapsed else 16777215)
        self.setMinimumHeight(self.header.height() if collapsed else 120)
        self._sync_body()
        if changed:
            self.collapsed_changed.emit(collapsed)

    def _sync_body(self):
        self._empty.setVisible(not self._collapsed and self._widget is None)
        if self._widget is not None:
            self._widget.setVisible(not self._collapsed)


class _DetachedWindow(QMainWindow):
    """An independent window sharing the main window's project."""

    def createPopupMenu(self):
        # The menu Qt shows on a right click hides the tool bar, with nothing left to right-click to bring it back.
        return None

    def __init__(self, main, editor, node_id, text, icon, tip):
        super().__init__()
        self.main, self.editor, self.node_id = main, editor, node_id
        self.tab_text, self.tab_icon, self.tab_tip = text, icon, tip
        self.toolbar_actions = []
        self._done = False
        self.setWindowTitle(f"{text} - {theme.APP_NAME}")
        self.setWindowIcon(icon)
        self.resize(960, 640)
        self.analysis_panel = None
        self.status_items = None
        self.properties = PropertiesPanel()
        self.analysis = AnalysisPanel()
        right = QSplitter(Qt.Vertical)
        right.setObjectName("RightSplit")
        right.setHandleWidth(1)
        right.setChildrenCollapsible(False)
        right.addWidget(self.analysis)
        right.addWidget(self.properties)
        right.setStretchFactor(0, 0)
        right.setStretchFactor(1, 1)
        right.setMinimumWidth(240)
        right.setMaximumWidth(400)
        self.analysis.collapsed_changed.connect(
            lambda _collapsed: main._split_panel(right, 0.45))
        self.properties.collapsed_changed.connect(
            lambda _collapsed: main._split_panel(right, 0.45))
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(editor)
        # The tab widget hid the editor with an explicit hide, which a new parent does not undo.
        editor.show()
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        self.setCentralWidget(split)
        self.setStatusBar(StatusBar())
        self.statusBar().setFixedHeight(STATUS_BAR_HEIGHT)

    def own_editor(self):
        return self.editor

    def set_analysis_widget(self, widget_or_none):
        self.analysis.set_widget(widget_or_none)

    def expand_analysis(self, expanded=True):
        self.analysis.set_collapsed(not expanded)

    def status_message(self, text, timeout_ms=5000):
        self.statusBar().showMessage(text, timeout_ms)

    def add_command(self, command):
        self.addAction(self.main.commands.action(command.id))

    def event(self, event):
        if event.type() == QEvent.WindowActivate and not self._done:
            self.main._activate_detached(self)
        return super().event(event)

    def closeEvent(self, event):
        if not self._done:
            self.main.return_to_main(self)
        event.accept()

    def release(self):
        """Take the editor out and retire the window. The caller puts the editor somewhere or deletes it."""
        self._done = True
        self.hide()
        if self.status_items is not None:
            self.status_items.dispose()
        if self.analysis_panel is not None:
            self.analysis_panel.dispose()
            self.analysis.set_widget(None)
            self.analysis_panel.deleteLater()
            self.analysis_panel = None
        self.properties.set_widget(None)
        self.editor.hide()
        self.editor.setParent(None)
        self.deleteLater()


def graphs_using_book(project, book, ignore=()):
    """The graphs of `project` with a series that reads a column of `book`, in tree order. `ignore` lists graphs
    to leave out, e.g. those deleted together with the book."""
    ids = {c.id for sheet in book.sheets for c in sheet.columns}
    name = book.name.lower()
    out = []
    for node in iter_nodes(project.root):
        if not isinstance(node, Graph) or any(node is g for g in ignore):
            continue
        spec = node.settings.get("stat_plot")
        if isinstance(spec, dict) and ids.intersection(spec.get("columns", [])):
            out.append(node)
            continue
        for s in node.settings.get("series", []):
            if not isinstance(s, dict):
                continue
            refs = [s.get(k) for k in ("x_id", "y_id", "y_err_id", "y2_id", "label_id") if s.get(k)]
            if (any(r in ids for r in refs)) or (not refs and str(s.get("book") or "").lower() == name):
                out.append(node)
                break
    return out


def books_used_by_graph(project, graph):
    """The books of `project` that at least one series or stat_plot in `graph` reads, in tree order."""
    return [b for b in iter_nodes(project.root) if isinstance(b, Book) and any(g is graph for g in graphs_using_book(project, b))]


class _UpdateCheckSignals(QObject):
    finished = Signal(object)


class _UpdateCheckWorker(QRunnable):
    def __init__(self, signals):
        super().__init__()
        self.signals = signals

    def run(self):
        self.signals.finished.emit(updater.check_latest_version())


class _ProjectUndoStack(QUndoStack):
    _group_title = None
    _group_started = False

    @contextmanager
    def group_changes(self, title):
        """Group edits without dropping Redo when the batch performs no edits."""
        if self._group_title is not None:
            yield
            return
        self._group_title = title
        try:
            yield
        finally:
            self._group_title = None
            if self._group_started:
                self._group_started = False
                self.endMacro()

    def _start_group(self):
        if self._group_title is not None and not self._group_started:
            self._group_started = True
            super().beginMacro(self._group_title)

    def push(self, command):
        self._start_group()
        super().push(command)

    def beginMacro(self, text):
        self._start_group()
        super().beginMacro(text)


class RemoveNodesCommand(QUndoCommand):
    """Deletes nodes from the project. Undo puts each node back in its folder at its old place and opens
    the tabs again that were open. Use MainWindow.push_remove_nodes."""

    def __init__(self, window, nodes, text):
        super().__init__(text)
        self._window = window
        self._nodes = list(nodes)
        self._places = [(n, window.parent_folder(n), window.parent_folder(n).children.index(n)) for n in self._nodes]
        self._tabs = []

    def redo(self):
        self._tabs = self._window.open_tab_places(self._nodes)
        self._window.remove_nodes(self._nodes)

    def undo(self):
        # Ascending, so that each index is right once the nodes before it are back.
        for node, folder, index in sorted(self._places, key=lambda p: p[2]):
            self._window._insert_node(folder, index, node)
        self._window.project_changed.emit(self._window.project)
        self._window.restore_tab_places(self._tabs)


class AddNodesCommand(QUndoCommand):
    """Adds nodes to a folder and takes them out again on undo. Use MainWindow.push_add_nodes."""

    def __init__(self, window, folder, nodes, text):
        super().__init__(text)
        self._window = window
        self._folder = folder
        self._nodes = list(nodes)

    def redo(self):
        self._window.add_nodes(self._folder, self._nodes)

    def undo(self):
        self._window.remove_nodes(self._nodes)


class MoveNodesCommand(QUndoCommand):
    """Moves nodes into a folder; undo puts each back in its old folder at its old place. Use
    MainWindow.push_move_nodes."""

    def __init__(self, window, nodes, folder, text):
        super().__init__(text)
        self._window = window
        self._nodes = list(nodes)
        self._folder = folder
        self._places = [(n, window.parent_folder(n), window.parent_folder(n).children.index(n)) for n in self._nodes]

    def redo(self):
        for node in self._nodes:
            self._window._move_node(node, self._folder)
        self._window.project_changed.emit(self._window.project)

    def undo(self):
        # Ascending, so that each index is right once the nodes before it are back.
        for node, folder, index in sorted(self._places, key=lambda p: p[2]):
            self._window._move_node(node, folder, index)
        self._window.project_changed.emit(self._window.project)


class RenameNodeCommand(QUndoCommand):
    """Renames a project node and keeps its tree row and open tab title in sync."""

    def __init__(self, window, node, new_name):
        super().__init__(f"Rename {node.name}")
        self._window = window
        self._node = node
        self._old_name = node.name
        self._new_name = new_name

    def redo(self):
        self._apply(self._new_name)

    def undo(self):
        self._apply(self._old_name)

    def _apply(self, name):
        self._node.name = name
        item = self._window._tree_items.get(self._node.id)
        if item is not None:
            item.setText(0, name)
        editor = self._window._open.get(self._node.id)
        if editor is not None:
            origin = getattr(editor, "_origin", None)
            if isinstance(self._node, Book) and origin is not None and origin[1] is not None:
                editor._update_source()
            else:
                self._window.set_editor_tab_label(editor, name, name)
        self._window.project_changed.emit(self._window.project)


class MainWindow(QMainWindow):
    """XYplane main window. See `xyplane.ui` for the API other modules plug into."""

    def createPopupMenu(self):
        # The menu Qt shows on a right click hides the tool bar, with nothing left to right-click to bring it back.
        return None

    project_changed = Signal(object)
    current_editor_changed = Signal(object)
    closing = Signal()

    def __init__(self, project=None):
        super().__init__()
        self.setMinimumSize(1024, 640)
        self.resize(1280, 800)

        self._project = project if project is not None else Project()
        self._path = None
        self._disk_stamp = None
        self._editors = {}
        self._open = {}
        self._tree_items = {}
        self._active_tabs = None
        self._kind_toolbar_actions = {}
        self._toolbar_specs = []
        self._toolbar_buttons = {}
        self._separators = []
        self._detached = {}
        self._active_detached = None
        self._badges = None
        self._overview = None
        self._overview_factory = None
        self._work_folder = None
        self._result_graph_ids = set()
        self._overview_on = False
        self._persist_window_state = False
        self._recent_menu = None
        self._session_id = recovery.new_session_id()
        self._autosave_active = False
        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self.save_recovery_backup)
        # A backup shortly after each change, so a crash loses seconds of work instead of the autosave interval.
        self._backup_soon = QTimer(self)
        self._backup_soon.setSingleShot(True)
        self._backup_soon.setInterval(BACKUP_DELAY_MS)
        self._backup_soon.timeout.connect(self.save_recovery_backup)
        self._update_check_running = False

        self.commands = CommandRegistry(self)
        self.commands.registered.connect(lambda c: self.addAction(self.commands.action(c.id)))
        self.undo_stack = _ProjectUndoStack(self)
        self.undo_stack.cleanChanged.connect(self._on_clean_changed)
        self.undo_stack.indexChanged.connect(self._schedule_backup)
        self.undo_stack.canUndoChanged.connect(lambda _: self.commands.refresh())
        self.undo_stack.canRedoChanged.connect(lambda _: self.commands.refresh())
        self.data_edit_hooks = []

        self._register_commands()
        self._build_menus()
        self._build_toolbar()
        self._build_body()
        # Connected before any module, so tab-dependent state is current when module handlers run.
        self.current_editor_changed.connect(self._on_current_editor_changed)
        self.setStatusBar(StatusBar())
        self.statusBar().setFixedHeight(STATUS_BAR_HEIGHT)
        self._palette = CommandPalette(self.commands, self)
        QApplication.instance().focusChanged.connect(self._on_focus_changed)

        self.refresh_tree()
        self._update_title()
        self.commands.refresh()

    @property
    def project(self):
        return self._project

    @property
    def project_path(self):
        return self._path

    # Plug-in API

    def register_editor(self, kind, factory):
        """Use factory(item, window) -> QWidget to open items of `kind` in a tab."""
        if kind not in EDITOR_KINDS:
            raise ValueError(f"unknown editor kind {kind!r}; use one of {EDITOR_KINDS}")
        self._editors[kind] = factory

    def set_properties(self, widget_or_none):
        """Show a widget in the PROPERTIES panel, or the empty state for None. The caller owns the widget.
        The panel is the one of the window that holds the current editor."""
        self._properties_for(self.current_editor()).set_widget(widget_or_none)

    def refresh_properties(self, editor):
        """Call it when the properties widget of `editor` changed. It takes effect only while `editor` is the
        current editor; the panel then shows editor.properties_widget() (None when the editor has none)."""
        if editor is not self.current_editor():
            return
        getter = getattr(editor, "properties_widget", None)
        self._properties_for(editor).set_widget(getter() if callable(getter) else None)

    def _properties_for(self, editor):
        """The Properties panel that goes with `editor`: the one of its own window when it is detached."""
        win = next((w for w in self._detached.values() if w.editor is editor), None)
        return self._properties if win is None else win.properties

    def set_analysis_widget(self, widget_or_none):
        """Show a widget in the ANALYSIS panel above PROPERTIES; None shows the empty hint. The caller owns the widget."""
        self._analysis.set_widget(widget_or_none)

    def expand_analysis(self, expanded=True):
        self._analysis.set_collapsed(not expanded)

    @property
    def analysis_expanded(self):
        return not self._analysis.collapsed

    def status_message(self, text, timeout_ms=5000):
        """Show a message in the status bar of the window that holds the current editor."""
        win = self._active_detached
        if win is None:
            self.statusBar().showMessage(text, timeout_ms)
        else:
            win.status_message(text, timeout_ms)

    def menu(self, name):
        return self._menus[name]

    def add_to_menu(self, menu_name, command_id):
        self._menus[menu_name].addAction(self.commands.action(command_id))

    def add_to_toolbar(self, command_id, kind=None, *, before=None, after=None):
        """Add a button. kind None: always shown. kind 'book', 'graph', 'board' or 'note': shown only while the
        current editor has that editor_kind. `before` or `after` names the button it goes next to; without it, or
        when that button is missing, it goes at the end."""
        ids = [other_id for other_id, _ in self._toolbar_specs]
        index = None
        if before is not None and before in ids:
            index = ids.index(before)
        elif after is not None and after in ids:
            index = ids.index(after) + 1
        button = _KitCommandButton(self.commands, command_id)
        self._toolbar_buttons.setdefault(command_id, button)
        actions = self._toolbar.actions()
        if index is None or index >= len(actions):
            self._track_toolbar_action(self._toolbar.addWidget(button), kind)
            self._toolbar_specs.append((command_id, kind))
        else:
            self._track_toolbar_action(self._toolbar.insertWidget(actions[index], button), kind)
            self._toolbar_specs.insert(index, (command_id, kind))
        self._tidy_separators()
        return button

    def add_toolbar_separator(self, kind=None, *, before=None):
        index = next((i for i, (other_id, _) in enumerate(self._toolbar_specs)
                      if before is not None and other_id == before), None)
        if index is None:
            action = self._toolbar.addWidget(kit.VSeparator())
            self._toolbar_specs.append((None, kind))
        else:
            action = self._toolbar.insertWidget(self._toolbar.actions()[index], kit.VSeparator())
            self._toolbar_specs.insert(index, (None, kind))
        self._separators.append((action, kind))
        self._track_toolbar_action(action, kind)
        self._tidy_separators()

    def _tidy_separators(self):
        """Show a separator only between two visible buttons. Kinds add their own separators, so a toolbar
        would show two in a row, or one at an edge, for editors that lack some of the kinds."""
        kinds = dict(self._separators)
        started = False
        pending = None
        for action in self._toolbar.actions():
            if action in kinds:
                wanted = kinds[action] is None or self._kind_visible(kinds[action])
                show = wanted and started and pending is None
                action.setVisible(show)
                if show:
                    pending = action
            elif action.isVisible():
                started = True
                pending = None
        if pending is not None:
            pending.setVisible(False)

    def _track_toolbar_action(self, action, kind):
        if kind is None:
            return
        if kind not in EDITOR_KINDS:
            raise ValueError(f"unknown editor kind {kind!r}; use one of {EDITOR_KINDS}")
        self._kind_toolbar_actions.setdefault(kind, []).append(action)
        action.setVisible(self._kind_visible(kind))

    def _current_kind(self):
        return getattr(self.current_editor(), "editor_kind", None)

    def _editor_shows_kind(self, editor, kind):
        return kind == getattr(editor, "editor_kind", None) or (
            kind == "graph" and callable(getattr(editor, "graph_target", None)))

    def _kind_visible(self, kind):
        # Overview and Board tabs show graph tools too: they act on the selected graph.
        return self._editor_shows_kind(self.current_editor(), kind)

    def _update_toolbar(self):
        for kind, actions in self._kind_toolbar_actions.items():
            for action in actions:
                action.setVisible(self._kind_visible(kind))
        self._tidy_separators()
        # A detached window shows the buttons of its own editor, whichever window is active.
        for win in self._detached.values():
            for action, kind in win.toolbar_actions:
                action.setVisible(self._editor_shows_kind(win.editor, kind))

    def _on_current_editor_changed(self, editor):
        self._update_toolbar()
        self.refresh_properties(editor)
        self.commands.refresh()

    def all_editors(self, kind=None):
        editors = [area.widget(i) for area in self.tab_areas for i in range(area.count())]
        editors.extend(win.editor for win in self._detached.values())
        return [editor for editor in editors if kind is None or getattr(editor, "editor_kind", None) == kind]

    def current_editor(self):
        """The editor of the active detached window while there is one. Otherwise the Overview while it is on,
        and otherwise the current tab of the active tab area."""
        if self._active_detached is not None:
            return self._active_detached.editor
        return self.own_editor()

    def own_editor(self):
        """What the main window itself shows: the Overview while it is on, otherwise the current tab."""
        if self._overview_on:
            return self._overview
        return self._tabs.currentWidget()

    @property
    def active_detached_window(self):
        return self._active_detached

    def register_overview(self, factory):
        """Use factory(window) -> QWidget as the Overview workspace. It is built when Overview is first turned on."""
        self._overview_factory = factory
        self.commands.refresh()

    @property
    def overview_active(self):
        return self._overview_on

    @property
    def active_undo_stack(self):
        """Use the Overview layout stack for layout edits, and the project stack for project edits."""
        on = self._overview_on and self._active_detached is None and not getattr(self._overview, "project_undo", False)
        stack = getattr(self._overview, "undo_stack", None) if on else None
        return stack if stack is not None else self.undo_stack

    def toggle_overview(self):
        return self.set_overview(not self._overview_on)

    def set_overview(self, on):
        """Show or hide the Overview. It fills the center and hides the tab areas; turning it off shows the
        tabs as they were. Returns the new state."""
        on = bool(on) and self._overview_factory is not None
        if on != self._overview_on:
            self._active_detached = None
            if on:
                if self._overview is None:
                    self._overview = self._overview_factory(self)
                    self._center.addWidget(self._overview)
                self._overview_on = True
                self._center.setCurrentWidget(self._overview)
                # No project item is open while the Overview fills the center.
                if hasattr(self, "_tree"):
                    self._tree.setCurrentItem(None)
                    self._tree.clearSelection()
            else:
                self._overview_on = False
                self._center.setCurrentIndex(1 if any(a.count() for a in self.tab_areas) else 0)
            # A detached window can cover the main window, and the user asked to see what it shows now.
            self.raise_()
            self.activateWindow()
            self.current_editor_changed.emit(self.current_editor())
        self.commands.action("view.overview").setChecked(self._overview_on)
        return self._overview_on

    def set_tree_badges(self, badges):
        """Show a number square left of the icon of each graph row. `badges` maps node id to (number, selected);
        None removes the squares. Editors that arrange graphs on a board call it for the current editor.
        The squares sit in the indent of the row, so the rows do not move when they come and go."""
        self._badges = badges if badges else None
        self._tree.badges = self._badges or {}
        self._tree.viewport().update()

    @property
    def _tabs(self):
        return self._active_tabs

    @property
    def tab_areas(self):
        """The tab areas in screen order (left to right, top to bottom). There are one to four (2 x 2)."""
        return self._areas_in(self._tab_split)

    @staticmethod
    def _areas_in(splitter):
        out = []
        for i in range(splitter.count()):
            child = splitter.widget(i)
            out += MainWindow._areas_in(child) if isinstance(child, QSplitter) else [child]
        return out

    @property
    def is_split(self):
        return len(self.tab_areas) > 1

    @property
    def split_orientation(self):
        return self._tab_split.orientation()

    def open_item(self, node, *, after=None):
        """Open or activate the item, beside `after` if that item is in a main-window tab."""
        if isinstance(node, Folder):
            return None
        self.set_overview(False)
        widget = self._open.get(node.id)
        detached = self._detached.get(node.id)
        if detached is not None:
            self._show_detached(detached)
            return widget
        anchor = self._open.get(after.id) if after is not None else None
        area = self._area_of(anchor) if anchor is not None and anchor is not widget else None
        if area is not None:
            self._set_active(area)
        if widget is None:
            widget = self._create_editor(node)
            index = self._tabs.addTab(widget, theme.icon(self._icon_name(node)), node.name)
            self._tabs.setTabToolTip(index, node.name)
            self._open[node.id] = widget
            widget.setProperty("xyplane_item_id", node.id)
        else:
            current_area = self._area_of(widget)
            if area is not None and area is not current_area:
                self._move_tab(widget, current_area, area)
            else:
                self._set_active(current_area)
        if area is not None:
            source, target = area.indexOf(widget), area.indexOf(anchor)
            area.tabBar().moveTab(source, target + (source > target))
        self._tabs.setCurrentWidget(widget)
        self._center.setCurrentIndex(1)
        self._leave_detached()
        # A detached window can cover the main window, and the item shows there.
        self.raise_()
        self.activateWindow()
        return widget

    def set_editor_tab_label(self, editor, text, tip):
        """Update a main tab or detached editor's caption as its contents change."""
        area = self._area_of(editor)
        if area is not None:
            index = area.indexOf(editor)
            area.setTabText(index, text)
            area.setTabToolTip(index, tip)
        elif (window := self.detached_window_of(editor)) is not None:
            window.tab_text, window.tab_tip = text, tip
            window.setWindowTitle(f"{text} - {theme.APP_NAME}")

    def close_item(self, node):
        """Close the tab of the item, or the detached window that shows it."""
        detached = self._detached.get(node.id)
        if detached is not None:
            self._discard_detached(detached)
            return
        widget = self._open.get(node.id)
        if widget is not None:
            area = self._area_of(widget)
            self._close_tab(area.indexOf(widget), area)

    def split_tab(self, widget, direction):
        """Open a new tab area on the side `direction` ('left', 'right', 'up' or 'down') of the area that holds
        `widget`, and move the tab there. The areas form at most a 2 x 2 grid: one row of two columns, each
        column with up to two areas, or the same turned by 90 degrees. Returns False when the split is not
        possible: a lone tab in its area, or three areas in one row."""
        if direction not in SPLIT_EDGES:
            raise ValueError("direction must be 'left', 'right', 'up' or 'down'")
        source = self._area_of(widget)
        return source is not None and self.drop_tab(widget, source, SPLIT_EDGES[direction])

    def can_split_tab(self, widget, direction):
        source = self._area_of(widget)
        return source is not None and self.can_drop_tab(widget, source, SPLIT_EDGES[direction])

    def can_drop_tab(self, widget, target, edge):
        """Whether `drop_tab` with the same arguments would move the tab."""
        source = self._area_of(widget)
        if source is None:
            return False
        if edge == "window":
            return True
        if target not in self.tab_areas:
            return False
        if edge == "center":
            return source is not target
        # Splitting the only tab of an area off would only swap an empty area for a new one.
        return edge in SPLIT_EDGES.values() and not (source is target and source.count() < 2) \
            and self._split_kind(target, edge) is not None

    def drop_tab(self, widget, target, edge, pos=None):
        """Handle a tab dropped on the area `target`. edge 'center': the tab joins `target`. 'left', 'right',
        'top' or 'bottom': a new area opens on that side of `target` and takes the tab. 'window': the tab leaves
        the main window for a window of its own at the global point `pos`; `target` is not used. Returns False
        when nothing moved."""
        if not self.can_drop_tab(widget, target, edge):
            return False
        if edge == "window":
            return self.detach_tab(widget, pos) is not None
        source = self._area_of(widget)
        dest = target if edge == "center" else self._split_area(target, edge)
        self._move_tab(widget, source, dest)
        return True

    def move_tab_to_other_side(self, widget):
        """Move the tab to the next area in screen order; the last area wraps around to the first. With two
        areas this is the other one. Returns False when the window is not split."""
        source = self._area_of(widget)
        if source is None or not self.is_split:
            return False
        areas = self.tab_areas
        self._move_tab(widget, source, areas[(areas.index(source) + 1) % len(areas)])
        return True

    def close_split(self):
        """Bring the tabs of every other area back into the first one and drop the other areas."""
        if not self.is_split:
            return False
        keep = self.tab_areas[0]
        for other in self.tab_areas[1:]:
            while other.count():
                self._move_tab(other.widget(0), other, keep)
        return True

    def tab_menu(self, tabs, index):
        """The right-click menu of a tab. The caller shows it."""
        widget = tabs.widget(index)
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        for text, icon, direction in (("Split right", "Split_Right", "right"), ("Split down", "Split_Down", "down")):
            action = menu.addAction(theme.icon(icon), text)
            action.setEnabled(self.can_split_tab(widget, direction))
            action.triggered.connect(lambda _=False, d=direction: self.split_tab(widget, d))
        action = menu.addAction("Move to other side")
        action.setEnabled(self.is_split)
        action.triggered.connect(lambda _=False: self.move_tab_to_other_side(widget))
        action = menu.addAction(theme.icon("Detach_Tab"), "Move to new window")
        action.triggered.connect(lambda _=False: self.detach_tab(widget))
        if self.is_split:
            menu.addSeparator()
            menu.addAction("Close split").triggered.connect(lambda _=False: self.close_split())
        return menu

    def open_items(self):
        return list(self._open)

    # Detached windows

    @property
    def detached_windows(self):
        """The windows that tabs were moved to, oldest first."""
        return list(self._detached.values())

    def detached_window_of(self, node_or_editor):
        """The detached window that holds the editor (or the editor of the item), or None."""
        for win in self._detached.values():
            if node_or_editor is win.editor or getattr(node_or_editor, "id", None) == win.node_id:
                return win
        return None

    def detach_tab(self, widget, pos=None):
        """Move the tab of `widget` into a window of its own. `pos` is the global point of the top left corner of
        the new window; None puts it near the main window. The window shares the project. Returns the window,
        or None when `widget` is not in a tab."""
        source = self._area_of(widget)
        if source is None:
            return None
        index = source.indexOf(widget)
        icon, text, tip = source.tabIcon(index), source.tabText(index), source.tabToolTip(index)
        if widget is self.current_editor():
            self._properties.set_widget(None)
        source.removeTab(index)
        if source.count() == 0 and len(self.tab_areas) > 1:
            self._collapse(source)
        node_id = widget.property("xyplane_item_id")
        win = _DetachedWindow(self, widget, node_id, text, icon, tip)
        self._detached[node_id] = win
        self._build_detached_window(win)
        win.move(pos - QPoint(40, 16) if pos is not None else self.pos() + QPoint(80 + 30 * len(self._detached), 80))
        if all(a.count() == 0 for a in self.tab_areas) and not self._overview_on:
            self._center.setCurrentIndex(0)
        win.show()
        self._active_detached = win
        self._update_toolbar()
        self._sync_main_properties()
        self.current_editor_changed.emit(widget)
        return win

    def return_to_main(self, target=None):
        """Bring a detached editor back as a tab of the active tab area and close its window. `target`: the window,
        its editor, or its item; None takes the active detached window, or the newest. Returns False when there is
        no such window."""
        win = target if isinstance(target, _DetachedWindow) else self.detached_window_of(target)
        if win is None and target is None:
            win = self._active_detached or next(reversed(self._detached.values()), None)
        if win is None or self._detached.get(win.node_id) is not win:
            return False
        del self._detached[win.node_id]
        self._forget_toolbar(win)
        editor, text, icon = win.editor, win.tab_text, win.tab_icon
        win.release()
        self._active_detached = None
        self.set_overview(False)
        area = self._active_tabs
        index = area.addTab(editor, icon, text)
        area.setTabToolTip(index, win.tab_tip)
        area.setCurrentWidget(editor)
        self._center.setCurrentIndex(1)
        self.current_editor_changed.emit(self.current_editor())
        self.raise_()
        self.activateWindow()
        return True

    def _show_detached(self, win):
        win.show()
        win.raise_()
        win.activateWindow()
        self._activate_detached(win)

    def _activate_detached(self, win):
        if self._active_detached is not win and self._detached.get(win.node_id) is win:
            self._active_detached = win
            self.current_editor_changed.emit(win.editor)

    def _leave_detached(self):
        """The main window takes over as the source of current_editor()."""
        if self._active_detached is not None:
            self._active_detached = None
            self.current_editor_changed.emit(self.current_editor())

    def _discard_detached(self, win):
        """Close a detached window together with its editor, e.g. because its item is gone."""
        if self._detached.get(win.node_id) is not win:
            return
        del self._detached[win.node_id]
        self._open.pop(win.node_id, None)
        self._forget_toolbar(win)
        editor = win.editor
        win.release()
        editor.deleteLater()
        if self._active_detached is win:
            self._active_detached = None
            self.current_editor_changed.emit(self.current_editor())
        self.commands.refresh()

    def _forget_toolbar(self, win):
        # The buttons die with the window; the kind lists of the main toolbar are not touched.
        win.toolbar_actions.clear()

    def _sync_main_properties(self):
        """Show the Properties of what the main window itself has current."""
        editor = self._overview if self._overview_on else self._tabs.currentWidget()
        getter = getattr(editor, "properties_widget", None)
        self._properties.set_widget(getter() if callable(getter) else None)

    def _build_detached_window(self, win):
        """Give a detached window the menus, commands and toolbar buttons of the main window. The buttons of a
        kind show while the window's own editor has that kind."""
        for command in self.commands:
            win.add_command(command)
        self.commands.registered.connect(win.add_command)
        bar = QMenuBar(win)
        bar.setNativeMenuBar(False)
        for menu in self._menus.values():
            # addMenu would hand the menu to this bar, and closing the window would take it from the main window too.
            bar.addAction(menu.menuAction())
        win.setMenuBar(bar)
        tools = QToolBar("Tools")
        tools.setObjectName("Tools")
        tools.setMovable(False)
        tools.setFloatable(False)
        tools.setIconSize(QSize(24, 24))
        tools.setFixedHeight(44)
        tools.setContentsMargins(8, 0, 8, 1)
        win.addToolBar(Qt.TopToolBarArea, tools)
        back = kit.tool_text_button("Return to main window", "Detach_Tab")
        back.setObjectName("ReturnToMain")
        back.setAccessibleName("Return to main window")
        back.clicked.connect(lambda _=False, w=win: self.return_to_main(w))
        tools.addWidget(back)
        win.return_button = back
        tools.addWidget(kit.VSeparator())
        editor_kind = getattr(win.editor, "editor_kind", None)
        for command_id, kind in self._toolbar_specs:
            if command_id == "view.overview":
                continue
            if command_id is None:
                action = tools.addWidget(kit.VSeparator())
            else:
                button = _KitCommandButton(self.commands, command_id)
                # The main button holds the label ("Plot", "Save as board") that its module set after adding it.
                main = self._toolbar_buttons.get(command_id)
                if main is not None and main.toolButtonStyle() == Qt.ToolButtonTextBesideIcon:
                    button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                    button.setText(main.text())
                action = tools.addWidget(button)
            if kind is not None:
                win.toolbar_actions.append((action, kind))
                action.setVisible(kind == editor_kind)
        win.toolbar = tools
        # The panels need the editor of the window, so they come after the window holds it.
        if getattr(self, "status_items", None) is not None:
            statusbar.install_detached(self, win)
        main_panel = getattr(self, "analysis_panel", None)
        if main_panel is not None:
            win.analysis_panel = main_panel.clone_for(win)
            win.analysis_panel.follow_editor()

    # Project

    def _on_clean_changed(self, clean):
        # The stack also fires while the window is being destroyed.
        if isValid(self):
            self.setWindowModified(not clean)

    def data_edited(self, book):
        """Call the data edit hooks. A sheet calls this after it pushed an edit of `book`, inside the macro of
        that edit, so what the hooks push joins the same undo step."""
        for hook in list(self.data_edit_hooks):
            hook(book)

    def mark_modified(self, modified=True):
        """Mark a change that is not on the undo stack. Changes on the stack mark the window by themselves."""
        self.setWindowModified(modified)
        if modified:
            self._schedule_backup()

    def new_project(self):
        """Start another XYplane with the starter project. The project of this window stays open."""
        program, args = new_instance_command()
        started, _pid = QProcess.startDetached(program, args, str(theme.ROOT))
        if not started:
            self.show_error("Could not start a new XYplane window.", program)
        return started

    def open_project(self, path=None, on_error=None):
        """Open a project file. A bad file shows an error dialog, or calls on_error(path, text) when given
        (startup must not open a dialog). With on_error, every kind of read failure is reported, since a
        damaged archive raises more than XypError."""
        if not self.confirm_discard():
            return False
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Open project", self._start_dir(), FILE_FILTER)
            if not path:
                return False
        try:
            project, repairs = xypfile.load_with_report(path)
            project = keep_items_in_folders(project)
        except (xypfile.XypError, OSError) as e:
            if on_error is not None:
                on_error(path, str(e))
            else:
                self.show_error(f"Could not open {Path(path).name}.", str(e))
            return False
        except Exception as e:
            self._log_unexpected(f"open_project {path}")
            if on_error is not None:
                on_error(path, str(e) or type(e).__name__)
                return False
            self.show_error(f"Could not open {Path(path).name}.", "The file is damaged or not an XYplane project.")
            return False
        name = Path(path).name
        in_use = None
        if filelock.acquire(path, self._session_id) is not None:
            in_use = f"{name} is open in another XYplane window."
            if on_error is None:
                box = QMessageBox(QMessageBox.Warning, theme.APP_NAME, in_use, QMessageBox.NoButton, self)
                box.setInformativeText("Changes saved here can overwrite changes saved there.")
                open_anyway = box.addButton("Open Anyway", QMessageBox.AcceptRole)
                box.addButton(QMessageBox.Cancel)
                box.exec()
                if box.clickedButton() is not open_anyway:
                    return False
                in_use = None
        self._set_project(project, Path(path))
        self._disk_stamp = _disk_stamp(path)
        self.clear_recovery_backup()
        prefs.add_recent_file(path)
        prefs.set_last_dir(Path(path).parent)
        self._rebuild_recent_menu()
        opened = f"Opened {name}. Repaired: {'; '.join(repairs)}." if repairs else f"Opened {name}"
        self.status_message(in_use or opened)
        return True

    def save_project(self, path=None):
        path = path or self._path
        if path is None:
            return self.save_project_as()
        path = Path(path)
        if path == self._path and self._disk_stamp is not None:
            now = _disk_stamp(path)
            if now is not None and now != self._disk_stamp:
                box = QMessageBox(QMessageBox.Warning, theme.APP_NAME,
                                  f"{path.name} was changed on disk after you opened it.", QMessageBox.NoButton, self)
                box.setInformativeText(f"Saving will replace those changes. The previous file is kept as {path.name}.bak.")
                overwrite = box.addButton("Overwrite", QMessageBox.AcceptRole)
                save_as = box.addButton("Save As…", QMessageBox.ActionRole)
                box.addButton(QMessageBox.Cancel)
                box.exec()
                if box.clickedButton() is save_as:
                    return self.save_project_as()
                if box.clickedButton() is not overwrite:
                    return False
        new_lock = self._path != path
        if new_lock and filelock.acquire(path, self._session_id) is not None:
            box = QMessageBox(QMessageBox.Warning, theme.APP_NAME,
                              f"{path.name} is open in another XYplane window.", QMessageBox.NoButton, self)
            box.setInformativeText("Saving here can overwrite changes saved there.")
            save_anyway = box.addButton("Save Anyway", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is not save_anyway:
                return False
        try:
            xypfile.save(self._project, path, keep_backup=True)
        except Exception as e:
            if new_lock:
                filelock.release(path, self._session_id)
            self.show_error(f"Could not save {path.name}.", str(e))
            return False
        if self._path is not None and self._path != path:
            filelock.release(self._path, self._session_id)
        if self._path != path:
            filelock.acquire(path, self._session_id)
        self._path = path
        self._disk_stamp = _disk_stamp(path)
        self.undo_stack.setClean()
        self.mark_modified(False)
        self._update_title()
        self.clear_recovery_backup()
        prefs.add_recent_file(path)
        prefs.set_last_dir(path.parent)
        self._rebuild_recent_menu()
        self.status_message(f"Saved {path.name}")
        return True

    def save_project_as(self, path=None):
        if path is None:
            start = str(self._path) if self._path else str(Path(self._start_dir()) / "Untitled.xyp")
            path, _ = QFileDialog.getSaveFileName(self, "Save project as", start, FILE_FILTER)
            if not path:
                return False
        path = Path(path)
        if path.suffix.lower() != ".xyp":
            path = path.with_suffix(".xyp")
        return self.save_project(path)

    def new_item(self, kind):
        """Add a folder, book, graph, board or note to the tree as one undo step and open it."""
        label = _KINDS[kind][2]
        node = _make_node(kind, self.next_name(label))
        self.push_add_nodes([node], f"New {label}")
        self.open_item(node)
        return node

    # Tree API

    def target_folder(self):
        """The folder new items go into: the working folder. Selecting a folder or an item in it makes that
        folder the working folder; it stays when the selection goes away. Clicking the empty part of the tree
        or an item at the top makes the root the working folder."""
        folder = self._work_folder
        item = self._tree_items.get(folder.id) if folder is not None else None
        # A deleted folder, or one of a project that was closed, leaves the root.
        if item is None or item.data(0, Qt.UserRole) is not folder:
            return self._project.root
        return folder

    def folder_of(self, node):
        """The folder that holds `node`, or the root."""
        return self.parent_folder(node) or self._project.root

    def _on_tree_current_changed(self, current, _previous):
        if current is None:
            return
        node = current.data(0, Qt.UserRole)
        self._set_work_folder(node if isinstance(node, Folder) else self.folder_of(node))

    def _set_work_folder(self, folder):
        self._work_folder = None if folder is self._project.root else folder
        self._update_tree_marks()

    def add_nodes(self, folder, nodes):
        """Append nodes to `folder` (None: the root) and show them in the tree. Not on the undo stack;
        use push_add_nodes for an undoable change. Emits project_changed."""
        folder = self._project.root if folder is None else folder
        parent_item = self._tree_items.get(folder.id)
        if parent_item is None:
            raise ValueError("folder is not in the project")
        folder.children.extend(nodes)
        for node in nodes:
            item = self._add_tree_item(parent_item, node)
            if isinstance(node, Folder):
                self._add_children(item, node)
                item.setExpanded(True)
        parent_item.setExpanded(True)
        self.project_changed.emit(self._project)

    def remove_nodes(self, nodes):
        """Take nodes out of the project and the tree, and close their tabs, and those of their children.
        Not on the undo stack. Emits project_changed."""
        for node in nodes:
            parent = self.parent_folder(node)
            if parent is None:
                continue
            parent.children[:] = [c for c in parent.children if c is not node]
            item = self._tree_items.get(node.id)
            for sub in (node, *(iter_nodes(node) if isinstance(node, Folder) else ())):
                self.close_item(sub)
                self._tree_items.pop(sub.id, None)
            if item is not None:
                (item.parent() or self._tree.invisibleRootItem()).removeChild(item)
        self.project_changed.emit(self._project)

    def refresh_tree(self):
        """Rebuild the tree from the project. Its one top row is the project, named after the file."""
        self._tree.clear()
        self._tree_items.clear()
        root = self._add_tree_item(None, self._project.root)
        root.setText(0, self.project_title())
        root.setFlags(root.flags() & ~Qt.ItemIsDragEnabled)
        self._add_children(root, self._project.root)
        root.setExpanded(True)
        self._nest_result_graphs()

    def project_title(self):
        return self._path.stem if self._path else "Untitled"

    def _open_tree_item(self, item, _column):
        self.open_item(item.data(0, Qt.UserRole))

    def _on_tree_item_clicked(self, item, _column):
        if QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return
        node = item.data(0, Qt.UserRole)
        if node is not None and not isinstance(node, Folder):
            self.open_item(node)

    def push_add_nodes(self, nodes, text, folder=None):
        """Add nodes to `folder` (default: target_folder()) as one undo step named `text`, and select the first."""
        folder = self.target_folder() if folder is None else folder
        root = self._project.root
        if folder is root and any(not isinstance(n, Folder) for n in nodes):
            # Only folders lie right under the project: the items go into its first folder, or a new one.
            folder = next((c for c in root.children if isinstance(c, Folder)), None)
            if folder is None:
                with self.undo_stack.group_changes(text):
                    folder = Folder(self.next_name("Folder"))
                    self.undo_stack.push(AddNodesCommand(self, root, [folder], text))
                    self.undo_stack.push(AddNodesCommand(self, folder, nodes, text))
                return self._select_first(nodes)
        self.undo_stack.push(AddNodesCommand(self, folder, nodes, text))
        self._select_first(nodes)

    def _select_first(self, nodes):
        item = self._tree_items.get(nodes[0].id) if nodes else None
        if item is not None:
            self._tree.setCurrentItem(item)

    def _insert_node(self, folder, index, node):
        """Put `node` back at place `index` of `folder`, with its tree row. No signal."""
        parent_item = self._tree_items.get(folder.id)
        if parent_item is None:
            raise ValueError("folder is not in the project")
        folder.children.insert(index, node)
        item = self._add_tree_item(parent_item, node, index)
        if isinstance(node, Folder):
            self._add_children(item, node)
            item.setExpanded(True)
        parent_item.setExpanded(True)

    def top_level_nodes(self, nodes):
        """`nodes` without those inside another of them (a folder takes its items along), in tree order."""
        chosen = {n.id for n in nodes}
        out = []
        for node in iter_nodes(self._project.root):
            if node.id not in chosen:
                continue
            parent = self.parent_folder(node)
            inside = False
            while parent is not None and parent is not self._project.root:
                if parent.id in chosen:
                    inside = True
                    break
                parent = self.parent_folder(parent)
            if not inside:
                out.append(node)
        return out

    def push_move_nodes(self, nodes, folder, text=None):
        """Move nodes into `folder` as one undo step; their tabs stay open. Nodes inside a moved folder go with
        it. Returns the nodes that moved."""
        # A result graph moves with the graph it sits under, never on its own.
        parents = result_parents(self._project.root)
        nodes = [n for n in self.top_level_nodes(nodes) if n.id not in parents]
        moving = {n.id for n in nodes}
        for node in iter_nodes(self._project.root):
            if node.id in parents and parents[node.id].id in moving:
                moving.add(node.id)
                nodes.append(node)
        nodes = [n for n in nodes if self.parent_folder(n) is not folder]
        if not nodes or not self._tree.can_move([n.id for n in nodes], folder):
            return []
        if text is None:
            text = f"Move {nodes[0].name}" if len(nodes) == 1 else f"Move {len(nodes)} items"
        self.set_overview(False)
        self.undo_stack.push(MoveNodesCommand(self, nodes, folder, text))
        return nodes

    def _on_nodes_dropped(self, ids, folder):
        by_id = {n.id: n for n in iter_nodes(self._project.root)}
        nodes = [by_id[i] for i in ids if i in by_id]
        if self.push_move_nodes(nodes, folder):
            self._set_work_folder(folder)
            self._select_first(nodes)

    def _move_node(self, node, folder, index=None):
        """Put `node` and its tree row into `folder` at `index` (None: the end). Open tabs stay. No signal."""
        old = self.parent_folder(node)
        old.children[:] = [c for c in old.children if c is not node]
        item = self._tree_items[node.id]
        (item.parent() or self._tree.invisibleRootItem()).removeChild(item)
        target = self._tree_items[folder.id]
        if index is None:
            folder.children.append(node)
            target.addChild(item)
        else:
            folder.children.insert(index, node)
            target.insertChild(min(index, target.childCount()), item)
        # A row taken out of the tree comes back folded.
        inside = iter_nodes(node) if isinstance(node, Folder) else ()
        for row in (item, *(self._tree_items.get(n.id) for n in inside)):
            if row is not None and isinstance(row.data(0, Qt.UserRole), Folder):
                row.setExpanded(True)
        target.setExpanded(True)

    def push_remove_nodes(self, nodes, text=None):
        """Delete nodes from the project as one undo step. Undo puts them back where they were and opens their
        tabs again. Nodes inside a deleted folder are left out of `nodes`. Returns the nodes that were deleted."""
        nodes = self.top_level_nodes(nodes)
        if not nodes:
            return []
        if text is None:
            text = f"Delete {nodes[0].name}" if len(nodes) == 1 else f"Delete {len(nodes)} items"
        # Undo and Redo use the Overview stack while the Overview is on, which would hide this step.
        self.set_overview(False)
        self.undo_stack.push(RemoveNodesCommand(self, nodes, text))
        return nodes

    def open_tab_places(self, nodes):
        """Where the tabs of `nodes` (and of what is inside folders) are: [(node, area number, tab number)];
        both numbers are None for a detached window."""
        out = []
        areas = self.tab_areas
        for top in nodes:
            for node in (top, *(iter_nodes(top) if isinstance(top, Folder) else ())):
                widget = self._open.get(node.id)
                if widget is None:
                    continue
                area = self._area_of(widget)
                if area is None:
                    out.append((node, None, None))
                else:
                    out.append((node, areas.index(area), area.indexOf(widget)))
        return out

    def restore_tab_places(self, places):
        """Open the tabs of `open_tab_places` again, each in its area at its place. An area that is gone since
        then is replaced by the active one."""
        before, was_overview = self.current_editor(), self._overview_on
        order = sorted(places, key=lambda p: (p[1] is None, p[1] or 0, p[2] or 0))
        self._restore_tab_places(order)
        # open_item turns the Overview off and makes each reopened tab current; the user's view comes back.
        if was_overview:
            self.set_overview(True)
        elif before is not None and isValid(before):
            win = self.detached_window_of(before)
            if win is not None:
                self._activate_detached(win)
            elif (area := self._area_of(before)) is not None:
                self._set_active(area)
                area.setCurrentWidget(before)

    def _restore_tab_places(self, order):
        for node, area_number, index in order:
            widget = self.open_item(node)
            if widget is None:
                continue
            if area_number is None:
                self.detach_tab(widget)
                continue
            areas = self.tab_areas
            source = self._area_of(widget)
            if area_number >= len(areas):
                continue
            target = areas[area_number]
            if target is not source:
                self._move_tab(widget, source, target)
            target.tabBar().moveTab(target.indexOf(widget), min(index, target.count() - 1))

    def delete_items(self, nodes):
        """Delete tree items as one undo step. A Book that graphs still use is deleted only after a question that
        lists those graphs. Returns False when the user said no or nothing was deleted."""
        nodes = self.top_level_nodes(nodes)
        if not nodes:
            return False
        gone = [n for top in nodes for n in (top, *(iter_nodes(top) if isinstance(top, Folder) else ()))]
        gone_graphs = [n for n in gone if isinstance(n, Graph)]
        used = {}
        for node in gone:
            if isinstance(node, Book):
                graphs = graphs_using_book(self._project, node, gone_graphs)
                if graphs:
                    used[node.name] = [g.name for g in graphs]
        if used and not self._confirm_delete(used):
            return False
        return bool(self.push_remove_nodes(nodes))

    def delete_selected_items(self):
        return self.delete_items(self._selected_tree_nodes())

    def open_selected_item(self):
        nodes = self._selected_tree_nodes()
        if len(nodes) == 1 and not isinstance(nodes[0], Folder):
            return self.open_item(nodes[0])
        return None

    def rename_item(self, node, new_name):
        """Rename a project tree node as one undo step."""
        if node is None:
            return False
        new_name = str(new_name).strip()
        if not new_name or new_name == node.name:
            return False
        self.undo_stack.push(RenameNodeCommand(self, node, new_name))
        self.mark_modified()
        return True

    def rename_selected_item(self):
        """Open the name of the one selected tree row for typing, as a double click does."""
        nodes = self._selected_tree_nodes()
        item = self._tree_items.get(nodes[0].id) if len(nodes) == 1 else None
        if item is None:
            return False
        # From the right-click menu the menu still holds the focus now, and losing focus would close the field.
        QTimer.singleShot(0, lambda: isValid(item) and self._tree.start_rename(item))
        return True

    def duplicate_items(self, nodes):
        """Duplicate `nodes` into their parent folders as one undo step. Returns the created copies."""
        nodes = [n for n in self.top_level_nodes(nodes) if n is not None]
        if not nodes:
            return []
        label = f"Duplicate {nodes[0].name}" if len(nodes) == 1 else f"Duplicate {len(nodes)} items"
        by_folder = {}
        clones = []
        used = {n.name for n in iter_nodes(self._project.root)}
        for node in nodes:
            parent = self.parent_folder(node) or self._project.root
            name = self._unique_name(_KINDS[kind_of(node)][2], used)
            used.add(name)
            clone = _clone_node(node, name)
            by_folder.setdefault(parent.id, (parent, []))[1].append(clone)
            clones.append(clone)
        with self.undo_stack.group_changes(label):
            for folder, group in by_folder.values():
                self.push_add_nodes(group, label, folder=folder)
        if len(clones) == 1 and not isinstance(clones[0], Folder):
            self.open_item(clones[0])
        return clones

    def duplicate_selected_items(self):
        return self.duplicate_items(self._selected_tree_nodes())

    def _confirm_delete(self, used):
        """Ask before deleting Books that graphs use. `used` maps a Book name to the names of those graphs."""
        lines = []
        for book, graphs in used.items():
            shown = ", ".join(graphs[:8]) + (f" and {len(graphs) - 8} more" if len(graphs) > 8 else "")
            lines.append(f"{book}: {shown}")
        names = ", ".join(used)
        box = QMessageBox(QMessageBox.Warning, theme.APP_NAME, f"Delete {names}?", QMessageBox.NoButton, self)
        box.setInformativeText("These graphs read data from it:\n" + "\n".join(lines)
                               + "\n\nYou can undo the deletion.")
        box.addButton("Delete", QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is not cancel

    def _tree_menu(self, pos):
        item = self._tree.itemAt(pos)
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        if item is not None and item.data(0, Qt.UserRole) is self._project.root:
            self._tree.setCurrentItem(item)
            item = None
        if item is None:
            for cid in ("file.new_folder", "file.new_book", "file.new_graph", "file.new_board", "file.new_note"):
                menu.addAction(self.commands.action(cid))
            menu.popup(self._tree.viewport().mapToGlobal(pos))
            return
        if not item.isSelected():
            self._tree.setCurrentItem(item)
        node = item.data(0, Qt.UserRole)
        if isinstance(node, Folder):
            new_menu = menu.addMenu("New")
            for cid in ("file.new_folder", "file.new_book", "file.new_graph", "file.new_board", "file.new_note"):
                new_menu.addAction(self.commands.action(cid))
        else:
            menu.addAction(self.commands.action("tree.open"))
        menu.addSeparator()
        menu.addAction(self.commands.action("tree.rename"))
        menu.addAction(self.commands.action("tree.duplicate"))
        menu.addSeparator()
        menu.addAction(self.commands.action("tree.delete"))
        menu.popup(self._tree.viewport().mapToGlobal(pos))

    def confirm_discard(self):
        if not self.isWindowModified():
            return True
        box = QMessageBox(QMessageBox.Question, theme.APP_NAME, "Save changes to the project first?",
                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, self)
        answer = box.exec()
        if answer == QMessageBox.Save:
            return self.save_project()
        return answer == QMessageBox.Discard

    def show_error(self, text, details=""):
        self.status_message(text)
        box = QMessageBox(QMessageBox.Warning, theme.APP_NAME, text, QMessageBox.Close, self)
        if details:
            box.setInformativeText(details)
        box.exec()

    def event(self, event):
        # Without this a detached window stays the target of status messages after the user goes back to
        # the main window.
        if event.type() == QEvent.WindowActivate:
            self._leave_detached()
        return super().event(event)

    def closeEvent(self, event):
        if self.confirm_discard():
            if self._persist_window_state:
                self.save_window_state()
            self._autosave_timer.stop()
            self._backup_soon.stop()
            self.clear_recovery_backup()
            if self._path is not None:
                filelock.release(self._path, self._session_id)
            self.closing.emit()
            for win in list(self._detached.values()):
                self._discard_detached(win)
            super().closeEvent(event)
        else:
            event.ignore()

    # Setup

    def _register_commands(self):
        r = self.commands.register
        r(Command("file.new", "New project", "New_Project", "Ctrl+N", "Start a new project in a new XYplane window",
                    self.new_project))
        r(Command("file.open", "Open", "Open", "Ctrl+O", "Open a project file", self.open_project))
        r(Command("file.save", "Save", "Save", "Ctrl+S", "Save the project", self.save_project))
        r(Command("file.save_as", "Save As", "Save_As", "Ctrl+Shift+S",
                  "Save the project under a new name", self.save_project_as))
        r(Command("file.new_folder", "New Folder", "New_Folder", "", "Add a folder to the project",
                  lambda: self.new_item("folder")))
        r(Command("file.new_book", "New Book", "New_Book", "Ctrl+B", "Add a data book to the project",
                  lambda: self.new_item("book")))
        r(Command("file.new_graph", "New Graph", "New_Graph", "", "Add an empty graph to the project",
                  lambda: self.new_item("graph")))
        r(Command("file.new_board", "New Board", "New_Board", "", "Add a board to the project",
                  lambda: self.new_item("board")))
        r(Command("file.new_note", "New Note", "New_Note", "", "Add a note to the project",
                  lambda: self.new_item("note")))
        r(Command("view.overview", "Overview", "Board", "", "See all graphs of the project on one screen",
                  self.toggle_overview, lambda: self._overview_factory is not None))
        r(Command("tree.open", "Open", "", "", "Open the selected item in a tab",
                  self.open_selected_item, self._can_open_tree_item))
        r(Command("tree.rename", "Rename", "", "", "Rename the selected item (F2)",
                  self.rename_selected_item, self._can_rename_tree_item))
        r(Command("tree.duplicate", "Duplicate", "", "", "Duplicate the selected items in the Project tree",
                  self.duplicate_selected_items, self._has_tree_selection))
        r(Command("tree.delete", "Delete", "Delete", "", "Delete the selected items of the Project tree",
                  self.delete_selected_items, self._has_tree_selection))
        r(Command("window.detach", "Move to new window", "Detach_Tab", "", "Show the current tab in a window of its own",
                  lambda: self.detach_tab(self._tabs.currentWidget()), self._can_detach_current))
        r(Command("window.return", "Return to main window", "Detach_Tab", "",
                  "Bring the editor of a separate window back as a tab", self.return_to_main,
                  lambda: bool(self._detached)))
        r(Command("file.settings", "Settings", "Settings", "", "Change XYplane settings", self.show_settings))
        r(Command("file.exit", "Exit", "", "Ctrl+Q", "Close XYplane", self.close))
        r(Command("edit.undo", "Undo", "Undo", "Ctrl+Z", "Undo the last change",
                  lambda: self.active_undo_stack.undo(), lambda: self.active_undo_stack.canUndo()))
        r(Command("edit.redo", "Redo", "Redo", "Ctrl+Y", "Redo the change you undid",
                  lambda: self.active_undo_stack.redo(), lambda: self.active_undo_stack.canRedo()))
        r(Command("app.palette", "Search commands", "Command_Search", "Ctrl+K",
                  "Find and run any command", self.show_palette))
        r(Command("help.docs", "Documentation", "Help", "", "Open XYplane documentation",
                  lambda: QDesktopServices.openUrl(QUrl("https://bokchoichalie.github.io/XYplane/"))))
        r(Command("help.guides", "DOE & Reliability Guides…", "Help", "",
                  "Interactive step-by-step guides for DOE and Reliability",
                  self._show_guides))
        r(Command("help.shortcuts", "Keyboard Shortcuts", "", "", "Show keyboard shortcuts",
                  self._show_shortcuts))
        r(Command("help.updates", "Check for Updates", "", "", "Check GitHub for a newer version of XYplane",
                  self.check_for_updates))
        r(Command("help.report", "Report a Problem", "", "", "Open GitHub issues to report a problem",
                  lambda: QDesktopServices.openUrl(QUrl("https://github.com/bokchoichalie/XYplane/issues"))))
        r(Command("file.recovered", "Open Recovered Folder", "", "",
                  "Open the folder that keeps the last state of each session that ended without closing",
                  self.open_recovered_folder))
        r(Command("help.logs", "Open Logs Folder", "", "", "Open the folder where crash logs are saved",
                  self.open_logs_folder))
        r(Command("help.about", "About XYplane", "Help", "", "Show the version",
                  self._show_about))

    # The commands are registered before the body exists, so these read state that may not be there yet.
    def _selected_tree_nodes(self):
        tree = getattr(self, "_tree", None)
        if tree is None:
            return []
        # The project row names the file; it is not renamed, copied or deleted as an item.
        return [i.data(0, Qt.UserRole) for i in tree.selectedItems()
                if i.data(0, Qt.UserRole) is not None and i.data(0, Qt.UserRole) is not self._project.root]

    def _has_tree_selection(self):
        return bool(self._selected_tree_nodes())

    def _can_rename_tree_item(self):
        return len(self._selected_tree_nodes()) == 1

    def _can_open_tree_item(self):
        nodes = self._selected_tree_nodes()
        return len(nodes) == 1 and not isinstance(nodes[0], Folder)

    def _can_detach_current(self):
        return (self._active_tabs is not None and self._active_detached is None and not self._overview_on
                and self._active_tabs.currentWidget() is not None)

    def show_palette(self):
        self._palette.popup()

    def show_settings(self):
        from xyplane.ui.settings_dialog import SettingsDialog
        dialog = SettingsDialog(self)
        dialog.exec()
        dialog.deleteLater()
        self._refresh_autosave_timer()
        from xyplane.ui.board import BoardPanel
        for panel in self.findChildren(BoardPanel):
            panel.load()

    def start_autosave(self):
        self._autosave_active = True
        self._refresh_autosave_timer()

    def _refresh_autosave_timer(self):
        if self._autosave_active and prefs.autosave_enabled():
            self._autosave_timer.start(prefs.autosave_interval_min() * 60_000)
        else:
            self._autosave_timer.stop()
            self._backup_soon.stop()

    def _schedule_backup(self, *_):
        # Each change restarts the wait, so a run of edits writes one backup after it ends.
        if self._autosave_active and prefs.autosave_enabled():
            self._backup_soon.start()

    def save_recovery_backup(self):
        if not self.isWindowModified():
            return None
        try:
            return recovery.save_backup(self._session_id, self._project, self._path)
        except Exception:
            log.warning("Could not save recovery backup", exc_info=True)
            return None

    def clear_recovery_backup(self):
        recovery.clear_backup(self._session_id)

    def _log_unexpected(self, context):
        # A failed log write must not hide the original problem from the user.
        try:
            crashlog.write_crash_log(*sys.exc_info(), context=context)
        except Exception:
            pass

    def recover_backup(self, entry):
        try:
            project = keep_items_in_folders(xypfile.load(entry.xyp_path))
        except (xypfile.XypError, OSError) as e:
            self.show_error(f"Could not recover {entry.title}.", str(e))
            return False
        except Exception:
            self._log_unexpected("recover_backup")
            self.show_error(f"Could not recover {entry.title}.", "The backup is damaged.")
            return False
        self._set_project(project, None)
        self.mark_modified(True)
        recovery.discard_backup(entry)
        self.status_message("Recovered unsaved project")
        return True

    def check_recovery(self):
        entries = recovery.pending_backups(exclude_session_id=self._session_id)
        if not entries:
            return False
        entry = entries[0]
        # A copy stays whatever the answer, so Discard never loses the last state of a session.
        try:
            kept = recovery.keep_copies(entries)
        except OSError:
            log.warning("Could not keep a copy of the recovery backups", exc_info=True)
            kept = []
        box = QMessageBox(
            QMessageBox.Question,
            theme.APP_NAME,
            "An unsaved recovery backup was found from a previous session.",
            QMessageBox.NoButton,
            self,
        )
        source_info = f"\nSource: {entry.source_path}" if entry.source_path else ""
        kept_info = f"\n\nA copy is kept in {kept[0].parent}" if kept else ""
        box.setInformativeText(f"Project: {entry.title}\nSaved: {entry.saved_at}{source_info}{kept_info}")
        recover_btn = box.addButton("Recover", QMessageBox.AcceptRole)
        discard_btn = box.addButton("Discard", QMessageBox.DestructiveRole)
        later_btn = box.addButton("Later", QMessageBox.RejectRole)
        box.setDefaultButton(recover_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked == recover_btn:
            return self.recover_backup(entry)
        if clicked == discard_btn:
            for item in entries:
                recovery.discard_backup(item)
        elif clicked == later_btn:
            pass
        return False

    def open_recovered_folder(self):
        directory = recovery.kept_dir()
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def open_logs_folder(self):
        directory = crashlog.logs_dir()
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def check_for_updates(self):
        if self._update_check_running:
            return
        self._update_check_running = True
        self.status_message("Checking for updates…")
        signals = _UpdateCheckSignals(self)
        worker = _UpdateCheckWorker(signals)
        signals.finished.connect(self._on_update_check_finished)
        signals.finished.connect(signals.deleteLater)
        QThreadPool.globalInstance().start(worker)

    def _on_update_check_finished(self, result):
        if not isValid(self):
            return
        self._update_check_running = False
        if result.status == "update_available":
            box = QMessageBox(
                QMessageBox.Information,
                theme.APP_NAME,
                "A new version of XYplane is available.",
                QMessageBox.NoButton,
                self,
            )
            box.setInformativeText(
                f"Current version: {result.current_version}\nLatest version: {result.latest_version}"
            )
            download_btn = box.addButton("Download", QMessageBox.AcceptRole)
            box.addButton("Close", QMessageBox.RejectRole)
            box.setDefaultButton(download_btn)
            box.exec()
            if box.clickedButton() == download_btn:
                QDesktopServices.openUrl(QUrl(result.release_url))
            self.status_message(f"Update available: {result.latest_version}")
        elif result.status == "up_to_date":
            QMessageBox.information(
                self,
                theme.APP_NAME,
                f"XYplane is up to date.\n\nCurrent version: {result.current_version}",
            )
            self.status_message("XYplane is up to date")
        else:
            box = QMessageBox(
                QMessageBox.Warning,
                theme.APP_NAME,
                "Could not check for updates.",
                QMessageBox.NoButton,
                self,
            )
            box.setInformativeText(result.error)
            open_btn = box.addButton("Open Releases Page", QMessageBox.AcceptRole)
            box.addButton("Close", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() == open_btn:
                QDesktopServices.openUrl(QUrl(updater.RELEASES_PAGE_URL))
            self.status_message("Could not check for updates")

    def save_window_state(self, settings=None):
        prefs.save_window_state(self, settings)

    def restore_window_state(self, settings=None):
        prefs.restore_window_state(self, settings)

    def _rebuild_recent_menu(self):
        if self._recent_menu is None:
            return
        self._recent_menu.clear()
        recent = prefs.prune_recent_files()
        if not recent:
            empty = self._recent_menu.addAction("(No recent projects)")
            empty.setEnabled(False)
            return
        for idx, file_path in enumerate(recent, start=1):
            p = Path(file_path)
            action = self._recent_menu.addAction(f"{idx}. {p.name}")
            action.setToolTip(str(p))
            action.triggered.connect(lambda _checked=False, target=file_path: self._open_recent(target))
        self._recent_menu.addSeparator()
        clear_act = self._recent_menu.addAction("Clear Recent")
        clear_act.triggered.connect(self._clear_recent)

    def _open_recent(self, path):
        if not Path(path).is_file():
            prefs.remove_recent_file(path)
            self._rebuild_recent_menu()
            self.show_error(f"Could not open {Path(path).name}.", "The file no longer exists.")
            return False
        return self.open_project(path)

    def _clear_recent(self):
        prefs.clear_recent_files()
        self._rebuild_recent_menu()

    def _show_shortcuts(self):
        key = shortcut_text
        QMessageBox.information(
            self,
            "Keyboard Shortcuts",
            f"{key('Ctrl+N')} — New project\n"
            f"{key('Ctrl+O')} — Open project\n"
            f"{key('Ctrl+S')} — Save project\n"
            f"{key('Ctrl+Z')} / {key('Ctrl+Y')} — Undo / Redo\n"
            f"{key('Ctrl+K')} — Search commands\n"
            f"{key('Ctrl+=')} / {key('Ctrl+-')} / {key('Ctrl+0')} / {key('Ctrl+1')} — Zoom in / out / Fit / 100%\n"
            "F2 — Rename selected Project tree item\n"
            "Delete — Delete selected Project tree items",
        )

    def _build_about_dialog(self):
        box = QMessageBox(self)
        box.setWindowTitle(f"About {theme.APP_NAME}")
        box.setText(about_text())
        box.setStandardButtons(QMessageBox.Ok)
        logo_path = theme.ROOT / "branding" / "png" / "light" / "xyplane-icon-light-128x128.png"
        if logo_path.is_file():
            pixmap = QPixmap(str(logo_path))
            if not pixmap.isNull():
                box.setIconPixmap(
                    pixmap.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
        return box

    def _show_about(self):
        self._build_about_dialog().exec()

    def _show_guides(self, topic=None):
        from xyplane.ui.guides import GuidesDialog
        dlg = GuidesDialog(self, topic=topic if isinstance(topic, str) else None)
        dlg.exec()
        dlg.deleteLater()

    def _build_menus(self):
        row = QWidget()
        row.setObjectName("MenuRow")
        row.setAttribute(Qt.WA_StyledBackground, True)
        row.setFixedHeight(30)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(0)

        # With a parent: on macOS a new menu bar is hidden, and setNativeMenuBar shows it again only inside a widget.
        bar = QMenuBar(row)
        bar.setNativeMenuBar(False)
        self._menus = {name: bar.addMenu(name) for name in MENU_NAMES}
        layout.addWidget(bar)
        layout.addSpacing(6)
        layout.addWidget(_KitCommandButton(self.commands, "edit.undo", history=True))
        layout.addSpacing(2)
        layout.addWidget(_KitCommandButton(self.commands, "edit.redo", history=True))
        layout.addStretch(1)
        search = _SearchBox("Search commands", shortcut_text("Ctrl+K"))
        search.clicked.connect(self.show_palette)
        layout.addWidget(search)
        self.setMenuWidget(row)

        file_menu = self._menus["File"]
        self.add_to_menu("File", "file.new")
        self.add_to_menu("File", "file.open")
        self._recent_menu = file_menu.addMenu("Open Recent")
        self._recent_menu.aboutToShow.connect(self._rebuild_recent_menu)
        self._rebuild_recent_menu()
        self.add_to_menu("File", "file.recovered")
        self.add_to_menu("File", "file.save")
        self.add_to_menu("File", "file.save_as")
        file_menu.addSeparator()
        for command_id in ("file.new_folder", "file.new_book", "file.new_graph", "file.new_board", "file.new_note"):
            self.add_to_menu("File", command_id)
        file_menu.addSeparator()
        self.add_to_menu("File", "file.settings")
        self.add_to_menu("File", "file.exit")
        for command_id in ("help.docs", "help.guides", "help.shortcuts", "help.updates", "help.report", "help.logs",
                           "app.palette", "help.about"):
            self.add_to_menu("Help", command_id)

    def _build_toolbar(self):
        self._toolbar = QToolBar("Tools")
        self._toolbar.setObjectName("Tools")
        self._toolbar.setMovable(False)
        self._toolbar.setFloatable(False)
        self._toolbar.setIconSize(QSize(24, 24))
        self._toolbar.setFixedHeight(44)
        # The side gap of the bar; the bottom 1 px is its rule, so the buttons sit in the middle above it.
        self._toolbar.setContentsMargins(8, 0, 8, 1)
        self.addToolBar(Qt.TopToolBarArea, self._toolbar)
        for command_id in ("file.new", "file.open", "file.save"):
            self.add_to_toolbar(command_id)
        self.add_toolbar_separator()
        # Shown for every tab: a new book and Import (added next to it by the import module) are how data comes in.
        self.add_to_toolbar("file.new_book")
        self.add_toolbar_separator()
        action = self.commands.action("view.overview")
        action.setCheckable(True)
        button = self.add_to_toolbar("view.overview")
        button.setObjectName("OverviewToggle")
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        # Plain while off, orange while on, as the kit toggle. The label and the icon come from the command.
        button.set_look(_toolbar_looks()["overview"])
        self.add_toolbar_separator()

    def _build_body(self):
        self._project_panel = ProjectPanel(self.commands, (
            "file.new_folder", "file.new_book", "file.new_graph", "file.new_board"))
        self._tree = self._project_panel.tree
        self._tree.itemActivated.connect(self._open_tree_item)
        self._tree.itemClicked.connect(self._on_tree_item_clicked)
        self._tree.delete_requested.connect(self.delete_selected_items)
        self._tree.rename_requested.connect(self.rename_selected_item)
        self._tree.renamed.connect(self.rename_item)
        self._tree.nodes_dropped.connect(self._on_nodes_dropped)
        self._tree.itemSelectionChanged.connect(self.commands.refresh)
        self._tree.items_by_id = self._tree_items
        for signal in (self._tree.itemExpanded, self._tree.itemCollapsed):
            signal.connect(lambda item: item.setIcon(0, self._tree_icon(item.data(0, Qt.UserRole), item)))
        self._tree.currentItemChanged.connect(self._on_tree_current_changed)
        self._tree.empty_clicked.connect(lambda: self._set_work_folder(self._project.root))
        self._tree.itemSelectionChanged.connect(self._update_tree_marks)
        self.project_changed.connect(self._nest_result_graphs)
        self.project_changed.connect(self._update_tree_marks)
        # Applying or removing an analysis changes which graph a result graph sits under, without a tree change.
        self.undo_stack.indexChanged.connect(lambda *_: (self._nest_result_graphs(), self._update_tree_marks()))
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._tree_menu)
        self._assistant = AssistantPanel()

        left = QSplitter(Qt.Vertical)
        left.setObjectName("SideSplit")
        left.setHandleWidth(4)
        left.setChildrenCollapsible(False)
        left.addWidget(self._project_panel)
        left.addWidget(self._assistant)
        left.setStretchFactor(0, 1)
        left.setStretchFactor(1, 0)
        self._left_split = left
        self._assistant.collapsed_changed.connect(self._on_assistant_toggled)

        self._tab_split = QSplitter(Qt.Horizontal)
        self._tab_split.setChildrenCollapsible(False)
        # The same gap as the handles beside the work area, so the tabs do not touch the toolbar line.
        self._tab_split.setContentsMargins(0, TAB_TOP_GAP, 0, 0)
        self._active_tabs = self._new_tabs()
        self._tab_split.addWidget(self._active_tabs)
        self._empty = QLabel("Open an item from the Project panel.")
        self._empty.setObjectName("EmptyHint")
        self._empty.setAlignment(Qt.AlignCenter)
        self._center = QStackedWidget()
        self._center.setObjectName("Center")
        self._center.addWidget(self._empty)
        self._center.addWidget(self._tab_split)

        self._properties = PropertiesPanel()
        self._analysis = AnalysisPanel()
        self._analysis.collapsed_changed.connect(self._on_analysis_toggled)
        self._properties.collapsed_changed.connect(self._on_properties_toggled)
        right = QSplitter(Qt.Vertical)
        right.setObjectName("RightSplit")
        right.setHandleWidth(1)
        right.setChildrenCollapsible(False)
        right.addWidget(self._analysis)
        right.addWidget(self._properties)
        right.setStretchFactor(0, 0)
        right.setStretchFactor(1, 1)
        self._right_split = right
        for widget in (self._properties, right):
            widget.setMinimumWidth(240)
            widget.setMaximumWidth(400)
        self._project_panel.setMinimumWidth(160)

        split = QSplitter(Qt.Horizontal)
        # The side columns draw their own frames, so the handles between them and the work area draw no line.
        split.setObjectName("MainSplit")
        split.setChildrenCollapsible(False)
        split.addWidget(left)
        split.addWidget(self._center)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 0)
        split.setSizes([232, 768, 280])
        self._split = split

        self._compact_panels = False
        self._normal_panel_widths = (232, 280)
        split.splitterMoved.connect(self._remember_panel_widths)
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._panel_buttons = []
        for side, panel, name, icon in (
            ("left", left, "Project", "Show_Project_Tree"),
            ("right", right, "Properties", "Show_Properties"),
        ):
            rail = QWidget()
            rail.setFixedWidth(40)
            rail.setStyleSheet(f"background: {theme.PANEL};")
            column = QVBoxLayout(rail)
            column.setContentsMargins(4, 4, 4, 4)
            button = kit.toolbar_button(theme.icon(icon), kit.tip_text(name, "", f"Show or hide the {name} panel"),
                                        checkable=True)
            button.setAccessibleName(name)
            button.toggled.connect(lambda visible, p=panel: self._toggle_panel(p, visible))
            column.addWidget(button)
            column.addStretch()
            self._panel_buttons.append((rail, button, panel))
            row.addWidget(rail)
            rail.hide()
            if side == "left":
                row.addWidget(split, 1)
        self.setCentralWidget(host)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "_panel_buttons"):
            return
        compact = self.width() <= 1100
        if compact != self._compact_panels:
            self._set_compact_panels(compact)

    def _set_compact_panels(self, compact):
        """A narrow window hides the side panels behind rail buttons. An opened panel takes its place in the row
        again and the work area gets narrower, so the panel never covers the graph."""
        self._compact_panels = compact
        for rail, button, panel in self._panel_buttons:
            button.blockSignals(True)
            button.setChecked(False)
            button.blockSignals(False)
            rail.setVisible(compact)
            panel.setVisible(not compact)
        # The rails change the width of the splitter only when the layout runs, so fit again after it.
        self._fit_panels()
        QTimer.singleShot(0, self, self._fit_panels)

    def _fit_panels(self):
        """Give the open side panels their remembered widths and the work area the rest."""
        lw, rw = self._normal_panel_widths
        left_open, right_open = self._left_split.isVisibleTo(self), self._right_split.isVisibleTo(self)
        lw, rw = (lw if left_open else 0), (rw if right_open else 0)
        total = self._split.width()
        # When the row is short, the Project panel gives way first: Properties rows need their width more.
        short = lw + rw + self._center.minimumSizeHint().width() - total
        if short > 0 and left_open:
            cut = min(short, lw - self._project_panel.minimumWidth())
            lw, short = lw - cut, short - cut
        if short > 0 and right_open:
            rw -= min(short, rw - self._properties.minimumWidth())
        self._split.setSizes([lw, max(1, total - lw - rw), rw])

    def _remember_panel_widths(self, *_):
        if not self._compact_panels:
            left, _, right = self._split.sizes()
            self._normal_panel_widths = (left, right)

    def show_project_panel(self):
        if self._compact_panels:
            self._panel_buttons[0][1].setChecked(True)

    def _toggle_panel(self, panel, visible):
        panel.setVisible(visible)
        self._fit_panels()

    def _on_assistant_toggled(self, collapsed):
        self._split_panel(self._left_split, 0.55)

    def _on_analysis_toggled(self, collapsed):
        self._split_panel(self._right_split, 0.45)

    def _on_properties_toggled(self, collapsed):
        self._split_panel(self._right_split, 0.45)

    @staticmethod
    def _split_panel(splitter, first_share):
        """Resize a two-panel column when one of its panels folds or opens. The splitter does not give the space
        of a panel with a new maximum height to its neighbour by itself, which leaves an empty strip."""
        # Sizes follow the fold state of both panels. A board's Properties folds inside its own widget
        # (folds_alone False) and keeps its height.
        panels = [splitter.widget(i) for i in range(splitter.count())]
        folded = [getattr(w, "collapsed", False) and getattr(w, "folds_alone", True) for w in panels]
        if splitter.objectName() == "RightSplit":
            # The handle draws its line at its bottom, on the PROPERTIES header. With a folded panel nothing can
            # be resized, so the handle is only that line: no strip between the two header bars.
            splitter.setHandleWidth(1 if any(folded) else 5)
        total = sum(splitter.sizes()) or 700
        # The panel that grows with the window: the second while both are open, else the one taking the rest.
        rest = len(panels) - 1
        if not any(folded):
            sizes = [int(total * first_share), int(total * (1 - first_share))]
        else:
            sizes = [w.header.height() if f else 0 for w, f in zip(panels, folded)]
            # The open panel takes the rest; with both folded the last one does, as empty room under its header.
            if not all(folded):
                rest = folded.index(False)
            sizes[rest] = total - sum(sizes) + sizes[rest]
        if splitter.objectName() == "RightSplit":
            for i in range(len(panels)):
                splitter.setStretchFactor(i, 1 if i == rest else 0)
        splitter.setSizes(sizes)

    # Tree and tabs

    def parent_folder(self, node):
        stack = [self._project.root]
        while stack:
            folder = stack.pop()
            for child in folder.children:
                if child is node:
                    return folder
                if isinstance(child, Folder):
                    stack.append(child)
        return None

    def _add_children(self, parent_item, folder):
        for node in folder.children:
            item = self._add_tree_item(parent_item, node)
            if isinstance(node, Folder):
                self._add_children(item, node)
                item.setExpanded(True)

    def _nest_result_graphs(self, *_):
        """Show each result graph under the graph whose analysis made it, and every other item under its folder.
        Only the tree rows move; the folders keep their items."""
        if not hasattr(self, "_tree"):
            return
        parents = result_parents(self._project.root)
        wanted = {}

        def walk(folder):
            for node in folder.children:
                holder = parents.get(node.id, folder)
                wanted.setdefault(holder.id, []).append(node.id)
                if isinstance(node, Folder):
                    walk(node)

        walk(self._project.root)
        items = self._tree_items
        changed = []
        for item in items.values():
            node = item.data(0, Qt.UserRole)
            if not isinstance(node, (Folder, Graph)):
                continue
            have = [item.child(i).data(0, Qt.UserRole).id for i in range(item.childCount())]
            want = [i for i in wanted.get(node.id, []) if i in items]
            if have != want:
                changed.append((item, want))
        if not changed:
            return
        # Rows taken out of the tree come back folded, and the current row would move to another one.
        expanded = {i for i, item in items.items() if item.isExpanded()}
        current = self._tree.currentItem()
        selected = [item.data(0, Qt.UserRole).id for item in self._tree.selectedItems()]
        self._tree.blockSignals(True)
        try:
            for item, _ in changed:
                item.takeChildren()
            for item, want in changed:
                rows = [items[i] for i in want]
                for row in rows:
                    if row.parent() is not None:
                        row.parent().removeChild(row)
                item.addChildren(rows)
                if isinstance(item.data(0, Qt.UserRole), Graph) and rows:
                    expanded.add(item.data(0, Qt.UserRole).id)
            for i in expanded:
                if i in items:
                    items[i].setExpanded(True)
            if current is not None:
                self._tree.setCurrentItem(current)
            for i in selected:
                if i in items:
                    items[i].setSelected(True)
        finally:
            self._tree.blockSignals(False)
        self._tree.viewport().update()

    def _add_tree_item(self, parent_item, node, index=None):
        item = QTreeWidgetItem([node.name])
        item.setIcon(0, self._tree_icon(node))
        item.setData(0, Qt.UserRole, node)
        if parent_item is None:
            if index is None:
                index = self._tree.topLevelItemCount()
            self._tree.insertTopLevelItem(index, item)
        elif index is None:
            parent_item.addChild(item)
        else:
            # Result graphs shown under their graph leave fewer rows than the folder has items.
            parent_item.insertChild(min(index, parent_item.childCount()), item)
        self._tree_items[node.id] = item
        return item

    def _icon_name(self, node):
        if node is self._project.root:
            return "Project"
        # A graph that an analysis made draws its curve red, the colour of analysis previews.
        if isinstance(node, Graph) and node.id in self._result_graph_ids:
            return "Result_Graph"
        return _KINDS[kind_of(node)][1]

    def _find_result_graph_ids(self):
        ids = set()
        for node in iter_nodes(self._project.root):
            if isinstance(node, (Graph, Book)):
                store = node.settings if isinstance(node, Graph) else node.meta
                ids.update((r.get("outputs") or {}).get("graph") for r in store.get("analyses", []))
        ids.discard(None)
        return ids

    def _tree_icon(self, node, item=None):
        open_folder = (isinstance(node, Folder) and node is not self._project.root and item is not None
                       and item.isExpanded() and item.childCount() > 0)
        return theme.icon("Folder_Open" if open_folder else self._icon_name(node))

    def _update_tree_marks(self, *_):
        """Mark the working folder, and link each selected book to its graphs and each selected graph to its
        books."""
        if not hasattr(self, "_tree"):
            return
        selected = self._selected_tree_nodes()
        selected_ids = {n.id for n in selected}
        links = []
        parents = result_parents(self._project.root)
        for node in selected:
            if isinstance(node, Book):
                linked = graphs_using_book(self._project, node)
            elif isinstance(node, Graph):
                linked = books_used_by_graph(self._project, node) + self._result_family(node, parents)
            else:
                continue
            ids = [n.id for n in linked if n.id not in selected_ids]
            if ids:
                links.append((node.id, ids))
        # A folder looks open only while it shows items, and a graph turns red once an analysis owns it, so
        # both icons follow each change.
        self._result_graph_ids = self._find_result_graph_ids()
        for item in self._tree_items.values():
            node = item.data(0, Qt.UserRole)
            if isinstance(node, (Folder, Graph)):
                item.setIcon(0, self._tree_icon(node, item))
            editor = self._open.get(node.id) if isinstance(node, Graph) else None
            area = self._area_of(editor) if editor is not None else None
            if area is not None:
                area.setTabIcon(area.indexOf(editor), theme.icon(self._icon_name(node)))
        work = self.target_folder()
        self._tree.set_marks(None if work is self._project.root else work.id, links)

    def _result_family(self, graph, parents):
        """The graphs an analysis chain joins to `graph`: the graphs whose analyses led to it, and the result
        graphs made from it and from them."""
        family, walk = [], parents.get(graph.id)
        while walk is not None and walk not in family:
            family.append(walk)
            walk = parents.get(walk.id)
        children = {}
        for child_id, parent in parents.items():
            children.setdefault(parent.id, []).append(child_id)
        nodes = {n.id: n for n in iter_nodes(self._project.root)}
        stack = list(children.get(graph.id, []))
        while stack:
            node = nodes.get(stack.pop())
            if node is not None and node not in family and node is not graph:
                family.append(node)
                stack.extend(children.get(node.id, []))
        ids = {n.id for n in family}
        return [n for n in nodes.values() if n.id in ids]

    def next_name(self, label):
        return self._unique_name(label, {n.name for n in iter_nodes(self._project.root)})

    def _unique_name(self, label, used):
        pattern = re.compile(rf"^{re.escape(label)} (\d+)$")
        nums = [int(m.group(1)) for name in used if (m := pattern.match(name))]
        return f"{label} {max(nums, default=0) + 1}"

    def _create_editor(self, node):
        kind = kind_of(node)
        factory = self._editors.get(kind)
        if factory is not None:
            try:
                return factory(node, self)
            except Exception as e:
                log.exception("editor for %s %r failed", kind, node.name)
                return self._placeholder(f"Could not open {node.name}.\n{e}")
        return self._placeholder(f"The {kind} editor is not installed yet.")

    def _placeholder(self, text):
        label = QLabel(text)
        label.setObjectName("EmptyHint")
        label.setAlignment(Qt.AlignCenter)
        return label

    def _new_tabs(self):
        tabs = _EditorTabs()
        tabs.tabCloseRequested.connect(lambda index, t=tabs: self._close_tab(index, t))
        tabs.currentChanged.connect(lambda _, t=tabs: self._on_area_current_changed(t))
        tabs.tabBar().tabBarClicked.connect(lambda _, t=tabs: self._set_active(t))
        tabs.tabBar().context_requested.connect(lambda index, pos, t=tabs: self.tab_menu(t, index).popup(pos))
        tabs.tabBar().drag_requested.connect(lambda index, t=tabs: self._drag_tab(t, index))
        tabs.drop_policy = lambda node_id, edge, t=tabs: self.can_drop_tab(self._open.get(node_id), t, edge)
        tabs.tab_dropped.connect(lambda node_id, edge, t=tabs: self.drop_tab(self._open.get(node_id), t, edge))
        return tabs

    def _drag_tab(self, tabs, index):
        """Drag a tab out of its bar. The areas show where it lands; the drop calls drop_tab."""
        widget = tabs.widget(index)
        if widget is None:
            return
        mime = QMimeData()
        mime.setData(TAB_MIME, str(widget.property("xyplane_item_id")).encode("utf-8"))
        # The window outlives the source area, which a drop can collapse.
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(tabs.tabBar().grab(tabs.tabBar().tabRect(index)))
        for area in self.tab_areas:
            area.arm_drop(True)
        _escape_pressed()
        try:
            result = drag.exec(Qt.MoveAction)
        finally:
            for area in self.tab_areas:
                area.arm_drop(False)
        # Esc and a drop on no area both end with IgnoreAction; only the release of the button detaches.
        if result == Qt.IgnoreAction and not tab_drag_cancelled(_escape_pressed(), QGuiApplication.mouseButtons()):
            self.drop_tab_outside(widget, QCursor.pos())

    def drop_tab_outside(self, widget, pos):
        """A tab drag ended where no area took it. At the global point `pos` outside the main window and the
        detached windows, the tab becomes a window of its own there. Returns False when nothing moved."""
        if self.frameGeometry().contains(pos) or any(w.frameGeometry().contains(pos) for w in self._detached.values()):
            return False
        return self.drop_tab(widget, None, "window", pos)

    def _area_of(self, widget):
        return next((a for a in self.tab_areas if a.indexOf(widget) >= 0), None)

    def _split_kind(self, target, edge):
        """How a new area opens next to `target` on `edge`: 'root' (there is one area), 'wrap' (the area becomes
        a column or row of two), or None (that would make three areas in a row)."""
        if len(self.tab_areas) == 1:
            return "root"
        orientation = Qt.Horizontal if edge in ("left", "right") else Qt.Vertical
        if target.parentWidget() is self._tab_split and self._tab_split.orientation() != orientation:
            return "wrap"
        return None

    def _split_area(self, target, edge):
        """Open an empty area on `edge` of `target`. Call it only when _split_kind allows it."""
        orientation = Qt.Horizontal if edge in ("left", "right") else Qt.Vertical
        first = edge in ("left", "top")
        new = self._new_tabs()
        top = self._tab_split
        horizontal = orientation == Qt.Horizontal
        # setSizes([1, 1]) loses to the minimum sizes, so halve the real pixel extent instead.
        if self._split_kind(target, edge) == "root":
            extent = top.width() if horizontal else top.height()
            top.setOrientation(orientation)
            top.insertWidget(0 if first else 1, new)
            top.setSizes([extent // 2, extent - extent // 2])
            return new
        sizes = top.sizes()
        extent = target.width() if horizontal else target.height()
        pair = QSplitter(orientation)
        pair.setChildrenCollapsible(False)
        top.insertWidget(top.indexOf(target), pair)
        pair.addWidget(target)
        pair.insertWidget(0 if first else 1, new)
        pair.setSizes([extent // 2, extent - extent // 2])
        top.setSizes(sizes)
        return new

    def _on_area_current_changed(self, tabs):
        if tabs is self._active_tabs:
            self.current_editor_changed.emit(self.current_editor())

    def _set_active(self, tabs):
        if tabs is None or tabs not in self.tab_areas or (tabs is self._active_tabs and self._active_detached is None):
            return
        self._active_tabs = tabs
        self._active_detached = None
        self.current_editor_changed.emit(self.current_editor())

    def _on_focus_changed(self, _old, new):
        if not isValid(self):
            return
        while new is not None:
            if isinstance(new, _EditorTabs):
                self._set_active(new)
                return
            if isinstance(new, _DetachedWindow):
                if self._detached.get(new.node_id) is new:
                    self._activate_detached(new)
                return
            new = new.parentWidget()

    def _move_tab(self, widget, source, dest):
        index = source.indexOf(widget)
        icon, text, tip = source.tabIcon(index), source.tabText(index), source.tabToolTip(index)
        self._active_tabs = dest
        source.removeTab(index)
        new_index = dest.addTab(widget, icon, text)
        dest.setTabToolTip(new_index, tip)
        dest.setCurrentWidget(widget)
        if source.count() == 0:
            self._collapse(source)
        self.current_editor_changed.emit(self.current_editor())

    def _collapse(self, area):
        """Drop an empty area. The remaining area takes the whole center."""
        areas = self.tab_areas
        if len(areas) < 2 or area not in areas:
            return
        index = areas.index(area)
        fallback = areas[index - 1] if index else areas[1]
        top, parent = self._tab_split, area.parentWidget()
        sizes = top.sizes()
        area.hide()
        area.setParent(None)
        area.deleteLater()
        if parent is not top and parent.count() == 1:
            top.insertWidget(top.indexOf(parent), parent.widget(0))
            parent.hide()
            parent.setParent(None)
            parent.deleteLater()
            top.setSizes(sizes)
        if top.count() == 1 and isinstance(top.widget(0), QSplitter):
            pair = top.widget(0)
            top.setOrientation(pair.orientation())
            while pair.count():
                top.addWidget(pair.widget(0))
            pair.hide()
            pair.setParent(None)
            pair.deleteLater()
            extent = top.width() if top.orientation() == Qt.Horizontal else top.height()
            top.setSizes([extent // top.count()] * top.count())
        if self._active_tabs is area:
            self._active_tabs = fallback
            self.current_editor_changed.emit(self.current_editor())

    def _close_tab(self, index, tabs=None):
        tabs = tabs if tabs is not None else self._tabs
        widget = tabs.widget(index)
        if widget is None:
            return
        tabs.removeTab(index)
        self._open.pop(widget.property("xyplane_item_id"), None)
        widget.deleteLater()
        if tabs.count() == 0:
            self._collapse(tabs)
        if all(a.count() == 0 for a in self.tab_areas) and not self._overview_on:
            self._center.setCurrentIndex(0)

    def _set_project(self, project, path):
        self.set_overview(False)
        if self._overview is not None:
            # Its layout, selection and undo steps belong to the old project; the next Overview starts fresh.
            self._overview.hide()
            self._center.removeWidget(self._overview)
            self._overview.setParent(None)
            self._overview.deleteLater()
            self._overview = None
        for win in list(self._detached.values()):
            self._discard_detached(win)
        for tabs in self.tab_areas:
            for index in reversed(range(tabs.count())):
                self._close_tab(index, tabs)
        self.set_properties(None)
        self.undo_stack.clear()
        self._project = project
        if self._path is not None and self._path != path:
            filelock.release(self._path, self._session_id)
        self._path = path
        self._disk_stamp = None
        self.refresh_tree()
        self.mark_modified(False)
        self._update_title()
        self.commands.refresh()
        self.project_changed.emit(project)

    def _update_title(self):
        name = self._path.name if self._path else "Untitled"
        self.setWindowTitle(f"{name}[*] - {theme.APP_NAME}")
        root = self._tree_items.get(self._project.root.id)
        if root is not None:
            root.setText(0, self.project_title())

    def _start_dir(self):
        if self._path:
            return str(self._path.parent)
        remembered = prefs.last_dir()
        if remembered and Path(remembered).is_dir():
            return remembered
        return str(Path.home())
