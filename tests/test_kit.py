import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from xyplane.ui import kit, theme


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture(autouse=True)
def _app(qapp):
    return qapp


def wheel(widget, delta, modifiers=Qt.NoModifier):
    event = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, delta), Qt.NoButton, modifiers,
        Qt.NoScrollPhase, False,
    )
    QApplication.sendEvent(widget, event)


def click_segment(seg, index):
    x = 1 + sum(seg.segment_widths()[:index]) + seg.segment_widths()[index] // 2
    QTest.mouseClick(seg, Qt.LeftButton, Qt.NoModifier, QPoint(x, seg.height() // 2))


def test_button_sizes():
    assert kit.icon_button("Undo").size().toTuple() == (28, 28)
    assert kit.toolbar_button("Save").size().toTuple() == (32, 32)
    assert kit.box_icon_button("Add_Column").size().toTuple() == (22, 22)
    assert kit.fold_button().size().toTuple() == (24, 24)
    assert kit.push_button("Reset size").height() == 24
    assert kit.accent_button("Fit").height() == 24
    assert kit.chip_button("Data").height() == 24
    assert kit.tool_text_button("Plot", "Plot").height() == 32
    assert kit.overview_toggle().height() == 32
    assert kit.primary_button("Approve").height() == 24
    send = kit.primary_button("Send", height=26, pad=10)
    assert send.height() == 26
    assert send.sizeHint().width() == kit.primary_button("Send").sizeHint().width() - 4
    export = kit.export_button("Export")
    assert export.height() == 26
    copy = kit.CopyButton()
    assert copy.height() == 26
    assert copy.sizeHint().width() >= 76
    assert kit.NumberBadge().size().toTuple() == (16, 16)
    assert kit.PanelHeader("Project").height() == 32
    assert kit.ZoomCluster().fit.height() == 18


def test_field_sizes():
    assert kit.TextField("a").height() == 26
    assert kit.Dropdown(["a"]).height() == 26
    assert kit.NumberField(1.0).height() == 26
    assert kit.UnitField("mm").height() == 26
    assert kit.SegmentedButton(["a", "b"]).height() == 28


def test_segmented_button_keeps_one_choice():
    seg = kit.SegmentedButton(["PNG", "TIF", "JPG", "PDF"])
    seg.resize(200, seg.height())
    changes, values = [], []
    seg.currentChanged.connect(changes.append)
    seg.valueChanged.connect(values.append)
    assert seg.currentIndex() == 0
    click_segment(seg, 2)
    assert seg.currentIndex() == 2 and seg.currentText() == "JPG"
    click_segment(seg, 3)
    assert seg.currentIndex() == 3
    click_segment(seg, 3)
    assert seg.currentIndex() == 3
    assert changes == [2, 3]
    assert values == ["JPG", "PDF"]
    seg.setCurrentText("PNG")
    assert seg.currentIndex() == 0
    QTest.keyClick(seg, Qt.Key_Right)
    assert seg.currentIndex() == 1


def test_segmented_button_press_mode_keeps_no_choice():
    seg = kit.SegmentedButton(["Fit", "Grid", "Free"], mode="press")
    seg.resize(150, seg.height())
    pressed = []
    seg.activated.connect(pressed.append)
    click_segment(seg, 1)
    click_segment(seg, 1)
    click_segment(seg, 2)
    assert pressed == [1, 1, 2]
    assert seg.currentIndex() == -1


def test_segment_widths_fill_the_box():
    for items, equal in ((["PNG", "TIF", "JPG", "PDF"], False), (["X", "Y", "Z", "YErr", "Label"], True)):
        seg = kit.SegmentedButton(items, equal=equal)
        for width in (60, 150, 190, 300):
            seg.resize(width, seg.height())
            assert sum(seg.segment_widths()) == width - 2
    seg = kit.SegmentedButton(["X", "Y", "Z", "YErr", "Label"], equal=True)
    seg.resize(192, seg.height())
    assert max(seg.segment_widths()) - min(seg.segment_widths()) <= 1


def test_number_field_wheel_and_keys():
    field = kit.NumberField(10.0, step=0.5, decimals=2, wheel_needs_focus=False)
    seen = []
    field.valueChanged.connect(seen.append)
    wheel(field.edit, 120)
    assert field.value() == 10.5
    wheel(field.edit, -120)
    wheel(field.edit, -120)
    assert field.value() == 9.5
    QTest.keyClick(field.edit, Qt.Key_Up)
    assert field.value() == 10.0
    QTest.keyClick(field.edit, Qt.Key_Down, Qt.ShiftModifier)
    assert field.value() == 5.0
    QTest.keyClick(field.edit, Qt.Key_Up, Qt.ControlModifier)
    assert field.value() == 5.05
    assert seen == [10.5, 10.0, 9.5, 10.0, 5.0, 5.05]
    assert field.edit.text() == "5.05"


def test_number_field_wheel_needs_focus_by_default():
    field = kit.NumberField(10.0)
    assert field.wheel_needs_focus
    wheel(field.edit, 120)
    assert field.value() == 10.0
    window = QWidget()
    QVBoxLayout(window).addWidget(field)
    window.show()
    QTest.qWaitForWindowActive(window)
    field.edit.setFocus()
    if field.edit.hasFocus():
        wheel(field.edit, 120)
        assert field.value() == 11.0
    window.close()


def test_number_field_typed_value_and_range():
    field = kit.NumberField(1.0, minimum=0.0, maximum=5.0, decimals=1)
    seen = []
    field.valueChanged.connect(seen.append)
    field.edit.setText("3.26")
    field.edit.editingFinished.emit()
    assert field.value() == 3.3 and seen == [3.3]
    field.edit.setText("99")
    field.edit.editingFinished.emit()
    assert field.value() == 5.0 and field.edit.text() == "5.0"
    field.edit.setText("abc")
    field.edit.editingFinished.emit()
    assert field.value() == 5.0 and field.edit.text() == "5.0"
    field.setValue(5.0)
    assert seen == [3.3, 5.0]
    field.nudge(1)
    assert field.value() == 5.0


def test_number_field_arrows_step_the_value():
    field = kit.NumberField(10.0, unit="pt", minimum=4.0, maximum=11.0, step=0.5, decimals=1)
    seen = []
    field.valueChanged.connect(seen.append)
    field.step_up.click()
    assert field.value() == 10.5 and field.edit.text() == "10.5"
    field.step_down.click()
    field.step_down.click()
    assert field.value() == 9.5 and seen == [10.5, 10.0, 9.5]
    # A number typed but not committed is the one the arrow steps from.
    field.edit.setText("10.8")
    field.step_up.click()
    assert field.value() == 11.0
    # Shift held at the press makes the step 10 times larger.
    QTest.mouseClick(field.step_down, Qt.LeftButton, Qt.ShiftModifier)
    assert field.value() == 6.0


def test_number_field_arrows_sit_at_the_right_end(qapp):
    field = kit.NumberField(1.0, unit="pt")
    field.resize(140, 26)
    field.show()
    qapp.processEvents()
    steps = field.steps.geometry()
    # Inside the 1 px frame.
    assert steps.right() == field.width() - 2 and steps.width() == kit.NumberField.STEPS_WIDTH
    assert field._unit.geometry().right() < steps.left()
    assert field.step_up.geometry().bottom() < field.step_down.geometry().top()
    assert not field.step_up.focusPolicy() & Qt.ClickFocus


def test_pressed_arrows_keep_the_rounded_corners(qapp):
    # A panel's background rule reaches every widget in it, the arrow column too.
    host = QWidget()
    host.setStyleSheet(f"background: {theme.PANEL};")
    field = kit.NumberField(1.0, unit="pt", parent=host)
    field.resize(140, 26)
    host.show()
    qapp.processEvents()
    idle = field.grab().toImage()
    w, h = field.width(), field.height()
    field.steps.hide()
    qapp.processEvents()
    bare = field.grab().toImage()
    field.steps.show()
    qapp.processEvents()
    # The arrow column paints nothing on the right corners.
    corners = [(x, y) for x in range(w - 4, w) for y in (*range(0, 4), *range(h - 4, h))]
    assert [idle.pixel(x, y) for x, y in corners] == [bare.pixel(x, y) for x, y in corners]
    for button, edge in ((field.step_up, (0, 1)), (field.step_down, (h - 2, h - 1))):
        button.setDown(True)
        qapp.processEvents()
        pressed = field.grab().toImage()
        button.setDown(False)
        # The border and its smoothed pixels: the outer 2 px along the button's top or bottom and right.
        xs = range(field.steps.geometry().left() + 1, w)
        ring = [(x, y) for x in xs for y in edge] + [(x, y) for x in (w - 2, w - 1) for y in range(h)]
        assert [pressed.pixel(x, y) for x, y in ring] == [idle.pixel(x, y) for x, y in ring]
        # The fill still shows away from the corner.
        mid = button.mapTo(field, button.rect().center())
        assert pressed.pixelColor(mid.x() - 5, mid.y()).name() == theme.ACCENT_BG.lower()


def test_number_field_unit_sits_inside_the_box():
    field = kit.NumberField(272.29, unit="mm")
    assert field.unit() == "mm"
    assert field.edit.text() == "272.29"
    assert field.findChild(type(field._unit), "KitNumberUnit") is field._unit
    field.setUnit("")
    assert field._unit.isHidden()


def test_number_field_with_a_unit_opens_no_window_while_it_is_built(qapp):
    """A label shown before it has a parent appears as a small window for a moment."""
    from PySide6.QtCore import QEvent, QObject

    opened = []

    class Spy(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
                opened.append(obj.objectName())
            return False

    spy = Spy()
    qapp.installEventFilter(spy)
    try:
        kit.NumberField(1.0, unit="mm")
    finally:
        qapp.removeEventFilter(spy)
    assert opened == []


@pytest.mark.parametrize("width", [250, 140, 90, 37])
def test_section_grid_three_equal_columns(width):
    labels = ["Data", "Plot type", "Error bars", "Symbol", "Line", "Fill", "Title", "Tick labels"]
    grid = kit.SectionGrid(labels)
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(grid)
    holder.resize(width, 200)
    holder.show()
    QApplication.processEvents()
    buttons = grid.buttons()
    lefts = sorted({b.x() for b in buttons})
    assert len(lefts) == 3
    first_row = buttons[:3]
    widths = [b.width() for b in first_row]
    assert max(widths) - min(widths) <= 1
    for b in buttons:
        assert b.x() >= 0 and b.x() + b.width() <= width
        assert b.height() == 24
    assert sum(widths) + 2 * 4 == width
    rows = sorted({b.y() for b in buttons})
    assert len(rows) == 3
    assert all(b.x() + b.width() <= grid.width() for b in buttons)
    holder.close()


def test_section_grid_single_choice():
    grid = kit.SectionGrid(["Data", "Plot type", "Error bars"])
    chosen, labels = [], []
    grid.currentChanged.connect(chosen.append)
    grid.selected.connect(labels.append)
    grid.buttons()[1].click()
    grid.buttons()[2].click()
    assert [b.isChecked() for b in grid.buttons()] == [False, False, True]
    assert chosen == [1, 2] and labels == ["Plot type", "Error bars"]
    grid.set_current(0)
    assert grid.current_label() == "Data"
    assert chosen == [1, 2]


def test_overview_toggle_colors_change():
    toggle = kit.overview_toggle()
    toggle.show()
    # Off it looks like the other text buttons of the toolbar: no fill color, a plain border.
    plain = kit.tool_text_button("Plot")
    plain.show()
    off = toggle.grab().toImage().pixelColor(5, 16).name().upper()
    assert off == plain.grab().toImage().pixelColor(5, 16).name().upper()
    assert toggle._border() == plain._border() == theme.LINE2
    plain.close()
    toggle.click()
    assert toggle.isChecked()
    on = toggle.grab().toImage().pixelColor(5, 16).name().upper()
    assert on == theme.OVERVIEW_ON_BG
    assert toggle._border() == theme.OVERVIEW_ON_BORDER
    toggle.close()


def test_button_states():
    button = kit.push_button("Revert")
    assert button._background() == theme.WORK
    button.setEnabled(False)
    assert button._foreground() == theme.DISABLED
    assert button._border() == theme.LINE
    icon = kit.icon_button("Undo", checkable=True)
    icon.setChecked(True)
    assert icon._background() == theme.ACCENT_BG
    primary = kit.primary_button("Approve")
    assert primary._background() == kit.PRIMARY and primary._foreground() == "#FFFFFF"
    export = kit.export_button("Export")
    assert export._border() == theme.ORANGE and export.look.weight == kit.SEMIBOLD
    copy = kit.CopyButton()
    assert copy._border() == theme.ACCENT


def test_button_signals():
    button = kit.push_button("Fit")
    hits = []
    button.clicked.connect(lambda: hits.append(1))
    button.click()
    assert hits == [1]
    card = kit.ApprovalCard("Add column?")
    events = []
    card.approved.connect(lambda: events.append("approve"))
    card.cancelled.connect(lambda: events.append("cancel"))
    card.approve.click()
    card.cancel.click()
    assert events == ["approve", "cancel"]
    zoom = kit.ZoomCluster()
    zooms = []
    zoom.zoomInClicked.connect(lambda: zooms.append("in"))
    zoom.zoomOutClicked.connect(lambda: zooms.append("out"))
    zoom.fitClicked.connect(lambda: zooms.append("fit"))
    zoom.plus.click()
    zoom.minus.click()
    zoom.fit.click()
    assert zooms == ["in", "out", "fit"]
    zoom.set_limits(False, True)
    assert not zoom.minus.isEnabled() and zoom.plus.isEnabled()


def test_fold_panel_hides_body():
    panel = kit.FoldPanel("Analysis")
    panel.show()
    seen = []
    panel.toggled.connect(seen.append)
    assert panel.body.isVisible()
    panel.header.fold.click()
    assert not panel.body.isVisible() and seen == [False]
    assert not panel.header.fold.isChecked()
    panel.set_open(True)
    assert panel.body.isVisible() and panel.header.fold.isChecked()
    panel.close()


def test_fold_chevron_points_down_when_open_and_right_when_folded():
    button = kit.fold_button(True)
    button.show()

    def ink_rows_and_cols():
        img = button.grab().toImage()
        ink = [(x, y) for x in range(img.width()) for y in range(img.height())
               if img.pixelColor(x, y).alpha() > 128 and img.pixelColor(x, y).lightness() < 120]
        return len({y for _, y in ink}), len({x for x, _ in ink})

    rows, cols = ink_rows_and_cols()
    assert cols > rows  # down: wide and flat
    button.click()
    rows, cols = ink_rows_and_cols()
    assert rows > cols  # right: tall and narrow
    button.close()


def test_plot_tile_unavailable_ignores_clicks():
    tile = kit.PlotTile("Histogram")
    tile.resize(80, 60)
    tile.show()
    QTest.mouseClick(tile, Qt.LeftButton)
    assert tile.isChecked()
    tile.setChecked(False)
    tile.set_available(False, "Needs more columns")
    QTest.mouseClick(tile, Qt.LeftButton)
    assert not tile.isChecked()
    assert tile.tip_text() == "Needs more columns"
    tile.close()


def test_role_chip_colors_and_badge():
    assert kit.ROLE_COLORS["X"] == (theme.ACCENT, theme.ACCENT_BG)
    assert kit.ROLE_COLORS["Y"] == (theme.ORANGE, theme.ORANGE_BG)
    chip = kit.RoleChip("Y")
    assert theme.ORANGE in chip.styleSheet()
    chip.set_role("Z")
    assert kit.ROLE_Z_BG in chip.styleSheet()
    badge = kit.NumberBadge(3)
    badge.show()
    assert badge.grab().toImage().pixelColor(1, 8).name().upper() == theme.ACCENT
    badge.set_picked(True)
    assert badge.grab().toImage().pixelColor(1, 8).name().upper() == theme.ORANGE
    badge.close()


def test_copy_button_shows_copied_label():
    copy = kit.CopyButton()
    assert copy.text() == "Copy"
    copy.show_copied(20)
    assert copy.text() == "Copied"
    deadline = time.monotonic() + 5
    while copy.text() != "Copy" and time.monotonic() < deadline:
        QTest.qWait(10)
    assert copy.text() == "Copy"


def test_message_input_enter_sends():
    box = kit.MessageInput("Ask the assistant", rows=1)
    sent = []
    box.submitted.connect(lambda: sent.append(1))
    box.show()
    QTest.keyClick(box, Qt.Key_Return)
    QTest.keyClick(box, Qt.Key_Return, Qt.ShiftModifier)
    assert sent == [1]
    assert box.height() == 26
    box.set_rows(3)
    assert box.height() == 58
    box.close()


def test_tip_text_format():
    assert kit.tip_text("Undo", "Ctrl+Z", "Undo the last change") == "Undo   Ctrl+Z\nUndo the last change"
    assert kit.tip_text("Pointer") == "Pointer"
