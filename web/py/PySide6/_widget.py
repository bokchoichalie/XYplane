"""The widget core of the browser build: QWidget, the application object, and the state of the GUI (windows,
focus, mouse, timers, the display batch). Python owns geometry, hit-testing and painting; the page only shows
the result (see web/PROTOCOL.md)."""

import heapq
import itertools
import json
import sys
import time
import traceback
import weakref

from . import _core, _paint, _qss
from ._base import Qt, QEnum, QtBase
from ._core import Null, QEvent, QObject, QTimer, Signal, is_valid, note_unimplemented
from ._geom import QMargins, QPoint, QPointF, QRect, QRectF, QSize
from ._gui import (
    QAction, QActionEvent, QCloseEvent, QContextMenuEvent, QCursor, QDragEnterEvent, QDragLeaveEvent,
    QDragMoveEvent, QDropEvent, QEnterEvent, QFocusEvent, QGuiApplication, QHelpEvent, QHideEvent, QIcon,
    QKeyEvent, QKeySequence, QMouseEvent, QMoveEvent, QPaintEvent, QPalette, QResizeEvent, QShortcut, QShowEvent,
    QWheelEvent, cursor_css, key_from_dom,
)
from ._paint import FILE_VERSION_MARK, QColor, QFont, QFontInfo, QFontMetrics, QPainter, QPixmap, QRegion

QWIDGETSIZE_MAX = 16777215
TITLE_BAR = 32
DOUBLE_CLICK_MS = 400
TOOLTIP_MS = 600

_WINDOW = int(Qt.Window)
_TYPE_MASK = int(Qt.WindowType_Mask)
_POPUP = int(Qt.Popup)
_TOOLTIP = int(Qt.ToolTip)
_SPLASH = int(Qt.SplashScreen)
_DIALOG = int(Qt.Dialog)
_FRAMELESS = int(Qt.FramelessWindowHint)
_CLICK_FOCUS = int(Qt.ClickFocus) & ~int(Qt.TabFocus)
_TAB_FOCUS = int(Qt.TabFocus)
_TRANSPARENT = int(Qt.WA_TransparentForMouseEvents)
_STYLED_BG = int(Qt.WA_StyledBackground)
_TRANSLUCENT = int(Qt.WA_TranslucentBackground)
_DELETE_ON_CLOSE = int(Qt.WA_DeleteOnClose)
_NO_ACTIVATE = int(Qt.WA_ShowWithoutActivating)

_ids = itertools.count(1)


class QSizePolicy(QtBase):
    _GROW, _EXPAND, _SHRINK, _IGNORE = 1, 2, 4, 8

    def __init__(self, horizontal=None, vertical=None, control_type=None):
        if isinstance(horizontal, QSizePolicy):
            other = horizontal
            self._h, self._v = other._h, other._v
            self._hs, self._vs, self._hfw, self._retain = other._hs, other._vs, other._hfw, other._retain
            return
        self._h = int(horizontal) if horizontal is not None else 0
        self._v = int(vertical) if vertical is not None else 0
        self._hs = self._vs = 0
        self._hfw = False
        self._retain = False

    def horizontalPolicy(self):
        return QSizePolicy.Policy(self._h)

    def verticalPolicy(self):
        return QSizePolicy.Policy(self._v)

    def setHorizontalPolicy(self, policy):
        self._h = int(policy)

    def setVerticalPolicy(self, policy):
        self._v = int(policy)

    def horizontalStretch(self):
        return self._hs

    def verticalStretch(self):
        return self._vs

    def setHorizontalStretch(self, stretch):
        self._hs = int(stretch)

    def setVerticalStretch(self, stretch):
        self._vs = int(stretch)

    def hasHeightForWidth(self):
        return self._hfw

    def setHeightForWidth(self, on):
        self._hfw = bool(on)

    def hasWidthForHeight(self):
        return False

    def setWidthForHeight(self, on):
        pass

    def retainSizeWhenHidden(self):
        return self._retain

    def setRetainSizeWhenHidden(self, on):
        self._retain = bool(on)

    def expandingDirections(self):
        value = 0
        if self._h & self._EXPAND:
            value |= int(Qt.Horizontal)
        if self._v & self._EXPAND:
            value |= int(Qt.Vertical)
        return QEnum(value, "", "Orientation")

    def controlType(self):
        return QSizePolicy.DefaultType

    def setControlType(self, kind):
        pass

    def transpose(self):
        self._h, self._v = self._v, self._h
        self._hs, self._vs = self._vs, self._hs

    def transposed(self):
        other = QSizePolicy(self)
        other.transpose()
        return other

    def __eq__(self, other):
        return isinstance(other, QSizePolicy) and (self._h, self._v, self._hs, self._vs, self._hfw) == (
            other._h, other._v, other._hs, other._vs, other._hfw)

    def __hash__(self):
        return hash((self._h, self._v))


_PREFERRED = int(QSizePolicy.Preferred)


class _WeakList:
    """The objects added, in that order, for as long as something else keeps them."""

    def __init__(self):
        self._refs = {}

    def append(self, item):
        self._refs[id(item)] = weakref.ref(item)

    def remove(self, item):
        del self._refs[id(item)]

    def __contains__(self, item):
        ref = self._refs.get(id(item))
        return ref is not None and ref() is item

    def __iter__(self):
        for key, ref in list(self._refs.items()):
            item = ref()
            if item is None:
                self._refs.pop(key, None)
            else:
                yield item


class _Timers:
    """The timers of the event loop, in due order."""

    def __init__(self, gui):
        self._gui = gui
        self._heap = []
        self._live = {}
        self._ids = itertools.count(1)

    def set_timeout(self, fn, ms):
        handle = next(self._ids)
        self._live[handle] = fn
        heapq.heappush(self._heap, (self._gui.now() + max(0, ms), handle))
        return handle

    def clear_timeout(self, handle):
        self._live.pop(handle, None)

    def next_delay(self):
        """ms until the next timer is due, or None when there is none."""
        while self._heap and self._heap[0][1] not in self._live:
            heapq.heappop(self._heap)
        if not self._heap:
            return None
        return max(0.0, self._heap[0][0] - self._gui.now())

    def run_due(self):
        """Fire the timers that are due now. A timer started by one of them waits for the next round, so a
        zero timer that restarts itself cannot hold the loop."""
        now = self._gui.now()
        due = []
        while self._heap and self._heap[0][0] <= now:
            _, handle = heapq.heappop(self._heap)
            fn = self._live.pop(handle, None)
            if fn is not None:
                due.append(fn)
        for fn in due:
            self._gui.guard(fn)
        return len(due)


_PAINTS_ITSELF = {}


def _paints_itself(cls):
    """True when a class of the program replaces paintEvent and does not call the one it replaces. The
    style box that Qt draws there (of a button, a line edit, a combo box) is then not drawn at all."""
    known = _PAINTS_ITSELF.get(cls)
    if known is None:
        paint = cls.paintEvent
        code = getattr(paint, "__code__", None)
        own = str(getattr(paint, "__module__", "")).startswith("PySide6")
        known = _PAINTS_ITSELF[cls] = not own and code is not None and "paintEvent" not in code.co_names
    return known


class _Frame:
    """What the hit test returns for the title bar of a dialog frame: a press there belongs to the page."""


_FRAME = _Frame()


