"""The 2D plot types Drop Lines, Line Series, Fill Between, Grouped Columns and Floating Column, the Direction
and Stack options of Columns, and the Border and Drop lines sections."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import settings as st
from xyplane.plot.data import resolve_series, ColumnIndex
from xyplane.ui import picker as picker_mod
from xyplane.ui import properties as props_mod
from xyplane.ui import theme
from xyplane.ui.graph import GraphEditor, install, install_kind_buttons
from xyplane.ui.mainwindow import MainWindow
from PySide6.QtWidgets import QWidget

from xyplane.ui.kit import KitButton


class FakeSheetEditor(QWidget):
    """Stands in for the sheet tab: it only offers selected_columns()."""

    editor_kind = "book"

    def __init__(self, book):
        super().__init__()
        self.book = book

    def selected_columns(self):
        return None


X =np.arange(1.0, 7.0)


def make_book():
    sheet = Sheet("Sheet1", [
        Column("A", X, role="X"),
        Column("B", np.array([2.0, 3.0, 5.0, 4.0, 6.0, 7.0])),
        Column("BErr", np.full(6, 0.5), role="YErr"),
        Column("C", np.array([1.0, 2.0, 2.5, 3.0, 3.5, 4.0])),
        Column("CErr", np.full(6, 0.25), role="YErr"),
        Column("D", np.array([4.0, 5.0, 8.0, 6.0, 9.0, 10.0])),
        Column("L", np.array(["a", "b", "a", "b", "a", "b"]), role="Label"),
    ])
    return Book("Book1", [sheet]), sheet


def col(sheet, name):
    return next(c for c in sheet.columns if c.name == name)


def ser(kind, y="B", **extra):
    return {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": y, "kind": kind, "style": {}, **extra}


def scene_of(*series, **settings):
    book, _ = make_book()
    project = Project(Folder("Project", [book]))
    graph = Graph("G", {"series": list(series), **settings})
    return plot.build_scene(graph, project), graph, project


def render_pixels(graph, project, w=500, h=380):
    image = QImage(w, h, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    scene = plot.render(graph, project, p, QRectF(0, 0, w, h))
    p.end()
    return image, scene


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


# Kinds and what they need

def test_new_kinds_are_known_and_old_ones_stay():
    for kind in ("drop_lines", "line_series", "fill_between", "grouped_columns", "floating_column"):
        assert st.canon_kind(kind) == kind and kind in st.KIND_LABELS
    assert st.canon_kind("bar") == "bar" and st.canon_kind("hist") == "column"
    assert st.canon_kind("nonsense") == "line+symbol"


def test_each_y_uses_the_nearest_x_on_its_left_and_the_chips_number_the_pairs():
    from xyplane.model import role_tags
    cols = [Column("T0", [5.0, 6.0]), Column("X1", [0.0, 1.0], role="X"), Column("A", [1.0, 2.0]),
            Column("AErr", [0.1, 0.1], role="YErr"), Column("X2", [2.0, 3.0], role="X"), Column("B", [3.0, 4.0]),
            Column("C", [5.0, 6.0]), Column("L", ["a", "b"], role="Label")]
    sheet = Sheet("S", cols)
    book = Book("Bk", [sheet])
    by = {c.name: c for c in cols}
    pairs = {s["y"]: s["x"] for s in st.make_series(book, sheet, cols, "scatter")}
    # T0 has no X on its left, so it takes the first X.
    assert pairs == {"T0": "X1", "A": "X1", "B": "X2", "C": "X2"}
    # Selected X columns win over the sheet: with only X1 chosen, B is drawn against X1.
    assert st.make_series(book, sheet, [by["X1"], by["B"]], "scatter")[0]["x"] == "X1"
    # Without a selected X, B still finds X2 in the sheet.
    assert st.make_series(book, sheet, [by["B"]], "scatter")[0]["x"] == "X2"
    assert role_tags(cols) == ["Y", "X1", "Y1", "YErr1", "X2", "Y2", "Y2", "Label"]
    assert role_tags([by["X1"], by["A"]]) == ["X", "Y"]


def test_the_legend_takes_the_legend_row_then_the_title_then_the_name():
    from xyplane.model import legend_text
    assert legend_text(Column("B", [1.0], long_name="Force", comments="Run 1")) == "Run 1"
    assert legend_text(Column("B", [1.0], long_name="Force")) == "Force"
    assert legend_text(Column("B", [1.0])) == "B"


def test_make_series_gives_each_kind_the_columns_it_needs():
    book, sheet = make_book()
    cols = [col(sheet, n) for n in ("A", "B", "BErr", "C", "CErr", "D", "L")]
    two = st.make_series(book, sheet, cols, "fill_between")
    assert len(two) == 1 and two[0]["y2_id"] == col(sheet, "C").id and "y_err_id" not in two[0]
    floating = st.make_series(book, sheet, cols, "floating_column")
    assert floating[0]["y2"] == "C" and "y_err_id" not in floating[0]
    grouped = st.make_series(book, sheet, cols, "grouped_columns")
    assert [s["kind"] for s in grouped] == ["grouped_columns"] * 3
    lines = st.make_series(book, sheet, cols, "line_series")
    assert all(s["label_id"] == col(sheet, "L").id for s in lines)
    assert st.make_series(book, sheet, cols, "drop_lines")[0]["y_err_id"] == col(sheet, "BErr").id
    no_label = Sheet("S", [col(sheet, "A"), col(sheet, "B")])
    with pytest.raises(ValueError, match="Label"):
        st.make_series(book, no_label, no_label.columns, "line_series")
    with pytest.raises(ValueError, match="two Y"):
        st.make_series(book, sheet, [col(sheet, "A"), col(sheet, "B")], "fill_between")
    with pytest.raises(ValueError, match="two Y"):
        st.make_series(book, sheet, [col(sheet, "A"), col(sheet, "B")], "grouped_columns")


# Drawing

def test_drop_lines_draw_a_line_from_each_point_to_the_axis():
    scene, graph, project = scene_of(ser("drop_lines"))
    ss = scene.series[0]
    assert ss.kind == "drop_lines" and ss.base == scene.frame.bottom() and ss.base_x == scene.frame.left()
    image, _ = render_pixels(graph, project)
    scatter_image, _ = render_pixels(*scene_of(ser("scatter"))[1:])
    s, origin = scene.fit(QRectF(0, 0, 500, 380))

    def ink_below(img, j):
        x = int(origin.x() + ss.px[j] * s)
        # Stops above the inward tick marks of the X axis.
        y0, y1 = int(origin.y() + ss.py[j] * s) + 8, int(origin.y() + scene.frame.bottom() * s) - 12
        return sum(img.pixel(x + dx, y) != 0xFFFFFFFF for y in range(y0, y1) for dx in (-1, 0, 1))
    assert ink_below(image, 2) > 10 and ink_below(scatter_image, 2) == 0


def test_drop_lines_to_y_axis_and_both():
    for target, expect_x, expect_y in (("y", False, True), ("both", True, True)):
        scene, graph, project = scene_of(ser("drop_lines", style={"drop_to": target, "drop_dash": "solid", "drop_width": 1.5}))
        ss = scene.series[0]
        image, _ = render_pixels(graph, project)
        s, origin = scene.fit(QRectF(0, 0, 500, 380))
        j = 3
        px, py = origin.x() + ss.px[j] * s, origin.y() + ss.py[j] * s
        below = image.pixel(int(px), int((py + origin.y() + scene.frame.bottom() * s) / 2)) != 0xFFFFFFFF
        left = image.pixel(int((px + origin.x() + scene.frame.left() * s) / 2), int(py)) != 0xFFFFFFFF
        assert (below, left) == (expect_x, expect_y)


def test_line_series_splits_the_curves_by_label():
    scene, graph, project = scene_of(ser("line_series", label="L"))
    d = resolve_series(ColumnIndex(project), graph.settings["series"][0])
    assert list(d.labels) == ["a", "b", "a", "b", "a", "b"]
    assert [s.name for s in scene.series] == ["a", "b"] and all(s.index == 0 for s in scene.series)
    a, b = scene.series
    assert list(a.rows) == [0, 2, 4] and list(b.rows) == [1, 3, 5]
    assert a.style["color"] != b.style["color"]
    assert len(a.px) == 3
    assert scene.legend is not None and [r[0].name for r in scene.legend.rows] == ["a", "b"]
    # A point of the second curve reports its sheet row.
    hit = scene.nearest_point(QPointF(b.px[1], b.py[1]))
    assert hit.point_index == 3 and hit.series_name == "b"


def test_line_series_without_a_label_column_is_one_curve():
    scene, *_ = scene_of(ser("line_series"))
    assert len(scene.series) == 1 and scene.series[0].rows is None


def test_line_series_with_an_empty_numeric_label_column_is_one_curve():
    book, sheet = make_book()
    sheet.columns[-1] = Column("L", np.array([]), role="Label")
    project = Project(Folder("Project", [book]))
    d = resolve_series(ColumnIndex(project), ser("line_series", label="L"))
    assert list(d.labels) == [""] * 6
    scene = plot.build_scene(Graph("G", {"series": [ser("line_series", label="L")]}), project)
    assert len(scene.series) == 1


def test_legend_hidden_and_order_count_series_not_curves():
    scene, graph, project = scene_of(ser("line_series", label="L"), ser("line", y="C"))
    assert [r[0].name for r in scene.legend.rows] == ["a", "b", "C"]
    graph.settings["legend"] = {"hidden": [1]}
    assert [r[0].name for r in plot.build_scene(graph, project).legend.rows] == ["a", "b"]
    graph.settings["legend"] = {"hidden": [0]}
    assert [r[0].name for r in plot.build_scene(graph, project).legend.rows] == ["C"]
    graph.settings["legend"] = {"order": [1, 0]}
    assert [r[0].name for r in plot.build_scene(graph, project).legend.rows] == ["C", "a", "b"]


def z_scene(color_by):
    sheet = Sheet("Sheet1", [
        Column("A", X, role="X"),
        Column("B", X * 2),
        Column("L", np.array(["a", "b", "c"] * 2), role="Label"),
        Column("Z", np.array([10.0, 30.0, 20.0, 10.0, 30.0, 20.0]), role="Z"),
    ])
    project = Project(Folder("Project", [Book("Book1", [sheet])]))
    series = ser("line_series", label="L", style={"color_by": sheet.columns[3].id} if color_by else {})
    graph = Graph("G", {"series": [series]})
    return plot.build_scene(graph, project), sheet, graph, project


def test_line_series_color_by_colors_each_curve_by_its_mean_z():
    plain, *_ = z_scene(False)
    assert all(s.marks is None for s in plain.series)
    scene, sheet, graph, project = z_scene(True)
    a, b, c = scene.series
    hue = lambda ss: QColor(ss.style["color"]).hueF()
    # The height color runs from blue (low) through green to red (high).
    assert hue(a) > hue(c) > hue(b)
    assert [ss.marks["color_key"][:2] for ss in scene.series] == [(10.0, 30.0)] * 3
    assert scene.series[0].marks["color_key"][2] is sheet.columns[3]
    assert [r[0].style["color"] for r in scene.legend.rows] == [ss.style["color"] for ss in scene.series]
    image, _ = render_pixels(graph, project)
    assert not image.isNull()
    # A missing Z column leaves the usual colors.
    graph.settings["series"][0]["style"]["color_by"] = "no-such-id"
    assert [s.style["color"] for s in plot.build_scene(graph, project).series] == [s.style["color"] for s in plain.series]


def test_fill_between_fills_the_space_between_two_columns():
    scene, graph, project = scene_of(ser("fill_between", y="D", y2="C", style={"opacity": 1.0, "color": "#FF0000"}))
    ss = scene.series[0]
    assert ss.kind == "fill_between" and ss.bases is not None and ss.err_a is None
    # Both columns are inside the axis range.
    y = scene.axes["y"]
    assert y.lo <= 1.0 and y.hi >= 10.0
    image, _ = render_pixels(graph, project)
    s, origin = scene.fit(QRectF(0, 0, 500, 380))
    j = 3
    mid = (ss.py[j] + ss.bases[j]) / 2
    pixel = image.pixel(int(origin.x() + ss.px[j] * s), int(origin.y() + mid * s))
    assert (pixel >> 16) & 0xFF > 200 and (pixel >> 8) & 0xFF < 80
    assert scene.hit_test(QPointF(ss.px[j], mid)) == ("series", 0)
    assert scene.hit_test(QPointF(ss.px[j], scene.frame.bottom() - 2)) != ("series", 0)


def test_fill_between_without_a_second_column_fills_down_to_zero():
    scene, *_ = scene_of(ser("fill_between"))
    ss = scene.series[0]
    assert np.allclose(ss.bases, scene.axes["y"].pos(0.0))


def test_floating_column_spans_its_two_columns():
    scene, *_ = scene_of(ser("floating_column", y="D", y2="C"))
    ss = scene.series[0]
    y = scene.axes["y"]
    j = 2
    top, bottom = float(y.pos(8.0)), float(y.pos(2.5))
    assert ss.py[j] == pytest.approx(top) and ss.bases[j] == pytest.approx(bottom)
    assert scene.hit_test(QPointF(ss.px[j], (top + bottom) / 2)) == ("series", 0)
    assert scene.hit_test(QPointF(ss.px[j], bottom + 6)) != ("series", 0)
    assert scene.hit_test(QPointF(ss.px[j], top - 6)) != ("series", 0)
    assert ss.err_a is None


def test_grouped_columns_stand_side_by_side_with_one_width():
    scene, *_ = scene_of(ser("grouped_columns", y="B"), ser("grouped_columns", y="C"), ser("grouped_columns", y="D"),
                         )
    a, b, c = scene.series
    assert a.half == pytest.approx(b.half) == pytest.approx(c.half)
    assert (a.offset, b.offset, c.offset) == pytest.approx((-2 * a.half, 0.0, 2 * a.half))
    full = 3 * a.half
    plain, *_ = scene_of(ser("column", y="B"))
    assert full == pytest.approx(plain.series[0].half)
    # The group is narrower when the first series says so, and the others follow.
    narrow, *_ = scene_of(ser("grouped_columns", y="B", style={"bar_width": 40.0}),
                          ser("grouped_columns", y="C", style={"bar_width": 100.0}))
    assert narrow.series[0].half == pytest.approx(narrow.series[1].half)
    # A hit at the right edge of the first column of category 3 belongs to the third series, not the first.
    j = 2
    x0 = a.px[j]
    assert scene.hit_test(QPointF(x0 + c.offset, scene.axes["y"].pos(1.0))) == ("series", 2)
    assert scene.hit_test(QPointF(x0 + a.offset, scene.axes["y"].pos(1.0))) == ("series", 0)


def test_grouped_columns_include_zero_in_the_axis():
    scene, *_ = scene_of(ser("grouped_columns", y="B"), ser("grouped_columns", y="C"))
    assert scene.axes["y"].lo <= 0.0


# Columns: direction and stack

def test_column_direction_can_turn_a_column_into_a_bar_and_back():
    vertical, *_ = scene_of(ser("column"))
    assert vertical.series[0].kind == "column" and not vertical.series[0].swapped
    turned, *_ = scene_of(ser("column", style={"bar_dir": "horizontal"}))
    assert turned.series[0].kind == "bar" and turned.series[0].swapped
    # An old file with kind "bar" opens as a horizontal bar, and Direction can set it upright.
    old, *_ = scene_of(ser("bar"))
    assert old.series[0].kind == "bar" and old.series[0].swapped
    upright, *_ = scene_of(ser("bar", style={"bar_dir": "vertical"}))
    assert upright.series[0].kind == "column" and not upright.series[0].swapped
    via_all, *_ = scene_of(ser("column"), all_series={"style": {"bar_dir": "horizontal"}})
    assert via_all.series[0].swapped


def test_stacked_columns_sit_on_the_series_before():
    scene, *_ = scene_of(ser("column", y="B", style={"stack": True}), ser("column", y="C", style={"stack": True}))
    first, second = scene.series
    y = scene.axes["y"]
    assert first.bases is not None and first.bases[2] == pytest.approx(float(y.pos(0.0)))
    assert second.bases[2] == pytest.approx(float(y.pos(5.0)))
    assert second.py[2] == pytest.approx(float(y.pos(7.5)))
    # The largest total is 7 + 4, so the axis reaches past what a single column needs.
    assert y.hi >= 11.0
    assert scene.hit_test(QPointF(second.px[2], float(y.pos(6.0)))) == ("series", 1)
    assert scene.hit_test(QPointF(first.px[2], float(y.pos(2.0)))) == ("series", 0)
    unstacked, *_ = scene_of(ser("column", y="B"), ser("column", y="C"))
    assert unstacked.series[1].bases is None


def test_stacked_bars_grow_to_the_right():
    scene, *_ = scene_of(ser("bar", y="B", style={"stack": True}), ser("bar", y="C", style={"stack": True}))
    first, second = scene.series
    x = scene.axes["x"]
    assert second.bases[2] == pytest.approx(float(x.pos(5.0))) and second.px[2] == pytest.approx(float(x.pos(7.5)))


# Border

def test_border_keys_are_separate_and_old_files_read_as_before():
    old = st.series_style({"style": {"linewidth": 2.0}}, 0, "column")
    assert (old["border_color"], old["border_width"], old["border_dash"]) == ("black", 2.0, "solid")
    new = st.series_style({"style": {"linewidth": 2.0, "border_width": 0.75, "border_color": "series",
                                     "border_dash": "dash"}}, 0, "column")
    assert (new["border_color"], new["border_width"], new["border_dash"], new["linewidth"]) == ("series", 0.75, "dash", 2.0)
    assert st.series_style({"style": {"border_color": "odd"}}, 0, "column")["border_color"] == "black"
    listed = st.series_style({}, 1, "column", {"borders": ["solid", "longdash"]})
    assert listed["border_dash"] == "longdash"
    assert st.series_style({"style": {"border_dash": "dot"}}, 1, "column", {"borders": ["longdash"]})["border_dash"] == "dot"


def _count(image, predicate):
    return sum(predicate(image.pixel(x, y)) for x in range(image.width()) for y in range(image.height()))


def test_border_color_changes_the_outline_that_is_drawn():
    def image_with(**style):
        _, graph, project = scene_of(ser("column", style={"color": "#FF0000", "bar_width": 100.0, "border_width": 2.0,
                                                           **style}))
        return render_pixels(graph, project)[0]
    near_black = lambda c: (c >> 16) & 0xFF < 60 and (c >> 8) & 0xFF < 60 and c & 0xFF < 60 and c >> 24 == 0xFF
    black = image_with()
    series_color = image_with(border_color="series")
    none = image_with(border_color="none")
    # The frame and the labels are black in every image; the outline adds black only in the first.
    assert _count(black, near_black) > _count(series_color, near_black) + 100
    assert _count(series_color, near_black) == _count(none, near_black)
    assert _count(black, near_black) > _count(image_with(border_width=0.25), near_black)


# Settings panel

@pytest.fixture
def window(qapp, monkeypatch):
    book, sheet = make_book()
    w = MainWindow(Project(Folder("Project", [book])))
    w.register_editor("book", lambda item, win: FakeSheetEditor(item))
    install(w)
    install_kind_buttons(w)
    props_mod.clipboard.clear()
    picker_mod.recent.clear()
    w.book, w.sheet = book, sheet
    w.messages = []
    monkeypatch.setattr(w, "status_message", lambda text, timeout_ms=5000: w.messages.append(text))
    w.show()
    yield w
    w.setWindowModified(False)
    w.close()


def open_graph(window, *series, **settings):
    graph = Graph("G1", {"series": list(series), **settings})
    window.project.root.children.append(graph)
    ed = window.open_item(graph)
    return graph, ed


def test_sections_follow_the_kind(window):
    sections = {
        "drop_lines": ["Data", "Plot type", "Error bars", "Symbol", "Drop lines", "Color", "Points"],
        "line_series": ["Data", "Plot type", "Error bars", "Line", "Color", "Points"],
        "fill_between": ["Data", "Plot type", "Line", "Fill", "Color", "Points"],
        "grouped_columns": ["Data", "Plot type", "Error bars", "Fill", "Columns", "Border", "Color", "Points"],
        "floating_column": ["Data", "Plot type", "Fill", "Columns", "Border", "Color", "Points"],
    }
    graph, ed = open_graph(window, ser("column"))
    for kind, names in sections.items():
        ed.set_value(("series", 0, "kind"), kind, "Change plot type")
        ed.select(("series", 0))
        assert ed.properties.section_names() == names, kind


def test_all_series_sections_follow_the_kinds(window):
    graph, ed = open_graph(window, ser("drop_lines"), ser("floating_column", y="C", y2="D"))
    ed.select(("all_series",))
    assert ed.properties.section_names() == ["Series", "Plot type", "Color", "Symbol", "Drop lines", "Columns", "Border",
                                             "Error bars"]
    ed.set_value(("series", 0, "kind"), "fill_between", "Change plot type")
    # Neither kind takes error bars, so the section goes.
    assert ed.properties.section_names() == ["Series", "Plot type", "Color", "Line", "Columns", "Border", "Fill"]


def test_drop_lines_section_writes_the_series_style(window):
    graph, ed = open_graph(window, ser("drop_lines"))
    ed.select(("series", 0))
    props = ed.properties
    props.show_section("Drop lines")
    sec = props.section("Drop lines")
    sec.field("Drop to").setCurrentIndex(sec.field("Drop to").findData("both"))
    sec.field("Width").setValue(1.5)
    sec.field("Style").setCurrentIndex(sec.field("Style").findData("dot"))
    style = graph.settings["series"][0]["style"]
    assert (style["drop_to"], style["drop_width"], style["drop_dash"]) == ("both", 1.5, "dot")
    assert ed.scene.series[0].style["drop_dash"] == "dot"


def test_columns_section_has_direction_and_stack(window):
    graph, ed = open_graph(window, ser("column"), ser("column", y="C"))
    ed.select(("series", 0))
    props = ed.properties
    props.show_section("Columns")
    sec = props.section("Columns")
    assert sec.field("Direction").currentData() == "vertical" and not sec.field("Stack").isChecked()
    sec.field("Direction").setCurrentIndex(sec.field("Direction").findData("horizontal"))
    assert ed.scene.series[0].kind == "bar" and graph.settings["series"][0]["kind"] == "column"
    sec.field("Stack").setChecked(True)
    assert graph.settings["series"][0]["style"]["stack"] is True
    # A file with kind "bar" shows Horizontal.
    graph.settings["series"][1]["kind"] = "bar"
    ed.select(("series", 1))
    props.show_section("Columns")
    assert props.section("Columns").field("Direction").currentData() == "horizontal"


def test_grouped_width_goes_to_every_grouped_series(window):
    graph, ed = open_graph(window, ser("grouped_columns", y="B"), ser("grouped_columns", y="C"), ser("line", y="D"))
    ed.select(("series", 1))
    props = ed.properties
    props.show_section("Columns")
    props.section("Columns").field("Width").setValue(50.0)
    styles = [s["style"] for s in graph.settings["series"]]
    assert styles[0]["bar_width"] == styles[1]["bar_width"] == 50.0 and "bar_width" not in styles[2]
    window.undo_stack.undo()
    assert "bar_width" not in graph.settings["series"][0]["style"]


def test_border_section_does_not_touch_the_line_width(window):
    graph, ed = open_graph(window, ser("column", style={"linewidth": 2.0}))
    ed.select(("series", 0))
    props = ed.properties
    props.show_section("Border")
    sec = props.section("Border")
    assert sec.field("Width").value() == 2.0
    sec.field("Width").setValue(0.75)
    sec.field("Color").setCurrentIndex(sec.field("Color").findData("series"))
    sec.field("Style").setCurrentIndex(sec.field("Style").findData("dash"))
    style = graph.settings["series"][0]["style"]
    assert style["linewidth"] == 2.0
    assert (style["border_width"], style["border_color"], style["border_dash"]) == (0.75, "series", "dash")
    assert [n for n in props.section_names()].count("Border") == 1


def test_all_series_border_and_style_list(window):
    graph, ed = open_graph(window, ser("column"), ser("column", y="C"))
    ed.select(("all_series",))
    props = ed.properties
    props.show_section("Border")
    sec = props.section("Border")
    sec.field("Color").setCurrentIndex(sec.field("Color").findData("series"))
    sec.field("Width").setValue(1.5)
    assert graph.settings["all_series"]["style"]["border_color"] == "series"
    assert [s.style["border_width"] for s in ed.scene.series] == [1.5, 1.5]
    ed.set_value(("all_series", "borders"), ["dash", "dot"], "Change all series border styles")
    assert [s.style["border_dash"] for s in ed.scene.series] == ["dash", "dot"]


def test_add_error_columns_attaches_the_yerr_column_right_of_each_y(window):
    book, sheet = window.book, window.sheet
    graph, ed = open_graph(window, ser("scatter", y="B"), ser("scatter", y="C"), ser("scatter", y="D"))
    ed.select(("all_series",))
    props = ed.properties
    props.show_section("Error bars")
    window.messages.clear()
    button = next(b for b in props.section("Error bars").findChildren(KitButton) if "error columns" in b.text())
    button.click()
    series = graph.settings["series"]
    assert (series[0]["y_err"], series[1]["y_err"]) == ("BErr", "CErr") and "y_err" not in series[2]
    assert window.messages[-1] == "Added error columns to 2 of 3 series"
    assert ed.scene.series[0].err_a is not None and ed.scene.series[2].err_a is None
    window.undo_stack.undo()
    assert all("y_err" not in s for s in graph.settings["series"])


def test_add_error_columns_shows_an_existing_column_when_all_series_hides_bars(window):
    graph, ed = open_graph(window, ser("scatter", y="B"), all_series={"style": {"err_show": False}})
    ed.select(("all_series",))
    ed.properties._add_error_columns()
    assert graph.settings["series"][0]["style"]["err_show"] is True
    assert ed.scene.series[0].err_a is not None


def test_add_error_columns_with_nothing_to_add_says_so(window):
    graph, ed = open_graph(window, ser("scatter", y="D"))
    ed.select(("all_series",))
    window.messages.clear()
    ed.properties._add_error_columns()
    assert "y_err" not in graph.settings["series"][0] and "No series" in window.messages[-1]


def test_plot_type_tiles_follow_the_columns_they_need(window):
    ptypes = {t.label: t for t in picker_mod.PLOT_TYPES}
    book, sheet = window.book, window.sheet
    columns = list(sheet.columns)
    assert props_mod._type_reason(ptypes["Line Series"], columns) in ("", "Not available yet.")
    only_one = [col(sheet, "A"), col(sheet, "B")]
    assert "two Y" in props_mod._type_reason(ptypes["Fill Between"], only_one)
    assert "Label" in props_mod._type_reason(ptypes["Line Series"], only_one)


def test_picking_a_type_with_a_second_y_or_label_takes_the_fitting_column(window):
    graph, ed = open_graph(window, ser("line+symbol", y="B"), ser("line+symbol", y="C"))
    ed.select(("series", 0))
    props = ed.properties
    props._set_kinds(graph.settings, [0], "fill_between")
    assert graph.settings["series"][0]["y2"] == "C"
    props._set_kinds(graph.settings, [0, 1], "grouped_columns")
    assert [s["kind"] for s in graph.settings["series"]] == ["grouped_columns"] * 2
    props._set_kinds(graph.settings, [0], "line_series")
    assert graph.settings["series"][0]["label"] == "L"
    ed.select(("series", 0))
    props.show_section("Data")
    assert props.section("Data").field("Label").currentData() == col(window.sheet, "L").id


def test_second_y_dropdown_in_the_data_section(window):
    graph, ed = open_graph(window, ser("fill_between", y="D", y2="C"))
    ed.select(("series", 0))
    props = ed.properties
    props.show_section("Data")
    sec = props.section("Data")
    combo = sec.field("Second Y")
    assert combo.currentData() == col(window.sheet, "C").id
    combo.setCurrentIndex(combo.findData(col(window.sheet, "B").id))
    assert graph.settings["series"][0]["y2"] == "B"
    assert ed.scene.series[0].data.y2[0] == 2.0


def test_line_series_color_by_dropdown_in_the_data_section(window):
    window.sheet.columns.append(Column("Z", np.array([10.0, 30.0, 20.0, 10.0, 30.0, 20.0]), role="Z"))
    graph, ed = open_graph(window, ser("line_series", label="L"))
    ed.select(("series", 0))
    ed.properties.show_section("Data")
    combo = ed.properties.section("Data").field("Color by")
    assert combo.currentData() is None
    z = col(window.sheet, "Z")
    combo.setCurrentIndex(combo.findData(z.id))
    assert graph.settings["series"][0]["style"]["color_by"] == z.id
    assert ed.scene.series[0].marks["color_key"][2] is z
    combo.setCurrentIndex(0)
    assert "color_by" not in graph.settings["series"][0]["style"]


def test_line_series_selection_name_is_the_column_name(window):
    _, ed = open_graph(window, ser("line_series", label="L"))
    assert [label for label, t in ed.targets() if t == ("series", 0)] == ["Series 1: B"]


def test_points_section_names_rows_of_every_curve_of_a_line_series(window):
    _, ed = open_graph(window, ser("line_series", label="L"))
    ed.select(("series", 0))
    ed.properties.show_section("Points")
    sec = ed.properties.section("Points")
    sec.field("Point #").setValue(2)
    assert sec.field("Y").text() == "3" and sec.field("X").text() == "2"


def test_old_graph_files_draw_the_same(window):
    # A column with the old shared width key keeps its outline.
    _, graph, project = scene_of(ser("column", style={"linewidth": 3.0}))
    ss = plot.build_scene(graph, project).series[0]
    assert ss.style["border_width"] == 3.0 and ss.kind == "column" and ss.bases is None and ss.offset == 0.0
