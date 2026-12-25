"""Menus and tool tips: QMenu, QMenuBar, QWidgetAction and QToolTip.

A menu is a popup window that lays out and paints its actions itself. The menu bar does the same for its titles.
Both follow the geometry, the signal order and the keyboard behaviour of Qt with the application's style sheet."""

import html
import re
import weakref

from . import _qss
from ._base import Qt
from ._core import QEvent, QObject, Signal, is_valid
from ._geom import QPoint, QPointF, QPolygonF, QRect, QSize
from ._gui import QAction, QCursor, QIcon
from ._paint import QColor, QPainter
from ._widget import GUI, QApplication, QSizePolicy, QWidget

__all__ = ["QMenu", "QMenuBar", "QWidgetAction", "QToolTip"]

SUB_POPUP_DELAY = 225
PRESS_POPUP_DELAY = 20
ICON_SIZE = 16
SUB_OVERLAP = 2
TIP_SHOW_MS = 10000
TIP_OFFSET = (4, 18)

# The check mark Qt draws in a menu item, as offsets from the top left corner of the item.
CHECK_PIXELS = ((10, 10), (9, 11), (10, 11), (4, 12), (8, 12), (9, 12), (10, 12), (4, 13), (5, 13), (7, 13),
                (8, 13), (9, 13), (4, 14), (5, 14), (6, 14), (7, 14), (8, 14), (5, 15), (6, 15), (7, 15), (6, 16))

_KEY = {name: int(getattr(Qt, "Key_" + name)) for name in (
    "Up", "Down", "Left", "Right", "Return", "Enter", "Escape", "Tab", "Backtab", "Alt", "Space")}

# The look a menu and a menu bar have when the application gives them no rules of their own.
_BASE_SHEET = """
QMenu { background-color: #f0f0f0; border: 1px solid #a0a0a0; padding: 3px 0px; }
QMenu::item { padding: 4px 24px 4px 24px; }
QMenu::item:selected { background-color: #cce4f7; }
QMenu::item:disabled { color: #a0a0a0; }
QMenu::separator { height: 1px; background-color: #bdbdbd; margin: 3px 0px; }
QMenuBar::item { padding: 3px 8px; }
QMenuBar::item:selected { background-color: #cce4f7; }
QMenuBar::item:disabled { color: #a0a0a0; }
"""

# The menu bars that exist. The set does not keep one the program dropped.
_BARS = weakref.WeakSet()


def _ints(values):
    return tuple(int(round(v)) for v in values)


def _mnemonic(text):
    """(text as shown, index of the underlined letter or -1, that letter in lower case or "")."""
    shown = []
    index = -1
    letter = ""
    i = 0
    while i < len(text):
        char = text[i]
        if char == "&":
            if i + 1 < len(text):
                if text[i + 1] == "&":
                    shown.append("&")
                    i += 2
                    continue
                if index < 0:
                    index = len(shown)
                    letter = text[i + 1].lower()
            i += 1
            continue
        shown.append(char)
        i += 1
    return "".join(shown), index, letter


def _key_letter(event):
    text = event.text()
    if text and text.isprintable() and not text.isspace():
        return text[0].lower()
    key = int(event.key())
    if 32 < key < 127:
        return chr(key).lower()
    return ""


def _is_plain_separator(action):
    return action.isSeparator() and not action.text()


def _selectable(action):
    return action.isVisible() and not action.isSeparator() and action.isEnabled()


# ------------------------------------------------------------------------------------------------ QWidgetAction

class QWidgetAction(QAction):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._default = None
        self._default_used = False
        self._created = []

    def setDefaultWidget(self, widget):
        if widget is self._default:
            return
        self._default = widget
        self._default_used = False
        if widget is not None:
            self.setVisible(not (widget.isHidden() and widget._explicit))
            widget.hide()

    def defaultWidget(self):
        return self._default

    def _changed(self):
        # The widgets take the enabled state of the action at every change of it, also at a change of
        # something else.
        for widget in [self._default] + self._created:
            if widget is not None and is_valid(widget):
                widget.setEnabled(self.isEnabled())
        super()._changed()

    def requestWidget(self, parent):
        if self._default is not None and not self._default_used:
            self._default_used = True
            if self._default.parentWidget() is not parent:
                self._default.setParent(parent)
            return self._default
        widget = self.createWidget(parent)
        if widget is not None:
            self._created.append(widget)
        return widget

    def createWidget(self, parent):
        return None

    def releaseWidget(self, widget):
        if widget is self._default:
            widget.hide()
            self._default_used = False
        elif widget in self._created:
            self._created.remove(widget)
            self.deleteWidget(widget)

    def deleteWidget(self, widget):
        widget.hide()
        widget.deleteLater()


# --------------------------------------------------------------------------------------------------- QToolTip

class _TipLabel(QWidget):
    """The window of a tool tip. The `QToolTip` rules of the style sheet style it."""

    _auto_styled = True
    _class_names = ("QToolTip", "QLabel", "QWidget")

    def __init__(self):
        super().__init__(None, Qt.ToolTip)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._lines = []

    def _qss_classes(self):
        return self._class_names

    def set_text(self, text):
        self._lines = text.split("\n")
        style = self._base_style()
        top, right, bottom, left = _ints(style.insets())
        fm = self.fontMetrics()
        width = max(fm.horizontalAdvance(line) for line in self._lines)
        self.resize(width + 2 * 10 + left + right + 2, len(self._lines) * fm.height() + 2 * 10 + top + bottom)

    def paintEvent(self, event):
        painter = QPainter(self)
        style = self._style()
        top, right, bottom, left = _ints(style.insets())
        fm = self.fontMetrics()
        painter.setFont(self.font())
        painter.setPen(self._text_color(style))
        for i, line in enumerate(self._lines):
            painter.drawText(QPoint(left + 11, top + 10 + fm.ascent() + i * fm.height()), line)
        painter.end()