class _Gui:
    """The state Qt keeps in QApplication and the window system."""

    def __init__(self):
        self.host = None
        self.raise_errors = True
        self.idle_hooks = []
        self.script_call = None
        self.view = None
        self.style = None
        self.tooltip = None
        self.base_texts = []
        self.base_sheet = _qss.parse("")
        self.app_sheet = _qss.parse("")
        self.app_sheet_text = ""
        self.timers = _Timers(self)
        self.vtime = 0.0
        self.reset()
        _core.set_scheduler(self.timers)
        _core.set_deferred_delete(self.defer_delete)

    def add_base_sheet(self, text):
        """Style rules a widget module gives its classes by default. Every other style sheet wins over them."""
        self.base_texts.append(text)
        self.base_sheet = _qss.parse("\n".join(self.base_texts))
        for window in self.all_windows:
            window._restyle(changed=True)

    def restart(self):
        """Drop every widget, timer, style sheet and the font of the application: a test starts from nothing."""
        for window in list(self.all_windows):
            if not window.__dict__.get("_deleted"):
                window._delete()
        self.timers = _Timers(self)
        _core.set_scheduler(self.timers)
        self.app_sheet = _qss.parse("")
        self.app_sheet_text = ""
        QGuiApplication._font = None
        QFont._q_app = None
        self.reset()

    def reset(self):
        self.windows = []
        self.all_windows = _WeakList()
        self.main_window = None
        # These wait for the next batch. They must not keep a widget the program dropped.
        self.layout_queue = weakref.WeakKeyDictionary()
        self.paint_dirty = weakref.WeakKeyDictionary()
        self.rec_dirty = weakref.WeakKeyDictionary()
        self.removed = []
        self.deferred = []
        self.cmds = []
        self.focus = None
        self.focus_dom = None
        self.active = None
        self.grab = None
        self.grab_explicit = None
        self.key_grab = None
        self.hover = []
        self.popups = []
        self.filters = []
        self.cursor = None
        self.last_click = None
        self.pending_events = []
        self.roots_sent = None
        self.images_sent = set()
        self.flushing = False
        self.quit_flag = False
        self.tip_timer = None
        self.tip_widget = None
        self.drag = None
        self.req_ids = itertools.count(1)
        self.loop_depth = 0
        self.errors = []
        self.unsent = []

    # Time

    def now(self):
        if self.host is not None:
            return self.host.now()
        return self.vtime

    # Errors

    def guard(self, fn, *args):
        """Run a handler. One failing handler must not end the event loop in the browser."""
        try:
            return fn(*args)
        except Exception:
            if self.raise_errors:
                raise
            text = traceback.format_exc()
            self.errors.append(text)
            self.log("error", text)
            # The application's own hook reports the error to the user, as it does for a failing slot in Qt.
            if sys.excepthook is not sys.__excepthook__:
                try:
                    sys.excepthook(*sys.exc_info())
                except Exception:
                    pass
            return None

    def log(self, level, text):
        if self.host is not None:
            self.host.post({"t": "log", "level": level, "text": text})

    # Deferred work

    def defer_delete(self, obj):
        if obj not in self.deferred:
            self.deferred.append(obj)

    def request_layout(self, widget):
        self.layout_queue[widget] = True

    def run_deferred(self):
        """Deferred deletes and layout requests, until none is left. Returns True when any ran."""
        ran = False
        for _ in range(200):
            if not self.deferred and not self.layout_queue:
                break
            ran = True
            if self.deferred:
                objects, self.deferred = self.deferred, []
                for obj in objects:
                    if not obj.__dict__.get("_deleted"):
                        self.guard(obj._delete)
            if self.layout_queue:
                widgets, self.layout_queue = list(self.layout_queue), weakref.WeakKeyDictionary()
                for widget in widgets:
                    if widget._deleted or not widget._vis:
                        continue
                    if widget._q_layout is not None:
                        self.guard(widget._q_layout.activate)
                    self.guard(self.send, widget, QEvent(QEvent.LayoutRequest))
        return ran

    def settle(self):
        """Run the work that is due now: what Qt does between two events."""
        for _ in range(20):
            self.run_deferred()
            if not self.timers.run_due():
                break
        self.run_deferred()

    # Events

    def send(self, receiver, event):
        """Deliver one event: the application filters, the filters of the receiver, then the receiver."""
        if receiver is None or receiver.__dict__.get("_deleted"):
            return False
        for obj in reversed(self.filters):
            if not obj.__dict__.get("_deleted") and obj.eventFilter(receiver, event):
                return True
        filters = receiver.__dict__.get("_event_filters")
        if filters:
            for obj in reversed(list(filters)):
                if not obj.__dict__.get("_deleted") and obj.eventFilter(receiver, event):
                    return True
        return bool(receiver.event(event))

    # Windows

    def window_type(self, window):
        kind = int(window._flags) & _TYPE_MASK
        if kind == _TOOLTIP:
            return "tip"
        if window is self.main_window:
            return "main"
        if kind in (_POPUP, _SPLASH) or int(window._flags) & _FRAMELESS or window.isFullScreen():
            return "popup"
        return "dialog"

    def _rank(self, window):
        kind = self.window_type(window)
        if kind == "main":
            return 0
        if kind == "tip":
            return 3
        if kind == "popup" and int(window._flags) & _TYPE_MASK == _POPUP:
            return 2
        return 1

    def _activatable(self, window):
        kind = int(window._flags) & _TYPE_MASK
        return kind not in (_POPUP, _TOOLTIP, _SPLASH) and _NO_ACTIVATE not in window._attrs

    def frame_rect(self, window):
        if self.window_type(window) == "dialog":
            return QRect(window._x - 1, window._y - TITLE_BAR - 1, window._w + 2, window._h + TITLE_BAR + 2)
        return QRect(window._x, window._y, window._w, window._h)

    def screen_size(self):
        app = QApplication.instance()
        if app is not None:
            return app._screen._size
        return QSize(1280, 800)

    def show_window(self, window):
        if window in self.windows:
            return
        if self.main_window is None and window._main_candidate:
            self.main_window = window
            size = self.screen_size()
            window._set_geometry(0, 0, size.width(), size.height())
            self.cmds.append({"c": "title", "text": window._title.replace("[*]", "")})
        self.windows.append(window)
        self.windows.sort(key=self._rank)
        if int(window._flags) & _TYPE_MASK == _POPUP:
            self.popups.append(window)

    def window_shown(self, window):
        """After the window and its children are on screen: it takes the keyboard."""
        if window not in self.windows:
            return
        if self._activatable(window):
            self.activate(window)
        elif window in self.popups:
            child = window._focus_child
            if child is not None and not child._deleted and child._vis:
                self.set_focus(child, Qt.PopupFocusReason)
        pos = QApplication.instance()._mouse_pos
        if self.grab is None:
            self.set_hover(self._mouse_target(pos.x(), pos.y(), False))

    def hide_window(self, window):
        if window not in self.windows:
            return
        self.windows.remove(window)
        if window in self.popups:
            self.popups.remove(window)
        if self.main_window is window:
            # A closed window that the program lets go of must not stay here. Shown again, it fills the page again.
            self.main_window = None
        focus_inside = self.focus is not None and self.focus._q_window() is window
        if focus_inside:
            self.set_focus(None, Qt.ActiveWindowFocusReason)
        if self.active is window:
            self.active = None
            if not window._deleted:
                self.send(window, QEvent(QEvent.WindowDeactivate))
            for other in reversed(self.windows):
                if self._activatable(other):
                    self.activate(other)
                    break
        elif focus_inside:
            target = self.popups[-1] if self.popups else self.active
            if target is not None and target in self.windows:
                child = target._focus_child
                if child is not None and not child._deleted and child._vis:
                    self.set_focus(child, Qt.PopupFocusReason)

    def raise_window(self, window):
        if window in self.windows:
            self.windows.remove(window)
            self.windows.append(window)
            self.windows.sort(key=self._rank)

    def activate(self, window):
        if window is self.active:
            return
        old = self.active
        self.active = window
        if old is not None and not old._deleted:
            self.send(old, QEvent(QEvent.WindowDeactivate))
            self.send(old, QEvent(QEvent.ActivationChange))
        if window is not None and self.active is window:
            self.send(window, QEvent(QEvent.WindowActivate))
            self.send(window, QEvent(QEvent.ActivationChange))
            child = window._focus_child
            if child is not None and not child._deleted and child._vis and child._q_window() is window:
                self.set_focus(child, Qt.ActiveWindowFocusReason)
            elif self.focus is not None and self.focus._q_window() is not window:
                self.set_focus(None, Qt.ActiveWindowFocusReason)

    def modal_window(self):
        for window in reversed(self.windows):
            if window._modal and self.window_type(window) == "dialog":
                return window
        return None

    def _allowed_by(self, window, modal):
        """Whether `window` takes input while `modal` is open: the modal window itself, its own child windows,
        and popups and tips opened above it."""
        if modal is None:
            return True
        seen = window
        while seen is not None:
            if seen is modal:
                return True
            parent = seen._parent
            seen = parent._q_window() if isinstance(parent, QWidget) else None
        return self._rank(window) >= 2 and self.windows.index(window) > self.windows.index(modal)

    def widget_at(self, x, y, for_mouse=True):
        for window in reversed(self.windows):
            if for_mouse and _TRANSPARENT in window._attrs:
                continue
            lx, ly = x - window._x, y - window._y
            if 0 <= lx < window._w and 0 <= ly < window._h:
                return window._hit(lx, ly, for_mouse)
            if self.window_type(window) == "dialog" and self.frame_rect(window).contains(x, y):
                return _FRAME
        return None

    # Focus

    def set_focus(self, widget, reason=None):
        seen = 0
        while widget is not None and widget._focus_proxy is not None and seen < 10:
            widget = widget._focus_proxy
            seen += 1
        if widget is not None and widget._deleted:
            widget = None
        if widget is self.focus:
            return
        reason = reason if reason is not None else Qt.OtherFocusReason
        old = self.focus
        self.focus = widget
        if widget is not None:
            widget._q_window()._focus_child = widget
        if old is not None and not old._deleted:
            self.send(old, QFocusEvent(QEvent.FocusOut, reason))
            old._focus_changed()
        if widget is not None and self.focus is widget:
            self.send(widget, QFocusEvent(QEvent.FocusIn, reason))
            widget._focus_changed()
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.emit(old, self.focus)

    def focus_chain(self, window):
        found = []

        def walk(widget):
            if widget._hidden or not widget._enabled:
                return
            if int(widget._focus_policy) & _TAB_FOCUS and widget._focus_proxy is None:
                found.append(widget)
            for child in widget._kids:
                walk(child)
        walk(window)
        return found

    def focus_next(self, window, forward=True):
        chain = self.focus_chain(window)
        if not chain:
            return False
        if self.focus in chain:
            index = chain.index(self.focus) + (1 if forward else -1)
        else:
            index = 0 if forward else -1
        self.set_focus(chain[index % len(chain)], Qt.TabFocusReason if forward else Qt.BacktabFocusReason)
        return True

    # Mouse

    def set_hover(self, widget):
        chain = []
        seen = widget
        while seen is not None:
            chain.append(seen)
            if seen._is_window:
                break
            seen = seen._parent
        chain.reverse()
        old = self.hover
        common = 0
        while common < len(old) and common < len(chain) and old[common] is chain[common]:
            common += 1
        if common == len(old) and common == len(chain):
            return
        self.hover = chain
        for gone in reversed(old[common:]):
            if not gone._deleted:
                self.send(gone, QEvent(QEvent.Leave))
        pos = getattr(QApplication.instance(), "_mouse_pos", QPoint(0, 0))
        for entered in chain[common:]:
            if not entered._deleted:
                local = entered.mapFromGlobal(pos)
                self.send(entered, QEnterEvent(QPointF(local), QPointF(local), QPointF(pos)))
        self.restart_tip()
        self.update_cursor()

    def update_cursor(self):
        css = ""
        overrides = QGuiApplication._override_cursors
        if overrides:
            css = cursor_css(overrides[-1])
        else:
            source = self.grab if self.grab is not None else (self.hover[-1] if self.hover else None)
            while source is not None:
                if source._cursor is not None:
                    css = cursor_css(source._cursor)
                    break
                if source._is_window:
                    break
                source = source._parent
            css = css or "default"
        if css != self.cursor:
            self.cursor = css
            self.cmds.append({"c": "cursor", "css": css})

    def restart_tip(self):
        if self.tip_timer is not None:
            self.timers.clear_timeout(self.tip_timer)
            self.tip_timer = None
        if self.tooltip is not None and self.tip_widget is not None:
            self.tooltip.hideText()
        if self.hover and self.grab is None:
            self.tip_timer = self.timers.set_timeout(self._tip_due, TOOLTIP_MS)

    def _tip_due(self):
        self.tip_timer = None
        if not self.hover or self.grab is not None or self.popups and self.hover[-1]._q_window() not in self.popups:
            return
        pos = QApplication.instance()._mouse_pos
        widget = self.hover[-1]
        while widget is not None and not widget._deleted:
            event = QHelpEvent(QEvent.ToolTip, widget.mapFromGlobal(pos), pos)
            if self.send(widget, event) and event.isAccepted():
                break
            if widget._is_window:
                break
            widget = widget._parent

    def _mouse_target(self, x, y, press):
        """The widget the pointer is over, or None when the event must not reach a widget."""
        widget = self.widget_at(x, y)
        if widget is _FRAME:
            return None
        if self.popups:
            if widget is None or widget._q_window() not in self.popups:
                if widget is not None and self.window_type(widget._q_window()) == "tip":
                    return None
                if press:
                    self.close_popups()
                return None
            return widget
        modal = self.modal_window()
        if modal is not None and widget is not None and not self._allowed_by(widget._q_window(), modal):
            return None
        return widget

    def close_popups(self):
        for popup in list(reversed(self.popups)):
            if not popup._deleted:
                popup.close()
                if popup in self.popups:
                    popup.hide()

    def _deliver_mouse(self, widget, kind, x, y, button, buttons, mods):
        gpos = QPointF(x, y)
        while widget is not None and not widget._deleted:
            local = widget.mapFromGlobal(QPoint(x, y))
            event = QMouseEvent(kind, QPointF(local), gpos, button, buttons, mods)
            handled = self.send(widget, event)
            if handled and event.isAccepted():
                return widget
            if widget._is_window or int(Qt.WA_NoMousePropagation) in widget._attrs:
                return None
            widget = widget._parent
        return None

    def mouse(self, kind, x, y, button, buttons, mods):
        app = QApplication.instance()
        x, y = int(round(x)), int(round(y))
        app._mouse_pos = QPoint(x, y)
        app._mouse_buttons = buttons
        app._modifiers = mods
        if self.drag is not None:
            self._drag_mouse(kind, x, y, buttons, mods)
            return
        if kind == "down":
            target = self.grab_explicit or self.grab
            if target is None:
                target = self._mouse_target(x, y, True)
                if target is None:
                    return
                self.set_hover(target)
                window = target._q_window()
                if self._activatable(window) and window is not self.active:
                    self.raise_window(window)
                    self.activate(window)
                if not target.isEnabled():
                    return
                self.grab = target
                seen = target
                while seen is not None:
                    if int(seen._focus_policy) & _CLICK_FOCUS and seen.isEnabled():
                        self.set_focus(seen, Qt.MouseFocusReason)
                        break
                    if seen._is_window:
                        break
                    seen = seen._parent
            holder = self.key_grab
            if holder is not None and holder is not target:
                holder._q_pressed_outside()
            self.restart_tip()
            if self.tip_timer is not None:
                self.timers.clear_timeout(self.tip_timer)
                self.tip_timer = None
            now = self.now()
            last = self.last_click
            double = (last is not None and last[1]() is target and last[2] == button and now - last[0] <= DOUBLE_CLICK_MS
                      and abs(last[3] - x) <= 4 and abs(last[4] - y) <= 4)
            self.last_click = None if double else (now, weakref.ref(target), button, x, y)
            self.focus_dom = False
            self._deliver_mouse(target, QEvent.MouseButtonDblClick if double else QEvent.MouseButtonPress,
                                x, y, button, buttons, mods)
        elif kind == "up":
            target = self.grab_explicit or self.grab
            if not buttons:
                self.grab = None
            if target is not None and not target._deleted:
                self._deliver_mouse(target, QEvent.MouseButtonRelease, x, y, button, buttons, mods)
            if not buttons:
                self.set_hover(self._mouse_target(x, y, False))
                self.update_cursor()
        else:
            target = self.grab_explicit or self.grab
            if target is not None:
                if not target._deleted:
                    self._deliver_mouse(target, QEvent.MouseMove, x, y, Qt.NoButton, buttons, mods)
                self.update_cursor()
                return
            widget = self._mouse_target(x, y, False)
            was = self.hover[-1] if self.hover else None
            self.set_hover(widget)
            if widget is was:
                self.restart_tip()
                self.update_cursor()
            if widget is not None and widget.isEnabled():
                seen = widget
                while seen is not None and not seen._mouse_tracking:
                    seen = None if seen._is_window else seen._parent
                if seen is not None:
                    self._deliver_mouse(widget, QEvent.MouseMove, x, y, Qt.NoButton, buttons, mods)

    def wheel(self, x, y, dx, dy, mods):
        app = QApplication.instance()
        x, y = int(round(x)), int(round(y))
        app._modifiers = mods
        widget = self._mouse_target(x, y, False)
        if widget is None or not widget.isEnabled():
            return
        pixel = QPoint(int(round(-dx)), int(round(-dy)))
        angle = QPoint(int(round(-dx * 1.2)), int(round(-dy * 1.2)))
        if mods & int(Qt.ShiftModifier) and not dx:
            pass
        gpos = QPointF(x, y)
        while widget is not None and not widget._deleted:
            local = widget.mapFromGlobal(QPoint(x, y))
            event = QWheelEvent(QPointF(local), gpos, pixel, angle, app._mouse_buttons, mods)
            if self.send(widget, event) and event.isAccepted():
                return
            if widget._is_window:
                return
            widget = widget._parent

    def context(self, x, y, mods):
        x, y = int(round(x)), int(round(y))
        widget = self._mouse_target(x, y, False)
        gpos = QPoint(x, y)
        while widget is not None and not widget._deleted:
            if not widget.isEnabled():
                return
            policy = getattr(widget._context_policy, "name", "DefaultContextMenu")
            local = widget.mapFromGlobal(gpos)
            if policy == "PreventContextMenu":
                return
            if policy == "CustomContextMenu":
                widget.customContextMenuRequested.emit(local)
                return
            if policy == "ActionsContextMenu":
                widget._show_actions_menu(gpos)
                return
            if policy != "NoContextMenu":
                event = QContextMenuEvent(QContextMenuEvent.Mouse, local, gpos, mods)
                if self.send(widget, event) and event.isAccepted():
                    return
            if widget._is_window:
                return
            widget = widget._parent

    # Keys

    def key_target(self):
        if self.key_grab is not None and not self.key_grab._deleted:
            return self.key_grab
        if self.popups:
            popup = self.popups[-1]
            if self.focus is not None and self.focus._q_window() is popup:
                return self.focus
            return popup
        if self.focus is not None and not self.focus._deleted:
            return self.focus
        modal = self.modal_window()
        return modal or self.active or self.main_window

    def _deliver_key(self, widget, event):
        while widget is not None and not widget._deleted:
            if not widget.isEnabled():
                return False
            if self.send(widget, event) and event.isAccepted():
                return True
            if widget._is_window:
                return False
            widget = widget._parent
            event.accept()
        return False

    def key(self, kind, dom_key, code, text, mods, repeat):
        app = QApplication.instance()
        key, typed = key_from_dom(dom_key, code)
        if not key and not typed:
            return
        qmods = mods
        if code.startswith("Numpad"):
            qmods |= int(Qt.KeypadModifier)
        if mods & (int(Qt.ControlModifier) | int(Qt.AltModifier) | int(Qt.MetaModifier)):
            typed = ""
        if key == int(Qt.Key_Tab) and mods & int(Qt.ShiftModifier):
            key = int(Qt.Key_Backtab)
        app._modifiers = mods
        target = self.key_target()
        if target is None:
            return
        if kind == "up":
            self._deliver_key(target, QKeyEvent(QEvent.KeyRelease, key, qmods, typed, bool(repeat)))
            return
        if self.tooltip is not None:
            self.tooltip.hideText()
        if not self.popups and self.key_grab is None:
            override = QKeyEvent(QEvent.ShortcutOverride, key, qmods, typed, bool(repeat))
            override.ignore()
            taken = False
            widget = target
            while widget is not None and not widget._deleted:
                override.ignore()
                self.send(widget, override)
                if override.isAccepted():
                    taken = True
                    break
                if widget._is_window:
                    break
                widget = widget._parent
            if not taken and self.shortcut(key | (mods & _SHORTCUT_MODS), bool(repeat)):
                return
        event = QKeyEvent(QEvent.KeyPress, key, qmods, typed, bool(repeat))
        if self._deliver_key(target, event):
            return
        if key in (int(Qt.Key_Tab), int(Qt.Key_Backtab)) and not self.popups:
            window = target._q_window()
            self.focus_next(window, key == int(Qt.Key_Tab))

    def shortcut(self, combo, repeat=False):
        """Trigger the action or QShortcut bound to `combo` in the active window. Returns True when one ran."""
        modal = self.modal_window()
        window = modal or self.active or self.main_window
        if window is None:
            return False
        focus = self.focus

        def in_context(context, owner):
            name = getattr(context, "name", "WindowShortcut")
            if name == "ApplicationShortcut":
                return True
            if owner is None:
                return name == "WindowShortcut"
            if name == "WidgetShortcut":
                return focus is owner
            if name == "WidgetWithChildrenShortcut":
                seen = focus
                while seen is not None:
                    if seen is owner:
                        return True
                    seen = None if seen._is_window else seen._parent
                return False
            return True

        def matches(sequences):
            return any(len(seq) == 1 and seq[0].toCombined() & ~int(Qt.KeypadModifier) == combo
                       for seq in sequences)

        found = []

        def walk(widget, shown):
            for action in widget._actions:
                if action._shortcuts and action.isEnabled() and action.isVisible() and matches(action._shortcuts) \
                        and (shown or widget._is_menu) and in_context(action._context, widget) \
                        and (not repeat or action._auto_repeat):
                    found.append(action)
                menu = action._menu
                if menu is not None and not menu._deleted and menu not in visited:
                    visited.add(menu)
                    walk(menu, shown)
            for child in widget._children:
                if isinstance(child, QWidget) and child not in visited:
                    if child._is_window and not child._is_menu:
                        continue
                    visited.add(child)
                    walk(child, shown and not child._hidden or child._is_menu)

        visited = {window}
        walk(window, True)
        if found:
            found[0].trigger()
            return True
        for item in QShortcut._all:
            if item._deleted or not item._enabled or not matches([item._key]):
                continue
            owner = item.parent() if isinstance(item.parent(), QWidget) else None
            if owner is not None and (owner._q_window() is not window or not owner.isVisible()):
                if getattr(item._context, "name", "") != "ApplicationShortcut":
                    continue
            if in_context(item._context, owner):
                item.activated.emit()
                return True
        return False

    # Drag and drop inside the page

    def run_drag(self, drag, supported, default):
        if self.drag is not None:
            return Qt.IgnoreAction
        state = {"drag": drag, "supported": supported, "target": None, "action": Qt.IgnoreAction, "done": False,
                 "accepted": False}
        self.drag = state
        self.grab = None
        self.cmds.append({"c": "cursor", "css": "grabbing"})
        self.cursor = "grabbing"
        try:
            self.run_loop(lambda: state["done"])
        finally:
            self.drag = None
            self.update_cursor()
        return state["action"]

    def cancel_drag(self):
        if self.drag is not None:
            self._drag_leave()
            self.drag["done"] = True

    def _drag_leave(self):
        state = self.drag
        target = state["target"]
        if target is not None and not target._deleted:
            self.send(target, QDragLeaveEvent())
        state["target"] = None
        state["accepted"] = False

    def _drag_mouse(self, kind, x, y, buttons, mods):
        state = self.drag
        drag = state["drag"]
        widget = self.widget_at(x, y)
        if widget is _FRAME:
            widget = None
        target = widget
        while target is not None and not target._accept_drops:
            target = None if target._is_window else target._parent
        gpos = QPoint(x, y)
        if target is not state["target"]:
            self._drag_leave()
            state["target"] = target
            if target is not None:
                event = QDragEnterEvent(target.mapFromGlobal(gpos), state["supported"], drag._mime, buttons, mods)
                event._source = drag._source
                self.send(target, event)
                state["accepted"] = event.isAccepted()
        if target is not None:
            if kind == "up":
                event = QDropEvent(target.mapFromGlobal(gpos), state["supported"], drag._mime, buttons, mods)
                event._source = drag._source
                if state["accepted"]:
                    self.send(target, event)
                    if event.isAccepted():
                        state["action"] = event.dropAction()
                else:
                    self.send(target, QDragLeaveEvent())
            else:
                event = QDragMoveEvent(target.mapFromGlobal(gpos), state["supported"], drag._mime, buttons, mods)
                event._source = drag._source
                self.send(target, event)
                state["accepted"] = event.isAccepted()
        css = "grabbing" if target is not None and state["accepted"] else "not-allowed"
        if css != self.cursor:
            self.cursor = css
            self.cmds.append({"c": "cursor", "css": css})
        if kind == "up":
            state["done"] = True

    # The page

    def dispatch(self, ev):
        """One event from the page (web/PROTOCOL.md section 4)."""
        kind = ev.get("e")
        app = QApplication.instance()
        if kind == "mouse":
            self.mouse(ev["type"], ev["x"], ev["y"], ev.get("b", 0), ev.get("bs", 0), _mods(ev.get("m", 0)))
        elif kind == "wheel":
            self.wheel(ev["x"], ev["y"], ev.get("dx", 0), ev.get("dy", 0), _mods(ev.get("m", 0)))
        elif kind == "key":
            self.key(ev["type"], ev.get("key", ""), ev.get("code", ""), ev.get("text", ""), _mods(ev.get("m", 0)),
                     ev.get("rep", False))
        elif kind == "text":
            widget = self.widget_by_id(ev["id"])
            if widget is not None:
                widget._host_text(ev.get("text", ""), ev.get("s", 0), ev.get("end", ev.get("s", 0)))
        elif kind == "ime":
            target = self.key_target()
            if target is not None:
                target._q_host_ime()
        elif kind == "focus":
            widget = self.widget_by_id(ev["id"])
            if widget is not None and ev.get("on"):
                self.focus_dom = widget
                self.set_focus(widget, Qt.MouseFocusReason)
            elif widget is not None and self.focus_dom is widget:
                self.focus_dom = False
        elif kind == "context":
            self.context(ev["x"], ev["y"], _mods(ev.get("m", 0)))
        elif kind == "viewport":
            self.viewport(ev["w"], ev["h"], ev.get("dpr", 1))
        elif kind == "paste":
            app._clipboard._set_from_host(ev.get("text", ""))
            self.key("down", "v", "KeyV", "", int(Qt.ControlModifier), False)
        elif kind == "leave":
            if self.grab is None:
                self.set_hover(None)
        elif kind == "blur":
            self.close_popups()
            if self.tooltip is not None:
                self.tooltip.hideText()
        elif kind == "close":
            widget = self.widget_by_id(ev["id"])
            if widget is not None:
                widget.close()
        elif kind == "win-move":
            widget = self.widget_by_id(ev["id"])
            if widget is not None:
                widget.move(int(ev["x"]), int(ev["y"]))
        elif kind == "link":
            widget = self.widget_by_id(ev["id"])
            if widget is not None:
                widget._host_link(ev.get("href", ""))
        elif kind == "drop-files":
            if app is not None and hasattr(app, "_host_drop_files"):
                app._host_drop_files(ev.get("files", []), int(ev.get("x", 0)), int(ev.get("y", 0)))
        elif kind == "api":
            call = self.script_call
            result = call(ev.get("name"), ev.get("args")) if call else {"error": "No script interface."}
            # The answer follows the batch that shows what the call changed.
            self.settle()
            self.flush()
            self.host.post({"t": "api", "id": ev.get("id"), "result": result})
        elif kind == "reply":
            pass

    def widget_by_id(self, wid):
        return _by_id.get(wid)

    def viewport(self, w, h, dpr):
        self.view = (w, h, dpr)
        app = QApplication.instance()
        if app is not None:
            app._screen._size = QSize(int(w), int(h))
            if app._screen._dpr != dpr:
                app._screen._dpr = float(dpr)
        for window in list(self.windows):
            if window is self.main_window or window.isFullScreen():
                window._set_geometry(0, 0, int(w), int(h))

    def request(self, kind, **payload):
        """Ask the page and wait for its answer."""
        if self.host is None:
            return None
        rid = next(self.req_ids)
        message = {"t": "req", "rid": rid, "kind": kind}
        data = payload.pop("bytes", None)
        message.update(payload)
        self.flush()
        if data is not None:
            self.host.post_bytes(message, data)
        else:
            self.host.post(message)
        while True:
            ev = self.host.wait_event(-1)
            if ev is None:
                continue
            if ev.get("e") == "reply" and ev.get("rid") == rid:
                return ev.get("result")
            if ev.get("e") in ("viewport", "paste", "close", "win-move", "blur", "api"):
                self.pending_events.append(ev)

    # The loop

    def process(self, ev):
        self.guard(self.dispatch, ev)

    def run_loop(self, done=None):
        """Handle events until `done()` is true (a nested loop) or the application quits."""
        if self.host is None:
            raise RuntimeError("the event loop needs a host")
        self.loop_depth += 1
        try:
            while not self.quit_flag:
                self.settle()
                if done is not None and done():
                    break
                self.flush()
                if self.pending_events:
                    self.process(self.pending_events.pop(0))
                    continue
                delay = self.timers.next_delay()
                ev = self.host.wait_event(-1 if delay is None else delay)
                if ev is not None:
                    self.process(ev)
            self.settle()
            self.flush()
        finally:
            self.loop_depth -= 1

    def process_events(self):
        """Run what is due now and the input that already arrived, without waiting, and show the result."""
        self.settle()
        self.flush()
        if self.host is None:
            return
        while True:
            ev = self.pending_events.pop(0) if self.pending_events else self.host.wait_event(0)
            if ev is None:
                break
            self.process(ev)
            self.settle()
            self.flush()

    # The display batch

    def _emit(self, widget, records, seen):
        if widget._id in seen or widget._deleted:
            return
        seen.add(widget._id)
        if not widget._sent:
            widget._sent = True
            if widget._vis:
                self.paint_dirty[widget] = True
        widget._stale = False
        records.append(widget._record())
        if widget._vis:
            for child in widget._kids:
                if not child._sent or child._stale:
                    self._emit(child, records, seen)

    def flush(self):
        """Send what changed to the page."""
        if self.flushing:
            return
        self.flushing = True
        try:
            # Work that follows a finished handler, such as handing a file the handler wrote to the page.
            for hook in list(self.idle_hooks):
                self.guard(hook)
            message = {}
            records = []
            seen = set()
            if self.rec_dirty:
                dirty, self.rec_dirty = list(self.rec_dirty), weakref.WeakKeyDictionary()
                for widget in dirty:
                    if widget._deleted:
                        continue
                    if widget._is_window:
                        if widget._realized:
                            self._emit(widget, records, seen)
                        continue
                    parent = widget._parent
                    if parent._sent and parent._vis:
                        self._emit(widget, records, seen)
                    elif widget._sent:
                        widget._stale = True
            if self.removed:
                message["rm"], self.removed = self.removed, []
            if records:
                message["w"] = records
            paints = []
            if self.paint_dirty:
                dirty, self.paint_dirty = list(self.paint_dirty), weakref.WeakKeyDictionary()
                for widget in dirty:
                    if widget._deleted or not widget._sent or not widget._vis:
                        continue
                    if widget._w <= 0 or widget._h <= 0:
                        continue
                    ops = self.guard(widget._render) or []
                    size = (widget._w, widget._h)
                    if ops == widget._last_ops and size == widget._last_size:
                        continue
                    blank = not ops and not widget._last_ops
                    widget._last_ops, widget._last_size = ops, size
                    if not blank:
                        paints.append({"id": widget._id, "w": size[0], "h": size[1], "ops": ops or None})
            if paints:
                message["paint"] = paints
                self._register_images(paints)
            roots = [w._id for w in self.windows]
            if roots != self.roots_sent:
                self.roots_sent = roots
                self.cmds.append({"c": "roots", "ids": roots})
            self._sync_dom_focus()
            if self.cmds:
                message["cmds"], self.cmds = self.cmds, []
            if message:
                message["t"] = "ui"
                if self.host is not None:
                    self.host.post(message)
                else:
                    self.unsent.append(message)
        finally:
            self.flushing = False

    def _sync_dom_focus(self):
        focus = self.focus
        wanted = focus if focus is not None and focus._vis and focus._native_focus() else None
        if wanted is not self.focus_dom:
            self.focus_dom = wanted
            self.cmds.append({"c": "focus", "id": wanted._id if wanted is not None else 0})
            if wanted is not None:
                extra = wanted._focus_cmd()
                if extra:
                    self.cmds.append(extra)

    def image_loaded(self, key):
        if key in self.images_sent:
            return
        command = _image_command(key, key)
        if command is not None:
            self.images_sent.add(key)
            self.cmds.append(command)

    def _register_images(self, paints):
        """Send each image a display list names, once, ahead of the list."""
        for paint in paints:
            if not paint["ops"]:
                continue
            for key in _image_refs(paint["ops"], []):
                if key in self.images_sent:
                    continue
                self.images_sent.add(key)
                command = _image_command(key, key)
                if command is not None:
                    self.cmds.insert(0, command)


