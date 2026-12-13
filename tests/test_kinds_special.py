"""Special coordinate kinds (xyplane.plot.kinds.special): coordinate transforms, the picker tiles, drawing,
hit tests, Properties sections and the .xyp round trip."""

import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import kinds, statistical
from xyplane.plot.kinds import special
from xyplane.ui import picker as picker_mod
from xyplane.ui import theme
from xyplane.ui.graph import create_graph, install, install_kind_buttons
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.picker import BY_ID, plot_settings, unavailable_reason

SQRT3_2 = math.sqrt(3) / 2


class FakeSheetEditor(QWidget):
    editor_kind = "book"

    def __init__(self, book):
        super().__init__()
        self.book = book

    def selected_columns(self):
        return None


def make_book():
    theta = np.arange(0.0, 360.0, 10.0)
    rng = np.random.default_rng(4)
    parts = rng.dirichlet([2, 3, 4], 40) * 100
    grid_t, grid_r = np.meshgrid(np.linspace(0, 330, 12), np.linspace(1, 5, 5))
    vx, vy = np.meshgrid(np.arange(1.0, 5), np.arange(1.0, 4))
    sheet = Sheet("Sheet1", [
        Column("Angle", theta, role="X"),
        Column("Gain", 2 + np.cos(np.radians(3 * theta))),
        Column("R", np.linspace(0.5, 3, 20)),
        Column("X", np.linspace(-1, 2, 20)),
        Column("Sand", parts[:, 0]),
        Column("Silt", parts[:, 1]),
        Column("Clay", parts[:, 2]),
        Column("Strength", 10 * parts[:, 0] + parts[:, 1], role="Z"),
        Column("PT", grid_t.ravel(), role="X"),
        Column("PR", grid_r.ravel()),
        Column("PZ", (grid_r * np.cos(np.radians(grid_t))).ravel(), role="Z"),
        Column("VX", vx.ravel(), role="X"),
        Column("VY", vy.ravel()),
        Column("Dir", 20 * vx.ravel() + 10 * vy.ravel()),
        Column("Len", 0.5 + 0.1 * vy.ravel()),
        Column("Label", np.array(["a", "b"] * 6 + ["c"] * 6), role="Label"),
    ])
    return Book("Book1", [sheet]), sheet


def col(sheet, name):
    return next(c for c in sheet.columns if c.name == name)


