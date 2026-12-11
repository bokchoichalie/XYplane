"""Book editor: the data sheet tab.

install(window)            Register the 'book' editor, the Data commands, menu items and toolbar buttons.
SheetEditor(book, window)  The tab widget. Other tabs use:
    editor_kind == 'book'
    selected_columns() -> (book, sheet, [Column])   The columns of the selected cells, or every column.
snapshot_book(book) -> snap, restore_book(book, snap)   The sheets and columns of a book, for undo steps.
refresh_book_editors(window, book, skip=None)           Update every SheetEditor that shows the book.
"""

import math

import numpy as np
from PySide6.QtCore import (
    QAbstractTableModel, QEvent, QItemSelection, QItemSelectionModel, QModelIndex, QPoint, QRect, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QKeySequence, QPainter, QPen, QUndoCommand
from PySide6.QtWidgets import (
    QAbstractItemDelegate, QAbstractItemView, QApplication, QComboBox, QFormLayout, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox, QStyle, QStyledItemDelegate,
    QStyleOption, QStyleOptionViewItem, QTabBar, QTableView, QToolButton, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from xyplane.formula import FormulaError, evaluate, recalculate
from xyplane.model import ROLES, Column, Sheet
from xyplane.ui import theme
from xyplane.ui.commands import Command
from xyplane.units import UNITS, conversion

HEADER_ROWS = 4
MIN_DATA_ROWS = 32
UNIT_ROW = 1
ZOOM_RANGE = (0.25, 4.0)
ROW_HEIGHT, HEADER_HEIGHT, COLUMN_WIDTH = 24, 28, 96
# Above this many selected cells the statistics wait for the selection to settle, so dragging stays smooth.
LAZY_STATS_CELLS = 200_000
LAZY_STATS_MS = 150
META_LABELS = ("Long name", "Unit", "Comments", "F(x)=")

ROLE_CODE = {"X": "X", "Y": "Y", "Z": "Z", "YErr": "yEr", "Label": "L"}
ROLE_TINT = {"X": theme.ACCENT_BG, "Y": theme.ORANGE_BG, "Z": "#EEF2F8", "YErr": theme.ORANGE_BG, "Label": "#F3F6FA"}
ROLE_STRONG = {"X": theme.ACCENT, "Y": theme.ORANGE, "Z": theme.TEXT2, "YErr": "#FF9F66", "Label": theme.DISABLED}


def column_role_labels(columns):
    """Return role tags for headers: plain codes (`X`, `Y`) for <= 1 X column, numbered sets (`X1`, `Y1`, `X2`, ...) for >= 2."""
    x_count = sum(1 for c in columns if c.role == "X")
    if x_count <= 1:
        return [ROLE_CODE[c.role] for c in columns]
    out = []
    group = 0
    for c in columns:
        if c.role == "X":
            group += 1
        out.append(f"{ROLE_CODE[c.role]}{max(group, 1)}")
    return out

_STYLE = f"""
QTableView {{
    border: 0;
    gridline-color: {theme.LINE};
    background: {theme.WORK};
    selection-background-color: {theme.ACCENT_BG};
    selection-color: {theme.INK};
}}
QHeaderView::section:vertical {{
    background: {theme.PANEL};
    color: {theme.TEXT2};
    border: 0;
    border-right: 1px solid {theme.LINE};
    border-bottom: 1px solid {theme.LINE};
    padding: 0 8px;
}}
QTableCornerButton::section {{
    background: {theme.PANEL};
    border: 0;
    border-right: 1px solid {theme.LINE};
    border-bottom: 1px solid {theme.LINE};
}}
QWidget#SourceBar {{
    background: {theme.PANEL};
    border-bottom: 1px solid {theme.LINE};
}}
QLabel#SourceText {{
    color: {theme.TEXT2};
}}
QWidget#SheetBar {{
    background: {theme.PANEL};
    border-top: 1px solid {theme.LINE};
}}
QTabBar#SheetTabs::tab {{
    height: 26px;
    padding: 0 12px;
    margin-right: 2px;
    color: {theme.TEXT2};
    border: 1px solid transparent;
    border-top: 0;
    border-radius: 4px;
}}
QTabBar#SheetTabs::tab:selected {{
    background: {theme.WORK};
    color: {theme.INK};
    font-weight: 600;
    border: 1px solid {theme.LINE};
    border-top: 0;
    border-bottom: 2px solid {theme.ACCENT};
}}
"""


# Values

def _pad(values, n):
    if len(values) >= n:
        return values
    if values.dtype == np.float64:
        return np.concatenate([values, np.full(n - len(values), np.nan)])
    return np.concatenate([values.astype(str), np.full(n - len(values), "", dtype="<U1")])


def _to_text(values):
    return np.array(["" if np.isnan(v) else format(v, ".15g") for v in values], dtype=str)


def _to_numeric(values):
    out = np.full(len(values), np.nan)
    for i, s in enumerate(values):
        try:
            out[i] = float(s.strip()) if s.strip() else np.nan
        except ValueError:
            pass
    return out


def _with_text(values, i, text):
    width = max(values.dtype.itemsize // 4, len(text), 1)
    out = values.astype(f"<U{width}")
    out[i] = text
    return out


def _put(col, i, text):
    if i >= len(col.values) and (not text.strip() if col.is_numeric else not text):
        return
    values = _pad(col.values, i + 1)
    if col.is_numeric:
        stripped = text.strip()
        try:
            number = float(stripped) if stripped else np.nan
        except ValueError:
            values = _to_text(values)
        else:
            values[i] = number
            col.values = values
            return
    col.values = _with_text(values, i, text)


def _row_count(sheet):
    return max((len(c.values) for c in sheet.columns), default=0)


def _next_column_name(sheet):
    used = {c.name for c in sheet.columns}
    n = 0
    while True:
        n += 1
        name, k = "", n
        while k:
            k, r = divmod(k - 1, 26)
            name = chr(65 + r) + name
        if name not in used:
            return name


def _new_column(sheet, role="Y"):
    return Column(_next_column_name(sheet), np.full(_row_count(sheet), np.nan), role=role)


# Undo: one snapshot of the whole book before and after each edit. It is simple and covers every kind
# of edit; the cost grows with the data size.

def snapshot_book(book):
    return [(s, s.name, [(c, c.values.copy(), c.name, c.long_name, c.unit, c.role, c.comments, c.formula,
                          c.decimals) for c in s.columns], dict(s.origin) if s.origin else None)
            for s in book.sheets]


def restore_book(book, snap):
    book.sheets = [s for s, *_ in snap]
    for sheet, name, cols, origin in snap:
        sheet.name = name
        sheet.origin = dict(origin) if origin else None
        sheet.columns = [c[0] for c in cols]
        for c, values, cname, long_name, unit, role, comments, formula, decimals in cols:
            c.values = values.copy()
            c.name, c.long_name, c.unit, c.role, c.comments, c.formula = cname, long_name, unit, role, comments, formula
            c.decimals = decimals


def _same(a, b):
    if len(a) != len(b):
        return False
    for (sa, na, ca, _), (sb, nb, cb, _) in zip(a, b):
        if sa is not sb or na != nb or len(ca) != len(cb):
            return False
        for x, y in zip(ca, cb):
            if x[0] is not y[0] or x[2:] != y[2:] or x[1].dtype != y[1].dtype or x[1].shape != y[1].shape:
                return False
            if x[1].dtype == np.float64:
                if not np.array_equal(x[1], y[1], equal_nan=True):
                    return False
            elif not np.array_equal(x[1], y[1]):
                return False
    return True


class _EditCommand(QUndoCommand):
    def __init__(self, editor, text, before, after):
        super().__init__(text)
        self._window = editor.window
        self._book = editor.book
        self._before = before
        self._after = after
        self._first = True

    def redo(self):
        # The editor made the change already when it pushed this command.
        if self._first:
            self._first = False
            return
        self._apply(self._after)

    def undo(self):
        self._apply(self._before)

    def _apply(self, snap):
        restore_book(self._book, snap)
        # The tab that made the edit may be closed, and a split can show the book twice.
        refresh_book_editors(self._window, self._book)


def refresh_book_editors(window, book, skip=None):
    """Bring every SheetEditor that shows `book` (split views included) in line with the model.
    `skip` is an editor that is already up to date."""
    if not isValid(window):
        return
    for editor in window.all_editors("book"):
        if isinstance(editor, SheetEditor) and editor.book is book and editor is not skip:
            editor.after_restore()


# Table

class SheetModel(QAbstractTableModel):
    """Four header rows (Long name, Unit, Comments, F(x)=) over the data rows of the current sheet."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.shape = (0, 0)

    def rowCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return HEADER_ROWS + max(_row_count(self.editor.sheet) + 1, MIN_DATA_ROWS)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.editor.sheet.columns)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        c = self.editor.sheet.columns[col]
        if role in (Qt.DisplayRole, Qt.EditRole):
            return self.editor.cell_text(row, col, edit=role == Qt.EditRole)
        if role == Qt.BackgroundRole:
            return QColor(ROLE_TINT[c.role]) if row < HEADER_ROWS else None
        if role == Qt.ForegroundRole:
            if row == 3 and c.id in self.editor.errors:
                return QColor(theme.ERROR)
            if row >= HEADER_ROWS and c.formula.strip():
                return QColor(theme.TEXT2)
            return None
        if role == Qt.ToolTipRole:
            return self.editor.errors.get(c.id) if row == 3 else None
        if role == Qt.TextAlignmentRole:
            right = row >= HEADER_ROWS and c.is_numeric
            return int((Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            columns = self.editor.sheet.columns
            if section >= len(columns):
                return None
            c = columns[section]
            if role == Qt.DisplayRole:
                codes = column_role_labels(columns)
                return f"{c.name}({codes[section]})"
            if role == Qt.UserRole:
                return c.role
            return None
        if role == Qt.DisplayRole:
            return META_LABELS[section] if section < HEADER_ROWS else str(section - HEADER_ROWS + 1)
        return None

    def flags(self, index):
        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if not index.isValid():
            return Qt.NoItemFlags
        c = self.editor.sheet.columns[index.column()]
        if index.row() < HEADER_ROWS or not c.formula.strip():
            flags |= Qt.ItemIsEditable
        return flags

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole or not index.isValid():
            return False
        if index.row() == UNIT_ROW:
            return self.editor.change_unit(index.column(), str(value))
        return self.editor.edit_cells([(index.row(), index.column(), str(value))], "Edit cell")

    def refresh(self):
        rows, cols = self.rowCount(), self.columnCount()
        if rows and cols:
            self.dataChanged.emit(self.index(0, 0), self.index(rows - 1, cols - 1))
            self.headerDataChanged.emit(Qt.Horizontal, 0, cols - 1)


class _ColumnHeader(QHeaderView):
    """Column header that shows the role as a color: a light fill with a strong line below."""

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.setSectionsClickable(True)
        self.setHighlightSections(True)
        self.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)

    def paintSection(self, painter: QPainter, rect, logical):
        if not rect.isValid():
            return
        model = self.model()
        role = model.headerData(logical, Qt.Horizontal, Qt.UserRole)
        if role is None:
            return
        painter.save()
        painter.fillRect(rect, QColor(ROLE_TINT[role]))
        painter.fillRect(rect.left(), rect.bottom() - 2, rect.width(), 3, QColor(ROLE_STRONG[role]))
        painter.setPen(QColor(theme.LINE))
        painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())
        font = painter.font()
        font.setBold(self.selectionModel() is not None and self.selectionModel().columnIntersectsSelection(
            logical, QModelIndex()))
        painter.setFont(font)
        painter.setPen(QColor(theme.INK))
        painter.drawText(rect.adjusted(8, 0, -8, -3), int(Qt.AlignLeft | Qt.AlignVCenter),
                         model.headerData(logical, Qt.Horizontal, Qt.DisplayRole))
        painter.restore()


class _UnitDelegate(QStyledItemDelegate):
    @staticmethod
    def button_rect(rect):
        return rect.adjusted(rect.width() - min(20, rect.width() // 3), 0, 0, 0)

    def paint(self, painter, option, index):
        cell = QStyleOptionViewItem(option)
        button = self.button_rect(cell.rect)
        cell.rect.setRight(button.left() - 1)
        super().paint(painter, cell, index)
        background = option.palette.highlight() if option.state & QStyle.State_Selected else index.data(Qt.BackgroundRole)
        painter.fillRect(button, background)
        painter.setPen(QColor(theme.LINE))
        painter.drawLine(button.topLeft(), button.bottomLeft())
        arrow = QStyleOption()
        arrow.initFrom(option.widget)
        arrow.rect = button.adjusted(2, 2, -2, -2)
        option.widget.style().drawPrimitive(QStyle.PE_IndicatorArrowDown, arrow, painter, option.widget)

    def editorEvent(self, event, model, option, index):
        if (event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton
                and self.button_rect(option.rect).contains(event.position().toPoint())):
            view = self.parent()
            view.setCurrentIndex(index)
            view.editor.choose_unit(index.column(), view.viewport().mapToGlobal(option.rect.bottomLeft()))
            return True
        return super().editorEvent(event, model, option, index)


class _SheetView(QTableView):
    def __init__(self, editor, frozen=False):
        super().__init__(editor)
        self.editor = editor
        self.frozen = frozen
        self._fill_drag = None
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalHeader(_ColumnHeader(self))
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.horizontalHeader().setDefaultSectionSize(COLUMN_WIDTH)
        self.horizontalHeader().setFixedHeight(HEADER_HEIGHT)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        if frozen:
            self.setItemDelegateForRow(UNIT_ROW, _UnitDelegate(self))
        else:
            self.setMouseTracking(True)
            self.viewport().setMouseTracking(True)

    def scrollTo(self, index, hint=QAbstractItemView.EnsureVisible):
        if self.frozen and index.row() < HEADER_ROWS:
            bar = self.editor.view.horizontalScrollBar()
            left = self.columnViewportPosition(index.column())
            right = left + self.columnWidth(index.column()) - self.editor.view.viewport().width()
            bar.setValue(bar.value() + (left if left < 0 else max(right, 0)))
        elif not self.frozen and index.row() >= HEADER_ROWS:
            super().scrollTo(index, hint)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            steps = event.angleDelta().y() / 120.0
            if steps:
                self.editor.set_zoom(self.editor.zoom_factor() * 1.1 ** steps)
            event.accept()
            return
        if self.frozen:
            self.editor.view.wheelEvent(event)
        else:
            super().wheelEvent(event)

    def _selection_data_rect(self):
        ranges = self.selectionModel().selection() if self.selectionModel() is not None else []
        if len(ranges) != 1:
            return None
        r = ranges[0]
        if r.top() < HEADER_ROWS:
            return None
        return (r.top(), r.left(), r.bottom(), r.right())

    def _fill_handle_rect(self):
        if self.frozen or self.model() is None:
            return None
        rect = self._selection_data_rect()
        if rect is None:
            return None
        br = self.visualRect(self.model().index(rect[2], rect[3]))
        if not br.isValid():
            return None
        return QRect(br.right() - 3, br.bottom() - 3, 7, 7)

    def _fill_target_rect(self, src, pos):
        st, sl, sb, sr = src
        vp = self.viewport()
        y = max(0, min(pos.y(), max(0, vp.height() - 1)))
        x = max(0, min(pos.x(), max(0, vp.width() - 1)))
        row = self.rowAt(y)
        col = self.columnAt(x)
        if row < 0:
            row = sb if pos.y() >= 0 else st
        if col < 0:
            col = sr if pos.x() >= 0 else sl
        row = max(HEADER_ROWS, min(row, self.model().rowCount() - 1))
        col = max(0, min(col, self.model().columnCount() - 1))
        dy = (row - sb) if row > sb else ((st - row) if row < st else 0)
        dx = (col - sr) if col > sr else ((sl - col) if col < sl else 0)
        if dy >= dx and dy > 0:
            return (sb + 1, sl, row, sr) if row > sb else (row, sl, st - 1, sr)
        if dx > 0:
            return (st, sr + 1, sb, col) if col > sr else (st, col, sb, sl - 1)
        return src

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.frozen:
            return
        handle = self._fill_handle_rect()
        if handle is None and self._fill_drag is None:
            return
        p = QPainter(self.viewport())
        if self._fill_drag is not None:
            src, dst = self._fill_drag
            top, left = min(src[0], dst[0]), min(src[1], dst[1])
            bottom, right = max(src[2], dst[2]), max(src[3], dst[3])
            r_tl = self.visualRect(self.model().index(top, left))
            r_br = self.visualRect(self.model().index(bottom, right))
            if r_tl.isValid() and r_br.isValid():
                box = r_tl.united(r_br).adjusted(1, 1, -1, -1)
                pen = QPen(QColor(theme.ACCENT), 2, Qt.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawRect(box)
        if handle is not None:
            p.setPen(QPen(QColor("#FFFFFF"), 1))
            p.setBrush(QColor(theme.ACCENT))
            p.drawRect(handle)
        p.end()

    def mousePressEvent(self, event):
        if not self.frozen and event.button() == Qt.LeftButton:
            handle = self._fill_handle_rect()
            if handle is not None and handle.adjusted(-3, -3, 3, 3).contains(event.position().toPoint()):
                src = self._selection_data_rect()
                if src is not None:
                    self._fill_drag = (src, src)
                    self.viewport().setCursor(Qt.CrossCursor)
                    self.viewport().update()
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._fill_drag is not None:
            src, _ = self._fill_drag
            dst = self._fill_target_rect(src, event.position().toPoint())
            if dst != self._fill_drag[1]:
                self._fill_drag = (src, dst)
                self.viewport().update()
            event.accept()
            return
        if not self.frozen:
            handle = self._fill_handle_rect()
            over = handle is not None and handle.adjusted(-3, -3, 3, 3).contains(event.position().toPoint())
            self.viewport().setCursor(Qt.CrossCursor if over else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._fill_drag is not None:
            src, dst = self._fill_drag
            self._fill_drag = None
            self.viewport().setCursor(Qt.ArrowCursor)
            if dst != src:
                self.editor.fill_range(src, dst, increment_single=bool(event.modifiers() & Qt.ControlModifier))
            self.viewport().update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def closeEditor(self, editor, hint):
        index = self.currentIndex()
        super().closeEditor(editor, hint)
        if hint == QAbstractItemDelegate.SubmitModelCache and not self.frozen and index.isValid():
            next_row = min(self.model().rowCount() - 1, index.row() + 1)
            if next_row != index.row():
                nxt = self.model().index(next_row, index.column())
                self.selectionModel().setCurrentIndex(nxt, QItemSelectionModel.ClearAndSelect)
                self.scrollTo(nxt)

    def _move_cell(self, row, col, extend=False):
        ed = self.editor
        rows, cols = self.model().rowCount(), self.model().columnCount()
        if rows <= 0 or cols <= 0:
            return
        row = max(0, min(row, rows - 1))
        col = max(0, min(col, cols - 1))
        target_view = ed.frozen if row < HEADER_ROWS else ed.view
        idx = self.model().index(row, col)
        sm = self.selectionModel()
        if extend:
            anchor = self._anchor_index()
            sel = QItemSelection(
                self.model().index(min(anchor.row(), row), min(anchor.column(), col)),
                self.model().index(max(anchor.row(), row), max(anchor.column(), col)),
            )
            sm.select(sel, QItemSelectionModel.ClearAndSelect)
            sm.setCurrentIndex(idx, QItemSelectionModel.NoUpdate)
        else:
            sm.setCurrentIndex(idx, QItemSelectionModel.ClearAndSelect)
        target_view.setFocus()
        target_view.scrollTo(idx)

    def _anchor_index(self):
        sm = self.selectionModel()
        cur = self.currentIndex()
        sel = sm.selection() if sm is not None else []
        if not sel:
            return cur
        r = sel[0]
        if cur.row() == r.top() and cur.column() == r.left():
            return self.model().index(r.bottom(), r.right())
        if cur.row() == r.bottom() and cur.column() == r.right():
            return self.model().index(r.top(), r.left())
        if cur.row() == r.top() and cur.column() == r.right():
            return self.model().index(r.bottom(), r.left())
        if cur.row() == r.bottom() and cur.column() == r.left():
            return self.model().index(r.top(), r.right())
        return cur

    def _ctrl_jump_target(self, row, col, dr, dc):
        ed = self.editor
        min_r = 0 if row < HEADER_ROWS and dr == 0 else (HEADER_ROWS if row >= HEADER_ROWS else 0)
        max_r = self.model().rowCount() - 1
        max_c = self.model().columnCount() - 1

        def filled(r, c):
            return bool(ed.cell_text(r, c).strip())

        def last_data_row(c):
            return HEADER_ROWS + max(len(ed.sheet.columns[c].values) - 1, 0)

        r, c = row, col
        nr, nc = r + dr, c + dc
        if not (min_r <= nr <= max_r and 0 <= nc <= max_c):
            return r, c
        if filled(r, c) and filled(nr, nc):
            while min_r <= nr <= max_r and 0 <= nc <= max_c and filled(nr, nc):
                r, c = nr, nc
                nr, nc = r + dr, c + dc
            return r, c
        limit_r = min(max_r, last_data_row(c)) if dr > 0 and r >= HEADER_ROWS else max_r
        r, c = nr, nc
        while min_r <= r <= max_r and 0 <= c <= max_c:
            if filled(r, c):
                return r, c
            if dr > 0 and r >= limit_r and not filled(r, c):
                return max_r if r == limit_r and row >= limit_r else limit_r, c
            nr, nc = r + dr, c + dc
            if not (min_r <= nr <= max_r and 0 <= nc <= max_c):
                return r, c
            r, c = nr, nc
        return r, c

    def keyPressEvent(self, event):
        ed = self.editor
        index = self.currentIndex()
        if index.isValid() and event.modifiers() == Qt.NoModifier:
            if self.frozen and index.row() == HEADER_ROWS - 1 and event.key() == Qt.Key_Down:
                self._move_cell(HEADER_ROWS, index.column())
                return
            if not self.frozen and index.row() == HEADER_ROWS and event.key() == Qt.Key_Up:
                self._move_cell(HEADER_ROWS - 1, index.column())
                return
        if index.isValid() and event.key() in (Qt.Key_Return, Qt.Key_Enter) \
                and event.modifiers() in (Qt.NoModifier, Qt.ShiftModifier) \
                and self.state() != QAbstractItemView.EditingState:
            dr = -1 if (event.modifiers() & Qt.ShiftModifier) else 1
            self._move_cell(index.row() + dr, index.column())
            return
        if index.isValid() and (event.modifiers() & Qt.ControlModifier) \
                and event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right):
            deltas = {Qt.Key_Up: (-1, 0), Qt.Key_Down: (1, 0), Qt.Key_Left: (0, -1), Qt.Key_Right: (0, 1)}
            dr, dc = deltas[event.key()]
            tr, tc = self._ctrl_jump_target(index.row(), index.column(), dr, dc)
            self._move_cell(tr, tc, extend=bool(event.modifiers() & Qt.ShiftModifier))
            return
        if event.matches(QKeySequence.Copy):
            ed.copy_selection()
        elif event.matches(QKeySequence.Cut):
            ed.cut_selection()
        elif event.matches(QKeySequence.Paste):
            ed.paste_text(QGuiApplication.clipboard().text())
        elif event.key() == Qt.Key_Delete:
            ed.clear_selection()
        else:
            super().keyPressEvent(event)
            if self.frozen and self.currentIndex().row() >= HEADER_ROWS:
                ed.view.setFocus()
                ed.view.scrollTo(self.currentIndex())


# Properties

class ColumnPanel(QWidget):
    """Properties of the current sheet and column. Edits go through the editor, so they can be undone."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self._busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.title = QLabel()
        self.title.setObjectName("PanelTitle")
        layout.addWidget(self.title)
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.sheet_name = QLineEdit()
        self.name = QLineEdit()
        self.role = QComboBox()
        self.role.addItems(ROLES)
        self.role.hide()
        role_field = QWidget()
        role_row = QHBoxLayout(role_field)
        role_row.setContentsMargins(0, 0, 0, 0)
        role_row.setSpacing(2)
        self.role_buttons = {}
        role_btn_style = (
            f"QPushButton {{ border: 1px solid {theme.LINE2}; border-radius: 3px; padding: 3px 2px;"
            f" background: #FFFFFF; font-size: 11px; color: {theme.INK}; }}"
            f"QPushButton:checked {{ background: {theme.ACCENT_BG}; border-color: {theme.ACCENT}; font-weight: 600; }}"
            f"QPushButton:disabled {{ color: {theme.DISABLED}; background: {theme.PANEL}; }}"
        )
        for role_name in ROLES:
            btn = QPushButton(role_name)
            btn.setCheckable(True)
            btn.setAccessibleName(f"Role {role_name}")
            btn.setStyleSheet(role_btn_style)
            btn.clicked.connect(lambda _=False, r=role_name: self._set("role", r))
            role_row.addWidget(btn, 1)
            self.role_buttons[role_name] = btn
        self.long_name = QLineEdit()
        self.unit = QLineEdit()
        self.unit.setPlaceholderText("Type or choose")
        self.choose_unit = QToolButton()
        self.choose_unit.setText("▾")
        self.choose_unit.setToolTip("Choose unit")
        self.choose_unit.setAccessibleName("Choose unit")
        self.choose_unit.setFixedWidth(24)
        unit_field = QWidget()
        unit_row = QHBoxLayout(unit_field)
        unit_row.setContentsMargins(0, 0, 0, 0)
        unit_row.setSpacing(4)
        unit_row.addWidget(self.unit, 1)
        unit_row.addWidget(self.choose_unit)
        self.format = QComboBox()
        self.format.addItems(["Numeric", "Text"])
        self.decimals = QSpinBox()
        self.decimals.setRange(-1, 15)
        self.decimals.setSpecialValueText("Auto")
        self.formula = QLineEdit()
        self.formula.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.formula.setPlaceholderText("e.g. {Force} / {Area}")
        self.formula.setAccessibleName("Formula")
        form.addRow("Sheet name", self.sheet_name)
        form.addRow("Name", self.name)
        form.addRow("Role", role_field)
        form.addRow("Long name", self.long_name)
        form.addRow("Unit", unit_field)
        form.addRow("Format", self.format)
        form.addRow("Decimals", self.decimals)
        form.addRow("Formula", self.formula)
        layout.addLayout(form)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {theme.ERROR};")
        layout.addWidget(self.error)

        stats_title = QLabel("STATISTICS")
        stats_title.setObjectName("PanelTitle")
        layout.addWidget(stats_title)
        stats_form = QFormLayout()
        stats_form.setContentsMargins(0, 0, 0, 0)
        stats_form.setSpacing(4)
        self.stat_n = QLabel("—")
        self.stat_mean = QLabel("—")
        self.stat_sd = QLabel("—")
        self.stat_min = QLabel("—")
        self.stat_max = QLabel("—")
        for label_text, widget in (("N", self.stat_n), ("Mean", self.stat_mean), ("SD", self.stat_sd),
                                   ("Min", self.stat_min), ("Max", self.stat_max)):
            widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
            stats_form.addRow(label_text, widget)
        layout.addLayout(stats_form)
        layout.addStretch(1)

        self.sheet_name.editingFinished.connect(
            lambda: self._run(lambda _: editor.rename_sheet(editor.sheet_index, self.sheet_name.text()), False))
        self.name.editingFinished.connect(lambda: self._set("name", self.name.text()))
        self.long_name.editingFinished.connect(lambda: self._set("long_name", self.long_name.text()))
        self.unit.editingFinished.connect(lambda: self._set("unit", self.unit.text()))
        self.choose_unit.clicked.connect(lambda: self._run(
            lambda i: editor.choose_unit(i, self.choose_unit.mapToGlobal(self.choose_unit.rect().bottomLeft()))))
        self.role.activated.connect(lambda _: self._set("role", self.role.currentText()))
        self.format.activated.connect(lambda _: self._run(
            lambda i: editor.set_column_type(i, self.format.currentText().lower())))
        self.decimals.valueChanged.connect(lambda v: self._run(lambda i: editor.set_decimals(i, v)))
        self.formula.editingFinished.connect(
            lambda: self._run(lambda i: editor.edit_cells([(3, i, self.formula.text())], "Change formula")))

    def _alive(self):
        # The panel can outlive its tab: a field that loses focus while the window closes still emits.
        return isValid(self.editor) and isValid(self.editor.view)

    def _run(self, action, needs_column=True):
        if self._busy or not self._alive():
            return
        index = self.editor.current_column()
        if index >= 0 or not needs_column:
            action(index)
        self.update_from_editor()

    def _set(self, attr, value):
        if self._busy or not self._alive():
            return
        index = self.editor.current_column()
        if index >= 0:
            self.editor.set_column_attr(index, attr, value)
        self.update_from_editor()

    def update_from_editor(self):
        ed = self.editor
        index = ed.current_column()
        columns = ed.sheet.columns
        self._busy = True
        try:
            self.sheet_name.setText(ed.sheet.name)
            has = 0 <= index < len(columns)
            for w in (self.name, self.role, self.long_name, self.unit, self.choose_unit,
                      self.format, self.decimals, self.formula, *self.role_buttons.values()):
                w.setEnabled(has)
            self.title.setText(f"COLUMN {columns[index].name}" if has else "SHEET")
            if has:
                c = columns[index]
                self.name.setText(c.name)
                self.role.setCurrentText(c.role)
                for role_name, btn in self.role_buttons.items():
                    btn.setChecked(role_name == c.role)
                self.long_name.setText(c.long_name)
                self.unit.setText(c.unit)
                self.format.setCurrentText("Numeric" if c.is_numeric else "Text")
                self.decimals.setEnabled(c.is_numeric)
                self.decimals.setValue(-1 if c.decimals is None else c.decimals)
                self.formula.setText(c.formula)
                self.error.setText(ed.errors.get(c.id, ""))
                if c.is_numeric:
                    finite = c.values[np.isfinite(c.values)]
                    n = int(finite.size)
                    self.stat_n.setText(str(n))
                    self.stat_mean.setText(f"{finite.mean():.6g}" if n else "—")
                    self.stat_sd.setText(f"{finite.std(ddof=1):.6g}" if n > 1 else "—")
                    self.stat_min.setText(f"{finite.min():.6g}" if n else "—")
                    self.stat_max.setText(f"{finite.max():.6g}" if n else "—")
                else:
                    n = sum(1 for v in c.values if str(v).strip())
                    self.stat_n.setText(str(n))
                    for w in (self.stat_mean, self.stat_sd, self.stat_min, self.stat_max):
                        w.setText("—")
            else:
                self.formula.setText("")
                self.error.setText("")
                for btn in self.role_buttons.values():
                    btn.setChecked(False)
                for w in (self.stat_n, self.stat_mean, self.stat_sd, self.stat_min, self.stat_max):
                    w.setText("—")
        finally:
            self._busy = False


# Editor

class SheetEditor(QWidget):
    editor_kind = "book"
    zoom_changed = Signal(float)
    stats_changed = Signal(object)

    def __init__(self, book, window):
        super().__init__()
        self.book = book
        self.window = window
        self.sheet_index = 0
        self.errors = {}
        self.last_stats = None
        self._moving_col = False
        if not book.sheets:
            book.sheets.append(Sheet("Sheet1", [Column("A", role="X"), Column("B")]))
        self.setStyleSheet(_STYLE)

        self.model = SheetModel(self)
        self.view = _SheetView(self)
        self.view.setModel(self.model)
        self.frozen = _SheetView(self, frozen=True)
        self.frozen.setModel(self.model)
        self.frozen.setSelectionModel(self.view.selectionModel())
        self.frozen.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.frozen.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.frozen.setAutoScroll(False)
        self.view.horizontalHeader().hide()
        for source, target in ((self.frozen, self.view), (self.view, self.frozen)):
            source.horizontalHeader().sectionResized.connect(
                lambda col, old, width, dest=target: dest.setColumnWidth(col, width))
        self.view.horizontalScrollBar().valueChanged.connect(self.frozen.horizontalHeader().setOffset)
        self.model.modelReset.connect(self._size_frozen_rows)
        self._size_frozen_rows()
        self._zoom = 1.0
        self._base_font = QFont(self.view.font())
        self._stats_timer = QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(LAZY_STATS_MS)
        self._stats_timer.timeout.connect(self._publish_stats)
        self._shown = self.sheet
        self.model.shape = (self.model.rowCount(), self.model.columnCount())
        self.frozen.horizontalHeader().setSectionsMovable(True)
        self.frozen.horizontalHeader().sectionMoved.connect(self._on_column_header_moved)
        self.frozen.horizontalHeader().setContextMenuPolicy(Qt.CustomContextMenu)
        self.frozen.horizontalHeader().customContextMenuRequested.connect(self._show_col_header_menu)
        self.view.customContextMenuRequested.connect(self._show_context_menu)
        self.frozen.customContextMenuRequested.connect(self._show_context_menu)
        self.view.selectionModel().selectionChanged.connect(lambda *_: self._on_selection())
        self.view.selectionModel().currentChanged.connect(lambda *_: self._update_panel())

        self.tabs = QTabBar()
        self.tabs.setObjectName("SheetTabs")
        self.tabs.setShape(QTabBar.RoundedSouth)
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabBarDoubleClicked.connect(self._begin_rename)
        self.tabs.customContextMenuRequested.connect(self._show_tab_menu)
        add = QToolButton()
        add.setIcon(theme.icon("Add_Sheet"))
        add.setAccessibleName("Add sheet")
        add.setToolTip("Add sheet")
        add.setFixedSize(24, 24)
        add.clicked.connect(lambda: self.add_sheet())
        bar = QWidget()
        bar.setObjectName("SheetBar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        row = QHBoxLayout(bar)
        row.setContentsMargins(8, 2, 8, 0)
        row.setSpacing(4)
        row.addWidget(self.tabs)
        row.addWidget(add)
        row.addStretch(1)

        # The line above the header rows of a result sheet: where the result came from.
        self.source_bar = QWidget()
        self.source_bar.setObjectName("SourceBar")
        self.source_bar.setAttribute(Qt.WA_StyledBackground, True)
        self.source_label = QLabel()
        self.source_label.setObjectName("SourceText")
        self.source_button = QPushButton("Show graph")
        self.source_button.clicked.connect(self._show_source)
        source_row = QHBoxLayout(self.source_bar)
        source_row.setContentsMargins(8, 3, 8, 3)
        source_row.setSpacing(8)
        source_row.addWidget(self.source_label)
        source_row.addWidget(self.source_button)
        source_row.addStretch(1)
        self.source_bar.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.source_bar)
        layout.addWidget(self.frozen)
        layout.addWidget(self.view, 1)
        layout.addWidget(bar)

        self.panel = ColumnPanel(self)
        self._origin = None
        window.project_changed.connect(self._refresh_source)
        # A Remove, an undo or a rename of the input changes the text without a project_changed.
        window.undo_stack.indexChanged.connect(self._refresh_source)
        self._sync_tabs()
        self._recalc()
        self.model.refresh()
        self.panel.update_from_editor()
        self._update_source()

    # State

    @property
    def sheet(self):
        # An undo can remove the sheet this index points to before the tabs are synced.
        return self.book.sheets[min(self.sheet_index, len(self.book.sheets) - 1)]

    def current_column(self):
        index = self.view.currentIndex()
        return index.column() if index.isValid() and index.column() < len(self.sheet.columns) else -1

    def row_count(self):
        return _row_count(self.sheet)

    def cell_text(self, row, col, edit=False):
        c = self.sheet.columns[col]
        if row < HEADER_ROWS:
            return (c.long_name, c.unit, c.comments, c.formula)[row]
        i = row - HEADER_ROWS
        if i >= len(c.values):
            return ""
        v = c.values[i]
        if not c.is_numeric:
            return str(v)
        if np.isnan(v):
            return ""
        if edit:
            return format(v, ".15g")
        digits = c.decimals
        return format(v, f".{digits}f") if digits is not None else format(v, ".10g")

    def _recalc(self):
        self.errors = recalculate(self.sheet)

    # Selection

    def _ranges(self):
        return [(r.top(), r.left(), r.bottom(), r.right()) for r in self.view.selectionModel().selection()]

    def selected_columns(self, *, fallback=True):
        """Return (book, sheet, columns), with the whole sheet as the optional fallback."""
        columns = self.sheet.columns
        picked = [columns[i] for i in self._selected_only()]
        return self.book, self.sheet, list(columns) if fallback and not picked else picked

    def _selected_only(self):
        n = len(self.sheet.columns)
        return sorted({c for _, left, _, right in self._ranges() for c in range(left, right + 1) if c < n})

    def _selected_rows(self):
        return sorted({r - HEADER_ROWS for top, _, bottom, _ in self._ranges()
                       for r in range(max(top, HEADER_ROWS), bottom + 1)})

    def selection_stats(self):
        """Count, mean and standard deviation (n-1) of the numeric data cells that are selected."""
        n_rows = self.row_count()
        picked = []
        columns = self.sheet.columns
        for col in range(len(columns)):
            mask = np.zeros(n_rows, dtype=bool)
            for top, left, bottom, right in self._ranges():
                if left <= col <= right and bottom >= HEADER_ROWS:
                    mask[max(top, HEADER_ROWS) - HEADER_ROWS:bottom - HEADER_ROWS + 1] = True
            values = columns[col].values
            if columns[col].is_numeric and mask[:len(values)].any():
                x = values[mask[:len(values)]]
                picked.append(x[np.isfinite(x)])
        x = np.concatenate(picked) if picked else np.empty(0)
        n = int(x.size)
        return {"n": n, "mean": float(x.mean()) if n else float("nan"),
                "sd": float(x.std(ddof=1)) if n > 1 else float("nan")}

    def stats_text(self):
        s = self.selection_stats()
        if not s["n"]:
            return "Count: 0"
        sd = "" if np.isnan(s["sd"]) else f"   SD: {s['sd']:.6g}"
        return f"Count: {s['n']}   Mean: {s['mean']:.6g}{sd}"

    def _selected_cell_count(self):
        last = HEADER_ROWS + self.row_count() - 1
        return sum(max(min(b, last) - max(t, HEADER_ROWS) + 1, 0) * (r - l + 1) for t, l, b, r in self._ranges())

    def _on_selection(self):
        self._update_panel()
        if not self._ranges():
            self._clear_stats()
            return
        if self._selected_cell_count() > LAZY_STATS_CELLS:
            self.last_stats = None
            self.stats_changed.emit(None)
            self._stats_timer.start()
        else:
            self._stats_timer.stop()
            self._publish_stats()

    def _clear_stats(self):
        """No selection: stop a pending computation and tell listeners to hide the statistics. The empty dict
        means "nothing selected"; None means "still computing"."""
        self._stats_timer.stop()
        self.last_stats = None
        self.stats_changed.emit({})

    def _publish_stats(self):
        if not self._ranges():
            self._clear_stats()
            return
        self.last_stats = self.selection_stats()
        self.stats_changed.emit(self.last_stats)

    def _update_stats(self):
        self._on_selection()

    def _update_panel(self):
        self.panel.update_from_editor()
        self._update_source()

    def _update_source(self, *_):
        # origin_info searches the whole project, so its result is kept until the project or the undo stack changes.
        if self._origin is None or self._origin[0] is not self.sheet:
            self._refresh_source()
            return
        self._show_origin(self._origin[1])

    def _refresh_source(self, *_):
        # Imported here because the analysis modules import this module.
        from xyplane.ui.analysis import origin_info
        info = origin_info(self.window.project, self.sheet)
        self._origin = (self.sheet, info)
        self._show_origin(info)

    def _show_origin(self, info):
        self.source_bar.setVisible(info is not None)
        title = self.sheet.name if info is not None else self.book.name
        tip = info.get("analysis_title") if info is not None else None
        self.window.set_editor_tab_label(self, title, tip or title)
        if info is not None:
            self.source_label.setText(info["text"])
            self.source_button.setEnabled(info["alive"])

    def _show_source(self):
        from xyplane.ui.analysis import show_source
        show_source(self.window, self.sheet)

    # Editing

    def _commit(self, text, fn):
        before = snapshot_book(self.book)
        try:
            fn()
            self._recalc()
        except Exception:
            restore_book(self.book, before)
            self._recalc()
            raise
        after = snapshot_book(self.book)
        changed = not _same(before, after)
        if changed:
            # Hooks (analysis recalculation) push their own steps; the macro makes one Ctrl+Z revert all of them.
            stack = self.window.undo_stack
            stack.beginMacro(text)
            try:
                stack.push(_EditCommand(self, text, before, after))
                self.window.mark_modified()
                self.window.data_edited(self.book)
            finally:
                stack.endMacro()
        self._after_change()
        if changed:
            refresh_book_editors(self.window, self.book, skip=self)
        return changed

    def after_restore(self):
        self._recalc()
        self._after_change()

    def _after_change(self):
        self._sync_tabs()
        if self.sheet is not self._shown:
            self._reset_model(keep=False)
        elif (self.model.rowCount(), self.model.columnCount()) != self.model.shape:
            self._reset_model(keep=True)
        else:
            self.model.refresh()
        self._update_panel()
        self._update_stats()

    def _reset_model(self, keep):
        sm = self.view.selectionModel()
        ranges = self._ranges() if keep else []
        current = (sm.currentIndex().row(), sm.currentIndex().column()) if keep else (-1, -1)
        sm.blockSignals(True)
        self.model.beginResetModel()
        self._shown = self.sheet
        self.model.endResetModel()
        self.model.shape = (self.model.rowCount(), self.model.columnCount())
        rows, cols = self.model.shape
        for top, left, bottom, right in ranges:
            if top < rows and left < cols:
                sm.select(QItemSelection(self.model.index(top, left),
                                         self.model.index(min(bottom, rows - 1), min(right, cols - 1))),
                          QItemSelectionModel.Select)
        if 0 <= current[0] < rows and 0 <= current[1] < cols:
            sm.setCurrentIndex(self.model.index(*current), QItemSelectionModel.NoUpdate)
        sm.blockSignals(False)
        # The selection signals were blocked, so a cleared selection must reset the statistics here.
        if not self._ranges():
            self._clear_stats()

    def edit_cells(self, changes, text="Edit cells"):
        """Apply (row, column, text) changes. Rows below HEADER_ROWS are header rows."""
        def run():
            for row, col, value in changes:
                self._set_cell(row, col, value)
        return self._commit(text, run)

    def _set_cell(self, row, col, text):
        while col >= len(self.sheet.columns):
            self.sheet.columns.append(_new_column(self.sheet))
        c = self.sheet.columns[col]
        if row == 0:
            c.long_name = text
        elif row == 1:
            c.unit = text
        elif row == 2:
            c.comments = text
        elif row == 3:
            c.formula = text.strip().removeprefix("=").strip()
        elif not c.formula.strip():
            _put(c, row - HEADER_ROWS, text)

    def clear_selection(self):
        changes = [(r, c, "") for top, left, bottom, right in self._ranges()
                   for r in range(top, bottom + 1) for c in range(left, right + 1)
                   if r < HEADER_ROWS or r - HEADER_ROWS < len(self.sheet.columns[c].values)]
        return self.edit_cells(changes, "Clear cells") if changes else False

    def copy_selection(self):
        ranges = self._ranges()
        if not ranges:
            return ""
        top, left = min(r[0] for r in ranges), min(r[1] for r in ranges)
        bottom, right = max(r[2] for r in ranges), max(r[3] for r in ranges)
        n = len(self.sheet.columns)
        text = "\n".join("\t".join(self.cell_text(r, c, edit=True) for c in range(left, min(right, n - 1) + 1))
                         for r in range(top, bottom + 1))
        QGuiApplication.clipboard().setText(text)
        return text

    def cut_selection(self):
        self.copy_selection()
        self.clear_selection()

    def paste_text(self, text):
        """Paste tab-separated text at the top-left selected cell. Columns and rows grow as needed."""
        lines = text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
        if not lines:
            return False
        ranges = self._ranges()
        if ranges:
            top, left = min(r[0] for r in ranges), min(r[1] for r in ranges)
        else:
            index = self.view.currentIndex()
            top, left = (index.row(), index.column()) if index.isValid() else (HEADER_ROWS, 0)
        grid = [line.split("\t") for line in lines.split("\n")]

        def run():
            for dr, cells in enumerate(grid):
                for dc, value in enumerate(cells):
                    self._set_cell(top + dr, left + dc, value)
            last = top + len(grid) - HEADER_ROWS
            for c in self.sheet.columns:
                c.values = _pad(c.values, last)

        return self._commit("Paste", run)

    # Structure

    def add_column(self, role="Y"):
        picked = self._selected_only()
        at = picked[-1] + 1 if picked else len(self.sheet.columns)

        def run():
            self.sheet.columns.insert(at, _new_column(self.sheet, role))
        return self._commit("Add column", run)

    def delete_columns(self):
        picked = self._selected_only()
        if not picked:
            return False

        def run():
            keep = [c for i, c in enumerate(self.sheet.columns) if i not in picked]
            self.sheet.columns[:] = keep
        return self._commit("Delete columns", run)

    def move_column(self, old_index, new_index):
        """Reorder a column in place inside the current sheet as one undo step."""
        cols = self.sheet.columns
        if not (0 <= old_index < len(cols) and 0 <= new_index < len(cols)) or old_index == new_index:
            return False

        def run():
            col = cols.pop(old_index)
            cols.insert(new_index, col)

        done = self._commit("Move column", run)
        if done:
            self.view.selectColumn(new_index)
        return done

    def _on_column_header_moved(self, _logical, old_visual, new_visual):
        if self._moving_col:
            return
        self._moving_col = True
        header = self.frozen.horizontalHeader()
        try:
            header.blockSignals(True)
            header.moveSection(new_visual, old_visual)
            header.blockSignals(False)
            self.move_column(old_visual, new_visual)
        finally:
            self._moving_col = False

    def fill_range(self, src, dst, increment_single=False):
        """Auto-fill cells in `dst` from pattern in `src` (`(top, left, bottom, right)`)."""
        st, sl, sb, sr = src
        dt, dl, db, dr = dst
        if dst == src:
            return False
        vertical = (db > sb or dt < st) and dl == sl and dr == sr

        def parse_num(text):
            t = text.strip()
            if not t:
                return None
            try:
                v = float(t)
            except ValueError:
                return None
            return v if math.isfinite(v) else None

        def fmt(val):
            return format(float(val), ".10g")

        def series_values(texts, count, forward):
            nums = [parse_num(t) for t in texts]
            if nums and all(v is not None for v in nums):
                if len(nums) >= 2:
                    step = (nums[-1] - nums[0]) / (len(nums) - 1)
                else:
                    step = 1.0 if increment_single else 0.0
                base = nums[-1] if forward else nums[0]
                return [fmt(base + (k + 1) * step if forward else base - (count - k) * step) for k in range(count)]
            n = len(texts)
            if forward:
                return [texts[k % n] for k in range(count)]
            return [texts[(k - count) % n] for k in range(count)]

        changes = []
        if vertical:
            forward = db > sb
            count = (db - sb) if forward else (st - dt)
            for c in range(sl, sr + 1):
                if c < len(self.sheet.columns) and self.sheet.columns[c].formula.strip():
                    continue
                src_texts = [self.cell_text(r, c, edit=True) for r in range(st, sb + 1)]
                filled = series_values(src_texts, count, forward)
                row_iter = range(sb + 1, db + 1) if forward else range(dt, st)
                for r, val in zip(row_iter, filled):
                    changes.append((r, c, val))
        else:
            forward = dr > sr
            count = (dr - sr) if forward else (sl - dl)
            for r in range(st, sb + 1):
                src_texts = [self.cell_text(r, c, edit=True) for c in range(sl, sr + 1)]
                filled = series_values(src_texts, count, forward)
                col_iter = range(sr + 1, dr + 1) if forward else range(dl, sl)
                for c, val in zip(col_iter, filled):
                    if c < len(self.sheet.columns) and self.sheet.columns[c].formula.strip():
                        continue
                    changes.append((r, c, val))

        done = self.edit_cells(changes, "Fill cells") if changes else False
        if done:
            top, left = min(st, dt), min(sl, dl)
            bottom, right = max(sb, db), max(sr, dr)
            sel = QItemSelection(self.model.index(top, left), self.model.index(bottom, right))
            self.view.selectionModel().select(sel, QItemSelectionModel.ClearAndSelect)
        return done

    def insert_rows(self):
        rows = self._selected_rows()
        count = max(len(rows), 1)
        n = self.row_count()
        at = rows[0] if rows else n

        def run():
            for c in self.sheet.columns:
                values = _pad(c.values, n)
                fill = np.nan if c.is_numeric else ""
                c.values = np.insert(values, [min(at, n)] * count, fill)
        return self._commit("Insert rows", run)

    def delete_rows(self):
        rows = self._selected_rows()
        if not rows:
            return False

        def run():
            for c in self.sheet.columns:
                c.values = np.delete(c.values, [i for i in rows if i < len(c.values)])
        return self._commit("Delete rows", run)

    def set_role(self, role):
        if role not in ROLES:
            raise ValueError(f"unknown column role: {role!r}")
        picked = self._selected_only() or ([self.current_column()] if self.current_column() >= 0 else [])
        if not picked:
            return False

        def run():
            for i in picked:
                self.sheet.columns[i].role = role
        return self._commit(f"Set as {role}", run)

    def set_column_attr(self, index, attr, value):
        if attr not in ("name", "long_name", "unit", "role"):
            raise ValueError(f"cannot set column attribute {attr!r}")
        c = self.sheet.columns[index]
        if attr == "unit":
            return self.change_unit(index, value)
        if attr == "name":
            value = value.strip()
            if not value or any(o is not c and o.name == value for o in self.sheet.columns):
                self.window.status_message("Column names must be unique and not empty.")
                return False
        if attr == "role" and value not in ROLES:
            raise ValueError(f"unknown column role: {value!r}")
        return self._commit(f"Change column {attr.replace('_', ' ')}", lambda: setattr(c, attr, value))

    def choose_unit(self, index, pos):
        sheet, column = self.sheet, self.sheet.columns[index]
        menu = QMenu(self)
        groups = {}

        def use(unit):
            if self.sheet is sheet:
                for i, current in enumerate(sheet.columns):
                    if current is column:
                        self.change_unit(i, unit)
                        break

        for name, unit in UNITS.items():
            if unit.group not in groups:
                groups[unit.group] = menu.addMenu(unit.group)
            action = groups[unit.group].addAction(name)
            action.setCheckable(True)
            action.setChecked(name == column.unit)
            action.triggered.connect(lambda _=False, value=name: use(value))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos)

    def change_unit(self, index, name):
        column = self.sheet.columns[index]
        name = name.strip()
        if name == column.unit:
            return False
        source, target = UNITS.get(column.unit), UNITS.get(name)
        if source is None or target is None or not column.is_numeric:
            return self._commit("Change unit label", lambda: setattr(column, "unit", name))
        if source.group != target.group:
            return self._unit_formula_column(name)
        if not column.formula and np.isnan(column.values).all():
            return self._commit("Change unit label", lambda: setattr(column, "unit", name))

        scale, shift = conversion(source, target)
        choice = self._confirm_unit_conversion(column, name, scale, shift)
        if choice == "label":
            return self._commit("Change unit label", lambda: setattr(column, "unit", name))
        if choice != "convert":
            return False

        def convert():
            column.unit = name
            if column.formula:
                column.formula = f"({column.formula}) * {scale!r} + ({shift!r})"
            else:
                column.values = column.values * scale + shift

        return self._commit("Convert column units", convert)

    def _confirm_unit_conversion(self, column, name, scale, shift):
        dialog = QMessageBox(QMessageBox.Question, "Change unit", f"{column.name}: {column.unit} → {name}",
                             QMessageBox.NoButton, self)
        dialog.setInformativeText(f"Multiply each value by {scale:g} and add {shift:g}.")
        convert = dialog.addButton("Convert values", QMessageBox.AcceptRole)
        label = dialog.addButton("Label only", QMessageBox.ActionRole)
        cancel = dialog.addButton(QMessageBox.Cancel)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        return {convert: "convert", label: "label"}.get(dialog.clickedButton())

    def _unit_formula_column(self, name):
        text, ok = QInputDialog.getText(self, "Create formula column",
                                        f"Formula for the new column ({name})")
        if not ok:
            return False
        text = text.strip().removeprefix("=").strip()
        try:
            evaluate(text, self.sheet)
        except FormulaError as error:
            self.window.status_message(str(error))
            return False
        column = _new_column(self.sheet)
        column.unit, column.formula = name, text
        return self._commit("Create formula column", lambda: self.sheet.columns.append(column))

    def set_column_type(self, index, kind):
        c = self.sheet.columns[index]
        if (kind == "numeric") == c.is_numeric:
            return False

        def run():
            c.values = _to_numeric(c.values) if kind == "numeric" else _to_text(c.values)
        return self._commit("Change column format", run)

    def set_decimals(self, index, digits):
        c = self.sheet.columns[index]
        value = digits if digits >= 0 else None
        if c.decimals == value:
            return False
        return self._commit("Change decimals", lambda: setattr(c, "decimals", value))

    def edit_formula(self):
        """Start editing the F(x)= cell of the current column."""
        col = self.current_column()
        if col >= 0:
            index = self.model.index(3, col)
            self.frozen.setCurrentIndex(index)
            self.frozen.setFocus()
            self.frozen.edit(index)

    def recalculate(self):
        return self._commit("Recalculate", lambda: None)

    # Zoom

    def zoom_factor(self):
        return self._zoom

    def _size_frozen_rows(self):
        for row in range(HEADER_ROWS):
            self.view.hideRow(row)
        header = self.frozen.verticalHeader()
        data_header = self.view.verticalHeader()
        # The header size hint includes the sheet stylesheet's padding once Qt polishes the header.
        header.ensurePolished()
        data_header.ensurePolished()
        width = max(header.sizeHint().width(), data_header.sizeHint().width())
        for view in (self.view, self.frozen):
            view.verticalHeader().setFixedWidth(width)
        height = sum(self.frozen.rowHeight(row) for row in range(HEADER_ROWS))
        self.frozen.setFixedHeight(self.frozen.horizontalHeader().height() + height + 2 * self.frozen.frameWidth())

    def set_zoom(self, factor):
        """Scale the font and the row, header and default column sizes. Sizes the user dragged stay as they are."""
        factor = min(max(float(factor), ZOOM_RANGE[0]), ZOOM_RANGE[1])
        if abs(factor - self._zoom) < 1e-9:
            return
        old_zoom, self._zoom = self._zoom, factor
        font = QFont(self._base_font)
        if self._base_font.pointSizeF() > 0:
            font.setPointSizeF(self._base_font.pointSizeF() * factor)
        else:
            font.setPixelSize(max(round(self._base_font.pixelSize() * factor), 1))
        header_h, header_v = self.view.horizontalHeader(), self.view.verticalHeader()
        for widget in (self.view, header_h, header_v, self.frozen, self.frozen.horizontalHeader(),
                       self.frozen.verticalHeader()):
            widget.setFont(font)
        header_v.setDefaultSectionSize(round(ROW_HEIGHT * factor))
        header_h.setFixedHeight(round(HEADER_HEIGHT * factor))
        self.frozen.horizontalHeader().setFixedHeight(round(HEADER_HEIGHT * factor))
        self.frozen.verticalHeader().setDefaultSectionSize(round(ROW_HEIGHT * factor))
        # setDefaultSectionSize resets every section, so the widths the user set are put back at the new scale.
        old_default = header_h.defaultSectionSize()
        custom = {i: header_h.sectionSize(i) for i in range(header_h.count())
                  if header_h.sectionSize(i) != old_default}
        ratio = factor / old_zoom
        header_h.setDefaultSectionSize(round(COLUMN_WIDTH * factor))
        self.frozen.horizontalHeader().setDefaultSectionSize(header_h.defaultSectionSize())
        for i, width in custom.items():
            header_h.resizeSection(i, max(round(width * ratio), 1))
        self._size_frozen_rows()
        self.zoom_changed.emit(factor)

    def zoom_fit(self):
        """A sheet has no page to fit, so Fit is 100%."""
        self.set_zoom(1.0)

    # Sheets

    def _sync_tabs(self):
        names = [s.name for s in self.book.sheets]
        self.sheet_index = max(0, min(self.sheet_index, len(names) - 1))
        shown = [self.tabs.tabText(i) for i in range(self.tabs.count())]
        self.tabs.blockSignals(True)
        if shown != names:
            while self.tabs.count():
                self.tabs.removeTab(0)
            for name in names:
                self.tabs.addTab(name)
        self.tabs.setCurrentIndex(self.sheet_index)
        self.tabs.blockSignals(False)

    def _on_tab_changed(self, index):
        if index < 0 or index == self.sheet_index and self.sheet is self._shown:
            return
        self.sheet_index = index
        self._recalc()
        self._reset_model(keep=False)
        self._update_panel()
        self._update_stats()

    def add_sheet(self):
        used = {s.name for s in self.book.sheets}
        n = len(used) + 1
        while f"Sheet{n}" in used:
            n += 1

        def run():
            self.book.sheets.append(Sheet(f"Sheet{n}", [Column("A", role="X"), Column("B")]))
            self.sheet_index = len(self.book.sheets) - 1
        return self._commit("Add sheet", run)

    def rename_sheet(self, index, name):
        name = name.strip()
        if not name or any(i != index and s.name == name for i, s in enumerate(self.book.sheets)):
            self.window.status_message("Sheet names must be unique and not empty.")
            return False
        sheet = self.book.sheets[index]
        return self._commit("Rename sheet", lambda: setattr(sheet, "name", name))

    def delete_sheet(self, index):
        if len(self.book.sheets) <= 1:
            return False

        def run():
            del self.book.sheets[index]
            if index < self.sheet_index:
                self.sheet_index -= 1
        return self._commit("Delete sheet", run)

    def _begin_rename(self, index):
        if index < 0:
            return
        edit = QLineEdit(self.tabs)
        edit.setGeometry(self.tabs.tabRect(index).adjusted(2, 2, -2, -2))
        edit.setText(self.book.sheets[index].name)
        edit.selectAll()
        finished = []

        def done():
            if finished:
                return
            finished.append(1)
            text = edit.text()
            edit.deleteLater()
            self.rename_sheet(index, text)

        edit.editingFinished.connect(done)
        edit.show()
        edit.setFocus()

    def _show_tab_menu(self, pos):
        index = self.tabs.tabAt(pos)
        menu = QMenu(self)
        rename = menu.addAction("Rename")
        rename.setEnabled(index >= 0)
        rename.triggered.connect(lambda: self._begin_rename(index))
        delete = menu.addAction("Delete sheet")
        delete.setEnabled(index >= 0 and len(self.book.sheets) > 1)
        delete.triggered.connect(lambda: self.delete_sheet(index))
        menu.addAction("Add sheet").triggered.connect(lambda: self.add_sheet())
        menu.popup(self.tabs.mapToGlobal(pos))

    def _show_col_header_menu(self, pos):
        header = self.frozen.horizontalHeader()
        col = header.logicalIndexAt(pos)
        if 0 <= col < len(self.sheet.columns) and col not in self._selected_only():
            self.view.selectColumn(col)
        menu = QMenu(self)
        for item in (("Cut", self.cut_selection), ("Copy", self.copy_selection),
                     ("Paste", lambda: self.paste_text(QGuiApplication.clipboard().text())),
                     ("Delete", self.clear_selection), None,
                     ("Add column", self.add_column), ("Delete columns", self.delete_columns)):
            if item is None:
                menu.addSeparator()
            else:
                text, run = item
                menu.addAction(text).triggered.connect(lambda _=False, f=run: f())
        menu.addSeparator()
        roles = menu.addMenu("Set as")
        for role in ROLES:
            roles.addAction(role).triggered.connect(lambda _=False, r=role: self.set_role(r))
        menu.popup(header.mapToGlobal(pos))

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        for item in (("Cut", self.cut_selection), ("Copy", self.copy_selection),
                          ("Paste", lambda: self.paste_text(QGuiApplication.clipboard().text())),
                          ("Delete", self.clear_selection), None,
                          ("Insert rows", self.insert_rows), ("Delete rows", self.delete_rows), None,
                          ("Add column", self.add_column), ("Delete columns", self.delete_columns)):
            if item is None:
                menu.addSeparator()
            else:
                text, run = item
                menu.addAction(text).triggered.connect(lambda _=False, f=run: f())
        roles = menu.addMenu("Set as")
        for role in ROLES:
            roles.addAction(role).triggered.connect(lambda _=False, r=role: self.set_role(r))
        menu.popup(self.sender().viewport().mapToGlobal(pos))

    # Window

    def properties_widget(self):
        self._update_panel()
        return self.panel


# Commands

def _active(window):
    editor = window.current_editor()
    return editor if isinstance(editor, SheetEditor) else None


def install(window):
    """Register the book editor and the Data commands on `window`."""
    window.register_editor("book", lambda item, win: SheetEditor(item, win))

    def on_editor(method, *args):
        def run():
            editor = _active(window)
            if editor is not None:
                getattr(editor, method)(*args)
        return run

    def enabled():
        return _active(window) is not None

    specs = [
        ("data.add_sheet", "Add Sheet", "Add_Sheet", "Add a sheet to this book", "add_sheet", ()),
        ("data.add_column", "Add Column", "Add_Column", "Add a column after the selected one", "add_column", ()),
        ("data.delete_columns", "Delete Columns", "Delete", "Delete the selected columns", "delete_columns", ()),
        ("data.insert_rows", "Insert Rows", "Insert_Rows", "Insert rows above the selected rows", "insert_rows", ()),
        ("data.delete_rows", "Delete Rows", "Delete", "Delete the selected rows", "delete_rows", ()),
        ("data.set_x", "Set as X", "Set_as_X", "Use the selected columns as X", "set_role", ("X",)),
        ("data.set_y", "Set as Y", "Set_as_Y", "Use the selected columns as Y", "set_role", ("Y",)),
        ("data.set_z", "Set as Z", "Set_as_Z", "Use the selected columns as Z", "set_role", ("Z",)),
        ("data.set_yerr", "Set as Y Error", "Set_as_Y_Error", "Use the selected columns as Y error",
         "set_role", ("YErr",)),
        ("data.set_label", "Set as Label", "Set_as_Label", "Use the selected columns as labels",
         "set_role", ("Label",)),
        ("data.set_values", "Set Column Values", "Set_Column_Values", "Type a formula for the current column",
         "edit_formula", ()),
        ("data.recalculate", "Recalculate", "Recalculate", "Calculate every formula column again",
         "recalculate", ()),
    ]
    for command_id, text, icon, tip, method, args in specs:
        window.commands.register(Command(command_id, text, icon, "", tip, on_editor(method, *args), enabled))

    menu = window.menu("Data")
    for command_id in ("data.add_sheet", "data.add_column", "data.delete_columns", "data.insert_rows",
                       "data.delete_rows"):
        window.add_to_menu("Data", command_id)
    menu.addSeparator()
    for command_id in ("data.set_x", "data.set_y", "data.set_z", "data.set_yerr", "data.set_label"):
        window.add_to_menu("Data", command_id)
    menu.addSeparator()
    for command_id in ("data.set_values", "data.recalculate"):
        window.add_to_menu("Data", command_id)

    for command_id in ("data.add_column", "data.set_x", "data.set_y", "data.set_z", "data.set_yerr",
                       "data.set_values"):
        window.add_to_toolbar(command_id, "book")
