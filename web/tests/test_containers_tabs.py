"""Tab bar and tab widget: model, selection, closing, moving, page switching, sizes."""

import conftest  # noqa: F401
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QTabBar, QTabWidget, QWidget


class Page(QWidget):
    def __init__(self, hint=(120, 90)):
        super().__init__()
        self._hint = hint

    def sizeHint(self):
        return QSize(*self._hint)


def at(widget, x, y):
    point = widget.mapToGlobal(QPoint(x, y))
    return point.x(), point.y()


def make_bar(session, names=("General", "Data", "Appearance of plots"), closable=False, width=400):
    host = QWidget()
    host.resize(width + 20, 60)
    bar = QTabBar(host)
    bar.setGeometry(0, 0, width, 40)
    for name in names:
        bar.addTab(name)
    bar.setTabsClosable(closable)
    host.show()
    session.pump()
    return host, bar


def test_bar_defaults(session):
    bar = QTabBar()
    assert bar.count() == 0 and bar.currentIndex() == -1
    assert bar.drawBase() and bar.expanding() and not bar.isMovable() and not bar.tabsClosable()
    assert bar.usesScrollButtons() and bar.iconSize() == QSize(16, 16)
    assert bar.sizeHint() == QSize(0, 0)


def test_first_tab_becomes_current_and_signals(session):
    bar = QTabBar()
    seen = []
    bar.currentChanged.connect(seen.append)
    bar.addTab("A")
    bar.addTab("B")
    bar.setCurrentIndex(1)
    bar.setCurrentIndex(1)
    assert seen == [0, 1]
    bar.insertTab(0, "Z")
    assert bar.currentIndex() == 2 and bar.tabText(2) == "B"


def test_remove_tab_selects_right_neighbour(session):
    bar = QTabBar()
    for name in "ABCD":
        bar.addTab(name)
    bar.setCurrentIndex(1)
    seen = []
    bar.currentChanged.connect(seen.append)
    bar.removeTab(1)
    assert bar.currentIndex() == 1 and bar.tabText(1) == "C" and seen == [1]
    bar.removeTab(0)
    assert bar.currentIndex() == 0 and bar.tabText(0) == "C"
    bar.setCurrentIndex(1)
    bar.removeTab(1)
    assert bar.currentIndex() == 0


def test_tab_rects_fill_the_width_and_hit_testing(session):
    host, bar = make_bar(session)
    rects = [bar.tabRect(i) for i in range(3)]
    assert rects[0].x() == 0 and rects[2].right() + 1 == 400
    assert all(rects[i].right() + 1 == rects[i + 1].x() for i in range(2))
    assert [bar.tabAt(r.center()) for r in rects] == [0, 1, 2]
    assert bar.tabAt(QPoint(-5, 5)) == -1


def test_click_selects_and_reports(session):
    host, bar = make_bar(session)
    clicked = []
    bar.tabBarClicked.connect(clicked.append)
    session.click(*at(bar, bar.tabRect(1).center().x(), 10))
    assert bar.currentIndex() == 1 and clicked == [1]


def test_double_click_signal(session):
    host, bar = make_bar(session)
    seen = []
    bar.tabBarDoubleClicked.connect(seen.append)
    x, y = at(bar, bar.tabRect(2).center().x(), 10)
    session.click(x, y)
    session.double_click(x, y)
    assert seen == [2]


def test_close_button_requests_close(session):
    host, bar = make_bar(session, closable=True)
    seen = []
    bar.tabCloseRequested.connect(seen.append)
    rect = bar.tabRect(1)
    session.click(*at(bar, rect.right() - 11, rect.center().y()))
    assert seen == [1] and bar.count() == 3


def test_movable_drag_moves_tab(session):
    host, bar = make_bar(session)
    bar.setMovable(True)
    moved = []
    bar.tabMoved.connect(lambda a, b: moved.append((a, b)))
    start = bar.tabRect(0).center()
    end = bar.tabRect(2).center()
    session.drag(*at(bar, start.x(), 10), *at(bar, end.x(), 10))
    assert moved and moved[-1][1] == 2
    assert bar.tabText(2) == "General" and bar.currentIndex() == 2


def test_wheel_changes_current_tab(session):
    host, bar = make_bar(session)
    session.wheel(*at(bar, 50, 10), 120)
    assert bar.currentIndex() == 1
    session.wheel(*at(bar, 50, 10), -120)
    assert bar.currentIndex() == 0


