"""Tests for extended graph tools (Zoom box, Data reader, Mask/Unmask), per-point styles, and inline legend edit."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import math
import numpy as np
import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QToolButton

from xyplane import plot, xypfile
from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.ui import board, graph, sheet
from xyplane.ui.kit import NumberField
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.color_picker import ColorPalette


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def graph_setup(qapp):
    project = Project(Folder("Project", [
        Book("DataBook", [Sheet("Sheet1", [
            Column("A", [1.0, 2.0, 3.0, 4.0], role="X"),
            Column("B", [10.0, 20.0, 30.0, 40.0]),
            Column("C", [5.0, 15.0, 25.0, 35.0]),
        ])]),
    ]))
    w = MainWindow(project)
    for mod in (graph, sheet, board):
        mod.install(w)
    book = next(n for n in iter_nodes(w.project.root) if isinstance(n, Book))
    g = graph.create_graph(w, book, book.sheets[0], book.sheets[0].columns, "line+symbol")
    ed = w.open_item(g)
    w.resize(1280, 800)
    w.show()
    w.activateWindow()
    qapp.processEvents()
    yield w, g, ed
    w.setWindowModified(False)
    w.close()


def test_zoom_box_drag_updates_ranges_and_undoes(graph_setup):
    w, g, ed = graph_setup
    assert window_has_tool(w, "graph.zoom_box")
    w.commands.run("graph.zoom_box")
    assert ed.tool == "zoom"

    ss = ed.scene.series[0]
    p1 = ed.view.to_widget(QPointF(ss.px[0], ss.py[2])).toPoint()
    p2 = ed.view.to_widget(QPointF(ss.px[2], ss.py[0])).toPoint()
    QTest.mousePress(ed.view, Qt.LeftButton, Qt.NoModifier, p1)
    QTest.mouseMove(ed.view, p2)
    QTest.mouseRelease(ed.view, Qt.LeftButton, Qt.NoModifier, p2)

    layer = g.settings["layers"][0]
    assert "x_range" in layer and "y_range" in layer
    assert layer["x_range"][0] < layer["x_range"][1]
    assert layer["y_range"][0] < layer["y_range"][1]
    assert layer["x_range"][1] < 3.5

    w.undo_stack.undo()
    layer_after = g.settings.get("layers", [{}])[0]
    assert "x_range" not in layer_after and "y_range" not in layer_after


def window_has_tool(window, command_id):
    return window.commands.get(command_id).is_enabled()


def test_data_reader_picks_nearest_point_and_clears_on_tool_change(graph_setup):
    w, _, ed = graph_setup
    w.commands.run("graph.data_reader")
    assert ed.tool == "data_reader"

    ss = ed.scene.series[0]
    target_wpt = ed.view.to_widget(QPointF(ss.px[1], ss.py[1])).toPoint()
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, target_wpt)

    hit = ed.reader_point
    assert hit is not None
    assert hit.series_index == 0
    assert hit.point_index == 1
    assert math.isclose(hit.x, 2.0) and math.isclose(hit.y, 20.0)
    assert "X = 2" in w.statusBar().currentMessage()
    assert "Y = 20" in w.statusBar().currentMessage()

    w.commands.run("graph.pointer")
    assert ed.reader_point is None


def test_mask_and_unmask_points_single_box_undo_and_rescale(graph_setup):
    w, g, ed = graph_setup
    assert not ed.has_masked_points()
    assert not w.commands.get("graph.unmask_points").is_enabled()

    # 1. Single click mask on point 3 (x=4, y=40)
    w.commands.run("graph.mask_points")
    ss = ed.scene.series[0]
    wpt3 = ed.view.to_widget(QPointF(ss.px[3], ss.py[3])).toPoint()
    QTest.mousePress(ed.view, Qt.LeftButton, Qt.NoModifier, wpt3)
    QTest.mouseRelease(ed.view, Qt.LeftButton, Qt.NoModifier, wpt3)

    assert g.settings["series"][0]["masked"] == [3]
    assert ed.has_masked_points()
    assert w.commands.get("graph.unmask_points").is_enabled()
    assert math.isnan(ed.scene.series[0].px[3]) and math.isnan(ed.scene.series[0].py[3])

    # Column data in the Book remains completely untouched
    book = next(n for n in iter_nodes(w.project.root) if isinstance(n, Book))
    assert list(book.sheets[0].columns[1].values) == [10.0, 20.0, 30.0, 40.0]

    # 2. Undo restores point 3
    w.undo_stack.undo()
    assert not ed.has_masked_points()
    assert math.isfinite(ed.scene.series[0].px[3])

    # 3. Direct box mask on indices [0, 1] via mask_points + unmask_points command
    ss2 = ed.scene.series[0]
    r = QRectF(
        QPointF(min(ss2.px[0], ss2.px[1]) - 5, min(ss2.py[0], ss2.py[1]) - 5),
        QPointF(max(ss2.px[0], ss2.px[1]) + 5, max(ss2.py[0], ss2.py[1]) + 5),
    )
    pts = ed.scene.points_in_rect(r)
    assert 0 in pts and 0 in pts[0] and 1 in pts[0]
    ed.mask_points({0: [0, 1]})
    assert g.settings["series"][0]["masked"] == [0, 1]

    w.commands.run("graph.unmask_points")
    assert not ed.has_masked_points()
    assert not w.commands.get("graph.unmask_points").is_enabled()


def test_per_point_formatting_renders_saves_and_resets(graph_setup, tmp_path):
    w, g, ed = graph_setup
    ed.select(("series", 0))
    ed.properties.show_section("Points")
    sec = ed.properties.section("Points")
    assert sec is not None

    pt_spin = next(c for c in sec.findChildren(NumberField) if c.accessibleName() == "Point index")
    palette = next(c for c in sec.findChildren(ColorPalette) if c.accessibleName() == "Point color")
    size_spin = next(c for c in sec.findChildren(NumberField) if c.accessibleName() == "Point size")
    shape_cmb = next(c for c in sec.findChildren(QComboBox) if c.accessibleName() == "Point shape")
    rst_one = next(b for b in sec.findChildren(QToolButton) if b.text() == "Use series style")
    rst_all = next(b for b in sec.findChildren(QToolButton) if b.text() == "Clear point styles")
    assert not [b for b in sec.findChildren(QToolButton) if b.text() == "Reset point"]

    assert ed.properties.path.text().endswith("› Point 1")
    pt_spin.setValue(2)  # 1-based point #2 -> index "1"
    assert ed.properties.path.text().endswith("› Point 2")
    palette.picked.emit("#FF00AA")
    size_spin.setValue(14.0)
    idx_diamond = shape_cmb.findData("diamond")
    shape_cmb.setCurrentIndex(idx_diamond)

    override = g.settings["series"][0]["point_styles"]["1"]
    assert override == {"color": "#FF00AA", "size": 14.0, "marker": "diamond"}
    assert 1 in ed.scene.series[0].point_styles

    # Render image succeeds with per-point styles active
    img = plot.render_image(g, w.project, dpi=96)
    assert not img.isNull()

    # Round-trips through .xyp save and load
    save_path = tmp_path / "points.xyp"
    assert w.save_project(save_path)
    reloaded = xypfile.load(save_path)
    rg = next(n for n in iter_nodes(reloaded.root) if n.id == g.id)
    assert rg.settings["series"][0]["point_styles"]["1"] == {"color": "#FF00AA", "size": 14.0, "marker": "diamond"}

    # Use series style clears point "1" and Undo restores it
    rst_one.click()
    assert "point_styles" not in g.settings["series"][0]
    w.undo_stack.undo()
    assert "1" in g.settings["series"][0]["point_styles"]

    # Clear point styles clears all point styles
    rst_all.click()
    assert "point_styles" not in g.settings["series"][0]


def test_inline_legend_text_editing_commits_and_cancels_on_escape(graph_setup, qapp):
    w, g, ed = graph_setup
    assert ed.scene.legend is not None and len(ed.scene.legend.rows) == 2

    ss, row_rect = ed.scene.legend.rows[0]
    pos = ed.view.to_widget(row_rect.center()).toPoint()
    QTest.mouseDClick(ed.view, Qt.LeftButton, Qt.NoModifier, pos)
    qapp.processEvents()

    edit = ed.view._edit
    assert edit is not None and ed.view._edit_kind == "legend"
    assert edit.text() == ss.name

    # 1. Esc cancels without changing series name
    QTest.keyClick(edit, Qt.Key_Escape)
    qapp.processEvents()
    assert ed.view._edit is None
    assert "name" not in g.settings["series"][0]

    # 2. Double-click, type new name, press Return -> commits as one Undo step
    QTest.qWait(20)
    qapp.processEvents()
    pos2 = ed.view.to_widget(ed.scene.legend.rows[0][1].center()).toPoint()
    QTest.mouseDClick(ed.view, Qt.LeftButton, Qt.NoModifier, pos2)
    qapp.processEvents()
    edit2 = ed.view._edit
    assert edit2 is not None
    edit2.setText("Control Run")
    QTest.keyClick(edit2, Qt.Key_Return)
    qapp.processEvents()

    assert g.settings["series"][0]["name"] == "Control Run"
    assert ed.scene.series[0].name == "Control Run"

    w.undo_stack.undo()
    assert "name" not in g.settings["series"][0]


def test_tool_returns_to_pointer_on_outside_click_or_right_click(graph_setup, qapp, monkeypatch):
    from PySide6.QtGui import QContextMenuEvent
    from PySide6.QtCore import QPoint

    w, g, ed = graph_setup
    ed.view.resize(800, 600)
    ed.view.zoom = 0.25
    ed.view.offset = QPointF(120.0, 120.0)
    qapp.processEvents()

    outside = QPoint(5, 5)
    assert not QRectF(0, 0, ed.scene.page_w, ed.scene.page_h).contains(ed.view.to_page(QPointF(outside)))

    # Left-clicking outside the graph page resets pan/zoom tools back to pointer.
    for tool in ("pan_scale", "zoom"):
        ed.set_tool(tool)
        QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, outside)
        assert ed.tool == "pointer"

    # Right-clicking inside the plot frame resets tool back to pointer and suppresses context menu.
    inside = ed.view.to_widget(ed.scene.frame.center()).toPoint()
    menu_calls = []
    monkeypatch.setattr(ed.view, "build_context_menu", lambda target, *_: menu_calls.append(target))

    ed.set_tool("pan_scale")
    QTest.mousePress(ed.view, Qt.RightButton, Qt.NoModifier, inside)
    assert ed.tool == "pointer"
    assert ed.view._cancel_context_menu is True
    ed.view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, inside, ed.view.mapToGlobal(inside)))
    assert ed.view._cancel_context_menu is False
    assert menu_calls == []

