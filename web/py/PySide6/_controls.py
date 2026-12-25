import math
import re

from . import _qss
from ._base import Qt
from ._core import QEvent, QObject, QTimer, Signal
from ._geom import QPoint, QPointF, QRect, QRectF, QSize
from ._gui import QIcon, QKeySequence, QPalette, QShortcut
from ._paint import (
    QBrush, QColor, QFontMetrics, QPainter, QPen, QPixmap, _AL_LEFT, _AL_TOP, _AL_VCENTER, _TXT_DONT_CLIP,
    _TXT_SINGLE_LINE, _TXT_WORD_WRAP, _layout_lines,
)
from ._widget import GUI, QSizePolicy, QWidget

__all__ = ["QFrame", "QAbstractButton", "QButtonGroup", "QPushButton", "QToolButton", "QCheckBox",
           "QRadioButton", "QLabel"]

_NO_FRAME, _BOX, _PANEL, _WIN_PANEL, _HLINE, _VLINE, _STYLED = range(7)
_PLAIN, _RAISED, _SUNKEN = 0x10, 0x20, 0x30
_SHAPE_NAMES = ("NoFrame", "Box", "Panel", "WinPanel", "HLine", "VLine", "StyledPanel")
_SHADOW_NAMES = {_PLAIN: "Plain", _RAISED: "Raised", _SUNKEN: "Sunken"}


def _has_box(style):
    """True when the rule declares a margin, padding or border width/style: then the box model sizes the frame."""
    for name in style.names():
        if name.startswith(("margin", "padding")):
            return True
        if name.startswith("border") and "radius" not in name and not name.endswith("color"):
            return True
    return False


def _darker(color, percent):
    f = 100.0 / percent
    return QColor(int(color.red() * f), int(color.green() * f), int(color.blue() * f), color.alpha())


