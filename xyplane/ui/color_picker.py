"""Color choosing parts for Properties: rows of preset colors, a honeycomb of fine steps, and the free picker
(a saturation and brightness square, a hue bar and a hex field).

ColorPalette holds all of them for one color and is used inline in the Color sections. ColorButton opens
ColorPalette without the free picker in its menu and the free picker (ColorPicker) in a kit.Popover."""

import re

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from xyplane.plot import settings as st
from xyplane.ui import theme
from xyplane.ui.kit import Lbl, TextField

PRESET_SIZE = 12
HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def _hsl(h, s, l):
    return QColor.fromHslF((h % 360) / 360.0, s, l).name().upper()


def _twelve(fn):
    return [fn(i) for i in range(PRESET_SIZE)]


COLOR_PRESETS = (
    ("Default", list(st.PALETTE)),
    ("Rainbow", _twelve(lambda i: _hsl(i * 300 / 11, 0.85, 0.5))),
    ("Pastel", _twelve(lambda i: _hsl(i * 30, 0.7, 0.8))),
    ("Deep", _twelve(lambda i: _hsl(i * 30, 0.7, 0.3))),
    ("Grays", _twelve(lambda i: _hsl(0, 0.0, i / 12))),
)

HONEYCOMB_ROWS = (
    ("#FFFFFF", "#F2F4F8", "#DCE3EC", "#B8C4D4", "#6E7F96"),
    ("#FCE4E4", "#F7B2B2", "#F14040", "#C92A2A", "#7D1D1D", "#FFE8CC"),
    ("#FFF3BF", "#FCC419", "#CC9900", "#FB6501", "#D9480F", "#8E8E00", "#7D4E4E"),
    ("#E6FCF5", "#69DB7C", "#37AD6B", "#6FB802", "#2B8A3E", "#087F5B"),
    ("#E7F5FF", "#74C0FC", "#00CBCC", "#6699CC", "#1A6FDF", "#1864AB", "#0B2242"),
    ("#F3D9FA", "#DA77F2", "#B177DE", "#7950F2", "#4B308E"),
)


def preset_colors(name):
    return next((list(colors) for n, colors in COLOR_PRESETS if n == name), None)


def parse_hex(text):
    """'#RRGGBB' in capitals from user text with or without the '#', or None."""
    m = HEX_RE.match((text or "").strip())
    return "#" + m.group(1).upper() if m else None


def shade_row(hue, lightness_sat):
    """Twelve shades of one hue, from dark to light."""
    return _twelve(lambda i: _hsl(hue, lightness_sat, 0.08 + i * 0.077))


def shade_base(color):
    """(hue, HSL saturation) of a color, the base of its shade row."""
    c = QColor(color)
    h, s, l, _ = c.getHslF()
    return (max(h, 0.0) * 360.0, max(s, 0.0))


class SwatchRow(QWidget):
    """A row of equal color cells. A click picks a cell."""

    picked = Signal(str)
    HEIGHT = 18
    GAP = 3

    def __init__(self, colors=(), name="", parent=None):
        super().__init__(parent)
        self._colors = list(colors)
        self._current = ""
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)

    def colors(self):
        return list(self._colors)

    def set_colors(self, colors):
        self._colors = list(colors)
        self.update()

    def set_current(self, color):
        color = (color or "").upper()
        if color != self._current:
            self._current = color
            self.update()

    def cell_rect(self, index):
        n = max(len(self._colors), 1)
        width = (self.width() - self.GAP * (n - 1)) / n
        return QRectF(index * (width + self.GAP), 0, width, self.height())

    def index_at(self, pos):
        for i in range(len(self._colors)):
            if self.cell_rect(i).adjusted(-self.GAP / 2, 0, self.GAP / 2, 0).contains(pos):
                return i
        return -1

    def pick(self, index):
        if 0 <= index < len(self._colors):
            self.picked.emit(self._colors[index])

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.pick(self.index_at(event.position()))

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            i = self.index_at(QPointF(event.pos()))
            if i >= 0:
                QToolTip.showText(event.globalPos(), self._colors[i], self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, color in enumerate(self._colors):
            rect = self.cell_rect(i)
            p.setPen(QPen(QColor(0, 0, 0, 40), 1))
            p.setBrush(QColor(color))
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)
            if color.upper() == self._current:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#FFFFFF"), 2))
                p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 2, 2)
                p.setPen(QPen(QColor(theme.INK), 1.2))
                p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)


