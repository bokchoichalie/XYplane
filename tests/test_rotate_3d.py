"""The Rotate 3D view: the camera model of Box3D, the box edges and labels, the tool, the Properties rows, and
saving. The default view must stay the fixed oblique picture of the 3D Surface."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import math

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QUndoCommand
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from xyplane import plot
from xyplane.model import Board, Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import settings as st
from xyplane.plot import kinds, settings as st
from xyplane.plot.kinds import three_d
from xyplane.plot.render import Box3D, TextItem, box_label_items, surface_projection, view_3d_numbers
from xyplane.ui import board as board_mod
from xyplane.ui import theme
from xyplane.ui.graph import GraphEditor, ROTATE_DEG_PER_PX, create_graph, install, install_kind_buttons
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.picker import plot_settings

FRAMES = (QRectF(10, 20, 400, 300), QRectF(0, 0, 250, 250), QRectF(33.5, 12.25, 520, 180), QRectF(5, 5, 300, 400))
VIEWS = ({"turn": 60, "tilt": 15}, {"turn": 180, "tilt": -10}, {"turn": 90, "tilt": 0}, {"turn": 270, "tilt": 40},
         {"turn": 0, "tilt": -60}, {"turn": 45, "tilt": 200}, {"turn": 300, "tilt": -200})
CORNERS = [(u, v, w) for u in (0, 1) for v in (0, 1) for w in (0, 1)]
KINDS = ("surface", "scatter-3d", "bars-3d", "trajectory-3d", "vector-3d", "waterfall-3d")


def old_projection(frame):
    return lambda u, v, w: (frame.left() + frame.width() * (0.08 + 0.56 * u + 0.25 * v),
                            frame.bottom() - frame.height() * (0.23 - 0.11 * u + 0.23 * v + 0.43 * w))


# The camera model

@pytest.mark.parametrize("frame", FRAMES)
@pytest.mark.parametrize("view", (None, {}, {"turn": 0, "tilt": 0}, {"turn": 360, "tilt": 0}, {"turn": -720.0}))
def test_default_view_is_the_old_oblique_projection(frame, view):
    new, old = surface_projection(frame, view), old_projection(frame)
    for corner in CORNERS + [(0.3, 0.7, 0.2), (0.5, 0.5, 0.5)]:
        assert new(*corner) == pytest.approx(old(*corner), abs=1e-9)
    u = np.array([0.0, 0.25, 1.0])
    assert np.allclose(new(u, u[::-1], u), old(u, u[::-1], u), atol=1e-9)


@pytest.mark.parametrize("frame", FRAMES[:3])
def test_the_camera_model_reproduces_the_oblique_coefficients(frame):
    """The derived angles and box sizes give the five coefficients without the legacy formula."""
    box = Box3D(frame)
    old = old_projection(frame)
    for corner in CORNERS:
        x, up, _ = box._raw(*corner)
        assert (box.cx + x, box.cy - up) == pytest.approx(old(*corner), abs=1e-9)
    assert 0 < math.degrees(box.theta0) < 90 and 0 < math.degrees(box.phi0) < 90
    w, h = frame.width(), frame.height()
    assert box._a * math.cos(box.theta0) == pytest.approx(0.56 * w)
    assert box._b * math.sin(box.theta0) == pytest.approx(0.25 * w)
    assert box._a * math.sin(box.theta0) * math.sin(box.phi0) == pytest.approx(0.11 * h)
    assert box._b * math.cos(box.theta0) * math.sin(box.phi0) == pytest.approx(0.23 * h)
    assert box._c * math.cos(box.phi0) == pytest.approx(0.43 * h)


@pytest.mark.parametrize("frame", FRAMES)
@pytest.mark.parametrize("view", VIEWS)
def test_a_turned_box_keeps_its_middle_and_stays_in_the_frame(frame, view):
    box = Box3D(frame, view)
    assert box.project(0.5, 0.5, 0.5) == pytest.approx(old_projection(frame)(0.5, 0.5, 0.5), abs=1e-9)
    assert 0 < box.scale <= 1
    for corner in CORNERS:
        x, y = box.project(*corner)
        assert frame.left() - 1e-6 <= x <= frame.right() + 1e-6
        assert frame.top() - 1e-6 <= y <= frame.bottom() + 1e-6


def test_default_view_is_not_shrunk_and_a_turned_view_may_be():
    frame = FRAMES[0]
    assert Box3D(frame).scale == 1.0
    assert min(Box3D(frame, {"turn": turn, "tilt": 0}).scale for turn in range(0, 360, 15)) < 1.0


@pytest.mark.parametrize("frame", FRAMES)
def test_the_box_size_changes_smoothly_around_the_default_view(frame):
    # A flat frame is limited by its height, so a half degree there costs a little more than in the others.
    assert Box3D(frame, {"turn": 0.5, "tilt": 0.5}).scale >= 0.97
    assert Box3D(frame, {"turn": -0.5, "tilt": -0.5}).scale >= 0.97
    assert Box3D(QRectF(10, 20, 400, 300), {"turn": 0.5, "tilt": 0.5}).scale >= 0.98
    # Small steps never change the size abruptly.
    for tilt in (0, 20, -20):
        last = Box3D(frame, {"turn": 0, "tilt": tilt}).scale
        for step in range(1, 721):
            scale = Box3D(frame, {"turn": step * 0.5, "tilt": tilt}).scale
            assert abs(scale - last) < 0.03, (frame, tilt, step * 0.5, last, scale)
            last = scale


@pytest.mark.parametrize("frame", FRAMES[:3])
def test_a_full_turn_is_no_turn(frame):
    a, b = Box3D(frame, {"turn": 360, "tilt": 12}), Box3D(frame, {"turn": 0, "tilt": 12})
    for corner in CORNERS:
        assert a.project(*corner) == pytest.approx(b.project(*corner), abs=1e-9)
    assert view_3d_numbers({"turn": -90}) == (270.0, 0.0)
    assert view_3d_numbers({"turn": "x", "tilt": float("nan")}) == (0.0, 0.0)
    assert view_3d_numbers("bad") == (0.0, 0.0) and view_3d_numbers({"turn": 1e999}) == (0.0, 0.0)


def box_text_items(box):
    """The (is title, TextItem) pairs `draw_box_front` builds for a box with Z labels."""
    pairs = []
    for label in box.labels:
        px, py = box.project(*label.point)
        text = "Title" if label.title else f"{-4 + 8 * label.frac:.4g}"
        pairs.append((label.title, TextItem(text, px + label.dx, py + label.dy, 12 if label.title else 10,
                                            label.anchor)))
    return pairs


@pytest.mark.parametrize("turn", range(0, 360, 30))
def test_tick_labels_near_a_side_view_do_not_overlap(turn):
    frame = FRAMES[0]
    box = Box3D(frame, {"turn": turn, "tilt": -20})
    pairs = box_text_items(box)
    kept = box_label_items(pairs)
    rects = [item.rect() for item in kept]
    titles = [item for title, item in pairs if title]
    assert all(t in kept for t in titles)
    ticks = [r for item, r in zip(kept, rects) if item not in titles]
    assert not any(a.intersects(b) for i, a in enumerate(ticks) for b in ticks[i + 1:])
    assert not any(a.intersects(item.rect()) for a in ticks for item in titles)


@pytest.mark.parametrize("frame", FRAMES)
def test_the_default_view_drops_no_box_label(frame):
    pairs = box_text_items(Box3D(frame))
    assert box_label_items(pairs) == [item for title, item in pairs if title] + [item for title, item in pairs
                                                                                 if not title]


def test_the_elevation_stays_between_straight_down_and_straight_up():
    frame = FRAMES[0]
    assert Box3D(frame, {"tilt": 500}).phi == pytest.approx(math.radians(89))
    assert Box3D(frame, {"tilt": -500}).phi == pytest.approx(math.radians(-89))
    # The Z axis keeps a length at the limits, so its labels do not pile up on one point.
    for tilt in (500, -500):
        box = Box3D(frame, {"tilt": tilt})
        assert abs(box.project(0, 0, 1)[1] - box.project(0, 0, 0)[1]) > 1.0
    box = Box3D(frame, {"tilt": 20})
    assert box.phi == pytest.approx(box.phi0 + math.radians(20))


@pytest.mark.parametrize("view", (None,) + VIEWS)
def test_depth_follows_the_camera_formula(view):
    frame = FRAMES[0]
    box = Box3D(frame, view)
    a, b, c = box._a, box._b, box._c
    for u, v, w in ((0, 0, 0), (1, 0, 0), (0.2, 0.9, 0.4), (1, 1, 1)):
        du, dv, dw = u - 0.5, v - 0.5, w - 0.5
        ground = -a * du * math.sin(box.theta) + b * dv * math.cos(box.theta)
        assert box.depth(u, v, w) == pytest.approx(ground * math.cos(box.phi) - c * dw * math.sin(box.phi))


def test_the_default_view_looks_from_the_floor_corner_at_x_high_and_y_low():
    box = Box3D(FRAMES[0])
    floor = {(u, v): box.depth(u, v, 0) for u in (0, 1) for v in (0, 1)}
    assert min(floor, key=floor.get) == (1, 0) and max(floor, key=floor.get) == (0, 1)


# The box edges and labels

def test_the_default_view_puts_the_axes_at_the_left_corner_and_keeps_the_old_label_edges():
    box = Box3D(FRAMES[0])
    assert box.corner == (0, 0)
    assert box.x_edge == ((0, 0, 0), (1, 0, 0)) and box.y_edge == ((0, 0, 0), (0, 1, 0))
    assert box.z_edge == ((0, 0, 0), (0, 0, 1))
    # The Y axis runs behind the data, so its labels stay on the front edge at X high, where they always were.
    assert all(l.point[0] == 1 for l in box.labels if l.axis == 1)
    assert all(l.point[1] == 0 for l in box.labels if l.axis == 0)


@pytest.mark.parametrize("frame", FRAMES[:3])
@pytest.mark.parametrize("view", VIEWS)
def test_the_three_axes_start_at_the_leftmost_floor_corner(frame, view):
    box = Box3D(frame, view)
    xs = {(u, v): box.project(u, v, 0)[0] for u in (0, 1) for v in (0, 1)}
    assert xs[box.corner] == pytest.approx(min(xs.values()))
    k = box.corner + (0,)
    assert k in box.x_edge and k in box.y_edge and box.z_edge == (k, box.corner + (1,))
    assert box.x_edge[0][1] == box.x_edge[1][1] and box.y_edge[0][0] == box.y_edge[1][0]


def test_floor_labels_sit_on_the_lower_of_two_parallel_floor_edges():
    for frame in FRAMES[:3]:
        for turn in range(0, 360, 15):
            for tilt in (-40, -10, 0, 20, 50):
                box = Box3D(frame, {"turn": turn, "tilt": tilt})
                for axis in (0, 1):
                    fixed = {l.point[1 - axis] for l in box.labels if l.axis == axis}
                    assert len(fixed) == 1
                    f = fixed.pop()

                    def page_y(value):
                        point = [0.5, 0.5, 0]
                        point[1 - axis] = value
                        return box.project(*point)[1]
                    assert page_y(f) >= page_y(1 - f) - 1e-6, (frame, turn, tilt, axis)


def test_the_middle_label_of_each_floor_edge_goes_to_the_outer_side():
    frame = FRAMES[0]
    for view in (None,) + VIEWS:
        box = Box3D(frame, view)
        center = box.project(0.5, 0.5, 0)
        for label in box.labels:
            if label.axis == 2 or label.frac != 0.5:
                continue
            x, y = box.project(*label.point)
            assert (x - center[0]) * label.dx + (y - center[1]) * label.dy >= 0, (view, label)
        # The Z axis is at the leftmost corner, so its labels stand to its left, outside the box.
        assert all(l.dx < 0 for l in box.labels if l.axis == 2)


def label_rect(box, label):
    from xyplane.plot.render import _anchor_offset, text_size
    pt = 12 if label.title else 10
    text = "-12.5" if not label.title else "Title"
    w, h = text_size(text, pt)
    ax, ay = _anchor_offset(w, h, label.anchor)
    x, y = box.project(*label.point)
    return QRectF(x + label.dx - ax, y + label.dy - ay, w, h)


def test_tick_labels_that_share_a_corner_do_not_overlap():
    views = [(f, None) for f in FRAMES] + [(f, {"turn": t, "tilt": p}) for f in FRAMES[:3] for t in range(0, 360, 15)
                                           for p in (-30, 0, 15, 40)]
    for frame, view in views:
        box = Box3D(frame, view)
        ends = [l for l in box.labels if not l.title and l.frac in (0, 1) and (l.axis < 2 or l.frac == 0)]
        for i, a in enumerate(ends):
            for b in ends[i + 1:]:
                if a.point[:2] == b.point[:2] and a.point[2] == b.point[2] == 0:
                    assert not label_rect(box, a).intersects(label_rect(box, b)), (frame, view, a, b)


# Drawing and saving

class FakeSheetEditor(QWidget):
    editor_kind = "book"

    def __init__(self, book):
        super().__init__()
        self.book = book

    def selected_columns(self):
        return None


def make_book():
    gx, gy = np.meshgrid(np.arange(1.0, 6.0), np.arange(1.0, 5.0))
    gx, gy = gx.ravel(), gy.ravel()
    gz = np.sin(gx) + gy
    sheet = Sheet("Sheet1", [Column("A", gx, role="X"), Column("B", gy, role="Y"), Column("Z", gz, role="Z"),
                             Column("A2", gx + 0.5, role="X"), Column("B2", gy + 0.5, role="Y"),
                             Column("Z2", gz + 1, role="Z"), Column("T", np.arange(20.0), role="Y")])
    return Book("Book1", [sheet]), sheet


def selection(sheet, kind):
    names = ("A", "B", "Z", "A2", "B2", "Z2") if kind == "vector-3d" else ("A", "B", "Z")
    return [next(c for c in sheet.columns if c.name == n) for n in names]


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(qapp, monkeypatch):
    book, sheet = make_book()
    w = MainWindow(Project(Folder("Project", [book])))
    w.register_editor("book", lambda item, win: FakeSheetEditor(item))
    install(w)
    install_kind_buttons(w)
    w.book, w.sheet = book, sheet
    monkeypatch.setattr(w, "status_message", lambda text, timeout_ms=5000: None)
    w.show()
    yield w
    w.setWindowModified(False)
    w.close()


def paint(graph, project, size=QSize(500, 380)):
    image = QImage(size, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    try:
        plot.render(graph, project, p, QRectF(0, 0, size.width(), size.height()))
    finally:
        p.end()
    return image


def make_graph(window, kind):
    return create_graph(window, window.book, window.sheet, selection(window.sheet, kind), kind)


@pytest.mark.parametrize("kind", KINDS)
def test_a_turned_view_changes_the_picture_and_the_default_does_not(window, kind):
    graph = make_graph(window, kind)
    base = paint(graph, window.project)
    graph.settings["view_3d"] = {"turn": 0, "tilt": 0}
    assert paint(graph, window.project) == base
    for view in VIEWS[:4]:
        graph.settings["view_3d"] = view
        assert paint(graph, window.project) != base, view
    graph.settings["view_3d"] = {"turn": 360, "tilt": 0}
    assert paint(graph, window.project) == base


@pytest.mark.parametrize("kind", KINDS)
def test_a_bad_view_value_never_stops_the_drawing(window, kind):
    graph = make_graph(window, kind)
    base = paint(graph, window.project)
    for bad in ("x", None, [1], {"turn": "a", "tilt": None}, {"turn": float("inf")}, 7):
        graph.settings["view_3d"] = bad
        assert paint(graph, window.project) == base


@pytest.mark.parametrize("kind", KINDS)
def test_the_view_survives_save_open_and_export(window, kind, tmp_path):
    graph = make_graph(window, kind)
    graph.settings["view_3d"] = {"turn": 60.0, "tilt": 15.0}
    before = paint(graph, window.project)
    path = tmp_path / f"{kind}.xyp"
    assert window.save_project(path) and window.open_project(path)
    reopened = next(n for n in iter_nodes(window.project.root) if isinstance(n, Graph))
    assert reopened.settings["view_3d"] == {"turn": 60.0, "tilt": 15.0}
    assert paint(reopened, window.project) == before
    png = tmp_path / "out.png"
    plot.export(reopened, window.project, png, "png", 96)
    turned = QImage(str(png))
    reopened.settings.pop("view_3d")
    plot.export(reopened, window.project, png, "png", 96)
    assert QImage(str(png)) != turned
    svg = tmp_path / "out.svg"
    plot.export(reopened, window.project, svg, "svg", 96)
    flat = svg.read_text(encoding="utf-8", errors="ignore")
    reopened.settings["view_3d"] = {"turn": 60.0, "tilt": 15.0}
    plot.export(reopened, window.project, svg, "svg", 96)
    assert svg.read_text(encoding="utf-8", errors="ignore") != flat


@pytest.mark.parametrize("kind", KINDS)
def test_the_floor_grid_is_on_by_default_and_can_be_hidden(window, kind):
    graph = make_graph(window, kind)
    assert plot.build_scene(graph, window.project).floor_grid is True
    with_grid = paint(graph, window.project)
    graph.settings["floor_grid_3d"] = False
    assert plot.build_scene(graph, window.project).floor_grid is False
    assert paint(graph, window.project) != with_grid
    graph.settings["floor_grid_3d"] = True
    assert paint(graph, window.project) == with_grid


def test_surface_draws_the_same_labels_in_a_turned_view(window):
    graph = make_graph(window, "surface")
    scene = plot.build_scene(graph, window.project)
    assert scene.view_3d is None
    graph.settings["view_3d"] = {"turn": 60, "tilt": 15}
    assert plot.build_scene(graph, window.project).view_3d == {"turn": 60, "tilt": 15}


# The tool

def tool_view(window, kind="scatter-3d"):
    graph = make_graph(window, kind)
    editor = window.current_editor()
    assert isinstance(editor, GraphEditor) and editor.graph is graph
    return editor


def drag(view, start, end, steps=4):
    QTest.mousePress(view, Qt.LeftButton, pos=start)
    for i in range(1, steps + 1):
        QTest.mouseMove(view, start + (end - start) * i / steps)
    QTest.mouseRelease(view, Qt.LeftButton, pos=end)


@pytest.mark.parametrize("kind", KINDS)
def test_the_command_is_on_for_3d_graphs_only(window, kind):
    command = window.commands.get("graph.rotate_3d")
    assert not command.is_enabled()
    window.open_item(window.book)
    assert not command.is_enabled()
    tool_view(window, kind)
    assert command.is_enabled()


def test_the_command_is_off_for_a_2d_graph(window):
    graph = Graph("G1", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "T", "kind": "line", "style": {}}]})
    window.project.root.children.append(graph)
    window.open_item(graph)
    assert not window.commands.get("graph.rotate_3d").is_enabled()
    assert not window.current_editor().is_3d()


def test_the_command_sets_the_tool_and_its_toolbar_button_follows(window):
    editor = tool_view(window)
    window.commands.run("graph.rotate_3d")
    assert editor.tool == "rotate_3d"
    assert window.commands.action("graph.rotate_3d").isChecked()
    window.commands.run("graph.pointer")
    assert not window.commands.action("graph.rotate_3d").isChecked()


def test_a_drag_turns_the_view_and_one_undo_restores_it(window):
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    undo = window.undo_stack
    count = undo.count()
    drag(view, start, start + QPoint(-60, -20))
    assert undo.count() == count + 1 and undo.undoText() == "Rotate 3D view"
    turn, tilt = view_3d_numbers(editor.graph.settings["view_3d"])
    # Dragging left turns the near side left. Dragging up looks from higher above.
    assert turn == pytest.approx((60 * ROTATE_DEG_PER_PX) % 360) and tilt == pytest.approx(20 * ROTATE_DEG_PER_PX)
    undo.undo()
    assert "view_3d" not in editor.graph.settings
    undo.redo()
    assert editor.graph.settings["view_3d"]["tilt"] == pytest.approx(20 * ROTATE_DEG_PER_PX)


def test_a_drag_repaints_while_the_pointer_moves(window):
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    QTest.mousePress(view, Qt.LeftButton, pos=start)
    shots = []
    for dx in (10, 30, 50):
        QTest.mouseMove(view, start + QPoint(dx, 0))
        shots.append(editor.scene.view_3d["turn"])
    QTest.mouseRelease(view, Qt.LeftButton, pos=start + QPoint(50, 0))
    assert len(set(shots)) == 3


def test_a_long_pause_in_a_drag_stays_one_undo_step(window, monkeypatch):
    import xyplane.ui.graph as graph_mod
    monkeypatch.setattr(graph_mod, "MERGE_WINDOW_S", 0.0)
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    count = window.undo_stack.count()
    drag(view, start, start + QPoint(40, 10), steps=5)
    assert window.undo_stack.count() == count + 1
    drag(view, start, start + QPoint(-40, 10), steps=5)
    assert window.undo_stack.count() == count + 2


def test_a_drag_that_ends_where_it_began_changes_nothing_visible(window):
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    drag(view, start, start + QPoint(80, 0))
    drag(view, start, start + QPoint(-80, 0), steps=2)
    # The second drag starts from the turned view, so a drag back by the same distance gives the first view again.
    assert editor.graph.settings.get("view_3d") is None or view_3d_numbers(editor.graph.settings["view_3d"]) == (0.0, 0.0)


def test_the_tilt_cannot_pass_straight_up_or_down(window):
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    drag(view, start, start + QPoint(0, 400))
    phi0 = math.degrees(Box3D(editor.scene.frame).phi0)
    assert editor.graph.settings["view_3d"]["tilt"] == pytest.approx(-89 - phi0, abs=0.01)
    editor.set_view_3d(0, 9999)
    assert editor.graph.settings["view_3d"]["tilt"] == pytest.approx(89 - phi0, abs=0.01)


def test_double_click_goes_back_to_the_default_view_in_one_undo_step(window):
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    drag(view, start, start + QPoint(50, 30))
    assert "view_3d" in editor.graph.settings
    count = window.undo_stack.count()
    QTest.mouseDClick(view, Qt.LeftButton, pos=start)
    assert "view_3d" not in editor.graph.settings
    assert window.undo_stack.count() == count + 1 and window.undo_stack.undoText() == "Reset 3D view"
    window.undo_stack.undo()
    assert editor.graph.settings["view_3d"]["turn"] != 0


def test_the_tool_does_nothing_on_a_2d_graph(window):
    graph = Graph("G1", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "T", "kind": "line", "style": {}}]})
    window.project.root.children.append(graph)
    editor = window.open_item(graph)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    count = window.undo_stack.count()
    drag(view, start, start + QPoint(40, 40))
    QTest.mouseDClick(view, Qt.LeftButton, pos=start)
    assert window.undo_stack.count() == count and "view_3d" not in graph.settings


def test_the_cursor_is_an_open_hand_for_the_tool_and_a_closed_hand_in_a_drag(window):
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    QTest.mouseMove(view, start)
    assert view.cursor().shape() == Qt.OpenHandCursor
    QTest.mousePress(view, Qt.LeftButton, pos=start)
    assert view.cursor().shape() == Qt.ClosedHandCursor
    QTest.mouseRelease(view, Qt.LeftButton, pos=start)
    assert view.cursor().shape() == Qt.OpenHandCursor


def test_the_overview_rotates_the_selected_3d_graph(qapp, monkeypatch):
    """The tool acts on the Overview's selected graph through graph_target(), as every graph tool does."""
    book, sheet = make_book()
    cols = selection(sheet, "scatter-3d")
    graph = Graph("G3", plot_settings(book, sheet, cols, "scatter-3d"))
    flat = Graph("G2", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "T", "kind": "line", "style": {}}]})
    w = MainWindow(Project(Folder("Project", [book, graph, flat, Board("Board 1")])))
    w.register_editor("book", lambda item, win: FakeSheetEditor(item))
    install(w)
    board_mod.install(w)
    w.show()
    try:
        w.set_overview(True)
        overview = w.current_editor()
        command = w.commands.get("graph.rotate_3d")
        overview.select([flat.id])
        assert not command.is_enabled()
        overview.select([graph.id])
        assert command.is_enabled()
        w.commands.run("graph.rotate_3d")
        view = overview.canvas._graph_view(graph.id)
        assert view.editor.tool == "rotate_3d"
        start = view.to_widget(view.editor.scene.frame.center()).toPoint()
        before = w.undo_stack.count()
        QTest.mousePress(overview.canvas, Qt.LeftButton, pos=start)
        QTest.mouseMove(overview.canvas, start + QPoint(20, 10))
        QTest.mouseMove(overview.canvas, start + QPoint(40, 20))
        QTest.mouseRelease(overview.canvas, Qt.LeftButton, pos=start + QPoint(40, 20))
        assert "view_3d" in graph.settings
        assert w.undo_stack.count() == before + 1 and w.undo_stack.undoText() == "Rotate 3D view"
        # Undo of the Overview follows the project stack for this edit, as it does for a change of plot type.
        assert w.active_undo_stack is w.undo_stack and w.commands.get("edit.undo").is_enabled()
        w.commands.run("edit.undo")
        assert "view_3d" not in graph.settings
        w.commands.run("edit.redo")
        assert "view_3d" in graph.settings
        # A reset by double-click in a graph view goes the same way.
        overview.undo_stack.push(QUndoCommand("Move"))
        assert w.active_undo_stack is overview.undo_stack
        assert view.editor.reset_view_3d()
        assert w.active_undo_stack is w.undo_stack
        w.commands.run("edit.undo")
        assert "view_3d" in graph.settings
    finally:
        w.setWindowModified(False)
        w.close()


