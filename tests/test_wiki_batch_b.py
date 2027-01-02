"""Tests for WIKI Remaining Batch B: Free-mode 8px grid snap and honeycomb ColorButton."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xyplane.model import Board, Folder, Graph, Project
from xyplane.ui import board as board_mod, graph as graph_mod
from xyplane.ui.color_picker import ColorPicker, Honeycomb, SwatchRow
from xyplane.ui.mainwindow import MainWindow
from xyplane.ui.properties import ColorButton


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_free_mode_drag_snaps_8px_and_alt_disables_snap(qapp):
    g1 = Graph("G1", {})
    b1 = Board("Board 1", {"graphs": [g1.id], "layout": {"mode": "free"}})
    w = MainWindow(Project(Folder("Project", [g1, b1])))
    graph_mod.install(w)
    board_mod.install(w)
    try:
        editor = w.open_item(b1)
        # A small default window leaves the card partly outside the workspace, where the edge limit, not the
        # grid snap, decides the move.
        w.resize(1600, 1000)
        w.show()
        QApplication.processEvents()
        canvas = editor.canvas
        geo = canvas.geometry_now()
        pl = geo.layout.placements[0]
        start = geo.rect_to_view(pl.card).center()
        k = editor.free_scale()

        # Snap on: (60, 30) -> (64, 32)
        press = {"kind": "move", "id": g1.id, "ids": [g1.id], "notes": [], "start": start, "pos": start,
                 "active": True, "additive": False}
        canvas._move_press(press, start + QPointF(60, 30), snap=True)
        assert editor.preview_move[2] == pytest.approx(64.0 / k)
        assert editor.preview_move[3] == pytest.approx(32.0 / k)

        # Alt / snap off: (60, 30) exact
        canvas._move_press(press, start + QPointF(60, 30), snap=False)
        assert editor.preview_move[2] == pytest.approx(60.0 / k)
        assert editor.preview_move[3] == pytest.approx(30.0 / k)
    finally:
        w.setWindowModified(False)
        w.close()


def test_color_button_honeycomb_swatches_pick_and_close(qapp):
    picked = []
    btn = ColorButton(lambda c: picked.append(c))
    honey = btn._panel.findChild(Honeycomb)
    assert len(honey.colors()) == len(set(honey.colors())) == 127
    # The menu shows the preset rows and the shades row, but not the free picker.
    assert [r.accessibleName() for r in btn._panel.findChildren(SwatchRow)] == [
        "Color, Default", "Color, Grays", "Color, shades"]
    assert btn._panel.findChild(ColorPicker) is None

    honey.picked.emit("#0B2242")
    assert picked == ["#0B2242"]
    assert btn.color() == "#0B2242"
    btn.deleteLater()


def test_honeycomb_click_picks_the_cell_at_every_width(qapp):
    honey = Honeycomb()
    picked = []
    honey.picked.connect(picked.append)
    honey.show()
    for width in (200, 260, 340):
        honey.resize(width, honey.height())
        qapp.processEvents()
        for i, color in enumerate(honey.colors()):
            assert honey.rect().contains(honey.cell_shape(i).boundingRect().toAlignedRect())
            assert honey.color_at(honey.cell_center(i)) == color
        picked.clear()
        QTest.mouseClick(honey, Qt.LeftButton, pos=honey.cell_center(63).toPoint())
        assert picked == ["#FFFFFF"]
        assert honey.color_at(QPointF(1, 1)) is None
    honey.close()


def test_color_button_custom_opens_a_popover_with_square_hue_and_hex(qapp):
    picked = []
    btn = ColorButton(lambda c: picked.append(c))
    btn.set_color("#1A6FDF")
    btn.show()
    btn._custom()
    picker = btn._popover.findChild(ColorPicker)
    assert picker is not None and picker.hex.text() == "#1A6FDF"
    picker.hex.setText("#FF8800")
    picker.hex.textEdited.emit("#FF8800")
    assert picked == ["#FF8800"] and btn.color() == "#FF8800"
    picker.square.changed.emit(1.0, 1.0)
    assert picked[-1] == QColor.fromHsvF(picker._hue / 360.0, 1.0, 1.0).name().upper()
    btn._popover.close()
    btn.deleteLater()