def _tip_plain_text(text):
    if re.match(r"\s*<[a-zA-Z!/]", text):
        text = re.sub(r"<\s*br\s*/?>", "\n", text, flags=re.I)
        return html.unescape(re.sub(r"<[^>]*>", "", text))
    return text


class QToolTip:
    _label = None
    _timer = None
    _text = ""
    _font = None
    _palette = None

    @staticmethod
    def showText(pos, text, widget=None, rect=None, msecShowTime=-1):
        QToolTip._cancel()
        if not text:
            QToolTip.hideText()
            return
        label = QToolTip._label
        if label is None or label.__dict__.get("_deleted"):
            label = QToolTip._label = _TipLabel()
            if QToolTip._font is not None:
                label.setFont(QToolTip._font)
            if QToolTip._palette is not None:
                label.setPalette(QToolTip._palette)
        plain = _tip_plain_text(text)
        QToolTip._text = text
        label.set_text(plain)
        screen = GUI.screen_size()
        x, y = pos.x() + TIP_OFFSET[0], pos.y() + TIP_OFFSET[1]
        if x + label.width() > screen.width() - 1:
            x -= TIP_OFFSET[0] + label.width()
        if y + label.height() > screen.height() - 1:
            y -= 24 + label.height()
        x = max(0, min(x, screen.width() - label.width()))
        y = max(0, min(y, screen.height() - label.height()))
        label.move(x, y)
        label.show()
        label.raise_()
        GUI.tip_widget = widget
        ms = int(msecShowTime)
        if ms < 0:
            ms = TIP_SHOW_MS + 40 * max(0, len(plain) - 100)
        QToolTip._timer = GUI.timers.set_timeout(QToolTip.hideText, ms)

    @staticmethod
    def _cancel():
        if QToolTip._timer is not None:
            GUI.timers.clear_timeout(QToolTip._timer)
            QToolTip._timer = None

    @staticmethod
    def hideText():
        QToolTip._cancel()
        GUI.tip_widget = None
        label = QToolTip._label
        if label is not None and not label.__dict__.get("_deleted") and label.isVisible():
            label.hide()
        QToolTip._text = ""

    @staticmethod
    def isVisible():
        label = QToolTip._label
        return label is not None and not label.__dict__.get("_deleted") and label.isVisible()

    @staticmethod
    def text():
        return QToolTip._text if QToolTip.isVisible() else ""

    @staticmethod
    def font():
        from ._paint import QFont
        label = QToolTip._label
        if label is not None and not label.__dict__.get("_deleted"):
            return label.font()
        return QToolTip._font if QToolTip._font is not None else QFont(QApplication.font())

    @staticmethod
    def setFont(font):
        from ._paint import QFont
        QToolTip._font = QFont(font)
        label = QToolTip._label
        if label is not None and not label.__dict__.get("_deleted"):
            label.setFont(font)

    @staticmethod
    def palette():
        from ._gui import QPalette
        if QToolTip._palette is not None:
            return QPalette(QToolTip._palette)
        return QPalette(QApplication.palette())

    @staticmethod
    def setPalette(palette):
        from ._gui import QPalette
        QToolTip._palette = QPalette(palette)
        label = QToolTip._label
        if label is not None and not label.__dict__.get("_deleted"):
            label.setPalette(palette)


GUI.tooltip = QToolTip


# --------------------------------------------------------------------------------------------------- hooks

class _MenuFilter(QObject):
    """Alt and Alt+letter reach the menu bar of the active window before any widget sees them."""

    def __init__(self):
        super().__init__(None)
        self.alt_alone = False

    def eventFilter(self, receiver, event):
        kind = int(event.type())
        if kind == int(QEvent.KeyPress):
            key = int(event.key())
            if key == _KEY["Alt"]:
                self.alt_alone = not GUI.popups and not event.isAutoRepeat()
                return False
            self.alt_alone = False
            if int(event.modifiers()) & int(Qt.AltModifier) and not GUI.popups:
                bar = _active_bar()
                if bar is not None and bar._q_open_by_letter(_key_letter(event)):
                    event.accept()
                    return True
        elif kind == int(QEvent.ShortcutOverride):
            if int(event.modifiers()) & int(Qt.AltModifier) and not GUI.popups and int(event.key()) != _KEY["Alt"]:
                bar = _active_bar()
                if bar is not None and bar._q_has_letter(_key_letter(event)):
                    event.accept()
                    return True
        elif kind == int(QEvent.KeyRelease):
            if int(event.key()) == _KEY["Alt"] and self.alt_alone:
                self.alt_alone = False
                bar = _active_bar()
                if bar is not None:
                    bar._q_toggle_keyboard()
                    return True
        return False


_FILTER = None
_POLL = {"pos": None}


def _active_bar():
    for bar in list(_BARS):
        if bar.__dict__.get("_deleted"):
            _BARS.remove(bar)
    window = GUI.active or GUI.main_window
    found = None
    for bar in _BARS:
        if bar._vis and bar.isEnabled() and bar._q_window() is window:
            found = bar
            break
    return found