# Properties

@pytest.mark.parametrize("kind", KINDS)
def test_properties_view_rows_set_the_view_and_reset_it(window, kind):
    editor = tool_view(window, kind)
    editor.select(("frame",))
    name = {"surface": "3D Surface", "scatter-3d": "3D Scatter", "bars-3d": "3D Bars", "trajectory-3d": "3D Trajectory",
            "vector-3d": "3D Vector", "waterfall-3d": "3D Waterfall"}[kind]
    assert name in editor.properties.section_names()
    editor.properties.show_section(name)
    section = editor.properties.section(name)
    undo = window.undo_stack
    count = undo.count()
    section.field("Turn").setValue(60.0)
    assert editor.graph.settings["view_3d"]["turn"] == 60.0
    section.field("Tilt").setValue(15.0)
    assert editor.graph.settings["view_3d"] == {"turn": 60.0, "tilt": 15.0}
    undo.undo()
    undo.undo()
    assert "view_3d" not in editor.graph.settings and undo.count() >= count
    undo.redo()
    undo.redo()
    assert editor.graph.settings["view_3d"] == {"turn": 60.0, "tilt": 15.0}
    count = undo.count()
    buttons = [b for b in section.findChildren(QWidget) if getattr(b, "text", None) and b.text() == "Reset view"]
    assert len(buttons) == 1
    buttons[0].click()
    assert "view_3d" not in editor.graph.settings
    assert undo.count() == count + 1
    undo.undo()
    assert editor.graph.settings["view_3d"] == {"turn": 60.0, "tilt": 15.0}


