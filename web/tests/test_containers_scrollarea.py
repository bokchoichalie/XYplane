"""Scroll areas: child layout, ranges, wheel and bar scrolling, viewport event routing, ensureVisible."""

import conftest  # noqa: F401
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import QAbstractScrollArea, QScrollArea, QWidget


class Big(QWidget):
    def __init__(self, size):
        super().__init__()
        self._size = size
        self.resize(*size)

    def sizeHint(self):
        return QSize(*self._size)


def make(session, content=(1000, 1000), size=(200, 150), resizable=False):
    host = QWidget()
    host.resize(300, 250)
    area = QScrollArea(host)
    area.setGeometry(10, 10, *size)
    area.setWidgetResizable(resizable)
    area.setWidget(Big(content))
    host.show()
    session.pump()
    return host, area


def rect(widget):
    g = widget.geometry()
    return g.x(), g.y(), g.width(), g.height()


def at(widget, x, y):
    point = widget.mapToGlobal(QPoint(x, y))
    return point.x(), point.y()


def test_children_and_geometry(session):
    host, area = make(session)
    names = [c.objectName() for c in area.children() if isinstance(c, QWidget)]
    assert names == ["qt_scrollarea_hcontainer", "qt_scrollarea_vcontainer", "qt_scrollarea_viewport"]
    assert rect(area.viewport()) == (1, 1, 184, 134)
    assert rect(area.horizontalScrollBar().parent()) == (1, 135, 184, 14)
    assert rect(area.verticalScrollBar().parent()) == (185, 1, 14, 134)
    assert area.viewport().focusProxy() is area
    assert area.viewport().autoFillBackground()


def test_ranges_and_steps(session):
    host, area = make(session)
    hbar, vbar = area.horizontalScrollBar(), area.verticalScrollBar()
    assert (hbar.minimum(), hbar.maximum(), hbar.pageStep()) == (0, 816, 184)
    assert (vbar.minimum(), vbar.maximum(), vbar.pageStep()) == (0, 866, 134)
    assert hbar.singleStep() == vbar.singleStep() == 20


def test_no_bars_when_content_fits(session):
    host, area = make(session, content=(100, 100))
    assert not area.horizontalScrollBar().isVisible()
    assert not area.verticalScrollBar().isVisible()
    assert rect(area.viewport()) == (1, 1, 198, 148)
    assert area.sizeHint() == QSize(102, 102)


def test_one_bar_needed_shrinks_the_other_axis(session):
    host, area = make(session, content=(150, 1000))
    assert not area.horizontalScrollBar().isVisible()
    assert area.verticalScrollBar().isVisible()
    assert rect(area.viewport()) == (1, 1, 184, 148)


def test_hints(session):
    area = QScrollArea()
    assert area.minimumSizeHint() == QSize(70, 70)
    assert area.sizeHint().width() == 36 * area.fontMetrics().height() or area.sizeHint().width() <= 576


def test_scroll_moves_widget(session):
    host, area = make(session)
    area.verticalScrollBar().setValue(100)
    assert area.widget().pos() == QPoint(0, -100)
    area.horizontalScrollBar().setValue(30)
    assert area.widget().pos() == QPoint(-30, -100)


def test_wheel_scrolls_vertical_bar(session):
    host, area = make(session)
    session.wheel(*at(area.viewport(), 50, 50), 100)
    assert area.verticalScrollBar().value() == 60
    assert area.widget().y() == -60


def test_wheel_horizontal(session):
    host, area = make(session)
    session.wheel(*at(area.viewport(), 50, 50), 0, dx=100)
    assert area.horizontalScrollBar().value() == 60


def test_bar_drag_scrolls_content(session):
    host, area = make(session)
    bar = area.verticalScrollBar()
    slider = bar.subControlRect(64)
    x, y = at(bar, 7, slider.center().y())
    session.drag(x, y, x, y + 20)
    assert bar.value() > 0
    assert area.widget().y() == -bar.value()


def test_resizable_follows_viewport(session):
    host, area = make(session, content=(100, 100), resizable=True)
    assert (area.widget().width(), area.widget().height()) == (198, 148)
    area.resize(300, 200)
    session.pump()
    assert (area.widget().width(), area.widget().height()) == (298, 198)


def test_policy_always_on_and_off(session):
    host, area = make(session, content=(100, 100))
    area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
    session.pump()
    assert area.verticalScrollBar().isVisible()
    assert area.viewport().width() == 184
    area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    session.pump()
    assert not area.verticalScrollBar().isVisible()


def test_viewport_margins(session):
    host, area = make(session, content=(100, 100))
    area.setViewportMargins(0, 6, 0, 6)
    assert rect(area.viewport()) == (1, 7, 198, 136)
    assert area.viewportMargins().top() == 6


def test_viewport_events_reach_area_with_viewport_coordinates(session):
    seen = []

    class Area(QAbstractScrollArea):
        def mousePressEvent(self, event):
            seen.append(("press", event.position().toPoint().toTuple() if hasattr(QPoint, "toTuple") else
                         (event.position().toPoint().x(), event.position().toPoint().y())))

        def paintEvent(self, event):
            seen.append("paint")

        def resizeEvent(self, event):
            seen.append(("resize", event.size().width(), event.size().height()))

    host = QWidget()
    host.resize(300, 250)
    area = Area(host)
    area.setGeometry(10, 10, 200, 150)
    host.show()
    session.pump()
    assert "paint" in seen
    assert ("resize", 198, 148) in seen
    session.click(*at(area.viewport(), 20, 30))
    assert ("press", (20, 30)) in seen


def test_ignored_mouse_event_goes_to_parent(session):
    got = []

    class Host(QWidget):
        def mousePressEvent(self, event):
            got.append(event.position().toPoint().x())

    host = Host()
    host.resize(300, 250)
    area = QAbstractScrollArea(host)
    area.setGeometry(10, 10, 200, 150)
    host.show()
    session.pump()
    session.click(*at(area.viewport(), 20, 30))
    assert got == [10 + 1 + 20]


def test_custom_context_menu_uses_viewport_position(session):
    host = QWidget()
    host.resize(300, 250)
    area = QAbstractScrollArea(host)
    area.setGeometry(10, 10, 200, 150)
    area.setContextMenuPolicy(Qt.CustomContextMenu)
    seen = []
    area.customContextMenuRequested.connect(lambda p: seen.append((p.x(), p.y())))
    host.show()
    session.pump()
    session.send({"e": "context", "x": at(area.viewport(), 20, 30)[0], "y": at(area.viewport(), 20, 30)[1], "m": 0})
    assert seen == [(20, 30)]


def test_ensure_visible(session):
    host, area = make(session)
    area.ensureVisible(500, 600, 10, 10)
    assert area.verticalScrollBar().value() == 600 - 134 + 10
    assert area.horizontalScrollBar().value() == 500 - 184 + 10


def test_take_widget(session):
    host, area = make(session)
    widget = area.takeWidget()
    assert area.widget() is None and widget.parentWidget() is None
