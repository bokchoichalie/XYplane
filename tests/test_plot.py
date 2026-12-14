import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import copy

import numpy as np
import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QImageReader, QPainter
from PySide6.QtWidgets import QApplication

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import scale as sc
from xyplane.plot.data import ColumnIndex, resolve, resolve_series
from xyplane.plot.export import write_painted
from xyplane.plot import settings as st


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def project(qapp):
    x = np.linspace(0, 10, 21)
    sheet = Sheet("Sheet1", [
        Column("A", x, role="X", long_name="Time", unit="s"),
        Column("B", x ** 2, comments="Squared", unit="mm"),
        Column("C", np.sqrt(x) * 10),
        Column("D", np.full(21, 2.0), role="YErr"),
    ])
    return Project(Folder("Project", [Book("Book1", [sheet])]))


def series(kind="line+symbol", y="B", **extra):
    return {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": y, "kind": kind, **extra}


def graph_of(*items, **settings):
    return Graph("G", {"series": list(items), **settings})


def paint(graph, project, w=400, h=300):
    image = QImage(w, h, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    plot.render(graph, project, p, QRectF(0, 0, w, h))
    p.end()
    return image


def has_ink(image):
    return any(image.pixel(x, y) != 0xFFFFFFFF for x in range(image.width()) for y in range(image.height()))


# Axis math

def test_nice_step_values():
    assert sc.nice_step(10) == 2.0
    assert sc.nice_step(1) == 0.2
    assert sc.nice_step(100) == 20.0
    assert sc.nice_step(0) == 1.0


def test_auto_range_rounds_out():
    assert sc.auto_range(0.3, 9.2) == (0.0, 10.0)
    assert sc.auto_range(5, 5) == (2.0, 8.0)
    assert sc.auto_range(None, None) == (0.0, 1.0)
    assert sc.auto_range(0.02, 7000, "log10") == (0.01, 10000.0)
    assert sc.auto_range(3, 3, "log10") == (1.0, 10.0)


def test_auto_range_ends_are_ticks():
    rng = np.random.default_rng(1)
    for _ in range(300):
        lo = float(rng.normal(0, 10) * 10.0 ** int(rng.integers(-3, 4)))
        hi = lo + float(abs(rng.normal(0, 10)) * 10.0 ** int(rng.integers(-3, 4))) + 1e-9
        a, b = sc.auto_range(lo, hi)
        t = sc.make_ticks(a, b)
        assert a <= lo and b >= hi
        assert t.major[0] == pytest.approx(a) and t.major[-1] == pytest.approx(b), (lo, hi, a, b)


def test_data_extent_ignores_bad_values():
    assert sc.data_extent([[1, np.nan, 5], [-2]]) == (-2.0, 5.0)
    assert sc.data_extent([[-1, 0, 4, 40]], "log10") == (4.0, 40.0)
    assert sc.data_extent([[np.nan]]) is None


def test_linear_ticks_and_labels():
    t = sc.make_ticks(0, 10)
    assert t.major == [0, 2, 4, 6, 8, 10]
    assert t.minor == [1, 3, 5, 7, 9]
    assert sc.format_ticks(sc.make_ticks(0, 1)) == ["0.0", "0.2", "0.4", "0.6", "0.8", "1.0"]
    assert sc.format_ticks(sc.make_ticks(-1, 1)) [2] == "0.0"


def test_step_kept_only_while_it_gives_3_to_10_ticks():
    assert sc.make_ticks(0, 10, step=5).major == [0, 5, 10]
    assert sc.make_ticks(0, 10, step=0.1).step == 2.0
    assert sc.make_ticks(0, 100, step=100).step == 20.0


def test_log_ticks():
    t = sc.make_ticks(1, 1000, "log10")
    assert t.major == [1, 10, 100, 1000]
    assert 2 in t.minor and 900 in t.minor and 10 not in t.minor
    assert sc.format_ticks(t, "log10") == ["1", "10", "100", "1000"]
    wide = sc.make_ticks(1e-12, 1e12, "log10")
    assert len(wide.major) <= 10 and wide.minor == []


def test_unit_mapping_round_trip():
    for scale, lo, hi in (("linear", -5, 5), ("log10", 0.1, 1000)):
        v = np.array([lo, hi, (lo + hi) / 3])
        np.testing.assert_allclose(sc.from_unit(sc.to_unit(v, lo, hi, scale), lo, hi, scale), v)
    assert np.isnan(sc.to_unit([-1], 1, 10, "log10")[0])


def test_zoom_and_pan_keep_anchor():
    lo, hi = sc.zoom_range(0, 10, 2.0, 2.0)
    assert (hi - lo) == pytest.approx(5.0)
    assert (2.0 - lo) / (hi - lo) == pytest.approx(0.2)
    lo, hi = sc.zoom_range(1, 1000, 10, 1.15, "log10")
    assert (np.log10(10) - np.log10(lo)) / (np.log10(hi) - np.log10(lo)) == pytest.approx(1 / 3)
    assert sc.pan_range(0, 10, 0.1) == (1.0, 11.0)


# Render

@pytest.mark.parametrize("kind", ["line", "scatter", "line+symbol", "column", "bar", "area"])
def test_render_each_kind(project, kind):
    image = paint(graph_of(series(kind)), project)
    assert has_ink(image)


def test_render_error_bars_and_log_and_empty(project):
    g = graph_of(series("line+symbol", y_err="D"), series("scatter", y="C"),
                 layers=[{"y_scale": "log10", "x_range": [0, 12]}])
    assert has_ink(paint(g, project))
    assert has_ink(paint(Graph("empty"), project))
    assert has_ink(paint(graph_of(series(y="missing")), project))


def test_scene_ranges_titles_and_legend(project):
    scene = plot.build_scene(graph_of(series(), series(y="C")), project)
    x, y = scene.axes["x"], scene.axes["y"]
    assert (x.lo, x.hi) == (-2.0, 12.0)
    assert (y.lo, y.hi) == (-20.0, 120.0)
    assert x.title == "Time (s)" and y.title == "B (mm)"
    assert [r[0].name for r in scene.legend.rows] == ["Squared", "C"]
    scene = plot.build_scene(graph_of(series(), layers=[{"x_range": [2, 4], "x_title": "My X"}]), project)
    assert (scene.axes["x"].lo, scene.axes["x"].hi) == (2, 4) and scene.axes["x"].title == "My X"


def test_hidden_series_leaves_drawing_legend_and_range_but_keeps_colors(project):
    shown = plot.build_scene(graph_of(series(), series(y="C")), project)
    color_c = next(ss.style["color"] for ss in shown.series if ss.name == "C")
    scene = plot.build_scene(graph_of(series(hidden=True), series(y="C")), project)
    assert [ss.name for ss in scene.series] == ["C"]
    assert [r[0].name for r in scene.legend.rows] == ["C"]
    # C alone runs from 0 to about 31.6, so the automatic Y range drops from -20..120 to fit it.
    assert (scene.axes["y"].lo, scene.axes["y"].hi) == (-5.0, 35.0)
    assert scene.series[0].style["color"] == color_c
    assert scene.series_by_index(0) is None and scene.series_by_index(1) is scene.series[0]
    # The axis titles stay those of the first series while it is hidden.
    assert scene.axes["y"].title == shown.axes["y"].title == "B (mm)"


def test_default_frame_matches_design(project):
    scene = plot.build_scene(graph_of(series()), project)
    mm = st.PT_PER_MM
    assert scene.page_w == pytest.approx(272.29 * mm)
    assert scene.frame.width() == pytest.approx(185.76 * mm)
    assert scene.frame.left() == pytest.approx(55.26 * mm)
    s0 = st.series_style({}, 0, "line+symbol")
    assert s0["color"] == "#515151" and s0["linewidth"] == 0.5 and s0["markersize"] == 9.0
    assert st.series_style({}, 0, "line")["color"] == "#000000"
    assert st.series_style({}, 1, "line")["color"] == "#F14040"


def test_hit_test(project):
    scene = plot.build_scene(graph_of(series("line")), project)
    f = scene.frame
    assert scene.hit_test(QPointF(-5, -5)) is None
    assert scene.hit_test(QPointF(f.center().x(), f.top() + 10)) == ("frame",)
    assert scene.hit_test(QPointF(f.center().x(), f.bottom() + 30)) == ("axis", "x")
    assert scene.hit_test(QPointF(f.left() - 30, f.center().y())) == ("axis", "y")
    s = scene.series[0]
    j = len(s.px) // 2
    assert scene.hit_test(QPointF(s.px[j], s.py[j])) == ("series", 0)
    assert scene.hit_test(QPointF(scene.legend.rect.center())) == ("legend",)


def test_annotations_draw_and_hit(project):
    g = graph_of(series())
    for kind in st.ANNOTATION_TYPES:
        g.settings.setdefault("annotations", []).append(st.new_annotation(kind, g.settings))
    g.settings["annotations"][0]["x_mm"] = 20.0
    g.settings["annotations"][0]["y_mm"] = 190.0
    assert has_ink(paint(g, project))
    scene = plot.build_scene(g, project)
    assert [a.ann["name"] for a in scene.annotations] == ["Text 1", "Line 1", "Arrow 1", "Rectangle 1", "Ellipse 1"]
    b = scene.annotations[0].bounds
    assert scene.hit_test(b.center()) == ("annot", g.settings["annotations"][0]["id"])


def test_imported_settings_render(project):
    """The shape that import_opju writes: names, kinds like 'symbol', and style keys of the import."""
    g = Graph("Imported", {
        "short_name": "Graph1",
        "series": [
            {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "B", "kind": "symbol", "plot_type_id": 201, "layer": 0,
             "style": {"marker": "triangle_up", "markersize": 6.0, "color": "#FF0000", "marker_color": "#0000FF"}},
            {"book": "book1", "sheet": "sheet1", "x": "A", "y": "C", "kind": "line", "plot_type_id": 200, "layer": 0,
             "y_err": "D", "style": {"dash": "dash", "linewidth": 2.0, "color": "#00AA00"}},
            {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "C", "kind": "hist", "layer": 0, "style": {}},
        ],
        "layers": [{"x_range": [0.0, 10.0], "y_range": [0.0, 100.0], "x_scale": "linear", "y_scale": "linear",
                    "x_step": 2.5}],
    })
    scene = plot.build_scene(g, project)
    assert [s.kind for s in scene.series] == ["scatter", "line", "column"]
    assert scene.axes["x"].ticks.step == 2.5
    assert (scene.axes["y"].lo, scene.axes["y"].hi) == (0.0, 100.0)
    assert scene.series[1].err_a is not None
    assert has_ink(paint(g, project))
    g2 = Graph("empty layer", {"series": g.settings["series"], "layers": [{}]})
    assert has_ink(paint(g2, project))


def test_series_found_by_id(project):
    sheet = project.root.children[0].sheets[0]
    s = {"x_id": sheet.columns[0].id, "y_id": sheet.columns[2].id, "kind": "line"}
    scene = plot.build_scene(graph_of(s), project)
    assert scene.series[0].name == "C"


def test_series_with_id_ignores_new_column_of_same_name(project):
    sheet = project.root.children[0].sheets[0]
    old = sheet.columns[1]
    s = {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "B", "x_id": sheet.columns[0].id, "y_id": old.id,
         "kind": "line"}
    sheet.columns.remove(old)
    sheet.columns.append(Column("B", np.arange(21.0)))
    assert resolve_series(ColumnIndex(project), s) is None
    assert resolve(s, project)[3] is None
    assert not plot.build_scene(graph_of(s), project).series


def test_series_without_id_matches_by_name(project):
    book, sheet, xcol, ycol, ecol = resolve(series(y_err="D"), project)
    assert (book.name, sheet.name, xcol.name, ycol.name, ecol.name) == ("Book1", "Sheet1", "A", "B", "D")


def test_resolve_reads_names_from_ids(project):
    book = project.root.children[0]
    sheet = book.sheets[0]
    s = {"x_id": sheet.columns[0].id, "y_id": sheet.columns[2].id, "y_err_id": sheet.columns[3].id}
    b, sh, x, y, e = resolve(s, project)
    assert (b, sh, x.name, y.name, e.name) == (book, sheet, "A", "C", "D")


# Overlays

def red_pixels(image):
    return sum(1 for x in range(image.width()) for y in range(image.height())
               if (c := QColor(image.pixel(x, y))).red() > 200 and c.green() < 90 and c.blue() < 90)


def paint_with(graph, project, overlays, w=400, h=300):
    image = QImage(w, h, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    plot.render(graph, project, p, QRectF(0, 0, w, h), overlays=overlays)
    p.end()
    return image


def test_overlay_draws_above_the_series_without_changing_the_graph(project):
    g = graph_of(series("line", style={"color": "#0000FF", "linewidth": 1.0}))
    before = copy.deepcopy(g.settings)
    x = np.linspace(0, 10, 21)
    curve = {"x": x, "y": 100 - x * 5, "color": "#E53935", "width": 2.0}
    assert red_pixels(paint(g, project)) == 0
    assert red_pixels(paint_with(g, project, [curve])) > 50
    assert g.settings == before


def test_overlay_of_a_series_is_drawn_thicker_in_its_own_color(project):
    g = graph_of(series("line", style={"color": "#0000FF", "linewidth": 1.0}))
    plain = paint(g, project)
    thick = paint_with(g, project, [{"series": 0, "width": 3.0}])

    def blue(image):
        return sum(1 for x in range(image.width()) for y in range(image.height())
                   if QColor(image.pixel(x, y)).blue() > 200 and QColor(image.pixel(x, y)).red() < 90)
    assert blue(thick) > blue(plain)


def test_export_ignores_overlays(project, tmp_path):
    g = graph_of(series("line", style={"color": "#0000FF", "linewidth": 1.0}))
    image = plot.render_image(g, project, 100)
    assert red_pixels(image) == 0


# Export

@pytest.mark.parametrize("fmt,magic", [("png", b"\x89PNG"), ("svg", b"<?xml"), ("pdf", b"%PDF")])
def test_export_files(project, tmp_path, fmt, magic):
    path = tmp_path / f"g.{fmt}"
    plot.export(graph_of(series(y_err="D")), project, path, fmt, 72)
    data = path.read_bytes()
    assert data.startswith(magic) and len(data) > 500


def test_export_png_size_follows_dpi(project, tmp_path):
    path = tmp_path / "g.png"
    plot.export(graph_of(series()), project, path, "png", 300)
    image = QImage(str(path))
    assert (image.width(), image.height()) == (3216, 2462)
    assert image.dotsPerMeterX() == round(300 * 39.3701)


def test_export_tif_is_lzw_compressed(project, tmp_path):
    graph = graph_of(series())
    plot.export(graph, project, tmp_path / "g.tif", "tif", 150)
    plot.export(graph, project, tmp_path / "g.png", "png", 150)
    data = (tmp_path / "g.tif").read_bytes()
    assert data[:2] in (b"II", b"MM")
    reader = QImageReader(str(tmp_path / "g.tif"))
    assert reader.size().width() == QImage(str(tmp_path / "g.png")).width()
    raw_size = reader.size().width() * reader.size().height() * 4
    assert len(data) < raw_size / 4


def test_export_jpg(project, tmp_path):
    plot.export(graph_of(series()), project, tmp_path / "g.jpg", "jpg", 72)
    assert (tmp_path / "g.jpg").read_bytes().startswith(b"\xff\xd8")


def test_write_painted_all_formats(qapp, tmp_path):
    def paint_fn(p, rect):
        p.fillRect(rect.adjusted(2, 2, -2, -2), QColor("#336699"))

    for fmt in ("png", "svg", "pdf", "jpg", "tif"):
        path = write_painted(tmp_path / f"p.{fmt}", fmt, (144, 72), 100, paint_fn)
        assert path.stat().st_size > 100
    assert QImage(str(tmp_path / "p.png")).size().width() == 200


def test_export_unknown_format(project, tmp_path):
    with pytest.raises(ValueError):
        plot.export(graph_of(series()), project, tmp_path / "g.xyz", "xyz")


# Format copy

def test_format_style_and_all():
    g = {"series": [{"book": "B", "x": "A", "y": "B", "kind": "column", "style": {"color": "#111111"}},
                    {"book": "B", "x": "A", "y": "C", "style": {"color": "#222222"}}],
         "layers": [{"x_range": [0, 5], "x_scale": "log10", "x_title": "Secret", "x_labels": False}],
         "text": {"tick_pt": 12.0}, "legend": {"place": "outside_left"},
         "page": {"width_mm": 100.0}, "annotations": [{"id": "a", "type": "text"}]}
    style = st.extract_format(g, "style")
    full = st.extract_format(g, "all")
    assert "x_range" not in style["axes"]["x"] and style["axes"]["x"]["labels"] is False
    assert "page" not in style and "place" not in style["legend"] and "kinds" not in style
    assert full["axes"]["x"]["range"] == [0, 5] and full["axes"]["x"]["scale"] == "log10"
    assert full["page"]["width_mm"] == 100.0 and full["legend"]["place"] == "outside_left"
    for fmt in (style, full):
        assert "Secret" not in repr(fmt) and "book" not in repr(fmt)

    target = {"series": [{"book": "T", "x": "X", "y": "Y1", "style": {"color": "#999999"}},
                         {"book": "T", "x": "X", "y": "Y2", "style": {"color": "#888888"}},
                         {"book": "T", "x": "X", "y": "Y3", "style": {"color": "#777777"}}],
              "layers": [{"x_title": "Mine", "x_range": [1, 2]}], "annotations": []}
    st.apply_format(target, style)
    assert [s["style"] for s in target["series"]] == [{"color": "#111111"}, {"color": "#222222"}, {}]
    assert target["series"][0]["y"] == "Y1" and "kind" not in target["series"][0]
    assert target["layers"][0]["x_title"] == "Mine" and target["layers"][0]["x_range"] == [1, 2]
    assert target["text"]["tick_pt"] == 12.0

    st.apply_format(target, full)
    assert target["layers"][0]["x_range"] == [0, 5] and target["series"][0]["kind"] == "column"
    assert target["layers"][0]["x_title"] == "Mine"
    assert target["page"]["width_mm"] == 100.0


def test_set_path_and_delete():
    d = {"layers": [{}]}
    st.set_path(d, ("layers", 0, "x_range"), [1, 2])
    assert d == {"layers": [{"x_range": [1, 2]}]}
    st.set_path(d, ("layers", 0, "x_range"), st.DELETE)
    assert d == {"layers": [{}]}
    st.set_path(d, ("legend", "show"), False)
    assert d["legend"] == {"show": False}



def test_format_ticks_variants():
    t = sc.Ticks([0.0, 1000.0, 2500.0], step=500.0)
    assert sc.format_ticks(t, "linear", "thousands") == ["0", "1,000", "2,500"]
    assert sc.format_ticks(t, "linear", "decimal", 1) == ["0.0", "1000.0", "2500.0"]
    assert sc.format_ticks(t, "linear", "scientific", 1) == ["0", "1.0E+03", "2.5E+03"]
    assert sc.format_ticks(t, "linear", "engineering", 1) == ["0", "1.0E+3", "2.5E+3"]


def test_reverse_axis_grid_ticks_and_legend_order(project):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtCore import QRectF

    g = graph_of(
        series("line", y="B"),
        series("scatter", y="C"),
        layers=[{
            "x_reverse": True,
            "x_tick_dir": "both",
            "y_tick_dir": "out",
            "x_grid_major": True,
            "y_grid_minor": True,
            "x_label_format": "scientific",
            "x_label_decimals": 1,
            "x_label_rotation": 45.0,
        }],
        legend={"show": True, "order": [1, 0], "hidden": [0]},
    )
    scene = plot.build_scene(g, project)
    assert scene.axes["x"].pos(0.0) > scene.axes["x"].pos(10.0)
    assert [ss.index for ss, _ in scene.legend.rows] == [1]

    img = QImage(400, 300, QImage.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    plot.draw_scene(scene, p, QRectF(0, 0, 400, 300))
    p.end()
