"""Shared UI parts. Every screen is built from these, so a part looks the same everywhere.

Part | design element | screens
IconButton, icon_button        | .ib icon button, 28 px (icon 18)                    | all panels
toolbar_button                 | .tb .ib toolbar button, 32 px (icon 24)             | toolbar, Book, Graph
box_icon_button                | .ab boxed icon button, 22 px                        | Properties lists
fold_button                    | panel fold arrow, 24 px                             | panel headers
tool_text_button               | boxed tool button with text (Plot, Save as board)   | toolbar
overview_toggle                | Overview toggle (mint off, orange on)               | toolbar
push_button, accent_button     | .pb button, and .pb with teal border + bold         | Properties, Analysis
primary_button                 | filled button (Approve, Send)                       | Assistant
CopyButton, export_button      | Copy (teal border, icon), Export (orange border)    | page row
chip_button                    | section chip                                        | Properties, Analysis
SectionGrid, TileGrid          | 3 column grid, equal widths, never overflows        | Properties, Analysis
PlotTile                       | plot type tile (panel and picker variants)          | Properties, Plot picker
SegmentedButton                | .seg (single choice or press mode, role variant)    | page row, Overview, Book
NumberField                    | .nf number box, unit inside, wheel and arrow keys   | page row, Properties
TextField                      | .fld text box                                       | all panels
Dropdown                       | select.fld                                          | all panels
UnitField                      | unit box with a chooser arrow                       | Book column panel
CheckBox                       | check box                                           | all panels
PanelHeader, FoldPanel         | panel header (32 px, fold arrow) and folding panel  | all side panels
SectionTitle                   | .sec small caps title                               | panels
Lbl                            | .lbl 11 px label                                    | all panels
PropertyRow, StackedField      | name column + field, label above field              | Properties
VSeparator, HSeparator         | .sep and 1 px rule                                  | toolbar, panels
RoleChip, ColumnChip           | role chip (X, Y, Z, YErr, Label), column chip       | Book, Plot picker
NumberBadge                    | 16 px number badge                                  | Overview
SheetTab                       | sheet tab under the grid                            | Book
UserBubble, ReplyText          | chat bubble and plain reply                         | Assistant
ApprovalCard                   | approval card (Approve, Cancel)                     | Assistant
MessageInput                   | message box                                         | Assistant
TipBalloon, tip_text           | hover tip look and its text format                  | all
PopoverCard, Popover           | popover card with shadow, and its pop-up window     | Assistant settings, menus
ZoomCluster, StatusPill        | status bar zoom group and status pill               | status bar
"""

from dataclasses import dataclass

import math
import sys

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPolygonF,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from xyplane.ui import theme
from xyplane.ui.commands import TipButton

HOVER_BG = theme.ACCENT_BG
PRESSED_BG = "#CDE9EE"
PRIMARY = theme.ACCENT
PRIMARY_HOVER = "#087F94"
PRIMARY_PRESSED = "#076C7E"
ROLE_Z_BG = "#EEF2F8"
USER_BUBBLE_BG = theme.TIP_BG
SELECTED_BORDER = theme.ACCENT
TILE_BORDER = theme.LINE
SHADOW_COLOR = QColor(11, 34, 66, 41)
TIP_SHADOW_COLOR = QColor(11, 34, 66, 31)
COPIED_MS = 1500
_QMAX = 16777215

NORMAL = QFont.Weight.Normal
SEMIBOLD = QFont.Weight.DemiBold
BOLD = QFont.Weight.Bold

ROLE_COLORS = {
    "X": (theme.ACCENT, theme.ACCENT_BG),
    "Y": (theme.ORANGE, theme.ORANGE_BG),
    "Z": (theme.TEXT2, ROLE_Z_BG),
    "YErr": (theme.LINE2, theme.WORK),
    "Label": (theme.LINE2, theme.WORK),
}


def _font(base, px, weight=NORMAL):
    font = QFont(base)
    font.setPixelSize(px)
    font.setWeight(weight)
    return font


def fit_text(metrics, text, width):
    """`text`, with an ellipsis only when it does not fit. Qt rounds horizontalAdvance but elides by the exact width,
    so a text in a widget sized by its own advance would lose its end where glyph widths are fractional (macOS)."""
    return text if metrics.horizontalAdvance(text) <= width else metrics.elidedText(text, Qt.ElideRight, width)


def _as_icon(icon):
    if isinstance(icon, QIcon):
        return icon
    if isinstance(icon, str) and icon:
        return theme.icon(icon)
    return QIcon()


def tip_text(name, shortcut="", action=""):
    """The two line hover tip: name and shortcut, then what the button does."""
    head = f"{name}   {shortcut}" if shortcut else name
    return f"{head}\n{action}" if action else head


# ---------------------------------------------------------------- buttons


@dataclass(frozen=True)
class Look:
    bg: str = theme.WORK
    hover: str = HOVER_BG
    pressed: str = PRESSED_BG
    on_bg: str = ""
    border: str = ""
    on_border: str = ""
    fg: str = theme.INK
    on_fg: str = ""
    weight: QFont.Weight = NORMAL
    on_weight: QFont.Weight = None
    radius: float = 4
    px: int = 12
    pad: int = 10
    gap: int = 6
    icon: int = 16
    dashed: bool = False
    dim: float = 1.0


def _replace(look, **changes):
    values = dict(look.__dict__)
    values.update(changes)
    return Look(**values)


