"""Graphs with several Y axes or frames: Double Y, Multiple Y Axes, Panels, Stacked Panels, Offset Lines,
Waterfall, Marginal Plot (xyplane.plot.layout) and the registered Parallel Plot."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xyplane import plot, xypfile
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import kinds
from xyplane.plot import layout as lay
from xyplane.plot import settings as st
from xyplane.plot import statistical
from xyplane.ui import board, graph, picker, sheet
from xyplane.ui.mainwindow import MainWindow, iter_nodes

X = np.linspace(0.0, 10.0, 40)
KINDS = ("double-y", "multi-y", "panels", "stacked-panels", "offset-lines", "waterfall", "marginal", "parallel")


@pytest.fixture(scope="session", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def make_book():
    sheet_ = Sheet("Sheet1", [
        Column("A", X, role="X"),
        Column("B", 5 + 3 * np.sin(X)),
        Column("C", 1000 * np.exp(-X / 4)),
        Column("D", 0.02 * X ** 2),
        Column("E", np.cos(X) * 40 + 50),
    ])
    return Book("Book1", [sheet_]), sheet_


def columns(sheet_, names):
    return [next(c for c in sheet_.columns if c.name == n) for n in names]


def made(kind, names):
    book, sheet_ = make_book()
    project = Project(Folder("Project", [book]))
    graph_ = Graph("G", picker.plot_settings(book, sheet_, columns(sheet_, names), kind))
    return plot.build_scene(graph_, project), graph_, project


def image_of(graph_, project, size=(500, 380)):
    image = QImage(size[0], size[1], QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    plot.render(graph_, project, p, QRectF(0, 0, *size))
    p.end()
    return image


def dark_pixels(image):
    return int(np.count_nonzero((np.frombuffer(image.constBits(), np.uint8).reshape(-1, 4)[:, :3] < 200).any(axis=1)))


# Axis names and the layout geometry

def test_axis_names():
    assert st.split_axis("x") == (0, "x")
    assert st.split_axis("y3") == (2, "y")
    assert st.split_axis("top2") == (1, "top")
    assert st.axis_name("right", 0) == "right"
    assert st.axis_name("y", 2) == "y3"
    assert st.axis_label("y") == "Y axis"
    assert st.axis_label("y2") == "Y axis 2"


def test_panel_grid_values():
    frame = QRectF(100.0, 50.0, 400.0, 300.0)
    mm = st.PT_PER_MM
    frames = lay.layer_frames({"kind": "panels", "gap_mm": 10.0}, 4, frame)
    gap = 10.0 * mm
    assert lay.grid_shape({"kind": "panels"}, 4) == (2, 2)
    assert frames[0] == QRectF(100.0, 50.0, (400.0 - gap) / 2, (300.0 - gap) / 2)
    assert frames[1].left() == pytest.approx(frames[0].right() + gap)
    assert frames[2].top() == pytest.approx(frames[0].bottom() + gap)
    assert frames[3].right() == pytest.approx(frame.right())
    assert frames[3].bottom() == pytest.approx(frame.bottom())
    three = lay.layer_frames({"kind": "panels", "cols": 1}, 3, frame)
    assert [round(f.width()) for f in three] == [400, 400, 400]


def test_stacked_panels_touch_and_share_the_width():
    frame = QRectF(100.0, 50.0, 400.0, 300.0)
    frames = lay.layer_frames({"kind": "stacked-panels"}, 3, frame)
    assert all(f.left() == 100.0 and f.width() == 400.0 for f in frames)
    assert frames[0].bottom() == pytest.approx(frames[1].top())
    assert frames[2].bottom() == pytest.approx(frame.bottom())
    assert sum(f.height() for f in frames) == pytest.approx(300.0)
    spaced = lay.layer_frames({"kind": "stacked-panels", "gap_mm": 5.0}, 2, frame)
    assert spaced[1].top() - spaced[0].bottom() == pytest.approx(5.0 * st.PT_PER_MM)


def test_marginal_frames():
    frame = QRectF(0.0, 0.0, 400.0, 300.0)
    main, top, right = lay.layer_frames({"kind": "marginal", "ratio": 0.25, "gap_mm": 0.0}, 3, frame)
    assert top.height() == pytest.approx(75.0) and right.width() == pytest.approx(100.0)
    assert main.left() == top.left() and main.width() == top.width()
    assert main.top() == pytest.approx(top.bottom())
    assert right.left() == pytest.approx(main.right()) and right.top() == main.top() and right.height() == main.height()
    assert right.right() == pytest.approx(frame.right()) and main.bottom() == pytest.approx(frame.bottom())


def test_offset_steps_and_histogram():
    assert lay.offset_steps({"kind": "offset-lines"}, 10.0, 2.0) == (0.0, 2.2)
    x_step, y_step = lay.offset_steps({"kind": "waterfall"}, 10.0, 2.0)
    assert (x_step, y_step) == (0.5, 0.3)
    assert lay.offset_steps({"kind": "waterfall", "x_offset": 1.5, "y_offset": -2}, 10.0, 2.0) == (1.5, -2.0)
    centers, counts = lay.histogram(np.array([1.0, 1.5, 2.0, 9.0, np.nan]), 4)
    assert counts.tolist() == [3.0, 0.0, 0.0, 1.0]
    assert centers[0] == pytest.approx(2.0) and len(centers) == 4
    assert lay.histogram(np.array([np.nan]), 4)[0].size == 0


# Scenes

def test_double_y_has_a_second_axis_in_the_series_color():
    scene, graph_, _ = made("double-y", "ABC")
    assert [s["layer"] for s in graph_.settings["series"]] == [0, 1]
    assert list(scene.axes) == ["x", "y", "top", "right", "y2"]
    y, y2 = scene.axes["y"], scene.axes["y2"]
    assert y2.side == "right" and y2.offset == 0.0 and y2.layer == 1 and y2.frame == scene.frame
    assert (y.lo, y.hi) != (y2.lo, y2.hi)
    assert y2.color == scene.series[1].style["color"]
    assert not scene.axes["right"].show_line
    # The second series is placed with the second axis: its largest value is near the top of the frame.
    assert scene.series[1].py.min() == pytest.approx(float(y2.pos(1000.0)), abs=1.0)
    assert scene.series[1].layer == 1


def test_multiple_y_axes_stand_side_by_side_outside_the_frame():
    scene, graph_, _ = made("multi-y", "ABCD")
    assert [name for name in scene.axes if name.startswith("y")] == ["y", "y2", "y3"]
    y2, y3 = scene.axes["y2"], scene.axes["y3"]
    assert y2.offset == 0.0 and y3.offset > 0.0
    assert y3.bounds.left() > y2.bounds.right() - 1.0
    assert graph_.settings["page"]["width_mm"] > st.DEFAULTS["page"]["width_mm"]
    assert graph_.settings["layers"][2]["y_tick_dir"] == "out"
    assert st.axis_label("y3") == "Y axis 3"


def test_panels_have_their_own_axes():
    scene, _, _ = made("panels", "ABCD")
    assert {"x2", "y2", "x3", "y3", "top2", "right2"} <= set(scene.axes)
    assert not scene.axes["top2"].selectable and scene.axes["y3"].selectable
    assert len({ax.frame.topLeft().toTuple() for name, ax in scene.axes.items() if name.startswith("y")}) == 3
    assert scene.axes["y2"].link == "" and scene.axes["x2"].link == ""
    assert scene.axes["y2"].title == "C"
    assert not scene.legend


def test_stacked_panels_share_x_and_show_it_once():
    scene, _, _ = made("stacked-panels", "ABCD")
    x, x2, x3 = scene.axes["x"], scene.axes["x2"], scene.axes["x3"]
    assert x2.link == "x" and x3.link == "x"
    assert (x2.lo, x2.hi) == (x.lo, x.hi) == (x3.lo, x3.hi)
    assert [ax.show_labels for ax in (x, x2, x3)] == [False, False, True]
    assert [ax.title for ax in (x, x2, x3)] == ["", "", "A"]
    assert scene.axes["y2"].trim_top and not scene.axes["y"].trim_top


def test_offset_lines_shift_series_and_keep_the_data_values():
    scene, graph_, project = made("offset-lines", "ABCD")
    step = scene.series[1].shift[1]
    assert step > 0 and scene.series[0].shift == (0.0, 0.0)
    assert scene.series[2].shift == pytest.approx((0.0, 2 * step))
    graph_.settings["layout"]["y_offset"] = 100.0
    scene2 = plot.build_scene(graph_, project)
    assert scene2.series[1].shift == (0.0, 100.0)
    assert scene2.series[1].data.y[0] == pytest.approx(1000.0 + 100.0)
    ss = scene2.series[1]
    hit = scene2.nearest_point(QPointF(ss.px[0], ss.py[0]))
    assert hit.series_index == 1 and hit.y == pytest.approx(1000.0)


def test_waterfall_shifts_x_too_and_hides_what_is_behind():
    scene, _, _ = made("waterfall", "ABCD")
    assert scene.series[1].shift[0] > 0 and scene.series[1].shift[1] > 0
    assert all(ss.cover == "#FFFFFF" for ss in scene.series)


def test_marginal_makes_two_histograms_from_the_first_series():
    scene, graph_, project = made("marginal", "AB")
    assert len(graph_.settings["series"]) == 1
    assert [ss.layer for ss in scene.series] == [0, 1, 2]
    assert scene.series[1].kind == "column" and scene.series[2].kind == "bar"
    assert scene.series[1].data.y.sum() == len(X) == scene.series[2].data.y.sum()
    assert scene.axes["x2"].link == "x" and scene.axes["y3"].link == "y"
    assert (scene.axes["x2"].lo, scene.axes["x2"].hi) == (scene.axes["x"].lo, scene.axes["x"].hi)
    assert scene.axes["y2"].lo == 0.0
    graph_.settings["layout"]["bins"] = 5
    assert len(plot.build_scene(graph_, project).series[1].data.x) == 5


def test_pan_axes_follow_the_frame_under_the_pointer():
    scene, _, _ = made("double-y", "ABC")
    assert scene.pan_axes(scene.frame.center()) == [("x", "x"), ("y", "y"), ("y2", "y2")]
    stacked, _, _ = made("stacked-panels", "ABC")
    second = stacked.axes["y2"].frame.center()
    assert stacked.pan_axes(second) == [("x", "x2"), ("y2", "y2")]
    assert stacked.pan_axes(QPointF(1.0, 1.0)) == []


# What does not change

def test_ordinary_graph_has_one_frame_and_ignores_other_layers():
    book, sheet_ = make_book()
    project = Project(Folder("Project", [book]))
    series = picker.plot_settings(book, sheet_, columns(sheet_, "AB"), "line+symbol")
    plain = Graph("P", dict(series))
    scene = plot.build_scene(plain, project)
    assert list(scene.axes) == ["x", "y", "top", "right"] and scene.layers == [] and scene.layout is None
    assert [ax.frame for ax in scene.axes.values()] == [scene.frame] * 4
    # Without a layout, a series on another layer and extra layers change nothing.
    extra = {"series": [dict(s) for s in series["series"]] + [dict(series["series"][0], layer=1)],
             "layers": [{}, {"y_range": [0, 1]}]}
    assert image_of(Graph("E", extra), project).constBits().tobytes() == image_of(plain, project).constBits().tobytes()


def test_format_copy_keeps_the_extra_axes():
    _, graph_, _ = made("multi-y", "ABCD")
    graph_.settings["layers"][1]["y_minor"] = 3
    fmt = st.extract_format(graph_.settings, "style")
    assert fmt["axes"]["y2"] == {"minor": 3}
    other = {"series": [], "layers": [{}]}
    st.apply_format(other, fmt)
    assert other["layers"][1]["y_minor"] == 3


# Every kind is created, drawn and saved

@pytest.mark.parametrize("kind", KINDS)
def test_kind_draws_and_survives_a_file(kind, tmp_path):
    names = "ABCDE" if kind == "parallel" else "AB" if kind == "marginal" else "ABCD"
    book, sheet_ = make_book()
    project = Project(Folder("Project", [book]))
    graph_ = Graph("G", picker.plot_settings(book, sheet_, columns(sheet_, names), kind))
    project.root.children.append(graph_)
    before = image_of(graph_, project)
    assert dark_pixels(before) > 500
    path = tmp_path / "p.xyp"
    xypfile.save(project, path)
    loaded = xypfile.load(path)
    again = next(n for n in iter_nodes(loaded.root) if isinstance(n, Graph))
    assert again.settings == graph_.settings
    assert image_of(again, loaded).constBits().tobytes() == before.constBits().tobytes()


@pytest.mark.parametrize("kind", KINDS)
def test_kind_tile_is_on_and_needs_columns(kind):
    ptype = next(t for t in picker.PLOT_TYPES if t.kind == kind)
    assert ptype.implemented
    book, sheet_ = make_book()
    assert picker.unavailable_reason(ptype, columns(sheet_, "AB" if kind in ("marginal",) else "ABCDE")) == ""
    if kind != "marginal":
        assert picker.unavailable_reason(ptype, columns(sheet_, "AB")) != ""


@pytest.mark.parametrize("kind", ("double-y", "panels", "waterfall", "parallel", "marginal"))
def test_export_formats_work(kind, tmp_path):
    book, sheet_ = make_book()
    project = Project(Folder("Project", [book]))
    names = "ABCDE" if kind == "parallel" else "AB" if kind == "marginal" else "ABC"
    graph_ = Graph("G", picker.plot_settings(book, sheet_, columns(sheet_, names), kind))
    for fmt in ("png", "pdf", "svg"):
        path = tmp_path / f"g.{fmt}"
        plot.export(graph_, project, str(path), fmt, 96)
        assert path.stat().st_size > 200


# Parallel Plot values and text

def parallel_columns():
    return [Column("P", np.array([1.0, 2.0, np.nan, 4.0, 5.0]), long_name="Pressure", unit="Pa"),
            Column("Q", np.array([10.0, 20.0, 30.0, 40.0, 50.0])),
            Column("R", np.array([0.5, np.nan, 1.5, 2.5, 3.5])),
            Column("S", np.array([7.0, 8.0, 9.0, 10.0, 11.0]))]


def test_parallel_drops_incomplete_rows_and_ranges_cover_the_data():
    from xyplane.plot import kinds
    names, table, ranges = kinds.get("parallel").prepare({"options": {}}, parallel_columns()).geometry
    assert table.tolist() == [[1.0, 10.0, 0.5, 7.0], [4.0, 40.0, 2.5, 10.0], [5.0, 50.0, 3.5, 11.0]]
    assert names == ["Pressure (Pa)", "Q", "R", "S"]
    for k, (lo, hi) in enumerate(ranges):
        assert lo <= table[:, k].min() and hi >= table[:, k].max() and hi > lo
    with pytest.raises(ValueError, match="No complete rows"):
        kinds.get("parallel").prepare({"options": {}}, [Column(n, np.array([np.nan]), role="Y") for n in "abc"])
    with pytest.raises(ValueError, match="three numeric"):
        kinds.get("parallel").prepare({"options": {}}, parallel_columns()[:2])


def test_parallel_takes_at_most_twelve_numeric_columns():
    from xyplane.plot import kinds
    many = [Column(f"C{i}", np.arange(5.0) + i, role="Y") for i in range(15)]
    label = Column("L", np.array(list("abcde")), role="Label")
    picked = kinds.get("parallel").inputs([label] + many)
    assert [c.name for c in picked] == [f"C{i}" for i in range(12)]
    assert kinds.get("parallel").inputs(many[:2]) == []


def test_parallel_follows_the_text_settings_and_the_design_line_widths(monkeypatch):
    from unittest.mock import MagicMock
    from xyplane.plot.kinds import parallel
    book, sheet_ = make_book()
    settings = picker.plot_settings(book, sheet_, columns(sheet_, "ABCDE"), "parallel")
    settings["text"] = {"family": "Arial", "tick_pt": 11.0, "title_pt": 13.0, "color": "#112233"}
    scene = plot.build_scene(Graph("G", settings), Project(Folder("Project", [book])))
    seen = []
    real = parallel.TextItem
    monkeypatch.setattr(parallel, "TextItem", lambda *a, **k: seen.append((a[3], k.get("family"), k.get("color")))
                        or real(*a, **k))
    p = MagicMock()
    parallel.draw(p, scene, scene.statistical.geometry)
    assert {pt for pt, _, _ in seen} == {11.0, 13.0}
    assert {color for _, _, color in seen} == {"#112233", parallel.NOTE_COLOR}
    widths = [c.args[0].widthF() for c in p.mock_calls if c[0] == "setPen" and hasattr(c.args[0], "widthF")]
    assert widths[0] == parallel.LINE_WIDTH == 0.5
    assert scene.eff["frame"]["line_width"] in widths


def parallel_text(title_pt=14.0, tick_pt=12.0):
    return {"family": "Arial", "title_pt": title_pt, "tick_pt": tick_pt}


def test_parallel_title_shrinks_to_the_tick_size_before_it_is_cut():
    from xyplane.plot.kinds import parallel
    from xyplane.plot.render import text_size
    page = QRectF(0, 0, 700, 500)
    xs = [100.0 + k * 90.0 for k in range(5)]
    name = "Pressure (Pa)"
    text = parallel_text()
    inner = 90.0 - parallel.TITLE_SPACE
    assert text_size(name, 14.0, "Arial")[0] > inner >= text_size(name, 12.0, "Arial")[0]
    assert parallel.title_fit(name, 2, 5, xs, page, text) == (name, 12.0, xs[2], "bc")
    assert parallel.title_fit("Q", 2, 5, xs, page, text)[1] == 14.0
    cut, pt, _, _ = parallel.title_fit("A very long title of a column", 2, 5, xs, page, text)
    assert pt == 12.0 and cut.endswith("…") and text_size(cut, pt, "Arial")[0] <= inner


def test_parallel_end_titles_may_pass_the_frame_but_stay_in_the_page():
    from xyplane.plot.kinds import parallel
    from xyplane.plot.render import text_size
    page = QRectF(0, 0, 700, 500)
    xs = [120.0 + k * 90.0 for k in range(5)]
    text = parallel_text()
    name = "Pressure at inlet (Pa)"
    for k, anchor in ((0, "br"), (4, "bl")):
        shown, pt, x, got = parallel.title_fit(name, k, 5, xs, page, text)
        assert got == anchor and shown == name and pt == 12.0
        w = text_size(shown, pt, "Arial")[0]
        left, right = (x - w, x) if anchor == "br" else (x, x + w)
        assert left >= page.left() and right <= page.right()
    assert parallel.title_fit(name, 2, 5, xs, page, text)[0].endswith("…")


# Editing in the graph tab

@pytest.fixture
def window(qapp):
    book, sheet_ = make_book()
    project = Project(Folder("Project", [book]))
    w = MainWindow(project)
    for mod in (graph, sheet, board):
        mod.install(w)
    w.resize(1280, 800)
    w.show()
    qapp.processEvents()
    yield w, next(n for n in iter_nodes(w.project.root) if isinstance(n, Book))
    w.setWindowModified(False)
    w.close()


def open_kind(window_, kind, names):
    w, book = window_
    g = graph.create_graph(w, book, book.sheets[0], columns(book.sheets[0], names), kind)
    return g, w.open_item(g)


def test_selection_lists_the_new_axes_and_properties_follow(window):
    g, ed = open_kind(window, "multi-y", "ABCD")
    labels = [name for name, _ in ed.targets()]
    assert {"Y axis", "Y axis 2", "Y axis 3"} <= set(labels)
    assert [t for _, t in ed.targets() if t[0] == "axis"].count(("axis", "y3")) == 1
    ed.select(("axis", "y2"))
    props = ed.properties
    assert props.section_names() == ["Scale", "Title", "Ticks", "Labels", "Grid"]
    # The From and To fields of the Scale section write the options of layer 2.
    props.section("Scale").rows[0][1].setValue(0.0)
    props.section("Scale").rows[1][1].setValue(2000.0)
    assert g.settings["layers"][1]["y_range"] == [0.0, 2000.0]
    assert ed.scene.axes["y2"].hi == 2000.0
    assert ed.scene.axes["y"].hi != 2000.0
    ed.select(("axis", "y3"))
    assert props._path_text() == "Layer 3"


def test_layout_section_edits_are_one_undo_step_each(window):
    w, _ = window
    g, ed = open_kind(window, "panels", "ABCD")
    ed.select(("frame",))
    ed.properties.show_section("Layout")
    steps = w.undo_stack.count()
    assert ed.set_value(("layout", "cols"), 1, "Change panel columns")
    assert w.undo_stack.count() == steps + 1
    assert len({round(ss.frame.top()) for ss in ed.scene.series}) == 3
    w.undo_stack.undo()
    assert "cols" not in g.settings["layout"]


def test_pan_moves_every_axis_of_the_frame_and_rescale_resets(window):
    w, _ = window
    g, ed = open_kind(window, "double-y", "ABC")
    ed.set_tool("pan_scale")
    ss = ed.scene.series[0]
    start = QPointF(ss.px[10], ss.py[10])
    end = start + QPointF(0, 40)
    before = {n: (a.lo, a.hi) for n, a in ed.scene.axes.items()}
    QTest.mousePress(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(start).toPoint())
    QTest.mouseMove(ed.view, ed.view.to_widget(end).toPoint())
    QTest.mouseRelease(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(end).toPoint())
    assert g.settings["layers"][0]["y_range"] and g.settings["layers"][1]["y_range"]
    assert ed.scene.axes["y"].lo != before["y"][0] and ed.scene.axes["y2"].lo != before["y2"][0]
    assert ed.scene.axes["x"].lo == before["x"][0]
    ed.rescale("y")
    assert "y_range" not in g.settings["layers"][0] and "y_range" not in g.settings["layers"][1]


def test_stacked_pan_writes_the_shared_x_range_once(window):
    g, ed = open_kind(window, "stacked-panels", "ABC")
    ed.set_tool("pan_scale")
    ss = ed.scene.series[1]
    start = QPointF(ss.px[10], ss.py[10])
    end = start + QPointF(30, 0)
    QTest.mousePress(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(start).toPoint())
    QTest.mouseMove(ed.view, ed.view.to_widget(end).toPoint())
    QTest.mouseRelease(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(end).toPoint())
    assert "x_range" in g.settings["layers"][0]
    assert "x_range" not in g.settings["layers"][1]
    assert ed.scene.axes["x"].lo == ed.scene.axes["x2"].lo


def test_series_data_chooses_the_y_axis(window):
    g, ed = open_kind(window, "double-y", "ABC")
    ed.select(("series", 1))
    ed.properties.show_section("Data")
    assert ed.set_value(("series", 1, "layer"), 0, "Change y axis of series")
    scene = ed.scene
    assert "y2" not in scene.axes and scene.series[1].layer == 0


def test_converting_between_kinds_from_properties_is_one_undo_step(window):
    w, _ = window
    g, ed = open_kind(window, "line+symbol", "ABC")
    ed.select(("series", 0))
    ptype = next(t for t in picker.PLOT_TYPES if t.kind == "double-y")
    steps = w.undo_stack.count()
    assert ed.properties._convert_series_plot(0, ptype)
    assert g.settings["layout"]["kind"] == "double-y" and w.undo_stack.count() == steps + 1
    assert "y2" in ed.scene.axes
    w.undo_stack.undo()
    assert "layout" not in g.settings and "y2" not in ed.scene.axes


# The hidden axis of Double Y

def test_double_y_hidden_right_axis_is_not_selectable_and_the_second_axis_takes_the_click():
    scene, graph_, _ = made("double-y", "ABC")
    assert not scene.axes["right"].selectable
    assert scene.axes["right"].bounds.intersects(scene.axes["y2"].bounds)
    assert scene.hit_test(QPointF(scene.frame.right(), scene.frame.center().y())) == ("axis", "y2")
    graph_.settings["layers"][0]["right_line"] = True
    shown = plot.build_scene(graph_, made("double-y", "ABC")[2])
    assert shown.axes["right"].selectable


# Format copy

def test_copy_format_all_keeps_range_scale_and_step_of_the_extra_axes():
    _, graph_, _ = made("double-y", "ABC")
    graph_.settings["layers"][1].update(y_range=[0, 500], y_scale="log10", y_step=100)
    assert st.extract_format(graph_.settings, "style")["axes"].get("y2", {}) == {}
    fmt = st.extract_format(graph_.settings, "all")
    assert fmt["axes"]["y2"] == {"range": [0, 500], "scale": "log10", "step": 100}
    other = {"series": [], "layers": [{}]}
    st.apply_format(other, fmt)
    assert other["layers"][1]["y_range"] == [0, 500] and other["layers"][1]["y_scale"] == "log10"
    assert other["layers"][1]["y_step"] == 100


def test_copy_format_all_keeps_the_range_of_a_panel_x_axis():
    _, graph_, _ = made("panels", "ABC")
    graph_.settings["layers"][1]["x_range"] = [2, 4]
    fmt = st.extract_format(graph_.settings, "all")
    assert fmt["axes"]["x2"] == {"range": [2, 4]}


# Overlays in data units

def red_rows(image):
    bits = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)
    # The overlay color is one no series uses.
    mask = (bits[:, :, 2] == 254) & (bits[:, :, 1] == 1) & (bits[:, :, 0] == 253)
    return np.flatnonzero(mask.any(axis=1))


def overlay_image(scene, overlay):
    size = (int(scene.page_w), int(scene.page_h))
    image = QImage(size[0], size[1], QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    plot.draw_scene(scene, p, QRectF(0, 0, *size), [overlay])
    p.end()
    return image


def test_overlay_uses_the_axes_of_the_input_series_layer():
    scene, _, _ = made("double-y", "ABC")
    line = {"x": [1.0, 9.0], "y": [500.0, 500.0], "color": "#FE01FD", "width": 2.0}
    first = red_rows(overlay_image(scene, dict(line, input_series=0)))
    second = red_rows(overlay_image(scene, dict(line, input_series=1)))
    # 500 is far above the first axis; on the second axis it lies inside the frame.
    assert first.size == 0
    assert second.size and abs(second.mean() - float(scene.axes["y2"].pos(500.0))) < 2.0


def test_overlay_of_a_panel_series_stays_in_its_panel():
    scene, _, _ = made("stacked-panels", "ABC")
    second = scene.axes["y2"].frame
    line = {"x": [5.0, 5.0], "y": [-1e5, 1e5], "color": "#FE01FD", "width": 2.0, "input_series": 1}
    rows = red_rows(overlay_image(scene, line))
    assert rows.size and rows.min() >= int(second.top()) - 1 and rows.max() <= int(second.bottom()) + 1


# Layout keys leave with the layout

def test_leaving_a_panel_layout_takes_back_text_legend_and_page():
    for kind, names in (("panels", "ABC"), ("multi-y", "ABCD")):
        _, graph_, _ = made(kind, names)
        had = {key: key in graph_.settings for key in ("text", "legend", "page")}
        assert any(had.values())
        lay.remove_layout(graph_.settings)
        assert "layout" not in graph_.settings
        assert not any(key in graph_.settings for key in ("text", "legend")) and "width_mm" not in graph_.settings.get("page", {})


def test_leaving_a_layout_keeps_what_the_user_changed():
    _, graph_, _ = made("panels", "ABC")
    graph_.settings["text"]["tick_pt"] = 9.0
    graph_.settings["legend"]["show"] = True
    lay.remove_layout(graph_.settings)
    assert graph_.settings["text"] == {"tick_pt": 9.0} and graph_.settings["legend"] == {"show": True}
    _, wide, _ = made("multi-y", "ABCD")
    wide.settings["page"]["width_mm"] = 250.0
    lay.remove_layout(wide.settings)
    assert wide.settings["page"]["width_mm"] == 250.0


def test_switching_to_another_kind_takes_back_the_layout_keys_in_one_undo_step(window):
    w, _ = window
    g, ed = open_kind(window, "panels", "ABC")
    assert g.settings["text"]["tick_pt"] == 12.0
    ed.select(("series", 0))
    ptype = next(t for t in picker.PLOT_TYPES if t.kind == "line+symbol")
    steps = w.undo_stack.count()
    assert ed.properties._convert_series_plot(0, ptype)
    assert w.undo_stack.count() == steps + 1
    assert "layout" not in g.settings and "text" not in g.settings
    assert g.settings.get("legend", {}).get("show", True) is True
    w.undo_stack.undo()
    assert g.settings["layout"]["kind"] == "panels" and g.settings["text"]["tick_pt"] == 12.0


def test_use_one_axis_set_is_one_undo_step_and_restores_the_page(window):
    w, _ = window
    g, ed = open_kind(window, "multi-y", "ABCD")
    wide = g.settings["page"]["width_mm"]
    steps = w.undo_stack.count()
    assert ed.edit("Remove layout", lay.remove_layout)
    assert w.undo_stack.count() == steps + 1
    assert g.settings["page"].get("width_mm", st.DEFAULTS["page"]["width_mm"]) == st.DEFAULTS["page"]["width_mm"]
    w.undo_stack.undo()
    assert g.settings["page"]["width_mm"] == wide


# Marginal Plot

def test_marginal_histograms_show_count_numbers_only():
    scene, _, _ = made("marginal", "AB")
    assert scene.axes["x"].show_labels and scene.axes["y"].show_labels
    assert scene.axes["y2"].show_labels and scene.axes["y2"].labels and not scene.axes["x2"].show_labels
    assert scene.axes["x3"].show_labels and scene.axes["x3"].labels and not scene.axes["y3"].show_labels


def test_marginal_count_numbers_keep_four_points_from_the_numbers_of_other_axes():
    scene, _, _ = made("marginal", "AB")
    numbers = [(ax.layer, t.rect()) for ax in scene.axes.values() if ax.show_labels
               for t in ax.texts if t.text in ax.labels]
    assert any(layer > 0 for layer, _ in numbers)
    for layer, r in numbers:
        for other, q in numbers:
            if other != layer:
                assert not r.adjusted(-4.0, -4.0, 4.0, 4.0).intersects(q)


def test_marginal_drops_a_count_number_that_would_touch_the_main_x_axis():
    book, sheet_ = make_book()
    settings = picker.plot_settings(book, sheet_, columns(sheet_, "AB"), "marginal")
    settings["layout"]["gap_mm"] = 0.0
    scene = plot.build_scene(Graph("G", settings), Project(Folder("Project", [book])))
    right = scene.axes["x3"]
    shown = [t.text for t in right.texts if t.text in right.labels]
    assert len(shown) < len(right.labels)


# Several axes in one graph

def test_wheel_axis_scales_every_y_axis_of_double_y_and_not_x(window):
    g, ed = open_kind(window, "double-y", "ABC")
    before = {n: (a.lo, a.hi) for n, a in ed.scene.axes.items()}
    assert ed.wheel_axis("y", 2, ed.scene.frame.center())
    assert g.settings["layers"][0]["y_range"] and g.settings["layers"][1]["y_range"]
    assert "x_range" not in g.settings["layers"][0]
    assert ed.scene.axes["y"].hi - ed.scene.axes["y"].lo != before["y"][1] - before["y"][0]
    assert ed.scene.axes["y2"].hi - ed.scene.axes["y2"].lo != before["y2"][1] - before["y2"][0]


def test_wheel_axis_scales_only_the_panel_under_the_pointer(window):
    g, ed = open_kind(window, "panels", "ABC")
    second = ed.scene.axes["y2"].frame
    assert ed.wheel_axis("y", 2, second.center())
    assert "y_range" in g.settings["layers"][1] and "y_range" not in g.settings["layers"][0]
    assert "x_range" not in g.settings["layers"][1]


def test_zoom_to_rect_zooms_the_axes_of_the_frame_it_covers(window):
    g, ed = open_kind(window, "double-y", "ABC")
    frame = ed.scene.frame
    assert ed.zoom_to_rect(QRectF(frame.left() + 40, frame.top() + 40, 120, 80))
    assert {"x_range", "y_range"} <= set(g.settings["layers"][0]) and "y_range" in g.settings["layers"][1]


def test_zoom_to_rect_in_a_stacked_panel_writes_its_own_y_and_the_shared_x(window):
    g, ed = open_kind(window, "stacked-panels", "ABC")
    second = ed.scene.axes["y2"].frame
    assert ed.zoom_to_rect(QRectF(second.left() + 30, second.top() + 10, 100, second.height() - 20))
    assert "y_range" in g.settings["layers"][1] and "y_range" not in g.settings["layers"][0]
    assert "x_range" in g.settings["layers"][0] and "x_range" not in g.settings["layers"][1]


# Points section of a shifted series

def test_points_section_shows_sheet_values_for_offset_lines(window):
    g, ed = open_kind(window, "offset-lines", "ABC")
    ed.select(("series", 1))
    ed.properties.show_section("Points")
    sec = ed.properties.section("Points")
    assert ed.scene.series[1].shift[1] != 0.0
    assert sec.field("Y").text() == f"{1000.0:.6g}" and sec.field("X").text() == "0"


# A kind whose draw fails

@pytest.fixture
def failing_kind():
    real = kinds.get("violin")

    def prepare(spec, cols):
        data = statistical.PlotData(titles=("x", "y"))
        data.extents = (cols[0].values, cols[1].values)
        data.geometry = (cols[0].values, cols[1].values)
        return data

    def draw(p, scene, geometry):
        raise RuntimeError("secret detail")

    kind = kinds.register(kinds.PlotKind("violin", "Needs two numeric columns.", lambda cols: cols[:2], prepare, draw))
    yield kind
    if real is not None:
        kinds.register(real)
    else:
        kinds.unregister("violin")


def test_a_kind_that_fails_to_draw_leaves_a_short_note_in_the_frame(failing_kind, caplog):
    book, sheet_ = make_book()
    project = Project(Folder("Project", [book]))
    graph_ = Graph("G", picker.plot_settings(book, sheet_, columns(sheet_, "AB"), "violin"))
    image = image_of(graph_, project)
    assert dark_pixels(image) > 500
    assert any("failed to draw" in r.message for r in caplog.records)
    assert plot.build_scene(graph_, project).statistical.plot_kind is failing_kind
