"""The plot kind registry (xyplane.plot.kinds): a module that registers a kind turns on its picker tile, and the
graph is created, drawn, saved and opened again. Also the 2D tiles that the picker draws, and Size by,
Color by and Density."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import kinds, statistical
from xyplane.plot.render import draw_markers
from xyplane.ui import graph as graph_mod
from xyplane.ui import picker as picker_mod
from xyplane.ui import properties as props_mod
from xyplane.ui import theme
from xyplane.ui.graph import create_graph, install, install_kind_buttons
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.picker import BY_ID, ChosenColumns, plot_settings, unavailable_reason


class FakeSheetEditor(QWidget):
    editor_kind = "book"

    def __init__(self, book):
        super().__init__()
        self.book = book

    def selected_columns(self):
        return None


def make_book():
    x = np.arange(1.0, 9.0)
    sheet = Sheet("Sheet1", [
        Column("A", x, role="X"),
        Column("B", 2 + 0.8 * x + np.sin(x)),
        Column("C", 1 + 0.5 * x),
        Column("Z", np.linspace(5, 50, 8), role="Z"),
        Column("L", np.array(["a", "b"] * 4), role="Label"),
    ])
    return Book("Book1", [sheet]), sheet


def col(sheet, name):
    return next(c for c in sheet.columns if c.name == name)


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


def paint(graph, project, size=QSize(400, 300)):
    image = QImage(size, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    try:
        plot.render(graph, project, p, QRectF(0, 0, size.width(), size.height()))
    finally:
        p.end()
    return image


@pytest.fixture
def fake_kind():
    calls = []

    def inputs(columns):
        numeric = [c for c in columns if c.is_numeric]
        return numeric[:2] if len(numeric) >= 2 else []

    def prepare(spec, columns):
        data = statistical.PlotData(titles=(columns[0].name, columns[1].name))
        data.extents = (columns[0].values, columns[1].values)
        data.geometry = (columns[0].values, columns[1].values)
        return data

    def draw(p, scene, geometry):
        calls.append(geometry)
        x, y = geometry
        draw_markers(p, scene.axes["x"].pos(x), scene.axes["y"].pos(y), "square", 12, "#CC0000")

    def sections(editor):
        return [("Fake", lambda s: s.note("Fake kind options."))]

    # The fake stands in for the real violin module; put that one back so later tests still find it.
    real = kinds.get("violin")
    kind = kinds.register(kinds.PlotKind("violin", "Needs two numeric columns.", inputs, prepare, draw,
                                         options={"width": 3}, sections=sections))
    kind.calls = calls
    yield kind
    if real is not None:
        kinds.register(real)
    else:
        kinds.unregister("violin")


# The registry

def test_tiles_without_a_module_stay_off_and_say_so(monkeypatch):
    book, sheet = make_book()
    columns = [col(sheet, "A"), col(sheet, "B")]
    kinds.get("violin")
    monkeypatch.delitem(kinds._REGISTRY, "violin")
    assert not BY_ID["Violin"].implemented
    assert unavailable_reason(BY_ID["Violin"], columns) == "Not available yet."
    with pytest.raises(ValueError, match="Not available yet"):
        plot_settings(book, sheet, columns, "violin")


def test_registered_kind_turns_the_tile_on(fake_kind):
    book, sheet = make_book()
    ptype = BY_ID["Violin"]
    assert ptype.implemented
    assert unavailable_reason(ptype, [col(sheet, "A")]) == "Needs two numeric columns."
    assert unavailable_reason(ptype, [col(sheet, "A"), col(sheet, "B")]) == ""
    settings = plot_settings(book, sheet, [col(sheet, "A"), col(sheet, "B")], "violin")
    assert settings["stat_plot"]["kind"] == "violin" and settings["stat_plot"]["options"] == {"width": 3}
    assert settings["legend"] == {"show": False}


def test_registered_kind_graph_draws_and_survives_save_and_open(window, fake_kind, tmp_path):
    book, sheet = window.book, window.sheet
    graph = create_graph(window, book, sheet, [col(sheet, "A"), col(sheet, "B")], "violin")
    assert graph.settings["stat_plot"]["kind"] == "violin"
    scene = plot.build_scene(graph, window.project)
    assert scene.statistical.plot_kind is fake_kind
    image = paint(graph, window.project)
    assert fake_kind.calls
    assert any(image.pixel(x, y) == 0xFFCC0000 for x in range(image.width()) for y in range(image.height()))

    path = tmp_path / "fake.xyp"
    assert window.save_project(path) and window.open_project(path)
    reopened = next(n for n in iter_nodes(window.project.root) if isinstance(n, Graph))
    fake_kind.calls.clear()
    image = paint(reopened, window.project)
    assert fake_kind.calls
    assert any(image.pixel(x, y) == 0xFFCC0000 for x in range(image.width()) for y in range(image.height()))


def test_axes_none_hides_every_axis(window, fake_kind):
    fake_kind.axes = "none"
    book, sheet = window.book, window.sheet
    graph = Graph("G", plot_settings(book, sheet, [col(sheet, "A"), col(sheet, "B")], "violin"))
    scene = plot.build_scene(graph, window.project)
    assert all(not a.show_line and not a.show_labels and not a.show_ticks for a in scene.axes.values())


def test_kind_sections_appear_with_the_frame(window, fake_kind):
    book, sheet = window.book, window.sheet
    graph = create_graph(window, book, sheet, [col(sheet, "A"), col(sheet, "B")], "violin")
    editor = window.current_editor()
    editor.select(("frame",))
    assert "Fake" in editor.properties.section_names()


def test_kind_hit_is_asked_before_the_frame(window, fake_kind):
    fake_kind.hit = lambda scene, pt, geometry: ("frame",) if scene.frame.contains(pt) else None
    book, sheet = window.book, window.sheet
    graph = Graph("G", plot_settings(book, sheet, [col(sheet, "A"), col(sheet, "B")], "violin"))
    scene = plot.build_scene(graph, window.project)
    assert scene.hit_test(scene.frame.center()) == ("frame",)


def test_every_unavailable_tile_has_a_kind_name():
    kind_names = [t.kind for t in picker_mod.PLOT_TYPES]
    assert all(kind_names)
    pending = [t for t in picker_mod.PLOT_TYPES if not t.implemented]
    assert len({t.kind for t in pending}) == len(pending)


# The 2D tiles

@pytest.mark.parametrize("tile, names", [
    ("Drop_Lines", ("A", "B")), ("Line_Series", ("A", "B", "L")), ("Fill_Between", ("A", "B", "C")),
    ("Floating_Column", ("A", "B", "C")), ("Grouped_Columns", ("A", "B", "C")),
])
def test_2d_tiles_are_on_and_draw_from_the_picker(tile, names):
    book, sheet = make_book()
    columns = [col(sheet, n) for n in names]
    ptype = BY_ID[tile]
    assert ptype.implemented and unavailable_reason(ptype, columns) == ""
    image = picker_mod.preview_image(book, sheet, columns, ptype.kind, QSize(300, 225))
    assert any(image.pixel(x, y) != 0xFFFFFFFF for x in range(0, 300, 2) for y in range(0, 225, 2))
    assert unavailable_reason(ptype, [col(sheet, "A")]) != ""


# Size by, Color by, Density

def scatter_graph(style):
    book, sheet = make_book()
    z = col(sheet, "Z")
    graph = Graph("G", {"series": plot_settings(book, sheet, [col(sheet, "A"), col(sheet, "B")], "scatter")["series"],
                        "layers": [{}]})
    graph.settings["series"][0]["style"].update({k: (z.id if v is True else v) for k, v in style.items()})
    return graph, Project(Folder("Project", [book]))


def test_size_by_scales_the_symbols():
    graph, project = scatter_graph({"size_by": True})
    marks = plot.build_scene(graph, project).series[0].marks
    assert marks["size"][0] == 0 and marks["size"][-1] == 1 and marks["color"] is None
    plain, plain_project = scatter_graph({})
    assert plot.build_scene(plain, plain_project).series[0].marks is None
    assert paint(graph, project) != paint(plain, plain_project)


def test_color_by_colors_the_symbols_and_draws_a_key():
    graph, project = scatter_graph({"color_by": True})
    marks = plot.build_scene(graph, project).series[0].marks
    assert marks["color"][0] != marks["color"][-1] and marks["color_key"][:2] == (5.0, 50.0)
    plain, plain_project = scatter_graph({})
    assert paint(graph, project) != paint(plain, plain_project)


def test_density_display_colors_by_point_density():
    graph, project = scatter_graph({"display": "density"})
    marks = plot.build_scene(graph, project).series[0].marks
    assert marks["density"] and len(marks["color"]) == 8
    plain, plain_project = scatter_graph({})
    assert paint(graph, project) != paint(plain, plain_project)


def test_missing_z_column_draws_plain_symbols():
    graph, project = scatter_graph({"size_by": "gone"})
    assert plot.build_scene(graph, project).series[0].marks is None
    paint(graph, project)


# Line Series highlight and Plot into

def test_line_series_highlight_covers_every_curve():
    book, sheet = make_book()
    columns = [col(sheet, n) for n in ("A", "B", "L")]
    graph = Graph("G", plot_settings(book, sheet, columns, "line_series"))
    scene = plot.build_scene(graph, Project(Folder("Project", [book])))
    assert len(scene.series_parts(0)) == 2 and scene.series_by_index(0) is scene.series_parts(0)[0]


@pytest.mark.parametrize("kind", ["line", "scatter", "line+symbol", "column"])
def test_selection_mark_leaves_the_series_color(kind):
    book, sheet = make_book()
    graph = Graph("G", plot_settings(book, sheet, [col(sheet, "A"), col(sheet, "B")], kind))
    graph.settings["series"][0].setdefault("style", {}).update(color="#FF0000", linewidth=4.0, markersize=12.0)
    scene = plot.build_scene(graph, Project(Folder("Project", [book])))

    def image(**kwargs):
        out = QImage(round(scene.page_w * 2), round(scene.page_h * 2), QImage.Format_RGB32)
        out.fill(Qt.white)
        p = QPainter(out)
        plot.draw_scene(scene, p, QRectF(out.rect()), **kwargs)
        p.end()
        return out

    def red(img):
        return {(x, y) for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)
                if img.pixelColor(x, y).name() == "#ff0000"}

    plain, marked = image(), image(selected=0)
    assert marked != plain and image(selected=5) == plain
    assert red(plain)
    if kind != "column":
        assert red(plain) <= red(marked)


def test_plot_into_keeps_the_picker_options(window):
    book, sheet = window.book, window.sheet
    create_graph(window, book, sheet, [col(sheet, "A"), col(sheet, "B")], "scatter")
    graph = window.current_editor().graph
    z = col(sheet, "Z")
    chosen = ChosenColumns([col(sheet, "A"), col(sheet, "C"), z], {"size_by": True, "display": "density"})
    series = graph_mod.add_data_to_graph(window, graph, book, sheet, chosen, "scatter")
    assert series[0]["style"]["size_by"] == z.id and series[0]["style"]["display"] == "density"
    assert graph.settings["series"][-1]["style"]["size_by"] == z.id