class KitButton(TipButton):
    """A flat button that paints itself from a Look, so it keeps its look under any global stylesheet."""

    def __init__(self, text="", icon="", *, look, height=24, width=0, min_width=0, shrink=False, parent=None):
        super().__init__(height, look.icon, parent)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(_QMAX, _QMAX)
        self.setFixedHeight(height)
        if width:
            self.setFixedWidth(width)
        self._look = look
        self._min_width = min_width
        self._shrink = shrink
        self._height = height
        if text:
            self.setText(text)
        self.setIcon(_as_icon(icon))
        self.setSizePolicy(QSizePolicy.Ignored if shrink else QSizePolicy.Preferred, QSizePolicy.Fixed)

    @property
    def look(self):
        return self._look

    def set_look(self, look):
        self._look = look
        self.setIconSize(QSize(look.icon, look.icon))
        self.updateGeometry()
        self.update()

    def _weight(self):
        look = self._look
        if self.isChecked() and look.on_weight is not None:
            return look.on_weight
        return look.weight

    def _text_font(self):
        return _font(self.font(), self._look.px, self._weight())

    def _has_icon(self):
        return not self.icon().isNull()

    def _content_width(self):
        look = self._look
        # A checkable button is sized for the wider of its two weights, so choosing it neither clips its text
        # nor changes its width.
        weights = {look.weight, look.on_weight} if self.isCheckable() and look.on_weight is not None else {
            self._weight()}
        width = max(QFontMetrics(_font(self.font(), look.px, w)).horizontalAdvance(self.text())
                    for w in weights) if self.text() else 0
        if self._has_icon():
            width += look.icon + (look.gap if self.text() else 0)
        return width

    def sizeHint(self):
        width = self._content_width() + 2 * self._look.pad + 2
        return QSize(max(width, self._min_width), self._height)

    def minimumSizeHint(self):
        return QSize(0 if self._shrink else self.sizeHint().width(), self._height)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def _background(self):
        look, checked = self._look, self.isChecked()
        if not self.isEnabled():
            return look.on_bg if checked and look.on_bg else look.bg
        if self.isDown() and look.pressed:
            return look.pressed
        if checked and look.on_bg:
            return look.on_bg
        if self.underMouse():
            return look.hover
        return look.bg

    def _border(self):
        look = self._look
        if not self.isEnabled():
            return theme.LINE if look.border else ""
        if self.isChecked() and look.on_border:
            return look.on_border
        return look.border

    def _foreground(self):
        look = self._look
        if not self.isEnabled():
            return theme.DISABLED
        if self.isChecked() and look.on_fg:
            return look.on_fg
        return look.fg

    def _paint_box(self, p, rect=None):
        look = self._look
        rect = QRectF(self.rect()) if rect is None else rect
        bg, border = self._background(), self._border()
        pen = Qt.NoPen
        if border:
            pen = QPen(QColor(border), 1, Qt.DashLine if look.dashed else Qt.SolidLine)
            rect = rect.adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(pen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(rect, look.radius, look.radius)

    def _paint_content(self, p, rect=None):
        look = self._look
        rect = QRect(self.rect()) if rect is None else rect
        text = self.text()
        fm = QFontMetrics(self._text_font())
        icon_w = look.icon if self._has_icon() else 0
        gap = look.gap if icon_w and text else 0
        room = rect.width() - 2 * look.pad - 2
        text_w = min(fm.horizontalAdvance(text), max(0, room - icon_w - gap)) if text else 0
        x = rect.left() + (rect.width() - (icon_w + gap + text_w)) / 2
        if icon_w:
            mode = QIcon.Normal if self.isEnabled() else QIcon.Disabled
            box = QRect(round(x), rect.top() + (rect.height() - icon_w) // 2, icon_w, icon_w)
            self.icon().paint(p, box, Qt.AlignCenter, mode, QIcon.Off)
            x += icon_w + gap
        if text:
            p.setFont(self._text_font())
            p.setPen(QColor(self._foreground()))
            shown = fit_text(fm, text, text_w)
            p.drawText(QRectF(x, rect.top(), text_w + 1, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, shown)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled() and self._look.dim < 1:
            p.setOpacity(self._look.dim)
        self._paint_box(p)
        self._paint_content(p)


_ICON_LOOK = Look(bg="transparent", on_bg=HOVER_BG, icon=18)
_PLAIN_LOOK = Look(border=theme.LINE2)
_TOOL_TEXT_LOOK = Look(border=theme.LINE2, weight=SEMIBOLD, icon=24)
_PRIMARY_LOOK = Look(
    bg=PRIMARY, hover=PRIMARY_HOVER, pressed=PRIMARY_PRESSED, fg="#FFFFFF", weight=SEMIBOLD
)
_CHIP_LOOK = Look(
    hover=theme.WORK, border=theme.LINE2, on_bg=theme.ACCENT_BG, on_border=SELECTED_BORDER,
    weight=NORMAL, on_weight=SEMIBOLD, px=11,
)


class IconButton(KitButton):
    def __init__(self, icon, tip="", *, size=28, icon_size=18, checkable=False, fg=theme.INK, parent=None):
        look = _replace(_ICON_LOOK, icon=icon_size, fg=fg)
        super().__init__("", icon, look=look, height=size, width=size, parent=parent)
        self.setCheckable(checkable)
        self.set_tip(tip)


def icon_button(icon, tip="", *, size=28, icon_size=18, checkable=False):
    return IconButton(icon, tip, size=size, icon_size=icon_size, checkable=checkable)


def toolbar_button(icon, tip="", *, checkable=False):
    return IconButton(icon, tip, size=32, icon_size=24, checkable=checkable)


def box_icon_button(icon, tip=""):
    button = KitButton("", icon, look=Look(border=theme.LINE2, icon=16), height=22, width=22)
    button.set_tip(tip)
    return button


class FoldButton(KitButton):
    """The panel fold chevron: down while open, right while folded. A drawn 10 px chevron, because the small
    filled triangles of a font look alike in both states."""

    def __init__(self, open=True):
        super().__init__(look=Look(bg="transparent", hover=HOVER_BG, pad=0), height=24, width=24)
        self.setCheckable(True)
        self.setChecked(open)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._paint_box(p)
        cx, cy = self.width() / 2, self.height() / 2
        points = [(-5, -2.5), (0, 2.5), (5, -2.5)] if self.isChecked() else [(-2.5, -5), (2.5, 0), (-2.5, 5)]
        p.setPen(QPen(QColor(self._foreground()), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(cx + x, cy + y) for x, y in points]))


def fold_button(open=True):
    return FoldButton(open)


def tool_text_button(text, icon="", tip=""):
    button = KitButton(text, icon, look=_TOOL_TEXT_LOOK, height=32)
    button.set_tip(tip)
    return button


def overview_toggle(text="Overview", icon="Board", tip=""):
    """Plain while off, as the other text buttons of the toolbar (Plot); orange while on, so the view it opened
    is plain to see."""
    look = Look(border=theme.LINE2, on_bg=theme.OVERVIEW_ON_BG, on_border=theme.OVERVIEW_ON_BORDER,
                weight=SEMIBOLD, icon=24)
    button = KitButton(text, icon, look=look, height=32)
    button.setCheckable(True)
    button.set_tip(tip)
    return button


def push_button(text, *, icon="", height=24, pad=10, tip=""):
    button = KitButton(text, icon, look=_replace(_PLAIN_LOOK, pad=pad), height=height)
    button.set_tip(tip)
    return button


def accent_button(text, *, icon="", height=24, pad=10, bold=True, tip=""):
    look = _replace(_PLAIN_LOOK, border=theme.ACCENT, pad=pad, weight=SEMIBOLD if bold else NORMAL)
    button = KitButton(text, icon, look=look, height=height)
    button.set_tip(tip)
    return button


def primary_button(text, *, height=24, pad=12, tip=""):
    button = KitButton(text, look=_replace(_PRIMARY_LOOK, pad=pad), height=height)
    button.set_tip(tip)
    return button


def export_button(text="Export", tip=""):
    look = _replace(_PLAIN_LOOK, border=theme.ORANGE, pad=12, weight=SEMIBOLD)
    button = KitButton(text, look=look, height=26)
    button.set_tip(tip)
    return button


class CopyButton(KitButton):
    """Teal bordered Copy button. `show_copied()` swaps the label for a short time."""

    def __init__(self, text="Copy", copied_text="Copied", icon="Copy", parent=None):
        look = _replace(_PLAIN_LOOK, border=theme.ACCENT, gap=5)
        super().__init__(text, icon, look=look, height=26, min_width=76, parent=parent)
        self._rest = text
        self._copied = copied_text
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._restore)

    def show_copied(self, ms=COPIED_MS):
        self.setText(self._copied)
        self._timer.start(ms)
        self.updateGeometry()

    def _restore(self):
        self.setText(self._rest)
        self.updateGeometry()


def chip_button(text, *, checkable=True):
    button = KitButton(text, look=_CHIP_LOOK, height=24, shrink=True)
    button.setCheckable(checkable)
    return button


class SheetTab(KitButton):
    """A sheet tab under the grid: square top, rounded bottom, a 2 px teal line when selected."""

    def __init__(self, text, parent=None):
        look = Look(bg="transparent", hover=HOVER_BG, pressed="", fg=theme.TEXT2, on_fg=theme.INK,
                    weight=NORMAL, on_weight=SEMIBOLD, pad=12, icon=14, gap=5)
        super().__init__(text, look=look, height=26, parent=parent)
        self.setCheckable(True)
        self.setAutoExclusive(True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if self.isChecked():
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0, -4, w, h + 4), 4, 4)
            p.setClipPath(clip)
            p.fillRect(QRectF(0, 0, w, h), QColor(theme.LINE))
            p.fillRect(QRectF(1, 0, w - 2, h - 2), QColor(theme.WORK))
            p.fillRect(QRectF(0, h - 2, w, 2), QColor(theme.ACCENT))
            p.setClipping(False)
        elif self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(HOVER_BG))
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, -4, w, h + 4), 4, 4)
            p.setClipPath(path)
            p.drawRect(QRectF(0, 0, w, h))
            p.setClipping(False)
        self._paint_content(p)


