"""Tests for WIKI Remaining Batch B: Free-mode 8px grid snap and honeycomb ColorButton."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication, QToolButton

from xyplane.model import Board, Folder, Graph, Project
from xyplane.ui import board as board_mod, graph as graph_mod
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
    swatches = [b for b in btn._panel.findChildren(QToolButton) if b.objectName() == "ColorSwatch"]
    assert len(swatches) == 50  # 14 preset + 36 honeycomb

    honey = next(b for b in swatches if b.property("swatchColor") == "#0B2242")
    honey.click()
    assert picked == ["#0B2242"]
    assert btn.color() == "#0B2242"
    btn.deleteLater()