class Honeycomb(QWidget):
    """Round cells in staggered rows, centered. A click picks a cell."""

    picked = Signal(str)
    CELL = 18
    GAP = 4
    ROW_GAP = 3

    def __init__(self, rows=HONEYCOMB_ROWS, parent=None):
        super().__init__(parent)
        self._rows = [list(r) for r in rows]
        self._current = ""
        widest = max(len(r) for r in self._rows)
        self.setFixedSize(widest * self.CELL + (widest - 1) * self.GAP,
                          len(self._rows) * self.CELL + (len(self._rows) - 1) * self.ROW_GAP)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAccessibleName("Fine steps")

    def colors(self):
        return [c for row in self._rows for c in row]

    def set_current(self, color):
        color = (color or "").upper()
        if color != self._current:
            self._current = color
            self.update()

    def cell_rect(self, row, col):
        n = len(self._rows[row])
        left = (self.width() - (n * self.CELL + (n - 1) * self.GAP)) / 2
        return QRectF(left + col * (self.CELL + self.GAP), row * (self.CELL + self.ROW_GAP), self.CELL, self.CELL)

    def color_at(self, pos):
        for r, row in enumerate(self._rows):
            for c, color in enumerate(row):
                if self.cell_rect(r, c).contains(pos):
                    return color
        return None

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            color = self.color_at(event.position())
            if color:
                self.picked.emit(color)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            color = self.color_at(QPointF(event.pos()))
            if color:
                QToolTip.showText(event.globalPos(), color, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for r, row in enumerate(self._rows):
            for c, color in enumerate(row):
                rect = self.cell_rect(r, c)
                p.setPen(QPen(QColor(0, 0, 0, 50), 1))
                p.setBrush(QColor(color))
                p.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))
                if color.upper() == self._current:
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor("#FFFFFF"), 2))
                    p.drawEllipse(rect.adjusted(2, 2, -2, -2))
                    p.setPen(QPen(QColor(theme.INK), 1.2))
                    p.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))


class _Square(QWidget):
    """Saturation to the right and brightness upward, for one hue."""

    changed = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hue, self.sat, self.val = 0.0, 0.0, 0.0
        self.setFixedHeight(120)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setCursor(Qt.CrossCursor)
        self.setAccessibleName("Saturation and brightness")

    def set_hsv(self, h, s, v):
        self.hue, self.sat, self.val = h, s, v
        self.update()

    def _from_pos(self, pos):
        s = min(max(pos.x() / max(self.width(), 1), 0.0), 1.0)
        v = 1.0 - min(max(pos.y() / max(self.height(), 1), 0.0), 1.0)
        self.changed.emit(s, v)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._from_pos(event.position())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self._from_pos(event.position())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect())
        across = QLinearGradient(rect.topLeft(), rect.topRight())
        across.setColorAt(0, QColor("#FFFFFF"))
        across.setColorAt(1, QColor.fromHsvF(self.hue / 360.0, 1.0, 1.0))
        p.setPen(Qt.NoPen)
        p.setBrush(across)
        p.drawRoundedRect(rect, 4, 4)
        up = QLinearGradient(rect.bottomLeft(), rect.topLeft())
        up.setColorAt(0, QColor(0, 0, 0, 255))
        up.setColorAt(1, QColor(0, 0, 0, 0))
        p.setBrush(up)
        p.drawRoundedRect(rect, 4, 4)
        x, y = self.sat * rect.width(), (1.0 - self.val) * rect.height()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 130), 1))
        p.drawEllipse(QPointF(x, y), 6.5, 6.5)
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.drawEllipse(QPointF(x, y), 5, 5)


