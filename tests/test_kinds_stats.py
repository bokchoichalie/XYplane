"""The statistics plot kinds (xyplane.plot.kinds.stats): the computed values, then each kind made from the picker,
drawn, edited in Properties, saved and opened again."""

import importlib
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget
from scipy import stats as sps

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import kinds, statistical
from xyplane.plot.kinds import stats
from xyplane.ui import picker as picker_mod
from xyplane.ui import theme
from xyplane.ui.graph import create_graph, install, install_kind_buttons
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.picker import BY_ID, plot_settings, unavailable_reason

KIND_TILES = {"box-plot": "Box", "grouped-box": "Grouped_Box", "violin": "Violin", "histogram": "Histogram",
              "strip": "Strip", "interval": "Interval_Plot", "qq-plot": "Q-Q_Plot",
              "control-chart": "Control_Chart", "kde-2d": "2D_Kernel_Density"}
KIND_COLUMNS = {"box-plot": "ABC", "grouped-box": ("L", "A", "B"), "violin": "ABC", "histogram": "A",
                "strip": "ABC", "interval": "ABC", "qq-plot": "A", "control-chart": "A", "kde-2d": "AB"}


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture(autouse=True)
def registered():
    # Another test may unregister a kind it replaced with a fake.
    if not all(kinds.has(k) for k in KIND_TILES):
        importlib.reload(stats)


class FakeSheetEditor(QWidget):
    editor_kind = "book"

    def __init__(self, book):
        super().__init__()
        self.book = book

    def selected_columns(self):
        return None