# ---------------------------------------------------------------- grids and tiles


class _EqualGridLayout(QLayout):
    """Columns of one width. The width follows the space, so the grid never grows past it."""

    def __init__(self, cols, gap, parent=None):
        super().__init__(parent)
        self._cols = cols
        self._gap = gap
        self._items = []
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def _column_widths(self, width):
        cols = self._cols
        room = max(0, width - self._gap * (cols - 1))
        base, extra = divmod(room, cols)
        return [base + (1 if i < extra else 0) for i in range(cols)]

    def _rows(self):
        shown = [item for item in self._items if not item.isEmpty()]
        return [shown[i:i + self._cols] for i in range(0, len(shown), self._cols)]

    def _row_height(self, row, widths):
        height = 0
        for i, item in enumerate(row):
            if item.hasHeightForWidth():
                height = max(height, item.heightForWidth(widths[i]))
            else:
                height = max(height, item.sizeHint().height())
        return height

    def heightForWidth(self, width):
        margins = self.contentsMargins()
        inner = width - margins.left() - margins.right()
        widths = self._column_widths(inner)
        rows = self._rows()
        total = sum(self._row_height(row, widths) for row in rows) + self._gap * max(0, len(rows) - 1)
        return total + margins.top() + margins.bottom()

    def sizeHint(self):
        return QSize(self._cols * 40, self.heightForWidth(self._cols * 40))

    def minimumSize(self):
        return QSize(0, self.heightForWidth(self._cols * 40))

    def setGeometry(self, rect):
        super().setGeometry(rect)
        margins = self.contentsMargins()
        inner = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        widths = self._column_widths(inner.width())
        y = inner.top()
        for row in self._rows():
            height = self._row_height(row, widths)
            x = inner.left()
            for i, item in enumerate(row):
                item.setGeometry(QRect(x, y, widths[i], height))
                x += widths[i] + self._gap
            y += height + self._gap


class TileGrid(QWidget):
    """Widgets in `cols` equal columns."""

    def __init__(self, cols=3, gap=4, parent=None):
        super().__init__(parent)
        self._grid = _EqualGridLayout(cols, gap, self)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

    @property
    def cols(self):
        return self._grid._cols

    def add(self, widget):
        self._grid.addWidget(widget)
        return widget

    def clear(self):
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                # deleteLater waits for the event loop; until then the old button would still paint.
                item.widget().hide()
                item.widget().deleteLater()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._grid.heightForWidth(width)

    def minimumSizeHint(self):
        return self._grid.minimumSize()

    def sizeHint(self):
        width = self.width() if self.width() > 100 else self._grid.sizeHint().width()
        return QSize(width, self.heightForWidth(width))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # A parent that is not a vertical box layout ignores heightForWidth, so ask for the height directly.
        height = self.heightForWidth(self.width())
        if height != self.minimumHeight():
            self.setMinimumHeight(height)
            self.updateGeometry()


class SectionGrid(TileGrid):
    """Section buttons in 3 equal columns. One is chosen at a time."""

    currentChanged = Signal(int)
    selected = Signal(str)

    def __init__(self, labels=(), cols=3, parent=None):
        super().__init__(cols, 4, parent)
        self._buttons = []
        self._current = -1
        self.set_labels(labels)

    def set_labels(self, labels):
        self.clear()
        self._buttons = []
        self._current = -1
        for i, label in enumerate(labels):
            button = chip_button(label)
            button.clicked.connect(lambda _=False, index=i: self.set_current(index, emit=True))
            self._buttons.append(button)
            self.add(button)
        self.updateGeometry()

    def labels(self):
        return [button.text() for button in self._buttons]

    def buttons(self):
        return list(self._buttons)

    def current(self):
        return self._current

    def current_label(self):
        return self._buttons[self._current].text() if self._current >= 0 else ""

    def set_current(self, index, emit=False):
        if index == self._current:
            if 0 <= index < len(self._buttons):
                self._buttons[index].setChecked(True)
            return
        self._current = index
        for i, button in enumerate(self._buttons):
            button.setChecked(i == index)
        if emit:
            self.currentChanged.emit(index)
            self.selected.emit(self.current_label())


