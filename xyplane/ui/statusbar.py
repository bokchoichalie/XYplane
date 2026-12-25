"""Status bar content: the zoom control of the current editor and the statistics of the selected sheet cells.

`install(window)` puts both on `window.statusBar()`. They follow the editor of the main window itself
(`window.own_editor()`). `install_detached(window, host)` does the same for a detached window, whose editor never
changes.

An editor takes part in zoom when it has:
    editor.zoom_factor()      current zoom, 1.0 is 100%
    editor.set_zoom(f)
    editor.zoom_fit()
    editor.zoom_changed       Signal(float)
    editor.zoom_enabled()     Optional. False hides the zoom control while the editor stays current.
It takes part in selection statistics when it has the signal `stats_changed(dict_or_None)` (None: still
computing; an empty dict: nothing selected, hide the label) and the attribute `last_stats`.
"""

from PySide6.QtCore import QObject, QPoint, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QStatusBar, QWidget
from shiboken6 import isValid

from xyplane.ui import kit, theme
from xyplane.ui.commands import Command, shortcut_text

ZOOM_STEPS = (0.25, 0.33, 0.5, 0.67, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)
_EPS = 0.005
EDGE_PAD = 12


class StatusBar(QStatusBar):
    """A status bar that keeps its widgets while a message shows. The message goes into a pill beside them,
    where a plain QStatusBar hides every normal widget and draws the text itself."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeGripEnabled(False)
        self.pill = kit.StatusPill(parent=self)
        self.pill.hide()
        self._message = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clearMessage)

    def showMessage(self, text, timeout=0):
        self._message = text
        self.pill.setText(text)
        self.pill.setVisible(bool(text))
        self._timer.stop()
        if text and timeout > 0:
            self._timer.start(timeout)
        self.messageChanged.emit(text)

    def clearMessage(self):
        self.showMessage("")

    def currentMessage(self):
        return self._message


_STYLE = f"""
QLabel#SelectionStats {{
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


def hidden_text(n):
    return f"{n} point{'s' if n != 1 else ''} not shown (non-positive on a log axis)" if n else ""


def _zoom_ready(editor):
    if editor is None or not all(callable(getattr(editor, n, None)) for n in ("zoom_factor", "set_zoom", "zoom_fit")):
        return False
    enabled = getattr(editor, "zoom_enabled", None)
    return enabled() if callable(enabled) else True