@pytest.mark.parametrize("kind", ("surface", "bars-3d"))
def test_the_floor_grid_check_hides_the_grid_in_one_undo_step(window, kind):
    editor = tool_view(window, kind)
    editor.select(("frame",))
    name = {"surface": "3D Surface", "bars-3d": "3D Bars"}[kind]
    editor.properties.show_section(name)
    box = editor.properties.section(name).field("Floor grid")
    assert box.isChecked()
    count = window.undo_stack.count()
    box.click()
    assert editor.graph.settings["floor_grid_3d"] is False and window.undo_stack.count() == count + 1
    window.undo_stack.undo()
    assert "floor_grid_3d" not in editor.graph.settings


def test_properties_rows_follow_a_drag(window):
    editor = tool_view(window)
    editor.select(("frame",))
    editor.properties.show_section("3D Scatter")
    editor.set_view_3d(30.0, -5.0)
    editor.properties.refresh()
    section = editor.properties.section("3D Scatter")
    assert section.field("Turn").value() == pytest.approx(30.0) and section.field("Tilt").value() == pytest.approx(-5.0)


def test_a_2d_graph_has_no_view_section(window):
    graph = Graph("G1", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "T", "kind": "line", "style": {}}]})
    window.project.root.children.append(graph)
    editor = window.open_item(graph)
    editor.select(("frame",))
    assert not any("3D" in n for n in editor.properties.section_names())


