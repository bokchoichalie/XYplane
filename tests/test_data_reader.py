"""Data reader: free coordinates, riding on a point, arrow keys, and getting off."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import math

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.ui import board, graph, sheet
from xyplane.ui.mainwindow import MainWindow, iter_nodes


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(qapp):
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
    w.commands.run("graph.data_reader")
    yield w, g, ed
    w.setWindowModified(False)
    w.close()


def wpt(ed, ss, j):
    return ed.view.to_widget(QPointF(ss.px[j], ss.py[j])).toPoint()


def click(ed, p):
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, p)


def hover(ed, p):
    # A move to the position the mouse is already at sends no event.
    QTest.mouseMove(ed.view, p + QPointF(3, 3).toPoint())
    QTest.mouseMove(ed.view, p)


def key(ed, k):
    QTest.keyClick(ed.view, k)


def test_free_state_reads_axis_values_under_cursor(setup):
    _, _, ed = setup
    ss = ed.scene.series[0]
    hover(ed, wpt(ed, ss, 1))
    vals = ed.scene.axis_values_at(ed.view._reader_free)
    assert math.isclose(vals[0], 2.0, abs_tol=0.05) and math.isclose(vals[1], 20.0, abs_tol=0.5)
    assert ed.reader_point is None


def test_free_state_hidden_outside_layer_and_on_leave(setup):
    _, _, ed = setup
    assert ed.scene.axis_values_at(QPointF(1.0, 1.0)) is None
    ss = ed.scene.series[0]
    hover(ed, wpt(ed, ss, 1))
    assert ed.view._reader_free is not None
    ed.view.leaveEvent(None)
    assert ed.view._reader_free is None


def test_free_values_follow_log_axis(setup):
    _, g, ed = setup
    g.settings["layers"] = [{"y_range": [1, 1000], "y_scale": "log10"}]
    ed._invalidate()
    scene = ed.scene
    ax = scene.axes["y"]
    assert ax.scale == "log10"
    frame = scene.frame
    mid = QPointF(frame.center().x(), (ax.pos([10.0])[0] + ax.pos([100.0])[0]) / 2)
    _, y = scene.axis_values_at(mid)
    assert math.isclose(y, math.sqrt(10 * 100), rel_tol=1e-6)


def test_click_near_rides_and_shows_point(setup):
    w, _, ed = setup
    ss = ed.scene.series[0]
    p = wpt(ed, ss, 1)
    click(ed, p + QPointF(6, 0).toPoint())
    hit = ed.reader_point
    assert hit is not None and hit.point_index == 1 and hit.series_index == ss.index
    assert math.isclose(hit.x, 2.0) and math.isclose(hit.y, 20.0)
    assert "X = 2" in w.statusBar().currentMessage()
    # The box stays on the point when the cursor leaves.
    QTest.mouseMove(ed.view, p + QPointF(80, 40).toPoint())
    assert ed.reader_point is hit


def test_click_far_shows_no_data_nearby_then_clears(setup):
    _, _, ed = setup
    ss = ed.scene.series[0]
    click(ed, ed.view.to_widget(ed.scene.frame.topLeft() + QPointF(8, 8)).toPoint())
    assert ed.reader_point is None
    assert ed.view._reader_notice is not None and ed.view._reader_notice[1] == "No data nearby"
    ed.view._clear_reader_notice()
    assert ed.view._reader_notice is None


def test_click_distance_limit_is_12_px(setup):
    _, _, ed = setup
    ss = ed.scene.series[0]
    base = wpt(ed, ss, 2)
    click(ed, base + QPointF(0, 11).toPoint())
    assert ed.reader_point is not None
    click(ed, base)  # lands off
    assert ed.reader_point is None
    click(ed, base + QPointF(0, -14).toPoint())
    assert ed.reader_point is None
    assert ed.view._reader_notice is not None


def test_arrows_step_along_curve_and_stop_at_ends(setup):
    _, _, ed = setup
    ss = ed.scene.series[0]
    click(ed, wpt(ed, ss, 1))
    key(ed, Qt.Key_Right)
    assert ed.reader_point.point_index == 2
    key(ed, Qt.Key_Right)
    key(ed, Qt.Key_Right)
    assert ed.reader_point.point_index == 3
    key(ed, Qt.Key_Left)
    key(ed, Qt.Key_Left)
    key(ed, Qt.Key_Left)
    key(ed, Qt.Key_Left)
    assert ed.reader_point.point_index == 0


def test_up_down_switch_curve_by_closest_x_and_stop(setup):
    _, _, ed = setup
    first, second = ed.scene.series[0], ed.scene.series[1]
    click(ed, wpt(ed, first, 2))
    key(ed, Qt.Key_Down)
    assert ed.reader_point.series_index == second.index and ed.reader_point.point_index == 2
    key(ed, Qt.Key_Down)
    assert ed.reader_point.series_index == second.index
    key(ed, Qt.Key_Up)
    assert ed.reader_point.series_index == first.index and ed.reader_point.point_index == 2
    key(ed, Qt.Key_Up)
    assert ed.reader_point.series_index == first.index


def test_click_again_and_escape_get_off(setup):
    _, _, ed = setup
    ss = ed.scene.series[0]
    click(ed, wpt(ed, ss, 1))
    assert ed.reader_point is not None
    click(ed, wpt(ed, ss, 3))
    assert ed.reader_point is None
    click(ed, wpt(ed, ss, 1))
    key(ed, Qt.Key_Escape)
    assert ed.reader_point is None and ed.tool == "data_reader"
    key(ed, Qt.Key_Escape)
    assert ed.tool == "pointer"


def test_tool_change_clears_everything(setup):
    w, _, ed = setup
    ss = ed.scene.series[0]
    hover(ed, wpt(ed, ss, 1))
    click(ed, wpt(ed, ss, 1))
    w.commands.run("graph.pointer")
    assert ed.reader_point is None and ed.reader_ref is None
    assert ed.view._reader_free is None and ed.view._reader_notice is None



def test_ride_follows_scene_rebuild_on_data_and_axis_change(setup):
    _, g, ed = setup
    ss = ed.scene.series[0]
    click(ed, wpt(ed, ss, 1))
    before = ed.reader_point
    assert before is not None and before.point_index == 1
    col = ed.scene.series[0].data.ycol
    col.values[1] = 25.0
    ed._invalidate()
    new = ed.scene.series[0]
    assert new is not ss
    hit = ed.reader_point
    assert hit.point_index == 1 and math.isclose(hit.y, 25.0)
    assert (hit.px, hit.py) == (float(new.px[1]), float(new.py[1]))
    assert ed.reader_ref == (new, 1)
    g.settings["layers"] = [{"x_range": [0, 10], "y_range": [0, 100]}]
    ed._invalidate()
    moved = ed.scene.series[0]
    assert ed.reader_point.px == float(moved.px[1]) and ed.reader_point.px != hit.px
    assert ed.reader_point.py == float(moved.py[1]) and ed.reader_point.py != hit.py
    key(ed, Qt.Key_Right)
    assert ed.reader_point.point_index == 2


def test_ride_lets_go_when_curve_or_point_is_gone(setup):
    _, g, ed = setup
    ss = ed.scene.series[0]
    click(ed, wpt(ed, ss, 3))
    assert ed.reader_ref is not None
    ss.data.ycol.values = ss.data.ycol.values[:2]
    ed._invalidate()
    assert ed.scene is not None
    assert ed.reader_point is None and ed.reader_ref is None
    click(ed, wpt(ed, ed.scene.series[1], 1))
    assert ed.reader_point is not None
    g.settings["series"][1]["hidden"] = True
    ed._invalidate()
    assert ed.scene is not None
    assert ed.reader_point is None and ed.reader_ref is None


@pytest.fixture
def bar(setup):
    w, _, _ = setup
    book = next(n for n in iter_nodes(w.project.root) if isinstance(n, Book))
    g = graph.create_graph(w, book, book.sheets[0], book.sheets[0].columns, "bar")
    ed = w.open_item(g)
    w.resize(1280, 800)
    QApplication.processEvents()
    w.commands.run("graph.data_reader")
    return w, g, ed


def test_bar_ride_reads_data_x_and_y_and_box_follows_bar_end(bar):
    _, _, ed = bar
    ss = ed.scene.series[0]
    assert ss.swapped
    # The bar ends right of the axis, at its value; the category sits on the page Y axis.
    assert ss.px[1] > ss.px[0] and ss.py[1] < ss.py[0]
    click(ed, wpt(ed, ss, 1))
    hit = ed.reader_point
    assert hit is not None and hit.point_index == 1
    assert math.isclose(hit.x, 2.0) and math.isclose(hit.y, 20.0)
    assert (hit.px, hit.py) == (float(ss.px[1]), float(ss.py[1]))


def _kind_graph(w, kind):
    book = next(n for n in iter_nodes(w.project.root) if isinstance(n, Book))
    g = graph.create_graph(w, book, book.sheets[0], book.sheets[0].columns, kind)
    ed = w.open_item(g)
    w.resize(1280, 800)
    QApplication.processEvents()
    w.commands.run("graph.data_reader")
    return g, ed


def test_grouped_columns_ride_sits_on_the_drawn_bar(setup):
    w, _, _ = setup
    _, ed = _kind_graph(w, "grouped_columns")
    first, second = ed.scene.series[0], ed.scene.series[1]
    assert first.offset != second.offset
    for ss in (first, second):
        j = 1
        centre = ss.px[j] + ss.offset
        # The bars of both curves share a category, so only the shifted position tells them apart.
        click(ed, ed.view.to_widget(QPointF(centre, ss.py[j])).toPoint())
        hit = ed.reader_point
        assert hit is not None and hit.series_index == ss.index and hit.point_index == j
        assert math.isclose(hit.px, centre) and math.isclose(hit.py, float(ss.py[j]))
        # The shown values stay the data values.
        assert math.isclose(hit.x, 2.0) and math.isclose(hit.y, float(ss.data.y[j]))
        click(ed, wpt(ed, ss, 0))  # get off


def test_grouped_columns_arrow_step_keeps_the_shift(setup):
    w, _, _ = setup
    _, ed = _kind_graph(w, "grouped_columns")
    ss = ed.scene.series[0]
    click(ed, ed.view.to_widget(QPointF(ss.px[1] + ss.offset, ss.py[1])).toPoint())
    key(ed, Qt.Key_Right)
    assert ed.reader_point.point_index == 2
    assert math.isclose(ed.reader_point.px, ss.px[2] + ss.offset)


def test_arrows_follow_the_screen_on_reversed_x_axis(setup):
    _, g, ed = setup
    g.settings["layers"] = [{"x_reverse": True}]
    ed._invalidate()
    ss = ed.scene.series[0]
    assert ss.px[0] > ss.px[1] > ss.px[2]
    click(ed, wpt(ed, ss, 1))
    key(ed, Qt.Key_Right)
    assert ed.reader_point.point_index == 0 and ed.reader_point.px > ss.px[1]
    key(ed, Qt.Key_Left)
    key(ed, Qt.Key_Left)
    assert ed.reader_point.point_index == 2 and ed.reader_point.px < ss.px[1]


def test_bar_arrows_follow_the_screen_on_reversed_category_axis(bar):
    _, g, ed = bar
    g.settings["layers"] = [{"y_reverse": True}]
    ed._invalidate()
    ss = ed.scene.series[0]
    assert ss.py[0] < ss.py[1] < ss.py[2]
    click(ed, wpt(ed, ss, 1))
    key(ed, Qt.Key_Up)
    assert ed.reader_point.point_index == 0 and ed.reader_point.py < ss.py[1]
    key(ed, Qt.Key_Down)
    key(ed, Qt.Key_Down)
    assert ed.reader_point.point_index == 2 and ed.reader_point.py > ss.py[1]


def test_bar_arrows_walk_categories_with_up_down_and_curves_with_left_right(bar):
    _, _, ed = bar
    first, second = ed.scene.series[0], ed.scene.series[1]
    click(ed, wpt(ed, first, 1))
    key(ed, Qt.Key_Up)
    assert ed.reader_point.point_index == 2 and ed.reader_point.series_index == first.index
    key(ed, Qt.Key_Down)
    key(ed, Qt.Key_Down)
    assert ed.reader_point.point_index == 0
    key(ed, Qt.Key_Down)
    assert ed.reader_point.point_index == 0
    key(ed, Qt.Key_Up)
    key(ed, Qt.Key_Right)
    assert ed.reader_point.series_index == second.index and ed.reader_point.point_index == 1
    key(ed, Qt.Key_Right)
    assert ed.reader_point.series_index == second.index
    key(ed, Qt.Key_Left)
    assert ed.reader_point.series_index == first.index and ed.reader_point.point_index == 1
