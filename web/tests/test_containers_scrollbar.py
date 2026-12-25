"""Scroll bars: range, value, signals, geometry of the sub-controls, mouse and wheel."""

import conftest  # noqa: F401
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QScrollBar, QWidget


def make(session, orientation=Qt.Vertical, size=(14, 134), rng=(0, 866), page=134, single=20):
    host = QWidget()
    host.resize(300, 300)
    bar = QScrollBar(orientation, host)
    bar.setGeometry(10, 10, *size)
    bar.setRange(*rng)
    bar.setPageStep(page)
    bar.setSingleStep(single)
    host.show()
    session.pump()
    return host, bar


def at(widget, x, y):
    point = widget.mapToGlobal(QPoint(x, y))
    return point.x(), point.y()


def test_defaults(session):
    bar = QScrollBar()
    assert (bar.minimum(), bar.maximum(), bar.value()) == (0, 99, 0)
    assert (bar.singleStep(), bar.pageStep()) == (1, 10)
    assert bar.orientation() == Qt.Vertical
    assert bar.hasTracking() and bar.invertedControls() and not bar.invertedAppearance()


def test_range_value_signals(session):
    bar = QScrollBar(Qt.Horizontal)
    seen = []
    bar.valueChanged.connect(lambda v: seen.append(("value", v)))
    bar.rangeChanged.connect(lambda a, b: seen.append(("range", a, b)))
    bar.setRange(0, 50)
    bar.setValue(20)
    bar.setValue(20)
    bar.setValue(80)
    assert seen == [("range", 0, 50), ("value", 20), ("value", 50)]
    bar.setRange(0, 10)
    assert bar.value() == 10
    assert seen[-2:] == [("range", 0, 10), ("value", 10)]


def test_slider_down_and_moved(session):
    bar = QScrollBar(Qt.Vertical)
    bar.setRange(0, 100)
    seen = []
    bar.sliderPressed.connect(lambda: seen.append("pressed"))
    bar.sliderReleased.connect(lambda: seen.append("released"))
    bar.sliderMoved.connect(lambda v: seen.append(("moved", v)))
    bar.valueChanged.connect(lambda v: seen.append(("value", v)))
    bar.setSliderDown(True)
    bar.setSliderPosition(30)
    bar.setSliderDown(False)
    assert seen == ["pressed", ("moved", 30), ("value", 30), "released"]


def test_no_tracking(session):
    bar = QScrollBar(Qt.Vertical)
    bar.setRange(0, 100)
    bar.setTracking(False)
    seen = []
    bar.valueChanged.connect(seen.append)
    bar.setSliderDown(True)
    bar.setSliderPosition(40)
    assert seen == [] and bar.sliderPosition() == 40
    bar.setSliderDown(False)
    assert seen == [40]


def test_trigger_action(session):
    bar = QScrollBar(Qt.Vertical)
    bar.setRange(0, 100)
    bar.setSingleStep(5)
    bar.setPageStep(30)
    actions = []
    bar.actionTriggered.connect(actions.append)
    bar.triggerAction(QScrollBar.SliderSingleStepAdd)
    assert bar.value() == 5
    bar.triggerAction(QScrollBar.SliderPageStepAdd)
    assert bar.value() == 35
    bar.triggerAction(QScrollBar.SliderToMaximum)
    assert bar.value() == 100
    bar.triggerAction(QScrollBar.SliderPageStepSub)
    assert bar.value() == 70
    assert len(actions) == 4


def test_size_hint_default_and_slim(session):
    assert (QScrollBar(Qt.Vertical).sizeHint().width(), QScrollBar(Qt.Vertical).sizeHint().height()) == (14, 54)
    assert (QScrollBar(Qt.Horizontal).sizeHint().width(), QScrollBar(Qt.Horizontal).sizeHint().height()) == (54, 14)
    bar = QScrollBar(Qt.Vertical)
    bar.setStyleSheet("QScrollBar:vertical { width: 8px; background: transparent; margin: 0; border: 0; }"
                      "QScrollBar::handle:vertical { background: #888; border-radius: 4px; min-height: 24px; }"
                      "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; border: 0; }")
    hint = bar.sizeHint()
    assert (hint.width(), hint.height()) == (8, 40)


