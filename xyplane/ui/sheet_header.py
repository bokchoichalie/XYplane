"""Book editor parts that draw the sheet chrome: the column header, the sheet tabs and the column panel.

ColumnHeader()          Column header: column letter in bold and a role chip (the look of kit.RoleChip). The selected column is teal.
SheetTabs()             Row of sheet tabs under the grid. Same calls as a QTabBar: count, tabText, setCurrentIndex...
ColumnPanel(editor)     Properties of the current column: COLUMN, VALUES and STATISTICS. Edits go through the editor.
"""

import numpy as np
from PySide6.QtCore import QModelIndex, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QLabel, QVBoxLayout, QWidget
from shiboken6 import isValid

from xyplane.model import ROLES
from xyplane.ui import theme
from xyplane.ui.kit import (
    ROLE_COLORS, Dropdown, Lbl, PropertyRow, SectionTitle, SegmentedButton, SheetTab, StackedField, TextField,
    UnitField,
)

CHIP_GAP = 6
CHIP_TEXT_PX = 11
CHIP_PAD = 5
CHIP_HEIGHT = 17
TYPE_ITEMS = ("Number", "Text")
DECIMAL_ITEMS = ("Auto",) + tuple(str(n) for n in range(16))
NAME_WIDTH = 84  # as in the graph Properties and Analysis, so the fields stay put when the tab changes


