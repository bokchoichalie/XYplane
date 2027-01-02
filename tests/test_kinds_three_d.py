"""Heatmap and the 3D kinds (xyplane.plot.kinds.three_d): grids, the shared 3D view, ranges, and each kind from the
picker to a drawn graph that survives save and open."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import settings as st
from xyplane.plot import kinds
from xyplane.plot.kinds import three_d
from xyplane.plot.render import surface_projection
from xyplane.ui import picker as picker_mod
from xyplane.ui import theme
from xyplane.ui.graph import create_graph, install, install_kind_buttons
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.picker import BY_ID, plot_settings, unavailable_reason

TILES = {"heatmap": "Heatmap", "scatter-3d": "3D_Scatter", "bars-3d": "3D_Bars", "trajectory-3d": "3D_Trajectory",
         "vector-3d": "3D_Vector", "waterfall-3d": "3D_Waterfall"}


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
                             Column("Z2", gz + 1, role="Z")])
    return Book("Book1", [sheet]), sheet


def col(sheet, name):
    return next(c for c in sheet.columns if c.name == name)


def selection(sheet, kind):
    names = ("A", "B", "Z", "A2", "B2", "Z2") if kind == "vector-3d" else ("A", "B", "Z")
    return [col(sheet, n) for n in names]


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
    picker_mod.recent.clear()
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


def inked(image):
    return sum(1 for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)
               if image.pixel(x, y) != 0xFFFFFFFF)


# Values

def test_make_grid_pivots_rows_and_averages_duplicates():
    x = np.array([1.0, 2, 1, 2, 2])
    y = np.array([10.0, 10, 20, 20, 20])
    z = np.array([1.0, 2, 3, 4, 6])
    xs, ys, cells = three_d.make_grid(x, y, z)
    assert xs.tolist() == [1, 2] and ys.tolist() == [10, 20]
    assert cells.tolist() == [[1, 2], [3, 5]]


def test_make_grid_marks_missing_cells_and_rejects_scattered_points():
    xs, ys, cells = three_d.make_grid(np.array([1.0, 2, 3, 1, 2]), np.array([1.0, 1, 1, 2, 2]), np.arange(5.0))
    assert np.isnan(cells[1, 2]) and np.isfinite(cells[0]).all()
    scattered = np.arange(10.0)
    with pytest.raises(ValueError, match="on a grid"):
        three_d.make_grid(scattered, scattered[::-1], scattered)


def test_cell_edges_use_midpoints_and_half_gaps():
    assert three_d.cell_edges([1, 2, 4]).tolist() == [0.5, 1.5, 3.0, 5.0]
    assert three_d.cell_edges([7]).tolist() == [6.5, 7.5]


def test_min_spacing_and_unit_and_box_range():
    assert three_d.min_spacing([5, 1, 3, 3]) == 2 and three_d.min_spacing([4, 4]) == 1
    assert three_d.unit([0, 5, 10], 0, 10).tolist() == [0, 0.5, 1]
    assert three_d.unit([3, 3], 3, 3).tolist() == [0.5, 0.5]
    lo, hi = three_d.box_range(np.array([0.2, 9.7]))
    assert lo <= 0.2 and hi >= 9.7 and hi - lo <= 12
    assert three_d.box_range(np.array([np.nan])) == (0.0, 1.0)


def test_view_projection_matches_the_surface_frame():
    frame = QRectF(10, 20, 400, 300)
    view = three_d.View(frame, ((0, 10), (0, 4), (0, 2)))
    expected = surface_projection(frame)(0.5, 0.25, 1.0)
    assert view.point(5, 1, 2) == pytest.approx(expected)
    far, near = view.depth(np.array([0.0, 10]), np.array([4.0, 0]))
    assert far > near


def test_color_range_keeps_a_typed_end_and_a_width():
    assert three_d.color_range(1, 9, {}) == (1, 9)
    assert three_d.color_range(1, 9, {"color_min": 0, "color_max": None}) == (0, 9)
    assert three_d.color_range(1, 9, {"color_min": 5, "color_max": 3}) == (5, 6)


def test_bar_footprint_follows_the_gap():
    assert three_d.bar_footprint([0, 2, 4], 0.5) == 0.5


# Inputs and prepare

def test_xyz_inputs_need_all_three_roles():
    book, sheet = make_book()
    assert [c.name for c in three_d.xyz_inputs([col(sheet, n) for n in ("Z2", "A", "B", "Z")])] == ["A", "B", "Z2"]
    assert three_d.xyz_inputs([col(sheet, "A"), col(sheet, "Z")]) == []


def test_vector_inputs_take_end_points_when_a_second_set_exists():
    book, sheet = make_book()
    assert len(three_d.vector_inputs(selection(sheet, "vector-3d"))) == 6
    assert len(three_d.vector_inputs(selection(sheet, "bars-3d"))) == 3


def test_heatmap_inputs_accept_xyz_or_z_columns_alone():
    book, sheet = make_book()
    assert [c.name for c in three_d.heatmap_inputs(selection(sheet, "heatmap"))] == ["A", "B", "Z"]
    assert [c.name for c in three_d.heatmap_inputs([col(sheet, "Z"), col(sheet, "Z2")])] == ["Z", "Z2"]
    assert three_d.heatmap_inputs([col(sheet, "A"), col(sheet, "B")]) == []


def test_heatmap_prepare_makes_cells_and_extents():
    book, sheet = make_book()
    data = kinds.get("heatmap").prepare({"options": {}}, selection(sheet, "heatmap"))
    g = data.geometry
    assert g["cells"].shape == (4, 5) and data.titles == ("A", "B")
    assert g["xe"][0] == 0.5 and g["xe"][-1] == 5.5 and data.extents[1][0] == 0.5
    assert g["low"] == g["data_low"] and g["high"] == g["data_high"]


def test_heatmap_matrix_from_z_columns():
    book, sheet = make_book()
    z = [col(sheet, "Z"), col(sheet, "Z2")]
    data = kinds.get("heatmap").prepare({"options": {}}, z)
    assert data.geometry["cells"].shape == (20, 2) and data.titles == ("Column", "Row")
    assert data.extents[0].tolist() == [0.5, 1.5, 2.5]


def test_bars_range_covers_the_bar_footprint_and_zero():
    book, sheet = make_book()
    g = kinds.get("bars-3d").prepare({"options": {}}, selection(sheet, "bars-3d")).geometry
    (xlo, xhi), (ylo, yhi), (zlo, zhi) = g["ranges"]
    assert xlo <= 0.5 and xhi >= 5.5 and ylo <= 0.5 and yhi >= 4.5 and zlo == 0 and zhi >= g["bars"][2].max()


def test_waterfall_groups_curves_by_y_and_sorts_x():
    book, sheet = make_book()
    g = kinds.get("waterfall-3d").prepare({"options": {}}, selection(sheet, "waterfall-3d")).geometry
    assert [c[0] for c in g["curves"]] == [1, 2, 3, 4]
    assert all(np.all(np.diff(c[1]) > 0) for c in g["curves"])


def test_vector_without_end_points_starts_at_the_origin():
    book, sheet = make_book()
    g = kinds.get("vector-3d").prepare({"options": {}}, selection(sheet, "bars-3d")).geometry
    assert not g["start"].any() and np.allclose(g["length"], np.linalg.norm(g["end"], axis=1))
    assert all(lo <= 0 <= hi for lo, hi in g["ranges"])


def test_trajectory_needs_two_rows():
    book, sheet = make_book()
    one = [Column(n, np.array([1.0]), role=r) for n, r in (("a", "X"), ("b", "Y"), ("c", "Z"))]
    with pytest.raises(ValueError, match="two complete rows"):
        kinds.get("trajectory-3d").prepare({"options": {}}, one)
    gap = [Column(n, np.array([1.0, np.nan, 3.0]), role=r) for n, r in (("a", "X"), ("b", "Y"), ("c", "Z"))]
    with pytest.raises(ValueError, match="two complete rows"):
        kinds.get("trajectory-3d").prepare({"options": {}}, gap)


# Picker, drawing, save and open

@pytest.mark.parametrize("kind", list(TILES))
def test_registered_with_defaults_and_axes(kind):
    k = kinds.get(kind)
    assert k is not None and k.options
    assert k.axes == ("cartesian" if kind == "heatmap" else "none") and k.sections is not None


@pytest.mark.parametrize("kind", list(TILES))
def test_tile_turns_on_and_draws_a_preview(kind):
    book, sheet = make_book()
    ptype = BY_ID[TILES[kind]]
    assert ptype.implemented and unavailable_reason(ptype, selection(sheet, kind)) == ""
    assert unavailable_reason(ptype, [col(sheet, "A")]) != ""
    image = picker_mod.preview_image(book, sheet, selection(sheet, kind), kind, QSize(300, 225))
    assert inked(image) > 100


@pytest.mark.parametrize("kind", list(TILES))
def test_graph_draws_and_survives_save_and_open(window, kind, tmp_path):
    book, sheet = window.book, window.sheet
    graph = create_graph(window, book, sheet, selection(sheet, kind), kind)
    assert graph.settings["stat_plot"]["kind"] == kind
    assert plot.build_scene(graph, window.project).statistical.plot_kind is kinds.get(kind)
    before = inked(paint(graph, window.project))
    assert before > 200

    path = tmp_path / f"{kind}.xyp"
    assert window.save_project(path) and window.open_project(path)
    reopened = next(n for n in iter_nodes(window.project.root) if isinstance(n, Graph))
    assert reopened.settings["stat_plot"]["kind"] == kind
    assert reopened.settings["stat_plot"]["options"] == kinds.get(kind).options
    assert inked(paint(reopened, window.project)) == before


@pytest.mark.parametrize("kind", [k for k in TILES if k != "heatmap"])
def test_3d_kinds_hide_the_axes_and_draw_the_box_labels(window, kind):
    book, sheet = window.book, window.sheet
    graph = Graph("G", plot_settings(book, sheet, selection(sheet, kind), kind))
    scene = plot.build_scene(graph, window.project)
    assert all(not a.show_line and not a.show_ticks and not a.show_labels for a in scene.axes.values())
    assert scene.statistical.titles == ("A", "B")


def test_options_change_the_drawing(window):
    book, sheet = window.book, window.sheet
    project = window.project
    for kind, change in (("scatter-3d", {"color_by_height": True, "drop_lines": True}),
                         ("bars-3d", {"bar_width": 0.2, "color_by_height": False}),
                         ("trajectory-3d", {"line_width": 3.0}), ("vector-3d", {"color_by_length": True}),
                         ("waterfall-3d", {"color_by_height": True}), ("heatmap", {"color_min": 0.0, "color_max": 10.0})):
        base = Graph("A", plot_settings(book, sheet, selection(sheet, kind), kind))
        other = Graph("B", plot_settings(book, sheet, selection(sheet, kind), kind))
        other.settings["stat_plot"]["options"].update(change)
        assert paint(base, project) != paint(other, project), kind


def test_heatmap_color_range_sets_the_scale_ends(window):
    book, sheet = window.book, window.sheet
    graph = Graph("G", plot_settings(book, sheet, selection(sheet, "heatmap"), "heatmap"))
    graph.settings["stat_plot"]["options"].update({"color_min": -5.0, "color_max": 50.0})
    g = plot.build_scene(graph, window.project).statistical.geometry
    assert (g["low"], g["high"]) == (-5.0, 50.0) and g["data_high"] < 50.0


@pytest.mark.parametrize("kind", list(TILES))
def test_properties_show_the_kind_section(window, kind):
    book, sheet = window.book, window.sheet
    create_graph(window, book, sheet, selection(sheet, kind), kind)
    editor = window.current_editor()
    editor.select(("frame",))
    names = editor.properties.section_names()
    title = {"heatmap": "Heatmap", "scatter-3d": "3D Scatter", "bars-3d": "3D Bars", "trajectory-3d": "3D Trajectory",
             "vector-3d": "3D Vector", "waterfall-3d": "3D Waterfall"}[kind]
    # The color scale shows only while the graph colors by height.
    assert names[2:] == [title] + (["Color scale"] if kind in ("heatmap", "bars-3d") else [])
    if kind != "heatmap":
        key = "color_by_length" if kind == "vector-3d" else "color_by_height"
        for on in (True, False):
            editor.set_value(("stat_plot", "options", key), on, "Change Height")
            assert ("Color scale" in editor.properties.section_names()) == on


def test_properties_edit_an_option(window):
    book, sheet = window.book, window.sheet
    create_graph(window, book, sheet, selection(sheet, "bars-3d"), "bars-3d")
    editor = window.current_editor()
    editor.select(("frame",))
    editor.properties.show_section("3D Bars")
    editor.properties.section("3D Bars").field("Bar width").setValue(0.3)
    assert editor.graph.settings["stat_plot"]["options"]["bar_width"] == pytest.approx(0.3)


def test_heatmap_auto_range_check_fills_and_clears_the_ends(window):
    book, sheet = window.book, window.sheet
    create_graph(window, book, sheet, selection(sheet, "heatmap"), "heatmap")
    editor = window.current_editor()
    editor.select(("frame",))
    editor.properties.show_section("Heatmap")
    section = editor.properties.section("Heatmap")
    section.field("Auto range").setChecked(False)
    options = editor.graph.settings["stat_plot"]["options"]
    # Auto range is the range of the data in the sheet.
    assert options["color_min"] == col(sheet, "Z").values.min() and options["color_max"] == col(sheet, "Z").values.max()
    section.field("Auto range").setChecked(True)
    options = editor.graph.settings["stat_plot"]["options"]
    assert options["color_min"] is None and options["color_max"] is None


def test_heatmap_auto_range_is_the_data_range():
    book, sheet = make_book()
    g = kinds.get("heatmap").prepare({"options": {}}, selection(sheet, "heatmap")).geometry
    z = col(sheet, "Z").values
    assert (g["low"], g["high"]) == (z.min(), z.max())
    g = kinds.get("heatmap").prepare({"options": {}}, [col(sheet, "Z"), col(sheet, "Z2")]).geometry
    assert (g["low"], g["high"]) == (min(z.min(), col(sheet, "Z2").values.min()), max(z.max(), col(sheet, "Z2").values.max()))


# Review fixes

def test_vector_with_six_columns_runs_from_the_first_set_to_the_second():
    book, sheet = make_book()
    g = kinds.get("vector-3d").prepare({"options": {}}, selection(sheet, "vector-3d")).geometry
    assert g["start"].tolist() == np.column_stack([col(sheet, n).values for n in ("A", "B", "Z")]).tolist()
    assert g["end"].tolist() == np.column_stack([col(sheet, n).values for n in ("A2", "B2", "Z2")]).tolist()
    assert np.allclose(g["length"], np.linalg.norm(g["end"] - g["start"], axis=1))
    for (lo, hi), i in zip(g["ranges"], range(3)):
        assert lo <= min(g["start"][:, i].min(), g["end"][:, i].min()) and hi >= max(g["start"][:, i].max(), g["end"][:, i].max())


def titled_book():
    book, sheet = make_book()
    sheet.columns[0].long_name, sheet.columns[0].unit = "Distance", "mm"
    sheet.columns[2].long_name, sheet.columns[2].unit = "Height", "cm"
    return book, sheet


@pytest.mark.parametrize("kind", [k for k in TILES if k != "heatmap"])
def test_axis_titles_are_the_long_name_with_the_unit(kind):
    book, sheet = titled_book()
    data = kinds.get(kind).prepare({"options": {}}, selection(sheet, kind))
    assert data.titles == ("Distance (mm)", "B") and data.geometry["z_title"] == "Height (cm)"
    heat = kinds.get("heatmap").prepare({"options": {}}, selection(sheet, "heatmap"))
    assert heat.titles == ("Distance (mm)", "B") and heat.geometry["title"] == "Height (cm)"


@pytest.mark.parametrize("kind", [k for k in TILES if k != "heatmap"])
def test_the_z_title_is_drawn_without_the_color_key(window, kind):
    book, sheet = window.book, window.sheet
    graph = Graph("G", plot_settings(book, sheet, selection(sheet, kind), kind))
    options = graph.settings["stat_plot"]["options"]
    options.update({k: False for k in ("color_by_height", "color_by_length") if k in options})
    before = paint(graph, window.project)
    col(sheet, "Z").name = "A much longer Z title"
    after = paint(graph, window.project)
    assert before != after


def test_scatter_points_make_bars_without_a_full_grid():
    rng = np.random.default_rng(1)
    n = 2000
    cols = [Column("X", rng.permutation(n).astype(float), role="X"), Column("Y", rng.permutation(n).astype(float), role="Y"),
            Column("Z", rng.random(n), role="Z")]
    data = kinds.get("bars-3d").prepare({"options": {}}, cols)
    bx, by, bz = data.geometry["bars"]
    assert len(bx) == n
    big = [Column("X", np.arange(three_d.MAX_BARS + 1.0), role="X"), Column("Y", np.arange(three_d.MAX_BARS + 1.0)[::-1], role="Y"),
           Column("Z", np.ones(three_d.MAX_BARS + 1), role="Z")]
    with pytest.raises(ValueError, match="Too many bars"):
        kinds.get("bars-3d").prepare({"options": {}}, big)


def test_bars_average_rows_at_the_same_position():
    x, y, z = three_d.sparse_cells(np.array([1.0, 2, 1]), np.array([5.0, 5, 5]), np.array([2.0, 7, 4]))
    assert x.tolist() == [1, 2] and y.tolist() == [5, 5] and z.tolist() == [3, 7]


def test_a_bad_option_value_never_stops_a_3d_drawing(window):
    book, sheet = window.book, window.sheet
    for kind in TILES:
        for bad in ("9", "abc", None, float("inf"), 1e12, -4, [1]):
            settings = plot_settings(book, sheet, selection(sheet, kind), kind)
            options = settings["stat_plot"]["options"]
            for key in options:
                options[key] = bad
            assert inked(paint(Graph("G", settings), window.project)) > 100, (kind, bad)
    o = kinds.read_options({"options": {"size": "9", "color": "nope", "drop_lines": "maybe", "color_by_height": 1}},
                           three_d.SCATTER_OPTIONS, three_d.SCATTER_ROWS)
    assert o == {"size": 9.0, "color": "#515151", "drop_lines": False, "color_by_height": True}
    assert kinds.read_options({"options": {"size": 500}}, three_d.SCATTER_OPTIONS, three_d.SCATTER_ROWS)["size"] == 40.0


class Recorder:
    """A painter that records the calls, for kinds that draw lines one by one."""

    def __init__(self):
        from unittest.mock import MagicMock
        self.mock = MagicMock()

    def lines(self):
        return sum(1 for c in self.mock.mock_calls if c[0] == "drawLine")


def trajectory_lines(values):
    from types import SimpleNamespace
    cols = [Column(n, np.asarray(v, float), role=r) for n, v, r in
            (("a", np.arange(len(values)), "X"), ("b", np.arange(len(values)), "Y"), ("c", values, "Z"))]
    data = kinds.get("trajectory-3d").prepare({"options": {}}, cols)
    scene = SimpleNamespace(frame=QRectF(0, 0, 400, 300), statistical=data, eff=st.effective({}))
    rec = Recorder()
    three_d._draw_trajectory(rec.mock, scene, data.geometry)
    return rec.lines()


def test_a_missing_row_breaks_the_trajectory_line():
    whole = trajectory_lines([1.0, 2, 3, 4, 5, 6])
    broken = trajectory_lines([1.0, 2, np.nan, 4, 5, 6])
    assert whole - broken == 2


def test_waterfall_needs_a_curve_with_two_points():
    one_each = [Column(n, np.array(v), role=r) for n, v, r in
                (("a", [1.0, 2, 3], "X"), ("b", [1.0, 2, 3], "Y"), ("c", [1.0, 2, 3], "Z"))]
    with pytest.raises(ValueError, match="two points"):
        kinds.get("waterfall-3d").prepare({"options": {}}, one_each)


def test_heatmap_matrix_has_the_same_cell_limit_as_xyz_rows():
    wide = [Column(f"Z{i}", np.ones(three_d.MAX_CELLS // 4 + 1), role="Z") for i in range(5)]
    with pytest.raises(ValueError, match="Too many cells"):
        kinds.get("heatmap").prepare({"options": {}}, wide)


def test_check_boxes_have_captions(window):
    create_graph(window, window.book, window.sheet, selection(window.sheet, "scatter-3d"), "scatter-3d")
    editor = window.current_editor()
    editor.select(("frame",))
    editor.properties.show_section("3D Scatter")
    section = editor.properties.section("3D Scatter")
    assert section.field("Height").text() == "Color by height" and section.field("Drop lines").text() == "Show drop lines"
    section.field("Height").setChecked(True)
    assert editor.graph.settings["stat_plot"]["options"]["color_by_height"] is True