class QFrame(QWidget):
    _auto_styled = True

    def __init__(self, parent=None, flags=None, *args, **kwargs):
        self._q_shape = _NO_FRAME
        self._q_shadow = _PLAIN
        self._q_line = 1
        self._q_mid = 0
        self._q_own_policy = False
        super().__init__(parent, flags)
        self._policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred, QSizePolicy.Frame)

    # Frame style

    def frameShape(self):
        return getattr(QFrame, _SHAPE_NAMES[self._q_shape])

    def setFrameShape(self, shape):
        self.setFrameStyle((int(shape) & 0x0F) | self._q_shadow)

    def frameShadow(self):
        return getattr(QFrame, _SHADOW_NAMES[self._q_shadow])

    def setFrameShadow(self, shadow):
        self.setFrameStyle(self._q_shape | (int(shadow) & 0xF0))

    def frameStyle(self):
        return self._q_shape | self._q_shadow

    def setFrameStyle(self, style):
        style = int(style)
        shape, shadow = style & 0x0F, style & 0xF0
        if shape > _STYLED:
            shape = _NO_FRAME
        if shadow not in _SHADOW_NAMES:
            shadow = _PLAIN
        # The frame rect keeps its place while the frame width changes, as in Qt.
        keep = self._q_frame_off()
        self._q_shape, self._q_shadow = shape, shadow
        if not self._q_own_policy:
            if shape == _HLINE:
                self._policy = QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed, QSizePolicy.Line)
            elif shape == _VLINE:
                self._policy = QSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum, QSizePolicy.Line)
            else:
                self._policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred, QSizePolicy.Frame)
        self._q_set_frame_off(keep)
        self._margins_changed()

    def setSizePolicy(self, *args):
        self._q_own_policy = True
        super().setSizePolicy(*args)

    def lineWidth(self):
        return self._q_line

    def setLineWidth(self, width):
        width = int(width)
        if width != self._q_line:
            keep = self._q_frame_off()
            self._q_line = width
            self._q_set_frame_off(keep)
            self._margins_changed()

    def midLineWidth(self):
        return self._q_mid

    def setMidLineWidth(self, width):
        width = int(width)
        if width != self._q_mid:
            keep = self._q_frame_off()
            self._q_mid = width
            self._q_set_frame_off(keep)
            self._margins_changed()

    # Frame width and margins

    def _q_native_width(self):
        shape = self._q_shape
        if shape == _NO_FRAME:
            return 0
        if shape == _STYLED:
            return 1
        if shape == _WIN_PANEL:
            return 2
        plain = self._q_shadow == _PLAIN
        if shape == _PANEL:
            return self._q_line
        # Box, HLine and VLine
        return self._q_line if plain else 2 * self._q_line + self._q_mid

    # Qt keeps the frame widths. It reads the style sheet for them when the widget is polished, gets a new style or
    # a new parent, and not when a property or a state changes what the sheet says. Until the first polish this
    # class reads the sheet each time, which gives the widths the polish will find.
    _q_sides = None

    def _q_frame_event(self):
        if self._q_polished:
            sides = self._q_sheet_sides()
            if sides != self._q_sides:
                known = self._q_sides is not None
                self._q_sides = sides
                if known:
                    self._margins_changed()

    def _q_frame_sides(self):
        """The frame width of each side as (left, top, right, bottom)."""
        return self._q_sides or self._q_sheet_sides()

    def _q_sheet_sides(self):
        style = self._base_style()
        key = ("frame", self._q_shape, self._q_shadow, self._q_line, self._q_mid)
        memo = style._memo
        hit = memo.get(key)
        if hit is None:
            if _has_box(style):
                t, r, b, l = style.insets()
                hit = (int(round(l)), int(round(t)), int(round(r)), int(round(b)))
            else:
                w = self._q_native_width()
                hit = (w, w, w, w)
            memo[key] = hit
        return hit

    def _q_frame_width(self):
        return max(self._q_frame_sides())

    def frameWidth(self):
        # Qt keeps this number. It reads the style sheet for it when the widget is polished or its style changes,
        # not while the widget is built.
        return self._q_frame_width() if self._q_polished or self._q_frame_fresh else self._q_native_width()

    def _frame_margins(self):
        return self._q_frame_sides()

    def _q_frame_off(self):
        """Where the frame rect lies inside the widget rect: contents margins minus the frame width."""
        return self._margins

    def _q_set_frame_off(self, off):
        self._margins = off
        if self._q_sides is not None:
            self._q_sides = self._q_sheet_sides()

    def setContentsMargins(self, *args):
        if len(args) == 1:
            m = args[0]
            args = (m.left(), m.top(), m.right(), m.bottom())
        f = self._q_frame_sides()
        super().setContentsMargins(*(int(v) - f[i] for i, v in enumerate(args)))

    def frameRect(self):
        l, t, r, b = self._margins
        return QRect(l, t, max(0, self._w - l - r), max(0, self._h - t - b))

    def setFrameRect(self, rect):
        if not rect.isValid():
            rect = self.rect()
        self._margins = (rect.left(), rect.top(), self._w - 1 - rect.right(), self._h - 1 - rect.bottom())
        self._margins_changed()

    def sizeHint(self):
        from ._geom import QSize
        if self._q_shape == _HLINE:
            return QSize(-1, 3)
        if self._q_shape == _VLINE:
            return QSize(3, -1)
        return super().sizeHint()

    # Painting

    def paintEvent(self, event):
        painter = QPainter(self)
        self._q_draw_frame(painter)
        painter.end()

    def _q_draw_frame(self, painter):
        shape = self._q_shape
        if shape == _NO_FRAME or _has_box(self._base_style()):
            return
        rect = self.frameRect()
        if rect.width() <= 0 or rect.height() <= 0:
            return
        pal = self.palette()
        shadow = self._q_shadow
        lw, mlw = self._q_line, self._q_mid
        light, dark = pal.color(QPalette.Light), pal.color(QPalette.Dark)
        if shape == _STYLED:
            _draw_ring(painter, rect, _darker(pal.color(QPalette.Window), 140), None, 1)
        elif shape in (_HLINE, _VLINE):
            self._q_draw_line(painter, rect, shape == _HLINE, pal)
        elif shape == _WIN_PANEL:
            sunken = shadow == _SUNKEN
            tl, br = (pal.color(QPalette.Shadow), light) if sunken else (light, pal.color(QPalette.Shadow))
            _draw_ring(painter, rect, tl, br, 1)
            _draw_ring(painter, rect.adjusted(1, 1, -1, -1),
                       dark if sunken else pal.color(QPalette.Midlight), light if sunken else dark, 1)
        elif shadow == _PLAIN:
            color = pal.color(QPalette.WindowText) if shape == _BOX else pal.color(QPalette.Mid)
            _draw_ring(painter, rect, color, None, lw)
        else:
            sunken = shadow == _SUNKEN
            tl, br = (dark, light) if sunken else (light, dark)
            if shape == _PANEL:
                _draw_ring(painter, rect, tl, br, lw)
            else:
                _draw_ring(painter, rect, tl, br, lw)
                inner = rect.adjusted(lw, lw, -lw, -lw)
                if mlw:
                    _draw_ring(painter, inner, pal.color(QPalette.Mid), None, mlw)
                    inner = inner.adjusted(mlw, mlw, -mlw, -mlw)
                _draw_ring(painter, inner, br, tl, lw)

    def _q_draw_line(self, painter, rect, horizontal, pal):
        lw, mlw = self._q_line, self._q_mid
        if self._q_shadow == _PLAIN:
            color = pal.color(QPalette.WindowText)
            if horizontal:
                painter.fillRect(QRect(rect.x(), rect.y() + rect.height() // 2 - lw // 2, rect.width(), lw), color)
            else:
                painter.fillRect(QRect(rect.x() + rect.width() // 2 - lw // 2, rect.y(), lw, rect.height()), color)
            return
        sunken = self._q_shadow == _SUNKEN
        light, dark = pal.color(QPalette.Light), pal.color(QPalette.Dark)
        first, second = (dark, light) if sunken else (light, dark)
        total = 2 * lw + mlw
        if horizontal:
            y = rect.y() + (rect.height() - total) // 2
            painter.fillRect(QRect(rect.x(), y, rect.width(), lw), first)
            if mlw:
                painter.fillRect(QRect(rect.x(), y + lw, rect.width(), mlw), pal.color(QPalette.Mid))
            painter.fillRect(QRect(rect.x(), y + lw + mlw, rect.width(), lw), second)
        else:
            x = rect.x() + (rect.width() - total) // 2
            painter.fillRect(QRect(x, rect.y(), lw, rect.height()), first)
            if mlw:
                painter.fillRect(QRect(x + lw, rect.y(), mlw, rect.height()), pal.color(QPalette.Mid))
            painter.fillRect(QRect(x + lw + mlw, rect.y(), lw, rect.height()), second)


def _draw_ring(painter, rect, top_left, bottom_right, width):
    """A frame of `width` pixels: top and left in `top_left`, bottom and right in `bottom_right` (or the same)."""
    bottom_right = bottom_right if bottom_right is not None else top_left
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    width = min(width, w // 2 + 1, h // 2 + 1)
    if width <= 0:
        return
    painter.fillRect(QRect(x, y, w, width), top_left)
    painter.fillRect(QRect(x, y, width, h), top_left)
    painter.fillRect(QRect(x, y + h - width, w, width), bottom_right)
    painter.fillRect(QRect(x + w - width, y, width, h), bottom_right)


# ------------------------------------------------------------------------------------------------- buttons

def _mnemonic(text):
    """(shown text, index of the underlined character or -1, its key) for a text with `&` marks."""
    if "&" not in text:
        return text, -1, ""
    out = []
    index, key, i, n = -1, "", 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "&":
            if i + 1 < n:
                nxt = text[i + 1]
                if nxt == "&":
                    out.append("&")
                    i += 2
                    continue
                if index < 0 and not nxt.isspace():
                    index, key = len(out), nxt
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), index, key


def _url_path(value):
    if not value:
        return ""
    value = value.strip()
    if value.lower() == "none" or not value.lower().startswith("url("):
        return ""
    return value[4:value.rfind(")")].strip().strip("\"'")


class QButtonGroup(QObject):
    buttonClicked = Signal(object)
    buttonPressed = Signal(object)
    buttonReleased = Signal(object)
    buttonToggled = Signal(object, bool)
    idClicked = Signal(int)
    idPressed = Signal(int)
    idReleased = Signal(int)
    idToggled = Signal(int, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_buttons = []
        self._q_ids = {}
        self._q_exclusive = True
        self._q_checked = None

    def addButton(self, button, id=-1):
        if button._q_group is not None and button._q_group is not self:
            button._q_group.removeButton(button)
        if button in self._q_buttons:
            return
        button._q_group = self
        self._q_buttons.append(button)
        if id == -1:
            used = [i for i in self._q_ids.values() if i < -1]
            id = min(used) - 1 if used else -2
        self._q_ids[button] = int(id)
        if button.isChecked():
            button._q_notify_checked()

    def removeButton(self, button):
        if button not in self._q_buttons:
            return
        if self._q_checked is button:
            self._q_checked = None
        self._q_buttons.remove(button)
        self._q_ids.pop(button, None)
        button._q_group = None

    def buttons(self):
        return list(self._q_buttons)

    def button(self, id):
        for button, value in self._q_ids.items():
            if value == id:
                return button
        return None

    def id(self, button):
        return self._q_ids.get(button, -1)

    def setId(self, button, id):
        if button in self._q_ids:
            self._q_ids[button] = int(id)

    def checkedButton(self):
        return self._q_checked

    def checkedId(self):
        return self.id(self._q_checked) if self._q_checked is not None else -1

    def exclusive(self):
        return self._q_exclusive

    def setExclusive(self, on):
        self._q_exclusive = bool(on)

    def _q_detect_checked(self):
        self._q_checked = None
        for button in self._q_buttons:
            if button._q_is_checked:
                self._q_checked = button
                break


class QAbstractButton(QWidget):
    _auto_styled = True
    _q_box_in_paint = True

    pressed = Signal()
    released = Signal()
    clicked = Signal(bool)
    toggled = Signal(bool)

    def __init__(self, parent=None, *args, **kwargs):
        self._q_text = ""
        self._q_icon = QIcon()
        self._q_icon_size = QSize()
        self._q_checkable = False
        self._q_is_checked = False
        self._q_down = False
        self._q_exclusive_auto = False
        self._q_repeat = False
        self._q_repeat_delay = 300
        self._q_repeat_interval = 100
        self._q_group = None
        self._q_shortcut = QKeySequence()
        self._q_shortcut_obj = None
        self._q_mn_obj = None
        self._q_block_refresh = False
        self._q_last_base = None
        self._q_kb_focus = False
        self._q_hints = None
        self._q_timer = None
        self._q_animate = None
        super().__init__(parent)

    # State styling

    def _states(self):
        states = super()._states()
        if "disabled" in states:
            states.discard("hover")
        if self._q_down:
            states.add("pressed")
        if self._q_checkable:
            states.update(("checked", "on") if self._q_is_checked else ("unchecked", "off"))
        return states

    def _base_style(self):
        states = set()
        if not self.isEnabled():
            states.add("disabled")
        if self._q_checkable:
            states.add("checked" if self._q_is_checked else "unchecked")
        return _qss.resolve(self, "", frozenset(states))

    def _q_state_changed(self):
        base = self._base_style()
        if base is not self._q_last_base:
            self._q_last_base = base
            self._q_font_cache_clear()
            self.updateGeometry()
        self.update()

    def _q_font_cache_clear(self):
        self._font_cache = None

    def event(self, event):
        kind = int(event.type())
        if kind in (int(QEvent.Enter), int(QEvent.Leave), int(QEvent.EnabledChange)):
            self._q_state_changed()
        return super().event(event)

    def changeEvent(self, event):
        self._q_state_changed()

    def _text_color(self, style=None):
        style = style or self._style()
        color = style.color("color")
        if color is not None:
            return color
        role = QPalette.ButtonText
        if not self.isEnabled():
            return self.palette().color(QPalette.Disabled, role)
        return self.palette().color(role)

    # Text, icon

    def text(self):
        return self._q_text

    def setText(self, text):
        text = str(text)
        if text == self._q_text:
            return
        self._q_text = text
        self._q_update_mnemonic()
        self._q_hints = None
        self.updateGeometry()
        self.update()

    def icon(self):
        return QIcon(self._q_icon)

    def setIcon(self, icon):
        self._q_icon = QIcon(icon)
        self._q_hints = None
        self.updateGeometry()
        self.update()

    def _q_default_icon_size(self):
        return 16

    def iconSize(self):
        if self._q_icon_size.isValid():
            return QSize(self._q_icon_size)
        e = self._q_default_icon_size()
        return QSize(e, e)

    def setIconSize(self, size):
        size = QSize(size)
        if size != self._q_icon_size:
            self._q_icon_size = size
            self._q_hints = None
            self.updateGeometry()
            self.update()

    def _q_update_mnemonic(self):
        _, _, key = _mnemonic(self._q_text)
        if not key:
            if self._q_mn_obj is not None:
                self._q_mn_obj.setEnabled(False)
            return
        if self._q_mn_obj is None:
            self._q_mn_obj = QShortcut(QKeySequence("Alt+" + key.upper()), self)
            self._q_mn_obj.activated.connect(self._q_shortcut_hit)
        else:
            self._q_mn_obj.setKey(QKeySequence("Alt+" + key.upper()))
            self._q_mn_obj.setEnabled(True)

    def _q_shortcut_hit(self):
        if self.isEnabled() and self.isVisible():
            self.animateClick()

    def setShortcut(self, key):
        self._q_shortcut = QKeySequence(key)
        if self._q_shortcut_obj is None:
            self._q_shortcut_obj = QShortcut(self._q_shortcut, self)
            self._q_shortcut_obj.activated.connect(self._q_shortcut_hit)
        else:
            self._q_shortcut_obj.setKey(self._q_shortcut)

    def shortcut(self):
        return QKeySequence(self._q_shortcut)

    # Check state

    def isCheckable(self):
        return self._q_checkable

    def setCheckable(self, on):
        on = bool(on)
        if on == self._q_checkable:
            return
        self._q_checkable = on
        self._q_is_checked = False
        self._q_state_changed()

    def isChecked(self):
        return self._q_is_checked

    def setChecked(self, checked):
        checked = bool(checked)
        if not self._q_checkable or self._q_is_checked == checked:
            return
        if not checked and self._q_query_checked() is self:
            if self._q_group is not None:
                if self._q_group._q_exclusive:
                    return
                self._q_group._q_detect_checked()
            elif self._q_exclusive_auto:
                return
        self._q_is_checked = checked
        if not self._q_block_refresh:
            self.checkStateSet()
        self._q_state_changed()
        if checked:
            self._q_notify_checked()
        self.toggled.emit(checked)
        group = self._q_group
        if group is not None:
            group.buttonToggled.emit(self, checked)
            group.idToggled.emit(group.id(self), checked)

    def toggle(self):
        self.setChecked(not self._q_is_checked)

    def _q_siblings(self):
        parent = self._parent
        if parent is None:
            return [self]
        return [c for c in parent._children if isinstance(c, QAbstractButton) and c._q_exclusive_auto
                and c._q_group is None]

    def _q_query_checked(self):
        if self._q_group is not None:
            return self._q_group._q_checked
        if not self._q_exclusive_auto:
            return None
        found = None
        for button in self._q_siblings():
            if button._q_is_checked:
                found = button
        return found

    def _q_notify_checked(self):
        group = self._q_group
        if group is not None:
            previous = group._q_checked
            group._q_checked = self
            if group._q_exclusive and previous is not None and previous is not self:
                previous.nextCheckState()
        elif self._q_exclusive_auto:
            for button in self._q_siblings():
                if button is not self and button._q_is_checked:
                    button.setChecked(False)

    def autoExclusive(self):
        return self._q_exclusive_auto

    def setAutoExclusive(self, on):
        self._q_exclusive_auto = bool(on)

    def group(self):
        return self._q_group

    def checkStateSet(self):
        pass

    def nextCheckState(self):
        if self._q_checkable:
            self.setChecked(not self._q_is_checked)

    # Pressing

    def isDown(self):
        return self._q_down

    def setDown(self, down):
        down = bool(down)
        if down == self._q_down:
            return
        self._q_down = down
        self._q_state_changed()
        if self._q_repeat and down:
            self._q_start_timer(self._q_repeat_delay)
        elif self._q_timer is not None:
            self._q_timer.stop()

    def _q_start_timer(self, ms):
        if self._q_timer is None:
            self._q_timer = QTimer(self)
            self._q_timer.setSingleShot(True)
            self._q_timer.timeout.connect(self._q_repeat_fired)
        self._q_timer.start(ms)

    def _q_repeat_fired(self):
        self._q_timer.start(self._q_repeat_interval)
        if self._q_down:
            self._q_emit_released()
            self._q_emit_clicked()
            self._q_emit_pressed()

    def autoRepeat(self):
        return self._q_repeat

    def setAutoRepeat(self, on):
        self._q_repeat = bool(on)
        if not on and self._q_timer is not None:
            self._q_timer.stop()

    def autoRepeatDelay(self):
        return self._q_repeat_delay

    def setAutoRepeatDelay(self, ms):
        self._q_repeat_delay = int(ms)

    def autoRepeatInterval(self):
        return self._q_repeat_interval

    def setAutoRepeatInterval(self, ms):
        self._q_repeat_interval = int(ms)

    def _q_emit_pressed(self):
        self.pressed.emit()
        group = self._q_group
        if group is not None:
            group.buttonPressed.emit(self)
            group.idPressed.emit(group.id(self))

    def _q_emit_released(self):
        self.released.emit()
        group = self._q_group
        if group is not None:
            group.buttonReleased.emit(self)
            group.idReleased.emit(group.id(self))

    def _q_emit_clicked(self):
        self.clicked.emit(self._q_is_checked)
        group = self._q_group
        if group is not None:
            group.buttonClicked.emit(self)
            group.idClicked.emit(group.id(self))

    def _q_click(self):
        self._q_down = False
        self._q_block_refresh = True
        change = True
        if self._q_is_checked and self._q_query_checked() is self and self._q_exclusive_or_group():
            change = False
        if change:
            self.nextCheckState()
        self._q_block_refresh = False
        self._q_state_changed()
        self._q_emit_released()
        self._q_emit_clicked()

    def _q_exclusive_or_group(self):
        if self._q_group is not None:
            return self._q_group._q_exclusive
        return self._q_exclusive_auto

    def click(self):
        if not self.isEnabled():
            return
        self._q_down = True
        self._q_emit_pressed()
        self._q_click()

    def animateClick(self, *args):
        if not self.isEnabled() or (self._q_animate is not None and self._q_animate.isActive()):
            return
        if self._q_checkable and int(self.focusPolicy()) & int(Qt.ClickFocus):
            self.setFocus()
        self.setDown(True)
        self._q_emit_pressed()
        if self._q_animate is None:
            self._q_animate = QTimer(self)
            self._q_animate.setSingleShot(True)
            self._q_animate.timeout.connect(self._q_animate_done)
        self._q_animate.start(100)

    def _q_animate_done(self):
        self._q_click()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    # Events

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        self._q_kb_focus = False
        if self.hitButton(event.position().toPoint()):
            self.setDown(True)
            self._q_emit_pressed()
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        if not self._q_down:
            event.ignore()
            return
        if self.hitButton(event.position().toPoint()):
            if self._q_timer is not None:
                self._q_timer.stop()
            self._q_click()
        else:
            self.setDown(False)
        event.accept()

    def mouseMoveEvent(self, event):
        if not (int(event.buttons()) & int(Qt.LeftButton)) or not self._q_down and not self._q_pressing():
            event.ignore()
            return
        inside = self.hitButton(event.position().toPoint())
        if inside != self._q_down:
            self.setDown(inside)
            if inside:
                self._q_emit_pressed()
            else:
                self._q_emit_released()
        elif not inside:
            event.ignore()

    def _q_pressing(self):
        return True

    def keyPressEvent(self, event):
        key = event.key()
        if key in (int(Qt.Key_Select), int(Qt.Key_Space)):
            if event.isAutoRepeat():
                event.accept()
                return
            self.setDown(True)
            self._q_emit_pressed()
            event.accept()
        elif key == int(Qt.Key_Escape) and self._q_down:
            self.setDown(False)
            event.accept()
        elif key in (int(Qt.Key_Left), int(Qt.Key_Right), int(Qt.Key_Up), int(Qt.Key_Down)) \
                and self._q_move_in_group(key):
            event.accept()
        else:
            event.ignore()

    def _q_move_in_group(self, key):
        group = self._q_group
        if group is not None:
            peers = [b for b in group._q_buttons if b.isEnabled() and b.isVisible()]
        elif self._q_exclusive_auto:
            peers = [b for b in self._q_siblings() if b.isEnabled() and b.isVisible()]
        else:
            return False
        if len(peers) < 2 or self not in peers:
            return False
        peers.sort(key=lambda b: (b.mapToGlobal(QPoint(0, 0)).y(), b.mapToGlobal(QPoint(0, 0)).x()))
        step = 1 if key in (int(Qt.Key_Right), int(Qt.Key_Down)) else -1
        target = peers[(peers.index(self) + step) % len(peers)]
        target.setFocus(Qt.TabFocusReason)
        target.click()
        return True

    def keyReleaseEvent(self, event):
        key = event.key()
        if key in (int(Qt.Key_Select), int(Qt.Key_Space)):
            if event.isAutoRepeat() or not self._q_down:
                event.accept()
                return
            self._q_click()
            event.accept()
        else:
            event.ignore()

    def focusInEvent(self, event):
        reason = event.reason()
        self._q_kb_focus = reason in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason)

    def focusOutEvent(self, event):
        self._q_kb_focus = False
        if self._q_down and event.reason() != Qt.PopupFocusReason:
            self._q_down = False
            self._q_state_changed()
            self._q_emit_released()

    # Sizes and painting shared by the button kinds

    def _q_stamp(self):
        if self._font_cache is None:
            self.font()
        return self._base_style(), self._font_cache

    def _q_cached(self, name, make):
        style, font = self._q_stamp()
        held = self._q_hints
        if held is None or held[0] is not style or held[1] is not font:
            held = self._q_hints = (style, font, {})
        table = held[2]
        value = table.get(name)
        if value is None:
            value = table[name] = make(style)
        return QSize(value)

    def _q_paint_font(self, style):
        font = self.font()
        if style.changes_font():
            font = style.font(font)
        return font

    # Which of the layouts of Qt places the icon and the text: "push", "tool", or "mark" for a check box and a
    # radio button.
    _q_content_rule = "push"

    def _q_draw_content(self, painter, rect, style, layout="beside", icon_rect_only=False):
        """Icon and text of the button inside `rect`, each at the place Qt gives it."""
        font = self._q_paint_font(style)
        painter.setFont(font)
        fm = QFontMetrics(font)
        shown, index, _ = _mnemonic(self._q_text)
        show_text = layout != "icon" and shown != ""
        arrow = getattr(self, "_q_arrow_draw", None)
        has_icon = (not self._q_icon.isNull() or arrow is not None) and layout != "text"
        isz = self.iconSize()
        icon_w = icon_h = 0
        if has_icon:
            if arrow is not None:
                icon_w, icon_h = isz.width(), isz.height()
            else:
                act = self._q_icon.actualSize(isz)
                icon_w, icon_h = act.width(), act.height()
        tw, th = (fm.horizontalAdvance(shown), fm.height()) if show_text else (0, 0)
        x0, y0, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        # A text that is half a pixel off goes down and to the left: Qt rounds the base line and cuts the x.
        text_x = x0 + (w - tw) // 2
        text_y = y0 + (h - th + 1) // 2
        # An icon that is half a pixel off follows the halves of the two sizes.
        icon_x = x0 + w // 2 - icon_w // 2
        icon_y = y0 + h // 2 - icon_h // 2
        rule = self._q_content_rule
        if rule == "tool":
            if layout == "under":
                icon_y = y0 + (icon_h + 4) // 2 - icon_h // 2
                text_y = y0 + icon_h + 3 + (h - icon_h - 4 - th + 1) // 2
            elif layout == "beside":
                icon_x = x0 + (icon_w + 4) // 2 - icon_w // 2
                text_x = x0 + icon_w + 4
        elif rule == "mark":
            icon_x = x0
            text_x = x0 + (isz.width() + 4 if has_icon else 0)
        else:
            # A sheet that sets `text-align` lays out the button itself, with the whole gap beside the icon.
            align = (style.raw("text-align") or "").strip().lower()
            group = icon_w + (tw + 4 if has_icon and show_text else tw)
            start = x0 + int((w - group) / 2)
            if "left" in align:
                start = x0
            elif "right" in align:
                start = x0 + w - group
            if has_icon:
                icon_x, icon_y = start, y0 + int((h - icon_h) / 2)
                text_x = start + icon_w + (4 if align else 2)
            elif "left" in align or "right" in align:
                text_x = start
        color = self._text_color(style)
        painter.setPen(color)
        icon_box = QRect(icon_x, icon_y, icon_w, icon_h)
        text_pos = (text_x, text_y, th)
        if has_icon:
            if arrow is not None:
                arrow(painter, icon_box, color)
            else:
                mode = QIcon.Disabled if not self.isEnabled() else QIcon.Normal
                state = QIcon.On if self._q_is_checked else QIcon.Off
                self._q_icon.paint(painter, icon_box, Qt.AlignCenter, mode, state)
        if show_text:
            tx, ty, h = text_pos
            painter.setPen(color)
            painter.drawText(QRect(tx, ty, tw + 2, h), _AL_LEFT | _AL_VCENTER | _TXT_SINGLE_LINE | _TXT_DONT_CLIP,
                             shown)
            if index >= 0:
                ux = tx + fm.horizontalAdvance(shown[:index])
                uy = ty + fm.ascent() + 1 + (h - fm.height()) // 2
                painter.fillRect(QRect(ux, uy, max(1, fm.horizontalAdvance(shown[index])), 1), color)

    def _q_native(self, style):
        return not any(n.startswith(("background", "border")) for n in style.names())

    def _q_draw_bevel(self, painter, flat_until_active=False):
        pal = self.palette()
        enabled = self.isEnabled()
        down = self._q_down
        on = self._q_is_checked
        hover = enabled and self in GUI.hover
        active = down or on or hover
        if flat_until_active and not active:
            return
        base = pal.color(QPalette.Button)
        if down or on:
            base = _darker(base, 110)
        elif hover:
            base = _darker(base, 103)
        outline = _darker(pal.color(QPalette.Window), 140)
        if enabled and (getattr(self, "_q_default", False) or self._q_kb_focus):
            outline = pal.color(QPalette.Highlight)
        elif hover:
            outline = _mix(outline, pal.color(QPalette.Highlight), 0.5)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(outline))
        painter.setBrush(QBrush(base))
        painter.drawRoundedRect(QRectF(0.5, 0.5, self._w - 1.0, self._h - 1.0), 2, 2)
        painter.restore()

    def _q_popup(self, menu):
        if menu is None:
            return False
        menu.popup(self.mapToGlobal(QPoint(0, self._h)))
        return True

    def _q_hook_menu(self, menu):
        if menu is not None and not getattr(menu, "_q_hooked_" + str(self._id), False):
            try:
                menu.aboutToHide.connect(self._q_menu_hidden)
            except AttributeError:
                return
            setattr(menu, "_q_hooked_" + str(self._id), True)

    def _q_menu_hidden(self):
        self.setDown(False)

    def _q_draw_chevron(self, painter, x, y, color):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(color))
        painter.drawLine(x, y, x + 3, y + 3)
        painter.drawLine(x + 3, y + 3, x + 6, y)
        painter.restore()


def _text_block(fm, font, text, width, flags):
    """(width, height) of `text` laid out in `width` pixels, with integer line steps as Qt gives them."""
    lines = _layout_lines(font, text, width, flags)
    w = max((fm.size(0, line).width() for line in lines), default=0)
    return w, fm.height() + (len(lines) - 1) * fm.lineSpacing()


def _ink_width(font, text, fallback):
    """The width QFontMetrics.size reports: the advance rounded up."""
    from ._paint import QFontMetricsF
    return max(fallback, int(math.ceil(QFontMetricsF(font).horizontalAdvance(text) - 1e-6))) if text else fallback


def _mix(a, b, t):
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def _insets_of(style):
    t, r, b, l = style.insets()
    return int(round(l + r)), int(round(t + b))


def _has_pad_border(style):
    return _has_box(style)


def _has_border(style):
    return any(n.startswith("border") and "radius" not in n and not n.endswith("color") for n in style.names())


def _parse_args(args):
    text, parent, icon = "", None, None
    for arg in args:
        if isinstance(arg, str):
            text = arg
        elif isinstance(arg, QIcon):
            icon = arg
        elif isinstance(arg, QWidget):
            parent = arg
    return text, parent, icon


class QPushButton(QAbstractButton):
    def __init__(self, *args, **kwargs):
        text, parent, icon = _parse_args(args)
        super().__init__(parent)
        self._q_default = False
        self._q_auto_default = None
        self._q_flat = False
        self._q_menu = None
        self._q_menu_open = False
        self._policy = QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed, QSizePolicy.PushButton)
        self.setFocusPolicy(Qt.StrongFocus)
        if icon is not None:
            self.setIcon(icon)
        if text:
            self.setText(text)

    def _states(self):
        states = super()._states()
        if self._q_default:
            states.add("default")
        if self._q_flat:
            states.add("flat")
        return states

    def autoDefault(self):
        if self._q_auto_default is None:
            return any(c.__name__ == "QDialog" for c in type(self._q_window()).__mro__)
        return self._q_auto_default

    def setAutoDefault(self, on):
        self._q_auto_default = bool(on)

    def isDefault(self):
        return self._q_default

    def setDefault(self, on):
        self._q_default = bool(on)
        self.update()

    def isFlat(self):
        return self._q_flat

    def setFlat(self, on):
        self._q_flat = bool(on)
        self.update()

    def menu(self):
        return self._q_menu

    def setMenu(self, menu):
        if menu is self._q_menu:
            return
        self._q_menu = menu
        if menu is not None:
            self.pressed.connect(self._q_popup_pressed)
            self._q_hook_menu(menu)
        self._q_hints = None
        self.updateGeometry()

    def _q_popup_pressed(self):
        if self._q_menu is not None and self._q_down:
            self.showMenu()

    def showMenu(self):
        self.setDown(True)
        self._q_menu_open = True
        self._q_popup(self._q_menu)

    def mouseReleaseEvent(self, event):
        if self._q_menu_open:
            self._q_menu_open = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _q_menu_hidden(self):
        self._q_menu_open = False
        self.setDown(False)

    def keyPressEvent(self, event):
        if int(event.key()) in (int(Qt.Key_Enter), int(Qt.Key_Return)) and (self.autoDefault() or self._q_default):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def sizeHint(self):
        return self._q_cached("hint", self._q_make_hint)

    def minimumSizeHint(self):
        return self.sizeHint()

    def _q_make_hint(self, style):
        fm = self.fontMetrics()
        shown, _, _ = _mnemonic(self._q_text)
        empty = self._q_text == ""
        w = h = 0
        has_icon = not self._q_icon.isNull()
        isz = self.iconSize()
        if has_icon:
            w += isz.width() + 4
            h = max(h, isz.height())
        size = fm.size(0, "XXXX" if empty else shown)
        if not empty or not w:
            w += size.width()
        if not empty or not h:
            h = max(h, size.height())
        if self._q_menu is not None:
            w += 12
        if _has_border(style):
            if style.width is not None:
                w = int(style.width)
            if style.min_width is not None:
                w = max(w, int(style.min_width))
            if style.height is not None:
                h = int(style.height)
            if style.min_height is not None:
                h = max(h, int(style.min_height))
            iw, ih = _insets_of(style)
            return QSize(w + iw, h + ih)
        boxed = _has_pad_border(style)
        w += 8 if boxed else 14
        h += 8
        if not boxed:
            if not empty and w < 80:
                w = 80
            if has_icon and isz.height() > 16:
                h -= 2
        return QSize(w, h)

    def paintEvent(self, event):
        painter = QPainter(self)
        style = self._style()
        native = self._q_native(style)
        if native and not self._q_flat:
            self._q_draw_bevel(painter)
        elif native and self._q_flat:
            self._q_draw_bevel(painter, True)
        rect = QRect(0, 0, self._w, self._h)
        if not native or _has_pad_border(style):
            c = _qss.content_rect(rect, style)
            rect = QRect(int(c.x()), int(c.y()), int(c.width()), int(c.height()))
        if self._q_menu is not None:
            arrow_x = rect.right() - 8
            rect = rect.adjusted(0, 0, -12, 0)
            self._q_draw_chevron(painter, arrow_x, self._h // 2 - 1, self._text_color(style))
        self._q_draw_content(painter, rect, style)
        painter.end()


class QToolButton(QAbstractButton):
    triggered = Signal(object)
    _q_content_rule = "tool"

    def __init__(self, parent=None, *args, **kwargs):
        super().__init__(parent)
        self._q_tb_style = Qt.ToolButtonIconOnly
        self._q_arrow = Qt.NoArrow
        self._q_raise = False
        self._q_popup_mode = QToolButton.DelayedPopup
        self._q_menu = None
        self._q_menu_open = False
        self._q_action = None
        self._q_popup_timer = None
        self._policy = QSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed, QSizePolicy.ToolButton)
        self.setFocusPolicy(Qt.TabFocus)
        self._q_arrow_draw = None

    def toolButtonStyle(self):
        return self._q_tb_style

    def setToolButtonStyle(self, style):
        if style == self._q_tb_style:
            return
        self._q_tb_style = style
        self._q_hints = None
        self.updateGeometry()
        self.update()

    def arrowType(self):
        return self._q_arrow

    def setArrowType(self, arrow):
        self._q_arrow = arrow
        self._q_hints = None
        self.updateGeometry()
        self.update()

    def autoRaise(self):
        return self._q_raise

    def setAutoRaise(self, on):
        self._q_raise = bool(on)
        self.update()

    def popupMode(self):
        return self._q_popup_mode

    def setPopupMode(self, mode):
        self._q_popup_mode = mode
        self._q_hints = None
        self.updateGeometry()
        self.update()

    def menu(self):
        return self._q_menu

    def setMenu(self, menu):
        self._q_menu = menu
        self._q_hook_menu(menu)
        self._q_hints = None
        self.updateGeometry()
        self.update()

    def defaultAction(self):
        return self._q_action

    def setDefaultAction(self, action):
        old = self._q_action
        if old is action:
            return
        if old is not None:
            old.triggered.disconnect(self._q_action_triggered)
        self._q_action = action
        if action is None:
            return
        if action not in self._actions:
            self.addAction(action)
        self._q_sync(action)
        action.triggered.connect(self._q_action_triggered)

    def _q_action_triggered(self, *args):
        self.triggered.emit(self._q_action)

    def _q_sync(self, action):
        self.setText(action.iconText())
        self.setIcon(action.icon())
        self.setToolTip(action.toolTip())
        self.setCheckable(action.isCheckable())
        self.setChecked(action.isChecked())
        self.setEnabled(action.isEnabled())
        menu = action.menu()
        if menu is not None:
            self.setMenu(menu)

    def actionEvent(self, event):
        if int(event.type()) == int(QEvent.ActionChanged) and event.action() is self._q_action:
            self._q_sync(event.action())

    def nextCheckState(self):
        if self._q_action is None:
            super().nextCheckState()
        else:
            self._q_action.trigger()

    def _q_kind(self):
        kind = self._q_tb_style
        if self._q_icon.isNull() and self._q_arrow == Qt.NoArrow and self._q_text:
            return "text"
        if kind == Qt.ToolButtonIconOnly:
            return "icon"
        if kind == Qt.ToolButtonTextOnly:
            return "text"
        if kind == Qt.ToolButtonTextUnderIcon:
            return "under"
        return "beside"

    def showMenu(self):
        if self._q_menu is None:
            return
        self.setDown(True)
        self._q_menu_open = True
        self._q_popup(self._q_menu)

    def _q_menu_rect(self):
        if self._q_popup_mode == QToolButton.MenuButtonPopup and self._q_menu is not None:
            return QRect(self._w - 12, 0, 12, self._h)
        return QRect()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._q_menu is not None:
            if self._q_popup_mode == QToolButton.MenuButtonPopup:
                if self._q_menu_rect().contains(event.position().toPoint()):
                    self.showMenu()
                    event.accept()
                    return
            elif self._q_popup_mode == QToolButton.InstantPopup:
                super().mousePressEvent(event)
                self.showMenu()
                return
        super().mousePressEvent(event)
        if self._q_down and self._q_menu is not None and self._q_popup_mode == QToolButton.DelayedPopup:
            if self._q_popup_timer is None:
                self._q_popup_timer = QTimer(self)
                self._q_popup_timer.setSingleShot(True)
                self._q_popup_timer.timeout.connect(self._q_delayed_popup)
            self._q_popup_timer.start(600)

    def _q_delayed_popup(self):
        if self._q_down and self._q_menu is not None:
            self.showMenu()

    def mouseReleaseEvent(self, event):
        if self._q_popup_timer is not None:
            self._q_popup_timer.stop()
        if self._q_menu_open:
            self._q_menu_open = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _q_menu_hidden(self):
        self._q_menu_open = False
        self.setDown(False)

    def sizeHint(self):
        return self._q_cached("hint", self._q_make_hint)

    def minimumSizeHint(self):
        return self.sizeHint()

    def _q_make_hint(self, style):
        fm = self.fontMetrics()
        kind = self._q_kind()
        isz = self.iconSize()
        w = h = 0
        if kind != "text":
            w, h = isz.width(), isz.height()
        if kind != "icon":
            shown, _, _ = _mnemonic(self._q_text)
            size = fm.size(0, shown)
            tw, th = _ink_width(self.font(), shown, size.width()) + fm.horizontalAdvance(" ") * 2, size.height()
            if kind == "under":
                h += 4 + th
                w = max(w, tw)
            elif kind == "beside":
                w += 4 + tw
                h = max(h, th)
            else:
                w, h = tw, th
        boxed = _has_pad_border(style)
        if self._q_popup_mode == QToolButton.MenuButtonPopup and not boxed:
            w += 12
        if boxed:
            if style.min_width is not None:
                w = max(w, int(style.min_width))
            if style.width is not None:
                w = int(style.width)
            if style.height is not None:
                h = int(style.height)
            iw, ih = _insets_of(style)
            return QSize(w + 3 + iw, h + 3 + ih)
        return QSize(w + 3, h + 3)

    def paintEvent(self, event):
        painter = QPainter(self)
        style = self._style()
        if self._q_native(style):
            self._q_draw_bevel(painter, self._q_raise)
        rect = QRect(0, 0, self._w, self._h)
        c = _qss.content_rect(rect, style)
        rect = QRect(int(c.x()), int(c.y()), int(c.width()), int(c.height()))
        color = self._text_color(style)
        if self._q_menu is not None:
            if self._q_popup_mode == QToolButton.MenuButtonPopup:
                rect = rect.adjusted(0, 0, -12, 0)
                self._q_draw_chevron(painter, self._w - 10, self._h // 2 - 1, color)
            else:
                self._q_draw_menu_indicator(painter, style, color)
        self._q_arrow_draw = _arrow_painter(self._q_arrow) if self._q_arrow != Qt.NoArrow else None
        self._q_draw_content(painter, rect, style, self._q_kind())
        painter.end()

    def _q_draw_menu_indicator(self, painter, style, color):
        sub = self._style("menu-indicator")
        image = (sub.raw("image") or "").strip().lower()
        if image == "none":
            return
        path = _url_path(sub.raw("image"))
        if path:
            pix = QPixmap(path)
            if not pix.isNull():
                painter.drawPixmap(self._w - pix.width() - 2, self._h - pix.height() - 2, pix)
            return
        self._q_draw_chevron(painter, self._w - 9, self._h - 8, color)


class _IndicatorButton(QAbstractButton):
    """Check box and radio button: an indicator sub-control, a gap and the label."""

    _q_radio = False
    _q_content_rule = "mark"

    def _q_default_icon_size(self):
        return 16

    def _q_ind_style(self, base=False):
        if base:
            states = set()
            if not self.isEnabled():
                states.add("disabled")
            states.add("checked" if self._q_is_checked else "unchecked")
            return _qss.resolve(self, "indicator", frozenset(states))
        return self._style("indicator")

    def _q_indicator_size(self, ist):
        if ist.is_empty():
            return 14, 14
        w = ist.width if ist.width is not None else 14
        h = ist.height if ist.height is not None else 14
        iw, ih = _insets_of(ist)
        return int(w) + iw, int(h) + ih

    def sizeHint(self):
        return self._q_cached("hint", self._q_make_hint)

    def minimumSizeHint(self):
        return self.sizeHint()

    def _q_make_hint(self, style):
        fm = self.fontMetrics()
        shown, _, _ = _mnemonic(self._q_text)
        tw = fm.horizontalAdvance(shown) if shown else 0
        th = fm.height()
        isz = self.iconSize()
        has_icon = not self._q_icon.isNull()
        ist = self._q_ind_style(True)
        iw, ih = self._q_indicator_size(ist)
        extra = isz.width() + 4 if has_icon else 0
        eh = isz.height() if has_icon else 0
        if ist.is_empty():
            w = iw + (10 + tw + extra if shown or has_icon else 0)
            h = max(15, max(th if shown else 0, eh) + 5)
            return QSize(w, h)
        spacing = int(style.length("spacing", 6))
        w = iw + spacing + tw + extra
        h = max(ih, th, eh)
        pw, ph = _insets_of(style)
        return QSize(w + pw, h + ph)

    def _q_layout_rects(self, style):
        rect = _qss.content_rect(QRect(0, 0, self._w, self._h), style)
        rect = QRect(int(rect.x()), int(rect.y()), int(rect.width()), int(rect.height()))
        ist = self._q_ind_style()
        iw, ih = self._q_indicator_size(ist)
        spacing = int(style.length("spacing", 6))
        ind = QRect(rect.x(), rect.y() + (rect.height() - ih) // 2, iw, ih)
        # The base style counts the gap from the last pixel of the indicator, a sheet from its edge.
        left = rect.x() + iw + spacing - (1 if ist.is_empty() else 0)
        text = QRect(left, rect.y(), max(0, rect.width() - iw - spacing), rect.height())
        return ind, text, ist

    def paintEvent(self, event):
        painter = QPainter(self)
        style = self._style()
        ind, text_rect, ist = self._q_layout_rects(style)
        if ist.is_empty():
            self._q_draw_native_indicator(painter, ind)
        else:
            _qss.draw_box(painter, ind, ist)
            path = _url_path(ist.raw("image"))
            if path and (self._q_is_checked or self._q_check_state() != 0):
                pix = QPixmap(path)
                if not pix.isNull():
                    c = _qss.content_rect(ind, ist)
                    painter.drawPixmap(int(c.x() + (c.width() - pix.width()) / 2),
                                       int(c.y() + (c.height() - pix.height()) / 2), pix)
        # The label starts beside the indicator, however wide the button is.
        self._q_draw_content(painter, text_rect, style, "icon" if not self._q_text else "beside")
        if self._q_kb_focus and self.isEnabled():
            pal = self.palette()
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setPen(QPen(pal.color(QPalette.Highlight)))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(QRectF(text_rect.x() - 2 + 0.5, 0.5, self._w - text_rect.x() + 1.0, self._h - 1.0),
                                    2, 2)
            painter.restore()
        painter.end()

    def _q_check_state(self):
        return 2 if self._q_is_checked else 0

    def _q_draw_native_indicator(self, painter, ind):
        from ._style import draw_fusion_indicator
        pal = self.palette()
        text = pal.color(QPalette.Text) if self.isEnabled() else pal.color(QPalette.Disabled, QPalette.Text)
        draw_fusion_indicator(painter, ind, pal, self._q_check_state(), text, radio=self._q_radio,
                              sunken=self.isDown(), focus=self._q_kb_focus)


class QCheckBox(_IndicatorButton):
    stateChanged = Signal(int)
    checkStateChanged = Signal(object)

    def __init__(self, *args, **kwargs):
        text, parent, icon = _parse_args(args)
        super().__init__(parent)
        self._q_tristate = False
        self._q_no_change = False
        self._q_published = 0
        self._policy = QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed, QSizePolicy.CheckBox)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCheckable(True)
        if icon is not None:
            self.setIcon(icon)
        if text:
            self.setText(text)

    def _states(self):
        states = super()._states()
        if self._q_no_change:
            states.discard("checked")
            states.discard("on")
            states.add("indeterminate")
        return states

    def isTristate(self):
        return self._q_tristate

    def setTristate(self, on=True):
        self._q_tristate = bool(on)

    def checkState(self):
        if not self._q_tristate and not self._q_no_change:
            return Qt.Checked if self._q_is_checked else Qt.Unchecked
        if self._q_no_change:
            return Qt.PartiallyChecked
        return Qt.Checked if self._q_is_checked else Qt.Unchecked

    def _q_check_state(self):
        return int(self.checkState())

    def setCheckState(self, state):
        state = int(state)
        if state == int(Qt.PartiallyChecked):
            self._q_tristate = True
            self._q_no_change = True
        else:
            self._q_no_change = False
        self._q_block_refresh = True
        self.setChecked(state != int(Qt.Unchecked))
        self._q_block_refresh = False
        self._q_state_changed()
        if state != self._q_published:
            self._q_published = state
            self.stateChanged.emit(state)
            self.checkStateChanged.emit(self.checkState())

    def nextCheckState(self):
        if self._q_tristate:
            self.setCheckState((self._q_published + 1) % 3)
        else:
            super().nextCheckState()
            self._q_no_change = False
            self.checkStateSet()

    def checkStateSet(self):
        self._q_no_change = False
        state = int(self.checkState())
        if state != self._q_published:
            self._q_published = state
            self.stateChanged.emit(state)
            self.checkStateChanged.emit(self.checkState())


class QRadioButton(_IndicatorButton):
    _q_radio = True

    def __init__(self, *args, **kwargs):
        text, parent, icon = _parse_args(args)
        super().__init__(parent)
        self._q_exclusive_auto = True
        self._policy = QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed, QSizePolicy.RadioButton)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCheckable(True)
        if icon is not None:
            self.setIcon(icon)
        if text:
            self.setText(text)


# ------------------------------------------------------------------------------------------------- label

_RICH_TAGS = frozenset((
    "a address b big blockquote body br center cite code dd dfn div dl dt em font h1 h2 h3 h4 h5 h6 head hr html i "
    "img kbd li meta ol p pre q samp small span strong sub sup table tbody td th thead tr tt u ul var").split())
_BLOCK_TAGS = {"p": (12, 12, 1.0, False), "div": (0, 0, 1.0, False), "li": (0, 0, 1.0, False),
               "h1": (18, 12, 2.0, True), "h2": (14, 12, 1.5, True), "h3": (14, 12, 1.17, True),
               "h4": (12, 12, 1.0, True), "h5": (12, 12, 0.83, True), "h6": (12, 12, 0.67, True)}


def might_be_rich_text(text):
    text = text.lstrip()
    if not text.startswith("<"):
        return False
    end = 1
    while end < len(text) and not text[end].isspace() and text[end] not in "/>":
        end += 1
    name = text[1:end].lower()
    if name.startswith(("!doctype", "!--")):
        return True
    return name in _RICH_TAGS and end < len(text) and (text[end] in "/>" or text[end].isspace()) and ">" in text


class _RichParser:
    """The inline subset of HTML a label shows: b i u s a font span br p div h1-h6 li."""

    def __init__(self):
        from html.parser import HTMLParser
        outer = self

        class Parser(HTMLParser):
            def handle_starttag(self, tag, attrs):
                outer.start(tag, dict(attrs))

            def handle_startendtag(self, tag, attrs):
                outer.start(tag, dict(attrs))
                outer.end(tag)

            def handle_endtag(self, tag):
                outer.end(tag)

            def handle_data(self, data):
                outer.data(data)

        self.parser = Parser(convert_charrefs=True)
        self.blocks = []
        self.fmt = [{}]
        self.block = None

    def new_block(self, tag="div"):
        top, bottom, scale, bold = _BLOCK_TAGS.get(tag, (0, 0, 1.0, False))
        self.block = {"items": [], "top": top, "bottom": bottom, "scale": scale, "bold": bold, "tag": tag}
        self.blocks.append(self.block)

    def start(self, tag, attrs):
        if tag in _BLOCK_TAGS:
            self.new_block(tag)
            if tag == "li":
                self.block["items"].append(("text", "• ", {}))
            self.fmt.append(dict(self.fmt[-1]))
            return
        if tag == "br":
            if self.block is None:
                self.new_block()
            self.block["items"].append(("br",))
            return
        fmt = dict(self.fmt[-1])
        if tag in ("b", "strong"):
            fmt["bold"] = True
        elif tag in ("i", "em", "cite", "dfn"):
            fmt["italic"] = True
        elif tag == "u":
            fmt["underline"] = True
        elif tag in ("s", "strike", "del"):
            fmt["strike"] = True
        elif tag == "a":
            fmt["href"] = attrs.get("href", "")
            fmt["underline"] = True
            fmt["link"] = True
        elif tag in ("span", "font"):
            if attrs.get("color"):
                fmt["color"] = attrs["color"]
            for part in (attrs.get("style") or "").split(";"):
                if ":" not in part:
                    continue
                key, value = (s.strip().lower() for s in part.split(":", 1))
                if key == "color":
                    fmt["color"] = value
                elif key == "font-weight":
                    fmt["bold"] = value in ("bold", "600", "700", "800", "900")
                elif key == "font-style":
                    fmt["italic"] = value == "italic"
                elif key == "text-decoration":
                    fmt["underline"] = "underline" in value
                    fmt["strike"] = "line-through" in value
                elif key == "font-size" and value.endswith("px"):
                    try:
                        fmt["px"] = float(value[:-2])
                    except ValueError:
                        pass
        self.fmt.append(fmt)

    def end(self, tag):
        if tag in ("br", "img", "hr", "meta"):
            return
        if len(self.fmt) > 1:
            self.fmt.pop()
        if tag in _BLOCK_TAGS:
            self.block = None

    def data(self, data):
        if self.block is None:
            self.new_block()
        data = " ".join(data.replace("\n", " ").replace("\t", " ").split(" ")) if data.strip() else data
        if not data.strip() and not self.block["items"]:
            return
        self.block["items"].append(("text", data, dict(self.fmt[-1])))

    def parse(self, text):
        self.parser.feed(text)
        self.parser.close()
        return self.blocks


class _RichDoc:
    """A parsed rich text laid out for one width: lines of runs, link rectangles, the size."""

    def __init__(self, text):
        self.blocks = _RichParser().parse(text)
        self.layouts = {}

    def _font(self, base, block, fmt):
        from ._paint import QFont
        font = QFont(base)
        scale = block["scale"]
        px = fmt.get("px")
        if px:
            font.setPixelSize(max(1, int(round(px))))
        elif scale != 1.0:
            size = base.pixelSize()
            if size > 0:
                font.setPixelSize(max(1, int(round(size * scale))))
            else:
                font.setPointSizeF(base.pointSizeF() * scale)
        if fmt.get("bold") or block["bold"]:
            font.setBold(True)
        if fmt.get("italic"):
            font.setItalic(True)
        if fmt.get("underline"):
            font.setUnderline(True)
        if fmt.get("strike"):
            font.setStrikeOut(True)
        return font

    def layout(self, base, width):
        """(lines, size) with lines = [(top, height, [(x, text, font, fmt, advance, ascent)])]."""
        key = (id(base), width, base.toString() if hasattr(base, "toString") else 0)
        hit = self.layouts.get(key)
        if hit is not None:
            return hit
        lines = []
        y = 0
        max_w = 0
        previous = None
        for block in self.blocks:
            if previous is not None:
                y += max(previous["bottom"], block["top"])
            tokens = []
            for item in block["items"]:
                if item[0] == "br":
                    tokens.append(None)
                    continue
                text, fmt = item[1], item[2]
                font = self._font(base, block, fmt)
                fm = QFontMetrics(font)
                for word in re.findall(r"\S+|\s+", text):
                    tokens.append((word, font, fmt, fm.horizontalAdvance(word), fm))
            bfm = QFontMetrics(self._font(base, block, {}))
            rows = [[]]
            x = 0
            for tok in tokens:
                if tok is None:
                    rows.append([])
                    x = 0
                    continue
                word, font, fmt, adv, fm = tok
                if word.isspace():
                    if rows[-1]:
                        rows[-1].append([x, word, font, fmt, adv, fm])
                        x += adv
                    continue
                if width is not None and rows[-1] and x + adv > width:
                    while rows[-1] and rows[-1][-1][1].isspace():
                        rows[-1].pop()
                    rows.append([])
                    x = 0
                rows[-1].append([x, word, font, fmt, adv, fm])
                x += adv
            for row in rows:
                while row and row[-1][1].isspace():
                    row.pop()
                height = max([it[5].lineSpacing() for it in row] or [bfm.lineSpacing()])
                ascent = max([it[5].ascent() for it in row] or [bfm.ascent()])
                right = row[-1][0] + row[-1][4] if row else 0
                max_w = max(max_w, right)
                lines.append((y, height, ascent, row))
                y += height
            previous = block
        result = (lines, (max_w, y))
        if len(self.layouts) > 8:
            self.layouts.clear()
        self.layouts[key] = result
        return result


class QLabel(QFrame):
    linkActivated = Signal(str)
    linkHovered = Signal(str)

    def __init__(self, *args, **kwargs):
        text, parent, _ = _parse_args(args)
        flags = next((a for a in args if isinstance(a, int) and not isinstance(a, bool)), None)
        self._q_text = ""
        self._q_format = Qt.AutoText
        self._q_align = int(Qt.AlignLeft) | int(Qt.AlignVCenter)
        self._q_wrap = False
        self._q_margin = 0
        self._q_indent = -1
        self._q_pixmap = None
        self._q_scaled = False
        self._q_is_text = False
        self._q_buddy = None
        self._q_mn_key = ""
        self._q_mn_obj = None
        self._q_interaction = Qt.LinksAccessibleByMouse
        self._q_open_links = False
        self._q_doc = None
        self._q_doc_text = None
        self._q_hints = None
        self._q_sel = (0, 0)
        self._q_press_link = None
        self._q_hover_link = ""
        self._q_links = []
        self._q_drag_from = None
        super().__init__(parent, flags)
        self._policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred, QSizePolicy.Label)
        if text:
            self.setText(text)

    # Content

    def text(self):
        return self._q_text

    def setText(self, text):
        text = str(text)
        if text == self._q_text:
            return
        self._q_clear_content()
        self._q_text = text
        self._q_is_text = True
        self._q_doc = None
        self._q_update_mnemonic()
        self._q_content_changed()

    def setNum(self, number):
        if isinstance(number, float):
            self.setText(f"{number:g}")
        else:
            self.setText(str(number))

    def clear(self):
        self._q_clear_content()
        self._q_content_changed()

    def _q_clear_content(self):
        self._q_text = ""
        self._q_pixmap = None
        self._q_is_text = False
        self._q_doc = None
        self._q_sel = (0, 0)
        self._q_links = []

    def pixmap(self):
        return self._q_pixmap

    def setPixmap(self, pixmap):
        self._q_clear_content()
        self._q_pixmap = pixmap
        self._q_content_changed()

    def _q_content_changed(self):
        self._q_hints = None
        rich = self._q_is_rich()
        self._policy = QSizePolicy(self._policy.horizontalPolicy(), self._policy.verticalPolicy(),
                                   self._policy.controlType())
        self._policy.setHeightForWidth(self._q_is_text and (self._q_wrap or rich))
        self._q_track_mouse()
        self.updateGeometry()
        self.update()

    def _q_track_mouse(self):
        wanted = self._q_is_rich() and "<a" in self._q_text.lower()
        self._mouse_tracking = bool(wanted)

    def textFormat(self):
        return self._q_format

    def setTextFormat(self, fmt):
        if fmt != self._q_format:
            self._q_format = fmt
            self._q_doc = None
            self._q_content_changed()

    def _q_is_rich(self):
        if not self._q_is_text:
            return False
        if self._q_format == Qt.RichText:
            return True
        return self._q_format == Qt.AutoText and might_be_rich_text(self._q_text)

    def hasScaledContents(self):
        return self._q_scaled

    def setScaledContents(self, on):
        self._q_scaled = bool(on)
        self.update()

    def alignment(self):
        return Qt.AlignmentFlag(self._q_align & 0xFF) if hasattr(Qt, "AlignmentFlag") else self._q_align

    def setAlignment(self, align):
        align = int(align)
        if align != self._q_align & 0xFF:
            self._q_align = (self._q_align & ~0xFF) | align
            self._q_hints = None
            self.updateGeometry()
            self.update()

    def wordWrap(self):
        return self._q_wrap

    def setWordWrap(self, on):
        on = bool(on)
        if on != self._q_wrap:
            self._q_wrap = on
            self._q_content_changed()

    def margin(self):
        return self._q_margin

    def setMargin(self, margin):
        if int(margin) != self._q_margin:
            self._q_margin = int(margin)
            self._q_hints = None
            self.updateGeometry()
            self.update()

    def indent(self):
        return self._q_indent

    def setIndent(self, indent):
        if int(indent) != self._q_indent:
            self._q_indent = int(indent)
            self._q_hints = None
            self.updateGeometry()
            self.update()

    def buddy(self):
        return self._q_buddy

    def setBuddy(self, buddy):
        self._q_buddy = buddy
        self._q_update_mnemonic()
        self._q_hints = None
        self.updateGeometry()
        self.update()

    def _q_update_mnemonic(self):
        key = ""
        if self._q_buddy is not None and self._q_is_text and not self._q_is_rich():
            key = _mnemonic(self._q_text)[2]
        self._q_mn_key = key
        if not key:
            if self._q_mn_obj is not None:
                self._q_mn_obj.setEnabled(False)
            return
        if self._q_mn_obj is None:
            self._q_mn_obj = QShortcut(QKeySequence("Alt+" + key.upper()), self)
            self._q_mn_obj.activated.connect(self._q_focus_buddy)
        else:
            self._q_mn_obj.setKey(QKeySequence("Alt+" + key.upper()))
            self._q_mn_obj.setEnabled(True)

    def _q_focus_buddy(self):
        if self._q_buddy is not None and self._q_buddy.isEnabled():
            self._q_buddy.setFocus(Qt.ShortcutFocusReason)

    def textInteractionFlags(self):
        return self._q_interaction

    def setTextInteractionFlags(self, flags):
        self._q_interaction = flags
        selectable = int(flags) & (int(Qt.TextSelectableByMouse) | int(Qt.TextSelectableByKeyboard))
        if selectable and int(flags) & int(Qt.TextSelectableByKeyboard):
            self.setFocusPolicy(Qt.StrongFocus)
        self.update()

    def openExternalLinks(self):
        return self._q_open_links

    def setOpenExternalLinks(self, on):
        self._q_open_links = bool(on)

    def hasSelectedText(self):
        return self._q_sel[1] > self._q_sel[0]

    def selectedText(self):
        a, b = self._q_sel
        return self._q_plain()[a:b] if b > a else ""

    def selectionStart(self):
        return self._q_sel[0] if self.hasSelectedText() else -1

    def setSelection(self, start, length):
        if self._q_selectable():
            self._q_sel = (max(0, int(start)), max(0, int(start) + int(length)))
            self.update()

    def _q_selectable(self):
        return bool(int(self._q_interaction) & (int(Qt.TextSelectableByMouse) | int(Qt.TextSelectableByKeyboard)))

    def _q_plain(self):
        if self._q_is_rich():
            return "".join(item[1] for block in self._q_rich().blocks for item in block["items"]
                           if item[0] == "text")
        return self._q_shown()

    def _q_shown(self):
        if self._q_mn_key:
            return _mnemonic(self._q_text)[0]
        return self._q_text

    def _q_rich(self):
        if self._q_doc is None or self._q_doc_text != self._q_text:
            self._q_doc = _RichDoc(self._q_text)
            self._q_doc_text = self._q_text
        return self._q_doc

    # Size

    def _q_extras(self, fm):
        margin = self._q_margin
        hextra = vextra = 2 * margin
        if not self._q_text:
            # Qt indents text only: a label without text gets none.
            return hextra, vextra
        indent = self._q_indent
        if indent < 0 and self._q_frame_width():
            indent = fm.horizontalAdvance("x") - margin * 2
        if indent > 0:
            if self._q_align & (int(Qt.AlignLeft) | int(Qt.AlignRight)):
                hextra += indent
            if self._q_align & (int(Qt.AlignTop) | int(Qt.AlignBottom)):
                vextra += indent
        return hextra, vextra

    def _q_size_for_width(self, w):
        style, font = self._q_stamp()
        held = self._q_hints
        if held is None or held[0] is not style or held[1] is not font:
            held = self._q_hints = (style, font, {})
        table = held[2]
        value = table.get(w)
        if value is None:
            value = table[w] = self._q_compute(style, w)
        return QSize(value)

    def _q_stamp(self):
        if self._font_cache is None:
            self.font()
        return self._base_style(), self._font_cache

    def _q_compute(self, style, w):
        fm = self.fontMetrics()
        cm = self.contentsMargins()
        cw, ch = cm.left() + cm.right(), cm.top() + cm.bottom()
        hextra, vextra = self._q_extras(fm)
        if self._q_pixmap is not None and not self._q_pixmap.isNull():
            bw, bh = self._q_pixmap.width(), self._q_pixmap.height()
        elif self._q_is_text:
            if self._q_is_rich():
                bw, bh = self._q_rich_size(w, fm, hextra + cw)
            else:
                flags = self._q_align & ~(int(Qt.AlignVCenter) | int(Qt.AlignHCenter))
                if self._q_wrap:
                    flags |= _TXT_WORD_WRAP
                shown = self._q_shown()
                try_width = w < 0 and self._q_wrap
                if try_width:
                    w = fm.averageCharWidth() * 80
                    # a width limit given by the application replaces the guess for a pleasant shape
                    if self.maximumWidth() < w:
                        w = self.maximumWidth()
                        try_width = False
                elif w < 0:
                    w = 2000
                w -= hextra + cw
                w = max(w, 0)
                font = self.font()
                br = _text_block(fm, font, shown, w, flags)
                if try_width and br[1] < 4 * fm.lineSpacing() and br[0] > w // 2:
                    br = _text_block(fm, font, shown, w // 2, flags)
                if try_width and br[1] < 2 * fm.lineSpacing() and br[0] > w // 4:
                    br = _text_block(fm, font, shown, w // 4, flags)
                bw, bh = br
        else:
            bw, bh = fm.averageCharWidth(), fm.lineSpacing()
        if style.min_width is not None:
            bw = max(bw, int(style.min_width))
        if style.min_height is not None:
            bh = max(bh, int(style.min_height))
        size = QSize(bw + hextra + cw, bh + vextra + ch)
        return size.expandedTo(self.minimumSize())

    def _q_rich_size(self, w, fm, extra):
        doc = self._q_rich()
        base = self.font()
        if self._q_wrap and w >= 0:
            width = max(0, w - extra)
        elif self._q_wrap:
            width = fm.horizontalAdvance("x") * 80
        else:
            width = None
        size = doc.layout(base, width)[1]
        return int(math.ceil(size[0])), int(size[1])

    def sizeHint(self):
        return self._q_size_for_width(-1)

    def minimumSizeHint(self):
        if not self._q_is_text:
            return self.sizeHint()
        sh = self.sizeHint()
        msh = QSize(self._q_size_for_width(0).width(), self._q_size_for_width(16777215).height())
        if sh.height() < msh.height():
            msh.setHeight(sh.height())
        return msh

    def hasHeightForWidth(self):
        if self._q_is_text:
            return self._q_is_rich() or self._q_wrap
        return super().hasHeightForWidth()

    def heightForWidth(self, width):
        if self._q_is_text:
            return self._q_size_for_width(width).height()
        return super().heightForWidth(width)

    # Painting

    def _q_content_rect(self):
        fm = self.fontMetrics()
        r = self.contentsRect()
        m = self._q_margin
        r = r.adjusted(m, m, -m, -m)
        indent = self._q_indent
        if indent < 0 and self._q_frame_width():
            indent = fm.horizontalAdvance("x") // 2 - m
        if indent > 0:
            a = self._q_align
            if a & int(Qt.AlignLeft):
                r.setLeft(r.left() + indent)
            if a & int(Qt.AlignRight):
                r.setRight(r.right() - indent)
            if a & int(Qt.AlignTop):
                r.setTop(r.top() + indent)
            if a & int(Qt.AlignBottom):
                r.setBottom(r.bottom() - indent)
        return r

    def paintEvent(self, event):
        painter = QPainter(self)
        self._q_draw_frame(painter)
        cr = self._q_content_rect()
        if self._q_pixmap is not None and not self._q_pixmap.isNull():
            self._q_paint_pixmap(painter, cr)
        elif self._q_is_text and cr.width() > 0:
            style = self._style()
            if self._q_is_rich():
                self._q_paint_rich(painter, cr, style)
            else:
                self._q_paint_plain(painter, cr, style)
        painter.end()

    def _q_paint_pixmap(self, painter, cr):
        pm = self._q_pixmap
        if not self.isEnabled():
            painter._q_gray = QIcon._q_gray_ground(self.palette())
        if self._q_scaled:
            painter.drawPixmap(cr, pm)
            return
        w, h = pm.width(), pm.height()
        a = self._q_align
        x = cr.x() + (cr.width() - w if a & int(Qt.AlignRight) else cr.width() // 2 - w // 2
                      if a & int(Qt.AlignHCenter) else 0)
        y = cr.y() + (cr.height() // 2 - h // 2 if a & int(Qt.AlignVCenter) else cr.height() - h
                      if a & int(Qt.AlignBottom) else 0)
        painter.drawPixmap(x, y, pm)

    def _q_text_color(self, style):
        color = style.color("color")
        if color is not None:
            return color
        pal = self.palette()
        return pal.color(QPalette.WindowText) if self.isEnabled() else pal.color(QPalette.Disabled,
                                                                                    QPalette.WindowText)

    def _q_half_down(self):
        """1 when a text that is half a pixel off the middle goes down: Qt rounds the base line of a plain text.
        A text that can be selected is laid out as a document, which starts on the pixel above."""
        return 0 if self._q_selectable() else 1

    def _q_paint_plain(self, painter, cr, style):
        font = self.font()
        if style.changes_font():
            font = style.font(font)
        painter.setFont(font)
        color = self._q_text_color(style)
        painter.setPen(color)
        fm = QFontMetrics(font)
        shown = self._q_shown()
        flags = _TXT_WORD_WRAP if self._q_wrap else 0
        lines = _layout_lines(font, shown, cr.width() if self._q_wrap else None, flags)
        step = fm.lineSpacing()
        total = fm.height() + (len(lines) - 1) * step
        a = self._q_align
        y = cr.y() + (cr.height() - total if a & int(Qt.AlignBottom) else 0 if a & int(Qt.AlignTop)
                      else (cr.height() - total + self._q_half_down()) // 2)
        sel_a, sel_b = self._q_sel
        pos = 0
        mn_index = _mnemonic(self._q_text)[1] if self._q_mn_key else -1
        selected = self._q_selectable() and sel_b > sel_a
        for line in lines:
            start = shown.find(line, pos) if line else pos
            if start < 0:
                start = pos
            pos = start + len(line)
            adv = fm.horizontalAdvance(line)
            if a & int(Qt.AlignRight):
                x = cr.x() + cr.width() - adv
            elif a & int(Qt.AlignHCenter):
                x = cr.x() + (cr.width() - adv) // 2
            else:
                x = cr.x()
            if selected and sel_a < start + len(line) and sel_b > start:
                s, e = max(sel_a, start) - start, min(sel_b, start + len(line)) - start
                x0 = x + fm.horizontalAdvance(line[:s])
                painter.fillRect(QRect(x0, y, fm.horizontalAdvance(line[s:e]), step),
                                 self.palette().color(QPalette.Highlight))
            painter.setPen(color)
            painter.drawText(QRect(x, y, adv + 2, step), _AL_LEFT | _AL_TOP | _TXT_SINGLE_LINE | _TXT_DONT_CLIP, line)
            if selected and sel_a < start + len(line) and sel_b > start:
                s, e = max(sel_a, start) - start, min(sel_b, start + len(line)) - start
                painter.save()
                painter.setClipRect(QRect(x + fm.horizontalAdvance(line[:s]), y, fm.horizontalAdvance(line[s:e]), step))
                painter.setPen(self.palette().color(QPalette.HighlightedText))
                painter.drawText(QRect(x, y, adv + 2, step), _AL_LEFT | _AL_TOP | _TXT_SINGLE_LINE | _TXT_DONT_CLIP,
                                 line)
                painter.restore()
            if 0 <= mn_index and start <= mn_index < start + len(line):
                k = mn_index - start
                painter.fillRect(QRect(x + fm.horizontalAdvance(line[:k]), y + fm.ascent() + 1,
                                       max(1, fm.horizontalAdvance(line[k])), 1), color)
            y += step

    def _q_paint_rich(self, painter, cr, style):
        base = self.font()
        if style.changes_font():
            base = style.font(base)
        doc = self._q_rich()
        lines, (dw, dh) = doc.layout(base, cr.width() if self._q_wrap else None)
        a = self._q_align
        oy = cr.y() + (cr.height() - dh if a & int(Qt.AlignBottom) else 0 if a & int(Qt.AlignTop)
                       else (cr.height() - dh) // 2)
        ox = cr.x() + (cr.width() - dw if a & int(Qt.AlignRight) else (cr.width() - dw) // 2
                       if a & int(Qt.AlignHCenter) else 0)
        base_color = self._q_text_color(style)
        link_color = self.palette().color(QPalette.Link)
        self._q_links = []
        for top, height, ascent, row in lines:
            for x, word, font, fmt, adv, fm in row:
                color = base_color
                if fmt.get("link"):
                    color = link_color
                elif fmt.get("color"):
                    c = QColor(fmt["color"])
                    if c.isValid():
                        color = c
                painter.setFont(font)
                painter.setPen(color)
                painter.drawText(QPointF(ox + x, oy + top + ascent), word)
                if fmt.get("link") and fmt.get("href") is not None:
                    self._q_links.append((QRect(int(ox + x), int(oy + top), int(adv), height), fmt["href"]))

    # Events

    def _q_link_at(self, pos):
        for rect, href in self._q_links:
            if rect.contains(pos):
                return href
        return None

    def _q_char_at(self, pos):
        fm = self.fontMetrics()
        cr = self._q_content_rect()
        shown = self._q_shown()
        flags = _TXT_WORD_WRAP if self._q_wrap else 0
        lines = _layout_lines(self.font(), shown, cr.width() if self._q_wrap else None, flags)
        step = fm.lineSpacing()
        total = fm.height() + (len(lines) - 1) * step
        a = self._q_align
        top = cr.y() + (cr.height() - total if a & int(Qt.AlignBottom) else 0 if a & int(Qt.AlignTop)
                        else (cr.height() - total + self._q_half_down()) // 2)
        row = min(max(0, (pos.y() - top) // step), len(lines) - 1)
        offset = 0
        for i in range(row):
            offset = shown.find(lines[i], offset) + len(lines[i]) if lines[i] else offset
        line = lines[row]
        start = shown.find(line, offset) if line else offset
        adv = fm.horizontalAdvance(line)
        x0 = cr.x() + (cr.width() - adv if a & int(Qt.AlignRight) else (cr.width() - adv) // 2
                       if a & int(Qt.AlignHCenter) else 0)
        best = 0
        for k in range(len(line) + 1):
            if x0 + fm.horizontalAdvance(line[:k]) - pos.x() >= -0:
                best = k
                break
            best = k
        # the nearest boundary, not the first one past the pointer
        if best > 0 and abs(x0 + fm.horizontalAdvance(line[:best - 1]) - pos.x()) < abs(
                x0 + fm.horizontalAdvance(line[:best]) - pos.x()):
            best -= 1
        return start + best

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        pos = event.position().toPoint()
        if self._q_is_rich():
            href = self._q_link_at(pos)
            if href is not None and int(self._q_interaction) & (int(Qt.LinksAccessibleByMouse)
                                                                 | int(Qt.TextBrowserInteraction)):
                self._q_press_link = href
                event.accept()
                return
        if self._q_selectable() and self._q_is_text and not self._q_is_rich():
            at = self._q_char_at(pos)
            self._q_drag_from = at
            self._q_sel = (at, at)
            self.update()
            event.accept()
            return
        event.ignore()

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if self._q_drag_from is not None:
            at = self._q_char_at(pos)
            self._q_sel = (min(at, self._q_drag_from), max(at, self._q_drag_from))
            self.update()
            event.accept()
            return
        if self._q_is_rich():
            href = self._q_link_at(pos) or ""
            if href != self._q_hover_link:
                self._q_hover_link = href
                if href:
                    self.setCursor(Qt.PointingHandCursor)
                else:
                    self.unsetCursor()
                self.linkHovered.emit(href)
        event.ignore() if not self._q_hover_link else event.accept()

    def leaveEvent(self, event):
        if self._q_hover_link:
            self._q_hover_link = ""
            self.unsetCursor()
            self.linkHovered.emit("")

    def mouseReleaseEvent(self, event):
        self._q_drag_from = None
        link, self._q_press_link = self._q_press_link, None
        if link is not None and event.button() == Qt.LeftButton:
            if self._q_link_at(event.position().toPoint()) == link:
                self.linkActivated.emit(link)
                if self._q_open_links:
                    try:
                        from ._gui import QDesktopServices, QUrl
                        QDesktopServices.openUrl(QUrl(link))
                    except ImportError:
                        pass
            event.accept()
            return
        event.ignore()

    def keyPressEvent(self, event):
        if self._q_selectable() and event.key() == int(Qt.Key_A) and int(event.modifiers()) & int(Qt.ControlModifier):
            self._q_sel = (0, len(self._q_shown()))
            self.update()
            event.accept()
            return
        event.ignore()


def _arrow_painter(arrow):
    name = getattr(arrow, "name", "")

    def draw(painter, rect, color):
        cx, cy = rect.x() + rect.width() / 2.0, rect.y() + rect.height() / 2.0
        s = min(rect.width(), rect.height()) / 4.0
        points = {
            "UpArrow": [(cx - s, cy + s / 2), (cx + s, cy + s / 2), (cx, cy - s / 2)],
            "DownArrow": [(cx - s, cy - s / 2), (cx + s, cy - s / 2), (cx, cy + s / 2)],
            "LeftArrow": [(cx + s / 2, cy - s), (cx + s / 2, cy + s), (cx - s / 2, cy)],
            "RightArrow": [(cx - s / 2, cy - s), (cx - s / 2, cy + s), (cx + s / 2, cy)],
        }.get(name)
        if points is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(color))
        painter.drawPolygon([QPointF(x, y) for x, y in points])
        painter.restore()
    return draw