class ColumnHeader(QHeaderView):
    """Column header that shows the letter and the role chip. The selected column has a teal fill and line."""

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.setSectionsClickable(True)
        self.setHighlightSections(True)
        self.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)

    @staticmethod
    def _chip_font(painter):
        font = QFont(painter.font())
        font.setBold(False)
        font.setPixelSize(CHIP_TEXT_PX)
        return font

    def _chip_width(self, painter, text):
        return QFontMetrics(self._chip_font(painter)).horizontalAdvance(text) + 2 * CHIP_PAD + 2

    def _paint_chip(self, painter, role, x, rect, text=None):
        """Draw the role chip with the colors of kit.RoleChip. A widget cannot be rendered inside a header section.
        `text` is the chip text when it differs from the role (X1, Y2)."""
        border, fill = ROLE_COLORS.get(role, ROLE_COLORS["Label"])
        text = text or role
        font = self._chip_font(painter)
        width = self._chip_width(painter, text)
        if x + width > rect.right() - 2:
            return
        box = QRectF(x + 0.5, rect.top() + (rect.height() - 2 - CHIP_HEIGHT) / 2 + 0.5, width - 1, CHIP_HEIGHT - 1)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(border))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(box, 3, 3)
        painter.setFont(font)
        painter.setPen(QColor(theme.INK))
        painter.drawText(box, int(Qt.AlignCenter), text)

    def paintSection(self, painter: QPainter, rect, logical):
        if not rect.isValid():
            return
        model = self.model()
        role = model.headerData(logical, Qt.Horizontal, Qt.UserRole)
        if role is None:
            return
        selected = self.selectionModel() is not None and self.selectionModel().columnIntersectsSelection(
            logical, QModelIndex())
        painter.save()
        painter.fillRect(rect, QColor(theme.ACCENT_BG if selected else theme.PANEL))
        painter.setPen(QColor(theme.LINE2))
        painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
        if selected:
            painter.fillRect(rect.left(), rect.bottom() - 1, rect.width(), 2, QColor(theme.ACCENT))
        font = QFont(painter.font())
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(theme.INK))
        name = model.headerData(logical, Qt.Horizontal, Qt.DisplayRole)
        tag = model.headerData(logical, Qt.Horizontal, Qt.UserRole + 1)
        name_width = QFontMetrics(font).horizontalAdvance(name)
        # The letter and the chip sit together in the middle, over the centre of the column.
        total = name_width + CHIP_GAP + self._chip_width(painter, tag or role)
        x = rect.left() + max(8, (rect.width() - total) // 2)
        painter.drawText(QRect(x, rect.top(), name_width + 2, rect.height() - 2),
                         int(Qt.AlignLeft | Qt.AlignVCenter), name)
        self._paint_chip(painter, role, x + name_width + CHIP_GAP, rect, tag)
        painter.restore()


class _Tab(SheetTab):
    doubleClicked = Signal()

    def mouseDoubleClickEvent(self, event):
        self.doubleClicked.emit()
        event.accept()


class SheetTabs(QWidget):
    """Sheet tabs made of kit SheetTab buttons. It has the calls of a QTabBar that the editor uses."""

    currentChanged = Signal(int)
    tabBarDoubleClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SheetTabs")
        self.setFixedHeight(26)
        self._tabs = []
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self._row = row
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    def count(self):
        return len(self._tabs)

    def tabText(self, index):
        return self._tabs[index].text() if 0 <= index < len(self._tabs) else ""

    def tabIconName(self, index):
        return self._tabs[index].icon_name if 0 <= index < len(self._tabs) else ""

    def addTab(self, text, icon=""):
        tab = _Tab(text, self)
        tab.icon_name = icon
        if icon:
            tab.setIcon(theme.icon(icon))
        tab.toggled.connect(lambda on, t=tab: self._on_toggled(t, on))
        tab.doubleClicked.connect(lambda t=tab: self.tabBarDoubleClicked.emit(self._tabs.index(t)))
        self._tabs.append(tab)
        self._row.addWidget(tab)
        tab.show()
        return len(self._tabs) - 1

    def removeTab(self, index):
        if not 0 <= index < len(self._tabs):
            return
        tab = self._tabs.pop(index)
        self._row.removeWidget(tab)
        # The tab leaves the exclusive group at once. It keeps its parent: a tab without one can be shown again
        # by a pending event before it is deleted, and then it opens as a small window.
        tab.setAutoExclusive(False)
        tab.hide()
        tab.deleteLater()

    def currentIndex(self):
        return next((i for i, t in enumerate(self._tabs) if t.isChecked()), -1)

    def setCurrentIndex(self, index):
        if 0 <= index < len(self._tabs):
            self._tabs[index].setChecked(True)

    def tabAt(self, pos):
        child = self.childAt(pos)
        while child is not None and child is not self:
            if child in self._tabs:
                return self._tabs.index(child)
            child = child.parentWidget()
        return -1

    def tabRect(self, index):
        return self._tabs[index].geometry()

    def _on_toggled(self, tab, on):
        if on and tab in self._tabs:
            self.currentChanged.emit(self._tabs.index(tab))


def _section(title):
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(SectionTitle(title))
    return box, layout


class ColumnPanel(QWidget):
    """Properties of the current column. Edits go through the editor, so they can be undone."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self._busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(18)

        head = QWidget()
        head_layout = QVBoxLayout(head)
        head_layout.setContentsMargins(0, 0, 0, 0)
        head_layout.setSpacing(0)
        self.title = QLabel()
        self.title.setObjectName("ColumnTitle")
        self.title.setStyleSheet(
            f"QLabel#ColumnTitle {{ font-size: 15px; font-weight: 600; color: {theme.INK}; background: transparent; }}")
        self.path = Lbl()
        head_layout.addWidget(self.title)
        head_layout.addWidget(self.path)
        layout.addWidget(head)

        self.name = TextField()
        self.long_name = TextField()
        self.unit = UnitField()
        self.unit.arrow.setAccessibleName("Choose unit")
        self.unit.arrow.setToolTip("Choose unit")
        self.role = SegmentedButton(ROLES, role=True, equal=True, current=-1)
        self.role.setAccessibleName("Role")
        column, column_layout = _section("Column")
        self.name.setToolTip("Short name that formulas and analysis results use; unique in the sheet")
        self.long_name.setToolTip("Axis title of graphs of this column")
        for label, field in (("Name", self.name), ("Title", self.long_name), ("Unit", self.unit),
                             ("Role", self.role)):
            column_layout.addWidget(PropertyRow(label, field, name_width=NAME_WIDTH))
        layout.addWidget(column)

        self.format = Dropdown(TYPE_ITEMS)
        self.decimals = Dropdown(DECIMAL_ITEMS)
        self.formula = TextField(placeholder="e.g. {Force} / {Area}")
        self.formula.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.formula.setAccessibleName("Formula")
        values, values_layout = _section("Values")
        values_layout.addWidget(PropertyRow("Type", self.format, name_width=NAME_WIDTH))
        values_layout.addWidget(PropertyRow("Decimals", self.decimals, name_width=NAME_WIDTH))
        values_layout.addWidget(StackedField("Formula", self.formula))
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {theme.ERROR};")
        values_layout.addWidget(self.error)
        layout.addWidget(values)

        stats, stats_layout = _section("Statistics")
        stats_layout.setSpacing(4)
        self.stat_n, self.stat_mean, self.stat_sd = QLabel("—"), QLabel("—"), QLabel("—")
        self.stat_min, self.stat_max = QLabel("—"), QLabel("—")
        for label_text, widget in (("N", self.stat_n), ("Mean", self.stat_mean), ("SD", self.stat_sd),
                                   ("Min", self.stat_min), ("Max", self.stat_max)):
            widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
            font = widget.font()
            font.setBold(True)
            widget.setFont(font)
            stats_layout.addWidget(PropertyRow(label_text, widget, name_width=NAME_WIDTH))
        layout.addWidget(stats)
        layout.addStretch(1)

        self.name.editingFinished.connect(lambda: self._set("name", self.name.text()))
        self.long_name.editingFinished.connect(lambda: self._set("long_name", self.long_name.text()))
        self.unit.textCommitted.connect(lambda text: self._set("unit", text))
        self.unit.chooseRequested.connect(lambda: self._run(
            lambda i: editor.choose_unit(i, self.unit.arrow.mapToGlobal(self.unit.arrow.rect().bottomLeft()))))
        self.role.activated.connect(lambda _: self._set("role", self.role.currentText()))
        self.format.activated.connect(lambda _: self._run(
            lambda i: editor.set_column_type(i, "numeric" if self.format.currentText() == TYPE_ITEMS[0] else "text")))
        self.decimals.activated.connect(lambda index: self._run(lambda i: editor.set_decimals(i, index - 1)))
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
            has = 0 <= index < len(columns)
            for w in (self.name, self.role, self.long_name, self.unit, self.format, self.decimals, self.formula):
                w.setEnabled(has)
            if has:
                c = columns[index]
                self.title.setText(f"Column {c.name}")
                self.path.setText(" › ".join((ed.book.name, ed.sheet.name)) + (f" · {c.long_name}" if c.long_name else ""))
                self.name.setText(c.name)
                self.role.setCurrentText(c.role)
                self.long_name.setText(c.long_name)
                self.unit.setText(c.unit)
                self.format.setCurrentIndex(0 if c.is_numeric else 1)
                self.decimals.setEnabled(c.is_numeric)
                self.decimals.setCurrentIndex(0 if c.decimals is None else c.decimals + 1)
                self.formula.setText(c.formula)
                self.error.setText(ed.errors.get(c.id, ""))
                # An empty line would still take a row and widen the gap above STATISTICS.
                self.error.setVisible(bool(self.error.text()))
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
                self.title.setText("Sheet")
                self.path.setText(f"{ed.book.name} › {ed.sheet.name}")
                self.formula.setText("")
                self.error.setText("")
                self.error.hide()
                for w in (self.stat_n, self.stat_mean, self.stat_sd, self.stat_min, self.stat_max):
                    w.setText("—")
        finally:
            self._busy = False