class PlotTile(KitButton):
    """A plot type tile. `variant` "panel" is the 3 column Properties tile, "picker" the larger picker tile."""

    def __init__(self, text, icon=None, *, variant="panel", sub="", parent=None):
        picker = variant == "picker"
        look = Look(
            hover=theme.WORK, on_bg=theme.ACCENT_BG, border=theme.LINE if picker else theme.LINE2,
            on_border=SELECTED_BORDER, weight=NORMAL, on_weight=NORMAL if picker else SEMIBOLD,
            radius=6 if picker else 4, px=11, dashed=False, dim=0.45,
        )
        super().__init__("", look=look, height=56, shrink=True, parent=parent)
        self.setIcon(_as_icon(icon))
        self._name = text
        self._sub = sub
        self._picker = picker
        self._available = True
        self._reason = ""
        self.setCheckable(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumHeight(0)
        self.setMaximumHeight(_QMAX)

    def set_available(self, available, reason=""):
        """An unavailable tile is dashed and dim, and a click does nothing. `reason` is its tip."""
        self._available = available
        self._reason = reason
        self._look = _replace(self._look, dashed=not available, border=theme.LINE if not available else (
            theme.LINE if self._picker else theme.LINE2))
        if not available:
            self.set_tip(reason)
        self.update()

    @property
    def available(self):
        return self._available

    def mousePressEvent(self, event):
        if not self._available:
            self.cancel_tip()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if not self._available:
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _metrics(self):
        name_font = _font(self.font(), 11, self._weight())
        return name_font, _font(self.font(), 10, NORMAL)

    def _layout_sizes(self):
        if self._picker:
            return {"icon": 32, "gap": 4, "top": 6, "bottom": 6, "side": 4, "min": 76}
        return {"icon": 30, "gap": 2, "top": 4, "bottom": 5, "side": 4, "min": 0}

    def _text_height(self, font, text, width):
        if not text:
            return 0
        flags = int(Qt.AlignHCenter | Qt.TextWordWrap)
        return QFontMetrics(font).boundingRect(QRect(0, 0, max(1, width), 4000), flags, text).height()

    def _content_height(self, width):
        s = self._layout_sizes()
        name_font, sub_font = self._metrics()
        inner = width - 2 - 2 * s["side"]
        height = self._text_height(name_font, self._name, inner)
        if self._sub:
            height += 2 + self._text_height(sub_font, self._sub, inner)
        if not self.icon().isNull():
            height += s["icon"] + s["gap"]
        return height

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        s = self._layout_sizes()
        height = 2 + s["top"] + self._content_height(width) + s["bottom"]
        return max(height, s["min"])

    def sizeHint(self):
        return QSize(80, self.heightForWidth(80))

    def minimumSizeHint(self):
        return QSize(0, self.heightForWidth(max(self.width(), 80)))

    def _background(self):
        look = self._look
        if self.isDown() and self._available:
            return look.pressed
        return look.on_bg if self.isChecked() else look.bg

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self._available:
            p.setOpacity(self._look.dim)
        self._paint_box(p)
        s = self._layout_sizes()
        name_font, sub_font = self._metrics()
        w, h = self.width(), self.height()
        inner_w = w - 2 - 2 * s["side"]
        content = self._content_height(w)
        y = 1 + s["top"] if not self._picker else (h - content) / 2
        if not self.icon().isNull():
            box = QRect(round((w - s["icon"]) / 2), round(y), s["icon"], s["icon"])
            self.icon().paint(p, box, Qt.AlignCenter, QIcon.Normal, QIcon.Off)
            y += s["icon"] + s["gap"]
        flags = int(Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap)
        text_rect = QRect(1 + s["side"], round(y), inner_w, 4000)
        p.setFont(name_font)
        p.setPen(QColor(theme.INK))
        p.drawText(text_rect, flags, self._name)
        if self._sub:
            y += self._text_height(name_font, self._name, inner_w) + 2
            p.setFont(sub_font)
            p.setPen(QColor(theme.ACCENT))
            p.drawText(QRect(1 + s["side"], round(y), inner_w, 4000), flags, self._sub)


# ---------------------------------------------------------------- segmented button


class SegmentedButton(QWidget):
    """One box of segments with a 1 px line between them.

    mode "single": one segment stays chosen, `currentChanged` and `valueChanged` tell which.
    mode "press": a segment only fires `activated` and stays plain.
    role=True is the Book role look: orange fill and a 2 px orange line under the chosen segment.
    equal=True gives every segment the same width.
    """

    currentChanged = Signal(int)
    valueChanged = Signal(str)
    activated = Signal(int)
    # The design box is 26 px of content inside a 1 px border.
    HEIGHT = 28

    def __init__(self, items=(), *, mode="single", role=False, equal=False, current=0, pad=None, parent=None):
        super().__init__(parent)
        # The role box in the design has no side padding on its segments; the others have 10 px.
        self._pad = (0 if role else 10) if pad is None else pad
        self._items = list(items)
        self._mode = mode
        self._role = role
        self._equal = equal
        self._current = current if mode == "single" and self._items else -1
        self._pressed = -1
        self.setFixedHeight(self.HEIGHT)
        self.setFocusPolicy(Qt.TabFocus)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def items(self):
        return list(self._items)

    def set_items(self, items, current=0):
        self._items = list(items)
        self._current = current if self._mode == "single" and self._items else -1
        self.updateGeometry()
        self.update()

    def currentIndex(self):
        return self._current

    def currentText(self):
        return self._items[self._current] if 0 <= self._current < len(self._items) else ""

    def setCurrentIndex(self, index):
        if self._mode != "single" or not 0 <= index < len(self._items) or index == self._current:
            return
        self._current = index
        self.update()
        self.currentChanged.emit(index)
        self.valueChanged.emit(self._items[index])

    def setCurrentText(self, text):
        if text in self._items:
            self.setCurrentIndex(self._items.index(text))

    def _font_for(self, index):
        weight = SEMIBOLD if index == self._current else NORMAL
        return _font(self.font(), 12, weight)

    def _basis(self):
        last = len(self._items) - 1
        return [QFontMetrics(self._font_for(i)).horizontalAdvance(t) + 2 * self._pad + (1 if i < last else 0)
                for i, t in enumerate(self._items)]

    def segment_widths(self):
        n = len(self._items)
        if not n:
            return []
        room = max(0, self.width() - 2)
        if self._equal:
            base, extra = divmod(room, n)
            return [base + (1 if i < extra else 0) for i in range(n)]
        basis = self._basis()
        total = sum(basis)
        if total <= room:
            free = room - total
            base, extra = divmod(free, n)
            return [b + base + (1 if i < extra else 0) for i, b in enumerate(basis)]
        widths = [int(b * room / total) for b in basis]
        widths[-1] += room - sum(widths)
        return widths

    def sizeHint(self):
        if self._equal:
            widest = max(self._basis(), default=0)
            return QSize(widest * len(self._items) + 2, self.HEIGHT)
        return QSize(sum(self._basis()) + 2, self.HEIGHT)

    def minimumSizeHint(self):
        return QSize(30 * max(1, len(self._items)), self.HEIGHT)

    def _index_at(self, x):
        edge = 1
        for i, width in enumerate(self.segment_widths()):
            if edge <= x < edge + width:
                return i
            edge += width
        return -1

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._pressed = self._index_at(event.position().x())
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        index = self._index_at(event.position().x())
        pressed, self._pressed = self._pressed, -1
        self.update()
        if event.button() == Qt.LeftButton and self.isEnabled() and index >= 0 and index == pressed:
            self.setCurrentIndex(index)
            self.activated.emit(index)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if self._mode == "single" and event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.setCurrentIndex(self._current + (1 if event.key() == Qt.Key_Right else -1))
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        enabled = self.isEnabled()
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 3.5, 3.5)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor(theme.WORK))
        edge = 1
        widths = self.segment_widths()
        for i, width in enumerate(widths):
            seg = QRect(edge, 1, width, self.height() - 2)
            chosen = i == self._current
            if i == self._pressed and enabled:
                p.fillRect(seg, QColor(PRESSED_BG))
            elif chosen:
                p.fillRect(seg, QColor(theme.ORANGE_BG if self._role else theme.ACCENT_BG))
                if self._role:
                    p.fillRect(QRect(seg.left(), seg.bottom() - 1, seg.width(), 2), QColor(theme.ORANGE))
            if i < len(widths) - 1:
                p.fillRect(QRect(seg.right(), 1, 1, self.height() - 2), QColor(theme.LINE2))
            p.setFont(self._font_for(i))
            p.setPen(QColor(theme.INK if enabled else theme.DISABLED))
            inner = max(0, width - 2 * self._pad)
            text = fit_text(QFontMetrics(self._font_for(i)), self._items[i], inner)
            p.drawText(QRect(seg.left() + self._pad, seg.top(), inner, seg.height()), Qt.AlignCenter, text)
            edge += width
        p.setClipping(False)
        p.setPen(QPen(QColor(theme.LINE2), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, 4, 4)


# ---------------------------------------------------------------- fields


_FIELD_QSS = """
QLineEdit#KitField {
    height: 26px; padding: 0 8px; border: 1px solid %(line2)s; border-radius: 4px;
    background: %(work)s; color: %(ink)s;
    selection-background-color: %(accent_bg)s; selection-color: %(ink)s;
}
QLineEdit#KitField:focus { border-color: %(accent)s; }
QLineEdit#KitField:disabled { color: %(disabled)s; background: %(panel)s; }
"""

_PALETTE = {
    "ink": theme.INK, "text2": theme.TEXT2, "text3": theme.TEXT3, "accent": theme.ACCENT,
    "accent_bg": theme.ACCENT_BG, "panel": theme.PANEL, "work": theme.WORK, "line": theme.LINE,
    "line2": theme.LINE2, "disabled": theme.DISABLED, "orange": theme.ORANGE, "orange_bg": theme.ORANGE_BG,
    "tip_bg": theme.TIP_BG,
    "tip_border": theme.TIP_BORDER, "user_bg": USER_BUBBLE_BG, "panel_head": theme.PANEL_HEAD,
    "edge": theme.PANEL_EDGE,
}


def _qss(template):
    return template % _PALETTE


_NEEDED_QSS = """
QLineEdit#KitField, QLineEdit#KitField:focus { border-color: %(orange)s; background: %(orange_bg)s; }
"""
NEEDED_PULSE_MS = 1500
NEEDED_PULSES = 3


class TextField(QLineEdit):
    """`set_needed(True)` marks a blank field that must be filled in: an orange edge and tint. `pulse()` makes
    the edge glow a few times and then stay still, so the eye finds the field without a lasting blink."""

    def __init__(self, text="", placeholder="", parent=None):
        super().__init__(text, parent)
        self.setObjectName("KitField")
        self.setPlaceholderText(placeholder)
        self.setFixedHeight(26)
        self.setStyleSheet(_qss(_FIELD_QSS))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.needed = False
        self.glow = 0.0
        self._pulse = None

    def set_needed(self, on):
        on = bool(on)
        if on == self.needed:
            return
        self.needed = on
        self.setStyleSheet(_qss(_FIELD_QSS + (_NEEDED_QSS if on else "")))
        if not on:
            self._stop_pulse()

    def pulse(self):
        if not self.needed:
            return
        self._stop_pulse()
        anim = QVariantAnimation(self)
        anim.setDuration(NEEDED_PULSE_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.valueChanged.connect(self._set_glow)
        anim.finished.connect(self._stop_pulse)
        self._pulse = anim
        anim.start()

    def pulsing(self):
        return self._pulse is not None

    def _set_glow(self, t):
        self.glow = math.sin(NEEDED_PULSES * math.pi * float(t)) ** 2
        self.update()

    def _stop_pulse(self):
        anim, self._pulse = self._pulse, None
        if anim is not None:
            anim.stop()
            anim.deleteLater()
        self.glow = 0.0
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.needed or self.glow <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(theme.ORANGE)
        width = 1.0 + 2.0 * self.glow
        color.setAlphaF(0.35 + 0.65 * self.glow)
        p.setPen(QPen(color, width))
        p.setBrush(Qt.NoBrush)
        half = width / 2
        p.drawRoundedRect(QRectF(self.rect()).adjusted(half, half, -half, -half), 4, 4)


class _NumberEdit(QLineEdit):
    def __init__(self, owner):
        super().__init__()
        self._owner = owner
        self.setObjectName("KitNumberEdit")

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta and self.isEnabled() and (self.hasFocus() or not self._owner.wheel_needs_focus):
            self._owner.nudge(1 if delta > 0 else -1, event.modifiers())
            event.accept()
        else:
            event.ignore()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Down):
            self._owner.nudge(1 if event.key() == Qt.Key_Up else -1, event.modifiers())
            event.accept()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._owner.set_focus_look(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._owner.set_focus_look(False)


class _StepButton(QToolButton):
    """Half of the step arrows at the right end of a number box: a small filled triangle up or down."""

    def __init__(self, direction, parent):
        super().__init__(parent)
        self.direction = direction
        self.setObjectName("KitNumberStep")
        self.setAccessibleName("Increase" if direction > 0 else "Decrease")
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.ArrowCursor)
        # Holding the button keeps stepping, as in a spin box.
        self.setAutoRepeat(True)
        self.setAutoRepeatDelay(400)
        self.setAutoRepeatInterval(60)
        self.modifiers = Qt.NoModifier

    def mousePressEvent(self, event):
        # Shift or Ctrl held at the press sizes every step of the click and of its repeats.
        self.modifiers = event.modifiers()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self.modifiers = Qt.NoModifier

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.isEnabled() and (self.underMouse() or self.isDown()):
            # Kept 1 px clear of the box's rounded border: a fill on the border's smoothed pixels paints
            # over its corner, and the corner then looks cut.
            box = self.parentWidget().parentWidget()
            inside = QPainterPath()
            inside.addRoundedRect(QRectF(box.rect()).adjusted(2, 2, -2, -2), 2, 2)
            p.setClipPath(inside.translated(QPointF(self.mapFrom(box, QPoint(0, 0)))))
            p.fillRect(self.rect(), QColor(theme.ACCENT_BG))
            p.setClipping(False)
        color = theme.INK if self.isDown() else theme.TEXT2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color if self.isEnabled() else theme.DISABLED))
        cx, cy, d = self.width() / 2, self.height() / 2, self.direction
        p.drawPolygon(QPolygonF([QPointF(cx - 3.5, cy + 2 * d), QPointF(cx + 3.5, cy + 2 * d),
                                 QPointF(cx, cy - 2 * d)]))


