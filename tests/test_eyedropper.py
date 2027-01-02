"""The eyedropper: the cover over a screen, and the button of the color panel."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xyplane.ui import eyedropper
from xyplane.ui.color_picker import ColorPalette
from xyplane.ui.eyedropper import LABEL, ScreenCover
from xyplane.ui.properties import ColorButton


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def cover(qapp):
    """A screen of 600 x 400 at a scale of 1.5: red on the left, blue from picture pixel 300 on."""
    image = QImage(900, 600, QImage.Format_RGB32)
    image.fill(QColor("#FF0000"))
    for x in range(300, 900):
        for y in range(600):
            image.setPixelColor(x, y, QColor("#0000FF"))
    c = ScreenCover(image, QRect(0, 0, 600, 400))
    c.sent = []
    c.done.connect(c.sent.append)
    c.show()
    yield c
    c.close()


def test_a_click_takes_the_pixel_of_a_scaled_screen(cover):
    assert cover.color_at(QPointF(199, 10)) == "#FF0000" and cover.color_at(QPointF(200, 10)) == "#0000FF"
    QTest.mouseClick(cover, Qt.LeftButton, pos=QPoint(199, 100))
    QTest.mouseClick(cover, Qt.LeftButton, pos=QPoint(200, 100))
    assert cover.sent == ["#FF0000", "#0000FF"]


def test_escape_and_right_click_pick_nothing(cover):
    QTest.keyClick(cover, Qt.Key_Escape)
    QTest.mouseClick(cover, Qt.RightButton, pos=QPoint(10, 10))
    assert cover.sent == ["", ""]


def test_the_magnifier_stays_on_the_screen(cover):
    for x in (0, 300, 599):
        for y in (0, 200, 399):
            cover.point_at(QPointF(x, y))
            lens = cover.lens_rect()
            assert cover.rect().contains(lens.adjusted(0, 0, 0, LABEL).toRect())
            assert not lens.contains(QPointF(x, y))
            assert not cover.grab().isNull()


def test_the_button_sets_the_color_of_the_panel(qapp, monkeypatch):
    monkeypatch.setattr(eyedropper, "start", lambda slot: slot("#12AB34"))
    palette = ColorPalette()
    picked = []
    palette.picked.connect(picked.append)
    palette.eyedropper.click()
    assert picked == ["#12AB34"] and palette.color() == "#12AB34" and palette.hex.text() == "#12AB34"

    changed = []
    button = ColorButton(changed.append)
    button._palette.eyedropper.click()
    assert changed == ["#12AB34"] and button.color() == "#12AB34"


def test_a_browser_without_eyedropper_has_no_button(qapp, monkeypatch):
    monkeypatch.setattr(eyedropper, "available", lambda: False)
    assert ColorPalette().eyedropper is None


def test_start_covers_every_screen_and_ends_after_one_pick(qapp, monkeypatch):
    picked = []
    eyedropper.start(picked.append)
    running = eyedropper._running
    eyedropper.start(picked.append)
    assert eyedropper._running is running
    for _ in range(100):
        QTest.qWait(10)
        if running.covers or eyedropper._running is None:
            break
    if running.covers:
        assert len(running.covers) == len(qapp.screens())
        running.covers[0].done.emit("#ABCDEF")
        assert picked == ["#ABCDEF"]
    assert eyedropper._running is None and not running.covers