class StatusBarItems(QObject):
    """The items of one window's status bar. `host` is the window that owns the bar: the main window, or a
    detached window that shows one editor and takes the zoom and statistics of that editor only."""

    def __init__(self, window, host=None):
        host = host if host is not None else window
        super().__init__(host)
        self.host = host
        self._main = host is window
        self.window = window
        self._editor = None

        # The left edge is 12 px. The gap to the message pill is 18 px.
        self.file_label = QLabel()
        self.file_label.setObjectName("ProjectFile")
        self.file_label.setStyleSheet(f"color: {theme.TEXT2}; padding: 0 18px 0 {EDGE_PAD}px;")

        self.stats_label = QLabel()
        self.stats_label.setObjectName("SelectionStats")
        self.stats_label.setStyleSheet(_STYLE)
        self.stats_label.hide()

        self.hidden_label = QLabel()
        self.hidden_label.setObjectName("HiddenPoints")
        self.hidden_label.setStyleSheet(f"color: {theme.TEXT2}; padding: 0 12px 0 0;")
        self.hidden_label.hide()

        self.zoom = kit.ZoomCluster()
        self.fit_button = self.zoom.fit
        self.out_button = self.zoom.minus
        self.in_button = self.zoom.plus
        self.zoom_value = self.zoom.level
        self.fit_button.set_tip("Fit page to window")
        self.out_button.set_tip(f"Zoom out ({shortcut_text('Ctrl+-')})")
        self.in_button.set_tip(f"Zoom in ({shortcut_text('Ctrl++')})")
        for button in (self.fit_button, self.out_button, self.in_button, self.zoom_value):
            button.tip_above = True
        for button, name in ((self.fit_button, "Fit page to window"), (self.out_button, "Zoom out"),
                             (self.in_button, "Zoom in"), (self.zoom_value, "Zoom level")):
            button.setAccessibleName(name)
        self.zoom.fitClicked.connect(self.fit)
        self.zoom.zoomOutClicked.connect(lambda: self.step(False))
        self.zoom.zoomInClicked.connect(lambda: self.step(True))
        self.zoom.levelClicked.connect(self._pick_level)
        # The cluster sits 12 px from the right edge of the bar.
        self.zoom_box = QWidget()
        row = QHBoxLayout(self.zoom_box)
        row.setContentsMargins(0, 0, EDGE_PAD, 0)
        row.setSpacing(0)
        row.addWidget(self.zoom)
        self.zoom_box.hide()

        bar = self.host.statusBar()
        bar.addWidget(self.file_label)
        pill = getattr(bar, "pill", None)
        if pill is not None:
            bar.addWidget(pill)
        bar.addPermanentWidget(self.hidden_label)
        bar.addPermanentWidget(self.stats_label)
        bar.addPermanentWidget(self.zoom_box)

        window.project_changed.connect(self._update_file)
        window.windowTitleChanged.connect(self._update_file)
        self._update_file()
        if self._main:
            # Commands, not QShortcuts: a command action is also added to detached windows. The commands act on
            # the items of the window that holds the current editor.
            for cid, text, keys, run in (
                    ("view.zoom_in", "Zoom in", ("Ctrl+=", "Ctrl++"), lambda: self._active().step(True)),
                    ("view.zoom_out", "Zoom out", ("Ctrl+-",), lambda: self._active().step(False)),
                    ("view.zoom_fit", "Zoom to fit", ("Ctrl+0",), lambda: self._active().fit()),
                    ("view.zoom_100", "Actual size (100%)", ("Ctrl+1",), lambda: self._active().set_zoom(1.0))):
                window.commands.register(Command(cid, text, "Zoom", keys[0], text, run))
                window.commands.action(cid).setShortcuts([QKeySequence(k) for k in keys])
            window.current_editor_changed.connect(self._follow)
        self._follow()

    def _active(self):
        win = getattr(self.window, "active_detached_window", None)
        return getattr(win, "status_items", None) or self

    def _follow(self, *_):
        # A detached editor is current for the whole app, but the bar of the main window keeps its own tab.
        self.attach(self.host.own_editor())

    def dispose(self):
        """Stop following the window and the editor. A detached window calls it before its editor leaves."""
        self._detach()
        self._editor = None
        for signal, slot in ((self.window.project_changed, self._update_file),
                             (self.window.windowTitleChanged, self._update_file)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _update_file(self, *_):
        path = getattr(self.window, "project_path", None)
        self.file_label.setText(path.name if path is not None else "Untitled")

    # Zoom

    def zoom_active(self):
        return _zoom_ready(self._editor)

    def set_zoom(self, factor):
        if self.zoom_active():
            self._editor.set_zoom(factor)

    def fit(self):
        if self.zoom_active():
            self._editor.zoom_fit()
        # Any zoom change after this clears the mark again.
        self.zoom.set_fit(self.zoom_active())

    def _pick_level(self):
        """List the zoom steps above the level button."""
        if not self.zoom_active():
            return
        current = self._editor.zoom_factor()
        menu = QMenu(self.zoom_value)
        for step in ZOOM_STEPS:
            action = menu.addAction(f"{round(step * 100)}%")
            action.setCheckable(True)
            action.setChecked(abs(step - current) < _EPS)
            action.triggered.connect(lambda _=False, s=step: self.set_zoom(s))
        menu.aboutToHide.connect(menu.deleteLater)
        top = self.zoom_value.mapToGlobal(self.zoom_value.rect().topLeft())
        menu.popup(QPoint(top.x(), top.y() - menu.sizeHint().height() - 2))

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
        self.zoom.set_fit(False)
        if ready:
            self.zoom.set_label(f"{round(editor.zoom_factor() * 100)}%")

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

    def _show_hidden(self, n=None):
        if n is None:
            n = getattr(self._editor, "hidden_points", 0)
        text = hidden_text(n)
        self.hidden_label.setText(text)
        self.hidden_label.setVisible(bool(text))

    # Current editor

    def _detach(self):
        editor = self._editor
        if editor is None or not isValid(editor):
            return
        for name, slot in (("zoom_changed", self._show_zoom), ("stats_changed", self._on_stats),
                           ("hidden_points_changed", self._show_hidden)):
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
            for name, slot in (("zoom_changed", self._show_zoom), ("stats_changed", self._on_stats),
                               ("hidden_points_changed", self._show_hidden)):
                signal = getattr(editor, name, None)
                if signal is not None:
                    signal.connect(slot)
        self._show_zoom()
        self._show_hidden()
        if editor is not None and hasattr(editor, "stats_changed"):
            self._show_stats()
        else:
            self.stats_label.hide()


def install(window):
    """Add the zoom control and the selection statistics to the status bar of `window`."""
    window.status_items = StatusBarItems(window)
    return window.status_items


def install_detached(window, host):
    """Add the same items to the status bar of the detached window `host`. They follow its editor."""
    host.status_items = StatusBarItems(window, host)
    return host.status_items