def test_settings_document_the_key_and_the_kinds():
    assert set(st.KINDS_3D) == set(KINDS)


def test_a_view_value_that_is_not_a_dict_is_replaced_by_a_properties_edit(window):
    editor = tool_view(window)
    editor.graph.settings["view_3d"] = [1, 2]
    editor.select(("frame",))
    editor.properties.show_section("3D Scatter")
    section = editor.properties.section("3D Scatter")
    section.field("Turn").setValue(40.0)
    assert editor.graph.settings["view_3d"] == {"turn": 40.0, "tilt": 0.0}
    editor.graph.settings["view_3d"] = "bad"
    section.field("Tilt").setValue(10.0)
    assert editor.graph.settings["view_3d"] == {"turn": 0.0, "tilt": 10.0}


def test_the_tilt_field_and_the_drag_share_the_reachable_range(window):
    editor = tool_view(window)
    low, high = editor.tilt_limits()
    assert (low, high) == pytest.approx((-89 - math.degrees(Box3D(editor.scene.frame).phi0),
                                         89 - math.degrees(Box3D(editor.scene.frame).phi0)))
    editor.select(("frame",))
    editor.properties.show_section("3D Scatter")
    field = editor.properties.section("3D Scatter").field("Tilt")
    assert field._min == pytest.approx(low, abs=0.1) and field._max == pytest.approx(high, abs=0.1)
    field.setValue(field._max)
    assert editor.graph.settings["view_3d"]["tilt"] <= high + 1e-9
    # A stored tilt beyond the limit does not make the first moves of a drag do nothing.
    editor.graph.settings["view_3d"] = {"turn": 0, "tilt": 500}
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    QTest.mousePress(view, Qt.LeftButton, pos=start)
    QTest.mouseMove(view, start + QPoint(0, 10))
    QTest.mouseRelease(view, Qt.LeftButton, pos=start + QPoint(0, 10))
    assert editor.graph.settings["view_3d"]["tilt"] == pytest.approx(high - 10 * ROTATE_DEG_PER_PX, abs=0.01)


