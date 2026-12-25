import pytest

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QRadioButton, QToolButton,
    QWidget,
)


def shown(session, *widgets):
    host = QWidget()
    box = QHBoxLayout(host)
    for widget in widgets:
        box.addWidget(widget)
    host.show()
    session.pump()
    return host


def record(button):
    log = []
    button.pressed.connect(lambda: log.append("pressed"))
    button.released.connect(lambda: log.append("released"))
    button.toggled.connect(lambda on: log.append(f"toggled {on}"))
    button.clicked.connect(lambda on: log.append(f"clicked {on}"))
    return log


def test_click_order_plain_and_checkable(session):
    button = QPushButton("Go")
    log = record(button)
    button.click()
    assert log == ["pressed", "released", "clicked False"]
    button.setCheckable(True)
    log.clear()
    button.click()
    assert log == ["pressed", "toggled True", "released", "clicked True"]


def test_mouse_press_release(session):
    button = QPushButton("Go")
    log = record(button)
    shown(session, button)
    x, y = session.center(button)
    session.move(x, y)
    session.mouse("down", x, y)
    assert button.isDown()
    session.mouse("up", x, y)
    assert not button.isDown()
    assert log == ["pressed", "released", "clicked False"]


def test_release_outside_does_not_click(session):
    button = QPushButton("Go")
    log = record(button)
    shown(session, button)
    x, y = session.center(button)
    session.move(x, y)
    session.mouse("down", x, y)
    session.move(x + 400, y + 300)
    session.mouse("up", x + 400, y + 300)
    assert "clicked False" not in log
    assert log[:2] == ["pressed", "released"]


def test_keyboard_space_and_enter(session):
    button = QPushButton("Go")
    log = record(button)
    shown(session, button)
    button.setFocus()
    session.pump()
    session.key(" ", code="Space")
    assert log == ["pressed", "released", "clicked False"]
    log.clear()
    button.setAutoDefault(True)
    session.key("Enter", code="Enter")
    assert log == ["pressed", "released", "clicked False"]


def test_auto_repeat_timing(session):
    button = QPushButton("Go")
    button.setAutoRepeat(True)
    button.setAutoRepeatDelay(400)
    button.setAutoRepeatInterval(60)
    count = []
    button.clicked.connect(lambda: count.append(1))
    shown(session, button)
    x, y = session.center(button)
    session.move(x, y)
    session.mouse("down", x, y)
    session.advance(390)
    assert not count
    session.advance(20)
    assert len(count) == 1
    session.advance(130)
    assert len(count) == 3
    session.mouse("up", x, y)
    assert len(count) == 4


def test_checkable_and_toggle():
    button = QPushButton("A")
    button.setChecked(True)
    assert not button.isChecked()
    button.setCheckable(True)
    seen = []
    button.toggled.connect(seen.append)
    button.setChecked(True)
    button.setChecked(True)
    button.toggle()
    assert seen == [True, False]


def test_auto_exclusive_radio_buttons():
    host = QWidget()
    a, b = QRadioButton("a", host), QRadioButton("b", host)
    seen = []
    a.toggled.connect(lambda on: seen.append(("a", on)))
    b.toggled.connect(lambda on: seen.append(("b", on)))
    a.click()
    b.click()
    assert (a.isChecked(), b.isChecked()) == (False, True)
    assert seen == [("a", True), ("a", False), ("b", True)]
    b.click()
    assert b.isChecked()


def test_button_group_exclusive_ids_and_signals():
    group = QButtonGroup()
    one, two, three = (QPushButton(n) for n in "123")
    for button in (one, two, three):
        button.setCheckable(True)
    group.addButton(one, 10)
    group.addButton(two)
    group.addButton(three, 30)
    assert group.id(one) == 10 and group.id(two) == -2 and group.id(QPushButton()) == -1
    assert group.button(30) is three
    log = []
    group.buttonClicked.connect(lambda b: log.append(("clicked", b.text())))
    group.idClicked.connect(lambda i: log.append(("id", i)))
    group.idToggled.connect(lambda i, on: log.append(("toggled", i, on)))
    one.click()
    two.click()
    assert group.checkedButton() is two and group.checkedId() == -2
    assert log == [("toggled", 10, True), ("clicked", "1"), ("id", 10), ("toggled", 10, False),
                   ("toggled", -2, True), ("clicked", "2"), ("id", -2)]
    two.click()
    assert two.isChecked()
    group.setExclusive(False)
    two.click()
    assert not two.isChecked()
    group.removeButton(two)
    assert two.group() is None and two not in group.buttons()