def _poll_mouse():
    """A menu bar with an open menu follows the pointer over its titles. The window system sends no move to
    the bar while the popup is open, so the position is looked at here."""
    app = QApplication.instance()
    if app is None or not GUI.popups:
        return
    pos = app._mouse_pos
    key = (pos.x(), pos.y())
    if key == _POLL["pos"]:
        return
    _POLL["pos"] = key
    for bar in list(_BARS):
        if not bar.__dict__.get("_deleted"):
            bar._q_follow_pointer(pos)


def _ensure_hooks():
    global _FILTER
    if _FILTER is None or _FILTER.__dict__.get("_deleted"):
        _FILTER = _MenuFilter()
    if _FILTER not in GUI.filters:
        GUI.filters.append(_FILTER)
    if _poll_mouse not in GUI.idle_hooks:
        GUI.idle_hooks.append(_poll_mouse)
    if not getattr(GUI, "_menus_sheet", False):
        GUI._menus_sheet = True
        GUI.add_base_sheet(_BASE_SHEET)


# -------------------------------------------------------------------------------------------------------- QMenu

class _ExecDescriptor:
    """`menu.exec(pos)` on an instance and `QMenu.exec(actions, pos)` on the class."""

    def __get__(self, obj, owner=None):
        if obj is None:
            return _exec_actions
        return obj._q_exec


def _exec_actions(actions, pos, at=None, parent=None):
    menu = QMenu(parent)
    menu.addActions(actions)
    try:
        return menu._q_exec(pos, at)
    finally:
        menu.deleteLater()


