"""The stand-in toolkit under CPython, against a fake page: for tests and screenshots.

    from harness import Session
    session = Session(1280, 800)
    window = build_something()
    window.show()
    session.shot("out.png")

Importing this module puts `web/py` first on `sys.path`, so `import PySide6` gives the stand-in. Do not import
it in a process that already imported the real PySide6.
"""

import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
WEB = TOOLS.parent
for _path in (str(TOOLS), str(WEB / "py")):
    if _path in sys.path:
        sys.path.remove(_path)
    sys.path.insert(0, _path)

from fakehost import FakeHost, Idle  # noqa: E402,F401

MODS = {"shift": 1, "ctrl": 2, "alt": 4, "meta": 8}


class Session:
    def __init__(self, width=1280, height=800, server=True, app_class=None, argv=None, make_app=True):
        from PySide6 import _paint, _widget
        from PySide6.QtWidgets import QApplication

        self.host = FakeHost(width, height, server=server)
        self.gui = _widget.GUI
        self.gui.restart()
        _paint.set_text_measurer(self.host.measure_text)
        self.gui.host = self.host
        self.gui.viewport(width, height, 1.0)
        self._buttons = 0
        self.window = None
        if make_app:
            QApplication.instance() or (app_class or QApplication)(argv or ["xyplane"])

    @property
    def app(self):
        from PySide6.QtWidgets import QApplication
        return QApplication.instance()

    def start_application(self, data_dir, settings=None):
        """Run the application's own start-up as the browser runs it, up to the first moment it waits for
        input. `data_dir` takes the logs, the recovery backups and what else the application keeps."""
        import os

        from PySide6 import _core
        from xyweb import boot
        root = str(WEB.parent)
        if root not in sys.path:
            sys.path.append(root)
        os.environ["LOCALAPPDATA"] = str(data_dir)
        os.environ["USERPROFILE"] = os.environ["HOME"] = str(data_dir)
        _core.QStandardPaths._home = str(data_dir)
        _core.QCoreApplication._app = None
        boot.start(self.host, settings, self.host.width, self.host.height, 1.0, browser_paths=True)
        self.host.idle_on_wait = True
        from xyplane import app
        sys.argv = ["xyplane"]
        try:
            app.main()
        except Idle:
            pass
        self.window = self.gui.main_window
        return self.window

    # Time and events

    def pump(self, limit=2000):
        """Handle the queued events and all that is due at the current time, then send the batch."""
        gui = self.gui
        for _ in range(limit):
            gui.settle()
            gui.flush()
            event = self.host.wait_event(0)
            if event is None:
                return
            gui.process(event)
        raise RuntimeError("the event queue does not drain")

    def advance(self, ms, step=16):
        """Let `ms` of time pass, firing timers on the way."""
        left = ms
        while left > 0:
            delta = min(step, left)
            self.host._now += delta
            left -= delta
            self.pump()

    def send(self, event):
        self.host.push(event)
        self.pump()

    def mouse(self, kind, x, y, button=1, mods=0):
        if kind == "down":
            self._buttons |= button
        elif kind == "up":
            self._buttons &= ~button
        self.send({"e": "mouse", "type": kind, "x": x, "y": y, "b": 0 if kind == "move" else button,
                   "bs": self._buttons, "m": mods})

    def move(self, x, y, mods=0):
        self.mouse("move", x, y, 0, mods)

    def click(self, x, y, button=1, mods=0):
        self.move(x, y, mods)
        self.mouse("down", x, y, button, mods)
        self.mouse("up", x, y, button, mods)

    def double_click(self, x, y):
        self.click(x, y)
        self.click(x, y)

    def drag(self, x1, y1, x2, y2, steps=6, button=1):
        self.move(x1, y1)
        self.mouse("down", x1, y1, button)
        for i in range(1, steps + 1):
            self.move(round(x1 + (x2 - x1) * i / steps), round(y1 + (y2 - y1) * i / steps))
        self.mouse("up", x2, y2, button)

    def wheel(self, x, y, dy, dx=0, mods=0):
        self.send({"e": "wheel", "x": x, "y": y, "dx": dx, "dy": dy, "m": mods})

    def key(self, key, text=None, mods=0, code=""):
        if text is None:
            text = key if len(key) == 1 and not mods & ~1 else ""
        self.send({"e": "key", "type": "down", "key": key, "code": code, "text": text, "m": mods, "rep": False,
                   "id": 0})
        self.send({"e": "key", "type": "up", "key": key, "code": code, "text": "", "m": mods, "rep": False, "id": 0})

    def type(self, text):
        for char in text:
            self.key(char)

    # Looking

    def shot(self, path, scale=1):
        self.pump()
        return self.host.screenshot(str(path), scale)

    def center(self, widget):
        """Page coordinates of the middle of a widget."""
        point = widget.mapToGlobal(widget.rect().center())
        return point.x(), point.y()

    def click_widget(self, widget, button=1):
        self.click(*self.center(widget), button=button)

    def apply_theme(self):
        """The application's own font, palette and style sheet."""
        root = str(WEB.parent)
        if root not in sys.path:
            sys.path.append(root)
        from xyplane.ui import theme
        theme.apply(self.app)

    def close(self):
        from PySide6 import _paint
        self.gui.restart()
        _paint.set_text_measurer(None)
        self.host.close()
        self.gui.host = None