def _image_refs(ops, found):
    for op in ops:
        code = op[0]
        if code == "I":
            found.append(op[1])
        elif code == "N":
            _image_refs(op[1], found)
    return found


def _image_command(key, source):
    import os
    path = str(source).partition(FILE_VERSION_MARK)[0]
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    ext = os.path.splitext(path)[1].lower()
    mime = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp"}.get(ext, "application/octet-stream")
    if mime == "image/svg+xml":
        return {"c": "image", "key": key, "mime": mime, "text": data.decode("utf-8", "replace")}
    import base64
    return {"c": "image", "key": key, "mime": mime, "b64": base64.b64encode(data).decode("ascii")}


_SHORTCUT_MODS = (int(Qt.ControlModifier) | int(Qt.AltModifier) | int(Qt.ShiftModifier) | int(Qt.MetaModifier))


def _mods(bits):
    value = 0
    if bits & 1:
        value |= int(Qt.ShiftModifier)
    if bits & 2:
        value |= int(Qt.ControlModifier)
    if bits & 4:
        value |= int(Qt.AltModifier)
    if bits & 8:
        value |= int(Qt.MetaModifier)
    return value


# A widget without a parent belongs to the program that made it, as in PySide: when the program lets go of it,
# it is gone. The registries must not be what keeps it.
_by_id = weakref.WeakValueDictionary()
GUI = _Gui()
_paint.image_loaded = GUI.image_loaded
_core.set_loop_runner(GUI.run_loop, GUI.process_events, lambda: GUI.host.now() if GUI.host is not None else None)