def test_tab_widget_pages_follow_current_tab(session):
    tabs = QTabWidget()
    tabs.resize(400, 300)
    pages = [Page() for _ in range(3)]
    seen = []
    tabs.currentChanged.connect(seen.append)
    for page, name in zip(pages, ("One", "Two", "Three")):
        tabs.addTab(page, name)
    tabs.show()
    session.pump()
    assert [c.objectName() for c in tabs.children() if isinstance(c, QWidget)] == [
        "qt_tabwidget_stackedwidget", "qt_tabwidget_tabbar"]
    assert tabs.currentWidget() is pages[0] and pages[0].isVisible() and not pages[1].isVisible()
    session.click(*at(tabs.tabBar(), tabs.tabBar().tabRect(1).center().x(), 10))
    session.pump()
    assert tabs.currentWidget() is pages[1] and pages[1].isVisible() and not pages[0].isVisible()
    assert seen == [0, 1]
    tabs.setCurrentWidget(pages[2])
    assert tabs.currentIndex() == 2 and tabs.indexOf(pages[2]) == 2
    tabs.removeTab(2)
    session.pump()
    assert tabs.count() == 2 and tabs.currentIndex() == 1 and pages[1].isVisible()


def test_tab_widget_pane_geometry(session):
    tabs = QTabWidget()
    tabs.resize(480, 300)
    tabs.addTab(Page(), "General")
    tabs.show()
    session.pump()
    bar_height = tabs.tabBar().height()
    stack = tabs.findChild(QWidget, "qt_tabwidget_stackedwidget")
    assert stack.y() >= bar_height and stack.width() > 400
    assert tabs.tabBar().x() == 0 and tabs.tabBar().width() == tabs.tabBar().sizeHint().width()


def test_tab_widget_close_request_does_not_remove(session):
    tabs = QTabWidget()
    tabs.resize(400, 300)
    tabs.setTabsClosable(True)
    tabs.addTab(Page(), "One")
    tabs.addTab(Page(), "Two")
    tabs.show()
    session.pump()
    seen = []
    tabs.tabCloseRequested.connect(seen.append)
    rect = tabs.tabBar().tabRect(0)
    session.click(*at(tabs.tabBar(), rect.right() - 11, rect.center().y()))
    assert seen == [0] and tabs.count() == 2


def test_tab_widget_moving_a_tab_reorders_pages(session):
    tabs = QTabWidget()
    tabs.resize(400, 300)
    pages = [Page(), Page(), Page()]
    for page, name in zip(pages, "ABC"):
        tabs.addTab(page, name)
    tabs.show()
    session.pump()
    tabs.tabBar().moveTab(0, 2)
    assert [tabs.widget(i) for i in range(3)] == [pages[1], pages[2], pages[0]]
    assert tabs.currentWidget() is pages[0]


def test_many_tabs_scroll_instead_of_stretching(session):
    host, bar = make_bar(session, names=["Long tab title %d" % i for i in range(8)], width=300)
    assert bar.tabRect(0).x() == 0 and bar.tabRect(7).x() > 300
    bar.setCurrentIndex(7)
    session.pump()
    assert bar.tabRect(7).right() < 300


def test_a_styled_tab_is_as_wide_as_its_laid_out_text_and_its_box(session):
    host = QWidget()
    host.resize(320, 60)
    bar = QTabBar(host)
    font = QFont("Segoe UI")
    font.setPixelSize(12)
    bar.setFont(font)
    bar.setStyleSheet("QTabBar::tab { height: 20px; padding: 0 10px; margin-right: 2px; font-weight: 600;"
                      " border: 1px solid #ff0000; }")
    bar.setExpanding(False)
    bar.setGeometry(0, 0, 300, 30)
    bar.addTab("Export")
    bar.addTab("Numbers")
    host.show()
    session.pump()
    bold = QFont(font)
    bold.setWeight(QFont.Weight(600))
    text = QFontMetrics(bold).size(int(Qt.TextShowMnemonic), "Export").width()
    assert bar.tabSizeHint(0).width() == text + 10 + 10 + 1 + 1 + 2
    # The frame of a tab ends before its margin, and the margin is taken off once.
    rect = bar.tabRect(0)
    strips = [op for op in bar._render() if op[0] == "FR" and op[-1] == "#ff0000"]
    right_side = [op for op in strips if op[3] == 1 and op[1] > rect.x() and op[1] < rect.x() + rect.width()]
    assert [op[1] for op in right_side] == [rect.x() + rect.width() - 2 - 1]