def test_check_box_states_and_order():
    box = QCheckBox("x")
    log = []
    box.stateChanged.connect(lambda s: log.append(("state", s)))
    box.toggled.connect(lambda on: log.append(("toggled", on)))
    box.click()
    assert log == [("toggled", True), ("state", 2)]
    box.setChecked(False)
    assert box.checkState() == Qt.Unchecked
    tri = QCheckBox("t")
    tri.setTristate(True)
    states = []
    for _ in range(3):
        tri.click()
        states.append(int(tri.checkState()))
    assert states == [1, 2, 0]


def test_mnemonic_shortcut_clicks(themed):
    button = QPushButton("&Save")
    log = record(button)
    window = shown(themed, button)
    window.activateWindow()
    themed.pump()
    themed.key("s", mods=4, code="KeyS")
    themed.advance(150)
    assert log[-1] == "clicked False"


def test_set_shortcut(themed):
    button = QPushButton("Go")
    count = []
    button.clicked.connect(lambda: count.append(1))
    button.setShortcut("Ctrl+G")
    window = shown(themed, button)
    window.activateWindow()
    themed.pump()
    themed.key("g", mods=2, code="KeyG")
    themed.advance(150)
    assert count == [1]


def test_tool_button_default_action(session):
    action = QAction("Open")
    action.setCheckable(True)
    button = QToolButton()
    triggered = []
    button.triggered.connect(lambda a: triggered.append(a))
    button.setDefaultAction(action)
    assert button.text() == "Open" and button.isCheckable() and button.isEnabled()
    button.click()
    assert action.isChecked() and button.isChecked() and triggered == [action]
    action.setEnabled(False)
    assert not button.isEnabled()
    action.setText("Close")
    assert button.text() == "Close"


def test_tool_button_hints(themed):
    tool = QToolButton()
    assert tool.sizeHint() == QSize(19, 19)
    tool.setText("Abc")
    tool.setIcon(QIcon(QPixmap(16, 16)))
    tool.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    assert tool.sizeHint().height() == 39


def test_push_button_hints(themed):
    assert QPushButton("Hello").sizeHint() == QSize(80, 24)
    assert QPushButton("A much longer button text").sizeHint() == QSize(154, 24)
    assert QPushButton().sizeHint().height() == 24
    styled = QPushButton("Hello")
    styled.setStyleSheet("QPushButton { border: 1px solid red; padding: 6px 14px; font-weight: 600; }")
    assert styled.sizeHint().height() == 30


def test_check_box_hint_with_theme(themed):
    box = QCheckBox("Check")
    assert box.sizeHint() == QSize(54, 16)
    assert QCheckBox().sizeHint() == QSize(22, 16)


def test_disabled_button_ignores_click():
    button = QPushButton("x")
    log = record(button)
    button.setEnabled(False)
    button.click()
    button.animateClick()
    assert log == []


def test_frame_widths_and_margins():
    frame = QFrame()
    assert frame.frameWidth() == 0
    frame.setFrameShape(QFrame.Box)
    assert frame.frameWidth() == 1 and frame.contentsRect().width() == frame.width() - 2
    frame.setFrameShadow(QFrame.Raised)
    frame.setLineWidth(2)
    frame.setMidLineWidth(1)
    assert frame.frameWidth() == 5
    frame.setFrameShape(QFrame.WinPanel)
    assert frame.frameWidth() == 2
    frame.setFrameShape(QFrame.StyledPanel)
    assert frame.frameWidth() == 1
    frame.setFrameStyle(QFrame.Panel | QFrame.Sunken)
    assert frame.frameShape() == QFrame.Panel and frame.frameShadow() == QFrame.Sunken
    assert frame.frameStyle() == int(QFrame.Panel) | int(QFrame.Sunken)


def test_frame_lines_hint():
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    assert line.sizeHint() == QSize(-1, 3)
    line.setFrameShape(QFrame.VLine)
    assert line.sizeHint() == QSize(3, -1)


