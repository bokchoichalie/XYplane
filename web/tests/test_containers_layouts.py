"""Splitter, stacked widget, tool bar, status bar and main window."""

import conftest  # noqa: F401
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import QMainWindow, QSplitter, QStackedWidget, QStatusBar, QToolBar, QWidget


class Box(QWidget):
    def __init__(self, hint=(100, 50), least=None):
        super().__init__()
        self._hint = hint
        self._least = least

    def sizeHint(self):
        return QSize(*self._hint)

    def minimumSizeHint(self):
        return QSize(*self._least) if self._least else QSize(-1, -1)


def rect(widget):
    g = widget.geometry()
    return g.x(), g.y(), g.width(), g.height()


def at(widget, x, y):
    point = widget.mapToGlobal(QPoint(x, y))
    return point.x(), point.y()


def make_split(session, orient=Qt.Horizontal, count=3, size=(600, 300), stretch=None):
    host = QWidget()
    host.resize(size[0] + 20, size[1] + 20)
    split = QSplitter(orient, host)
    split.setGeometry(10, 10, *size)
    for i in range(count):
        split.addWidget(Box((100 * (i == 1) + 100, 50), (10, 10)))
    for i, value in enumerate(stretch or ()):
        split.setStretchFactor(i, value)
    host.show()
    session.pump()
    return host, split


# Splitter

def test_splitter_defaults_and_layout(session):
    host, split = make_split(session)
    assert split.handleWidth() == 4
    assert split.childrenCollapsible() and split.opaqueResize()
    assert split.sizes() == [148, 296, 148]
    assert [rect(split.widget(i)) for i in range(3)] == [(0, 0, 148, 300), (152, 0, 296, 300), (452, 0, 148, 300)]
    assert rect(split.handle(1)) == (148, 0, 4, 300)
    assert split.handle(0).isHidden()
    assert split.count() == 3 and split.indexOf(split.widget(2)) == 2


def test_splitter_resize_keeps_proportions_and_stretch(session):
    host, split = make_split(session, stretch=(0, 1, 0))
    assert split.sizes() == [100, 392, 100]
    split.resize(800, 300)
    session.pump()
    assert split.sizes() == [100, 592, 100]
    split.resize(300, 300)
    session.pump()
    assert split.sizes() == [100, 92, 100]


def test_splitter_set_sizes_clamps_to_minimum(session):
    host, split = make_split(session, stretch=(0, 1, 0))
    split.setSizes([232, 1, 280])
    session.pump()
    assert split.sizes()[0] == 232 and split.sizes()[2] == 280
    assert split.sizes()[1] >= 10


def test_splitter_drag_handle(session):
    host, split = make_split(session)
    moved = []
    split.splitterMoved.connect(lambda pos, index: moved.append((pos, index)))
    x, y = at(split.handle(1), 2, 100)
    session.drag(x, y, x + 50, y)
    assert moved and moved[-1] == (198, 1)
    assert split.sizes() == [198, 246, 148]


def test_splitter_move_stops_at_minimum_sizes(session):
    host, split = make_split(session, orient=Qt.Vertical, count=2, size=(300, 400))
    split.moveSplitter(5, 1)
    split.setChildrenCollapsible(False)
    assert split.sizes() == [10, 386]
    split.moveSplitter(900, 1)
    assert split.sizes() == [386, 10]
    split.moveSplitter(2, 1)
    assert split.sizes() == [10, 386]


def test_splitter_hidden_child_drops_handle(session):
    host, split = make_split(session)
    split.widget(0).hide()
    session.pump()
    assert split.handle(1).isHidden() is False or split.handle(2).isVisible()
    assert split.sizes()[0] == 0


# Stacked widget

def test_stacked_widget_switching(session):
    host = QWidget()
    host.resize(200, 100)
    stack = QStackedWidget(host)
    stack.setGeometry(0, 0, 200, 100)
    pages = [Box() for _ in range(3)]
    seen = []
    stack.currentChanged.connect(seen.append)
    for page in pages:
        stack.addWidget(page)
    host.show()
    session.pump()
    assert stack.currentIndex() == 0 and pages[0].isVisible() and not pages[1].isVisible()
    stack.setCurrentWidget(pages[2])
    session.pump()
    assert seen == [0, 2] and pages[2].isVisible() and not pages[0].isVisible()
    assert rect(pages[2]) == (0, 0, 200, 100)
    stack.removeWidget(pages[2])
    assert stack.count() == 2 and stack.currentIndex() == 1


# Tool bar

def test_toolbar_items_and_hints(session):
    host = QWidget()
    host.resize(400, 80)
    bar = QToolBar("Tools", host)
    bar.setGeometry(0, 0, 400, 44)
    a, b = Box((60, 20)), Box((50, 20))
    action_a = bar.addWidget(a)
    bar.addSeparator()
    bar.addWidget(b)
    host.show()
    session.pump()
    assert bar.windowTitle() == "Tools"
    assert len(bar.actions()) == 3
    assert bar.widgetForAction(action_a) is a
    assert a.x() < b.x() and a.isVisible() and b.isVisible()
    action_a.setVisible(False)
    session.pump()
    assert not a.isVisible()


# Status bar

def test_statusbar_message_times_out(session):
    host = QWidget()
    host.resize(400, 80)
    bar = QStatusBar(host)
    bar.setGeometry(0, 50, 400, 25)
    bar.setSizeGripEnabled(False)
    seen = []
    bar.messageChanged.connect(seen.append)
    host.show()
    session.pump()
    bar.showMessage("Ready", 1000)
    assert bar.currentMessage() == "Ready"
    session.advance(1100)
    assert bar.currentMessage() == "" and seen == ["Ready", ""]


