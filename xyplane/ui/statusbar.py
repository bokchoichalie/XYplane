"""Status bar content: the zoom control of the current editor and the statistics of the selected sheet cells.

`install(window)` puts both on `window.statusBar()`. They follow `window.current_editor_changed`.

An editor takes part in zoom when it has:
    editor.zoom_factor()      current zoom, 1.0 is 100%
    editor.set_zoom(f)
    editor.zoom_fit()
    editor.zoom_changed       Signal(float)
    editor.zoom_enabled()     Optional. False hides the zoom control while the editor stays current.
It takes part in selection statistics when it has the signal `stats_changed(dict_or_None)` (None: still
computing; an empty dict: nothing selected, hide the label) and the attribute `last_stats`.
"""

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget
from shiboken6 import isValid

from xyplane.ui import theme
from xyplane.ui.commands import Command

ZOOM_STEPS = (0.25, 0.33, 0.5, 0.67, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)
MINUS = "−"
_EPS = 0.005

_STYLE = f"""
QToolButton#ZoomButton {{
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 0 6px;
    color: {theme.TEXT2};
}}
QToolButton#ZoomButton:hover {{
    background: {theme.ACCENT_BG};
    border-color: {theme.LINE};
}}
QLabel#ZoomValue, QLabel#SelectionStats {{
    color: {theme.TEXT2};
}}
"""


def next_zoom(current, up):
    """The next step above (up) or below `current`. Past the ends the value stays, so a zoom never goes the wrong way."""
    if up:
        return next((s for s in ZOOM_STEPS if s > current + _EPS), max(current, ZOOM_STEPS[-1]))
    return next((s for s in reversed(ZOOM_STEPS) if s < current - _EPS), min(current, ZOOM_STEPS[0]))


def stats_text(stats):
    if stats is None:
        return "Count: ..."
    if not stats["n"]:
        return "Count: 0"
    sd = "" if stats["sd"] != stats["sd"] else f"   SD: {stats['sd']:.6g}"
    return f"Count: {stats['n']}   Mean: {stats['mean']:.6g}{sd}"


def _zoom_ready(editor):
    if editor is None or not all(callable(getattr(editor, n, None)) for n in ("zoom_factor", "set_zoom", "zoom_fit")):
        return False
    enabled = getattr(editor, "zoom_enabled", None)
    return enabled() if callable(enabled) else True


class StatusBarItems(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._editor = None

        self.file_label = QLabel()
        self.file_label.setObjectName("ProjectFile")
        self.file_label.setStyleSheet(f"color: {theme.TEXT2}; padding: 0 8px;")

        self.stats_label = QLabel()
        self.stats_label.setObjectName("SelectionStats")
        self.stats_label.hide()

        self.zoom_box = QWidget()
        self.zoom_box.setStyleSheet(_STYLE)
        row = QHBoxLayout(self.zoom_box)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(2)
        self.fit_button = self._button("Fit", "Fit to window", self.fit)
        self.out_button = self._button(MINUS, "Zoom out", lambda: self.step(False))
        self.in_button = self._button("+", "Zoom in", lambda: self.step(True))
        self.zoom_value = QLabel("100%")
        self.zoom_value.setObjectName("ZoomValue")
        self.zoom_value.setAlignment(Qt.AlignCenter)
        self.zoom_value.setMinimumWidth(44)
        for w in (self.fit_button, self.out_button, self.zoom_value, self.in_button):
            row.addWidget(w)
        self.zoom_box.hide()

        bar = window.statusBar()
        bar.addWidget(self.file_label)
        bar.addPermanentWidget(self.stats_label)
        bar.addPermanentWidget(self.zoom_box)

        # Commands, not QShortcuts: a command action is also added to detached windows.
        for cid, text, keys, run in (
                ("view.zoom_in", "Zoom in", ("Ctrl+=", "Ctrl++"), lambda: self.step(True)),
                ("view.zoom_out", "Zoom out", ("Ctrl+-",), lambda: self.step(False)),
                ("view.zoom_fit", "Zoom to fit", ("Ctrl+0",), self.fit),
                ("view.zoom_100", "Actual size (100%)", ("Ctrl+1",), lambda: self.set_zoom(1.0))):
            window.commands.register(Command(cid, text, "Zoom", keys[0], text, run))
            window.commands.action(cid).setShortcuts([QKeySequence(k) for k in keys])

        window.project_changed.connect(self._update_file)
        window.windowTitleChanged.connect(self._update_file)
        self._update_file()
        window.current_editor_changed.connect(self.attach)
        self.attach(window.current_editor())

    def _update_file(self, *_):
        path = getattr(self.window, "project_path", None)
        self.file_label.setText(path.name if path is not None else "Untitled")

    def _button(self, text, tip, on_click):
        b = QToolButton()
        b.setObjectName("ZoomButton")
        b.setText(text)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setAutoRaise(True)
        b.clicked.connect(lambda _=False: on_click())
        return b

    # Zoom

    def zoom_active(self):
        return _zoom_ready(self._editor)

    def set_zoom(self, factor):
        if self.zoom_active():
            self._editor.set_zoom(factor)

    def fit(self):
        if self.zoom_active():
            self._editor.zoom_fit()

    def step(self, up):
        if not self.zoom_active():
            return
        editor = self._editor
        own = getattr(editor, "zoom_in" if up else "zoom_out", None)
        if callable(own):
            own()
        else:
            editor.set_zoom(next_zoom(editor.zoom_factor(), up))

    def _show_zoom(self, *_):
        editor = self._editor
        ready = _zoom_ready(editor)
        self.zoom_box.setVisible(ready)
        if ready:
            self.zoom_value.setText(f"{round(editor.zoom_factor() * 100)}%")

    # Selection statistics

    def _show_stats(self, stats=None, pending=False):
        if pending:
            stats = None
        elif stats is None:
            stats = getattr(self._editor, "last_stats", None)
            if stats is None:
                self.stats_label.hide()
                return
        self.stats_label.setText(stats_text(stats))
        self.stats_label.show()

    def _on_stats(self, stats):
        if isinstance(stats, dict) and not stats:
            self.stats_label.hide()
            return
        self._show_stats(stats, pending=stats is None)

    # Current editor

    def _detach(self):
        editor = self._editor
        if editor is None or not isValid(editor):
            return
        for name, slot in (("zoom_changed", self._show_zoom), ("stats_changed", self._on_stats)):
            signal = getattr(editor, name, None)
            if signal is not None:
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass

    def attach(self, editor):
        self._detach()
        self._editor = editor
        if editor is not None:
            for name, slot in (("zoom_changed", self._show_zoom), ("stats_changed", self._on_stats)):
                signal = getattr(editor, name, None)
                if signal is not None:
                    signal.connect(slot)
        self._show_zoom()
        if editor is not None and hasattr(editor, "stats_changed"):
            self._show_stats()
        else:
            self.stats_label.hide()


def install(window):
    """Add the zoom control and the selection statistics to the status bar of `window`."""
    window.status_items = StatusBarItems(window)
    return window.status_items
