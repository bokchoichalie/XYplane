"""Container widgets: scroll bars and scroll areas, stacked widgets, splitters, tab bars and tab widgets, tool bars,
status bars and the main window."""

from . import _qss
from ._base import Qt, QEnum, QtBase
from ._controls import QFrame, QToolButton
from ._core import QEvent, QTimer, Signal, is_valid
from ._geom import QMargins, QPoint, QRect, QRectF, QSize
from ._gui import QAction, QIcon, QPalette
from ._layout import (
    QBoxLayout, QLAYOUTSIZE_MAX, QLayout, QStackedLayout, QWidgetItem, _Cell, geom_calc, smart_max_size,
    widget_min_size,
)
from ._paint import QColor, QFontMetrics, QLinearGradient, QPainter, QPen, QPixmap
from ._widget import GUI, QApplication, QSizePolicy, QWidget, QWIDGETSIZE_MAX

_H = int(Qt.Horizontal)
_V = int(Qt.Vertical)

# Scroll bar sub-controls, in the order a hit test tries them.
SC_NONE, SC_ADD_LINE, SC_SUB_LINE, SC_ADD_PAGE, SC_SUB_PAGE, SC_FIRST, SC_LAST, SC_SLIDER, SC_GROOVE = (
    0, 1, 2, 4, 8, 16, 32, 64, 128)
_SC_SUB = {SC_ADD_LINE: "add-line", SC_SUB_LINE: "sub-line", SC_ADD_PAGE: "add-page", SC_SUB_PAGE: "sub-page",
           SC_SLIDER: "handle"}

_NO_ACTION, _SINGLE_ADD, _SINGLE_SUB, _PAGE_ADD, _PAGE_SUB, _TO_MIN, _TO_MAX, _MOVE = range(8)

FUSION_SCROLL_EXTENT = 14
FUSION_SLIDER_MIN = 26
REPEAT_THRESHOLD_MS = 500
REPEAT_INTERVAL_MS = 50
MAX_DRAG_DISTANCE = 150