def make_book():
    rng = np.random.default_rng(7)
    n = 30
    sheet = Sheet("Sheet1", [
        Column("A", rng.normal(10, 2, n)),
        Column("B", rng.normal(12, 3, n)),
        Column("C", rng.normal(8, 1, n)),
        Column("L", np.array(["a", "b"] * (n // 2)), role="Label"),
        Column("T", np.array(["x"] * n), role="Label"),
    ])
    return Book("Book1", [sheet]), sheet


def col(sheet, name):
    return next(c for c in sheet.columns if c.name == name)


def columns_for(sheet, kind):
    return [col(sheet, n) for n in KIND_COLUMNS[kind]]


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


def paint(graph, project, size=QSize(400, 300)):
    image = QImage(size, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    try:
        plot.render(graph, project, p, QRectF(0, 0, size.width(), size.height()))
    finally:
        p.end()
    return image


def inked(image):
    return sum(image.pixel(x, y) != 0xFFFFFFFF for x in range(0, image.width(), 2) for y in range(0, image.height(), 2))


# Computed values

def test_box_stats_quartiles_whiskers_and_outliers():
    s = stats.box_stats([1, 2, 3, 4, 5, 6, 7, 8, 9, 50])
    assert (s["q1"], s["median"], s["q3"]) == (3.25, 5.5, 7.75)
    assert (s["low"], s["high"]) == (1, 9)
    assert list(s["outliers"]) == [50]
    assert s["mean"] == pytest.approx(9.5) and s["n"] == 10


def test_box_whisker_rules():
    v = [1, 2, 3, 4, 5, 6, 7, 8, 9, 50]
    minmax = stats.box_stats(v, "minmax")
    assert (minmax["low"], minmax["high"]) == (1, 50) and len(minmax["outliers"]) == 0
    p = stats.box_stats(v, "p5_95")
    assert p["low"] == pytest.approx(np.percentile(v, 5)) and p["high"] == pytest.approx(np.percentile(v, 95))
    assert list(p["outliers"]) == [1, 50]


def test_box_stats_ignore_missing_values():
    assert stats.box_stats([np.nan, 2.0, 4.0, np.nan])["median"] == 3.0
    assert stats.box_stats([np.nan]) is None


def test_histogram_bins_count_every_value():
    v = np.random.default_rng(1).normal(size=200)
    counts, edges = stats.histogram_bins(v, 8)
    assert len(counts) == 8 and len(edges) == 9 and counts.sum() == 200
    assert edges[0] == v.min() and edges[-1] == v.max()
    counts, edges = stats.histogram_bins([3.0, 3.0], 4)
    assert counts.sum() == 2 and edges[0] < 3 < edges[-1]


def test_qq_theoretical_quantiles():
    theory, v = stats.qq_points([5.0, 1.0, 3.0, 2.0, 4.0])
    assert list(v) == [1, 2, 3, 4, 5]
    assert theory == pytest.approx([-1.2815516, -0.5244005, 0, 0.5244005, 1.2815516])


def test_control_limits_from_the_moving_range():
    v = [10, 12, 11, 13, 9]
    center, lower, upper = stats.control_limits(v)
    sigma = 2.25 / 1.128
    assert center == 11
    assert upper == pytest.approx(11 + 3 * sigma) and lower == pytest.approx(11 - 3 * sigma)
    _, lo, hi = stats.control_limits(v, "std", 2.0)
    s = np.std(v, ddof=1)
    assert (lo, hi) == (pytest.approx(11 - 2 * s), pytest.approx(11 + 2 * s))


def test_interval_stats():
    v = [1, 2, 3, 4, 5]
    mean, low, high = stats.interval_stats(v, "ci", 95)
    half = sps.t.ppf(0.975, 4) * np.std(v, ddof=1) / np.sqrt(5)
    assert (mean, low, high) == (3, pytest.approx(3 - half), pytest.approx(3 + half))
    assert stats.interval_stats(v, "sd")[2] == pytest.approx(3 + np.std(v, ddof=1))
    assert stats.interval_stats(v, "se")[2] == pytest.approx(3 + np.std(v, ddof=1) / np.sqrt(5))
    assert np.isnan(stats.interval_stats([2.0])[1])


def test_violin_density_integrates_to_one_over_the_data_range():
    v = np.random.default_rng(2).normal(size=600)
    grid, density = stats.violin_density(v)
    assert grid[0] == v.min() and grid[-1] == v.max()
    assert 0.95 < np.trapezoid(density, grid) <= 1.0
    assert stats.violin_density([4.0, 4.0]) is None


def test_kde_2d_integrates_to_one():
    rng = np.random.default_rng(3)
    x = rng.normal(size=300)
    y = 0.5 * x + rng.normal(size=300)
    gx, gy, z = stats.kde2d_grid(x, y)
    assert z.shape == (80, 80)
    assert 0.97 < np.trapezoid(np.trapezoid(z, gy, axis=1), gx) < 1.01
    with pytest.raises(ValueError):
        stats.kde2d_grid([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])


# The kinds in the picker

@pytest.mark.parametrize("kind", sorted(KIND_TILES))
def test_tile_is_on_and_gives_a_reason_when_off(kind):
    book, sheet = make_book()
    ptype = BY_ID[KIND_TILES[kind]]
    assert ptype.implemented
    assert unavailable_reason(ptype, columns_for(sheet, kind)) == ""
    reason = unavailable_reason(ptype, [col(sheet, "T")])
    assert reason == kinds.get(kind).needs and reason.startswith("Needs")


def test_inputs_follow_the_roles():
    book, sheet = make_book()
    a, b, c, label = (col(sheet, n) for n in "ABCL")
    assert stats._inputs_numeric([label, a, b]) == [a, b]
    assert stats._inputs_first([a, b]) == [a]
    assert stats._inputs_xy([a]) == [] and stats._inputs_xy([a, b, c]) == [a, b]
    assert stats._inputs_grouped([a, b]) == [] and stats._inputs_grouped([a, label, b]) == [label, a, b]


def test_kde_2d_takes_an_x_and_a_y_column():
    x, y1, y2 = (Column(n, np.arange(5.0), role=r) for n, r in (("x", "X"), ("y1", "Y"), ("y2", "Y")))
    assert stats._inputs_xy([y1, x, y2]) == [x, y1]
    assert stats._inputs_xy([x]) == [] and stats._inputs_xy([x, Column("t", np.array(["a"] * 5), role="Label")]) == []
    book, sheet = make_book()
    ptype = BY_ID[KIND_TILES["kde-2d"]]
    sheet.columns[0].role = "X"
    assert unavailable_reason(ptype, [col(sheet, "A"), col(sheet, "B")]) == ""
    settings = plot_settings(book, sheet, [col(sheet, "A"), col(sheet, "B")], "kde-2d")
    assert inked(paint(Graph("G", settings), Project(Folder("Project", [book])))) > 200


@pytest.mark.parametrize("kind", sorted(KIND_TILES))
def test_every_kind_draws_from_the_picker(kind):
    book, sheet = make_book()
    columns = columns_for(sheet, kind)
    image = picker_mod.preview_image(book, sheet, columns, kind, QSize(300, 225))
    assert inked(image) > 200
    settings = plot_settings(book, sheet, columns, kind)
    assert settings["stat_plot"]["options"] == kinds.get(kind).options
    graph = Graph("G", settings)
    scene = plot.build_scene(graph, Project(Folder("Project", [book])))
    assert scene.statistical.plot_kind is kinds.get(kind)


def test_series_kinds_hold_the_computed_geometry():
    book, sheet = make_book()
    project = Project(Folder("Project", [book]))

    def series(kind, **options):
        settings = plot_settings(book, sheet, columns_for(sheet, kind), kind)
        settings["stat_plot"].setdefault("options", {}).update(options)
        return statistical.prepare(settings["stat_plot"], columns_for(sheet, kind))

    hist = series("histogram", bins=6)
    assert len(hist.series[0][3].x) == 6 and hist.series[0][3].y.sum() == 30
    assert series("histogram", bins=6, y="percent").series[0][3].y.sum() == pytest.approx(100)
    width = np.diff(stats.histogram_bins(col(sheet, "A").values, 6)[1])[0]
    assert (series("histogram", bins=6, y="density").series[0][3].y * width).sum() == pytest.approx(1)

    qq = series("qq-plot")
    assert [s[1]["name"] for s in qq.series] == ["A", "Reference"]
    assert [s[1]["name"] for s in series("qq-plot", line=False).series] == ["A"]

    chart = series("control-chart")
    assert [s[1]["name"] for s in chart.series] == ["A", "Center line", "Lower limit", "Upper limit"]
    center, lower, upper = stats.control_limits(col(sheet, "A").values)
    assert chart.series[1][3].y[0] == center and chart.series[2][3].y[0] == lower and chart.series[3][3].y[0] == upper
    assert chart.series[3][1]["style"]["dash"] == "dash"

    grouped = series("grouped-box")
    assert grouped.x_labels[1] == ["a", "b"] and len(grouped.geometry[0]) == 4
    assert len(series("box-plot").geometry[0]) == 3
    assert project


def test_data_that_cannot_be_drawn_raises_a_reason():
    book, sheet = make_book()
    empty = Column("E", np.array([np.nan, np.nan]))
    with pytest.raises(ValueError):
        plot_settings(book, sheet, [empty], "box-plot")
    with pytest.raises(ValueError, match="at least two"):
        plot_settings(book, sheet, [Column("S", np.array([1.0]))], "control-chart")
    with pytest.raises(ValueError, match="at least three"):
        plot_settings(book, sheet, [Column("S", np.array([1.0, 2.0]))], "qq-plot")


def test_a_file_without_options_still_draws():
    book, sheet = make_book()
    settings = plot_settings(book, sheet, columns_for(sheet, "violin"), "violin")
    del settings["stat_plot"]["options"]
    image = paint(Graph("G", settings), Project(Folder("Project", [book])))
    assert inked(image) > 200


# The graph

def test_graphs_draw_and_survive_save_and_open(window, tmp_path):
    images = {}
    for kind in sorted(KIND_TILES):
        graph = create_graph(window, window.book, window.sheet, columns_for(window.sheet, kind), kind)
        images[graph.name] = paint(graph, window.project)
        assert inked(images[graph.name]) > 200
    path = tmp_path / "stats.xyp"
    assert window.save_project(path) and window.open_project(path)
    reopened = [n for n in iter_nodes(window.project.root) if isinstance(n, Graph)]
    assert len(reopened) == len(KIND_TILES)
    for graph in reopened:
        assert paint(graph, window.project) == images[graph.name]


def test_options_edit_in_properties_and_redraw(window):
    graph = create_graph(window, window.book, window.sheet, columns_for(window.sheet, "histogram"), "histogram")
    editor = window.current_editor()
    editor.select(("frame",))
    assert "Histogram" in editor.properties.section_names()
    editor.properties.show_section("Histogram")
    assert editor.set_value(("stat_plot", "options", "bins"), 5, "Change Bins")
    scene = plot.build_scene(graph, window.project)
    assert len(scene.statistical.series[0][3].x) == 5
    assert graph.settings["stat_plot"]["options"]["bins"] == 5


SECTIONS = {"box-plot": "Box", "grouped-box": "Grouped Box", "violin": "Violin", "histogram": "Histogram",
            "strip": "Strip", "interval": "Interval Plot", "qq-plot": "Q-Q Plot", "control-chart": "Control Chart",
            "kde-2d": "2D Kernel Density"}


@pytest.mark.parametrize("kind", sorted(KIND_TILES))
def test_each_kind_adds_its_section_to_the_frame(window, kind):
    create_graph(window, window.book, window.sheet, columns_for(window.sheet, kind), kind)
    editor = window.current_editor()
    editor.select(("frame",))
    names = editor.properties.section_names()
    assert names[:2] == ["Frame", "Position"] and names[2:] == [
        SECTIONS[kind], "Colors"] + (["Color scale"] if kind == "kde-2d" else [])


# Values, not only shapes

def prepared(kind, columns, **options):
    return kinds.get(kind).prepare({"kind": kind, "columns": [], "options": options}, columns)


def test_numeric_labels_keep_every_digit():
    names = Column("L", np.array([1000001.0, 1000002.0, 1000001.0, 2.5, 3.0, np.nan]), role="Label")
    assert stats._labels_text(names.values) == ["1000001", "1000002", "1000001", "2.5", "3", ""]
    ys = Column("Y", np.arange(6.0))
    data = prepared("grouped-box", [names, ys])
    assert data.x_labels[1] == ["1000001", "1000002", "2.5", "3"]


def test_q_q_reference_line_goes_through_the_quartiles():
    v = np.array([2.0, 3.0, 3.5, 4.0, 6.0, 7.0, 9.0, 14.0])
    data = prepared("qq-plot", [Column("A", v)])
    line = data.series[1][3]
    slope = (line.y[1] - line.y[0]) / (line.x[1] - line.x[0])
    q1, q3 = np.percentile(v, (25, 75))
    z1, z3 = sps.norm.ppf((0.25, 0.75))
    assert slope == pytest.approx((q3 - q1) / (z3 - z1))
    assert line.y[0] - slope * line.x[0] == pytest.approx(q1 - slope * z1)
    assert line.x[0] == data.series[0][3].x.min() and line.x[1] == data.series[0][3].x.max()


def kernel_sigmas(x, y, bandwidth):
    kde = sps.gaussian_kde(np.vstack([x, y]))
    kde.set_bandwidth(kde.factor * bandwidth)
    return np.sqrt(np.diag(kde.covariance))


def test_kde_2d_grid_reaches_three_kernel_deviations_past_the_data_and_hides_the_tails():
    rng = np.random.default_rng(11)
    x, y = rng.normal(0, 1, 60), rng.normal(0, 0.5, 60)
    gx, gy, raw = stats.kde2d_grid(x, y, 0.2)
    sx, sy = kernel_sigmas(x, y, 0.2)
    assert gx[0] == pytest.approx(x.min() - 3 * sx) and gx[-1] == pytest.approx(x.max() + 3 * sx)
    assert gy[0] == pytest.approx(y.min() - 3 * sy) and gy[-1] == pytest.approx(y.max() + 3 * sy)
    data = prepared("kde-2d", [Column("x", x, role="X"), Column("y", y)], bandwidth=0.2)
    z = data.geometry[2].reshape(raw.shape)
    tail = raw < 1e-3 * raw.max()
    assert tail.any() and (z[tail] == 0).all()
    assert np.allclose(z[~tail], raw[~tail])
    (x0, x1), (y0, y1) = data.extents
    # The range holds every point and the lowest contour but stops short of the grid edge.
    assert x0 <= x.min() and x1 >= x.max() and y0 <= y.min() and y1 >= y.max()
    assert gx[0] < x0 and x1 < gx[-1] and gy[0] < y0 and y1 < gy[-1]
    inside = raw >= stats.KDE_LOWEST_LEVEL * raw.max()
    mx, my = np.meshgrid(gx, gy, indexing="ij")
    assert x0 <= mx[inside].min() and mx[inside].max() <= x1
    assert y0 <= my[inside].min() and my[inside].max() <= y1


@pytest.mark.parametrize("bandwidth", (0.5, 1.0, 2.0))
def test_kde_2d_grid_edge_is_below_the_lowest_contour_level(bandwidth):
    rng = np.random.default_rng(5)
    x = rng.normal(0, 1, 40)
    y = 0.7 * x + rng.normal(0, 0.6, 40)
    gx, gy, z = stats.kde2d_grid(x, y, bandwidth)
    edge = np.concatenate([z[0], z[-1], z[:, 0], z[:, -1]])
    # The contours of `draw_contour` start at a tenth of the way from the lowest to the highest value.
    assert edge.max() < z.min() + 0.1 * (z.max() - z.min())


def test_control_limit_labels_share_their_decimals():
    assert stats.limit_decimals(13.5312, 9.9288, 6.3311) == 2
    assert stats.limit_decimals(135.31, 99.2, 63.3) == 1
    assert stats.limit_decimals(0.0135, 0.0099, 0.0063) == 5
    assert stats.limit_decimals(1350.0, 990.0, 630.0) == 0
    assert stats.limit_decimals(0.0, 0.0, 0.0) == 3
    # The largest magnitude may be the lower limit.
    assert stats.limit_decimals(-1.2, -5.5, -9.9) == 3


def test_control_chart_writes_the_three_limits_with_the_same_decimals(monkeypatch):
    from unittest.mock import MagicMock
    rng = np.random.default_rng(3)
    column = Column("A", rng.normal(10, 1, 40))
    data = prepared("control-chart", [column])
    texts = []
    real = stats.TextItem
    monkeypatch.setattr(stats, "TextItem", lambda *a, **k: texts.append(a[0]) or real(*a, **k))
    scene = MagicMock()
    scene.eff = {"text": {"tick_pt": 10.0, "family": "Arial"}}
    scene.frame = QRectF(0, 0, 400, 300)
    scene.axes["y"].pos = lambda v: np.full(len(v), 100.0)
    stats._draw_control(MagicMock(), scene, data.geometry)
    assert [t.split(" = ")[0] for t in texts] == ["UCL", "CL", "LCL"]
    assert len({len(t.split(".")[1]) for t in texts}) == 1


def test_box_values_of_each_category_and_column():
    label = Column("L", np.array(["a"] * 5 + ["b"] * 5), role="Label")
    y = Column("Y", np.array([1.0, 2, 3, 4, 100, 10, 20, 30, 40, 50]))
    boxes = prepared("grouped-box", [label, y]).geometry[0]
    a, b = (box["stats"] for box in boxes)
    assert (a["q1"], a["median"], a["q3"], a["low"], a["high"]) == (2, 3, 4, 1, 4)
    assert list(a["outliers"]) == [100] and a["mean"] == pytest.approx(22) and a["n"] == 5
    assert (b["q1"], b["median"], b["q3"], b["low"], b["high"]) == (20, 30, 40, 10, 50)
    assert len(b["outliers"]) == 0
    assert [box["x"] for box in boxes] == [1.0, 2.0]
    wide = prepared("box-plot", [Column("P", y.values[:5]), Column("Q", y.values[5:])]).geometry[0]
    assert wide[0]["stats"]["q3"] == 4 and wide[1]["stats"]["median"] == 30
    minmax = prepared("grouped-box", [label, y], whisker="minmax").geometry[0][0]["stats"]
    assert (minmax["low"], minmax["high"]) == (1, 100) and len(minmax["outliers"]) == 0


def test_violin_bandwidth_is_a_multiple_of_scotts_rule():
    v = np.random.default_rng(5).normal(size=80)
    grid, base = stats.violin_density(v, 1.0)
    kde = sps.gaussian_kde(v)
    assert base == pytest.approx(kde(grid))
    kde.set_bandwidth(kde.factor * 2.0)
    wide = stats.violin_density(v, 2.0)[1]
    assert wide == pytest.approx(kde(grid)) and wide.max() < base.max()
    shapes = prepared("violin", [Column("A", v)], bandwidth=2.0).geometry[0]
    narrow = prepared("violin", [Column("A", v)], bandwidth=0.5).geometry[0]
    assert not np.allclose(shapes[0]["shape"][1], narrow[0]["shape"][1])


def test_control_chart_keeps_the_sheet_row_and_skips_ranges_over_a_gap():
    v = np.array([10.0, 12.0, np.nan, 13.0, 9.0, 11.0])
    center, lower, upper = stats.control_limits(v)
    # The ranges are |12-10|, |9-13| and |11-9|. The step 12 to 13 spans the gap and does not count.
    sigma = np.mean([2.0, 4.0, 2.0]) / 1.128
    assert center == pytest.approx(11) and upper == pytest.approx(11 + 3 * sigma)
    assert lower == pytest.approx(11 - 3 * sigma)
    data = prepared("control-chart", [Column("A", v)])
    line = data.series[0][3]
    assert line.x.tolist() == [1, 2, 3, 4, 5, 6] and np.isnan(line.y[2]) and line.y[3] == 13
    assert data.series[1][3].x.tolist() == [1, 6]
    with pytest.raises(ValueError):
        stats.control_limits([1.0, np.nan, 2.0, np.nan, 3.0])


def test_the_chart_draws_its_gap(window):
    sheet = window.sheet
    gap = Column("G", np.array([10.0, 12.0, np.nan, 13.0, 9.0, 11.0, 10.0, 12.0]))
    sheet.columns.append(gap)
    assert inked(paint(Graph("G", plot_settings(window.book, sheet, [gap], "control-chart")), window.project)) > 200


# Options from a file

@pytest.mark.parametrize("bad", [float("inf"), float("nan"), "many", None, [3], 1e999, -5, 10 ** 400])
def test_a_bad_option_value_never_stops_the_drawing(bad):
    book, sheet = make_book()
    project = Project(Folder("Project", [book]))
    for kind in ("histogram", "violin", "box-plot", "interval", "control-chart", "kde-2d"):
        settings = plot_settings(book, sheet, columns_for(sheet, kind), kind)
        options = settings["stat_plot"]["options"]
        for key in options:
            options[key] = bad
        assert inked(paint(Graph("G", settings), project)) > 100, kind


def test_options_are_cut_to_the_range_of_their_control():
    o = stats._options({"options": {"bins": 10 ** 9, "y": "bogus"}}, stats.HISTOGRAM_OPTIONS, stats.HISTOGRAM_ROWS)
    assert o == {"bins": stats.MAX_BINS, "y": "count"}
    assert stats._options({"options": {"bins": "7"}}, stats.HISTOGRAM_OPTIONS, stats.HISTOGRAM_ROWS)["bins"] == 7
    assert len(stats.histogram_bins(np.arange(1000.0), 10 ** 9)[0]) == stats.MAX_BINS
    o = stats._options({"options": {"level": 200, "show_mean": "yes"}}, {**stats.INTERVAL_OPTIONS, "show_mean": True},
                       stats.INTERVAL_ROWS + (("check", "show_mean", "Mean", ""),))
    assert o["level"] == 99.9 and o["show_mean"] is True
    assert stats._options({"options": {"sigma": 50}}, stats.CONTROL_OPTIONS, stats.CONTROL_ROWS)["sigma"] == 6.0


def test_the_y_title_uses_the_columns_that_are_drawn():
    empty = Column("E", np.array([np.nan, np.nan]), long_name="Empty", unit="mm")
    real = Column("R", np.array([1.0, 2.0, 3.0]), long_name="Real name", unit="mm")
    data = prepared("box-plot", [empty, real])
    assert data.titles[1] == "Real name (mm)" and data.x_labels[1] == ["R"]
    assert prepared("box-plot", [real, real]).titles[1] == "Value"


def test_the_color_key_stands_outside_the_frame_for_kde_2d():
    book, sheet = make_book()
    settings = plot_settings(book, sheet, columns_for(sheet, "kde-2d"), "kde-2d")
    graph, project = Graph("G", settings), Project(Folder("Project", [book]))
    scene = plot.build_scene(graph, project)
    image = QImage(QSize(1000, 760), QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    plot.draw_scene(scene, p, QRectF(0, 0, 1000, 760))
    p.end()
    s, origin = scene.fit(QRectF(0, 0, 1000, 760))
    f = scene.frame
    # A strip of the color bar lies right of the frame edge, and the frame has no key swatches in its top-right corner.
    x = int(origin.x() + (f.right() + 20) * s)
    column = [image.pixel(x, int(origin.y() + y * s)) for y in np.linspace(f.top(), f.bottom(), 40)]
    assert sum(c != 0xFFFFFFFF for c in column) >= 30
    inside = int(origin.x() + (f.right() - 8) * s)
    corner = [image.pixel(inside, int(origin.y() + y * s)) for y in np.linspace(f.top() + 25, f.top() + 100, 20)]
    assert sum(c == 0xFFFFFFFF for c in corner) >= 10