class _HueBar(QWidget):
    changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hue = 0.0
        self.setFixedHeight(14)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Hue")

    def set_hue(self, hue):
        self.hue = hue
        self.update()

    def _from_pos(self, pos):
        self.changed.emit(min(max(pos.x() / max(self.width(), 1), 0.0), 1.0) * 359.0)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._from_pos(event.position())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self._from_pos(event.position())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bar = QRectF(self.rect()).adjusted(0, 3, 0, -3)
        grad = QLinearGradient(bar.topLeft(), bar.topRight())
        for i in range(7):
            grad.setColorAt(i / 6, QColor.fromHsvF(min(i * 60, 359) / 360.0, 1.0, 1.0))
        p.setPen(Qt.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(bar, 4, 4)
        x = self.hue / 359.0 * self.width()
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.setBrush(QColor.fromHsvF(self.hue / 360.0, 1.0, 1.0))
        p.drawEllipse(QPointF(min(max(x, 7), self.width() - 7), self.height() / 2), 6, 6)


class ColorPicker(QWidget):
    """A saturation and brightness square, a hue bar and a hex field. `picked` sends '#RRGGBB'."""

    picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue = 0.0
        self._color = "#000000"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.square = _Square()
        self.hue_bar = _HueBar()
        self.hex = TextField(placeholder="#RRGGBB")
        self.hex.setAccessibleName("Hex code")
        layout.addWidget(self.square)
        layout.addWidget(self.hue_bar)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        name = Lbl("Hex")
        name.setFixedWidth(84)
        row.addWidget(name)
        row.addWidget(self.hex, 1)
        layout.addLayout(row)
        self.square.changed.connect(self._from_square)
        self.hue_bar.changed.connect(self._from_hue)
        self.hex.textEdited.connect(self._from_text)
        self.hex.editingFinished.connect(lambda: self.hex.setText(self._color))
        self.set_color(self._color)

    def color(self):
        return self._color

    def set_color(self, color):
        """Show a color without sending `picked`."""
        c = QColor(color)
        if not c.isValid():
            return
        h, s, v, _ = c.getHsvF()
        # A gray has no hue, so the bar keeps the last hue it had.
        if s > 0 and h >= 0:
            self._hue = h * 360.0
        self._color = c.name().upper()
        self.square.set_hsv(self._hue, s, v)
        self.hue_bar.set_hue(self._hue)
        if not self.hex.hasFocus():
            self.hex.setText(self._color)

    def _emit(self, h, s, v):
        self._hue = h
        color = QColor.fromHsvF(h / 360.0, s, v).name().upper()
        self._color = color
        self.square.set_hsv(h, s, v)
        self.hue_bar.set_hue(h)
        if not self.hex.hasFocus():
            self.hex.setText(color)
        self.picked.emit(color)

    def _from_square(self, s, v):
        self._emit(self._hue, s, v)

    def _from_hue(self, hue):
        self._emit(hue, self.square.sat, self.square.val)

    def _from_text(self, text):
        color = parse_hex(text)
        if color:
            self.set_color(color)
            self.picked.emit(color)


class ColorPalette(QWidget):
    """Preset rows, shades of the current color, the honeycomb and (when `free`) the free picker.
    `picked` sends '#RRGGBB' for every choice."""

    picked = Signal(str)

    def __init__(self, parent=None, free=True, label="Color"):
        super().__init__(parent)
        self._color = "#000000"
        self._shade_base = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.rows = {}
        for name, colors in COLOR_PRESETS:
            self._add_row(layout, name, colors, f"{label}, {name}")
        self._add_row(layout, "Shades of this color", [], f"{label}, shades")
        layout.addWidget(Lbl("Fine steps"))
        self.honeycomb = Honeycomb()
        self.honeycomb.picked.connect(self.picked)
        layout.addWidget(self.honeycomb, 0, Qt.AlignHCenter)
        self.picker = None
        if free:
            layout.addWidget(Lbl("Custom"))
            self.picker = ColorPicker()
            self.picker.picked.connect(self._from_picker)
            layout.addWidget(self.picker)
        self.set_color(self._color)

    def _add_row(self, layout, name, colors, accessible):
        layout.addWidget(Lbl(name))
        row = SwatchRow(colors, accessible)
        row.picked.connect(lambda c, shades=name.startswith("Shades"): self._row_picked(c, shades))
        layout.addWidget(row)
        self.rows[name] = row

    def _row_picked(self, color, from_shades):
        # A shade is rounded to whole bytes, so the row keeps its base while the color is one of its cells.
        if from_shades:
            self._shade_base = self._current_base()
        self.picked.emit(color)

    def _from_picker(self, color):
        self._color = color
        self._refresh(skip_picker=True)
        self.picked.emit(color)

    def _current_base(self):
        row = self.rows["Shades of this color"].colors()
        if self._shade_base is not None and self._color in row:
            return self._shade_base
        return shade_base(self._color)

    def color(self):
        return self._color

    def set_color(self, color):
        """Show a color without sending `picked`."""
        if QColor(color).isValid():
            self._color = QColor(color).name().upper()
            self._refresh()

    def _refresh(self, skip_picker=False):
        base = self._current_base()
        self._shade_base = base
        self.rows["Shades of this color"].set_colors(shade_row(*base))
        for row in self.rows.values():
            row.set_current(self._color)
        self.honeycomb.set_current(self._color)
        if self.picker is not None and not skip_picker:
            self.picker.set_color(self._color)

    def sizeHint(self):
        return QSize(260, super().sizeHint().height())