_HANDLERS = None


def _handlers():
    global _HANDLERS
    if _HANDLERS is None:
        names = {
            "MouseButtonPress": "mousePressEvent", "MouseButtonRelease": "mouseReleaseEvent",
            "MouseButtonDblClick": "mouseDoubleClickEvent", "MouseMove": "mouseMoveEvent", "Wheel": "wheelEvent",
            "KeyPress": "keyPressEvent", "KeyRelease": "keyReleaseEvent", "FocusIn": "focusInEvent",
            "FocusOut": "focusOutEvent", "Enter": "enterEvent", "Leave": "leaveEvent", "Paint": "paintEvent",
            "Move": "moveEvent", "Resize": "resizeEvent", "Close": "closeEvent", "Show": "showEvent",
            "Hide": "hideEvent", "ContextMenu": "contextMenuEvent", "DragEnter": "dragEnterEvent",
            "DragMove": "dragMoveEvent", "DragLeave": "dragLeaveEvent", "Drop": "dropEvent",
            "ActionAdded": "actionEvent", "ActionChanged": "actionEvent", "ActionRemoved": "actionEvent",
            "EnabledChange": "changeEvent", "FontChange": "changeEvent", "StyleChange": "changeEvent",
            "PaletteChange": "changeEvent", "WindowTitleChange": "changeEvent", "ActivationChange": "changeEvent",
            "WindowStateChange": "changeEvent", "ParentChange": "changeEvent", "LanguageChange": "changeEvent",
            "Timer": "timerEvent",
        }
        _HANDLERS = {int(getattr(QEvent, name)): method for name, method in names.items()}
    return _HANDLERS


