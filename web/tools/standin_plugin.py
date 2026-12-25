"""A pytest plugin that runs the desktop test suite on the stand-in toolkit.

    $env:PYTHONPATH = "web\\tools"
    python -m pytest tests -p standin_plugin -p no:cacheprovider

Loading the plugin puts the stand-in `PySide6` first on `sys.path`, gives it a fake page to draw on and adds the
`PySide6.QtTest` module the suite drives widgets with. The suite itself is not changed.
"""

import sys
import time
import types
from concurrent.futures import Future

import harness

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from xyweb import patches

SESSION = harness.Session(1280, 800, make_app=False)
HOST = SESSION.host
GUI = SESSION.gui

# The browser's one thread and its desktop bridges. The modules of the local servers stay: they exist here.
patches._threads()
patches._desktop()

# The Assistant's local server exists here and serves on a thread of its own. The browser never starts it.
_inline_thread = patches._of_application
patches._of_application = lambda thread: (
    _inline_thread(thread) and getattr(thread._target, "__module__", "") != "xyplane.ui.assistant_mcp")
# A job that waits for an answer runs an event loop of its own. In the browser the answer comes from the page.
# Here it would come from the test, which is the caller of that very loop and cannot go on. Such a wait never
# ends, so it is stopped after a few rounds and the test fails instead of hanging.
_WAIT_ROUNDS = 10
_result = Future.result


def _bounded_result(future, timeout=None):
    if not future.done():
        rounds = future.__dict__.get("_rig_rounds", 0) + 1
        future.__dict__["_rig_rounds"] = rounds
        if rounds > _WAIT_ROUNDS:
            raise RuntimeError("the job waits for an answer that only the test can give")
    return _result(future, timeout)


Future.result = _bounded_result
# The fake page keeps its own clock, which jumps over a wait. A test that polls against the real clock needs the
# timers to come due as real time passes, so the clock also follows it.
_START = time.monotonic()
HOST.now = lambda: HOST._now + (time.monotonic() - _START) * 1000.0

_ASCII = {int(Qt.Key_Backspace): "\b", int(Qt.Key_Tab): "\t", int(Qt.Key_Return): "\r", int(Qt.Key_Enter): "\r",
          int(Qt.Key_Escape): "\x1b", int(Qt.Key_Space): " "}
_CLICK_FOCUS = 0x2
_SHORTCUT_MODS = int(Qt.ControlModifier) | int(Qt.AltModifier) | int(Qt.ShiftModifier) | int(Qt.MetaModifier)


def _key_and_text(key):
    if isinstance(key, str):
        char = key[:1]
        code = ord(char.upper()) if char.isascii() else 0
        return code, char
    code = int(key)
    if code in _ASCII:
        return code, _ASCII[code]
    if 0x41 <= code <= 0x5A:
        return code, chr(code).lower()
    if 0x20 < code < 0x7F:
        return code, chr(code)
    return code, ""