_NUMBER_QSS = """
QFrame#KitNumberField {
    border: 1px solid %(line2)s; border-radius: 4px; background: %(work)s;
}
QFrame#KitNumberField[kitFocus="true"] { border-color: %(accent)s; }
QFrame#KitNumberField[kitEnabled="false"] { background: %(panel)s; }
QLineEdit#KitNumberEdit {
    height: 24px; padding: 0 8px; border: 0; border-radius: 0; background: transparent; color: %(ink)s;
    selection-background-color: %(accent_bg)s; selection-color: %(ink)s;
}
QLineEdit#KitNumberEdit:disabled { color: %(disabled)s; }
QLabel#KitNumberUnit { border: 0; background: transparent; color: %(text2)s; font-size: 11px; }
QLabel#KitNumberUnit:disabled { color: %(disabled)s; }
QWidget#KitNumberSteps { border: 0; border-left: 1px solid %(line2)s; background: transparent; }
"""


class NumberField(QFrame):
    """A number box: the step arrows at its right end, the mouse wheel and Up/Down change the value.

    Shift makes a step 10 times larger and Ctrl 10 times smaller. By default the wheel works only while
    the box has the keyboard focus, so scrolling a panel never changes a value by accident.
    """

    valueChanged = Signal(float)
    STEPS_WIDTH = 16

    def __init__(self, value=0.0, *, unit="", minimum=-1e12, maximum=1e12, step=1.0, decimals=2,
                 wheel_needs_focus=True, live=False, arrows=True, parent=None):
        super().__init__(parent)
        self.setObjectName("KitNumberField")
        self.setFixedHeight(26)
        self.setStyleSheet(_qss(_NUMBER_QSS))
        self.wheel_needs_focus = wheel_needs_focus
        self._min, self._max, self._step, self._decimals = minimum, maximum, step, decimals
        self._value = self._clamp(value)
        self.edit = _NumberEdit(self)
        self.edit.setFixedHeight(24)
        self.edit.setText(self._format(self._value))
        self.edit.editingFinished.connect(self._commit)
        if live:
            self.edit.textEdited.connect(self._typed)
        # A parent from the start: a shown label without one opens as a window for a moment.
        self._unit = QLabel(unit, self)
        self._unit.setObjectName("KitNumberUnit")
        self._unit.setVisible(bool(unit))
        self.steps = QWidget(self)
        self.steps.setObjectName("KitNumberSteps")
        self.steps.setAttribute(Qt.WA_StyledBackground, True)
        self.steps.setFixedWidth(self.STEPS_WIDTH)
        column = QVBoxLayout(self.steps)
        # Clear of the left rule, so a hovered half does not cover it.
        column.setContentsMargins(1, 0, 0, 0)
        column.setSpacing(0)
        self.step_up, self.step_down = _StepButton(1, self.steps), _StepButton(-1, self.steps)
        for button in (self.step_up, self.step_down):
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            button.clicked.connect(lambda _=False, b=button: self._step_clicked(b.direction, b.modifiers))
            column.addWidget(button)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self._unit)
        layout.addSpacing(6 if arrows else 8)
        layout.addWidget(self.steps)
        self.steps.setVisible(arrows)
        self.setFocusProxy(self.edit)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setProperty("kitFocus", False)

    def _clamp(self, value):
        return round(min(self._max, max(self._min, value)), self._decimals)

    def _format(self, value):
        return f"{value:.{self._decimals}f}"

    def value(self):
        return self._value

    def setValue(self, value):
        value = self._clamp(value)
        self.edit.setText(self._format(value))
        if value != self._value:
            self._value = value
            self.valueChanged.emit(value)

    def setRange(self, minimum, maximum):
        self._min, self._max = minimum, maximum
        self.setValue(self._value)

    def setStep(self, step):
        self._step = step

    def step(self):
        return self._step

    def setDecimals(self, decimals):
        self._decimals = decimals
        self.edit.setText(self._format(self._value))

    def setUnit(self, unit):
        self._unit.setText(unit)
        self._unit.setVisible(bool(unit))

    def unit(self):
        return self._unit.text()

    def setInputChars(self, chars):
        """Fix the text width to `chars` digits, as the page size boxes do."""
        digit = QFontMetrics(self.edit.font()).horizontalAdvance("0")
        unit = self._unit.sizeHint().width() if self._unit.text() else 0
        arrows = 6 + self.STEPS_WIDTH if not self.steps.isHidden() else 8
        self.setFixedWidth(chars * digit + 16 + unit + arrows + 2)

    def _step_clicked(self, direction, modifiers):
        # A number typed but not yet committed is the one the arrow steps from.
        self._commit()
        self.nudge(direction, modifiers)

    def nudge(self, direction, modifiers=Qt.NoModifier):
        step = self._step
        if modifiers & Qt.ShiftModifier:
            step *= 10
        elif modifiers & Qt.ControlModifier:
            step /= 10
        self.setValue(self._value + direction * step)

    def set_focus_look(self, on):
        self.setProperty("kitFocus", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.EnabledChange:
            self.setProperty("kitEnabled", self.isEnabled())
            self.style().unpolish(self)
            self.style().polish(self)

    def _commit(self):
        try:
            value = float(self.edit.text().replace(",", "").strip())
        except ValueError:
            self.edit.setText(self._format(self._value))
            return
        self.setValue(value)

    def _typed(self, text):
        """A live box takes each number as it is typed. The text is left alone: a number on its way to a valid
        one (a 1 before 120) must not be clamped or reformatted under the caret. Enter or leaving formats it."""
        try:
            value = float(text.replace(",", "").strip())
        except ValueError:
            return
        if not self._min <= value <= self._max:
            return
        value = round(value, self._decimals)
        if value != self._value:
            self._value = value
            self.valueChanged.emit(value)


_DROPDOWN_QSS = """
QComboBox#KitDropdown {
    height: 26px; padding: 0 22px 0 8px; border: 1px solid %(line2)s; border-radius: 4px;
    background: %(work)s; color: %(ink)s;
}
QComboBox#KitDropdown:focus { border-color: %(accent)s; }
QComboBox#KitDropdown:disabled { color: %(disabled)s; background: %(panel)s; }
QComboBox#KitDropdown::drop-down { border: 0; width: 18px; subcontrol-origin: padding; subcontrol-position: right; }
QComboBox#KitDropdown::down-arrow { image: none; width: 0; height: 0; }
QComboBox#KitDropdown QAbstractItemView {
    border: 1px solid %(line2)s; background: %(work)s; outline: 0;
    selection-background-color: %(accent_bg)s; selection-color: %(ink)s;
}
QComboBox#KitDropdown QAbstractItemView::item { min-height: 24px; padding: 0 8px; }
"""


class Dropdown(QComboBox):
    def __init__(self, items=(), parent=None):
        super().__init__(parent)
        self.setObjectName("KitDropdown")
        self.addItems(list(items))
        self.setFixedHeight(26)
        self.setStyleSheet(_qss(_DROPDOWN_QSS))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumContentsLength(1)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = theme.TEXT2 if self.isEnabled() else theme.DISABLED
        p.setPen(QPen(QColor(color), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx, cy = self.width() - 10, self.height() / 2
        p.drawPolyline([QPointF(cx - 3.5, cy - 1.75), QPointF(cx, cy + 1.75), QPointF(cx + 3.5, cy - 1.75)])


_UNIT_QSS = """
QFrame#KitUnitField { border: 1px solid %(line2)s; border-radius: 4px; background: %(work)s; }
QLineEdit#KitUnitEdit {
    height: 24px; padding: 0 8px; border: 0; background: transparent; color: %(ink)s;
    selection-background-color: %(accent_bg)s; selection-color: %(ink)s;
}
QToolButton#KitUnitArrow {
    border: 0; border-left: 1px solid %(line2)s; border-radius: 0; background: transparent;
    color: %(text2)s; font-size: 12px;
}
QToolButton#KitUnitArrow:hover { background: %(accent_bg)s; }
"""


class UnitField(QFrame):
    """A unit box: a text input and an arrow that asks the screen to show its unit list."""

    textCommitted = Signal(str)
    chooseRequested = Signal()

    def __init__(self, text="", placeholder="Type or choose", arrow_width=24, parent=None):
        super().__init__(parent)
        self.setObjectName("KitUnitField")
        self.setFixedHeight(26)
        self.setStyleSheet(_qss(_UNIT_QSS))
        self.edit = QLineEdit(text)
        self.edit.setObjectName("KitUnitEdit")
        self.edit.setPlaceholderText(placeholder)
        self.edit.setFixedHeight(24)
        self.edit.editingFinished.connect(lambda: self.textCommitted.emit(self.edit.text()))
        self.arrow = QToolButton()
        self.arrow.setObjectName("KitUnitArrow")
        self.arrow.setText("▾")
        self.arrow.setFixedSize(arrow_width, 24)
        self.arrow.setCursor(Qt.ArrowCursor)
        self.arrow.clicked.connect(self.chooseRequested)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.arrow)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def text(self):
        return self.edit.text()

    def setText(self, text):
        self.edit.setText(text)


class CheckBox(QCheckBox):
    """A 14 px check box with a 3 px corner. Checked is filled teal with a white tick."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.ArrowCursor)

    def _text_font(self):
        return _font(self.font(), 12, NORMAL)

    def sizeHint(self):
        text = self.text()
        width = 14 + (6 + QFontMetrics(self._text_font()).horizontalAdvance(text) if text else 0)
        return QSize(width, 18)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        enabled = self.isEnabled()
        box = QRectF(0.5, (self.height() - 14) / 2 + 0.5, 13, 13)
        if self.isChecked():
            fill = border = theme.ACCENT if enabled else theme.DISABLED
        else:
            fill = theme.WORK if enabled else theme.PANEL
            border = theme.ACCENT if enabled and self.underMouse() else (theme.LINE2 if enabled else theme.LINE)
        p.setPen(QPen(QColor(border), 1))
        p.setBrush(QColor(fill))
        p.drawRoundedRect(box, 3, 3)
        if self.isChecked():
            p.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            top = box.top() - 0.5
            p.drawPolyline([QPointF(3.2, top + 7.3), QPointF(5.9, top + 10), QPointF(11, top + 4)])
        if self.text():
            p.setFont(self._text_font())
            p.setPen(QColor(theme.INK if enabled else theme.DISABLED))
            p.drawText(QRectF(20, 0, self.width() - 20, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                       self.text())

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()


# ---------------------------------------------------------------- labels, rows, panels


_LABEL_QSS = """
QLabel#KitLbl[tone="text2"] { color: %(text2)s; font-size: 11px; background: transparent; border: 0; }
QLabel#KitLbl[tone="text3"] { color: %(text3)s; font-size: 11px; background: transparent; border: 0; }
QLabel#KitLbl[tone="orange"] { color: %(orange)s; font-size: 11px; background: transparent; border: 0; }
"""


PANEL_EDGE_PX = 14
SCROLL_BAR_PX = 8
_SCROLL_QSS = """
QScrollBar:vertical { width: %(bar)dpx; background: transparent; margin: 0; border: 0; }
QScrollBar::handle:vertical { background: %(line2)s; border-radius: %(radius)dpx; min-height: 24px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:vertical:pressed { background: %(text3)s; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; border: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""


def slim_scroll_bar(area):
    """A thin vertical scroll bar that fits inside the panel margin."""
    area.verticalScrollBar().setStyleSheet(
        _SCROLL_QSS % dict(_PALETTE, bar=SCROLL_BAR_PX, radius=SCROLL_BAR_PX // 2))


_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_BORDER_COLOR = 34
_DWMWCP_ROUND = 2


def accent_window_frame(window):
    """Give the Windows frame of `window` an accent edge and round corners. Call it once the window is shown.
    Windows 11 draws both; older Windows and other platforms keep their own frame."""
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return
    import ctypes
    from ctypes import wintypes
    color = QColor(theme.ACCENT)
    # COLORREF is 0x00BBGGRR.
    values = ((_DWMWA_BORDER_COLOR, color.red() | color.green() << 8 | color.blue() << 16),
              (_DWMWA_WINDOW_CORNER_PREFERENCE, _DWMWCP_ROUND))
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        return
    hwnd = wintypes.HWND(int(window.winId()))
    for attribute, value in values:
        data = wintypes.DWORD(value)
        dwm.DwmSetWindowAttribute(hwnd, wintypes.DWORD(attribute), ctypes.byref(data), ctypes.sizeof(data))


def scroll_gutter(area):
    """The right margin inside `area` that keeps its content PANEL_EDGE_PX from the panel edge: the scroll bar,
    while it shows, takes its width out of that margin instead of pushing the content against it."""
    return PANEL_EDGE_PX - SCROLL_BAR_PX if area.verticalScrollBar().maximum() > 0 else PANEL_EDGE_PX


def keep_panel_edge(area, layout, top=0, bottom=0):
    """Scroll `area` with a slim bar and give `layout` (the scrolled page) the panel edge margins."""
    slim_scroll_bar(area)

    def fit(*_):
        layout.setContentsMargins(PANEL_EDGE_PX, top, scroll_gutter(area), bottom)
    area.verticalScrollBar().rangeChanged.connect(fit)
    fit()


class Lbl(QLabel):
    """An 11 px label. tone is "text2" (default), "text3" or "orange"."""

    def __init__(self, text="", tone="text2", parent=None):
        super().__init__(text, parent)
        self.setObjectName("KitLbl")
        self.setProperty("tone", tone)
        self.setStyleSheet(_qss(_LABEL_QSS))


class SectionTitle(QLabel):
    """An upper case small title: 11 px, semibold, .04em spacing."""

    def __init__(self, text="", parent=None):
        super().__init__(text.upper(), parent)
        self.setObjectName("KitSectionTitle")
        self.setStyleSheet(
            f"QLabel#KitSectionTitle {{ color: {theme.TEXT2}; background: transparent; border: 0; }}"
        )
        self.setFont(theme.title_font(self.font()))

    def setText(self, text):
        super().setText(text.upper())


class PropertyRow(QWidget):
    """A name column and a field side by side, as in Properties."""

    def __init__(self, label, field, *, name_width=84, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.label = Lbl(label)
        self.label.setFixedWidth(name_width)
        # A name longer than the column takes a second line instead of being cut.
        self.label.setWordWrap(True)
        self.field = field
        layout.addWidget(self.label)
        layout.addWidget(field, 1)


class StackedField(QWidget):
    """A label above its field."""

    def __init__(self, label, field, *, gap=4, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(gap)
        self.label = Lbl(label)
        self.field = field
        layout.addWidget(self.label)
        layout.addWidget(field)


class VSeparator(QWidget):
    """The 1 x 20 px toolbar separator with 6 px on both sides."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(13, 20)

    def paintEvent(self, event):
        QPainter(self).fillRect(QRect(6, 0, 1, 20), QColor(theme.LINE))


class HSeparator(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setObjectName("KitHSeparator")
        self.setStyleSheet(f"QFrame#KitHSeparator {{ background: {theme.LINE}; border: 0; }}")


_HEADER_QSS = """
QFrame#KitPanelHeader { background: %(panel_head)s; border: 0; }
QFrame#KitPanelHeader[ruled="true"] { border-bottom: 1px solid %(line)s; }
"""


class PanelHeader(QFrame):
    """A 32 px panel header: a tinted bar with the title in ink, room for buttons, and an optional fold arrow.
    The tint and the ink set it apart from the section titles inside a panel, which share its type."""

    toggled = Signal(bool)

    def __init__(self, title, *, foldable=False, open=True, border=True, left=14, right=None, parent=None):
        super().__init__(parent)
        self.setObjectName("KitPanelHeader")
        self.setFixedHeight(32)
        self._border = border
        self.setStyleSheet(_qss(_HEADER_QSS))
        if right is None:
            right = 8 if foldable else 14
        layout = QHBoxLayout(self)
        layout.setContentsMargins(left, 0, right, 0)
        layout.setSpacing(4)
        self.title = SectionTitle(title)
        self.title.setStyleSheet(
            f"QLabel#KitSectionTitle {{ color: {theme.INK}; background: transparent; border: 0; }}")
        layout.addWidget(self.title, 1)
        self._layout = layout
        self.fold = None
        if foldable:
            self.fold = fold_button(open)
            self.fold.toggled.connect(self.toggled)
            self.fold.toggled.connect(self._set_ruled)
            layout.addWidget(self.fold)
        self._set_ruled(open)

    def _set_ruled(self, open):
        # A folded header has no body under it, so whatever comes next draws the line: a second rule would
        # double it.
        ruled = self._border and open
        if self.property("ruled") != ruled:
            self.setProperty("ruled", ruled)
            self.style().unpolish(self)
            self.style().polish(self)

    def add_action(self, widget):
        """Put a button before the fold arrow, at the right end."""
        self._layout.insertWidget(self._layout.count() - (1 if self.fold else 0), widget)

    def is_open(self):
        return self.fold.isChecked() if self.fold else True

    def set_open(self, open):
        if self.fold:
            self.fold.setChecked(open)


_PANEL_QSS = """
QFrame#KitFoldPanel { border: 0; border-bottom: 1px solid %(edge)s; }
"""


class FoldPanel(QFrame):
    """A side panel that folds: header on top, `body_layout` below."""

    toggled = Signal(bool)

    def __init__(self, title, *, open=True, parent=None):
        super().__init__(parent)
        self.setObjectName("KitFoldPanel")
        self.setStyleSheet(_qss(_PANEL_QSS))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = PanelHeader(title, foldable=True, open=open, left=14, right=8)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(14, 2, 14, 12)
        self.body_layout.setSpacing(8)
        outer.addWidget(self.header)
        outer.addWidget(self.body)
        self.body.setVisible(open)
        self.header.toggled.connect(self._on_toggled)

    def _on_toggled(self, open):
        self.body.setVisible(open)
        self.toggled.emit(open)

    def is_open(self):
        return self.header.is_open()

    def set_open(self, open):
        self.header.set_open(open)


# ---------------------------------------------------------------- chips and badges


class RoleChip(QLabel):
    """The small role tag in a column header: X, Y, Z, YErr or Label."""

    def __init__(self, role, parent=None):
        super().__init__(role, parent)
        self.setObjectName("KitRoleChip")
        self.set_role(role)

    def set_role(self, role):
        self.setText(role)
        border, bg = ROLE_COLORS.get(role, ROLE_COLORS["Label"])
        self.setStyleSheet(
            f"QLabel#KitRoleChip {{ font-size: 11px; padding: 0 5px; border-radius: 3px;"
            f" border: 1px solid {border}; background: {bg}; color: {theme.INK}; }}"
        )
        self.adjustSize()


class ColumnChip(QFrame):
    """The picker column chip: the column letter in bold, then its name and role."""

    def __init__(self, letter, text, role="Label", parent=None):
        super().__init__(parent)
        self.setObjectName("KitColumnChip")
        self.setFixedHeight(24)
        border, bg = ROLE_COLORS.get(role, ROLE_COLORS["Label"])
        self.setStyleSheet(
            f"QFrame#KitColumnChip {{ border: 1px solid {border}; background: {bg}; border-radius: 12px; }}"
            f" QFrame#KitColumnChip QLabel {{ border: 0; background: transparent; font-size: 11px;"
            f" color: {theme.INK}; }}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(6)
        letter_label = QLabel(letter)
        letter_label.setFont(_font(letter_label.font(), 11, BOLD))
        layout.addWidget(letter_label)
        layout.addWidget(QLabel(text))


class NumberBadge(QWidget):
    """A 16 px square badge with a number. Teal by default, orange when picked."""

    def __init__(self, number=1, picked=False, parent=None):
        super().__init__(parent)
        self._number = number
        self._picked = picked
        self.setFixedSize(16, 16)

    def set_number(self, number):
        self._number = number
        self.update()

    def set_picked(self, picked):
        self._picked = picked
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ORANGE if self._picked else theme.ACCENT))
        p.drawRoundedRect(QRectF(self.rect()), 2, 2)
        p.setFont(_font(self.font(), 10, BOLD))
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(self.rect()), Qt.AlignCenter, str(self._number))


# ---------------------------------------------------------------- assistant


class UserBubble(QLabel):
    """The user's chat bubble. It is at most 88 percent of the list width: call `fit_to(list_width)`."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setObjectName("KitUserBubble")
        self.setWordWrap(True)
        self.setStyleSheet(
            f"QLabel#KitUserBubble {{ padding: 5px 9px; border-radius: 8px; background: {USER_BUBBLE_BG};"
            f" color: {theme.INK}; }}"
        )
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        self._list_width = 0

    def fit_to(self, width):
        """Make the bubble as wide as its text, but not wider than 88 percent of `width`."""
        self._list_width = width
        natural = QFontMetrics(self.font()).horizontalAdvance(self.text()) + 2 * 9 + 2
        self.setFixedWidth(min(natural, int(width * 0.88)))


class ReplyText(QLabel):
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setObjectName("KitReplyText")
        self.setStyleSheet("QLabel#KitReplyText { background: transparent; border: 0; }")


class ApprovalCard(QFrame):
    approved = Signal()
    cancelled = Signal()

    def __init__(self, text, *, approve_text="Approve", cancel_text="Cancel", parent=None):
        super().__init__(parent)
        self.setObjectName("KitApprovalCard")
        self.setStyleSheet(
            f"QFrame#KitApprovalCard {{ border: 1px solid {theme.LINE2}; border-radius: 6px;"
            f" background: {theme.WORK}; }}"
            f" QFrame#KitApprovalCard QLabel {{ border: 0; background: transparent; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setFont(_font(self.label.font(), 12, SEMIBOLD))
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.approve = primary_button(approve_text)
        self.cancel = push_button(cancel_text, pad=12)
        self.approve.clicked.connect(self.approved)
        self.cancel.clicked.connect(self.cancelled)
        buttons.addWidget(self.approve)
        buttons.addWidget(self.cancel)
        buttons.addStretch(1)
        layout.addWidget(self.label)
        layout.addLayout(buttons)


class MessageInput(QPlainTextEdit):
    """The assistant message box. Enter sends, Shift+Enter adds a line."""

    submitted = Signal()
    LINE_HEIGHT = 16

    def __init__(self, placeholder="", rows=1, parent=None):
        super().__init__(parent)
        self.setObjectName("KitMessageInput")
        self.setPlaceholderText(placeholder)
        self.setStyleSheet(
            f"QPlainTextEdit#KitMessageInput {{ padding: 4px 6px; border: 1px solid {theme.LINE2};"
            f" border-radius: 4px; background: {theme.WORK}; color: {theme.INK}; }}"
        )
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.document().setDocumentMargin(0)
        self.set_rows(rows)

    def set_rows(self, rows):
        self.setFixedHeight(rows * self.LINE_HEIGHT + 8 + 2)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            self.submitted.emit()
            return
        super().keyPressEvent(event)


# ---------------------------------------------------------------- tips, popovers, status bar


class TipBalloon(QLabel):
    """The look of a hover tip: pale mint box, teal border, 11 px text, a soft shadow."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setObjectName("KitTipBalloon")
        self.setStyleSheet(
            f"QLabel#KitTipBalloon {{ background: {theme.TIP_BG}; color: {theme.TIP_TEXT};"
            f" border: 1px solid {theme.TIP_BORDER}; border-radius: 4px; padding: 5px 8px; font-size: 11px; }}"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(6)
        shadow.setOffset(0, 2)
        shadow.setColor(TIP_SHADOW_COLOR)
        self.setGraphicsEffect(shadow)


class PopoverCard(QFrame):
    """A white card with a 6 px corner and a shadow. Put its content in `body_layout`."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("KitPopoverCard")
        self.setStyleSheet(
            f"QFrame#KitPopoverCard {{ background: {theme.WORK}; border: 1px solid {theme.LINE2};"
            f" border-radius: 6px; }}"
            f" QFrame#KitPopoverCard QLabel {{ border: 0; background: transparent; }}"
        )
        self.body_layout = QVBoxLayout(self)
        self.body_layout.setContentsMargins(10, 10, 10, 10)
        self.body_layout.setSpacing(8)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 6)
        shadow.setColor(SHADOW_COLOR)
        self.setGraphicsEffect(shadow)


class Popover(QWidget):
    """A pop-up window around a PopoverCard. It closes when the user clicks outside it."""

    SHADOW_ROOM = 18

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        outer = QVBoxLayout(self)
        room = self.SHADOW_ROOM
        outer.setContentsMargins(room, room - 6, room, room + 6)
        self.card = PopoverCard()
        outer.addWidget(self.card)
        self.body_layout = self.card.body_layout

    def popup_below(self, anchor, width=None):
        if width:
            self.card.setFixedWidth(width)
        self.adjustSize()
        origin = anchor.mapToGlobal(QPoint(0, anchor.height()))
        self.move(origin.x() - self.SHADOW_ROOM, origin.y() - (self.SHADOW_ROOM - 6) + 4)
        self.show()


_ZOOM_LOOK = Look(bg="transparent", on_bg=HOVER_BG, radius=3, px=11, pad=6, weight=SEMIBOLD)
_ZOOM_STEP_LOOK = Look(bg="transparent", radius=3, px=14, pad=0)


class ZoomCluster(QWidget):
    """Status bar zoom group: Fit, minus, the level, plus."""

    fitClicked = Signal()
    zoomOutClicked = Signal()
    zoomInClicked = Signal()
    levelClicked = Signal()

    def __init__(self, label="100%", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.fit = KitButton("Fit", look=_ZOOM_LOOK, height=18)
        self.fit.setCheckable(True)
        self.minus = KitButton("−", look=_ZOOM_STEP_LOOK, height=18, width=18)
        self.level = KitButton(label, look=_replace(_ZOOM_LOOK, pad=4), height=18, min_width=40)
        self.plus = KitButton("+", look=_ZOOM_STEP_LOOK, height=18, width=18)
        self.fit.clicked.connect(self.fitClicked)
        self.minus.clicked.connect(self.zoomOutClicked)
        self.level.clicked.connect(self.levelClicked)
        self.plus.clicked.connect(self.zoomInClicked)
        for button in (self.fit, self.minus, self.level, self.plus):
            layout.addWidget(button)

    def set_label(self, text):
        self.level.setText(text)
        self.level.updateGeometry()

    def set_fit(self, on):
        self.fit.setChecked(on)

    def set_limits(self, can_out, can_in):
        self.minus.setEnabled(can_out)
        self.plus.setEnabled(can_in)


class StatusPill(QLabel):
    """A status message in the status bar: teal border, pale fill."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setObjectName("KitStatusPill")
        self.setStyleSheet(
            f"QLabel#KitStatusPill {{ padding: 1px 8px; border-radius: 4px; background: {theme.ACCENT_BG};"
            f" border: 1px solid {theme.ACCENT}; color: {theme.INK}; font-size: 11px; }}"
        )