def test_statusbar_widgets_are_hidden_while_message_shows(session):
    host = QWidget()
    host.resize(400, 80)
    bar = QStatusBar(host)
    bar.setGeometry(0, 50, 400, 25)
    bar.setSizeGripEnabled(False)
    normal, permanent = Box((40, 18)), Box((40, 18))
    bar.addWidget(normal)
    bar.addPermanentWidget(permanent)
    host.show()
    session.pump()
    assert normal.isVisible() and permanent.isVisible()
    bar.showMessage("Busy")
    session.pump()
    assert not normal.isVisible() and permanent.isVisible()
    bar.clearMessage()
    session.pump()
    assert normal.isVisible()


# Main window

def test_main_window_layout(session):
    window = QMainWindow()
    central = Box((300, 200), (50, 50))
    window.setCentralWidget(central)
    bar = QToolBar("Tools")
    bar.setFixedHeight(44)
    window.addToolBar(Qt.TopToolBarArea, bar)
    status = QStatusBar()
    status.setFixedHeight(26)
    status.setSizeGripEnabled(False)
    window.setStatusBar(status)
    window.resize(400, 400)
    window.show()
    session.pump()
    w, h = window.width(), window.height()
    assert rect(bar) == (0, 0, w, 44)
    assert rect(status) == (0, h - 26, w, 26)
    assert rect(central) == (0, 44, w, h - 70)
    assert window.centralWidget() is central and window.statusBar() is status
    assert window.toolBarArea(bar) == Qt.TopToolBarArea


def test_a_layout_subclass_sets_up_its_items_after_the_base_constructor(session):
    from PySide6.QtWidgets import QLayout, QWidgetItem

    class Flow(QLayout):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.rows = []

        def addItem(self, item):
            self.rows.append(item)

        def count(self):
            return len(self.rows)

        def itemAt(self, index):
            return self.rows[index] if 0 <= index < len(self.rows) else None

        def takeAt(self, index):
            return self.rows.pop(index) if 0 <= index < len(self.rows) else None

        def sizeHint(self):
            return QSize(40, 20)

        def invalidate(self):
            self.rows = list(self.rows)
            super().invalidate()

    host = QWidget()
    flow = Flow(host)
    assert host.layout() is flow
    child = QWidget()
    flow.addWidget(child)
    assert flow.count() == 1
    assert child.parentWidget() is host


def test_tool_bar_keeps_the_width_of_what_it_hid_for_want_of_room(session):
    window = QMainWindow()
    bar = QToolBar()
    window.addToolBar(bar)
    actions = [bar.addAction(f"Action number {i}") for i in range(40)]
    window.show()
    session.pump()
    full = bar.sizeHint().width()
    hidden = [a for a in actions if not bar.widgetForAction(a).isVisible()]
    assert hidden and len(hidden) < len(actions)
    assert bar.sizeHint().width() == full > bar.width()
    # An action shown again while there is no room stays hidden, and the layout comes to rest.
    hidden[-1].setVisible(False)
    session.pump()
    hidden[-1].setVisible(True)
    session.pump()
    assert not bar.widgetForAction(hidden[-1]).isVisible()
    assert bar.sizeHint().width() == full
    # One that has room comes back.
    actions[0].setVisible(False)
    session.pump()
    assert not bar.widgetForAction(actions[0]).isVisible()
    actions[0].setVisible(True)
    session.pump()
    assert bar.widgetForAction(actions[0]).isVisible()


def test_a_widget_given_to_a_tool_bar_follows_the_enabled_state_of_its_item_at_every_change(session):
    from PySide6.QtWidgets import QToolButton
    window = QMainWindow()
    bar = QToolBar()
    window.addToolBar(bar)
    button = QToolButton()
    item = bar.addWidget(button)
    button.setEnabled(False)
    assert not button.isEnabled()
    item.setVisible(False)
    assert not button.isEnabled()
    item.setVisible(True)
    assert button.isEnabled()
    button.setEnabled(False)
    item.setText("x")
    assert button.isEnabled()
    item.setEnabled(False)
    assert not button.isEnabled()
    button.setEnabled(True)
    item.setText("y")
    assert not button.isEnabled()


def test_a_thin_splitter_handle_draws_only_its_middle(session):
    def lines(handle):
        return [op for op in handle._render() if op[0] in ("FR", "R", "L", "P", "FP")]

    splitter = QSplitter(Qt.Vertical)
    splitter.setStyleSheet("QSplitter::handle:vertical { background: transparent; border: 0;"
                           " border-bottom: 1px solid #ff0000; }")
    splitter.setHandleWidth(1)
    splitter.addWidget(Box())
    splitter.addWidget(Box())
    splitter.resize(200, 300)
    splitter.show()
    session.pump()
    handle = splitter.handle(1)
    assert handle.height() == 6
    margins = handle.contentsMargins()
    assert (margins.top(), margins.bottom()) == (2, 2)
    thin = lines(handle)
    # The same handle with a width of 5 has the same height, and then it draws over all of it.
    splitter.setHandleWidth(5)
    session.pump()
    assert handle.height() == 6
    margins = handle.contentsMargins()
    assert (margins.top(), margins.bottom()) == (0, 0)
    assert lines(handle) != thin