def test_two_drags_never_merge_even_on_views_of_the_same_graph(window):
    editor = tool_view(window)
    second = GraphEditor(editor.graph, window)
    second.resize(700, 500)
    second.show()
    try:
        count = window.undo_stack.count()
        for ed in (editor, second, editor):
            ed.set_tool("rotate_3d")
            view = ed.view
            start = QPoint(view.width() // 2, view.height() // 2)
            drag(view, start, start + QPoint(30, 10))
        assert window.undo_stack.count() == count + 3
    finally:
        second.deleteLater()


def test_a_change_of_plot_type_turns_the_command_and_the_tool_off(window):
    editor = tool_view(window)
    command = window.commands.get("graph.rotate_3d")
    window.commands.run("graph.rotate_3d")
    assert command.is_enabled() and editor.tool == "rotate_3d"
    spec = dict(editor.graph.settings["stat_plot"])
    assert editor.edit("Change plot type", lambda s: s.pop("stat_plot"))
    assert not command.is_enabled() and editor.tool == "pointer"
    assert not window.commands.action("graph.rotate_3d").isChecked()
    assert editor.view.cursor().shape() == Qt.ArrowCursor
    window.undo_stack.undo()
    assert command.is_enabled() and editor.graph.settings["stat_plot"] == spec
    editor.edit("Change plot type", lambda s: s["stat_plot"].update(kind="bars-3d"))
    assert command.is_enabled()


def test_a_drag_stops_when_the_graph_stops_being_3d(window):
    editor = tool_view(window)
    editor.set_tool("rotate_3d")
    view = editor.view
    start = QPoint(view.width() // 2, view.height() // 2)
    QTest.mousePress(view, Qt.LeftButton, pos=start)
    QTest.mouseMove(view, start + QPoint(10, 0))
    assert "view_3d" in editor.graph.settings
    editor.edit("Change plot type", lambda s: s.pop("stat_plot"))
    count = window.undo_stack.count()
    QTest.mouseMove(view, start + QPoint(40, 0))
    QTest.mouseRelease(view, Qt.LeftButton, pos=start + QPoint(40, 0))
    assert view._drag is None and window.undo_stack.count() == count
    assert view.cursor().shape() == Qt.ArrowCursor


# The default labels

def old_labels(frame):
    """The tick labels and titles of the old fixed view: (x, y, anchor) in drawing order."""
    project = old_projection(frame)
    out = []
    for i, (a, b) in enumerate(((1, 0), (0, 1))):
        u0, v0 = (0, 0) if i == 0 else (1, 0)
        for frac in (0, 0.5, 1):
            px, py = project(u0 + a * frac, v0 + b * frac, 0)
            out.append((px + (5 if b else 0), py + (0 if b else 4), "ml" if b else "tc"))
        px, py = project(u0 + a * 0.5, v0 + b * 0.5, 0)
        out.append((px + (18 if b else 0), py + (12 if b else 17), "tc"))
    for frac in (0, 0.5, 1):
        px, py = project(0, 0, frac)
        out.append((px - 5, py, "mr"))
    px, py = project(0, 0, 1)
    out.append((px - 5, py - 14, "bl"))
    return out


DEFAULT_FRAMES = FRAMES + (QRectF(0, 0, 520, 180), QRectF(0, 0, 200, 600), QRectF(7, 9, 100, 400), QRectF(0, 0, 600, 100))


@pytest.mark.parametrize("frame", DEFAULT_FRAMES)
def test_the_default_labels_are_the_old_ones_at_every_frame_ratio(frame):
    """Only the corner ticks move: the low X tick off the axis corner, and the X and Y ticks that meet at X high,
    Y low apart along their edges."""
    box = Box3D(frame)
    got = []
    for label in box.labels:
        x, y = box.project(*label.point)
        got.append((x + label.dx, y + label.dy, label.anchor))
    expected = old_labels(frame)
    moved = (0, 2, 4)
    same = [i for i in range(len(expected)) if i not in moved]
    assert [got[i][2] for i in same] == [expected[i][2] for i in same]
    assert np.allclose([got[i][:2] for i in same], [expected[i][:2] for i in same], atol=1e-9)
    assert got[0][2] == "tl" and got[0][0] > expected[0][0]
    for i in (2, 4):
        assert 0 < math.dist(got[i][:2], expected[i][:2]) <= 6 + 1e-9
    assert box.corner == (0, 0) and box.y_edge == ((0, 0, 0), (0, 1, 0))


# The faces of a bar

OLD_FACES = [(0, -1, 0), (1, 0, 0), (0, 0, 1)]


def test_the_default_view_shows_the_old_three_faces_with_the_old_shades():
    for frame in DEFAULT_FRAMES:
        faces = three_d.visible_normals(Box3D(frame))
        assert faces == OLD_FACES
        assert [three_d.FACE_SHADE[f] for f in faces] == [112, 135, 100]


@pytest.mark.parametrize("view", ({"turn": 0}, {"turn": 90}, {"turn": 180}, {"turn": 270}, {"turn": 45, "tilt": -20},
                                  {"turn": 180, "tilt": -30}, {"turn": 300, "tilt": 60}, {"tilt": -60}))
@pytest.mark.parametrize("frame", FRAMES[:3])
def test_a_bar_shows_the_faces_that_look_toward_the_camera(frame, view):
    box = Box3D(frame, view)
    faces = three_d.visible_normals(box)
    middle = box.depth(0.5, 0.5, 0.5)
    assert len(faces) == 3 and sorted(i for f in faces for i, n in enumerate(f) if n) == [0, 1, 2]
    for normal in faces:
        # The outward normal points to the camera: the depth shrinks along it.
        assert box.depth(*(0.5 + n for n in normal)) < middle
        # And the opposite face is hidden.
        assert box.depth(*(0.5 - n for n in normal)) > middle


def test_the_faces_follow_the_turn_and_the_tilt():
    frame = FRAMES[0]
    assert three_d.visible_normals(Box3D(frame, {"turn": 180}))[:2] == [(0, 1, 0), (-1, 0, 0)]
    assert three_d.visible_normals(Box3D(frame, {"tilt": -60}))[2] == (0, 0, -1)
    assert three_d.visible_normals(Box3D(frame, {"tilt": 20}))[2] == (0, 0, 1)
    quarter = three_d.visible_normals(Box3D(frame, {"turn": 90}))
    assert quarter[0] != (0, -1, 0) or quarter[1] != (1, 0, 0)


def test_bar_face_corners_lie_on_the_face():
    box = (0, 2, 10, 14, -1, 5)
    assert all(c[0] == 2 for c in three_d.bar_face((1, 0, 0), *box))
    assert all(c[1] == 10 for c in three_d.bar_face((0, -1, 0), *box))
    assert all(c[2] == -1 for c in three_d.bar_face((0, 0, -1), *box))


def test_a_tall_bar_far_behind_is_painted_before_a_short_bar_in_front(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    cols = [Column(n, np.array(v), role=r) for n, v, r in
            (("a", [1.0, 1.0], "X"), ("b", [1.0, 2.0], "Y"), ("c", [1.0, 1000.0], "Z"))]
    data = kinds.get("bars-3d").prepare({"options": {}}, cols)
    scene = SimpleNamespace(frame=QRectF(0, 0, 400, 300), statistical=data, eff=st.effective({}))
    order = []
    real = three_d.bar_face
    monkeypatch.setattr(three_d, "bar_face", lambda normal, x0, x1, y0, y1, z0, z1: (
        order.append(round((y0 + y1) / 2)), real(normal, x0, x1, y0, y1, z0, z1))[1])
    three_d._draw_bars(MagicMock(), scene, data.geometry)
    # Three faces for each bar; the far bar (Y = 2) comes first.
    assert order == [2, 2, 2, 1, 1, 1]