class QMenu(QWidget):
    triggered = Signal(object)
    hovered = Signal(object)
    aboutToShow = Signal()
    aboutToHide = Signal()

    _is_menu = True
    _auto_styled = True
    _q_box_in_paint = True

    def __init__(self, *args):
        title = ""
        parent = None
        for arg in args:
            if isinstance(arg, str):
                title = arg
            elif isinstance(arg, QWidget):
                parent = arg
        super().__init__(parent, Qt.Popup)
        _ensure_hooks()
        self._q_action = QAction(title, self)
        self._q_action._menu = self
        self._q_cache = None
        self._q_widgets = {}
        self._q_conns = {}
        self._current = None
        self._q_sub = None
        self._caused = None
        self._q_anchor = None
        self._q_timer = None
        self._q_pressed = False
        self._q_sync_action = None
        self._q_collapse = True
        self._q_tips = False
        self._q_default = None
        self._q_tear_off = False
        self.setMouseTracking(True)

    # Title and the action that stands for the menu

    def menuAction(self):
        return self._q_action

    def title(self):
        return self._q_action.text()

    def setTitle(self, title):
        self._q_action.setText(title)

    def icon(self):
        return self._q_action.icon()

    def setIcon(self, icon):
        self._q_action.setIcon(icon)

    # Adding and removing

    def addMenu(self, *args):
        if args and isinstance(args[0], QMenu):
            self.addAction(args[0].menuAction())
            return args[0].menuAction()
        menu = QMenu(*[a for a in args if isinstance(a, str)], self)
        icon = next((a for a in args if not isinstance(a, str)), None)
        if icon is not None:
            menu.setIcon(icon)
        self.addAction(menu.menuAction())
        return menu

    def insertMenu(self, before, menu):
        self.insertAction(before, menu.menuAction())
        return menu.menuAction()

    def addSeparator(self):
        return self.insertSeparator(None)

    def insertSeparator(self, before):
        action = QAction(self)
        action.setSeparator(True)
        self.insertAction(before, action)
        return action

    def addSection(self, *args):
        return self.insertSection(None, *args)

    def insertSection(self, before, *args):
        action = QAction(*args, self)
        action.setSeparator(True)
        self.insertAction(before, action)
        return action

    def clear(self):
        for action in list(self._actions):
            self.removeAction(action)
            if action.parent() is self and not action._widgets:
                action.deleteLater()

    def isEmpty(self):
        return not any(a.isVisible() and not a.isSeparator() for a in self._actions)

    def setSeparatorsCollapsible(self, collapse):
        self._q_collapse = bool(collapse)
        self._q_changed()

    def separatorsCollapsible(self):
        return self._q_collapse

    def setToolTipsVisible(self, visible):
        self._q_tips = bool(visible)

    def toolTipsVisible(self):
        return self._q_tips

    def setTearOffEnabled(self, enabled):
        self._q_tear_off = bool(enabled)

    def isTearOffEnabled(self):
        return self._q_tear_off

    def isTearOffMenuVisible(self):
        return False

    def hideTearOffMenu(self):
        pass

    def setDefaultAction(self, action):
        self._q_default = action
        self.update()

    def defaultAction(self):
        return self._q_default

    def columnCount(self):
        return self._q_compute()[2]

    # Geometry

    def _q_item_style(self, sub, states=frozenset()):
        return _qss.resolve(self, sub, states)

    def _q_widget_size(self, widget):
        hint = widget.sizeHint()
        least = widget.minimumSizeHint()
        width = max(hint.width(), least.width(), widget.minimumWidth())
        height = max(hint.height(), least.height(), widget.minimumHeight())
        if width <= 0 or height <= 0:
            width, height = max(width, widget.width()), max(height, widget.height())
        return min(width, widget.maximumWidth()), min(height, widget.maximumHeight())

    def _q_compute(self):
        """(rectangle of every shown action, size of the menu, number of columns, the shown actions)."""
        if self._q_cache is not None:
            return self._q_cache
        style = self._base_style()
        top, right, bottom, left = _ints(style.insets())
        vmargin = int(round(style.padding()[2]))
        frame = int(round(style.border_widths()[2]))
        fm = self.fontMetrics()
        item = _qss.resolve(self, "item", frozenset())
        it, ir, ib, il = _ints(item.insets())
        sep = _qss.resolve(self, "separator", frozenset())
        sep_top, _, sep_bottom, _ = _ints(sep.margins())
        sep_height = int(round(sep.length("height", 1.0)))

        shown = []
        previous_plain = True
        for action in self._actions:
            if not action.isVisible():
                continue
            plain = _is_plain_separator(action)
            if plain and self._q_collapse and previous_plain:
                continue
            shown.append(action)
            previous_plain = plain
        while self._q_collapse and shown and _is_plain_separator(shown[-1]):
            shown.pop()

        entries = [a for a in shown if not a.isSeparator()]
        has_icon = any(not a.icon().isNull() for a in entries)
        has_check = any(a.isCheckable() for a in entries)

        def tab_text(action):
            label, _, tab = action.text().partition("\t")
            if tab:
                return tab
            return action.shortcut().toString() if not action.shortcut().isEmpty() else ""

        tab_width = max([fm.horizontalAdvance(tab_text(a)) for a in entries] + [0])

        sizes = []
        for action in shown:
            if action.isSeparator():
                sizes.append((0, sep_height + sep_top + sep_bottom))
                continue
            widget = self._q_widgets.get(action)
            if widget is not None:
                sizes.append(self._q_widget_size(widget))
                continue
            own_icon = not action.icon().isNull()
            if own_icon or (has_icon and has_check):
                column = 24
            elif has_icon:
                column = 20
            elif has_check:
                column = 18
            else:
                column = 0
            label = _mnemonic(action.text().partition("\t")[0])[0]
            tab = tab_text(action)
            width = fm.horizontalAdvance(label) + il + ir + column + tab_width + (12 if tab else 0)
            height = it + ib + max(fm.height(), ICON_SIZE if own_icon else 0)
            sizes.append((width, height))

        limit = GUI.screen_size().height() - (vmargin + frame)
        columns = [[]]
        y = top
        bottoms = [top]
        for action, (width, height) in zip(shown, sizes):
            if columns[-1] and y + height + vmargin > limit:
                columns.append([])
                y = top
                bottoms.append(top)
            columns[-1].append((action, y, width, height))
            y += height
            bottoms[-1] = y
        rects = {}
        x = left
        for column in columns:
            column_width = max([w for _, _, w, _ in column] + [0])
            for action, ay, _, height in column:
                rects[action] = QRect(x, ay, column_width, height)
            x += column_width
        self._q_cache = (rects, QSize(x + right, max(bottoms) + bottom), len(columns), shown, tab_width)
        return self._q_cache

    def _q_changed(self):
        self._q_cache = None
        self.update()
        self.updateGeometry()

    def updateGeometry(self):
        self._q_cache = None
        super().updateGeometry()
        if self._vis:
            self.resize(self.sizeHint())
            self._q_place_widgets()

    def sizeHint(self):
        return QSize(self._q_compute()[1])

    def actionGeometry(self, action):
        rect = self._q_compute()[0].get(action)
        return QRect(rect) if rect is not None else QRect()

    def actionAt(self, pos):
        for action, rect in self._q_compute()[0].items():
            if rect.contains(pos) and not rect.isEmpty():
                return action
        return None

    def _q_place_widgets(self):
        rects = self._q_compute()[0]
        for action, widget in self._q_widgets.items():
            rect = rects.get(action)
            if rect is None or rect.isEmpty():
                widget.hide()
            else:
                widget.setGeometry(rect)
                widget.show()

    # Actions

    def actionEvent(self, event):
        kind = int(event.type())
        action = event.action()
        if kind == int(QEvent.ActionAdded):
            self._q_connect(action)
            if isinstance(action, QWidgetAction):
                widget = action.requestWidget(self)
                if widget is not None:
                    self._q_widgets[action] = widget
        elif kind == int(QEvent.ActionRemoved):
            self._q_disconnect(action)
            widget = self._q_widgets.pop(action, None)
            if widget is not None and isinstance(action, QWidgetAction):
                action.releaseWidget(widget)
            if self._current is action:
                self._q_set_current(None)
        self._q_changed()

    def _q_connect(self, action):
        if action in self._q_conns:
            return
        trigger = lambda checked=False, a=action: self.triggered.emit(a)  # noqa: E731
        hover = lambda a=action: self.hovered.emit(a)  # noqa: E731
        self._q_conns[action] = (trigger, hover)
        action.triggered.connect(trigger)
        action.hovered.connect(hover)

    def _q_disconnect(self, action):
        pair = self._q_conns.pop(action, None)
        if pair is not None:
            action.triggered.disconnect(pair[0])
            action.hovered.disconnect(pair[1])

    def changeEvent(self, event):
        if int(event.type()) == int(QEvent.EnabledChange):
            self._q_action.setEnabled(self.isEnabled())

    # The current action

    def activeAction(self):
        return self._current

    def setActiveAction(self, action):
        self._q_set_current(action, 0)

    def _q_emit_up(self, action):
        caused = self._caused
        while isinstance(caused, QMenu):
            caused.hovered.emit(action)
            caused = caused._caused
        if isinstance(caused, QMenuBar):
            caused.hovered.emit(action)

    def _q_set_current(self, action, popup=-1):
        if action is not None and not _selectable(action):
            action = None
        if action is self._current:
            if action is not None and popup >= 0 and action.menu() is not None and self._q_timer is None \
                    and not self._q_sub_open():
                self._q_arm(action, popup)
            return
        self._q_cancel_timer()
        if self._q_sub is not None:
            self._q_sub.hide()
            self._q_sub = None
        self._current = action
        if action is not None:
            action.activate(QAction.Hover)
            self._q_emit_up(action)
            if popup >= 0 and action.menu() is not None:
                self._q_arm(action, popup)
        self.update()

    def _q_sub_open(self):
        return self._q_sub is not None and self._q_sub._vis

    def _q_arm(self, action, ms):
        def open_it():
            self._q_timer = None
            if self._vis and self._current is action:
                self._q_popup_action(action, False)
        self._q_timer = GUI.timers.set_timeout(open_it, ms)

    def _q_cancel_timer(self):
        if self._q_timer is not None:
            GUI.timers.clear_timeout(self._q_timer)
            self._q_timer = None

    def _q_set_first_active(self):
        for action in self._q_compute()[3]:
            if _selectable(action):
                self._q_set_current(action)
                return

    def _q_step(self, direction):
        items = [a for a in self._q_compute()[3] if _selectable(a)]
        if not items:
            return
        if self._current in items:
            index = (items.index(self._current) + direction) % len(items)
        else:
            index = 0 if direction > 0 else len(items) - 1
        self._q_set_current(items[index])

    # Submenus

    def _q_popup_action(self, action, first):
        sub = action.menu()
        if sub is None or not action.isEnabled() or not self._vis:
            return
        if self._q_sub is not None and self._q_sub is not sub:
            self._q_sub.hide()
        self._q_sub = sub
        if not sub._vis:
            rect = self.actionGeometry(action)
            sub._caused = self
            sub._q_anchor = self._x + rect.x()
            top = int(round(sub._base_style().insets()[0]))
            sub.popup(QPoint(self._x + rect.x() + rect.width() - SUB_OVERLAP, self._y + rect.y() - top))
            sub._q_anchor = None
        if first:
            sub._q_set_first_active()

    # Showing

    def popup(self, pos, at=None):
        _ensure_hooks()
        if self._vis:
            return
        self.aboutToShow.emit()
        size = self.sizeHint()
        x, y = pos.x(), pos.y()
        if at is not None:
            y -= self.actionGeometry(at).y()
        screen = GUI.screen_size()
        if self._q_anchor is not None and x + size.width() > screen.width():
            x = self._q_anchor - size.width()
        x = max(0, min(x, screen.width() - size.width()))
        y = max(0, min(y, screen.height() - size.height()))
        self.resize(size)
        self.move(x, y)
        self.show()

    def _q_exec(self, pos=None, at=None):
        if pos is None:
            pos = QCursor.pos()
        self._q_sync_action = None
        self.popup(pos, at)
        if GUI.host is not None:
            GUI.run_loop(lambda: not self._vis or bool(self.__dict__.get("_deleted")))
        action, self._q_sync_action = self._q_sync_action, None
        return action

    exec = _ExecDescriptor()
    exec_ = exec

    def showEvent(self, event):
        self._q_place_widgets()

    def hideEvent(self, event):
        self._q_cancel_timer()
        if self._q_sub is not None:
            self._q_sub.hide()
            self._q_sub = None
        self._current = None
        self._q_pressed = False
        caused = self._caused
        self.aboutToHide.emit()
        if isinstance(caused, QMenu):
            if caused._q_sub is self:
                caused._q_sub = None
        elif isinstance(caused, QMenuBar):
            caused._q_menu_hidden(self)
        self._caused = None
        self.update()

    # Triggering

    def _q_trigger(self, action):
        if not _selectable(action):
            return
        chain = []
        seen = self
        while isinstance(seen, QMenu):
            chain.append(seen)
            seen = seen._caused
        bar = seen if isinstance(seen, QMenuBar) else None
        for menu in chain:
            menu._q_sync_action = action
        for menu in chain:
            menu.hide()
        action.activate(QAction.Trigger)
        for menu in chain[1:]:
            menu.triggered.emit(action)
        if bar is not None:
            bar.triggered.emit(action)

    def _q_choose(self, action):
        """Return or a mnemonic on an item: a submenu opens, any other action runs."""
        if action.menu() is not None:
            self._q_set_current(action)
            self._q_popup_action(action, True)
        else:
            self._q_trigger(action)

    # Painting

    def _q_item_states(self, action):
        states = set()
        if not action.isEnabled():
            states.add("disabled")
        elif action is self._current:
            states.add("selected")
        if action.isCheckable():
            states.add("checked" if action.isChecked() else "unchecked")
        if action is self._q_default:
            states.add("default")
        if action.menu() is not None and action.menu()._vis:
            states.add("open")
        return frozenset(states)

    def paintEvent(self, event):
        rects, shown = self._q_compute()[0], self._q_compute()[3]
        painter = QPainter(self)
        painter.setFont(self.font())
        menu_style = self._style()
        fm = self.fontMetrics()
        has_icon = any(not a.icon().isNull() for a in shown if not a.isSeparator())
        has_check = any(a.isCheckable() for a in shown if not a.isSeparator())
        offset = 20 if has_icon else (14 if has_check else 0)
        for action in shown:
            rect = rects[action]
            if rect.isEmpty() or action in self._q_widgets:
                continue
            if action.isSeparator():
                self._q_paint_separator(painter, rect)
            else:
                self._q_paint_item(painter, action, rect, menu_style, fm, offset)
        painter.end()

    def _q_paint_separator(self, painter, rect):
        style = _qss.resolve(self, "separator", frozenset())
        _qss.draw_box(painter, rect, style)

    def _q_paint_item(self, painter, action, rect, menu_style, fm, offset):
        style = _qss.resolve(self, "item", self._q_item_states(action))
        _qss.draw_box(painter, rect, style)
        color = style.color("color") or self._text_color(menu_style)
        top, right, bottom, left = _ints(style.insets())
        label, _, tab = action.text().partition("\t")
        if not tab and not action.shortcut().isEmpty():
            tab = action.shortcut().toString()
        shown, index, _ = _mnemonic(label)
        baseline = rect.y() + top + fm.ascent()
        text_x = rect.x() + left + offset
        painter.setPen(color)
        painter.drawText(QPoint(text_x, baseline), shown)
        if index >= 0:
            underline = QRect(text_x + fm.horizontalAdvance(shown[:index]), baseline + 2,
                              fm.horizontalAdvance(shown[index]), 1)
            painter.fillRect(underline, color)
        if tab:
            painter.drawText(QPoint(rect.x() + rect.width() - right - self._q_compute()[4] - 1, baseline), tab)
        if not action.icon().isNull():
            mode = QIcon.Disabled if not action.isEnabled() else QIcon.Normal
            action.icon().paint(painter, QRect(rect.x() + 4, rect.y() + 5, ICON_SIZE, ICON_SIZE), Qt.AlignCenter,
                                mode)
        elif action.isCheckable() and action.isChecked():
            for dx, dy in CHECK_PIXELS:
                painter.fillRect(QRect(rect.x() + dx, rect.y() + dy, 1, 1), color)
        if action.menu() is not None:
            tip_x = rect.x() + rect.width() - 11.5
            mid = rect.y() + rect.height() / 2.0 - 0.5
            arrow = QColor(color)
            arrow.setAlpha(153)
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setPen(Qt.NoPen)
            painter.setBrush(arrow)
            painter.drawPolygon(QPolygonF([QPointF(tip_x - 4, mid - 3.75), QPointF(tip_x - 4, mid + 3.75),
                                           QPointF(tip_x, mid)]))
            painter.restore()

    # Mouse

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        event.accept()
        if not self.rect().contains(pos):
            self.close()
            return
        self._q_pressed = True
        action = self.actionAt(pos)
        if action is not None and _selectable(action):
            self._q_set_current(action, PRESS_POPUP_DELAY)

    def mouseReleaseEvent(self, event):
        event.accept()
        pressed, self._q_pressed = self._q_pressed, False
        if not pressed:
            return
        action = self.actionAt(event.position().toPoint())
        if action is not None and action is self._current and _selectable(action) and action.menu() is None:
            self._q_trigger(action)

    def mouseMoveEvent(self, event):
        event.accept()
        action = self.actionAt(event.position().toPoint())
        if action is None or not _selectable(action):
            if self._current is not None and not self._q_sub_open():
                self._q_set_current(None)
            return
        self._q_set_current(action, SUB_POPUP_DELAY)

    def leaveEvent(self, event):
        if self._current is not None and not self._q_sub_open():
            self._q_set_current(None)

    # Keys

    def keyPressEvent(self, event):
        key = int(event.key())
        event.accept()
        if key in (_KEY["Down"], _KEY["Tab"]):
            self._q_step(1)
        elif key in (_KEY["Up"], _KEY["Backtab"]):
            self._q_step(-1)
        elif key == _KEY["Right"]:
            current = self._current
            if current is not None and current.menu() is not None and current.isEnabled():
                self._q_popup_action(current, True)
            elif isinstance(self._q_root(), QMenuBar):
                self._q_root()._q_move(1, True)
        elif key == _KEY["Left"]:
            if isinstance(self._caused, QMenu):
                self.hide()
            elif isinstance(self._caused, QMenuBar):
                self._caused._q_move(-1, True)
        elif key == _KEY["Escape"]:
            caused = self._caused
            if isinstance(caused, QMenuBar):
                caused._q_keep = True
            self.hide()
        elif key in (_KEY["Return"], _KEY["Enter"]):
            if self._current is not None:
                self._q_choose(self._current)
        else:
            letter = _key_letter(event)
            matches = [a for a in self._q_compute()[3]
                       if letter and _selectable(a) and _mnemonic(a.text())[2] == letter]
            if len(matches) == 1:
                self._q_choose(matches[0])
            elif matches:
                after = matches.index(self._current) + 1 if self._current in matches else 0
                self._q_set_current(matches[after % len(matches)])
            else:
                event.ignore()

    def _q_root(self):
        seen = self
        while isinstance(seen, QMenu):
            seen = seen._caused
        return seen

    # Tool tips

    def event(self, event):
        if int(event.type()) == int(QEvent.ToolTip):
            action = self.actionAt(event.pos())
            if self._q_tips and action is not None and not action.isSeparator() and action.toolTip():
                QToolTip.showText(event.globalPos(), action.toolTip(), self, self.actionGeometry(action))
                event.accept()
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().event(event)