def test_frame_style_sheet_box_sets_margins():
    frame = QFrame()
    frame.setStyleSheet("QFrame { border: 2px solid red; padding: 3px; }")
    assert frame.frameWidth() == 5
    frame.setStyleSheet("QFrame { background: red; }")
    assert frame.frameWidth() == 0


def test_frame_rect_and_contents_margins():
    frame = QFrame()
    frame.resize(100, 50)
    frame.setFrameShape(QFrame.Box)
    frame.setContentsMargins(5, 6, 7, 8)
    m = frame.contentsMargins()
    assert (m.left(), m.top(), m.right(), m.bottom()) == (5, 6, 7, 8)
    assert frame.frameRect().left() == 4


def test_label_plain_hints(themed):
    label = QLabel("Hello")
    assert label.sizeHint() == QSize(28, 16)
    assert QLabel().sizeHint() == QSize(6, 16)
    label.setMargin(3)
    assert label.sizeHint() == QSize(34, 22)
    pic = QLabel()
    pm = QPixmap(30, 20)
    pic.setPixmap(pm)
    pic.setMargin(4)
    assert pic.sizeHint() == QSize(38, 28)


def test_label_word_wrap_heights(themed):
    label = QLabel("Hello wor ld abc " * 12)
    label.setWordWrap(True)
    assert label.hasHeightForWidth()
    assert label.heightForWidth(50) > label.heightForWidth(300) >= 16
    assert label.minimumSizeHint().width() < label.sizeHint().width()


def test_label_text_formats(themed):
    label = QLabel("x < y")
    assert label.sizeHint().height() == 16
    rich = QLabel("<b>Hello</b><br>second line")
    assert rich.sizeHint().height() == 32
    rich.setTextFormat(Qt.PlainText)
    assert rich.sizeHint().height() == 16
    num = QLabel()
    num.setNum(12.5)
    assert num.text() == "12.5"
    num.setNum(3)
    assert num.text() == "3"
    num.clear()
    assert num.text() == ""


def test_label_set_text_empty_is_noop():
    label = QLabel()
    label.setText("")
    assert not label.hasHeightForWidth() and label.text() == ""


def test_label_link_activation(themed):
    label = QLabel("<a href='x://one'>link</a> text")
    seen, hovered = [], []
    label.linkActivated.connect(seen.append)
    label.linkHovered.connect(hovered.append)
    window = shown(themed, label)
    window.resize(300, 80)
    themed.pump()
    x, y = themed.center(label)
    left = label.mapToGlobal(label.rect().topLeft())
    themed.move(left.x() + 8, y)
    themed.click(left.x() + 8, y)
    assert hovered[:1] == ["x://one"]
    assert seen == ["x://one"]
    themed.click(left.x() + 60, y)
    assert seen == ["x://one"]


def test_label_buddy_mnemonic(themed):
    edit = QPushButton("target")
    label = QLabel("&Name")
    label.setBuddy(edit)
    window = shown(themed, label, edit)
    window.activateWindow()
    themed.pump()
    assert label.buddy() is edit
    themed.key("n", mods=4, code="KeyN")
    assert edit.hasFocus()


def test_label_selectable_text(themed):
    label = QLabel("Select me")
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    window = shown(themed, label)
    left = label.mapToGlobal(label.rect().topLeft())
    _, y = themed.center(label)
    themed.move(left.x() + 1, y)
    themed.mouse("down", left.x() + 1, y)
    themed.move(left.x() + 200, y)
    themed.mouse("up", left.x() + 200, y)
    assert label.selectedText() == "Select me"
    assert window


def test_names_do_not_swallow_missing_members():
    button = QPushButton("x")
    with pytest.raises(AttributeError):
        button._q_no_such_thing


_RULED = """
QFrame#Bar { border: 0; }
QFrame#Bar[ruled="true"] { border-bottom: 1px solid #888888; }
"""


def _sides(widget):
    m = widget.contentsMargins()
    return m.left(), m.top(), m.right(), m.bottom()


def _rule(frame, on):
    frame.setProperty("ruled", on)
    frame.style().unpolish(frame)
    frame.style().polish(frame)