def _div(a, b):
    """Integer division that rounds towards zero, as C++ does."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


_LOOK_PREFIXES = ("background", "border", "margin", "padding", "width", "height", "min-", "max-", "image",
                  "subcontrol")


def _has_look(style):
    """True when a rule changes how a scroll bar looks; a text colour or font alone leaves the native look."""
    return any(name.startswith(_LOOK_PREFIXES) for name in style.names())


def slider_value_from_position(minimum, maximum, position, span, upside_down=False):
    """QStyle::sliderValueFromPosition."""
    rng = maximum - minimum
    if span <= 0 or rng <= 0:
        return minimum
    if rng > 0x7FFFFFFF // 2 or span > 0x7FFFFFFF // 2:
        value = minimum + round(rng * position / span)
    else:
        value = minimum + ((2 * position * rng + span) // (2 * span))
    return maximum - value + minimum if upside_down else value


def slider_position_from_value(minimum, maximum, logical, span, upside_down=False):
    """QStyle::sliderPositionFromValue."""
    if span <= 0 or logical < minimum or maximum <= minimum:
        return 0
    if logical > maximum:
        return span if upside_down else span
    rng = maximum - minimum
    p = logical - minimum
    if rng > 0x7FFFFFFF // 2 or span > 0x7FFFFFFF // 2:
        value = round(p / rng * span)
    else:
        value = (p * span) // rng
    return span - value if upside_down else value


class QAbstractSlider(QWidget):
    valueChanged = Signal(int)
    sliderPressed = Signal()
    sliderMoved = Signal(int)
    sliderReleased = Signal()
    rangeChanged = Signal(int, int)
    actionTriggered = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._min = 0
        self._max = 99
        self._page = 10
        self._single = 1
        self._value = 0
        self._position = 0
        self._tracking = True
        self._pressed = False
        self._block_tracking = False
        self._orientation = Qt.Horizontal
        self._inverted_appearance = False
        self._inverted_controls = False
        self._repeat_action = _NO_ACTION
        self._repeat_timer = None
        self._repeat_time = 0
        self._wheel_offset = 0.0

    # Range and steps

    def minimum(self):
        return self._min

    def maximum(self):
        return self._max

    def setMinimum(self, value):
        self.setRange(value, max(self._max, int(value)))

    def setMaximum(self, value):
        self.setRange(min(self._min, int(value)), value)

    def setRange(self, minimum, maximum):
        old_min, old_max = self._min, self._max
        self._min = int(minimum)
        self._max = max(self._min, int(maximum))
        if old_min != self._min or old_max != self._max:
            self.sliderChange(QAbstractSlider.SliderRangeChange)
            self.rangeChanged.emit(self._min, self._max)
            self.setValue(self._value)

    def singleStep(self):
        return self._single

    def setSingleStep(self, step):
        step = int(step)
        if step != self._single:
            self._single = step
            self.sliderChange(QAbstractSlider.SliderStepsChange)

    def pageStep(self):
        return self._page

    def setPageStep(self, step):
        step = int(step)
        if step != self._page:
            self._page = step
            self.sliderChange(QAbstractSlider.SliderStepsChange)

    def _bound(self, value):
        return max(self._min, min(self._max, value))

    def _safe_add(self, delta):
        return self._bound(self._position + delta)

    def _effective_single(self):
        app = QApplication.instance()
        shift = app is not None and int(app._modifiers) & int(Qt.ShiftModifier)
        return self._single * (10 if shift else 1)

    # Value

    def value(self):
        return self._value

    def setValue(self, value):
        value = self._bound(int(value))
        if self._value == value and self._position == value:
            return
        self._value = value
        if self._position != value:
            self._position = value
            if self._pressed:
                self.sliderMoved.emit(value)
        self.sliderChange(QAbstractSlider.SliderValueChange)
        self.valueChanged.emit(value)

    def sliderPosition(self):
        return self._position

    def setSliderPosition(self, position):
        position = self._bound(int(position))
        if position == self._position:
            return
        self._position = position
        if not self._tracking:
            self.update()
        if self._pressed:
            self.sliderMoved.emit(position)
        if self._tracking and not self._block_tracking:
            self.triggerAction(QAbstractSlider.SliderMove)

    def hasTracking(self):
        return self._tracking

    def setTracking(self, enable):
        self._tracking = bool(enable)

    def isSliderDown(self):
        return self._pressed

    def setSliderDown(self, down):
        down = bool(down)
        changed = self._pressed != down
        self._pressed = down
        if changed:
            if down:
                self.sliderPressed.emit()
            else:
                self.sliderReleased.emit()
        if not down and self._position != self._value:
            self.triggerAction(QAbstractSlider.SliderMove)

    # Look

    def orientation(self):
        return self._orientation

    def setOrientation(self, orientation):
        if int(orientation) == int(self._orientation):
            return
        self._orientation = orientation
        self._orientation_changed()
        self.sliderChange(QAbstractSlider.SliderOrientationChange)
        self.update()
        self.updateGeometry()

    def _orientation_changed(self):
        pass

    def invertedAppearance(self):
        return self._inverted_appearance

    def setInvertedAppearance(self, invert):
        self._inverted_appearance = bool(invert)
        self.update()

    def invertedControls(self):
        return self._inverted_controls

    def setInvertedControls(self, invert):
        self._inverted_controls = bool(invert)

    def sliderChange(self, change):
        self.update()

    # Actions

    def triggerAction(self, action):
        action = int(action)
        self._block_tracking = True
        if action == _SINGLE_ADD:
            self.setSliderPosition(self._safe_add(self._effective_single()))
        elif action == _SINGLE_SUB:
            self.setSliderPosition(self._safe_add(-self._effective_single()))
        elif action == _PAGE_ADD:
            self.setSliderPosition(self._safe_add(self._page))
        elif action == _PAGE_SUB:
            self.setSliderPosition(self._safe_add(-self._page))
        elif action == _TO_MIN:
            self.setSliderPosition(self._min)
        elif action == _TO_MAX:
            self.setSliderPosition(self._max)
        self.actionTriggered.emit(action)
        self._block_tracking = False
        self.setValue(self._position)

    def setRepeatAction(self, action, threshold=REPEAT_THRESHOLD_MS, repeat=REPEAT_INTERVAL_MS):
        action = int(action)
        self._stop_repeat()
        if action == _NO_ACTION:
            return
        self._repeat_action = action
        self._repeat_time = repeat
        if self._repeat_timer is None:
            self._repeat_timer = QTimer()
            self._repeat_timer.setSingleShot(True)
            self._repeat_timer.timeout.connect(self._repeat_fire)
        self._repeat_timer.start(threshold)

    def repeatAction(self):
        return QEnum(self._repeat_action, "", "SliderAction")

    def _stop_repeat(self):
        self._repeat_action = _NO_ACTION
        if self._repeat_timer is not None:
            self._repeat_timer.stop()

    def _repeat_fire(self):
        if self._repeat_action == _NO_ACTION or self._deleted:
            return
        if self._repeat_time:
            self._repeat_timer.start(self._repeat_time)
            self._repeat_time = 0
        else:
            self._repeat_timer.start(REPEAT_INTERVAL_MS)
        self._repeat_step()

    def _repeat_step(self):
        self.triggerAction(self._repeat_action)

    def _delete(self):
        if self._repeat_timer is not None:
            self._repeat_timer.stop()
        super()._delete()

    # Events

    def keyPressEvent(self, event):
        action = _NO_ACTION
        key = int(event.key())
        if key == int(Qt.Key_Left):
            action = _SINGLE_SUB if not self._inverted_appearance else _SINGLE_ADD
        elif key == int(Qt.Key_Right):
            action = _SINGLE_ADD if not self._inverted_appearance else _SINGLE_SUB
        elif key == int(Qt.Key_Up):
            action = _SINGLE_SUB if self._inverted_controls else _SINGLE_ADD
        elif key == int(Qt.Key_Down):
            action = _SINGLE_ADD if self._inverted_controls else _SINGLE_SUB
        elif key == int(Qt.Key_PageUp):
            action = _PAGE_SUB if self._inverted_controls else _PAGE_ADD
        elif key == int(Qt.Key_PageDown):
            action = _PAGE_ADD if self._inverted_controls else _PAGE_SUB
        elif key == int(Qt.Key_Home):
            action = _TO_MIN
        elif key == int(Qt.Key_End):
            action = _TO_MAX
        else:
            event.ignore()
            return
        self.triggerAction(action)

    def wheelEvent(self, event):
        event.ignore()
        angle = event.angleDelta()
        horizontal = angle.x() != 0 and abs(angle.x()) > abs(angle.y())
        delta = angle.x() if horizontal else angle.y()
        if self._scroll_by_delta(horizontal, int(event.modifiers()), delta):
            event.accept()

    def _scroll_by_delta(self, horizontal, modifiers, delta):
        offset = delta / 120
        if modifiers & (int(Qt.ControlModifier) | int(Qt.ShiftModifier)):
            steps = max(-self._page, min(self._page, int(offset * self._page)))
            self._wheel_offset = 0.0
        else:
            scaled = offset * QApplication.wheelScrollLines() * self._effective_single()
            if self._wheel_offset != 0 and offset / self._wheel_offset < 0:
                self._wheel_offset = 0.0
            self._wheel_offset += scaled
            steps = max(-self._page, min(self._page, int(self._wheel_offset)))
            self._wheel_offset -= int(self._wheel_offset)
            if steps == 0:
                return False
        if self._inverted_controls:
            steps = -steps
        before = self._value
        self._position = self._safe_add(steps)
        self.triggerAction(QAbstractSlider.SliderMove)
        if before == self._value:
            self._wheel_offset = 0.0
            return False
        return True

    def changeEvent(self, event):
        if int(event.type()) == int(QEvent.EnabledChange) and not self.isEnabled():
            self._stop_repeat()
        self.update()


class QScrollBar(QAbstractSlider):
    def __init__(self, *args, **kwargs):
        orientation, parent = Qt.Vertical, None
        for arg in args:
            if isinstance(arg, QWidget):
                parent = arg
            elif getattr(arg, "etype", "") == "Orientation":
                orientation = arg
        parent = kwargs.get("parent", parent)
        super().__init__(parent)
        self._orientation = Qt.Horizontal if int(orientation) == _H else Qt.Vertical
        self._inverted_controls = True
        self._pressed_control = SC_NONE
        self._hover_control = SC_NONE
        self._outside = False
        self._click_offset = 0
        self._snap_back = 0
        self._geo = None
        self._mouse_tracking = True
        self._focus_policy = Qt.NoFocus
        policy = QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        if int(orientation) == _V:
            policy.transpose()
        self._policy = policy

    def _orientation_changed(self):
        self._policy = self._policy.transposed()

    def _horizontal(self):
        return int(self._orientation) == _H

    # Style

    def _bar_style(self):
        return self._style("", ("horizontal" if self._horizontal() else "vertical",))

    def _sub_style(self, sub, extra=()):
        orient = "horizontal" if self._horizontal() else "vertical"
        return self._style(sub, (orient,) + tuple(extra))

    def _metrics(self):
        """(styled, extent, slider minimum, sub-line length, add-line length, bar insets) from the style sheets."""
        cache = self._qss_cache
        found = self.__dict__.get("_metric_cache")
        if found is not None and found[0] is cache and found[1] == self._horizontal():
            return found[2]
        horizontal = self._horizontal()
        bar = self._bar_style()
        subs = {name: self._sub_style(name) for name in ("handle", "add-line", "sub-line", "add-page", "sub-page")}
        styled = _has_look(bar) or any(_has_look(s) for s in subs.values())
        if not styled:
            metrics = (False, FUSION_SCROLL_EXTENT, FUSION_SLIDER_MIN, FUSION_SCROLL_EXTENT, FUSION_SCROLL_EXTENT,
                       (0, 0, 0, 0))
        else:
            width = bar.length("height" if horizontal else "width")
            extent = int(width) if width is not None else FUSION_SCROLL_EXTENT
            least = subs["handle"].length("min-width" if horizontal else "min-height")
            slider_min = int(least) if least is not None else FUSION_SLIDER_MIN
            lines = []
            for name in ("sub-line", "add-line"):
                length = subs[name].length("width" if horizontal else "height")
                lines.append(int(length) if length is not None else extent)
            insets = tuple(int(v) for v in bar.insets())
            metrics = (True, extent, slider_min, lines[0], lines[1], insets)
        self._metric_cache = (cache, horizontal, metrics)
        self._geo = None
        return metrics

    def sizeHint(self):
        styled, extent, slider_min, _, _, insets = self._metrics()
        if self._horizontal():
            size = QSize(extent * 2 + slider_min, extent)
        else:
            size = QSize(extent, extent * 2 + slider_min)
        t, r, b, l = insets
        return QSize(size.width() + l + r, size.height() + t + b)

    # Sub-control geometry (the QCommonStyle algorithm, with the line lengths of a style sheet)

    def _geometry(self):
        styled, extent, slider_min, sub_len, add_len, insets = self._metrics()
        key = (self._w, self._h, self._min, self._max, self._page, self._position, self._inverted_appearance,
               self._horizontal())
        geo = self._geo
        if geo is not None and geo[0] == key:
            return geo[1]
        horizontal = self._horizontal()
        t, r, b, l = insets
        x0, y0 = l, t
        width, height = max(0, self._w - l - r), max(0, self._h - t - b)
        total = width if horizontal else height
        cross = height if horizontal else width
        if styled:
            sub_len, add_len = min(sub_len, total), min(add_len, total)
        else:
            sub_len = add_len = min(total // 2, extent)
        maxlen = total - sub_len - add_len
        if self._max != self._min:
            rng = self._max - self._min
            length = (self._page * maxlen) // (rng + self._page) if rng + self._page else maxlen
            if length < slider_min or rng > 0x7FFFFFFF // 2:
                length = slider_min
            length = min(length, maxlen)
        else:
            length = maxlen
        length = max(0, length)
        upside_down = self._inverted_appearance
        start = sub_len + slider_position_from_value(self._min, self._max, self._position, maxlen - length,
                                                     upside_down)

        def rect(a, size):
            if horizontal:
                return QRect(x0 + a, y0, size, cross)
            return QRect(x0, y0 + a, cross, size)

        rects = {
            SC_SUB_LINE: rect(0, sub_len),
            SC_ADD_LINE: rect(total - add_len, add_len),
            SC_SUB_PAGE: rect(sub_len, start - sub_len),
            SC_ADD_PAGE: rect(start + length, maxlen - (start - sub_len) - length),
            SC_SLIDER: rect(start, length),
            SC_GROOVE: rect(sub_len, maxlen),
        }
        self._geo = (key, rects)
        return rects

    def subControlRect(self, control):
        return QRect(self._geometry().get(int(control), QRect()))

    def _control_at(self, point):
        rects = self._geometry()
        for control in (SC_ADD_LINE, SC_SUB_LINE, SC_ADD_PAGE, SC_SUB_PAGE, SC_SLIDER, SC_GROOVE):
            rect = rects[control]
            if rect.isValid() and rect.contains(point):
                return control
        return SC_NONE

    def _pick(self, point):
        return point.x() if self._horizontal() else point.y()

    def _position_to_value(self, pixel):
        rects = self._geometry()
        slider = rects[SC_SLIDER]
        groove = rects[SC_GROOVE]
        horizontal = self._horizontal()
        length = slider.width() if horizontal else slider.height()
        start = groove.x() if horizontal else groove.y()
        span = (groove.width() if horizontal else groove.height()) - length
        upside_down = self._inverted_appearance
        return slider_value_from_position(self._min, self._max, pixel - start, span, upside_down)

    # Painting

    def paintEvent(self, event):
        painter = QPainter(self)
        active = self._pressed_control or self._hover_control
        hover = self in GUI.hover
        if self._metrics()[0]:
            self._paint_styled(painter, active, hover)
        else:
            _paint_fusion_bar(painter, self, active, hover)

    def _paint_styled(self, painter, active, hover):
        rect = QRect(0, 0, self._w, self._h)
        _qss.draw_box(painter, rect, self._bar_style())
        rects = self._geometry()
        for control in (SC_SUB_PAGE, SC_ADD_PAGE, SC_SUB_LINE, SC_ADD_LINE, SC_SLIDER):
            extra = []
            if active == control:
                if hover:
                    extra.append("hover")
                if self._pressed_control == control and not self._outside:
                    extra.append("pressed")
            style = self._sub_style(_SC_SUB[control], extra)
            if style.is_empty() or not rects[control].isValid():
                continue
            if control == SC_SLIDER and self._max == self._min:
                continue
            _qss.draw_box(painter, rects[control], style)

    # Mouse

    def mousePressEvent(self, event):
        self._stop_repeat()
        button = int(event.button())
        if self._max == self._min or button != int(Qt.LeftButton):
            event.ignore()
            return
        point = event.position().toPoint()
        self._pressed_control = self._control_at(point)
        self._outside = False
        slider = self._geometry()[SC_SLIDER]
        if self._pressed_control == SC_SLIDER:
            self._click_offset = self._pick(point) - (slider.x() if self._horizontal() else slider.y())
            self.setSliderDown(True)
            self._snap_back = self._position
        else:
            self._activate(self._pressed_control, REPEAT_THRESHOLD_MS)
        self.update()

    def _activate(self, control, threshold):
        action = {SC_ADD_PAGE: _PAGE_ADD, SC_SUB_PAGE: _PAGE_SUB, SC_ADD_LINE: _SINGLE_ADD,
                  SC_SUB_LINE: _SINGLE_SUB, SC_FIRST: _TO_MIN, SC_LAST: _TO_MAX}.get(control, _NO_ACTION)
        if action:
            self.setRepeatAction(action, threshold)
            self.triggerAction(action)

    def _repeat_step(self):
        action = self._repeat_action
        if action in (_PAGE_ADD, _PAGE_SUB):
            # A page step stops where the slider reaches the pointer.
            step = self._page if action == _PAGE_ADD else -self._page
            target = self._safe_add(step)
            point = self.mapFromGlobal(QApplication.instance()._mouse_pos)
            slider = self._geometry()[SC_SLIDER]
            ahead = self._pick(point) >= (slider.x() if self._horizontal() else slider.y()) + (
                slider.width() if self._horizontal() else slider.height())
            behind = self._pick(point) < (slider.x() if self._horizontal() else slider.y())
            if (action == _PAGE_ADD and not ahead) or (action == _PAGE_SUB and not behind):
                self._stop_repeat()
                return
            del target
        self.triggerAction(action)

    def mouseMoveEvent(self, event):
        point = event.position().toPoint()
        buttons = int(event.buttons())
        if not self._pressed_control or not buttons & int(Qt.LeftButton):
            self._update_hover(point)
            return
        if self._pressed_control == SC_SLIDER:
            position = self._position_to_value(self._pick(point) - self._click_offset)
            rect = QRect(0, 0, self._w, self._h).adjusted(-MAX_DRAG_DISTANCE, -MAX_DRAG_DISTANCE, MAX_DRAG_DISTANCE,
                                                            MAX_DRAG_DISTANCE)
            if not rect.contains(point):
                position = self._snap_back
            self.setSliderPosition(position)
            return
        over = self._control_at(point)
        if over != self._pressed_control:
            if not self._outside:
                self._stop_repeat()
            self._outside = True
            self.update()
        elif self._outside:
            self._outside = False
            self._activate(self._pressed_control, 0)
            self.update()

    def mouseReleaseEvent(self, event):
        if not self._pressed_control:
            return
        if int(event.buttons()) & ~int(event.button()):
            return
        control = self._pressed_control
        self._pressed_control = SC_NONE
        self._outside = False
        self._stop_repeat()
        if control == SC_SLIDER:
            self.setSliderDown(False)
        self._update_hover(event.position().toPoint())
        self.update()

    def _update_hover(self, point):
        control = self._control_at(point) if self in GUI.hover or self._rect_has(point) else SC_NONE
        if control != self._hover_control:
            self._hover_control = control
            self.update()

    def _rect_has(self, point):
        return 0 <= point.x() < self._w and 0 <= point.y() < self._h

    def enterEvent(self, event):
        self._update_hover(event.position().toPoint())

    def leaveEvent(self, event):
        if self._hover_control:
            self._hover_control = SC_NONE
            self.update()

    def contextMenuEvent(self, event):
        event.ignore()

    def sliderChange(self, change):
        self._geo = None
        super().sliderChange(change)

    def _set_geometry(self, x, y, w, h):
        super()._set_geometry(x, y, w, h)
        self._geo = None

    def isVisibleToParent(self):
        return not self._hidden


# The Fusion look of a scroll bar that no style sheet touches.

def _fusion_button_color(palette):
    base = palette.color(QPalette.Button)
    gray = (base.red() * 11 + base.green() * 16 + base.blue() * 5) // 32
    color = base.lighter(100 + max(1, (180 - gray) // 6))
    color.setHsv(color.hue(), int(color.saturation() * 0.75), color.value())
    return color


def _paint_fusion_bar(painter, bar, active, hover):
    """A scroll bar as the Fusion style draws it: every shape half a pixel in, with smooth edges."""
    palette = bar.palette()
    horizontal = bar._horizontal()
    rects = bar._geometry()
    outline = QColor(palette.color(QPalette.Window).darker(140))
    outline.setAlpha(180)
    edge = QColor(outline)
    edge.setAlpha(40)
    contrast = QColor(255, 255, 255, 30)
    button = _fusion_button_color(palette)
    light = button.lighter(118)
    rect = QRect(0, 0, bar._w, bar._h)
    slider, groove = rects[SC_SLIDER], rects[SC_GROOVE]

    def across(box, stops):
        if horizontal:
            gradient = QLinearGradient(box.center().x(), box.top(), box.center().x(), box.bottom())
        else:
            gradient = QLinearGradient(box.left(), box.center().y(), box.right(), box.center().y())
        for at, color in stops:
            gradient.setColorAt(at, color)
        return gradient

    plain = across(slider, ((0, button.lighter(108)), (1, button)))
    lit = across(slider, ((0, light.darker(102)), (1, button.lighter(102))))
    pressed = QColor(*((a * 40) // 100 + (b * 60) // 100 for a, b in
                       ((light.red(), button.red()), (light.green(), button.green()), (light.blue(), button.blue()))))
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.translate(0.5, 0.5)
    dark, mid = button.darker(107), button.darker(105)
    painter.fillRect(rect, across(rect, ((0, dark), (0.1, mid), (0.9, mid), (1, dark))))
    painter.setPen(QPen(outline))
    painter.drawLine(rect.topLeft(), rect.topRight() if horizontal else rect.bottomLeft())
    painter.setPen(QPen(edge))
    painter.setBrush(Qt.NoBrush)
    painter.drawRect(groove.adjusted(0 if horizontal else 1, 1 if horizontal else 0, -1, -1))
    painter.setPen(QPen(outline))
    if bar._pressed_control == SC_SLIDER:
        painter.setBrush(pressed)
    elif hover and active == SC_SLIDER:
        painter.setBrush(lit)
    else:
        painter.setBrush(plain)
    painter.drawRect(slider.adjusted(-1 if horizontal else 0, 0 if horizontal else -1, 0 if horizontal else -1,
                                     -1 if horizontal else 0))
    painter.setPen(QPen(contrast))
    painter.drawRect(slider.adjusted(0 if horizontal else 1, 1 if horizontal else 0, -1, -1))
    arrow = QColor(palette.color(QPalette.WindowText))
    arrow.setAlpha(160)
    for control in (SC_SUB_LINE, SC_ADD_LINE):
        line = rects[control]
        if not line.isValid():
            continue
        painter.setPen(QPen(outline))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(line)
        if active == control and bar._pressed_control == control and not bar._outside:
            painter.setBrush(button)
        elif active == control:
            painter.setBrush(lit)
        else:
            painter.setBrush(plain)
        painter.setPen(QPen(contrast))
        painter.drawRect(line.adjusted(1, 1, -1, -1))
        _paint_arrow(painter, line, arrow, horizontal, control == SC_SUB_LINE)
    painter.restore()


def _paint_arrow(painter, rect, color, horizontal, back):
    """The triangle of a Fusion arrow in the middle of `rect`: 8 by 4, or as much as the rectangle has room for."""
    from ._geom import QPointF
    size = min(8, rect.width(), rect.height())
    long, short = float(size), float(8 * size // 14)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    if horizontal:
        left, top = rect.x() + (rect.width() - short) / 2.0, rect.y() + (rect.height() - long) / 2.0
        tip, flat = (left, left + short) if back else (left + short, left)
        points = [QPointF(flat, top), QPointF(flat, top + long), QPointF(tip, top + long / 2.0)]
    else:
        left, top = rect.x() + (rect.width() - long) / 2.0, rect.y() + (rect.height() - short) / 2.0
        tip, flat = (top, top + short) if back else (top + short, top)
        points = [QPointF(left, flat), QPointF(left + long, flat), QPointF(left + long / 2.0, tip)]
    painter.drawPolygon(points)



# Scroll areas

_SB_AS_NEEDED, _SB_ALWAYS_OFF, _SB_ALWAYS_ON = 0, 1, 2
_VIEWPORT_FORWARD = frozenset(("Resize", "Paint", "MouseButtonPress", "MouseButtonRelease", "MouseButtonDblClick",
                               "MouseMove", "ContextMenu", "Wheel", "Drop", "DragEnter", "DragMove", "DragLeave"))


def _pair(size):
    return size.width(), size.height()


def _event_name(event):
    return getattr(event.type(), "name", None) or str(event.type())


class QAbstractScrollArea(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_hpolicy = Qt.ScrollBarAsNeeded
        self._q_vpolicy = Qt.ScrollBarAsNeeded
        self._q_vp_margins = (0, 0, 0, 0)
        self._q_corner = None
        self._q_adjust = QAbstractScrollArea.AdjustIgnored
        self._q_xoffset = 0
        self._q_yoffset = 0
        self._q_pending_bars = False
        self._q_in_layout = False
        self._q_hbar = self._q_make_bar(Qt.Horizontal)
        self._q_vbar = self._q_make_bar(Qt.Vertical)
        self._q_hcont = self._q_make_container(self._q_hbar, QBoxLayout.LeftToRight, "qt_scrollarea_hcontainer")
        self._q_vcont = self._q_make_container(self._q_vbar, QBoxLayout.TopToBottom, "qt_scrollarea_vcontainer")
        self._q_viewport = None
        self._q_set_viewport(QWidget(self))
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Sunken)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._q_layout_children()

    # Parts

    def _q_make_bar(self, orientation):
        bar = QScrollBar(orientation, self)
        bar.setRange(0, 0)
        bar.setCursor(Qt.ArrowCursor)
        self._q_wire_bar(bar, orientation)
        return bar

    def _q_wire_bar(self, bar, orientation):
        slide = self._q_hslide if int(orientation) == _H else self._q_vslide
        bar.valueChanged.connect(slide)
        bar.rangeChanged.connect(self._q_range_changed)

    def _q_make_container(self, bar, direction, name):
        container = QWidget(self)
        container.setObjectName(name)
        layout = QBoxLayout(direction, container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.setSizeConstraint(QBoxLayout.SetMaximumSize)
        container.hide()
        return container

    def _q_set_viewport(self, widget):
        old = self._q_viewport
        if old is not None:
            old.removeEventFilter(self)
            old.setParent(None)
            old.deleteLater()
        self._q_viewport = widget
        widget.setParent(self)
        widget.setObjectName("qt_scrollarea_viewport")
        widget.setBackgroundRole(QPalette.Base)
        widget.setAutoFillBackground(True)
        widget.setFocusProxy(self)
        widget.setMouseTracking(self._mouse_tracking)
        widget.installEventFilter(self)
        if old is not None:
            self._q_layout_children()
            widget.setVisible(True)

    def viewport(self):
        return self._q_viewport

    def setViewport(self, widget):
        if widget is not None and widget is not self._q_viewport:
            self._q_set_viewport(widget)

    def horizontalScrollBar(self):
        return self._q_hbar

    def verticalScrollBar(self):
        return self._q_vbar

    def _q_replace_bar(self, bar, orientation):
        old = self._q_hbar if int(orientation) == _H else self._q_vbar
        container = self._q_hcont if int(orientation) == _H else self._q_vcont
        if bar is None or bar is old:
            return
        self._q_wire_bar(bar, orientation)
        container.layout().removeWidget(old)
        container.layout().addWidget(bar)
        old.setParent(None)
        old.deleteLater()
        if int(orientation) == _H:
            self._q_hbar = bar
        else:
            self._q_vbar = bar
        bar.setVisible(True)
        self._q_layout_children()

    def setHorizontalScrollBar(self, bar):
        self._q_replace_bar(bar, Qt.Horizontal)

    def setVerticalScrollBar(self, bar):
        self._q_replace_bar(bar, Qt.Vertical)

    # Policy and margins

    def horizontalScrollBarPolicy(self):
        return self._q_hpolicy

    def setHorizontalScrollBarPolicy(self, policy):
        old = int(self._q_hpolicy)
        self._q_hpolicy = policy
        if self.isVisible():
            self._q_layout_children()
        if old != int(policy) and (old == _SB_ALWAYS_OFF or int(policy) == _SB_ALWAYS_OFF):
            self.updateGeometry()

    def verticalScrollBarPolicy(self):
        return self._q_vpolicy

    def setVerticalScrollBarPolicy(self, policy):
        old = int(self._q_vpolicy)
        self._q_vpolicy = policy
        if self.isVisible():
            self._q_layout_children()
        if old != int(policy) and (old == _SB_ALWAYS_OFF or int(policy) == _SB_ALWAYS_OFF):
            self.updateGeometry()

    def setViewportMargins(self, *args):
        if len(args) == 1:
            m = args[0]
            args = (m.left(), m.top(), m.right(), m.bottom())
        self._q_vp_margins = tuple(int(v) for v in args)
        self._q_layout_children()

    def viewportMargins(self):
        return QMargins(*self._q_vp_margins)

    def cornerWidget(self):
        return self._q_corner

    def setCornerWidget(self, widget):
        old = self._q_corner
        if old is widget:
            return
        self._q_corner = widget
        if old is not None:
            old.setParent(None)
            old.deleteLater()
        if widget is not None:
            widget.setParent(self)
        self._q_layout_children()

    def sizeAdjustPolicy(self):
        return self._q_adjust

    def setSizeAdjustPolicy(self, policy):
        if int(policy) != int(self._q_adjust):
            self._q_adjust = policy
            self.updateGeometry()

    def setMouseTracking(self, on):
        super().setMouseTracking(on)
        if self._q_viewport is not None:
            self._q_viewport.setMouseTracking(on)

    def setAcceptDrops(self, on):
        if self._q_viewport is not None:
            self._q_viewport.setAcceptDrops(on)
        super().setAcceptDrops(False)

    def acceptDrops(self):
        return self._q_viewport.acceptDrops()

    # Layout of the children

    def _q_layout_children(self):
        need_h = need_v = False
        need_h, need_v = self._q_layout_helper(need_h, need_v)
        # One bar that appears can take room the other one needed, so the pair is measured again.
        if need_h != need_v:
            self._q_layout_helper(need_h, need_v)

    def _q_layout_helper(self, need_h, need_v):
        hbar, vbar = self._q_hbar, self._q_vbar
        hp, vp = int(self._q_hpolicy), int(self._q_vpolicy)
        need_h = need_h or (hp != _SB_ALWAYS_OFF and (hp == _SB_ALWAYS_ON or (
            hbar.minimum() < hbar.maximum() and not hbar.sizeHint().isEmpty())))
        need_v = need_v or (vp != _SB_ALWAYS_OFF and (vp == _SB_ALWAYS_ON or (
            vbar.minimum() < vbar.maximum() and not vbar.sizeHint().isEmpty())))
        hh = hbar.sizeHint().height() if need_h else 0
        vw = vbar.sizeHint().width() if need_v else 0
        controls = self.contentsRect()
        viewport = QRect(controls.left(), controls.top(), max(0, controls.width() - vw),
                         max(0, controls.height() - hh))
        if need_h:
            self._q_hcont.setGeometry(QRect(controls.left(), viewport.bottom() + 1, viewport.width(),
                                            controls.bottom() - viewport.bottom()))
            self._q_hcont.raise_()
        if need_v:
            self._q_vcont.setGeometry(QRect(viewport.right() + 1, controls.top(), controls.right() - viewport.right(),
                                            viewport.height()))
            self._q_vcont.raise_()
        corner = self._q_corner
        if corner is not None:
            corner.setGeometry(QRect(viewport.right() + 1, viewport.bottom() + 1, vw, hh))
            corner.setVisible(need_h and need_v)
        self._q_hcont.setVisible(need_h)
        self._q_vcont.setVisible(need_v)
        l, t, r, b = self._q_vp_margins
        viewport.adjust(l, t, -r, -b)
        self._q_viewport.setGeometry(viewport)
        return need_h, need_v

    def _q_range_changed(self, *args):
        if self._q_pending_bars:
            return
        self._q_pending_bars = True
        QTimer.singleShot(0, self, self._q_show_or_hide_bars)

    def _q_show_or_hide_bars(self):
        self._q_pending_bars = False
        self._q_layout_children()

    def _q_hslide(self, value):
        dx = self._q_xoffset - value
        self._q_xoffset = value
        if dx:
            self.scrollContentsBy(dx, 0)

    def _q_vslide(self, value):
        dy = self._q_yoffset - value
        self._q_yoffset = value
        if dy:
            self.scrollContentsBy(0, dy)

    def scrollContentsBy(self, dx, dy):
        self._q_viewport.update()

    def _margins_changed(self):
        super()._margins_changed()
        if self.__dict__.get("_q_viewport") is not None:
            self._q_layout_children()

    # Sizes

    def maximumViewportSize(self):
        f = 2 * self._q_frame_width()
        l, t, r, b = self._q_vp_margins
        width, height = self._w - f - l - r, self._h - f - t - b
        if int(self._q_vpolicy) == _SB_ALWAYS_ON:
            width -= self._q_vbar.sizeHint().width()
        if int(self._q_hpolicy) == _SB_ALWAYS_ON:
            height -= self._q_hbar.sizeHint().height()
        return QSize(width, height)

    def minimumSizeHint(self):
        extra = 2 * self._q_frame_width()
        return QSize(self._q_hcont.sizeHint().width() + self._q_vbar.sizeHint().width() + extra,
                     self._q_vcont.sizeHint().height() + self._q_hbar.sizeHint().height() + extra)

    def viewportSizeHint(self):
        return self._q_viewport.sizeHint()

    def sizeHint(self):
        if int(self._q_adjust) == int(QAbstractScrollArea.AdjustIgnored):
            return QSize(256, 192)
        hint = self.viewportSizeHint()
        f = 2 * self._q_frame_width()
        width, height = hint.width() + f, hint.height() + f
        if int(self._q_vpolicy) != _SB_ALWAYS_OFF:
            width += self._q_vbar.sizeHint().width()
        if int(self._q_hpolicy) != _SB_ALWAYS_OFF:
            height += self._q_hbar.sizeHint().height()
        l, t, r, b = self._q_vp_margins
        return QSize(width + l + r, height + t + b)

    # Events

    def event(self, event):
        name = _event_name(event)
        if name == "Resize":
            if not self._q_in_layout:
                self._q_in_layout = True
                try:
                    self._q_layout_children()
                finally:
                    self._q_in_layout = False
            return False
        if name == "Paint":
            QFrame.paintEvent(self, event)
            return True
        if name in ("StyleChange", "LayoutRequest", "LayoutDirectionChange"):
            self._q_layout_children()
        return super().event(event)

    def eventFilter(self, obj, event):
        if obj is self._q_viewport:
            return self.viewportEvent(event)
        return False

    def viewportEvent(self, event):
        name = _event_name(event)
        if name == "ContextMenu":
            return self._q_viewport_context(event)
        if name == "Paint":
            self.paintEvent(event)
            return True
        if name in _VIEWPORT_FORWARD:
            return QWidget.event(self, event)
        if name == "LayoutRequest":
            return self.event(event)
        return False

    def _q_viewport_context(self, event):
        policy = getattr(self._context_policy, "name", "DefaultContextMenu")
        if policy == "CustomContextMenu":
            self.customContextMenuRequested.emit(event.pos())
            event.accept()
            return True
        if policy == "ActionsContextMenu":
            self._show_actions_menu(event.globalPos())
            event.accept()
            return True
        if policy in ("PreventContextMenu", "NoContextMenu"):
            event.ignore()
            return True
        return QWidget.event(self, event)

    def paintEvent(self, event):
        pass

    def wheelEvent(self, event):
        angle = event.angleDelta()
        bar = self._q_hbar if abs(angle.x()) > abs(angle.y()) else self._q_vbar
        GUI.send(bar, event)

    def keyPressEvent(self, event):
        key = int(event.key())
        action = {int(Qt.Key_PageUp): (self._q_vbar, QAbstractSlider.SliderPageStepSub),
                  int(Qt.Key_PageDown): (self._q_vbar, QAbstractSlider.SliderPageStepAdd),
                  int(Qt.Key_Up): (self._q_vbar, QAbstractSlider.SliderSingleStepSub),
                  int(Qt.Key_Down): (self._q_vbar, QAbstractSlider.SliderSingleStepAdd),
                  int(Qt.Key_Left): (self._q_hbar, QAbstractSlider.SliderSingleStepSub),
                  int(Qt.Key_Right): (self._q_hbar, QAbstractSlider.SliderSingleStepAdd)}.get(key)
        if action is None:
            event.ignore()
            return
        action[0].triggerAction(action[1])

    def contextMenuEvent(self, event):
        event.ignore()

    def mousePressEvent(self, event):
        event.ignore()

    def mouseReleaseEvent(self, event):
        event.ignore()

    def mouseDoubleClickEvent(self, event):
        event.ignore()

    def mouseMoveEvent(self, event):
        event.ignore()


class QScrollArea(QAbstractScrollArea):
    def __init__(self, parent=None):
        self._q_widget = None
        self._q_resizable = False
        self._q_align = Qt.AlignLeft | Qt.AlignTop
        self._q_widget_size = None
        super().__init__(parent)
        self._q_viewport.setBackgroundRole(QPalette.NoRole)
        self._q_hbar.setSingleStep(20)
        self._q_vbar.setSingleStep(20)
        self._q_layout_children()

    def widget(self):
        return self._q_widget

    def setWidget(self, widget):
        if widget is None or widget is self._q_widget:
            return
        old = self._q_widget
        if old is not None:
            old.removeEventFilter(self)
            old.setParent(None)
            old.deleteLater()
        self._q_widget = None
        self._q_hbar.setValue(0)
        self._q_vbar.setValue(0)
        if widget.parentWidget() is not self._q_viewport:
            widget.setParent(self._q_viewport)
        if not widget._sized:
            widget.resize(widget.sizeHint())
        self._q_widget = widget
        widget.setAutoFillBackground(True)
        widget.installEventFilter(self)
        self._q_widget_size = None
        self._q_update_bars()
        widget.show()

    def takeWidget(self):
        widget = self._q_widget
        self._q_widget = None
        if widget is not None:
            widget.removeEventFilter(self)
            widget.setParent(None)
        return widget

    def widgetResizable(self):
        return self._q_resizable

    def setWidgetResizable(self, resizable):
        self._q_resizable = bool(resizable)
        self.updateGeometry()
        self._q_update_bars()

    def alignment(self):
        return self._q_align

    def setAlignment(self, alignment):
        self._q_align = alignment
        if self._q_widget is not None:
            self._q_update_bars()

    def _q_update_bars(self):
        widget = self._q_widget
        if widget is None:
            return
        p = self._q_viewport.size()
        m = self.maximumViewportSize()
        least = widget_min_size(widget)
        most = smart_max_size(widget.sizeHint(), widget.minimumSize(), widget.maximumSize(), widget._policy, 0)
        layout = widget.layout()
        if self._q_resizable:
            hfw = layout.hasHeightForWidth() if layout is not None else widget._policy._hfw
            if hfw:
                fit = p.expandedTo(least).boundedTo(most)
                h = widget.heightForWidth(fit.width())
                least = QSize(fit.width(), max(fit.height(), h))
        mt = (m.width(), m.height())
        if self._q_resizable:
            no_bars = _pair(m.expandedTo(least)) == mt and _pair(m.boundedTo(most)) == mt
        else:
            no_bars = _pair(m.expandedTo(widget.size())) == mt
        if no_bars:
            p = m
        if self._q_resizable:
            widget.resize(p.expandedTo(least).boundedTo(most))
        v = widget.size()
        self._q_hbar.setRange(0, v.width() - p.width())
        self._q_hbar.setPageStep(p.width())
        self._q_vbar.setRange(0, v.height() - p.height())
        self._q_vbar.setPageStep(p.height())
        self._q_update_position()

    def _q_update_position(self):
        widget = self._q_widget
        if widget is None:
            return
        view = self._q_viewport
        align = int(self._q_align)
        x, y = -self._q_hbar.value(), -self._q_vbar.value()
        w, h = widget.width(), widget.height()
        ax, ay = x, y
        if w < view.width():
            if align & int(Qt.AlignRight):
                ax = view.width() - w
            elif align & int(Qt.AlignHCenter):
                ax = (view.width() - w) // 2
            else:
                ax = 0
        if h < view.height():
            if align & int(Qt.AlignBottom):
                ay = view.height() - h
            elif align & int(Qt.AlignVCenter):
                ay = (view.height() - h) // 2
            else:
                ay = 0
        widget.move(ax, ay)

    def scrollContentsBy(self, dx, dy):
        self._q_update_position()

    def event(self, event):
        if _event_name(event) in ("StyleChange", "LayoutRequest"):
            self._q_update_bars()
        return super().event(event)

    def eventFilter(self, obj, event):
        if obj is self._q_widget and _event_name(event) == "Resize":
            self._q_update_bars()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        self._q_update_bars()

    def sizeHint(self):
        f = 2 * self._q_frame_width()
        width = height = f
        h = self.fontMetrics().height()
        if self._q_widget is not None:
            if self._q_widget_size is None:
                widget = self._q_widget
                self._q_widget_size = widget.sizeHint() if self._q_resizable else widget.size()
            width += self._q_widget_size.width()
            height += self._q_widget_size.height()
        else:
            width += 12 * h
            height += 8 * h
        if int(self._q_vpolicy) == _SB_ALWAYS_ON:
            width += self._q_vbar.sizeHint().width()
        if int(self._q_hpolicy) == _SB_ALWAYS_ON:
            height += self._q_hbar.sizeHint().height()
        return QSize(min(width, 36 * h), min(height, 24 * h))

    def ensureVisible(self, x, y, xmargin=50, ymargin=50):
        hbar, vbar, view = self._q_hbar, self._q_vbar, self._q_viewport
        if x - xmargin < hbar.value():
            hbar.setValue(max(0, x - xmargin))
        elif x > hbar.value() + view.width() - xmargin:
            hbar.setValue(min(x - view.width() + xmargin, hbar.maximum()))
        if y - ymargin < vbar.value():
            vbar.setValue(max(0, y - ymargin))
        elif y > vbar.value() + view.height() - ymargin:
            vbar.setValue(min(y - view.height() + ymargin, vbar.maximum()))

    def ensureWidgetVisible(self, child, xmargin=50, ymargin=50):
        widget = self._q_widget
        if widget is None or not widget.isAncestorOf(child):
            return
        origin = child.mapTo(widget, QPoint(0, 0))
        focus = QRect(origin.x(), origin.y(), child.width(), child.height())
        focus = focus.adjusted(-xmargin, -ymargin, xmargin, ymargin)
        view = self._q_viewport
        visible = QRect(-widget.x(), -widget.y(), view.width(), view.height())
        if visible.contains(focus):
            return
        hbar, vbar = self._q_hbar, self._q_vbar
        if focus.width() > visible.width():
            hbar.setValue(focus.left())
        elif focus.right() > visible.right():
            hbar.setValue(focus.right() - view.width())
        elif focus.left() < visible.left():
            hbar.setValue(focus.left())
        if focus.height() > visible.height():
            vbar.setValue(focus.top())
        elif focus.bottom() > visible.bottom():
            vbar.setValue(focus.bottom() - view.height())
        elif focus.top() < visible.top():
            vbar.setValue(focus.top())




# Stacked widgets

class QStackedWidget(QFrame):
    currentChanged = Signal(int)
    widgetRemoved = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QStackedLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.currentChanged.connect(self.currentChanged.emit)
        layout.widgetRemoved.connect(self.widgetRemoved.emit)

    def addWidget(self, widget):
        return self._q_layout.addWidget(widget)

    def insertWidget(self, index, widget):
        return self._q_layout.insertWidget(index, widget)

    def removeWidget(self, widget):
        self._q_layout.removeWidget(widget)

    def currentIndex(self):
        return self._q_layout.currentIndex()

    def setCurrentIndex(self, index):
        self._q_layout.setCurrentIndex(index)

    def currentWidget(self):
        return self._q_layout.currentWidget()

    def setCurrentWidget(self, widget):
        self._q_layout.setCurrentWidget(widget)

    def indexOf(self, widget):
        return self._q_layout.indexOf(widget)

    def widget(self, index):
        return self._q_layout.widget(index)

    def count(self):
        return self._q_layout.count()


# Splitters

def _smart_max(widget):
    return smart_max_size(widget.sizeHint(), widget.minimumSize(), widget.maximumSize(), widget._policy, 0)


class _SplitterItem:
    """What a splitter keeps for each child: the widget, the handle before it, and where it was last put."""

    __slots__ = ("rect", "sizer", "collapsed", "collapsible", "widget", "handle")

    def __init__(self, widget, handle):
        self.rect = QRect()
        self.sizer = -1
        self.collapsed = False
        self.collapsible = -1
        self.widget = widget
        self.handle = handle


class QSplitterHandle(QWidget):
    # A handle narrower than this is made wider on both sides, so that it can still be grabbed.
    GRAB_WIDTH = 5

    def __init__(self, orientation, parent):
        super().__init__(parent)
        self._q_orientation = orientation
        self._q_offset = 0
        self._q_pressed = False
        self.setCursor(Qt.SplitHCursor if int(orientation) == _H else Qt.SplitVCursor)

    def orientation(self):
        return self._q_orientation

    def setOrientation(self, orientation):
        self._q_orientation = orientation
        self.setCursor(Qt.SplitHCursor if int(orientation) == _H else Qt.SplitVCursor)

    def opaqueResize(self):
        return self._parent.opaqueResize()

    def splitter(self):
        return self._parent

    def _q_style(self, vertical, extra=()):
        state = "vertical" if vertical else "horizontal"
        return self._parent._style("handle", (state,) + tuple(extra))

    def sizeHint(self):
        # The size is asked with no orientation set on the option, so a style sheet answers as for a vertical bar.
        hw = self._parent.handleWidth()
        style = self._q_style(True)
        if _declares_box(style):
            t, r, b, l = (int(round(v)) for v in style.insets())
            return QSize(hw + l + r, hw + t + b)
        return QSize(hw, hw)

    def paintEvent(self, event):
        painter = QPainter(self)
        extra = []
        if self in GUI.hover:
            extra.append("hover")
        if self._q_pressed:
            extra.append("pressed")
        style = self._q_style(int(self._q_orientation) == _V, extra)
        if not style.is_empty():
            _qss.draw_box(painter, self.contentsRect(), style)

    def _q_fit_margins(self):
        # A thin handle is wider than it looks, so that it can be grabbed. Only its middle is drawn.
        margin = max(0, (self.GRAB_WIDTH - self._parent.handleWidth()) // 2)
        if int(self._q_orientation) == _H:
            self.setContentsMargins(margin, 0, margin, 0)
        else:
            self.setContentsMargins(0, margin, 0, margin)

    def resizeEvent(self, event):
        self._q_fit_margins()
        super().resizeEvent(event)

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def mousePressEvent(self, event):
        if int(event.button()) == int(Qt.LeftButton):
            point = event.position()
            self._q_offset = int(point.x() if int(self._q_orientation) == _H else point.y())
            self._q_pressed = True
            self.update()

    def mouseMoveEvent(self, event):
        if not int(event.buttons()) & int(Qt.LeftButton):
            return
        point = self._parent.mapFromGlobal(event.globalPosition().toPoint())
        pos = (point.x() if int(self._q_orientation) == _H else point.y()) - self._q_offset
        self.moveSplitter(pos)

    def mouseReleaseEvent(self, event):
        if int(event.button()) == int(Qt.LeftButton):
            self._q_pressed = False
            self.update()

    def moveSplitter(self, pos):
        self._parent.moveSplitter(pos, self._parent.indexOf(self))

    def closestLegalPosition(self, pos):
        return self._parent.closestLegalPosition(pos, self._parent.indexOf(self))


class QSplitter(QFrame):
    splitterMoved = Signal(int, int)
    _COLLAPSE_THRESHOLD = 40

    def __init__(self, *args, **kwargs):
        orientation, parent = Qt.Horizontal, None
        for arg in args:
            if isinstance(arg, QWidget):
                parent = arg
            elif getattr(arg, "etype", "") == "Orientation":
                orientation = arg
        self._q_items = []
        self._q_orientation = orientation
        self._q_handle_width = None
        self._q_collapsible = True
        self._q_opaque = True
        super().__init__(parent)
        self._policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        if int(orientation) == _V:
            self._policy = self._policy.transposed()

    # Helpers for the two directions

    def _q_horizontal(self):
        return int(self._q_orientation) == _H

    def _q_pick(self, size):
        return size.width() if self._q_horizontal() else size.height()

    def _q_trans(self, size):
        return size.height() if self._q_horizontal() else size.width()

    def _q_pick_point(self, point):
        return point.x() if self._q_horizontal() else point.y()

    def _q_handle_size(self, item):
        return self._q_pick(item.handle.sizeHint())

    def _q_is_collapsible(self, item):
        return self._q_collapsible if item.collapsible < 0 else bool(item.collapsible)

    def _q_widget_size(self, item):
        if item.sizer == -1:
            widget = item.widget
            hint = widget.sizeHint()
            pre = self._q_pick(hint)
            real = self._q_pick(widget.size())
            if hint.width() < 0 or hint.height() < 0 or (widget._sized and real > pre):
                item.sizer = real
            else:
                item.sizer = pre
            policy = widget.sizePolicy()
            stretch = policy.horizontalStretch() if self._q_horizontal() else policy.verticalStretch()
            if stretch > 1:
                item.sizer *= stretch
        return item.sizer

    def _q_stretch_of(self, widget):
        policy = widget.sizePolicy()
        return policy.horizontalStretch() if self._q_horizontal() else policy.verticalStretch()

    # Orientation and handles

    def orientation(self):
        return self._q_orientation

    def setOrientation(self, orientation):
        if int(orientation) == int(self._q_orientation):
            return
        self._q_orientation = orientation
        if not self._q_own_policy:
            self._policy = self._policy.transposed()
        for item in self._q_items:
            item.handle.setOrientation(orientation)
        self._q_recalc(self.isVisible())

    def handleWidth(self):
        return self._q_handle_width if self._q_handle_width is not None else 4

    def setHandleWidth(self, width):
        self._q_handle_width = int(width)
        for item in self._q_items:
            # A handle that keeps its size with the new width still changes the part it draws.
            item.handle._q_fit_margins()
            item.handle.update()
            item.handle.updateGeometry()
        self._q_recalc(self.isVisible())

    def createHandle(self):
        return QSplitterHandle(self._q_orientation, self)

    def handle(self, index):
        return self._q_items[index].handle if 0 <= index < len(self._q_items) else None

    def childrenCollapsible(self):
        return self._q_collapsible

    def setChildrenCollapsible(self, collapse):
        self._q_collapsible = bool(collapse)

    def setCollapsible(self, index, collapse):
        if 0 <= index < len(self._q_items):
            self._q_items[index].collapsible = 1 if collapse else 0

    def isCollapsible(self, index):
        return 0 <= index < len(self._q_items) and self._q_is_collapsible(self._q_items[index])

    def opaqueResize(self):
        return self._q_opaque

    def setOpaqueResize(self, opaque=True):
        self._q_opaque = bool(opaque)

    # Widgets

    def count(self):
        return len(self._q_items)

    def widget(self, index):
        return self._q_items[index].widget if 0 <= index < len(self._q_items) else None

    def indexOf(self, target):
        for index, item in enumerate(self._q_items):
            if item.widget is target or item.handle is target:
                return index
        return -1

    def addWidget(self, widget):
        self.insertWidget(len(self._q_items), widget)

    def insertWidget(self, index, widget):
        existing = self.indexOf(widget)
        if existing >= 0:
            item = self._q_items.pop(existing)
            index = min(index if index >= 0 else len(self._q_items), len(self._q_items))
            self._q_items.insert(index, item)
            self._q_recalc(self.isVisible())
            return
        need_show = self.isVisible() and not (widget._hidden and widget._explicit)
        if widget.parentWidget() is not self:
            widget.setParent(self)
        handle = self.createHandle()
        handle.setObjectName("qt_splithandle_" + widget.objectName())
        item = _SplitterItem(widget, handle)
        index = len(self._q_items) if index < 0 or index > len(self._q_items) else index
        self._q_items.insert(index, item)
        if need_show:
            widget.show()
            handle.show()
        self._q_recalc(self.isVisible())

    def replaceWidget(self, index, widget):
        if not 0 <= index < len(self._q_items):
            return None
        old = self._q_items[index].widget
        if old is widget:
            return None
        self.insertWidget(index, widget)
        old.setParent(None)
        return old

    def _child_removed(self, child):
        for item in self._q_items:
            if item.widget is child:
                self._q_items.remove(item)
                item.handle.setParent(None)
                item.handle.deleteLater()
                self._q_recalc(self.isVisible())
                return

    def setStretchFactor(self, index, stretch):
        if not 0 <= index < len(self._q_items):
            return
        widget = self._q_items[index].widget
        policy = QSizePolicy(widget.sizePolicy())
        policy.setHorizontalStretch(stretch)
        policy.setVerticalStretch(stretch)
        widget.setSizePolicy(policy)

    # Sizes

    def sizes(self):
        return [self._q_pick(item.rect.size()) for item in self._q_items]

    def setSizes(self, sizes):
        for position, item in enumerate(self._q_items):
            item.collapsed = False
            item.sizer = max(int(sizes[position]) if position < len(sizes) else 0, 0)
            least = self._q_pick(widget_min_size(item.widget))
            if item.sizer == 0:
                if self._q_is_collapsible(item) and least > 0:
                    item.collapsed = True
                else:
                    item.sizer = least
            elif item.sizer < least:
                item.sizer = least
        self._q_do_resize()

    def _q_store_sizes(self):
        for item in self._q_items:
            item.sizer = self._q_pick(item.rect.size())

    def refresh(self):
        self._q_recalc(True)

    def _q_recalc(self, update):
        first = True
        for item in self._q_items:
            item.handle.setHidden(first or item.widget.isHidden())
            if not item.widget.isHidden():
                first = False
        if update:
            self.updateGeometry()
            self._q_do_resize()

    def _q_do_resize(self):
        rect = self.contentsRect()
        count = len(self._q_items)
        cells = []
        no_stretch = all(self._q_stretch_of(item.widget) == 0 for item in self._q_items)
        for item in self._q_items:
            cell = _Cell()
            if item.handle.isHidden():
                cell.maximum = 0
            else:
                cell.hint = cell.minimum = cell.maximum = self._q_handle_size(item)
                cell.empty = False
            cells.append(cell)
            cell = _Cell()
            if item.widget.isHidden() or item.collapsed:
                cell.maximum = 0
            else:
                cell.minimum = self._q_pick(widget_min_size(item.widget))
                cell.maximum = self._q_pick(_smart_max(item.widget))
                cell.empty = False
                if no_stretch or self._q_stretch_of(item.widget) != 0:
                    cell.stretch = self._q_widget_size(item)
                    cell.hint = cell.minimum
                    cell.expansive = True
                else:
                    cell.hint = max(self._q_widget_size(item), cell.minimum)
            cells.append(cell)
        geom_calc(cells, 0, count * 2, self._q_pick_point(rect.topLeft()), self._q_pick(rect.size()), 0)
        for index, item in enumerate(self._q_items):
            cell = cells[index * 2 + 1]
            self._q_set_geometry(item, cell.pos, cell.size, False)

    def _q_set_geometry(self, item, pos, size, allow_collapse):
        contents = self.contentsRect()
        if self._q_horizontal():
            rect = QRect(pos, contents.y(), size, contents.height())
        else:
            rect = QRect(contents.x(), pos, contents.width(), size)
        item.rect = rect
        least = self._q_pick(widget_min_size(item.widget))
        if allow_collapse:
            item.collapsed = size <= 0 and least > 0
        item.widget.setGeometry(rect)
        handle = item.handle
        if not handle.isHidden():
            hs = handle.sizeHint()
            hw = self.handleWidth()
            pad = max(0, (QSplitterHandle.GRAB_WIDTH - hw) // 2)
            if self._q_horizontal():
                handle.setGeometry(QRect(pos - hs.width() - pad, contents.y(), hs.width() + 2 * pad,
                                         contents.height()))
            else:
                handle.setGeometry(QRect(contents.x(), pos - hs.height() - pad, contents.width(),
                                         hs.height() + 2 * pad))

    # Moving a handle

    def _q_add_contribution(self, index, low, high, may_collapse):
        item = self._q_items[index]
        if not item.widget.isHidden():
            if not item.handle.isHidden():
                size = self._q_handle_size(item)
                low += size
                high += size
            if may_collapse or not item.collapsed:
                low += self._q_pick(widget_min_size(item.widget))
            high += self._q_pick(_smart_max(item.widget))
            may_collapse = may_collapse and self._q_is_collapsible(item)
        return low, high, may_collapse

    def getRange(self, index):
        far_min, low, high, far_max = self._q_get_range(index)
        return low, high

    def _q_far_contribution(self, index, low, may_collapse):
        item = self._q_items[index]
        if not item.widget.isHidden():
            if not item.handle.isHidden():
                low += self._q_handle_size(item)
            if not (may_collapse and self._q_is_collapsible(item)):
                low += self._q_pick(widget_min_size(item.widget))
            may_collapse = may_collapse and self._q_is_collapsible(item)
        return low, may_collapse

    def _q_get_range(self, index):
        count = len(self._q_items)
        if not 0 <= index < count:
            return 0, 0, 0, 0
        min_before = max_before = min_after = max_after = 0
        far_before = far_after = 0
        may = far_may = True
        for i in range(index):
            min_before, max_before, may = self._q_add_contribution(i, min_before, max_before, may)
            far_before, far_may = self._q_far_contribution(i, far_before, far_may)
        may = far_may = True
        for i in range(index, count):
            min_after, max_after, may = self._q_add_contribution(i, min_after, max_after, may)
            far_after, far_may = self._q_far_contribution(i, far_after, far_may)
        rect = self.contentsRect()
        start = self._q_pick_point(rect.topLeft())
        total = self._q_pick(rect.size())
        low = start + max(min_before, total - max_after)
        high = start + min(max_before, total - min_after)
        return start + far_before, low, high, start + total - far_after
    def _q_adjust_pos(self, pos, index):
        far_min, low, high, far_max = self._q_get_range(index)
        threshold = self._COLLAPSE_THRESHOLD
        if pos >= low:
            if pos <= high:
                return pos
            delta = pos - high
            width = far_max - high
            if delta > width // 2 and delta >= min(threshold, width):
                return far_max
            return high
        delta = low - pos
        width = low - far_min
        if delta > width // 2 and delta >= min(threshold, width):
            return far_min
        return low

    def closestLegalPosition(self, pos, index):
        return self._q_adjust_pos(pos, index)

    def _q_do_move(self, backwards, pos, index, delta, may_collapse, positions, widths):
        if not 0 <= index < len(self._q_items):
            return
        item = self._q_items[index]
        widget = item.widget
        next_index = index - delta if backwards else index + delta
        if widget.isHidden():
            self._q_do_move(backwards, pos, next_index, delta, True, positions, widths)
            return
        handle_size = 0 if item.handle.isHidden() else self._q_handle_size(item)
        # A widget keeps the far edge it has now: only the widgets next to the moved handle change, and a widget
        # pushed below its minimum passes the rest on to its neighbour.
        if backwards:
            room = pos - self._q_pick_point(item.rect.topLeft())
        else:
            room = self._q_pick_point(item.rect.bottomRight()) + 1 - pos - handle_size
        if room > 0 or (not item.collapsed and not may_collapse):
            room = min(room, self._q_pick(_smart_max(widget)))
            room = max(room, self._q_pick(widget_min_size(widget)))
        else:
            room = 0
        if backwards:
            positions[index] = pos - room
            widths[index] = room
            self._q_do_move(backwards, pos - room - handle_size, next_index, delta,
                            may_collapse and room == 0, positions, widths)
        else:
            positions[index] = pos + handle_size
            widths[index] = room
            self._q_do_move(backwards, pos + handle_size + room, next_index, delta,
                            may_collapse and room == 0, positions, widths)

    def moveSplitter(self, pos, index):
        if not 0 <= index < len(self._q_items):
            return
        item = self._q_items[index]
        far_min, low, high, far_max = self._q_get_range(index)
        pos = self._q_adjust_pos(pos, index)
        old = self._q_pick_point(item.rect.topLeft())
        count = len(self._q_items)
        positions, widths = [0] * count, [0] * count
        self._q_do_move(True, pos, index - 1, +1,
                        index > 0 and self._q_is_collapsible(self._q_items[index - 1]) and pos < low,
                        positions, widths)
        visible = [number for number in range(index) if not self._q_items[number].widget.isHidden()]
        if visible:
            # Minimum sizes may have pushed the first widget past the edge. Shift the group back inside.
            overflow = self._q_pick_point(self.contentsRect().topLeft()) - positions[visible[0]]
            if overflow > 0:
                for number in visible:
                    positions[number] += overflow
            pos = max(pos, positions[visible[-1]] + widths[visible[-1]])
        self._q_do_move(False, pos, index, +1, self._q_is_collapsible(item) and pos > high, positions, widths)
        order = range(count) if pos < old else range(count - 1, -1, -1)
        for number in order:
            other = self._q_items[number]
            if not other.widget.isHidden():
                self._q_set_geometry(other, positions[number], widths[number], True)
        self._q_store_sizes()
        self.splitterMoved.emit(pos, index)

    def setRubberBand(self, pos):
        pass

    # Hints and events

    def sizeHint(self):
        length = cross = 0
        for item in self._q_items:
            if item.widget.isHidden():
                continue
            hint = item.widget.sizeHint()
            if hint.width() >= 0 and hint.height() >= 0:
                length += self._q_pick(hint)
                cross = max(cross, self._q_trans(hint))
        return QSize(length, cross) if self._q_horizontal() else QSize(cross, length)

    def minimumSizeHint(self):
        length = cross = 0
        for item in self._q_items:
            if item.widget.isHidden():
                continue
            least = widget_min_size(item.widget)
            length += self._q_pick(least)
            cross = max(cross, self._q_trans(least))
            if not item.handle.isHidden():
                hint = item.handle.sizeHint()
                length += self._q_pick(hint)
                cross = max(cross, self._q_trans(hint))
        return QSize(length, cross) if self._q_horizontal() else QSize(cross, length)

    def event(self, event):
        name = _event_name(event)
        if name == "LayoutRequest":
            self._q_recalc(self.isVisible())
        elif name == "Show":
            self._q_recalc(True)
        return super().event(event)

    def resizeEvent(self, event):
        self._q_do_resize()

# Tab bars and tab widgets

class _Tab:
    __slots__ = ("text", "icon", "tooltip", "whats", "data", "enabled", "visible", "rect", "button")

    def __init__(self, text, icon):
        self.text = text
        self.icon = icon
        self.tooltip = ""
        self.whats = ""
        self.data = None
        self.enabled = True
        self.visible = True
        self.rect = QRect()
        self.button = None


class _TabOption:
    """What initStyleOption fills for a tab: a plain record the app may change before the tab is drawn."""

    def __init__(self):
        self.text = ""
        self.icon = QIcon()
        self.rect = QRect()
        self.state = 0
        self.shape = 0
        self.row = 0
        self.position = 0
        self.selectedPosition = 0
        self.tabIndex = -1
        self.iconSize = QSize()
        self.documentMode = False


def _url_of(value):
    if not value:
        return ""
    value = value.strip()
    if not value.lower().startswith("url("):
        return ""
    return value[4:value.rfind(")")].strip().strip("\"'")


class QTabBar(QWidget):
    RoundedNorth = QEnum(0, "RoundedNorth", "Shape")
    RoundedSouth = QEnum(1, "RoundedSouth", "Shape")
    RoundedWest = QEnum(2, "RoundedWest", "Shape")
    RoundedEast = QEnum(3, "RoundedEast", "Shape")
    TriangularNorth = QEnum(4, "TriangularNorth", "Shape")
    TriangularSouth = QEnum(5, "TriangularSouth", "Shape")
    TriangularWest = QEnum(6, "TriangularWest", "Shape")
    TriangularEast = QEnum(7, "TriangularEast", "Shape")
    LeftSide = QEnum(0, "LeftSide", "ButtonPosition")
    RightSide = QEnum(1, "RightSide", "ButtonPosition")
    SelectLeftTab = QEnum(0, "SelectLeftTab", "SelectionBehavior")
    SelectRightTab = QEnum(1, "SelectRightTab", "SelectionBehavior")
    SelectPreviousTab = QEnum(2, "SelectPreviousTab", "SelectionBehavior")

    currentChanged = Signal(int)
    tabCloseRequested = Signal(int)
    tabMoved = Signal(int, int)
    tabBarClicked = Signal(int)
    tabBarDoubleClicked = Signal(int)

    # The close button is a 20 px square 21 px from the right edge of the tab; the style adds 24 px of room.
    CLOSE_EXTENT = 20
    CLOSE_ROOM = 24
    SCROLL_BUTTON = 19

    def __init__(self, parent=None):
        super().__init__(parent)
        self._policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._q_tabs = []
        self._q_current = -1
        self._q_shape = QTabBar.RoundedNorth
        self._q_draw_base = True
        self._q_expanding = True
        self._q_movable = False
        self._q_closable = False
        self._q_scroll_buttons = True
        self._q_elide = Qt.ElideNone
        self._q_icon_size = QSize()
        self._q_document_mode = False
        self._q_on_remove = QTabBar.SelectRightTab
        self._q_auto_hide = False
        self._q_change_on_drag = False
        self._q_dirty = True
        self._q_total = 0
        self._q_offset = 0
        self._q_hover = -1
        self._q_pressed = -1
        self._q_press_pos = QPoint()
        self._q_dragging = False
        self._q_left = self._q_right = None
        self.setFocusPolicy(Qt.TabFocus)
        self.setMouseTracking(True)

    # Model

    def count(self):
        return len(self._q_tabs)

    def _q_valid(self, index):
        return 0 <= index < len(self._q_tabs)

    def addTab(self, *args):
        return self.insertTab(len(self._q_tabs), *args)

    def insertTab(self, index, *args):
        icon, text = (args[0], args[1]) if len(args) == 2 else (QIcon(), args[0])
        index = max(0, min(int(index), len(self._q_tabs)))
        self._q_tabs.insert(index, _Tab(text, icon))
        if len(self._q_tabs) == 1:
            self._q_current = 0
            self._q_changed()
            self.currentChanged.emit(0)
        elif index <= self._q_current:
            self._q_current += 1
            self._q_changed()
        else:
            self._q_changed()
        self._q_update_visibility()
        return index

    def removeTab(self, index):
        if not self._q_valid(index):
            return
        was_current = index == self._q_current
        new = self._q_current
        if was_current:
            if self._q_on_remove == QTabBar.SelectRightTab:
                new = index if index < len(self._q_tabs) - 1 else index - 1
            else:
                new = index - 1 if index > 0 else 0
        elif index < new:
            new -= 1
        self._q_drop_button(self._q_tabs[index])
        del self._q_tabs[index]
        if not self._q_tabs:
            self._q_current = -1
            self._q_changed()
            if was_current:
                self.currentChanged.emit(-1)
        else:
            changed = was_current or new != self._q_current
            self._q_current = new
            self._q_changed()
            if changed:
                self.currentChanged.emit(new)
        self._q_update_visibility()

    def moveTab(self, source, target):
        if not self._q_valid(source) or not self._q_valid(target) or source == target:
            return
        tab = self._q_tabs.pop(source)
        self._q_tabs.insert(target, tab)
        if self._q_current == source:
            self._q_current = target
        elif source < self._q_current <= target:
            self._q_current -= 1
        elif target <= self._q_current < source:
            self._q_current += 1
        self._q_changed()
        self.tabMoved.emit(source, target)

    def tabText(self, index):
        return self._q_tabs[index].text if self._q_valid(index) else ""

    def setTabText(self, index, text):
        if self._q_valid(index):
            self._q_tabs[index].text = text
            self._q_changed()

    def tabIcon(self, index):
        return self._q_tabs[index].icon if self._q_valid(index) else QIcon()

    def setTabIcon(self, index, icon):
        if self._q_valid(index):
            self._q_tabs[index].icon = icon
            self._q_changed()

    def tabToolTip(self, index):
        return self._q_tabs[index].tooltip if self._q_valid(index) else ""

    def setTabToolTip(self, index, text):
        if self._q_valid(index):
            self._q_tabs[index].tooltip = text

    def tabWhatsThis(self, index):
        return self._q_tabs[index].whats if self._q_valid(index) else ""

    def setTabWhatsThis(self, index, text):
        if self._q_valid(index):
            self._q_tabs[index].whats = text

    def tabData(self, index):
        return self._q_tabs[index].data if self._q_valid(index) else None

    def setTabData(self, index, data):
        if self._q_valid(index):
            self._q_tabs[index].data = data

    def isTabEnabled(self, index):
        return self._q_valid(index) and self._q_tabs[index].enabled

    def setTabEnabled(self, index, enabled):
        if self._q_valid(index):
            self._q_tabs[index].enabled = bool(enabled)
            self.update()

    def isTabVisible(self, index):
        return self._q_valid(index) and self._q_tabs[index].visible

    def setTabVisible(self, index, visible):
        if self._q_valid(index):
            self._q_tabs[index].visible = bool(visible)
            self._q_changed()

    def tabButton(self, index, position):
        return None

    def setTabButton(self, index, position, widget):
        raise NotImplementedError("QTabBar.setTabButton is not available in the browser build")

    def currentIndex(self):
        return self._q_current

    def setCurrentIndex(self, index):
        if not self._q_valid(index) or index == self._q_current or not self._q_tabs[index].enabled:
            return
        self._q_current = index
        self._q_changed()
        self._q_scroll_to(index)
        self.currentChanged.emit(index)

    # Properties

    def shape(self):
        return self._q_shape

    def setShape(self, shape):
        self._q_shape = shape
        self._q_changed()

    def drawBase(self):
        return self._q_draw_base

    def setDrawBase(self, draw):
        self._q_draw_base = bool(draw)
        self.update()

    def expanding(self):
        return self._q_expanding

    def setExpanding(self, enabled):
        self._q_expanding = bool(enabled)
        self._q_changed()

    def isMovable(self):
        return self._q_movable

    def setMovable(self, movable):
        self._q_movable = bool(movable)

    def tabsClosable(self):
        return self._q_closable

    def setTabsClosable(self, closable):
        if bool(closable) != self._q_closable:
            self._q_closable = bool(closable)
            self._q_changed()

    def usesScrollButtons(self):
        return self._q_scroll_buttons

    def setUsesScrollButtons(self, enabled):
        self._q_scroll_buttons = bool(enabled)
        self._q_changed()

    def elideMode(self):
        return self._q_elide

    def setElideMode(self, mode):
        self._q_elide = mode
        self._q_changed()

    def iconSize(self):
        return QSize(self._q_icon_size) if self._q_icon_size.isValid() else QSize(16, 16)

    def setIconSize(self, size):
        self._q_icon_size = QSize(size)
        self._q_changed()

    def documentMode(self):
        return self._q_document_mode

    def setDocumentMode(self, enabled):
        self._q_document_mode = bool(enabled)
        self.update()

    def selectionBehaviorOnRemove(self):
        return self._q_on_remove

    def setSelectionBehaviorOnRemove(self, behavior):
        self._q_on_remove = behavior

    def autoHide(self):
        return self._q_auto_hide

    def setAutoHide(self, hide):
        self._q_auto_hide = bool(hide)
        self._q_update_visibility()

    def changeCurrentOnDrag(self):
        return self._q_change_on_drag

    def setChangeCurrentOnDrag(self, change):
        self._q_change_on_drag = bool(change)

    def _q_update_visibility(self):
        if self._q_auto_hide:
            self.setVisible(len(self._q_tabs) > 1)

    # Style and sizes

    def _q_changed(self):
        self._q_dirty = True
        self.updateGeometry()
        self.update()

    def _q_tab_states(self, index):
        states = {"top", "horizontal"}
        if index == self._q_current:
            states.add("selected")
        visible = [i for i, tab in enumerate(self._q_tabs) if tab.visible]
        if len(visible) == 1:
            states.add("only-one")
        elif visible and index == visible[0]:
            states.add("first")
        elif visible and index == visible[-1]:
            states.add("last")
        else:
            states.add("middle")
        if index == self._q_hover:
            states.add("hover")
        if not self.isEnabled() or not self._q_tabs[index].enabled:
            states.add("disabled")
        return states

    def _q_tab_style(self, index):
        return _qss.resolve(self, "tab", frozenset(self._q_tab_states(index)))

    def initStyleOption(self, option, index):
        tab = self._q_tabs[index]
        option.text = tab.text
        option.icon = tab.icon
        option.rect = self.tabRect(index)
        option.tabIndex = index
        option.iconSize = self.iconSize()
        option.documentMode = self._q_document_mode
        option.shape = self._q_shape
        option.state = 0

    def tabSizeHint(self, index):
        if not self._q_valid(index):
            return QSize()
        tab = self._q_tabs[index]
        style = self._q_tab_style(index)
        font = style.font(self.font()) if style.changes_font() else self.font()
        metrics = QFontMetrics(font)
        # The size of a laid-out text, as Qt takes it here. It can be one pixel more than the advance.
        width = metrics.size(int(Qt.TextShowMnemonic), tab.text).width()
        if not tab.icon.isNull():
            width += self.iconSize().width() + 4
        if self._q_closable:
            width += self.CLOSE_ROOM
        if _declares_box(style) or style.height is not None:
            top, right, bottom, left = style.insets()
            height = style.height if style.height is not None else metrics.height()
            return QSize(int(width + left + right), int(height + top + bottom))
        height = max(metrics.height() + 8, 32 if self._q_closable else 0)
        return QSize(width + 16, height)

    def minimumTabSizeHint(self, index):
        return self.tabSizeHint(index)

    def sizeHint(self):
        width = height = 0
        for index, tab in enumerate(self._q_tabs):
            if tab.visible:
                hint = self.tabSizeHint(index)
                width += hint.width()
                height = max(height, hint.height())
        return QSize(width, height)

    def minimumSizeHint(self):
        height = 0
        for index, tab in enumerate(self._q_tabs):
            if tab.visible:
                height = max(height, self.tabSizeHint(index).height())
        if self._q_scroll_buttons:
            return QSize(2 * self.SCROLL_BUTTON + 75, height)
        return QSize(self.sizeHint().width(), height)

    def _q_layout_tabs(self):
        if not self._q_dirty:
            return
        self._q_dirty = False
        order = [i for i, tab in enumerate(self._q_tabs) if tab.visible]
        hints = {i: self.tabSizeHint(i) for i in order}
        mins = {i: self.minimumTabSizeHint(i) for i in order}
        height = max((hints[i].height() for i in order), default=0)
        total = sum(hints[i].width() for i in order)
        widths = {i: hints[i].width() for i in order}
        if self._q_expanding and order and total < self._w:
            cells = []
            for i in order:
                cell = _Cell(stretch=1, minimum=mins[i].width())
                cell.hint = hints[i].width()
                cell.expansive = True
                cell.empty = False
                cells.append(cell)
            geom_calc(cells, 0, len(cells), 0, self._w, 0)
            widths = {i: cell.size for i, cell in zip(order, cells)}
            total = sum(widths.values())
        x = -self._q_offset
        for tab in self._q_tabs:
            tab.rect = QRect()
        for i in order:
            self._q_tabs[i].rect = QRect(x, 0, widths[i], height)
            x += widths[i]
        self._q_total = total
        self._q_sync_close_buttons()
        self._q_update_buttons()

    def tabRect(self, index):
        if not self._q_valid(index):
            return QRect()
        self._q_layout_tabs()
        return QRect(self._q_tabs[index].rect)

    def tabAt(self, position):
        self._q_layout_tabs()
        for index, tab in enumerate(self._q_tabs):
            if tab.visible and tab.rect.contains(position):
                return index
        return -1

    # Close buttons

    def _q_drop_button(self, tab):
        if tab.button is not None:
            tab.button.setParent(None)
            tab.button.deleteLater()
            tab.button = None

    def _q_sync_close_buttons(self):
        from ._controls import QAbstractButton
        # Setting the property creates the buttons from the last tab to the first, so children() lists them so.
        for tab in reversed(self._q_tabs):
            if not (self._q_closable and tab.visible):
                self._q_drop_button(tab)
                continue
            if tab.button is None:
                button = QAbstractButton(self)
                button._auto_styled = False
                button.installEventFilter(self)
                button.clicked.connect(lambda checked=False, b=button: self._q_close_clicked(b))
                button.show()
                tab.button = button
            tab.button.setGeometry(self._q_button_rect(tab.rect))

    def _q_button_rect(self, rect):
        return QRect(rect.x() + rect.width() - 21, rect.y() + (rect.height() - self.CLOSE_EXTENT + 1) // 2,
                     self.CLOSE_EXTENT, self.CLOSE_EXTENT)

    def _q_close_clicked(self, button):
        for index, tab in enumerate(self._q_tabs):
            if tab.button is button:
                self.tabCloseRequested.emit(index)
                return

    def eventFilter(self, obj, event):
        if _event_name(event) in ("Enter", "Leave", "MouseButtonPress", "MouseButtonRelease"):
            self.update()
        return False

    # Scrolling

    def _q_overflow(self):
        self._q_layout_tabs()
        return self._q_scroll_buttons and self._q_total > self._w

    def _q_make_button(self, arrow, name):
        from ._controls import QToolButton as Button
        button = Button(self)
        button.setObjectName(name)
        button.setAutoRepeat(True)
        button.setArrowType(arrow)
        button.hide()
        return button

    def _q_update_buttons(self):
        if self._q_left is None:
            self._q_left = self._q_make_button(Qt.LeftArrow, "ScrollLeftButton")
            self._q_right = self._q_make_button(Qt.RightArrow, "ScrollRightButton")
            self._q_left.clicked.connect(lambda: self._q_scroll_by(-1))
            self._q_right.clicked.connect(lambda: self._q_scroll_by(1))
        show = self._q_scroll_buttons and self._q_total > self._w
        if not show and self._q_offset:
            self._q_offset = 0
            self._q_dirty = True
            self._q_layout_tabs()
            return
        for button, number in ((self._q_left, 2), (self._q_right, 1)):
            if show:
                button.setGeometry(self._w - 16 * number, 0, 16, self._h)
            button.setVisible(show)

    def _q_scroll_by(self, direction):
        limit = max(0, self._q_total + self._q_offset - self._w + 32)
        self._q_offset = max(0, min(limit, self._q_offset + 20 * direction))
        self._q_dirty = True
        self.update()

    def _q_scroll_to(self, index):
        if not self._q_scroll_buttons or not self._q_valid(index):
            return
        self._q_layout_tabs()
        if self._q_total <= self._w:
            return
        rect = self._q_tabs[index].rect
        room = self._w - 32
        if rect.left() < 0:
            self._q_offset += rect.left()
        elif rect.right() + 1 > room:
            self._q_offset += rect.right() + 1 - room
        self._q_offset = max(0, self._q_offset)
        self._q_dirty = True
        self.update()

    # Events

    def event(self, event):
        name = _event_name(event)
        if name in ("Resize", "StyleChange", "FontChange", "LayoutRequest"):
            self._q_dirty = True
            if name != "Resize":
                self.updateGeometry()
        elif name == "Leave":
            self._q_hover = -1
            self.update()
        return super().event(event)

    def mousePressEvent(self, event):
        if int(event.button()) != int(Qt.LeftButton):
            event.ignore()
            return
        point = event.position().toPoint()
        index = self.tabAt(point)
        self._q_press_pos = point
        self._q_pressed = index
        self._q_dragging = False
        if index >= 0 and self._q_tabs[index].enabled:
            self.setCurrentIndex(index)

    def mouseMoveEvent(self, event):
        point = event.position().toPoint()
        index = self.tabAt(point)
        if index != self._q_hover:
            self._q_hover = index
            self.update()
        if not int(event.buttons()) & int(Qt.LeftButton) or self._q_pressed < 0:
            return
        if not self._q_movable:
            return
        if not self._q_dragging:
            if (point - self._q_press_pos).manhattanLength() < QApplication.startDragDistance():
                return
            self._q_dragging = True
        target = self.tabAt(QPoint(point.x(), self._h // 2))
        if target < 0:
            order = [i for i, tab in enumerate(self._q_tabs) if tab.visible]
            if not order:
                return
            target = order[0] if point.x() < self._q_tabs[order[0]].rect.left() else order[-1]
        if target != self._q_pressed:
            self.moveTab(self._q_pressed, target)
            self._q_pressed = target

    def mouseReleaseEvent(self, event):
        if int(event.button()) != int(Qt.LeftButton):
            event.ignore()
            return
        point = event.position().toPoint()
        index = self.tabAt(point)
        pressed, self._q_pressed = self._q_pressed, -1
        dragged, self._q_dragging = self._q_dragging, False
        self.update()
        if index >= 0 and index == pressed and not dragged:
            self.tabBarClicked.emit(index)

    def mouseDoubleClickEvent(self, event):
        index = self.tabAt(event.position().toPoint())
        if index >= 0:
            self.tabBarDoubleClicked.emit(index)
        else:
            super().mouseDoubleClickEvent(event)

    def _q_step_current(self, step):
        index = self._q_current + step
        while self._q_valid(index) and not (self._q_tabs[index].enabled and self._q_tabs[index].visible):
            index += step
        if self._q_valid(index):
            self.setCurrentIndex(index)

    def wheelEvent(self, event):
        step = -1 if event.angleDelta().y() > 0 else 1
        if self._q_overflow():
            self._q_scroll_by(step)
        else:
            self._q_step_current(step)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (int(Qt.Key_Left), int(Qt.Key_Up)):
            self._q_step_current(-1)
        elif key in (int(Qt.Key_Right), int(Qt.Key_Down)):
            self._q_step_current(1)
        else:
            event.ignore()

    # Painting

    def paintEvent(self, event):
        painter = QPainter(self)
        self._q_layout_tabs()
        order = [i for i, tab in enumerate(self._q_tabs) if tab.visible and i != self._q_current]
        if self._q_valid(self._q_current) and self._q_tabs[self._q_current].visible:
            order.append(self._q_current)
        if self._q_draw_base and self._q_tabs:
            painter.setPen(QPen(self.palette().color(QPalette.Mid)))
            painter.drawLine(0, self._h - 1, self._w, self._h - 1)
        clip = self._w - 32 if self._q_overflow() else self._w
        painter.setClipRect(QRect(0, 0, clip, self._h))
        for index in order:
            option = _TabOption()
            self.initStyleOption(option, index)
            self._q_paint_tab(painter, index, option)
        painter.end()

    def _q_paint_tab(self, painter, index, option):
        rect = self.tabRect(index)
        style = self._q_tab_style(index)
        hint = self.tabSizeHint(index)
        top, right, bottom, left = (int(v) for v in style.insets())
        styled = _declares_box(style) or style.height is not None
        origin = rect.y()
        if styled:
            # draw_box takes the margins off itself.
            _qss.draw_box(painter, QRect(rect.x(), origin, rect.width(), hint.height()), style)
        else:
            self._q_paint_native_tab(painter, rect, index == self._q_current)
        content = QRect(rect.x() + left, origin + top, rect.width() - left - right, hint.height() - top - bottom)
        if not styled:
            content = rect.adjusted(8, 0, -8, 0)
        if self._q_closable:
            content.setRight(content.right() - self.CLOSE_ROOM)
        font = style.font(self.font()) if style.changes_font() else self.font()
        painter.setFont(font)
        color = style.color("color")
        painter.setPen(QPen(color if color is not None else self.palette().color(QPalette.WindowText)))
        x = content.x()
        if not option.icon.isNull():
            size = option.iconSize
            option.icon.paint(painter, QRect(x, content.y() + (content.height() - size.height()) // 2,
                                             size.width(), size.height()))
            x += size.width() + 4
        text = option.text
        if text:
            room = max(0, content.right() + 1 - x)
            if int(self._q_elide) != int(Qt.ElideNone):
                text = QFontMetrics(font).elidedText(text, self._q_elide, room)
            painter.drawText(QRect(x, content.y(), room, content.height()),
                             int(Qt.AlignHCenter | Qt.AlignVCenter | Qt.TextSingleLine), text)
        if self._q_closable:
            self._q_paint_close(painter, index)

    def _q_paint_native_tab(self, painter, rect, selected):
        base = self.palette().color(QPalette.Window)
        painter.setPen(QPen(base.darker(130)))
        painter.setBrush(base.lighter(110) if selected else base.darker(104))
        painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def _q_paint_close(self, painter, index):
        button = self._q_tabs[index].button
        states = set()
        if button is not None and button in GUI.hover:
            states.add("hover")
        if button is not None and button.isDown():
            states.add("pressed")
        style = _qss.resolve(self, "close-button", frozenset(states))
        area = self._q_button_rect(self._q_tabs[index].rect)
        box = QRect(area.x() + (area.width() - 18) // 2, area.y() + (area.height() - 18) // 2, 18, 18)
        if not style.is_empty():
            _qss.draw_box(painter, box, style)
        path = _url_of(style.raw("image"))
        pixmap = QPixmap(path) if path else QPixmap()
        if not pixmap.isNull():
            painter.drawPixmap(box.x() + (box.width() - pixmap.width()) // 2,
                               box.y() + (box.height() - pixmap.height()) // 2, pixmap)
            return
        painter.setPen(QPen(self.palette().color(QPalette.WindowText)))
        cx, cy = box.center().x(), box.center().y()
        painter.drawLine(cx - 3, cy - 3, cx + 3, cy + 3)
        painter.drawLine(cx - 3, cy + 3, cx + 3, cy - 3)


class QTabWidget(QWidget):
    North = QEnum(0, "North", "TabPosition")
    South = QEnum(1, "South", "TabPosition")
    West = QEnum(2, "West", "TabPosition")
    East = QEnum(3, "East", "TabPosition")
    Rounded = QEnum(0, "Rounded", "TabShape")
    Triangular = QEnum(1, "Triangular", "TabShape")

    currentChanged = Signal(int)
    tabCloseRequested = Signal(int)
    tabBarClicked = Signal(int)
    tabBarDoubleClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._q_stack = QStackedWidget(self)
        self._q_stack.setObjectName("qt_tabwidget_stackedwidget")
        self._q_bar = None
        self._q_busy = False
        self.setFocusPolicy(Qt.TabFocus)
        self.setTabBar(QTabBar(self))

    # The tab bar

    def tabBar(self):
        return self._q_bar

    def _q_links(self, bar):
        return ((bar.currentChanged, self._q_show_tab), (bar.tabMoved, self._q_tab_moved),
                (bar.tabCloseRequested, self.tabCloseRequested.emit), (bar.tabBarClicked, self.tabBarClicked.emit),
                (bar.tabBarDoubleClicked, self.tabBarDoubleClicked.emit))

    def setTabBar(self, bar):
        old = self._q_bar
        if old is bar:
            return
        if old is not None:
            for signal, slot in self._q_links(old):
                signal.disconnect(slot)
            old.setParent(None)
            old.deleteLater()
        self._q_bar = bar
        bar.setParent(self)
        bar.setObjectName("qt_tabwidget_tabbar")
        bar.setDrawBase(False)
        for signal, slot in self._q_links(bar):
            signal.connect(slot)
        bar.show()
        self._q_setup()

    def _q_show_tab(self, index):
        if self._q_busy:
            return
        self._q_stack.setCurrentIndex(index)
        self.currentChanged.emit(index)

    def _q_tab_moved(self, source, target):
        stack = self._q_stack
        widget = stack.widget(source)
        current = stack.currentWidget()
        self._q_busy = True
        stack.removeWidget(widget)
        stack.insertWidget(target, widget)
        if current is not None:
            stack.setCurrentWidget(current)
        self._q_busy = False

    # Pages

    def addTab(self, widget, *args):
        return self.insertTab(self._q_stack.count(), widget, *args)

    def insertTab(self, index, widget, *args):
        if widget is None:
            return -1
        icon, label = (args[0], args[1]) if len(args) == 2 else (QIcon(), args[0])
        index = max(0, min(int(index), self._q_stack.count()))
        self._q_busy = True
        self._q_stack.insertWidget(index, widget)
        self._q_busy = False
        self._q_bar.insertTab(index, icon, label)
        self._q_setup()
        return index

    def removeTab(self, index):
        widget = self.widget(index)
        if widget is None:
            return
        self._q_busy = True
        self._q_stack.removeWidget(widget)
        self._q_busy = False
        self._q_bar.removeTab(index)
        self._q_setup()

    def clear(self):
        while self.count():
            self.removeTab(self.count() - 1)

    def count(self):
        return self._q_bar.count()

    def widget(self, index):
        return self._q_stack.widget(index) if 0 <= index < self._q_stack.count() else None

    def indexOf(self, widget):
        return self._q_stack.indexOf(widget)

    def currentIndex(self):
        return self._q_bar.currentIndex()

    def setCurrentIndex(self, index):
        self._q_bar.setCurrentIndex(index)

    def currentWidget(self):
        return self.widget(self._q_bar.currentIndex())

    def setCurrentWidget(self, widget):
        self._q_bar.setCurrentIndex(self._q_stack.indexOf(widget))

    def tabText(self, index):
        return self._q_bar.tabText(index)

    def setTabText(self, index, text):
        self._q_bar.setTabText(index, text)
        self._q_setup()

    def tabIcon(self, index):
        return self._q_bar.tabIcon(index)

    def setTabIcon(self, index, icon):
        self._q_bar.setTabIcon(index, icon)

    def tabToolTip(self, index):
        return self._q_bar.tabToolTip(index)

    def setTabToolTip(self, index, text):
        self._q_bar.setTabToolTip(index, text)

    def tabWhatsThis(self, index):
        return self._q_bar.tabWhatsThis(index)

    def setTabWhatsThis(self, index, text):
        self._q_bar.setTabWhatsThis(index, text)

    def isTabEnabled(self, index):
        return self._q_bar.isTabEnabled(index)

    def setTabEnabled(self, index, enabled):
        self._q_bar.setTabEnabled(index, enabled)

    def isTabVisible(self, index):
        return self._q_bar.isTabVisible(index)

    def setTabVisible(self, index, visible):
        self._q_bar.setTabVisible(index, visible)
        self._q_setup()

    # Properties

    def tabPosition(self):
        return QTabWidget.North

    def setTabPosition(self, position):
        if int(position) != int(QTabWidget.North):
            raise NotImplementedError("Only tabs on the north side are available in the browser build")

    def tabShape(self):
        return QTabWidget.Rounded

    def setTabShape(self, shape):
        pass

    def tabsClosable(self):
        return self._q_bar.tabsClosable()

    def setTabsClosable(self, closable):
        self._q_bar.setTabsClosable(closable)
        self._q_setup()

    def isMovable(self):
        return self._q_bar.isMovable()

    def setMovable(self, movable):
        self._q_bar.setMovable(movable)

    def documentMode(self):
        return self._q_bar.documentMode()

    def setDocumentMode(self, enabled):
        self._q_bar.setDocumentMode(enabled)

    def usesScrollButtons(self):
        return self._q_bar.usesScrollButtons()

    def setUsesScrollButtons(self, enabled):
        self._q_bar.setUsesScrollButtons(enabled)

    def elideMode(self):
        return self._q_bar.elideMode()

    def setElideMode(self, mode):
        self._q_bar.setElideMode(mode)

    def iconSize(self):
        return self._q_bar.iconSize()

    def setIconSize(self, size):
        self._q_bar.setIconSize(size)

    def tabBarAutoHide(self):
        return self._q_bar.autoHide()

    def setTabBarAutoHide(self, enabled):
        self._q_bar.setAutoHide(enabled)

    def cornerWidget(self, corner=None):
        return None

    def setCornerWidget(self, widget, corner=None):
        raise NotImplementedError("QTabWidget.setCornerWidget is not available in the browser build")

    # Geometry

    def _q_pane_style(self):
        return _qss.resolve(self, "pane", frozenset())

    def _q_pane_parts(self):
        """The frame rectangle of the pane and the rectangle of the stack inside it."""
        bar_height = 0 if self._q_bar.isHidden() else self._q_bar.height()
        style = self._q_pane_style()
        frame_y = bar_height + int(style.length("top", 0) or 0)
        frame = QRect(0, frame_y, self._w, max(0, self._h - frame_y))
        if style.is_empty():
            return frame, QRect(2, bar_height, max(0, self._w - 4), max(0, self._h - bar_height - 2))
        top, right, bottom, left = (int(v) for v in style.insets())
        return frame, QRect(left, frame_y + top, max(0, self._w - left - right),
                            max(0, self._h - frame_y - top - bottom))

    def _q_setup(self):
        if self._q_bar is None:
            return
        hint = self._q_bar.sizeHint()
        height = 0 if self._q_bar.isHidden() else hint.height()
        width = min(hint.width(), self._w) if hint.width() > 0 else self._w
        self._q_bar.setGeometry(0, 0, width, height)
        self._q_stack.setGeometry(self._q_pane_parts()[1])
        self.updateGeometry()
        self.update()

    def event(self, event):
        if _event_name(event) in ("StyleChange", "LayoutRequest", "Show", "FontChange"):
            self._q_setup()
        return super().event(event)

    def resizeEvent(self, event):
        self._q_setup()

    def sizeHint(self):
        stack = self._q_stack.sizeHint()
        bar = self._q_bar.sizeHint()
        if self._q_bar.usesScrollButtons():
            bar = bar.boundedTo(QSize(200, 200))
        return QSize(max(stack.width(), bar.width()) + 4, stack.height() + bar.height() + (4 if stack.height() > 0 else 3))

    def minimumSizeHint(self):
        stack = self._q_stack.minimumSizeHint()
        bar = self._q_bar.minimumSizeHint()
        return QSize(max(stack.width(), bar.width()) + 4, stack.height() + bar.height() + 4)

    def paintEvent(self, event):
        painter = QPainter(self)
        frame = self._q_pane_parts()[0]
        style = self._q_pane_style()
        if not style.is_empty():
            _qss.draw_box(painter, frame, style)
        else:
            painter.setPen(QPen(self.palette().color(QPalette.Mid)))
            painter.drawRect(frame.adjusted(0, 0, -1, -1))
        painter.end()


# Tool bars, status bars and the main window

def _declares_box(style):
    """True when a rule sets a margin, padding or border width: the box model then sizes the bar."""
    for name in style.names():
        if name.startswith(("margin", "padding")):
            return True
        if name.startswith("border") and "radius" not in name and not name.endswith("color"):
            return True
    return False


class QSizeGrip(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self._policy = QSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(17, 17)

    def minimumSizeHint(self):
        return QSize(-1, -1)


class _ToolBarSeparator(QWidget):
    """The line that QToolBar.addSeparator puts between two groups of items."""

    def __init__(self):
        super().__init__()
        self._policy = QSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)

    def _q_extent(self):
        bar = self._parent
        style = bar._style("separator") if isinstance(bar, QToolBar) else None
        if style is None or not _declares_box(style) and style.length("width") is None:
            return 6
        width = style.length("width")
        margins = style.margins()
        return int(width or 0) + int(margins[1] + margins[3])

    def sizeHint(self):
        extent = self._q_extent()
        return QSize(extent, extent)

    def minimumSizeHint(self):
        return QSize(-1, -1)

    def paintEvent(self, event):
        bar = self._parent
        painter = QPainter(self)
        style = bar._style("separator") if isinstance(bar, QToolBar) else None
        if style is not None and not style.is_empty():
            t, r, b, l = (int(v) for v in style.margins())
            width = style.length("width")
            width = int(width) if width is not None else max(0, self._w - l - r)
            _qss.draw_box(painter, QRect(l, t, width, max(0, self._h - t - b)), style)
            return
        color = self.palette().color(QPalette.Window).darker(114)
        painter.setPen(QPen(color))
        x = self._w // 2
        painter.drawLine(x, 2, x, self._h - 3)


class _ToolBarLayout(QLayout):
    """One row of item widgets. The frame, the spacing and the room of the overflow button follow the bar's
    style sheet when it has a box, else the native values."""

    NATIVE_FRAME = 4
    NATIVE_SPACING = 1
    OVERFLOW_EXTENT = 12
    MIN_CROSS = 9

    def __init__(self, bar):
        self._q_list = []
        super().__init__(bar)

    def count(self):
        return len(self._q_list)

    def itemAt(self, index):
        return self._q_list[index] if 0 <= index < len(self._q_list) else None

    def takeAt(self, index):
        if not 0 <= index < len(self._q_list):
            return None
        return self._taken(self._q_list.pop(index))

    def _replace(self, index, item):
        self._q_list[index] = item

    def addItem(self, item):
        self._q_list.append(self._hold(item))
        self.invalidate()

    def _q_sync(self, widgets):
        """Make the items match `widgets`, in this order."""
        have = {item.widget(): item for item in self._q_list}
        ordered = []
        for widget in widgets:
            item = have.pop(widget, None)
            if item is None:
                self.addChildWidget(widget)
                item = self._hold(QWidgetItem(widget))
            ordered.append(item)
        for item in have.values():
            self._taken(item)
        self._q_list = ordered
        self.invalidate()

    def _q_frame(self):
        bar = self._owner
        style = bar._base_style()
        if _declares_box(style):
            t, r, b, l = style.insets()
            return int(round(l)), style.length("spacing")
        return self.NATIVE_FRAME, None

    def _q_metrics(self):
        frame, spacing = self._q_frame()
        if spacing is None:
            spacing = self.NATIVE_SPACING
        return frame, int(spacing)

    def _q_sized_items(self):
        """The items that take room. As in Qt, an item of a tool bar is empty by its action, not by its
        widget: one that was hidden for want of room still has its size."""
        bar = self._owner
        found = []
        for item in self._q_list:
            action = bar._q_action_of(item.widget())
            if action.isVisible() if action is not None else not item.isEmpty():
                found.append(item)
        return found

    def sizeHint(self):
        frame, spacing = self._q_metrics()
        sizes = [item._measure()[0] for item in self._q_sized_items()]
        width = sum(size.width() for size in sizes) + spacing * max(0, len(sizes) - 1)
        height = max([size.height() for size in sizes] or [0])
        return QSize(width + 2 * frame, height + 2 * frame)

    def minimumSize(self):
        frame, spacing = self._q_metrics()
        cross = max([self.MIN_CROSS] + [item.minimumSize().height() for item in self._q_list])
        return QSize(2 * frame + self.OVERFLOW_EXTENT + spacing, 2 * frame + cross)

    def maximumSize(self):
        return QSize(QLAYOUTSIZE_MAX, QLAYOUTSIZE_MAX)

    def expandingDirections(self):
        return QEnum(0, "", "Orientation")

    def setGeometry(self, rect):
        super().setGeometry(rect)
        bar = self._owner
        frame, spacing = self._q_metrics()
        # The side margins widen the hint but do not move the items.
        l, t, r, b = bar._margins[0], bar._margins[1], bar._margins[2], bar._margins[3]
        inner = QRect(rect.x() - l + frame, rect.y() + frame, rect.width() + l + r - 2 * frame,
                      rect.height() - 2 * frame)
        x = inner.x()
        limit = inner.x() + inner.width()
        for item in self._q_list:
            widget = item.widget()
            action = bar._q_action_of(widget)
            if action is not None and not action.isVisible():
                continue
            width = item._measure()[0].width()
            fits = x + width <= limit
            if widget._hidden == fits and (action is None or action.isVisible()):
                widget.setVisible(fits)
            if not fits:
                continue
            item.setGeometry(QRect(x, inner.y(), width, inner.height()))
            x += width + spacing


class QToolBar(QWidget):
    _auto_styled = True
    _q_box_in_paint = True
    actionTriggered = Signal(object)
    movableChanged = Signal(bool)
    allowedAreasChanged = Signal(object)
    orientationChanged = Signal(object)
    iconSizeChanged = Signal(object)
    toolButtonStyleChanged = Signal(object)
    topLevelChanged = Signal(bool)
    visibilityChanged = Signal(bool)

    def __init__(self, *args, **kwargs):
        title, parent = "", None
        for arg in args:
            if isinstance(arg, str):
                title = arg
            elif isinstance(arg, QWidget):
                parent = arg
        super().__init__(parent)
        self._q_title = title
        self._q_widgets = {}
        self._q_given = set()
        self._q_icon_size = QSize(24, 24)
        self._q_button_style = Qt.ToolButtonIconOnly
        self._q_movable = True
        self._q_floatable = True
        self._q_orientation = Qt.Horizontal
        self._q_areas = Qt.AllToolBarAreas
        self._q_view_action = None
        self._policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._q_bar_layout = _ToolBarLayout(self)
        self.setWindowTitle(title)

    # Items

    def addWidget(self, widget):
        return self.insertWidget(None, widget)

    def insertWidget(self, before, widget):
        action = QAction(self)
        self._q_widgets[action] = widget
        self._q_given.add(action)
        self.insertAction(before, action)
        return action

    def addSeparator(self):
        return self.insertSeparator(None)

    def insertSeparator(self, before):
        action = QAction(self)
        action.setSeparator(True)
        self._q_widgets[action] = _ToolBarSeparator()
        self.insertAction(before, action)
        return action

    def addAction(self, *args):
        action = args[0] if args and isinstance(args[0], QAction) else self._make_action(args)
        self.insertAction(None, action)
        return action

    def widgetForAction(self, action):
        return self._q_widgets.get(action)

    def actionAt(self, *args):
        point = args[0] if len(args) == 1 else QPoint(*args)
        for action, widget in self._q_widgets.items():
            if widget.geometry().contains(point):
                return action
        return None

    def _q_action_of(self, widget):
        for action, item in self._q_widgets.items():
            if item is widget:
                return action
        return None

    def clear(self):
        for action in self.actions():
            self.removeAction(action)

    def actionEvent(self, event):
        name = _event_name(event)
        action = event.action()
        if name == "ActionAdded":
            if action not in self._q_widgets:
                button = QToolButton(self)
                button.setDefaultAction(action)
                button.setAutoRaise(True)
                button.setFocusPolicy(Qt.NoFocus)
                button.setIconSize(self._q_icon_size)
                button.setToolButtonStyle(self._q_button_style)
                self._q_widgets[action] = button
            action.triggered.connect(lambda *_, a=action: self.actionTriggered.emit(a))
            self._q_sync_items()
        elif name == "ActionRemoved":
            widget = self._q_widgets.pop(action, None)
            self._q_given.discard(action)
            if widget is not None:
                widget.hide()
            self._q_sync_items()
        elif name == "ActionChanged":
            widget = self._q_widgets.get(action)
            # A widget that was given to the bar takes the enabled state of its item at every change of the
            # item, also at a change of something else.
            if action in self._q_given:
                widget.setEnabled(action.isEnabled())
            # Only the layout shows a widget again: it knows whether there is room for it.
            if widget is not None and not action.isVisible():
                widget.hide()
            self._q_bar_layout.invalidate()

    def _q_sync_items(self):
        widgets = [self._q_widgets[a] for a in self.actions() if a in self._q_widgets]
        self._q_bar_layout._q_sync(widgets)
        for action in self.actions():
            widget = self._q_widgets.get(action)
            if widget is not None and not action.isVisible():
                widget.hide()

    # Properties

    def isMovable(self):
        return self._q_movable

    def setMovable(self, movable):
        movable = bool(movable)
        if movable != self._q_movable:
            self._q_movable = movable
            self.movableChanged.emit(movable)

    def isFloatable(self):
        return self._q_floatable

    def setFloatable(self, floatable):
        self._q_floatable = bool(floatable)

    def isFloating(self):
        return False

    def allowedAreas(self):
        return self._q_areas

    def setAllowedAreas(self, areas):
        self._q_areas = areas
        self.allowedAreasChanged.emit(areas)

    def isAreaAllowed(self, area):
        return bool(int(self._q_areas) & int(area))

    def orientation(self):
        return self._q_orientation

    def iconSize(self):
        return QSize(self._q_icon_size)

    def setIconSize(self, size):
        if (size.width(), size.height()) == (self._q_icon_size.width(), self._q_icon_size.height()):
            return
        self._q_icon_size = QSize(size)
        for widget in self._q_widgets.values():
            if isinstance(widget, QToolButton):
                widget.setIconSize(size)
        self.iconSizeChanged.emit(QSize(size))

    def toolButtonStyle(self):
        return self._q_button_style

    def setToolButtonStyle(self, style):
        if int(style) == int(self._q_button_style):
            return
        self._q_button_style = style
        for widget in self._q_widgets.values():
            if isinstance(widget, QToolButton):
                widget.setToolButtonStyle(style)
        self.toolButtonStyleChanged.emit(style)

    def toggleViewAction(self):
        if self._q_view_action is None:
            action = QAction(self._q_title, self)
            action.setCheckable(True)
            action.setChecked(self.isVisible())
            action.toggled.connect(self.setVisible)
            self._q_view_action = action
        return self._q_view_action

    def showEvent(self, event):
        self._q_view_changed(True)

    def hideEvent(self, event):
        self._q_view_changed(False)

    def _q_view_changed(self, shown):
        if self._q_view_action is not None:
            self._q_view_action.setChecked(shown)
        self.visibilityChanged.emit(shown)

    def changeEvent(self, event):
        if _event_name(event) == "StyleChange":
            self._q_bar_layout.invalidate()
        super().changeEvent(event)

    def paintEvent(self, event):
        pass


class _StatusLayout(QBoxLayout):
    """The items of a status bar in a row. The side and top margins come from the style sheet box plus a
    fixed gap, and the row is never lower than a line of text."""

    GAP = (2, 2, 0, 2)

    def __init__(self, bar):
        super().__init__(QBoxLayout.LeftToRight, bar)
        self.setSpacing(6)

    def _margins(self):
        bar = self._owner
        style = bar._base_style()
        t, r, b, l = style.insets() if _declares_box(style) else (0, 0, 0, 0)
        g = self.GAP
        return g[0] + int(round(l)), g[1] + int(round(t)), g[2] + int(round(r)), g[3] + int(round(b))

    def _q_line(self):
        return self._owner.fontMetrics().height()

    def sizeHint(self):
        size = super().sizeHint()
        l, t, r, b = self._margins()
        return QSize(size.width(), max(size.height(), self._q_line() + t + b))

    def minimumSize(self):
        size = super().minimumSize()
        l, t, r, b = self._margins()
        return QSize(size.width(), max(size.height(), self._q_line() + t + b))


class QStatusBar(QWidget):
    _auto_styled = True
    _q_box_in_paint = True
    messageChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_message = ""
        self._q_normal = []
        self._q_permanent = []
        self._q_timer = QTimer(self)
        self._q_timer.setSingleShot(True)
        self._q_timer.timeout.connect(self.clearMessage)
        self._q_bar_layout = _StatusLayout(self)
        # Free room goes between the normal widgets and the permanent ones.
        self._q_bar_layout.addStretch(0)
        self._q_grip = None
        self.setSizeGripEnabled(True)

    # Messages

    def showMessage(self, message, timeout=0):
        from . import _filebridge
        self._q_timer.stop()
        message = _filebridge.named(message)
        self._q_message = message
        if message and timeout > 0:
            self._q_timer.start(int(timeout))
        self._q_hide_or_show()
        self.messageChanged.emit(message)
        self.update()

    def clearMessage(self):
        if self._q_message:
            self._q_timer.stop()
            self._q_message = ""
            self._q_hide_or_show()
            self.messageChanged.emit("")
            self.update()

    def currentMessage(self):
        return self._q_message

    # Items

    def _q_index(self, permanent, index):
        if permanent:
            return len(self._q_normal) + index
        return index

    def addWidget(self, widget, stretch=0):
        return self.insertWidget(len(self._q_normal), widget, stretch)

    def insertWidget(self, index, widget, stretch=0):
        if not 0 <= index <= len(self._q_normal):
            return -1
        self._q_normal.insert(index, widget)
        self._q_bar_layout.insertWidget(index, widget, stretch)
        if self._q_message:
            widget.hide()
        self._q_show_unless_hidden(widget)
        return index

    @staticmethod
    def _q_show_unless_hidden(widget):
        # A widget the application has hidden itself stays hidden.
        if not widget.isHidden() or not widget._explicit:
            widget.show()

    def addPermanentWidget(self, widget, stretch=0):
        return self.insertPermanentWidget(len(self._q_permanent), widget, stretch)

    def insertPermanentWidget(self, index, widget, stretch=0):
        if not 0 <= index <= len(self._q_permanent):
            return -1
        self._q_permanent.insert(index, widget)
        self._q_bar_layout.insertWidget(len(self._q_normal) + 1 + index, widget, stretch)
        self._q_show_unless_hidden(widget)
        return index

    def removeWidget(self, widget):
        for group in (self._q_normal, self._q_permanent):
            if widget in group:
                group.remove(widget)
                self._q_bar_layout.removeWidget(widget)
                widget.hide()
                return

    def _q_hide_or_show(self):
        message = bool(self._q_message)
        for widget in self._q_normal:
            if message and widget.isVisible():
                widget.hide()
                widget._explicit = False
            elif not message and not widget._explicit:
                widget.show()
        self._q_bar_layout.invalidate()

    def isSizeGripEnabled(self):
        return self._q_grip is not None

    def setSizeGripEnabled(self, enabled):
        if bool(enabled) == (self._q_grip is not None):
            return
        if enabled:
            self._q_grip = QSizeGrip(self)
            self._q_grip.hide()
            self._q_bar_layout.addWidget(self._q_grip)
        else:
            grip, self._q_grip = self._q_grip, None
            self._q_bar_layout.removeWidget(grip)
            grip.setParent(None)
            grip.deleteLater()
        self._q_bar_layout.invalidate()

    def paintEvent(self, event):
        if not self._q_message:
            return
        painter = QPainter(self)
        self._init_painter(painter)
        l, t, r, b = self._q_bar_layout._margins()
        rect = QRect(6, t, max(0, self._w - 6), max(0, self._h - t - b))
        painter.drawText(rect, int(Qt.AlignLeading | Qt.AlignVCenter | Qt.TextSingleLine), self._q_message)

    def event(self, event):
        if _event_name(event) == "StyleChange":
            self._q_bar_layout.invalidate()
        return super().event(event)


class _MainLayout(QLayout):
    """Menu row, tool bars, central widget and status bar of a main window, from top to bottom."""

    def __init__(self, window):
        self._q_top = []
        self._q_bottom = []
        self._q_central = None
        self._q_status = None
        super().__init__(window)
        self.setContentsMargins(0, 0, 0, 0)

    def _q_all(self):
        out = list(self._q_top) + list(self._q_bottom)
        if self._q_central is not None:
            out.append(self._q_central)
        if self._q_status is not None:
            out.append(self._q_status)
        return out

    def count(self):
        return len(self._q_all())

    def itemAt(self, index):
        items = self._q_all()
        return items[index] if 0 <= index < len(items) else None

    def takeAt(self, index):
        item = self.itemAt(index)
        if item is None:
            return None
        for group in (self._q_top, self._q_bottom):
            if item in group:
                group.remove(item)
        if item is self._q_central:
            self._q_central = None
        if item is self._q_status:
            self._q_status = None
        return self._taken(item)

    def _replace(self, index, item):
        old = self.itemAt(index)
        for group in (self._q_top, self._q_bottom):
            if old in group:
                group[group.index(old)] = item
        if old is self._q_central:
            self._q_central = item
        if old is self._q_status:
            self._q_status = item

    def addItem(self, item):
        pass

    def _q_set(self, name, widget):
        old = getattr(self, name)
        if old is not None:
            self._taken(old)
            setattr(self, name, None)
        if widget is not None:
            self.addChildWidget(widget)
            setattr(self, name, self._hold(QWidgetItem(widget)))
        self.invalidate()

    def _q_add_bar(self, group, index, bar):
        self.addChildWidget(bar)
        item = self._hold(QWidgetItem(bar))
        group.insert(len(group) if index is None else index, item)
        self.invalidate()

    def _q_remove_bar(self, bar):
        for group in (self._q_top, self._q_bottom):
            for item in list(group):
                if item.widget() is bar:
                    group.remove(item)
                    self._taken(item)
                    self.invalidate()
                    return True
        return False

    def sizeHint(self):
        width = height = 0
        for item in self._q_all():
            hint = item.sizeHint()
            width = max(width, hint.width())
            height += hint.height()
        return QSize(width, height)

    def minimumSize(self):
        width = height = 0
        for item in self._q_all():
            least = item.minimumSize()
            width = max(width, least.width())
            height += least.height()
        return QSize(width, height)

    def maximumSize(self):
        return QSize(QLAYOUTSIZE_MAX, QLAYOUTSIZE_MAX)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        x, w = rect.x(), rect.width()
        top, bottom = rect.y(), rect.y() + rect.height()
        if self._q_status is not None and not self._q_status.isEmpty():
            h = self._q_status.sizeHint().height()
            bottom -= h
            self._q_status.setGeometry(QRect(x, bottom, w, h))
        for item in reversed(self._q_bottom):
            if not item.isEmpty():
                h = item.sizeHint().height()
                bottom -= h
                item.setGeometry(QRect(x, bottom, w, h))
        for item in self._q_top:
            if not item.isEmpty():
                h = item.sizeHint().height()
                item.setGeometry(QRect(x, top, w, h))
                top += h
        if self._q_central is not None:
            self._q_central.setGeometry(QRect(x, top, w, max(0, bottom - top)))


_TOP_AREA, _BOTTOM_AREA = 4, 8


class QMainWindow(QWidget):
    _main_candidate = True
    iconSizeChanged = Signal(object)
    toolButtonStyleChanged = Signal(object)

    def __init__(self, parent=None, flags=None, *args, **kwargs):
        if flags is None and isinstance(parent, QWidget):
            flags = int(Qt.Window)
        super().__init__(parent, flags)
        self._q_icon_size = QSize(24, 24)
        self._q_button_style = Qt.ToolButtonIconOnly
        self._q_areas = {}
        self._q_menu_widget = None
        self._q_doc_mode = False
        self._q_main_layout = _MainLayout(self)

    # Central widget, menu and status bar

    def centralWidget(self):
        item = self._q_main_layout._q_central
        return item.widget() if item is not None else None

    def setCentralWidget(self, widget):
        old = self.centralWidget()
        if old is widget:
            return
        self._q_main_layout._q_set("_q_central", widget)
        if old is not None:
            old.hide()
            old.setParent(None)
            old.deleteLater()

    def takeCentralWidget(self):
        old = self.centralWidget()
        if old is not None:
            self._q_main_layout._q_set("_q_central", None)
            old.setParent(None)
        return old

    def menuWidget(self):
        return self._q_main_layout.menuBar()

    def setMenuWidget(self, widget):
        old = self._q_main_layout.menuBar()
        if old is widget:
            return
        if old is not None:
            old.hide()
            old.setParent(None)
            old.deleteLater()
        self._q_main_layout.setMenuBar(widget)
        if widget is not None:
            widget.show()
        self._q_main_layout.invalidate()

    def menuBar(self):
        bar = self._q_main_layout.menuBar()
        if bar is None:
            from ._menus import QMenuBar
            bar = QMenuBar(self)
            self.setMenuBar(bar)
        return bar

    def setMenuBar(self, bar):
        self.setMenuWidget(bar)

    def statusBar(self):
        item = self._q_main_layout._q_status
        if item is None:
            bar = QStatusBar(self)
            self.setStatusBar(bar)
            return bar
        return item.widget()

    def setStatusBar(self, bar):
        item = self._q_main_layout._q_status
        old = item.widget() if item is not None else None
        if old is bar:
            return
        self._q_main_layout._q_set("_q_status", bar)
        if old is not None:
            old.hide()
            old.setParent(None)
            old.deleteLater()
        if bar is not None:
            bar.show()

    # Tool bars

    def addToolBar(self, *args):
        area, bar = _TOP_AREA, None
        for arg in args:
            if isinstance(arg, QToolBar):
                bar = arg
            elif isinstance(arg, str):
                bar = QToolBar(arg, self)
                bar.setObjectName(arg)
            else:
                area = int(arg)
        self._q_place_bar(area, None, bar)
        return bar

    def insertToolBar(self, before, bar):
        area = self._q_areas.get(before, _TOP_AREA)
        group = self._q_main_layout._q_top if area == _TOP_AREA else self._q_main_layout._q_bottom
        index = next((i for i, item in enumerate(group) if item.widget() is before), None)
        self._q_place_bar(area, index, bar)

    def _q_place_bar(self, area, index, bar):
        layout = self._q_main_layout
        if area not in (_TOP_AREA, _BOTTOM_AREA):
            raise NotImplementedError("only the top and bottom tool bar areas exist")
        layout._q_remove_bar(bar)
        layout._q_add_bar(layout._q_top if area == _TOP_AREA else layout._q_bottom, index, bar)
        self._q_areas[bar] = area
        bar.show()

    def removeToolBar(self, bar):
        if self._q_main_layout._q_remove_bar(bar):
            self._q_areas.pop(bar, None)
            bar.hide()

    def toolBarArea(self, bar):
        area = self._q_areas.get(bar)
        if area is None:
            return Qt.NoToolBarArea
        return Qt.TopToolBarArea if area == _TOP_AREA else Qt.BottomToolBarArea

    def addToolBarBreak(self, area=None):
        pass

    # Properties

    def iconSize(self):
        return QSize(self._q_icon_size)

    def setIconSize(self, size):
        self._q_icon_size = QSize(size)
        for bar in self._q_areas:
            bar.setIconSize(size)
        self.iconSizeChanged.emit(QSize(size))

    def toolButtonStyle(self):
        return self._q_button_style

    def setToolButtonStyle(self, style):
        self._q_button_style = style
        for bar in self._q_areas:
            bar.setToolButtonStyle(style)
        self.toolButtonStyleChanged.emit(style)

    def documentMode(self):
        return self._q_doc_mode

    def setDocumentMode(self, enabled):
        self._q_doc_mode = bool(enabled)

    def isAnimated(self):
        return True

    # Context menu with a switch for each tool bar

    def createPopupMenu(self):
        from ._menus import QMenu
        menu = QMenu(self)
        for bar in self._q_areas:
            menu.addAction(bar.toggleViewAction())
        return menu if not menu.isEmpty() else None

    def contextMenuEvent(self, event):
        menu = self.createPopupMenu()
        if menu is not None:
            menu.exec(event.globalPos())
            event.accept()


__all__ = ["QAbstractSlider", "QScrollBar", "QAbstractScrollArea", "QScrollArea", "QStackedWidget", "QSizeGrip",
           "QToolBar", "QStatusBar", "QMainWindow", "QSplitter", "QSplitterHandle", "QTabBar", "QTabWidget"]