def test_slider_rect(session):
    host, bar = make(session)
    rect = bar.subControlRect(64)
    # 134 high, two 14 px buttons: 106 px of groove; slider 134 * 106 / 1000
    assert rect.height() == max(26, 134 * 106 // 1000)
    assert rect.y() == 14
    bar.setValue(866)
    rect = bar.subControlRect(64)
    assert rect.y() + rect.height() == 134 - 14


def test_click_page_area_steps_by_page_and_repeats(session):
    host, bar = make(session)
    x, y = at(bar, 7, 100)
    session.click(x, y)
    assert bar.value() == 134
    session.mouse("down", x, y)
    session.advance(520)
    assert bar.value() > 268
    session.mouse("up", x, y)


def test_click_line_button(session):
    host, bar = make(session)
    session.click(*at(bar, 7, 134 - 5))
    assert bar.value() == 20
    session.click(*at(bar, 7, 5))
    assert bar.value() == 0


def test_drag_slider(session):
    host, bar = make(session)
    slider = bar.subControlRect(64)
    x, y = at(bar, 7, slider.center().y())
    states = []
    bar.sliderPressed.connect(lambda: states.append("pressed"))
    bar.sliderReleased.connect(lambda: states.append("released"))
    session.drag(x, y, x, y + 30)
    assert states == ["pressed", "released"]
    assert bar.value() > 0
    value = bar.value()
    # the pointer far outside the bar snaps the slider back to where it was pressed
    session.mouse("down", *at(bar, 7, bar.subControlRect(64).center().y()))
    session.move(x + 400, y + 60)
    assert bar.sliderPosition() == value
    session.mouse("up", x + 400, y + 60)


def test_wheel(session):
    host, bar = make(session)
    session.wheel(*at(bar, 7, 60), 100)
    assert bar.value() == 60
    session.wheel(*at(bar, 7, 60), -100)
    assert bar.value() == 0


def test_hover_state_changes_handle_style(session):
    host = QWidget()
    bar = QScrollBar(Qt.Vertical, host)
    bar.setStyleSheet("QScrollBar:vertical { width: 8px; }"
                      "QScrollBar::handle:vertical { background: #ccc; min-height: 24px; }"
                      "QScrollBar::handle:vertical:hover { background: #888; }")
    bar.setGeometry(0, 0, 8, 100)
    bar.setRange(0, 100)
    host.resize(50, 100)
    host.show()
    session.pump()
    slider = bar.subControlRect(64)
    session.move(*at(bar, 3, slider.center().y()))
    assert bar._hover_control == 64
    session.move(*at(bar, 3, 60))
    assert bar._hover_control == 4


def test_an_unstyled_bar_is_drawn_half_a_pixel_in_with_smooth_edges(session):
    host, bar = make(session)
    ops = bar._render()
    assert ["T", 1, 0, 0, 1, 0.5, 0.5] in ops and ["a", 1, 0] in ops
    # The groove, the slider and the light line inside it, then each button and the light line inside it.
    assert [op for op in ops if op[0] == "R"] == [
        ["R", 1, 14, 12, 105], ["R", 0, 13, 13, 27], ["R", 1, 14, 12, 25],
        ["R", 0, 0, 14, 14], ["R", 1, 1, 12, 12], ["R", 0, 120, 14, 14], ["R", 1, 121, 12, 12]]
    # One arrow of 8 by 4 in the middle of each button.
    assert [op[1] for op in ops if op[0] == "PG"] == [[3, 9, 11, 9, 7, 5], [3, 125, 11, 125, 7, 129]]