def _bar_in_a_window(session, ruled):
    from PySide6.QtWidgets import QVBoxLayout
    host = QWidget()
    host.setStyleSheet(_RULED)
    layout = QVBoxLayout(host)
    bar = QFrame()
    bar.setObjectName("Bar")
    bar.setProperty("ruled", ruled)
    layout.addWidget(bar)
    host.show()
    session.pump()
    return host, layout, bar


def test_a_shown_frame_keeps_its_width_when_a_property_changes_the_rule(session):
    host, layout, bar = _bar_in_a_window(session, False)
    assert _sides(bar) == (0, 0, 0, 0)
    _rule(bar, True)
    session.pump()
    assert _sides(bar) == (0, 0, 0, 0) and bar.frameWidth() == 0

    other, _, ruled = _bar_in_a_window(session, True)
    assert _sides(ruled) == (0, 0, 0, 1)
    _rule(ruled, False)
    session.pump()
    assert _sides(ruled) == (0, 0, 0, 1) and ruled.frameWidth() == 1


def test_a_shown_frame_reads_its_width_on_a_new_sheet_and_a_new_parent(session):
    from PySide6.QtWidgets import QVBoxLayout
    host, layout, bar = _bar_in_a_window(session, False)
    _rule(bar, True)
    assert _sides(bar) == (0, 0, 0, 0)
    host.setStyleSheet(_RULED + " ")
    assert _sides(bar) == (0, 0, 0, 1)

    host, layout, bar = _bar_in_a_window(session, False)
    box = QWidget()
    inner = QVBoxLayout(box)
    layout.addWidget(box)
    inner.addWidget(bar)
    session.pump()
    _rule(bar, True)
    assert _sides(bar) == (0, 0, 0, 0)
    # Moving the container tells the frame inside of a new style as well.
    other, other_layout, _ = _bar_in_a_window(session, False)
    other_layout.addWidget(box)
    assert _sides(bar) == (0, 0, 0, 1)


def test_a_new_sheet_lays_out_the_contents_of_a_shown_frame_again(session):
    from PySide6.QtWidgets import QHBoxLayout
    frame = QFrame()
    frame.setStyleSheet("QFrame { border: 3px solid #FF0000; padding: 2px; }")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(0, 0, 0, 0)
    label = QLabel("x")
    layout.addWidget(label)
    frame.resize(100, 40)
    frame.show()
    session.pump()
    assert (label.x(), label.y(), label.width(), label.height()) == (5, 5, 90, 30)
    frame.setStyleSheet("QFrame { border: 6px solid #FF0000; }")
    session.pump()
    assert (label.x(), label.y(), label.width(), label.height()) == (6, 6, 88, 28)


def test_the_label_of_a_wide_check_box_or_radio_button_starts_beside_the_indicator(session):
    from PySide6.QtWidgets import QCheckBox, QRadioButton
    for button in (QCheckBox("Send data values"), QRadioButton("One of them")):
        button.show()
        session.pump()
        narrow = [op[1] for op in button._render() if op[0] == "t"]
        button.resize(400, button.height())
        session.pump()
        assert [op[1] for op in button._render() if op[0] == "t"] == narrow


def _square_icon(tmp_path):
    from PySide6.QtGui import QIcon
    path = tmp_path / "square.svg"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
                    '<rect width="16" height="16"/></svg>', encoding="utf-8")
    return QIcon(str(path))


def _placed(widget, session):
    """Where the widget draws its icon and its text: ((icon x, icon y) or None, (text x, base line) or None)."""
    widget.show()
    session.pump()
    ops = widget._render()
    icon = next(((op[6], op[7]) for op in ops if op[0] == "I"), None)
    text = next(((op[1], op[2]) for op in ops if op[0] == "t"), None)
    return icon, text