# tile id, kind, selected columns
CASES = {
    "Polar": ("polar", ("Angle", "Gain")),
    "Polar_Contour": ("polar-contour", ("PT", "PR", "PZ")),
    "Smith_Chart": ("smith", ("R", "X")),
    "Ternary": ("ternary", ("Sand", "Silt", "Clay")),
    "Ternary_Contour": ("ternary-contour", ("Sand", "Silt", "Clay", "Strength")),
    "Vector": ("vector", ("VX", "VY", "Dir", "Len")),
}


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
    """The number of pixels that are not white."""
    bits = np.frombuffer(image.constBits(), dtype=np.uint32).reshape(image.height(), image.bytesPerLine() // 4)
    return int(np.count_nonzero(bits[:, :image.width()] != 0xFFFFFFFF))


# Coordinates

def test_polar_to_xy_places_angles_counterclockwise_from_the_right():
    x, y = special.polar_to_xy([0, 90, 180], [1, 2, 1], 0, 2)
    assert np.allclose(x, [0.5, 0, -0.5], atol=1e-12) and np.allclose(y, [0, 1, 0], atol=1e-12)


def test_polar_to_xy_direction_zero_unit_and_center():
    x, y = special.polar_to_xy(90, 2, 0, 2, direction=-1)
    assert (round(float(x), 12), round(float(y), 12)) == (0.0, -1.0)
    x, y = special.polar_to_xy(0, 2, 0, 2, zero=90)
    assert (round(float(x), 12), round(float(y), 12)) == (0.0, 1.0)
    x, y = special.polar_to_xy(math.pi, 1, 0, 1, unit="radians")
    assert (round(float(x), 12), round(float(y), 12)) == (-1.0, 0.0)
    x, y = special.polar_to_xy(45, 1, 1, 3)
    assert (float(x), float(y)) == (0.0, 0.0)
    x, y = special.polar_to_xy(0, -5, 1, 3)
    assert float(x) == 0.0


def test_ternary_fractions_sum_to_one_and_ignore_the_scale():
    a, b, c = special.normalize_ternary([1, 20], [1, 30], [2, 50])
    assert np.allclose(a, [0.25, 0.2]) and np.allclose(b, [0.25, 0.3]) and np.allclose(c, [0.5, 0.5])
    x1, y1 = special.ternary_xy([20], [30], [50])
    x2, y2 = special.ternary_xy([2], [3], [5])
    assert np.allclose(x1, x2) and np.allclose(y1, y2)


def test_ternary_vertices_and_center():
    for parts, expected in (((1, 0, 0), (0.5, SQRT3_2)), ((0, 1, 0), (0, 0)), ((0, 0, 1), (1, 0)),
                            ((1, 1, 1), (0.5, SQRT3_2 / 3))):
        x, y = special.ternary_xy([parts[0]], [parts[1]], [parts[2]])
        assert (float(x[0]), float(y[0])) == pytest.approx(expected)


def test_ternary_rows_that_cannot_be_placed_become_nan():
    x, y = special.ternary_xy([1, -1, 0, np.nan], [1, 2, 0, 1], [1, 2, 0, 1])
    assert np.isfinite(x[0]) and np.isnan(x[1:]).all() and np.isnan(y[1:]).all()


def test_smith_circles():
    assert special.smith_r_circle(1.0) == ((0.5, 0.0), 0.5)
    assert special.smith_r_circle(0.0) == ((0.0, 0.0), 1.0)
    assert special.smith_x_circle(1.0) == ((1.0, 1.0), 1.0)
    assert special.smith_x_circle(-2.0) == ((1.0, -0.5), 0.5)


def test_impedance_maps_onto_its_smith_circles():
    assert special.impedance_to_gamma(1, 0) == 0
    assert special.impedance_to_gamma(0, 0) == -1
    assert special.impedance_to_gamma(0, 1) == pytest.approx(1j)
    g = complex(special.impedance_to_gamma(2.0, 1.0))
    (cx, cy), radius = special.smith_r_circle(2.0)
    assert math.hypot(g.real - cx, g.imag - cy) == pytest.approx(radius)
    (cx, cy), radius = special.smith_x_circle(1.0)
    assert math.hypot(g.real - cx, g.imag - cy) == pytest.approx(radius)


def test_vector_tips():
    tx, ty = special.vector_tips([1.0, 0.0], [1.0, 0.0], [0.0, 90.0], [2.0, 3.0])
    assert np.allclose(tx, [3, 0], atol=1e-12) and np.allclose(ty, [1, 3], atol=1e-12)
    tx, ty = special.vector_tips([0.0], [0.0], [math.pi / 2], [2.0], "radians", 0.5)
    assert (round(float(tx[0]), 12), round(float(ty[0]), 12)) == (0.0, 1.0)


# The kinds

def test_the_six_kinds_are_registered_and_their_tiles_are_on():
    for tile, (kind, _) in CASES.items():
        assert kinds.has(kind)
        assert BY_ID[tile].kind == kind and BY_ID[tile].implemented
    assert kinds.get("vector").axes == "cartesian"
    assert all(kinds.get(k).axes == "none" for k in ("polar", "polar-contour", "smith", "ternary", "ternary-contour"))


def test_tiles_say_what_they_need():
    _, sheet = make_book()
    names = lambda *n: [col(sheet, x) for x in n]
    assert unavailable_reason(BY_ID["Polar"], names("Label")) == "Needs a Y column."
    assert unavailable_reason(BY_ID["Polar"], names("Gain")) == ""
    assert unavailable_reason(BY_ID["Polar_Contour"], names("Angle", "Gain")) == "Needs numeric X, Y and Z columns."
    assert unavailable_reason(BY_ID["Smith_Chart"], names("R")) == "Needs two Y columns."
    assert unavailable_reason(BY_ID["Ternary"], names("Sand", "Silt")) == "Needs three numeric columns."
    assert unavailable_reason(BY_ID["Ternary_Contour"], names("Sand", "Silt", "Clay")) == \
        "Needs three component columns and a Z column."
    assert unavailable_reason(BY_ID["Vector"], names("VX")) == "Needs angle and length columns."
    assert unavailable_reason(BY_ID["Vector"], names("Dir", "Len")) == ""


def test_input_columns_follow_the_roles():
    _, sheet = make_book()
    pick = lambda kind, *n: [c.name for c in kinds.get(kind).inputs([col(sheet, x) for x in n])]
    assert pick("polar", "Angle", "Gain", "R") == ["Angle", "Gain", "R"]
    assert pick("polar", "Gain", "R") == ["Gain", "R"]
    assert pick("polar-contour", "PZ", "PR", "PT") == ["PT", "PR", "PZ"]
    assert pick("smith", "R", "X", "Gain") == ["R", "X"]
    assert pick("ternary", "Sand", "Strength", "Silt", "Clay") == ["Sand", "Silt", "Clay"]
    assert pick("ternary-contour", "Strength", "Sand", "Silt", "Clay") == ["Sand", "Silt", "Clay", "Strength"]
    assert pick("vector", "Dir", "Len") == ["Dir", "Len"]


def prepared(kind, names, **options):
    _, sheet = make_book()
    cols = [col(sheet, n) for n in names]
    spec = {"kind": kind, "columns": [c.id for c in cols], "options": options}
    return statistical.prepare(spec, kinds.get(kind).inputs(cols))


def test_polar_options_turn_and_mirror_the_curve():
    ccw = prepared("polar", ("Angle", "Gain")).geometry.series[0]
    cw = prepared("polar", ("Angle", "Gain"), direction="cw").geometry.series[0]
    assert np.allclose(ccw[1], cw[1]) and np.allclose(ccw[2], -cw[2])
    top = prepared("polar", ("Angle", "Gain"), zero=90.0).geometry.series[0]
    assert np.allclose(top[1], -ccw[2]) and np.allclose(top[2], ccw[1])


def test_polar_radius_range_is_auto_or_manual():
    auto = prepared("polar", ("Angle", "Gain")).geometry
    assert auto.lo == 0 and auto.hi >= 3
    manual = prepared("polar", ("Angle", "Gain"), r_auto=False, r_min=0.0, r_max=10.0).geometry
    assert (manual.lo, manual.hi) == (0.0, 10.0)
    # A range that is not valid falls back to the automatic one.
    assert prepared("polar", ("Angle", "Gain"), r_auto=False, r_min=5.0, r_max=1.0).geometry.hi == auto.hi


def test_polar_with_one_column_spreads_the_rows_around_the_circle():
    series = prepared("polar", ("Gain",)).geometry.series[0]
    assert len(series[1]) == 36


def test_smith_input_modes():
    z = prepared("smith", ("R", "X")).geometry
    g = prepared("smith", ("R", "X"), input="gamma").geometry
    gamma = special.impedance_to_gamma(col(make_book()[1], "R").values, col(make_book()[1], "X").values)
    assert np.allclose(z.x, gamma.real) and np.allclose(z.y, gamma.imag)
    assert np.allclose(g.x, col(make_book()[1], "R").values)


def test_vector_extents_cover_arrow_tips_and_columns_count_changes_the_origin():
    sheet = make_book()[1]
    data = prepared("vector", ("VX", "VY", "Dir", "Len"))
    g = data.geometry
    angle, length = col(sheet, "Dir").values, col(sheet, "Len").values
    assert np.allclose(g.tx - g.x, length * np.cos(np.radians(angle)))
    assert np.allclose(g.ty - g.y, length * np.sin(np.radians(angle)))
    assert len(data.extents[0]) == 2 * len(g.x)
    scaled = prepared("vector", ("VX", "VY", "Dir", "Len"), length_scale=2.0).geometry
    assert np.allclose(scaled.tx - scaled.x, 2 * (g.tx - g.x))
    two = prepared("vector", ("Dir", "Len")).geometry
    assert np.allclose(two.y, 0) and np.allclose(two.x, np.arange(1, len(two.x) + 1))


def test_ternary_contour_needs_noncollinear_points():
    same = [Column(n, np.ones(5)) for n in "abc"] + [Column("z", np.arange(5.0), role="Z")]
    with pytest.raises(ValueError):
        statistical.prepare({"kind": "ternary-contour", "columns": [], "options": {}}, same)


def test_nothing_finite_raises_value_error():
    bad = Column("Gain", np.array([np.nan, np.nan]))
    with pytest.raises(ValueError):
        statistical.prepare({"kind": "polar", "columns": [], "options": {}}, [bad])


# Graphs

@pytest.mark.parametrize("tile", list(CASES))
def test_tile_makes_a_graph_that_draws_and_survives_save_and_open(window, tile, tmp_path):
    kind, names = CASES[tile]
    book, sheet = window.book, window.sheet
    graph = create_graph(window, book, sheet, [col(sheet, n) for n in names], kind)
    assert graph.settings["stat_plot"]["kind"] == kind
    assert graph.settings["stat_plot"]["options"] == kinds.get(kind).options
    scene = plot.build_scene(graph, window.project)
    assert scene.statistical is not None and scene.statistical.plot_kind is kinds.get(kind)
    image = paint(graph, window.project)
    assert inked(image) > 1500

    path = tmp_path / f"{tile}.xyp"
    assert window.save_project(path) and window.open_project(path)
    reopened = next(n for n in iter_nodes(window.project.root) if isinstance(n, Graph))
    assert reopened.settings["stat_plot"] == graph.settings["stat_plot"]
    assert paint(reopened, window.project) == image


@pytest.mark.parametrize("tile", [t for t in CASES if t != "Vector"])
def test_circular_and_triangular_kinds_hide_the_axes(tile):
    book, sheet = make_book()
    kind, names = CASES[tile]
    graph = Graph("G", plot_settings(book, sheet, [col(sheet, n) for n in names], kind))
    scene = plot.build_scene(graph, Project(Folder("Project", [book])))
    assert all(not a.show_line and not a.show_ticks and not a.show_labels for a in scene.axes.values())


@pytest.mark.parametrize("tile", [t for t in CASES if t != "Vector"])
def test_hit_picks_the_chart_and_the_page_outside_it(tile):
    book, sheet = make_book()
    kind, names = CASES[tile]
    graph = Graph("G", plot_settings(book, sheet, [col(sheet, n) for n in names], kind))
    scene = plot.build_scene(graph, Project(Folder("Project", [book])))
    kind_hit = kinds.get(kind).hit
    reserve = special.KEY_STRIP if "contour" in kind else 0.0
    if "ternary" not in kind:
        cx, cy, _ = special._disc(scene, reserve)
        inside = QPointF(cx, cy)
    else:
        left, base, s = special._triangle(scene, reserve)
        inside = QPointF(left + s / 2, base - s * 0.3)
    assert kind_hit(scene, inside, None) == ("frame",)
    corner = QPointF(scene.frame.left() + 2, scene.frame.top() + 2)
    # The frame holds the chart only in part. Blank space inside it is the page.
    assert kind_hit(scene, corner, None) == ("page",)
    assert kind_hit(scene, QPointF(scene.frame.right() + 5, scene.frame.top() + 2), None) is None
    assert scene.hit_test(inside) == ("frame",)
    assert scene.hit_test(corner) == ("page",)


def test_options_appear_as_a_section_with_the_frame(window):
    book, sheet = window.book, window.sheet
    for tile, section in (("Polar", "Polar"), ("Polar_Contour", "Polar Contour"), ("Smith_Chart", "Smith Chart"),
                          ("Ternary", "Ternary"), ("Ternary_Contour", "Ternary Contour"), ("Vector", "Vector")):
        kind, names = CASES[tile]
        create_graph(window, book, sheet, [col(sheet, n) for n in names], kind)
        editor = window.current_editor()
        editor.select(("frame",))
        assert section in editor.properties.section_names()
        assert BY_ID[tile].label == section


def test_changing_an_option_in_properties_redraws_the_graph(window):
    book, sheet = window.book, window.sheet
    graph = create_graph(window, book, sheet, [col(sheet, "Angle"), col(sheet, "Gain")], "polar")
    editor = window.current_editor()
    editor.select(("frame",))
    editor.properties.show_section("Polar")
    before = paint(graph, window.project)
    assert editor.set_value(("stat_plot", "options", "direction"), "cw", "Change direction")
    assert graph.settings["stat_plot"]["options"]["direction"] == "cw"
    assert paint(graph, window.project) != before
    editor.properties.section("Polar").load()


# Review fixes

def scene_of(kind, names, window=None, **settings):
    book, sheet = make_book()
    graph = Graph("G", {**plot_settings(book, sheet, [col(sheet, n) for n in names], kind), **settings})
    return plot.build_scene(graph, Project(Folder("Project", [book]))), graph, book


def test_the_polar_legend_follows_the_legend_setting_and_the_curve_width():
    from unittest.mock import MagicMock
    scene, graph, book = scene_of("polar", ("Angle", "Gain"))
    p = MagicMock()
    special._draw_polar(p, scene, scene.statistical.geometry)
    calls = [c for c in p.mock_calls if c[0] in ("setPen", "drawLine")]
    last = max(i for i, c in enumerate(calls) if c[0] == "drawLine")
    sample, curve = calls[last - 1].args[0], next(c.args[0] for c in calls if c[0] == "setPen" and
                                                  abs(c.args[0].widthF() - special.LINE_WIDTH) < 1e-9)
    assert sample.widthF() == curve.widthF() == special.LINE_WIDTH
    off, graph_off, book = scene_of("polar", ("Angle", "Gain"), legend={"show": False})
    hidden = MagicMock()
    special._draw_polar(hidden, off, off.statistical.geometry)
    assert sum(c[0] == "drawLine" for c in hidden.mock_calls) < sum(c[0] == "drawLine" for c in p.mock_calls)
    assert kinds.get("polar").legend and graph.settings["legend"] == {"show": True}


def test_clicks_in_the_frame_outside_the_chart_do_not_pick_the_frame():
    for kind, names in (("polar", ("Angle", "Gain")), ("ternary", ("Sand", "Silt", "Clay"))):
        scene = scene_of(kind, names)[0]
        corner = QPointF(scene.frame.left() + 2, scene.frame.bottom() - 2)
        assert scene.hit_test(corner) == ("page",)
        assert scene.hit_test(QPointF(-5, -5)) is None


def test_ternary_corners_carry_one_label_each(monkeypatch):
    texts = []

    class Silent:
        def draw(self, p):
            pass

    def record(scene, text, *args, **kwargs):
        texts.append(text)
        return Silent()

    monkeypatch.setattr(special, "_label", record)
    scene = scene_of("ternary", ("Sand", "Silt", "Clay"))[0]
    from unittest.mock import MagicMock
    special._draw_ternary_frame(MagicMock(), scene, scene.statistical.geometry, 0.0)
    assert texts.count("100") == 3 and "0" not in texts
    assert sorted(set(texts)) == ["100", "20", "40", "60", "80"]


def test_points_at_one_position_average_in_the_contours():
    uv = np.array([[0.0, 0.0], [0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
    unique, heights, triangles = special._triangulate(uv, np.array([2.0, 4.0, 1.0, 1.0, 1.0]))
    assert len(unique) == 4 and heights[np.all(unique == 0, axis=1)][0] == 3

    cols = [Column("T", np.array([0.0, 0.0, 90, 180, 270]), role="X"), Column("R", np.array([1.0, 1, 1, 1, 1]), role="Y"),
            Column("Z", np.array([2.0, 6, 1, 1, 1]), role="Z")]
    g = kinds.get("polar-contour").prepare({"options": {}}, cols).geometry
    assert len(g.z) == 4 and g.z[g.xy[:, 0] > 0.1].tolist() == [4.0]

    # Rows 0 and 1 are the same composition at different totals.
    parts = [Column("a", np.array([1.0, 10, 1, 0, 3]), role="X"), Column("b", np.array([1.0, 10, 0, 1, 1]), role="Y"),
             Column("c", np.array([2.0, 20, 1, 1, 1]), role="Y"), Column("v", np.array([2.0, 4, 8, 8, 5]), role="Z")]
    g = kinds.get("ternary-contour").prepare({"options": {}}, parts).geometry
    assert len(g.z) == 4 and sorted(g.z.tolist()) == [3.0, 5.0, 8.0, 8.0]


def test_axis_titles_are_the_long_name_with_the_unit():
    sheet = make_book()[1]
    col(sheet, "Angle").long_name, col(sheet, "Angle").unit = "Heading", "deg"
    col(sheet, "Gain").long_name, col(sheet, "Gain").unit = "Antenna gain", "dB"
    assert special._title(col(sheet, "Angle")) == "Heading (deg)"
    data = kinds.get("polar").prepare({"options": {}}, [col(sheet, "Angle"), col(sheet, "Gain")])
    assert data.titles == ("Heading (deg)", "Antenna gain (dB)")
    col(sheet, "Sand").unit = "%"
    ternary = kinds.get("ternary").prepare({"options": {}}, [col(sheet, n) for n in ("Sand", "Silt", "Clay")])
    assert ternary.geometry.names == ["Sand (%)", "Silt", "Clay"]


def test_a_bad_option_value_never_stops_a_special_drawing():
    for kind, names in (("polar", ("Angle", "Gain")), ("polar-contour", ("PT", "PR", "PZ")), ("smith", ("R", "X")),
                        ("ternary", ("Sand", "Silt", "Clay")), ("ternary-contour", ("Sand", "Silt", "Clay", "Strength")),
                        ("vector", ("VX", "VY", "Dir", "Len"))):
        for bad in ("abc", None, float("inf"), [2], 1e12):
            scene, graph, book = scene_of(kind, names)
            graph.settings["stat_plot"]["options"] = {k: bad for k in kinds.get(kind).options}
            image = paint(graph, Project(Folder("Project", [book])))
            assert inked(image) > 500, (kind, bad)
    o = kinds.read_options({"options": {"zero": 45, "r_min": "x", "r_max": 5e12, "direction": "up"}},
                           special.POLAR_OPTIONS, special.POLAR_ROWS)
    assert (o["zero"], o["r_min"], o["r_max"], o["direction"]) == (0.0, 0.0, 1e9, "ccw")


def test_vector_says_what_columns_it_needs_and_in_what_order():
    assert kinds.get("vector").needs == "Needs angle and length columns."
    notes = [row[3] for row in special.VECTOR_ROWS if row[0] == "note"]
    assert len(notes) == 1 and "X, Y, angle, length" in notes[0]


def test_undo_text_is_change_and_the_row_label(window):
    book, sheet = window.book, window.sheet
    create_graph(window, book, sheet, [col(sheet, "Angle"), col(sheet, "Gain")], "polar")
    editor = window.current_editor()
    texts = []
    original = editor.set_value
    editor.set_value = lambda path, value, text, key=None: (texts.append(text), original(path, value, text, key))[1]
    editor.select(("frame",))
    editor.properties.show_section("Polar")
    editor.properties.section("Polar").field("Radius min").setValue(1.0)
    assert texts == ["Change Radius min"]