# ----------------------------------------------------------------------------------------------------- QMenuBar

class QMenuBar(QWidget):
    triggered = Signal(object)
    hovered = Signal(object)

    _auto_styled = True

    def __init__(self, parent=None):
        super().__init__(parent)
        _ensure_hooks()
        _BARS.add(self)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self._q_cache = None
        self._q_conns = {}
        self._active = None
        self._q_open = None
        self._q_keyboard = False
        self._q_keep = False
        self._q_switching = False
        self._q_pressed = None
        self._q_corner = None
        self._q_native = True

    # Adding

    def addMenu(self, *args):
        if args and isinstance(args[0], QMenu):
            self.addAction(args[0].menuAction())
            return args[0].menuAction()
        menu = QMenu(*[a for a in args if isinstance(a, str)], self)
        icon = next((a for a in args if not isinstance(a, str)), None)
        if icon is not None:
            menu.setIcon(icon)
        self.addAction(menu.menuAction())
        return menu

    def insertMenu(self, before, menu):
        self.insertAction(before, menu.menuAction())
        return menu.menuAction()

    def addSeparator(self):
        action = QAction(self)
        action.setSeparator(True)
        self.addAction(action)
        return action

    def insertSeparator(self, before):
        action = QAction(self)
        action.setSeparator(True)
        self.insertAction(before, action)
        return action

    def clear(self):
        for action in list(self._actions):
            self.removeAction(action)

    def setNativeMenuBar(self, native):
        self._q_native = bool(native)

    def isNativeMenuBar(self):
        return self._q_native

    def setDefaultUp(self, up):
        pass

    def isDefaultUp(self):
        return False

    def setCornerWidget(self, widget, corner=None):
        if self._q_corner is not None and self._q_corner is not widget:
            self._q_corner.hide()
        self._q_corner = widget
        if widget is not None:
            widget.setParent(self)
            widget.show()
            self._q_place_corner()

    def cornerWidget(self, corner=None):
        return self._q_corner

    def _q_place_corner(self):
        widget = self._q_corner
        if widget is not None:
            size = widget.sizeHint()
            widget.setGeometry(self._w - size.width(), max(0, (self._h - size.height()) // 2),
                               size.width(), size.height())

    def resizeEvent(self, event):
        self._q_place_corner()

    # Geometry

    def _q_compute(self):
        if self._q_cache is not None:
            return self._q_cache
        style = self._base_style()
        top, right, bottom, left = _ints(style.insets())
        spacing = int(round(style.length("spacing", 0.0)))
        item = _qss.resolve(self, "item", frozenset())
        it, ir, ib, il = _ints(item.insets())
        fm = self.fontMetrics()
        rects = {}
        x = left + spacing
        for action in self._actions:
            if not action.isVisible() or action.isSeparator():
                continue
            width = il + ir + fm.horizontalAdvance(_mnemonic(action.text())[0])
            rects[action] = QRect(x, top, width, it + ib + fm.height())
            x += width + spacing
        right_edge = max([r.x() + r.width() for r in rects.values()] + [0])
        bottom_edge = max([r.y() + r.height() for r in rects.values()] + [0])
        first = next(iter(rects.values()), None)
        hint = QSize(right_edge + left + right, bottom_edge + top + bottom)
        least = QSize(first.width() if first is not None else 0, bottom_edge)
        self._q_cache = (rects, hint, least)
        return self._q_cache

    def updateGeometry(self):
        self._q_cache = None
        super().updateGeometry()

    def sizeHint(self):
        return QSize(self._q_compute()[1])

    def minimumSizeHint(self):
        return QSize(self._q_compute()[2])

    def actionGeometry(self, action):
        rect = self._q_compute()[0].get(action)
        return QRect(rect) if rect is not None else QRect()

    def actionAt(self, pos):
        for action, rect in self._q_compute()[0].items():
            if rect.contains(pos):
                return action
        return None

    def actionEvent(self, event):
        action = event.action()
        kind = int(event.type())
        if kind == int(QEvent.ActionAdded):
            if action not in self._q_conns:
                slot = lambda a=action: self.hovered.emit(a)  # noqa: E731
                self._q_conns[action] = slot
                action.hovered.connect(slot)
        elif kind == int(QEvent.ActionRemoved):
            slot = self._q_conns.pop(action, None)
            if slot is not None:
                action.hovered.disconnect(slot)
            if self._active is action:
                self._q_clear_active()
        self._q_cache = None
        self.update()
        self.updateGeometry()

    # The active title

    def activeAction(self):
        return self._active

    def setActiveAction(self, action):
        self._q_set_active(action)

    def _q_set_active(self, action):
        if action is self._active:
            return
        self._active = action
        if action is not None:
            action.activate(QAction.Hover)
        self.update()

    def _q_clear_active(self):
        self._active = None
        self._q_keyboard = False
        self._q_sync_grab()
        self.update()

    def _q_pressed_outside(self):
        self._q_clear_active()

    def _q_sync_grab(self):
        if self._q_keyboard and self._q_open is None and self._active is not None:
            GUI.key_grab = self
        elif GUI.key_grab is self:
            GUI.key_grab = None

    def _q_menu_hidden(self, menu):
        if self._q_open is menu:
            self._q_open = None
        if self._q_switching:
            return
        if self._q_keep:
            self._q_keep = False
            self._q_keyboard = True
            self._q_sync_grab()
            self.update()
        else:
            self._q_clear_active()

    # Opening menus

    def _q_popup_menu(self, action, first=False):
        menu = action.menu()
        if menu is None or not action.isEnabled():
            return
        menu._caused = self
        self._q_open = menu
        self._q_sync_grab()
        rect = self.actionGeometry(action)
        menu.popup(self.mapToGlobal(QPoint(rect.x(), rect.y() + rect.height())))
        if first:
            menu._q_set_first_active()
        self.update()

    def _q_switch_to(self, action, first=False):
        old = self._q_open
        if old is not None:
            self._q_switching = True
            try:
                old.hide()
            finally:
                self._q_switching = False
        self._q_set_active(action)
        if action.menu() is not None:
            self._q_popup_menu(action, first)
        self._q_sync_grab()

    def _q_move(self, direction, first):
        titles = [a for a in self._q_compute()[0] if a.isEnabled()]
        if not titles:
            return
        if self._active in titles:
            index = (titles.index(self._active) + direction) % len(titles)
        else:
            index = 0 if direction > 0 else len(titles) - 1
        target = titles[index]
        self._q_keyboard = True
        if self._q_open is not None:
            self._q_switch_to(target, first)
        else:
            self._q_set_active(target)

    def _q_follow_pointer(self, pos):
        menu = self._q_open
        if menu is None or not menu._vis or self._q_pressed is not None:
            return
        widget = GUI.widget_at(pos.x(), pos.y())
        if widget is not self:
            return
        action = self.actionAt(self.mapFromGlobal(pos))
        if action is not None and action is not self._active and action.isEnabled():
            self._q_switch_to(action)

    # The keyboard

    def _q_toggle_keyboard(self):
        if self._active is not None and self._q_keyboard:
            self._q_clear_active()
            return
        titles = [a for a in self._q_compute()[0] if a.isEnabled()]
        if titles:
            self._q_keyboard = True
            self._q_set_active(titles[0])
            self._q_sync_grab()

    def _q_title_for(self, letter):
        if not letter:
            return None
        for action in self._q_compute()[0]:
            if action.isEnabled() and _mnemonic(action.text())[2] == letter:
                return action
        return None

    def _q_has_letter(self, letter):
        return self._q_title_for(letter) is not None

    def _q_open_by_letter(self, letter):
        action = self._q_title_for(letter)
        if action is None:
            return False
        self._q_keyboard = True
        if action.menu() is not None:
            if self._q_open is not None:
                self._q_switch_to(action, True)
            else:
                self._q_set_active(action)
                self._q_popup_menu(action, True)
        else:
            self._q_set_active(action)
            self._q_fire(action)
        return True

    def _q_fire(self, action):
        self._q_clear_active()
        self.triggered.emit(action)
        action.activate(QAction.Trigger)

    def keyPressEvent(self, event):
        key = int(event.key())
        event.accept()
        if key == _KEY["Right"]:
            self._q_move(1, False)
        elif key == _KEY["Left"]:
            self._q_move(-1, False)
        elif key in (_KEY["Down"], _KEY["Up"], _KEY["Return"], _KEY["Enter"], _KEY["Space"]):
            action = self._active
            if action is None:
                return
            if action.menu() is not None:
                self._q_popup_menu(action, True)
            elif key != _KEY["Down"] and key != _KEY["Up"]:
                self._q_fire(action)
        elif key == _KEY["Escape"]:
            self._q_clear_active()
        else:
            letter = _key_letter(event)
            if not self._q_open_by_letter(letter):
                event.ignore()

    # The mouse

    def mousePressEvent(self, event):
        event.accept()
        action = self.actionAt(event.position().toPoint())
        if action is None or not action.isEnabled():
            return
        self._q_pressed = action
        self._q_set_active(action)
        if action.menu() is not None:
            if self._q_open is not None and self._q_open is action.menu():
                self._q_open.hide()
            else:
                self._q_popup_menu(action)

    def mouseReleaseEvent(self, event):
        event.accept()
        pressed, self._q_pressed = self._q_pressed, None
        action = self.actionAt(event.position().toPoint())
        if pressed is not None and action is pressed and pressed.menu() is None and pressed.isEnabled():
            self._q_fire(pressed)

    def mouseMoveEvent(self, event):
        event.accept()
        action = self.actionAt(event.position().toPoint())
        if action is not None and not action.isEnabled():
            action = None
        if action is self._active:
            return
        if self._q_open is not None and action is not None:
            self._q_switch_to(action)
        elif self._q_open is None:
            if action is not None:
                self._q_set_active(action)
            elif not self._q_keyboard:
                self._q_clear_active()

    def leaveEvent(self, event):
        if self._q_open is None and not self._q_keyboard and self._q_pressed is None:
            self._q_clear_active()

    # Painting

    def paintEvent(self, event):
        rects = self._q_compute()[0]
        painter = QPainter(self)
        painter.setFont(self.font())
        menu_style = self._style()
        fm = self.fontMetrics()
        for action, rect in rects.items():
            states = set()
            if not action.isEnabled():
                states.add("disabled")
            elif action is self._active:
                states.add("selected")
                if self._q_open is not None and self._q_open is action.menu():
                    states.add("pressed")
            style = _qss.resolve(self, "item", frozenset(states))
            _qss.draw_box(painter, rect, style)
            top, right, bottom, left = _ints(style.insets())
            color = style.color("color") or self._text_color(menu_style)
            shown, index, _ = _mnemonic(action.text())
            baseline = rect.y() + top + fm.ascent()
            painter.setPen(color)
            painter.drawText(QPoint(rect.x() + left, baseline), shown)
            if index >= 0:
                painter.fillRect(QRect(rect.x() + left + fm.horizontalAdvance(shown[:index]), baseline + 2,
                                       fm.horizontalAdvance(shown[index]), 1), color)
        painter.end()