def test_a_button_text_half_a_pixel_off_the_middle_goes_down_and_left(session):
    from PySide6.QtWidgets import QPushButton, QToolButton
    for make in (QPushButton, QToolButton):
        for extra_w, extra_h in ((20, 8), (21, 9), (23, 11)):
            button = make()
            button.setText("Hg")
            fm = button.fontMetrics()
            tw, th = fm.horizontalAdvance("Hg"), fm.height()
            button.resize(tw + extra_w, th + extra_h)
            _, text = _placed(button, session)
            assert text == (extra_w // 2, (extra_h + 1) // 2 + fm.ascent())


def test_an_icon_half_a_pixel_off_the_middle_follows_the_halves_of_both_sizes(session, tmp_path):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QToolButton
    icon = _square_icon(tmp_path)
    for size, (w, h), expected in ((15, (24, 24), (5, 5)), (15, (25, 27), (5, 6)), (16, (25, 27), (4, 5))):
        button = QToolButton()
        button.setIcon(icon)
        button.setIconSize(QSize(size, size))
        button.resize(w, h)
        assert _placed(button, session)[0] == expected


def test_a_tool_button_puts_the_icon_at_the_left_or_at_the_top_of_its_text(session, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QToolButton
    beside = QToolButton()
    beside.setIcon(_square_icon(tmp_path))
    beside.setText("Both")
    beside.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    fm = beside.fontMetrics()
    tw, th = fm.horizontalAdvance("Both"), fm.height()
    beside.resize(120, th + 9)
    assert _placed(beside, session) == ((2, (th + 9) // 2 - 8), (20, 5 + fm.ascent()))
    under = QToolButton()
    under.setIcon(_square_icon(tmp_path))
    under.setText("Both")
    under.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    under.resize(tw + 21, th + 29)
    assert _placed(under, session) == (((tw + 21) // 2 - 8, 2), (10, 19 + 5 + fm.ascent()))


def test_the_text_of_a_push_button_keeps_half_the_gap_to_its_icon_unless_a_sheet_aligns_it(session, tmp_path):
    from PySide6.QtWidgets import QPushButton
    button = QPushButton("Open")
    button.setIcon(_square_icon(tmp_path))
    fm = button.fontMetrics()
    tw, th = fm.horizontalAdvance("Open"), fm.height()
    button.resize(tw + 20 + 31, th + 9)
    assert _placed(button, session) == ((15, (th + 9 - 16) // 2), (15 + 16 + 2, 5 + fm.ascent()))
    aligned = QPushButton("Open")
    aligned.setIcon(_square_icon(tmp_path))
    aligned.setStyleSheet("QPushButton { border: 0; padding: 0; text-align: left; }")
    aligned.resize(tw + 20 + 31, th + 9)
    assert _placed(aligned, session) == ((0, (th + 9 - 16) // 2), (20, 5 + fm.ascent()))


def test_the_label_of_a_radio_button_of_the_base_style_starts_a_pixel_inside_the_gap(session, tmp_path):
    from PySide6.QtWidgets import QCheckBox, QRadioButton
    plain = QRadioButton("One")
    fm = plain.fontMetrics()
    plain.resize(120, fm.height() + 9)
    assert _placed(plain, session)[1] == (19, 5 + fm.ascent())
    with_icon = QRadioButton("One")
    with_icon.setIcon(_square_icon(tmp_path))
    with_icon.resize(120, 25)
    assert _placed(with_icon, session) == ((19, 4), (39, (25 - fm.height() + 1) // 2 + fm.ascent()))
    styled = QCheckBox("One")
    styled.setStyleSheet("QCheckBox { spacing: 6px; } QCheckBox::indicator { width: 14px; height: 14px;"
                         " border: 1px solid #000000; }")
    styled.resize(120, 25)
    assert _placed(styled, session)[1][0] == 22


def test_a_label_text_half_a_pixel_off_the_middle_goes_down_unless_it_can_be_selected(session):
    from PySide6.QtCore import Qt
    plain = QLabel("Hg")
    fm = plain.fontMetrics()
    plain.resize(80, fm.height() + 5)
    assert _placed(plain, session)[1] == (0, 3 + fm.ascent())
    selectable = QLabel("Hg")
    selectable.setTextInteractionFlags(Qt.TextSelectableByMouse)
    selectable.resize(80, fm.height() + 5)
    assert _placed(selectable, session)[1] == (0, 2 + fm.ascent())


def test_a_label_picture_half_a_pixel_off_the_middle_follows_the_halves_of_both_sizes(session, tmp_path):
    from PySide6.QtCore import Qt
    label = QLabel()
    label.setPixmap(_square_icon(tmp_path).pixmap(15, 15))
    label.setAlignment(Qt.AlignCenter)
    label.resize(22, 24)
    label.show()
    session.pump()
    nested = next(op for op in label._render() if op[0] == "N")
    assert (nested[8], nested[9]) == (4, 5)


def _indicator_ops(kind, size, mark, **how):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPainter, QPalette, QPixmap
    from PySide6.QtWidgets import QApplication
    from PySide6._style import draw_fusion_indicator
    palette = QApplication.palette()
    pixmap = QPixmap(40, 40)
    painter = QPainter(pixmap)
    draw_fusion_indicator(painter, QRect(10, 10, size, size), palette, mark, palette.color(QPalette.Text),
                          radio=kind == "radio", **how)
    painter.end()
    return pixmap._ops


def test_the_check_box_of_the_base_style_draws_its_mark_from_the_side_of_the_box(themed):
    ops = _indicator_ops("check", 14, 2)
    assert ["T", 1, 0, 0, 1, 0.5, 0.5] in ops and ["R", 10, 10, 13, 13] in ops
    assert ["p", ["#c3c4c7", 1, 1, 1, 2, 0, 0, 0]] in ops
    assert ["b", ["g", 0, 10, 10, 10, 22, 0, 0, [0, "#dedede", 0.15, "#ffffff", 1, "#ffffff"]]] in ops
    assert ["T", 1, 0, 0, 1, -0.3, 1] in ops
    assert ["p", ["rgba(9,28,55,0.8235)", 1.69, 1, 1, 2, 0, 0, 0]] in ops
    assert ["P", [0, 14.12, 16.11, 1, 16.5, 20.31, 1, 20.31, 12.69], 1] in ops
    partly = _indicator_ops("check", 13, 1)
    assert ["R", 12, 12, 8, 8] in partly and ["p", ["rgba(9,28,55,0.7059)", 1, 1, 1, 2, 0, 0, 0]] in partly
    assert not [op for op in _indicator_ops("check", 14, 0) if op[0] == "P"]
    pressed = _indicator_ops("check", 14, 0, sunken=True)
    assert ["b", "#d9dde1"] in pressed


def test_the_radio_button_of_the_base_style_is_a_ring_with_a_dot(themed):
    ops = _indicator_ops("radio", 14, 2)
    ring, dot = [op[1] for op in ops if op[0] == "P"]
    assert ring[:3] == [0, 23.5, 17] and min(ring[1:]) == 2 and 10.5 in ring
    assert dot[:3] == [0, 19.8017, 17] and 14.1983 in dot
    assert ["p", ["#a5a7a9", 1, 1, 1, 2, 0, 0, 0]] in ops and ["b", "rgba(9,28,55,0.7059)"] in ops
    assert not [op for op in ops if op[0] == "T"]
    small = [op[1] for op in _indicator_ops("radio", 13, 0) if op[0] == "P"]
    assert len(small) == 1 and small[0][:3] == [0, 22.5, 17]
    focused = _indicator_ops("radio", 14, 0, focus=True)
    assert ["p", ["#077588", 1, 1, 1, 2, 0, 0, 0]] in focused


def test_the_picture_of_a_disabled_control_is_drawn_in_the_grays_of_its_background(themed, tmp_path, session):
    from PySide6.QtGui import QPainter, QPixmap
    icon = _square_icon(tmp_path)
    button = QToolButton()
    button.setIcon(icon)
    button.setIconSize(QSize(16, 16))
    button.resize(28, 28)
    _placed(button, session)
    assert [op for op in button._render() if op[0] == "I"][0][10:] == []
    button.setEnabled(False)
    session.pump()
    assert [op for op in button._render() if op[0] == "I"][0][10:] == ["#f8fafd"]
    assert not [op for op in button._render() if op[0] == "o"]

    made = icon.pixmap(QSize(16, 16), QIcon.Disabled)
    assert [op for op in made._ops if op[0] == "I"][0][10:] == ["#f8fafd"]

    drawn = QPixmap(8, 8)
    painter = QPainter(drawn)
    painter.drawLine(0, 0, 8, 8)
    painter.end()
    label = QLabel()
    label.setPixmap(drawn)
    label.resize(20, 20)
    _placed(label, session)
    assert len([op for op in label._render() if op[0] == "N"][0]) == 13
    label.setEnabled(False)
    session.pump()
    assert [op for op in label._render() if op[0] == "N"][0][13] == "#f8fafd"