class QWidget(QObject):
    customContextMenuRequested = Signal(object)
    windowTitleChanged = Signal(str)
    windowIconChanged = Signal(object)

    _main_candidate = False
    _is_menu = False
    _auto_styled = False
    # Qt draws the style box of these classes in paintEvent, not ahead of it.
    _q_box_in_paint = False
    _class_names = None

    def __init__(self, parent=None, flags=None, *args, **kwargs):
        if parent is not None and not isinstance(parent, QWidget):
            if flags is None and isinstance(parent, int):
                flags = parent
            parent = None
        self._id = next(_ids)
        _by_id[self._id] = self
        self._flags = int(flags) if flags is not None else 0
        self._is_window = True
        self._kids = []
        self._x = self._y = 0
        self._w, self._h = 640, 480
        self._minw = self._minh = 0
        self._maxw = self._maxh = QWIDGETSIZE_MAX
        self._explicit_min = 0
        self._policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self._q_layout = None
        self._item = None
        self._hidden = True
        self._explicit = False
        self._vis = False
        self._pending_resize = True
        self._pending_move = True
        self._stale = False
        self._realized = False
        self._realized_parent = False
        self._sized = False
        self._placed = False
        self._moved = False
        self._enabled = True
        self._q_font = None
        self._font_cache = None
        self._q_palette = None
        self._sheet_text = ""
        self._sheet = None
        self._qss_cache = {}
        self._cursor = None
        self._tooltip = ""
        self._focus_policy = Qt.NoFocus
        self._focus_proxy = None
        self._focus_child = None
        self._attrs = set()
        self._title = ""
        self._modal = False
        self._modality = Qt.NonModal
        self._actions = []
        self._context_policy = Qt.DefaultContextMenu
        self._mouse_tracking = False
        self._margins = (0, 0, 0, 0)
        self._accept_drops = False
        self._auto_fill = False
        self._effect = None
        self._opacity = 1.0
        self._ops = None
        self._last_ops = None
        self._last_size = None
        self._paint_pending = False
        self._sent = False
        self._window_icon = None
        self._updates = True
        super().__init__(None)
        if parent is not None:
            # A window flag given with the parent keeps the widget a window of its own.
            self._q_building = True
            if self._flags & _WINDOW:
                self.setParent(parent, self._flags)
            else:
                self._w, self._h = 100, 30
                self.setParent(parent)
            del self._q_building
            self._q_frame_fresh = False
        else:
            self._flags |= _WINDOW
            GUI.all_windows.append(self)

    # Tree

    def isWidgetType(self):
        return True

    def isWindow(self):
        return self._is_window

    isTopLevel = isWindow

    def parentWidget(self):
        parent = self._parent
        return parent if isinstance(parent, QWidget) else None

    def _q_window(self):
        # The stand-in asks through this name: an application class may keep its own data in `window`.
        widget = self
        while not widget._is_window:
            widget = widget._parent
        return widget

    def window(self):
        return self._q_window()

    def nativeParentWidget(self):
        return None if self._is_window else self._q_window()

    def setParent(self, parent, flags=None):
        if self.__dict__.get("_deleted"):
            QObject.setParent(self, None)
            return
        if parent is not None and not isinstance(parent, QWidget):
            parent = None
        old = self._parent
        if flags is None:
            if parent is old and self._realized_parent:
                return
            # Without flags a widget stops being a window of its own, as in Qt.
            flags = int(self._flags) & ~_TYPE_MASK
        self._realized_parent = True
        was_window = self._is_window
        explicitly_hidden = self._hidden and self._explicit
        if self._vis:
            self._hide_now()
        self._flags = int(flags)
        if isinstance(old, QWidget):
            if self in old._kids:
                old._kids.remove(self)
                old._rec_dirty()
            if old is not parent:
                if old._q_layout is not None and self._item is not None:
                    old._q_layout._forget(self)
                old._child_removed(self)
        QObject.setParent(self, parent)
        self._is_window = parent is None or bool(self._flags & _WINDOW)
        if parent is None:
            self._flags |= _WINDOW
        if self._is_window:
            if self not in GUI.all_windows:
                GUI.all_windows.append(self)
        else:
            if self in GUI.all_windows:
                GUI.all_windows.remove(self)
            parent._kids.append(self)
            parent._rec_dirty()
            # A widget that moves under a style sheet takes the style object of its new parent.
            if self._sheet_text or self._q_under_widget_sheet():
                self._q_frame_fresh = True
        # A child made under a parent that is on screen stays hidden until it is shown, as in Qt.
        self._hidden = self._is_window or parent._vis or explicitly_hidden
        self._explicit = explicitly_hidden
        self._pending_resize = self._pending_move = True
        # Qt tells a widget of its new parent only once it is built: one made with a parent hears nothing.
        self._restyle(False, changed=not self.__dict__.get("_q_building", False))
        self._rec_dirty()
        GUI.send(self, QEvent(QEvent.ParentChange))

    def _show_if_not_hidden(self):
        if not self._deleted and not (self._hidden and self._explicit):
            self.setVisible(True)

    def childAt(self, *args):
        point = args[0] if len(args) == 1 else QPoint(int(args[0]), int(args[1]))
        x, y = int(point.x()), int(point.y())
        if not (0 <= x < self._w and 0 <= y < self._h):
            return None
        found = self._hit(x, y, False)
        return found if found is not self else None

    def _hit(self, x, y, for_mouse=True):
        for child in reversed(self._kids):
            if child._hidden or (for_mouse and _TRANSPARENT in child._attrs):
                continue
            cx, cy = x - child._x, y - child._y
            if 0 <= cx < child._w and 0 <= cy < child._h:
                return child._hit(cx, cy, for_mouse)
        return self

    def isAncestorOf(self, child):
        seen = child.parentWidget() if child is not None else None
        while seen is not None:
            if seen is self:
                return True
            seen = None if seen._is_window else seen._parent
        return False

    def raise_(self):
        if self._is_window:
            GUI.raise_window(self)
        elif self._parent._kids and self._parent._kids[-1] is not self:
            self._parent._kids.remove(self)
            self._parent._kids.append(self)
            self._parent._rec_dirty()

    def lower(self):
        if not self._is_window and self._parent._kids[0] is not self:
            self._parent._kids.remove(self)
            self._parent._kids.insert(0, self)
            self._parent._rec_dirty()

    def stackUnder(self, other):
        if self._is_window or other is None or other._parent is not self._parent or other is self:
            return
        kids = self._parent._kids
        kids.remove(self)
        kids.insert(kids.index(other), self)
        self._parent._rec_dirty()

    def _delete(self):
        if self.__dict__.get("_deleted"):
            return
        if self._is_window and self in GUI.windows:
            GUI.hide_window(self)
        self._vis = False
        if self in GUI.all_windows:
            GUI.all_windows.remove(self)
        if GUI.focus is self:
            GUI.focus = None
        if GUI.focus_dom is self:
            GUI.focus_dom = None
        if GUI.grab is self:
            GUI.grab = None
        if GUI.grab_explicit is self:
            GUI.grab_explicit = None
        if GUI.key_grab is self:
            GUI.key_grab = None
        if self in GUI.hover:
            GUI.hover = [w for w in GUI.hover if w is not self]
        if GUI.main_window is self:
            GUI.main_window = None
        parent = self._parent
        if isinstance(parent, QWidget) and not parent.__dict__.get("_deleted"):
            if self in parent._kids:
                parent._kids.remove(self)
                parent._rec_dirty()
            if parent._q_layout is not None and self._item is not None:
                parent._q_layout._forget(self)
            parent._child_removed(self)
        for action in list(self._actions):
            if self in action._widgets:
                action._widgets.remove(self)
        if self._sent:
            GUI.removed.append(self._id)
        _by_id.pop(self._id, None)
        GUI.paint_dirty.pop(self, None)
        GUI.rec_dirty.pop(self, None)
        GUI.layout_queue.pop(self, None)
        super()._delete()
        self._kids = []

    # Records and painting

    def _child_removed(self, child):
        """A child widget was deleted. Containers drop what they keep about it."""

    def _rec_dirty(self):
        GUI.rec_dirty[self] = True

    def _q_shown(self):
        return self._vis

    def _native(self):
        return None

    def _native_focus(self):
        return False

    def _focus_cmd(self):
        return None

    def _host_text(self, text, start, end):
        pass

    def _host_link(self, href):
        pass

    def _q_host_ime(self):
        """The user began to type through an input method while this widget has the focus."""

    def _q_pressed_outside(self):
        """A mouse button went down on another widget while this one takes the keys."""

    def _focus_changed(self):
        self.update()

    def _record(self):
        window = self._is_window
        record = {"id": self._id, "p": 0 if window else self._parent._id,
                  "g": [self._x, self._y, self._w, self._h],
                  "vis": (self in GUI.windows) if window else not self._hidden,
                  "ch": [child._id for child in self._kids]}
        if self._opacity < 1.0:
            record["op"] = self._opacity
        if window:
            kind = GUI.window_type(self)
            # The system gives its drop shadow to popup windows only, and a translucent window draws its own.
            shadow = (int(self._flags) & _TYPE_MASK == _POPUP and _TRANSLUCENT not in self._attrs
                      and not int(self._flags) & int(Qt.NoDropShadowWindowHint))
            record["win"] = {"type": kind, "title": self._title.replace("[*]", ""), "modal": bool(self._modal),
                             "shadow": shadow}
        native = self._native()
        if native:
            record.update(native)
        return record

    def _paint_ops(self):
        if self._ops is None:
            return []
        return self._ops

    def _text_color(self, style=None):
        color = (style or self._style()).color("color")
        return color if color is not None else self.palette().color(QPalette.WindowText)

    def _init_painter(self, painter):
        painter.setFont(self.font())
        painter.setPen(self._text_color())

    def _styled(self):
        if type(self) is QWidget or _STYLED_BG in self._attrs:
            return True
        return self._auto_styled and not (self._q_box_in_paint and _paints_itself(type(self)))

    def _q_paint_background(self, painter):
        if self._is_window and _TRANSLUCENT not in self._attrs:
            painter.fillRect(QRect(0, 0, self._w, self._h), self.palette().color(QPalette.Window))
        elif self._auto_fill:
            painter.fillRect(QRect(0, 0, self._w, self._h), self.palette().color(self.backgroundRole()))
        if self._styled() or self._is_window:
            style = self._style()
            if not style.is_empty():
                _qss.draw_box(painter, QRect(0, 0, self._w, self._h), style)

    def _render(self):
        """The display list of this widget alone (children paint on their own canvases)."""
        ops = []
        self._ops = ops
        try:
            if self._is_window or self._auto_fill or self._styled():
                painter = QPainter(self)
                self._q_paint_background(painter)
                painter.end()
            GUI.send(self, QPaintEvent(QRect(0, 0, self._w, self._h)))
        finally:
            self._ops = None
        return ops

    def update(self, *args):
        if self._updates:
            GUI.paint_dirty[self] = True

    def repaint(self, *args):
        # Qt paints before this returns. Here the page gets the drawing now, not after the handler.
        self.update()
        if self._vis:
            GUI.flush()

    def setUpdatesEnabled(self, on):
        self._updates = bool(on)
        if on:
            self.update()

    def updatesEnabled(self):
        return self._updates

    def render(self, target, *args, **kwargs):
        """Paint this widget and its children on a painter or a paint device."""
        self._q_prepare_render()
        painter = target if isinstance(target, QPainter) else QPainter(target)
        offset = next((a for a in args if isinstance(a, QPoint)), QPoint(0, 0))
        painter.save()
        painter.translate(offset.x(), offset.y())
        self._render_tree(painter)
        painter.restore()
        if painter is not target:
            painter.end()

    def _render_tree(self, painter):
        ops = self._render()
        if ops:
            layer = QPixmap(max(1, self._w), max(1, self._h))
            layer._ops = ops
            painter.drawPixmap(0, 0, layer)
        for child in self._kids:
            if child._hidden:
                continue
            painter.save()
            painter.setClipRect(QRect(child._x, child._y, child._w, child._h), Qt.IntersectClip)
            painter.translate(child._x, child._y)
            child._render_tree(painter)
            painter.restore()

    def _q_prepare_render(self):
        """A widget that is not on screen is laid out before it is drawn, as in Qt: the layouts of its window
        run, and the resize events that waited for the show are sent."""
        top = self._q_window()
        if self._vis:
            top._q_send_pending(True)
            return
        # Hidden widgets from this one up count as shown while the tree is laid out.
        unhidden = []
        widget = self
        while widget is not None:
            if widget._hidden:
                widget._hidden = False
                unhidden.append(widget)
                item = widget._item
                if item is not None and item._container is not None:
                    item._container.invalidate()
            if widget is top:
                break
            widget = widget._parent
        try:
            if top._q_layout is not None:
                top._q_layout.activate()
            if not top._sized and not top._placed:
                top.adjustSize()
            top._q_activate_child_layouts()
        finally:
            for widget in unhidden:
                widget._hidden = True
                item = widget._item
                if item is not None and item._container is not None:
                    item._container.invalidate()

    def _q_send_pending(self, recursive):
        if self._pending_move:
            self._pending_move = False
            GUI.send(self, QMoveEvent(QPoint(self._x, self._y), QPoint(self._x, self._y)))
        if self._pending_resize:
            self._pending_resize = False
            if self._q_layout is not None:
                self._q_layout._resized()
            GUI.send(self, QResizeEvent(QSize(self._w, self._h), QSize(-1, -1)))
        if recursive:
            for child in list(self._kids):
                if not child._is_window:
                    child._q_send_pending(True)

    def _q_activate_child_layouts(self):
        self._q_send_pending(False)
        for child in list(self._kids):
            if child._hidden or child._is_window:
                continue
            if child._q_layout is not None:
                child._q_layout.activate()
            child._q_activate_child_layouts()

    def grab(self, *args):
        self._q_prepare_render()
        pixmap = QPixmap(max(1, self._w), max(1, self._h))
        pixmap.fill(Qt.transparent)
        self.render(pixmap)
        if args and isinstance(args[0], QRect):
            return pixmap.copy(args[0])
        return pixmap

    # Style

    def _qss_classes(self):
        cls = type(self)
        names = cls.__dict__.get("_class_names")
        if names is None:
            names = tuple(k.__name__ for k in cls.__mro__ if k.__name__ not in ("QtBase", "object"))
            cls._class_names = names
        return names

    def _qss_sheets(self):
        sheets = []
        widget = self
        while widget is not None:
            if widget._sheet_text:
                if widget._sheet is None:
                    widget._sheet = _qss.parse(widget._sheet_text)
                sheets.append((widget._sheet, widget))
            parent = widget._parent
            widget = parent if isinstance(parent, QWidget) else None
        sheets.append((GUI.app_sheet, None))
        sheets.append((GUI.base_sheet, None))
        sheets.reverse()
        return sheets

    def _states(self):
        states = set()
        if not self.isEnabled():
            states.add("disabled")
        if self in GUI.hover:
            states.add("hover")
        if GUI.focus is self:
            states.add("focus")
        if self._is_window:
            states.add("window")
        return states

    def _style(self, sub="", extra=()):
        states = self._states()
        if extra:
            states.update(extra)
        return _qss.resolve(self, sub, frozenset(states))

    def _base_style(self):
        """The style without hover or focus: what sizes and fonts follow."""
        return _qss.resolve(self, "", frozenset(("disabled",)) if not self.isEnabled() else frozenset())

    def _restyle(self, relayout=True, changed=False):
        """Forget what was resolved from the style sheets, here and below. `changed` says that a style sheet or
        the place under the sheets changed, which is when Qt tells every widget below of a new style."""
        stack = [self]
        while stack:
            widget = stack.pop()
            widget._qss_cache = {}
            widget._font_cache = None
            stack.extend(widget._kids)
            widget.update()
            widget._rec_dirty()
            if changed:
                widget._q_frame_event()
        if relayout:
            self.updateGeometry()

    def _q_frame_event(self):
        """A new style, a new parent or the first polish reached this widget. A frame reads its width then."""

    def _q_polish_tree(self):
        """The first polish of this widget and of all below it, hidden ones too, as Qt does before a show."""
        stack = [self]
        while stack:
            widget = stack.pop()
            stack.extend(widget._kids)
            if not widget._q_polished:
                widget._q_polished = True
                widget._q_frame_event()

    def styleSheet(self):
        return self._sheet_text

    def _q_under_widget_sheet(self):
        widget = self._parent
        while isinstance(widget, QWidget):
            if widget._sheet_text:
                return True
            widget = widget._parent
        return False

    def setStyleSheet(self, text):
        text = text or ""
        if text == self._sheet_text:
            return
        # The first style sheet of a widget that stands under no other widget's sheet changes its style object.
        if text and not self._sheet_text and not self._q_under_widget_sheet():
            self._q_frame_fresh = True
        self._sheet_text = text
        self._sheet = None
        self._restyle(changed=True)
        GUI.send(self, QEvent(QEvent.StyleChange))

    def style(self):
        return GUI.style

    def setStyle(self, style):
        pass

    _q_polished = False
    _q_frame_fresh = False

    def ensurePolished(self):
        if not self._q_polished:
            self._q_polish_tree()

    def setObjectName(self, name):
        super().setObjectName(name)
        if self._qss_cache:
            self._restyle()

    def setProperty(self, name, value):
        changed = self._q_props.get(str(name), None) != value
        super().setProperty(name, value)
        if changed and self._qss_cache:
            self._qss_cache = {}
            self._font_cache = None
            self.update()
        return True

    def _q_natural_font(self):
        """What the widget has before its own font: the font of its parent, or of the application. Under a
        style sheet Qt hands the font of a parent down only to the children it names itself."""
        parent = self._parent
        if not self._is_window and parent is not None:
            if self._q_styled_with_parent() or self.objectName().startswith("qt_") or not (
                    GUI.app_sheet_text or self._sheet_text or self._q_under_widget_sheet()):
                return parent._q_plain_font()
        font = QGuiApplication.font()
        font.setResolveMask(0)
        return font

    def _q_plain_font(self):
        """The font without the style sheets: what the children inherit. A font from a style sheet stays with
        the widget the rule names, as in Qt. Only the properties that were set on the font of the widget
        count; the others come from above."""
        natural = self._q_natural_font()
        own = self._q_font
        if own is None:
            return natural
        font = own.resolve(natural)
        font.setResolveMask(own.resolveMask() | natural.resolveMask())
        return font

    def _q_styled_with_parent(self):
        """Qt styles a viewport with the rule of its scroll area, and the line edit inside a combo box or a spin
        box with the rule of that box."""
        parent = self._parent
        if getattr(parent, "_q_viewport", None) is self:
            return True
        if any(c.__name__ == "QLineEdit" for c in type(self).__mro__):
            return any(c.__name__ in ("QComboBox", "QAbstractSpinBox") for c in type(parent).__mro__)
        return False

    def font(self):
        cached = self._font_cache
        if cached is None:
            if not self._is_window and self._parent is not None and self._q_styled_with_parent():
                cached = QFont(self._parent.font())
                if self._q_font is not None:
                    cached = self._q_font.resolve(cached)
            else:
                cached = self._q_plain_font()
            style = self._base_style()
            if style.changes_font():
                cached = style.font(cached)
            self._font_cache = cached
        return QFont(cached)

    def setFont(self, font):
        self._q_font = QFont(font)
        stack = [self]
        while stack:
            widget = stack.pop()
            widget._font_cache = None
            stack.extend(widget._kids)
        self.update()
        self.updateGeometry()
        GUI.send(self, QEvent(QEvent.FontChange))

    def fontMetrics(self):
        return QFontMetrics(self.font())

    def fontInfo(self):
        return QFontInfo(self.font())

    def palette(self):
        if self._q_palette is not None:
            return QPalette(self._q_palette)
        if not self._is_window and self._parent is not None and self._parent._q_palette is not None:
            return self._parent.palette()
        return QGuiApplication.palette()

    def setPalette(self, palette):
        self._q_palette = QPalette(palette)
        self.update()
        GUI.send(self, QEvent(QEvent.PaletteChange))

    def setAutoFillBackground(self, on):
        self._auto_fill = bool(on)
        self.update()

    def autoFillBackground(self):
        return self._auto_fill

    def setBackgroundRole(self, role):
        self._bg_role = role
        self.update()

    def setForegroundRole(self, role):
        pass

    def backgroundRole(self):
        """The role set on this widget, else the one of the nearest ancestor that has one."""
        widget = self
        while widget is not None:
            role = widget.__dict__.get("_bg_role")
            if role is not None and int(role) != int(QPalette.NoRole):
                return role
            parent = widget._parent
            widget = parent if isinstance(parent, QWidget) and not widget._is_window else None
        return QPalette.Window

    def foregroundRole(self):
        return QPalette.WindowText

    def setGraphicsEffect(self, effect):
        self._effect = effect
        if effect is not None:
            effect._widget = self
            effect._apply()

    def graphicsEffect(self):
        return self._effect

    def setWindowOpacity(self, opacity):
        self._opacity = float(opacity)
        self._rec_dirty()

    def windowOpacity(self):
        return self._opacity

    def setMask(self, *args):
        pass

    def clearMask(self):
        pass

    # Attributes and window state

    def setAttribute(self, attribute, on=True):
        value = int(attribute)
        if on:
            self._attrs.add(value)
        else:
            self._attrs.discard(value)
        if value in (_STYLED_BG, _TRANSLUCENT):
            self.update()

    def testAttribute(self, attribute):
        return int(attribute) in self._attrs

    def windowFlags(self):
        return QEnum(self._flags, "", "WindowType")

    def setWindowFlags(self, flags):
        flags = int(flags)
        if self._parent is None:
            flags |= _WINDOW
        was_window = self._is_window
        self._flags = flags
        now_window = self._parent is None or bool(flags & _WINDOW)
        if now_window != was_window:
            parent = self._parent
            shown = self in GUI.windows
            if was_window:
                if shown:
                    GUI.hide_window(self)
                if self in GUI.all_windows:
                    GUI.all_windows.remove(self)
                parent._kids.append(self)
            else:
                if self in parent._kids:
                    parent._kids.remove(self)
                GUI.all_windows.append(self)
                self._hidden = True
            self._is_window = now_window
            parent._rec_dirty()
        self._rec_dirty()

    def setWindowFlag(self, flag, on=True):
        self.setWindowFlags(self._flags | int(flag) if on else self._flags & ~int(flag))

    def windowType(self):
        return Qt.WindowType(self._flags & _TYPE_MASK)

    def setWindowTitle(self, title):
        title = str(title)
        if title != self._title:
            self._title = title
            self._rec_dirty()
            if self is GUI.main_window:
                GUI.cmds.append({"c": "title", "text": title.replace("[*]", "")})
            GUI.send(self, QEvent(QEvent.WindowTitleChange))
            self.windowTitleChanged.emit(title)

    def windowTitle(self):
        return self._title

    def setWindowIcon(self, icon):
        self._window_icon = icon

    def windowIcon(self):
        return self._window_icon if self._window_icon is not None else QGuiApplication.windowIcon()

    def setWindowModality(self, modality):
        self._modality = modality
        self._modal = int(modality) != int(Qt.NonModal)

    def windowModality(self):
        return self._modality

    def isModal(self):
        return self._modal

    def setWindowModified(self, on):
        self._window_modified = bool(on)

    def isWindowModified(self):
        return self.__dict__.get("_window_modified", False)

    def setWindowFilePath(self, path):
        self._window_file_path = path

    def windowFilePath(self):
        return self.__dict__.get("_window_file_path", "")

    def windowState(self):
        return self.__dict__.get("_q_window_state", Qt.WindowNoState)

    def setWindowState(self, state):
        was_full = self.isFullScreen()
        self._q_window_state = state
        if self.isFullScreen() != was_full and self in GUI.windows and self is not GUI.main_window:
            if was_full:
                self._set_geometry(*self.__dict__.pop("_q_normal_geometry", (self._x, self._y, self._w, self._h)))
            else:
                self._q_fill_page()
            GUI.rec_dirty[self] = True

    def isMaximized(self):
        return self is GUI.main_window or bool(int(self.windowState()) & int(Qt.WindowMaximized))

    def isMinimized(self):
        return False

    def isFullScreen(self):
        return bool(int(self.windowState()) & int(Qt.WindowFullScreen))

    def showMaximized(self):
        self.show()

    def showFullScreen(self):
        self.setWindowState(self.windowState() | Qt.WindowFullScreen)
        self.show()

    def showNormal(self):
        self.setWindowState(Qt.WindowNoState)
        self.show()

    def _q_fill_page(self):
        """The page is the screen of a full-screen window: the window covers it and has no frame."""
        self._q_normal_geometry = (self._x, self._y, self._w, self._h)
        size = GUI.screen_size()
        self._set_geometry(0, 0, size.width(), size.height())

    def showMinimized(self):
        pass

    def winId(self):
        return self._id

    effectiveWinId = winId

    def windowHandle(self):
        return Null

    def screen(self):
        return QGuiApplication.primaryScreen()

    def devicePixelRatio(self):
        return float(QGuiApplication.devicePixelRatio())

    devicePixelRatioF = devicePixelRatio

    def logicalDpiX(self):
        return 96

    logicalDpiY = physicalDpiX = physicalDpiY = logicalDpiX

    def saveGeometry(self):
        return _core.QByteArray(json.dumps([self._x, self._y, self._w, self._h]).encode("ascii"))

    def restoreGeometry(self, data):
        try:
            x, y, w, h = json.loads(bytes(data).decode("ascii"))
        except (TypeError, ValueError):
            return False
        self.setGeometry(int(x), int(y), int(w), int(h))
        return True

    def isActiveWindow(self):
        return GUI.active is self._q_window()

    def activateWindow(self):
        window = self._q_window()
        if window in GUI.windows:
            GUI.raise_window(window)
            GUI.activate(window)

    # Visibility

    def isHidden(self):
        return self._hidden

    def isVisible(self):
        return self._vis

    def isVisibleTo(self, ancestor):
        widget = self
        while widget is not None and widget is not ancestor:
            if widget._hidden:
                return False
            if widget._is_window:
                return True
            widget = widget._parent
        return True

    def setVisible(self, visible):
        visible = bool(visible)
        self._explicit = True
        if visible:
            # Qt goes by the hidden flag. A widget that a slot hid while it was being shown is on screen and
            # marked hidden; showing it again must clear the mark.
            if self._vis and not self._hidden:
                return
            was_hidden = self._hidden
            self._hidden = False
            self._rec_dirty()
            if self._is_window:
                self._show_window()
                return
            if was_hidden:
                self._update_geometry(True)
            parent = self._parent
            if parent._vis:
                if self._q_layout is not None:
                    self._q_layout.activate()
                seen = parent
                while seen is not None and seen._vis and seen._q_layout is not None:
                    seen._q_layout.activate()
                    if seen._is_window:
                        break
                    seen = seen._parent
                if not self._sized and not self._placed and parent._q_layout is None:
                    self.adjustSize()
                self._show_tree()
        else:
            if self._hidden:
                return
            self._hidden = True
            self._rec_dirty()
            if self._is_window:
                self._hide_now()
                return
            if self._vis:
                self._hide_now()
            item = self._item
            if item is not None:
                item._clear()
                if item._container is not None:
                    item._container.invalidate()
            else:
                parent = self._parent
                if parent._q_layout is not None:
                    parent._q_layout.invalidate()
                elif parent._vis:
                    GUI.request_layout(parent)

    def show(self):
        self.setVisible(True)

    def hide(self):
        self.setVisible(False)

    def setHidden(self, hidden):
        self.setVisible(not hidden)

    def _show_window(self):
        first = not self._realized
        self._realized = True
        if first:
            # Showing a window settles the style of everything in it, hidden children too.
            stack = [self]
            while stack:
                widget = stack.pop()
                widget._q_frame_fresh = True
                stack.extend(widget._kids)
            self._q_polish_tree()
        if self._q_layout is not None:
            self._q_layout.activate()
        if not self._sized:
            self.adjustSize()
            self._sized = False
        GUI.show_window(self)
        if self.isFullScreen() and self is not GUI.main_window:
            self._q_fill_page()
        elif not self._moved and self is not GUI.main_window and GUI.window_type(self) != "tip":
            self._q_center_window()
        self._show_tree()
        GUI.window_shown(self)

    def _q_center_window(self):
        screen = GUI.screen_size()
        anchor = self._parent._q_window() if isinstance(self._parent, QWidget) else GUI.main_window
        if anchor is not None and anchor is not self and anchor in GUI.windows:
            cx, cy = anchor._x + anchor._w // 2, anchor._y + anchor._h // 2
        else:
            cx, cy = screen.width() // 2, screen.height() // 2
        top = TITLE_BAR + 1 if GUI.window_type(self) == "dialog" else 0
        x = max(1, min(cx - self._w // 2, screen.width() - self._w - 1))
        y = max(top, min(cy - self._h // 2 + top // 2, screen.height() - self._h - 1))
        self._set_geometry(x, y, self._w, self._h)

    def _show_tree(self):
        """This widget and its shown descendants come on screen. Children hear of it before their parent."""
        if self._deleted or self._vis:
            return
        if not self._q_polished:
            self._q_polish_tree()
        if self._q_layout is not None:
            self._q_layout.activate()
        self._vis = True
        if not self._sent or self._stale:
            GUI.rec_dirty[self] = True
        if self._pending_resize:
            self._pending_resize = False
            if self._q_layout is not None:
                self._q_layout._resized()
            GUI.send(self, QResizeEvent(QSize(self._w, self._h), QSize(-1, -1)))
        if self._pending_move:
            self._pending_move = False
            GUI.send(self, QMoveEvent(QPoint(self._x, self._y), QPoint(self._x, self._y)))
        for child in list(self._kids):
            if not child._hidden and not child._is_window:
                child._show_tree()
        GUI.paint_dirty[self] = True
        GUI.send(self, QShowEvent())

    def _hide_now(self):
        """Take this widget off the screen: its window leaves the display, focus and the mouse let go."""
        if self._is_window:
            GUI.hide_window(self)
        if not self._vis:
            return
        focus = GUI.focus
        had_focus = focus is not None and (focus is self or self.isAncestorOf(focus))
        self._hide_tree()
        if had_focus and GUI.focus is focus:
            GUI.set_focus(None)
        grab = GUI.grab
        if grab is not None and not grab._vis:
            GUI.grab = None
        if any(not widget._vis for widget in GUI.hover):
            app = QApplication.instance()
            pos = app._mouse_pos if app is not None else QPoint(0, 0)
            GUI.set_hover(GUI._mouse_target(pos.x(), pos.y(), False) if GUI.grab is None else None)

    def _hide_tree(self):
        self._vis = False
        if not self._deleted:
            GUI.send(self, QHideEvent())
        for child in list(self._kids):
            if child._vis and not child._is_window:
                child._hide_tree()

    def close(self):
        event = QCloseEvent()
        GUI.send(self, event)
        if not event.isAccepted():
            return False
        if not self._deleted:
            self.hide()
            if _DELETE_ON_CLOSE in self._attrs:
                self.deleteLater()
        return True

    # Enabled

    def isEnabled(self):
        widget = self
        while True:
            if not widget._enabled:
                return False
            if widget._is_window:
                return True
            widget = widget._parent

    def isEnabledTo(self, ancestor):
        widget = self
        while widget is not None and widget is not ancestor:
            if not widget._enabled:
                return False
            if widget._is_window:
                return True
            widget = widget._parent
        return True

    def setEnabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self._enabled:
            return
        was = self.isEnabled()
        self._enabled = enabled
        if was == self.isEnabled():
            return
        stack = [self]
        while stack:
            widget = stack.pop()
            widget._qss_cache = {}
            widget._font_cache = None
            widget.update()
            if widget._native() is not None:
                widget._rec_dirty()
            if not widget._deleted:
                GUI.send(widget, QEvent(QEvent.EnabledChange))
            stack.extend(child for child in widget._kids if child._enabled)
        if not enabled and GUI.focus is not None and (GUI.focus is self or self.isAncestorOf(GUI.focus)):
            GUI.set_focus(None)

    def setDisabled(self, disabled):
        self.setEnabled(not disabled)

    # Geometry

    def x(self):
        return self._x

    def y(self):
        return self._y

    def pos(self):
        return QPoint(self._x, self._y)

    def width(self):
        return self._w

    def height(self):
        return self._h

    def size(self):
        return QSize(self._w, self._h)

    def rect(self):
        return QRect(0, 0, self._w, self._h)

    def geometry(self):
        return QRect(self._x, self._y, self._w, self._h)

    normalGeometry = geometry

    def frameGeometry(self):
        if self._is_window:
            return GUI.frame_rect(self)
        return self.geometry()

    def frameSize(self):
        return self.frameGeometry().size()

    def childrenRect(self):
        rect = QRect()
        for child in self._kids:
            if not child._hidden and not child._is_window:
                rect = rect.united(child.geometry())
        return rect

    def visibleRegion(self):
        return QRegion(self.rect())

    def _set_geometry(self, x, y, w, h):
        """Move and resize. Layouts and containers call this; it does not count as a size the program chose."""
        x, y = int(x), int(y)
        w = max(self._minw, min(int(w), self._maxw))
        h = max(self._minh, min(int(h), self._maxh))
        w, h = max(0, w), max(0, h)
        moved = x != self._x or y != self._y
        resized = w != self._w or h != self._h
        if not moved and not resized:
            return
        old_pos, old_size = QPoint(self._x, self._y), QSize(self._w, self._h)
        self._x, self._y, self._w, self._h = x, y, w, h
        self._placed = True
        GUI.rec_dirty[self] = True
        if resized:
            GUI.paint_dirty[self] = True
            if self._vis:
                self._pending_resize = False
                if self._q_layout is not None:
                    self._q_layout._resized()
                GUI.send(self, QResizeEvent(QSize(w, h), old_size))
            else:
                self._pending_resize = True
        if moved:
            if self._vis:
                self._pending_move = False
                GUI.send(self, QMoveEvent(QPoint(x, y), old_pos))
            else:
                self._pending_move = True

    def setGeometry(self, *args):
        if len(args) == 1:
            rect = args[0]
            x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        else:
            x, y, w, h = args
        self._sized = True
        self._moved = True
        self._set_geometry(x, y, w, h)

    def move(self, *args):
        if len(args) == 1:
            x, y = args[0].x(), args[0].y()
        else:
            x, y = args
        self._moved = True
        self._set_geometry(x, y, self._w, self._h)

    def resize(self, *args):
        if len(args) == 1:
            w, h = args[0].width(), args[0].height()
        else:
            w, h = args
        self._sized = True
        self._set_geometry(self._x, self._y, w, h)

    def adjustSize(self):
        hint = self.sizeHint()
        w, h = hint.width(), hint.height()
        layout = self._q_layout
        if self._is_window:
            if layout is not None:
                if layout.hasHeightForWidth():
                    h = layout.totalHeightForWidth(w)
                expanding = int(layout.expandingDirections())
            else:
                if self._policy._hfw:
                    h = self.heightForWidth(w)
                expanding = int(self._policy.expandingDirections())
            if expanding & int(Qt.Horizontal):
                w = max(w, 200)
            if expanding & int(Qt.Vertical):
                h = max(h, 100)
            screen = GUI.screen_size()
            w = min(w, max(120, screen.width() - 32))
            h = min(h, max(80, screen.height() - TITLE_BAR - 32))
        if w < 0 or h < 0:
            if layout is not None:
                if layout.hasHeightForWidth():
                    h = layout.totalHeightForWidth(w)
            elif self._policy._hfw:
                h = self.heightForWidth(w)
        if w < 0 or h < 0:
            rect = self.childrenRect()
            if rect.isNull():
                if layout is not None:
                    layout.activate()
                return
            w, h = rect.width() + 2 * rect.x(), rect.height() + 2 * rect.y()
        if layout is not None:
            layout.activate()
        sized, placed = self._sized, self._placed
        self._set_geometry(self._x, self._y, w, h)
        self._sized, self._placed = sized, placed

    def minimumSize(self):
        return QSize(self._minw, self._minh)

    def maximumSize(self):
        return QSize(self._maxw, self._maxh)

    def minimumWidth(self):
        return self._minw

    def minimumHeight(self):
        return self._minh

    def maximumWidth(self):
        return self._maxw

    def maximumHeight(self):
        return self._maxh

    def _set_min(self, w, h):
        w = 0 if w == QWIDGETSIZE_MAX else max(0, int(w))
        h = 0 if h == QWIDGETSIZE_MAX else max(0, int(h))
        if (w, h) == (self._minw, self._minh):
            return False
        self._minw, self._minh = w, h
        self._explicit_min = (1 if w else 0) | (2 if h else 0)
        return True

    def _set_max(self, w, h):
        w = min(QWIDGETSIZE_MAX, max(0, int(w)))
        h = min(QWIDGETSIZE_MAX, max(0, int(h)))
        if (w, h) == (self._maxw, self._maxh):
            return False
        self._maxw, self._maxh = w, h
        return True

    def _keep_within_limits(self):
        sized, placed = self._sized, self._placed
        self._set_geometry(self._x, self._y, self._w, self._h)
        self._sized, self._placed = sized, placed

    def setMinimumSize(self, *args):
        w, h = (args[0].width(), args[0].height()) if len(args) == 1 else args
        if not self._set_min(w, h):
            return
        self._keep_within_limits()
        self._update_geometry(self._minw == self._maxw and self._minh == self._maxh)

    def setMaximumSize(self, *args):
        w, h = (args[0].width(), args[0].height()) if len(args) == 1 else args
        if not self._set_max(w, h):
            return
        self._keep_within_limits()
        self._update_geometry(self._minw == self._maxw and self._minh == self._maxh)

    def setMinimumWidth(self, w):
        explicit = self._explicit_min | (1 if w else 0)
        self.setMinimumSize(w, self._minh)
        self._explicit_min = explicit

    def setMinimumHeight(self, h):
        explicit = self._explicit_min | (2 if h else 0)
        self.setMinimumSize(self._minw, h)
        self._explicit_min = explicit

    def setMaximumWidth(self, w):
        self.setMaximumSize(w, self._maxh)

    def setMaximumHeight(self, h):
        self.setMaximumSize(self._maxw, h)

    def setFixedSize(self, *args):
        w, h = (args[0].width(), args[0].height()) if len(args) == 1 else args
        w, h = int(w), int(h)
        changed = self._set_min(w, h)
        changed = self._set_max(w, h) or changed
        if not changed:
            return
        if not self._is_window:
            self._update_geometry(True)
        if w != QWIDGETSIZE_MAX or h != QWIDGETSIZE_MAX:
            self.resize(w, h)

    def setFixedWidth(self, w):
        explicit = self._explicit_min | 1
        self.setMinimumSize(w, self._minh)
        self.setMaximumSize(w, self._maxh)
        self._explicit_min = explicit

    def setFixedHeight(self, h):
        explicit = self._explicit_min | 2
        self.setMinimumSize(self._minw, h)
        self.setMaximumSize(self._maxw, h)
        self._explicit_min = explicit

    def setSizeIncrement(self, *args):
        pass

    def setBaseSize(self, *args):
        pass

    def sizePolicy(self):
        return QSizePolicy(self._policy)

    def setSizePolicy(self, *args):
        policy = args[0] if len(args) == 1 else QSizePolicy(args[0], args[1])
        if policy != self._policy or policy._retain != self._policy._retain:
            self._policy = QSizePolicy(policy)
            self._update_geometry(False)

    def sizeHint(self):
        if self._q_layout is not None:
            return self._q_layout.totalSizeHint()
        return QSize(-1, -1)

    def minimumSizeHint(self):
        if self._q_layout is not None:
            return self._q_layout.totalMinimumSize()
        return QSize(-1, -1)

    def hasHeightForWidth(self):
        if self._q_layout is not None:
            return self._q_layout.hasHeightForWidth()
        return self._policy._hfw

    def heightForWidth(self, width):
        if self._q_layout is not None and self._q_layout.hasHeightForWidth():
            return self._q_layout.totalHeightForWidth(width)
        return -1

    def updateGeometry(self):
        self._update_geometry(False)

    def _update_geometry(self, force):
        """The size this widget asks for changed: the layout that holds it must look again."""
        item = self._item
        if item is not None:
            item._clear()
        if not force and self._minw == self._maxw and self._minh == self._maxh:
            return
        if self._is_window or (self._hidden and not self._policy._retain):
            return
        if item is not None and item._container is not None:
            item._container.invalidate()
            return
        parent = self._parent
        if parent._q_layout is not None:
            parent._q_layout.invalidate()
        elif parent._vis:
            GUI.request_layout(parent)

    def contentsMargins(self):
        l, t, r, b = self._frame_margins()
        m = self._margins
        return QMargins(m[0] + l, m[1] + t, m[2] + r, m[3] + b)

    def setContentsMargins(self, *args):
        if len(args) == 1:
            m = args[0]
            margins = (m.left(), m.top(), m.right(), m.bottom())
        else:
            margins = tuple(int(v) for v in args)
        if margins != self._margins:
            self._margins = margins
            self._margins_changed()

    def _margins_changed(self):
        if self._q_layout is not None:
            self._q_layout.invalidate()
        self._update_geometry(False)
        self.update()

    def getContentsMargins(self):
        m = self.contentsMargins()
        return m.left(), m.top(), m.right(), m.bottom()

    def _frame_margins(self):
        return 0, 0, 0, 0

    def contentsRect(self):
        m = self.contentsMargins()
        return QRect(m.left(), m.top(), max(0, self._w - m.left() - m.right()),
                     max(0, self._h - m.top() - m.bottom()))

    def layout(self):
        return self._q_layout

    def setLayout(self, layout):
        if layout is None or layout is self._q_layout:
            return
        if self._q_layout is not None:
            note_unimplemented("QWidget", "setLayout over an existing layout")
            return
        layout._attach(self)

    def setLayoutDirection(self, direction):
        pass

    def layoutDirection(self):
        return Qt.LeftToRight

    def isRightToLeft(self):
        return False

    def isLeftToRight(self):
        return True

    # Coordinates

    def _q_origin(self):
        x = y = 0
        widget = self
        while True:
            x += widget._x
            y += widget._y
            if widget._is_window:
                return x, y
            widget = widget._parent

    @staticmethod
    def _shifted(point, dx, dy):
        if isinstance(point, QPointF):
            return QPointF(point.x() + dx, point.y() + dy)
        return QPoint(int(point.x() + dx), int(point.y() + dy))

    def mapToGlobal(self, point):
        x, y = self._q_origin()
        return self._shifted(point, x, y)

    def mapFromGlobal(self, point):
        x, y = self._q_origin()
        return self._shifted(point, -x, -y)

    def mapToParent(self, point):
        return self._shifted(point, self._x, self._y)

    def mapFromParent(self, point):
        return self._shifted(point, -self._x, -self._y)

    def mapTo(self, ancestor, point):
        ax, ay = ancestor._q_origin()
        x, y = self._q_origin()
        return self._shifted(point, x - ax, y - ay)

    def mapFrom(self, ancestor, point):
        ax, ay = ancestor._q_origin()
        x, y = self._q_origin()
        return self._shifted(point, ax - x, ay - y)

    # Focus and input

    def setFocus(self, reason=None):
        if not self.isEnabled():
            return
        target = self
        seen = 0
        while target._focus_proxy is not None and seen < 10:
            target = target._focus_proxy
            seen += 1
        window = target._q_window()
        window._focus_child = target
        if window in GUI.windows and (GUI.active is window or window in GUI.popups or GUI.active is None):
            GUI.set_focus(target, reason)

    def clearFocus(self):
        if GUI.focus is self or self._focus_proxy is not None and GUI.focus is self._focus_proxy:
            GUI.set_focus(None)
        window = self._q_window()
        if window._focus_child is self:
            window._focus_child = None

    def hasFocus(self):
        focus = GUI.focus
        if focus is None:
            return False
        if focus is self:
            return True
        proxy = self._focus_proxy
        seen = 0
        while proxy is not None and seen < 10:
            if proxy is focus:
                return True
            proxy = proxy._focus_proxy
            seen += 1
        return False

    def focusWidget(self):
        child = self._q_window()._focus_child
        if child is not None and not child._deleted and (child is self or self.isAncestorOf(child)):
            return child
        return None

    def setFocusPolicy(self, policy):
        self._focus_policy = policy

    def focusPolicy(self):
        return self._focus_policy

    def setFocusProxy(self, widget):
        self._focus_proxy = widget

    def focusProxy(self):
        return self._focus_proxy

    def focusNextPrevChild(self, forward):
        return GUI.focus_next(self._q_window(), forward)

    def focusNextChild(self):
        return self.focusNextPrevChild(True)

    def focusPreviousChild(self):
        return self.focusNextPrevChild(False)

    def nextInFocusChain(self):
        chain = GUI.focus_chain(self._q_window())
        if self in chain:
            return chain[(chain.index(self) + 1) % len(chain)]
        return chain[0] if chain else self

    @staticmethod
    def setTabOrder(*widgets):
        pass

    def underMouse(self):
        return self in GUI.hover

    def setMouseTracking(self, on):
        self._mouse_tracking = bool(on)

    def hasMouseTracking(self):
        return self._mouse_tracking

    def setTabletTracking(self, on):
        pass

    def grabMouse(self, *args):
        GUI.grab_explicit = self

    def releaseMouse(self):
        if GUI.grab_explicit is self:
            GUI.grab_explicit = None

    def grabKeyboard(self):
        GUI.key_grab = self

    def releaseKeyboard(self):
        if GUI.key_grab is self:
            GUI.key_grab = None

    @staticmethod
    def mouseGrabber():
        return GUI.grab_explicit or GUI.grab

    @staticmethod
    def keyboardGrabber():
        return GUI.key_grab

    def setCursor(self, cursor):
        self._cursor = cursor if isinstance(cursor, QCursor) else QCursor(cursor)
        if self in GUI.hover or GUI.grab is self:
            GUI.update_cursor()

    def unsetCursor(self):
        self._cursor = None
        if self in GUI.hover or GUI.grab is self:
            GUI.update_cursor()

    def cursor(self):
        return self._cursor if self._cursor is not None else QCursor(Qt.ArrowCursor)

    def setAcceptDrops(self, on):
        self._accept_drops = bool(on)

    def acceptDrops(self):
        return self._accept_drops

    def setContextMenuPolicy(self, policy):
        self._context_policy = policy

    def contextMenuPolicy(self):
        return self._context_policy

    def setInputMethodHints(self, hints):
        pass

    def setToolTip(self, text):
        self._tooltip = text or ""

    def toolTip(self):
        return self._tooltip

    def setToolTipDuration(self, ms):
        pass

    def setStatusTip(self, text):
        self._status_tip = text

    def statusTip(self):
        return self.__dict__.get("_status_tip", "")

    def setWhatsThis(self, text):
        self._whats_this = text

    def whatsThis(self):
        return self.__dict__.get("_whats_this", "")

    def setAccessibleName(self, name):
        self._accessible_name = name

    def accessibleName(self):
        return self.__dict__.get("_accessible_name", "")

    def setAccessibleDescription(self, text):
        self._accessible_description = text

    def accessibleDescription(self):
        return self.__dict__.get("_accessible_description", "")

    def setLocale(self, locale):
        pass

    def locale(self):
        return _core.QLocale()

    # Actions

    def addAction(self, *args):
        """addAction(action), and the forms that make one: (text), (icon, text), each with an optional slot
        and shortcut."""
        if args and isinstance(args[0], QAction):
            return self.insertAction(None, args[0])
        action = self._make_action(args)
        self.insertAction(None, action)
        return action

    def _make_action(self, args):
        icon = next((a for a in args if isinstance(a, QIcon)), None)
        text = next((a for a in args if isinstance(a, str)), "")
        action = QAction(icon, text, self) if icon is not None else QAction(text, self)
        for arg in args:
            if isinstance(arg, QKeySequence):
                action.setShortcut(arg)
            elif callable(arg) and not isinstance(arg, (str, QIcon)):
                action.triggered.connect(arg)
        return action

    def addActions(self, actions):
        for action in actions:
            self.insertAction(None, action)

    def insertAction(self, before, action):
        if action in self._actions:
            self._actions.remove(action)
        index = self._actions.index(before) if before in self._actions else len(self._actions)
        self._actions.insert(index, action)
        if self not in action._widgets:
            action._widgets.append(self)
        GUI.send(self, QActionEvent(QEvent.ActionAdded, action, before))
        return action

    def insertActions(self, before, actions):
        for action in actions:
            self.insertAction(before, action)

    def removeAction(self, action):
        if action in self._actions:
            self._actions.remove(action)
            if self in action._widgets:
                action._widgets.remove(self)
            if not self._deleted:
                GUI.send(self, QActionEvent(QEvent.ActionRemoved, action))

    def actions(self):
        return list(self._actions)

    def _action_changed(self, action):
        GUI.send(self, QActionEvent(QEvent.ActionChanged, action))

    def _show_actions_menu(self, global_pos):
        from ._menus import QMenu
        if self._actions:
            QMenu.exec(self._actions, global_pos, None, self)

    # Events

    def event(self, event):
        kind = int(event.type())
        name = _handlers().get(kind)
        if name is not None:
            getattr(self, name)(event)
            return True
        if kind == int(QEvent.ToolTip):
            if self._tooltip and GUI.tooltip is not None:
                GUI.tooltip.showText(event.globalPos(), self._tooltip, self)
                event.accept()
            else:
                event.ignore()
            return True
        if kind == int(QEvent.ShortcutOverride):
            event.ignore()
            return True
        if kind == int(QEvent.LayoutRequest):
            if self._q_layout is not None:
                self._q_layout.activate()
            return True
        return False

    def mousePressEvent(self, event):
        if self._is_window and int(self._flags) & _TYPE_MASK == _POPUP:
            if not self.rect().contains(event.position().toPoint()):
                self.close()
            event.accept()
            return
        event.ignore()

    def mouseReleaseEvent(self, event):
        event.ignore()

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)

    def mouseMoveEvent(self, event):
        event.ignore()

    def wheelEvent(self, event):
        event.ignore()

    def keyPressEvent(self, event):
        if self._is_window and int(self._flags) & _TYPE_MASK == _POPUP and event.key() == Qt.Key_Escape:
            event.accept()
            self.close()
            return
        event.ignore()

    def keyReleaseEvent(self, event):
        event.ignore()

    def focusInEvent(self, event):
        pass

    def focusOutEvent(self, event):
        pass

    def enterEvent(self, event):
        pass

    def leaveEvent(self, event):
        pass

    def paintEvent(self, event):
        pass

    def moveEvent(self, event):
        pass

    def resizeEvent(self, event):
        pass

    def closeEvent(self, event):
        event.accept()

    def showEvent(self, event):
        pass

    def hideEvent(self, event):
        pass

    def contextMenuEvent(self, event):
        event.ignore()

    def dragEnterEvent(self, event):
        event.ignore()

    def dragMoveEvent(self, event):
        pass

    def dragLeaveEvent(self, event):
        pass

    def dropEvent(self, event):
        event.ignore()

    def actionEvent(self, event):
        pass

    def changeEvent(self, event):
        pass

    def timerEvent(self, event):
        pass

    def inputMethodQuery(self, query):
        return None

    @staticmethod
    def createWindowContainer(*args):
        return QWidget()

    @staticmethod
    def find(wid):
        return _by_id.get(wid)


class QGraphicsEffect(QObject):
    enabledChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._widget = None
        self._on = True

    def _apply(self):
        pass

    def setEnabled(self, on):
        self._on = bool(on)
        self._apply()

    def isEnabled(self):
        return self._on

    def update(self):
        self._apply()


class QGraphicsOpacityEffect(QGraphicsEffect):
    opacityChanged = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = 0.7

    def opacity(self):
        return self._value

    def setOpacity(self, value):
        self._value = float(value)
        self._apply()
        self.opacityChanged.emit(self._value)

    def _apply(self):
        widget = self._widget
        if widget is not None and not widget._deleted:
            widget._opacity = self._value if self._on else 1.0
            widget._rec_dirty()


class QGraphicsDropShadowEffect(QGraphicsEffect):
    """The page draws the shadow of popup windows itself; on other widgets the effect has no drawing."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._blur = 1.0
        self._offset = QPointF(8, 8)
        self._color = QColor(63, 63, 63, 180)

    def setBlurRadius(self, radius):
        self._blur = float(radius)

    def blurRadius(self):
        return self._blur

    def setOffset(self, *args):
        self._offset = QPointF(args[0]) if len(args) == 1 and not isinstance(args[0], (int, float)) else QPointF(
            float(args[0]), float(args[-1]))

    def offset(self):
        return QPointF(self._offset)

    def setXOffset(self, dx):
        self._offset = QPointF(float(dx), self._offset.y())

    def setYOffset(self, dy):
        self._offset = QPointF(self._offset.x(), float(dy))

    def setColor(self, color):
        self._color = QColor(color)

    def color(self):
        return QColor(self._color)


class QApplication(QGuiApplication):
    focusChanged = Signal(object, object)

    def __init__(self, argv=None):
        super().__init__(argv)
        self._style_name = "fusion"
        if GUI.view is not None:
            GUI.viewport(*GUI.view)

    @staticmethod
    def instance():
        return _core.QCoreApplication._app

    # Style

    @staticmethod
    def setStyle(style):
        return GUI.style

    @staticmethod
    def style():
        return GUI.style

    def styleSheet(self):
        return GUI.app_sheet_text

    def setStyleSheet(self, text):
        text = text or ""
        if text == GUI.app_sheet_text:
            return
        GUI.app_sheet_text = text
        GUI.app_sheet = _qss.parse(text)
        for window in list(GUI.all_windows):
            window._restyle(changed=True)

    def _font_changed(self):
        for window in list(GUI.all_windows):
            window._restyle()

    def _palette_changed(self):
        for window in list(GUI.all_windows):
            stack = [window]
            while stack:
                widget = stack.pop()
                widget.update()
                stack.extend(widget._kids)

    def _cursor_changed(self):
        GUI.update_cursor()

    # Windows and focus

    @staticmethod
    def activeWindow():
        return GUI.active

    @staticmethod
    def activePopupWidget():
        return GUI.popups[-1] if GUI.popups else None

    @staticmethod
    def activeModalWidget():
        return GUI.modal_window()

    @staticmethod
    def focusWidget():
        return GUI.focus

    @staticmethod
    def setActiveWindow(window):
        if window is not None:
            window.activateWindow()

    @staticmethod
    def topLevelWidgets():
        return list(GUI.all_windows)

    @staticmethod
    def allWidgets():
        return list(_by_id.values())

    @staticmethod
    def widgetAt(*args):
        point = args[0] if len(args) == 1 else QPoint(int(args[0]), int(args[1]))
        found = GUI.widget_at(int(point.x()), int(point.y()), False)
        return None if found is _FRAME else found

    @staticmethod
    def topLevelAt(*args):
        found = QApplication.widgetAt(*args)
        return found._q_window() if found is not None else None

    @staticmethod
    def closeAllWindows():
        for window in list(reversed(GUI.windows)):
            window.close()

    @staticmethod
    def startDragDistance():
        return 10

    @staticmethod
    def doubleClickInterval():
        return DOUBLE_CLICK_MS

    @staticmethod
    def cursorFlashTime():
        return 1000

    @staticmethod
    def wheelScrollLines():
        return 3

    @staticmethod
    def beep():
        pass

    @staticmethod
    def alert(*args):
        pass

    @staticmethod
    def setEffectEnabled(*args):
        pass

    @staticmethod
    def isEffectEnabled(*args):
        return False

    # Events

    def installEventFilter(self, obj):
        if obj not in GUI.filters:
            GUI.filters.append(obj)

    def removeEventFilter(self, obj):
        if obj in GUI.filters:
            GUI.filters.remove(obj)

    @staticmethod
    def sendEvent(receiver, event):
        return GUI.send(receiver, event)

    @staticmethod
    def postEvent(receiver, event, *args):
        GUI.timers.set_timeout(lambda: GUI.send(receiver, event), 0)

    @staticmethod
    def processEvents(*args):
        GUI.process_events()

    @staticmethod
    def sendPostedEvents(*args):
        GUI.run_deferred()

    def notify(self, receiver, event):
        return GUI.send(receiver, event)

    def exec(self):
        GUI.quit_flag = False
        GUI.run_loop()
        return 0

    exec_ = exec

    @staticmethod
    def quit():
        GUI.quit_flag = True

    @staticmethod
    def exit(code=0):
        GUI.quit_flag = True

    # Hooks the page layer fills in

    def _run_drag(self, drag, supported, default):
        return GUI.run_drag(drag, supported, default)

    def _cancel_drag(self):
        GUI.cancel_drag()

    def _host_copy_text(self, text):
        GUI.cmds.append({"c": "copy-text", "text": text})

    def _host_clipboard_text(self):
        return None

    def _host_open_url(self, url):
        GUI.cmds.append({"c": "open-url", "url": url})
        return True

    def _host_drop_files(self, files, x, y):
        """Files dropped on the page from outside arrive as a drop of local files. As in Qt, the widget below
        the pointer gets the drag first and its parents after it, until one accepts."""
        from . import _filebridge
        paths = [_filebridge.import_file(entry) for entry in files]
        if not paths:
            return
        mime = _core.QMimeData()
        mime.setUrls([_core.QUrl.fromLocalFile(path) for path in paths])
        gpos = QPoint(x, y)
        target = GUI.widget_at(x, y)
        if target is _FRAME:
            target = None
        while target is not None:
            if target._accept_drops:
                pos = target.mapFromGlobal(gpos)
                enter = QDragEnterEvent(pos, Qt.CopyAction, mime, Qt.NoButton, Qt.NoModifier)
                GUI.send(target, enter)
                if enter.isAccepted():
                    GUI.send(target, QDropEvent(pos, Qt.CopyAction, mime, Qt.NoButton, Qt.NoModifier))
                    return
                GUI.send(target, QDragLeaveEvent())
            target = None if target._is_window else target._parent

    def _host_fonts(self, candidates):
        return GUI.request("fonts", candidates=list(candidates))

    def _host_copy_image(self, image):
        ops = image._paint_ops() if hasattr(image, "_paint_ops") else None
        if ops:
            GUI.cmds.append({"c": "copy-ops", "w": image.width(), "h": image.height(), "scale": 1, "ops": list(ops),
                             "bg": ""})


__all__ = ["QWidget", "QApplication", "QSizePolicy", "QGraphicsEffect", "QGraphicsOpacityEffect",
           "QGraphicsDropShadowEffect", "QWIDGETSIZE_MAX", "GUI"]