class QTest:
    """The part of Qt's QTest the suite uses. As in Qt, an event goes straight to the widget it names; only a
    move without a button goes by the pointer position."""

    _buttons = 0

    @staticmethod
    def qWait(ms):
        SESSION.advance(max(int(ms), 1))

    @staticmethod
    def qWaitForWindowActive(widget, timeout=5000):
        SESSION.pump()
        return widget.isVisible()

    qWaitForWindowExposed = qWaitForWindowActive

    @staticmethod
    def qSleep(ms):
        HOST._now += ms

    # Mouse

    @staticmethod
    def _mouse(widget, kind, button, modifiers, pos):
        if pos is None or pos.isNull():
            pos = widget.rect().center()
        spot = widget.mapToGlobal(pos)
        if kind == QEvent.MouseButtonRelease:
            QTest._buttons &= ~int(button)
        elif kind != QEvent.MouseMove:
            QTest._buttons |= int(button)
            seen = widget
            while seen is not None:
                if int(seen._focus_policy) & _CLICK_FOCUS and seen.isEnabled():
                    GUI.set_focus(seen, Qt.MouseFocusReason)
                    break
                if seen._is_window:
                    break
                seen = seen._parent
        app = QApplication.instance()
        before = app._modifiers
        app._modifiers = int(modifiers)
        try:
            GUI.guard(GUI._deliver_mouse, widget, kind, spot.x(), spot.y(), button, QTest._buttons, int(modifiers))
        finally:
            app._modifiers = before

    @staticmethod
    def mousePress(widget, button, modifier=Qt.NoModifier, pos=None, delay=-1):
        QTest._mouse(widget, QEvent.MouseButtonPress, button, modifier, pos)

    @staticmethod
    def mouseRelease(widget, button, modifier=Qt.NoModifier, pos=None, delay=-1):
        QTest._mouse(widget, QEvent.MouseButtonRelease, button, modifier, pos)

    @staticmethod
    def mouseClick(widget, button, modifier=Qt.NoModifier, pos=None, delay=-1):
        QTest._mouse(widget, QEvent.MouseButtonPress, button, modifier, pos)
        QTest._mouse(widget, QEvent.MouseButtonRelease, button, modifier, pos)

    @staticmethod
    def mouseDClick(widget, button, modifier=Qt.NoModifier, pos=None, delay=-1):
        QTest._mouse(widget, QEvent.MouseButtonDblClick, button, modifier, pos)

    @staticmethod
    def mouseMove(widget, pos=None, delay=-1):
        if pos is None or pos.isNull():
            pos = widget.rect().center()
        if QTest._buttons:
            QTest._mouse(widget, QEvent.MouseMove, Qt.NoButton, Qt.NoModifier, pos)
            return
        spot = widget.mapToGlobal(pos)
        SESSION.send({"e": "mouse", "type": "move", "x": spot.x(), "y": spot.y(), "b": 0, "bs": 0, "m": 0})

    # Keys

    @staticmethod
    def _key(widget, press, key, modifiers):
        code, text = _key_and_text(key)
        mods = int(modifiers)
        if mods & (int(Qt.ControlModifier) | int(Qt.AltModifier) | int(Qt.MetaModifier)):
            text = ""
        elif mods & int(Qt.ShiftModifier):
            text = text.upper()
        if code == int(Qt.Key_Tab) and mods & int(Qt.ShiftModifier):
            code = int(Qt.Key_Backtab)
        app = QApplication.instance()
        before = app._modifiers
        app._modifiers = mods
        try:
            GUI.guard(QTest._send_key, widget, press, code, mods, text)
        finally:
            app._modifiers = before

    @staticmethod
    def _send_key(widget, press, code, mods, text):
        if not press:
            GUI._deliver_key(widget, QKeyEvent(QEvent.KeyRelease, code, mods, text, False))
            return
        override = QKeyEvent(QEvent.ShortcutOverride, code, mods, text, False)
        override.ignore()
        GUI.send(widget, override)
        if not override.isAccepted() and GUI.shortcut(code | (mods & _SHORTCUT_MODS)):
            return
        if GUI._deliver_key(widget, QKeyEvent(QEvent.KeyPress, code, mods, text, False)):
            return
        if code in (int(Qt.Key_Tab), int(Qt.Key_Backtab)):
            GUI.focus_next(widget._q_window(), code == int(Qt.Key_Tab))

    @staticmethod
    def keyPress(widget, key, modifier=Qt.NoModifier, delay=-1):
        QTest._key(widget, True, key, modifier)

    @staticmethod
    def keyRelease(widget, key, modifier=Qt.NoModifier, delay=-1):
        QTest._key(widget, False, key, modifier)

    @staticmethod
    def keyClick(widget, key, modifier=Qt.NoModifier, delay=-1):
        QTest._key(widget, True, key, modifier)
        if not widget.__dict__.get("_deleted"):
            QTest._key(widget, False, key, modifier)

    @staticmethod
    def keyClicks(widget, sequence, modifier=Qt.NoModifier, delay=-1):
        for char in sequence:
            QTest.keyClick(widget, char, modifier, delay)


_module = types.ModuleType("PySide6.QtTest")
_module.QTest = QTest
sys.modules["PySide6.QtTest"] = _module
