import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
import shiboken6
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QScrollArea, QToolButton, QWidget

from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane import plot, xypfile
from xyplane.plot import settings as st
from xyplane.ui import theme
from xyplane.ui import picker as picker_mod
from xyplane.ui import properties as props_mod
from xyplane.ui.graph import GraphEditor, create_graph, install, install_kind_buttons, plot_selected
from xyplane.ui.commands import CommandButton
from xyplane.ui.kit import NumberField, SegmentedButton
from xyplane.ui.mainwindow import MainWindow, iter_nodes


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


class FakeSheetEditor(QWidget):
    """Stands in for the sheet tab: it only offers selected_columns()."""

    editor_kind = "book"

    def __init__(self, book):
        super().__init__()
        self.book = book
        self.selection = None

    def selected_columns(self):
        return self.selection


@pytest.fixture
def window(qapp):
    x = np.linspace(0, 10, 11)
    sheet = Sheet("Sheet1", [
        Column("A", x, role="X", long_name="Time", unit="s"),
        Column("B", x ** 2, role="Y"),
        Column("C", x * 3, role="Y"),
        Column("D", np.ones(11), role="YErr"),
        Column("E", x, role="Z"),
    ])
    book = Book("Book1", [sheet])
    folder = Folder("Folder 1", [book])
    w = MainWindow(Project(Folder("Project", [folder])))
    w.register_editor("book", lambda item, win: FakeSheetEditor(item))
    install(w)
    install_kind_buttons(w)
    props_mod.clipboard.clear()
    picker_mod.recent.clear()
    w.show()
    w.book, w.sheet, w.folder = book, sheet, folder
    yield w
    w.setWindowModified(False)
    w.close()


def shown(window, button):
    window._toolbar.layout().activate()
    return button.isVisible()


def graph_with_series(window, *ys, kind="line+symbol"):
    graph = Graph("G1", {"series": [
        {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": y, "kind": kind, "style": {}} for y in ys]})
    window.folder.children.append(graph)
    return graph


def open_graph(window, graph):
    return window.open_item(graph)


def test_install_adds_editor_commands_and_menu(window):
    for cid in ("plot.picker", "plot.line", "plot.scatter", "plot.line_symbol", "plot.column", "plot.area",
                "graph.pointer", "graph.pan_scale", "graph.text", "graph.line", "graph.arrow", "graph.rect",
                "graph.ellipse", "graph.rescale", "graph.rescale_x", "graph.rescale_y"):
        assert cid in window.commands
    texts = [a.text() for a in window.menu("Plot").actions()]
    assert "Plot\u2026" in texts and "2D" in texts
    assert not window.commands.get("graph.pointer").is_enabled()
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    assert isinstance(ed, GraphEditor)
    assert window.commands.get("graph.pointer").is_enabled()
    assert window._properties.widget is ed.properties
    window.open_item(window.book)
    assert not window.commands.get("graph.pointer").is_enabled()


def test_create_graph_sets_series_and_opens_tab(window):
    sheet = window.sheet
    graph = create_graph(window, window.book, sheet, [sheet.columns[0], sheet.columns[1], sheet.columns[2], sheet.columns[3]], "scatter")
    assert isinstance(graph, Graph) and graph in window.folder.children
    ser = graph.settings["series"]
    assert [(s["x"], s["y"], s["kind"]) for s in ser] == [("A", "B", "scatter"), ("A", "C", "scatter")]
    assert ser[1]["y_err"] == "D" and "y_err" not in ser[0]
    assert isinstance(window.current_editor(), GraphEditor)
    assert window.current_editor().graph is graph
    assert len(window.current_editor().scene.series) == 2


def test_create_graph_puts_the_graph_in_the_folder_of_its_book(qapp):
    x = np.linspace(0, 10, 11)
    book = Book("Book1", [Sheet("Sheet1", [Column("A", x, role="X"), Column("B", x ** 2)])])
    raw, other = Folder("Raw data", [book]), Book("Other")
    w = MainWindow(Project(Folder("Project", [raw, other])))
    w.register_editor("book", lambda item, win: FakeSheetEditor(item))
    install(w)
    try:
        w._tree.setCurrentItem(w._tree_items[other.id])
        assert w.target_folder() is w.project.root
        sheet = book.sheets[0]
        graph = create_graph(w, book, sheet, sheet.columns, "line")
        assert graph in raw.children and graph not in w.project.root.children
    finally:
        w.setWindowModified(False)
        w.close()

def test_create_graph_error_attaches_to_nearest_previous_y(window):
    sh = window.sheet
    graph = create_graph(window, window.book, sh, [sh.columns[1], sh.columns[2], sh.columns[3]], "line")
    ser = graph.settings["series"]
    assert "y_err" not in ser[0] and ser[1]["y_err"] == "D"
    assert ser[0]["x"] == "A"  # the sheet's X column is used when the selection has none


def test_create_graph_without_y_raises(window):
    with pytest.raises(ValueError):
        create_graph(window, window.book, window.sheet, [window.sheet.columns[0]], "line")


def test_plot_command_uses_selected_columns_of_current_editor(window):
    sheet_ed = window.open_item(window.book)
    window.commands.run("plot.line")
    assert window.current_editor() is sheet_ed  # nothing selected: nothing created
    sheet_ed.selection = (window.book, window.sheet, [window.sheet.columns[0], window.sheet.columns[2]])
    before = len(window.folder.children)
    window.commands.run("plot.line_symbol")
    assert len(window.folder.children) == before + 1
    ed = window.current_editor()
    assert isinstance(ed, GraphEditor)
    assert [(s["x"], s["y"], s["kind"]) for s in ed.graph.settings["series"]] == [("A", "C", "line+symbol")]
    sheet_ed.selection = (window.book, window.sheet, [window.sheet.columns[0]])
    assert plot_selected(window, "line") is None


def test_properties_edit_is_undoable_and_merges(window):
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    stack = window.undo_stack
    stack.clear()
    ed.select(("axis", "x"))
    props = ed.properties
    assert props.section_names() == ["Scale", "Title", "Ticks", "Labels", "Grid"]
    for v in (1.0, 2.0, 3.0):
        ed.set_value(("layers", 0, "x_range"), [v, 10.0], "Change axis range", key=("range", "x"))
    assert graph.settings["layers"][0]["x_range"] == [3.0, 10.0]
    assert stack.count() == 1
    assert ed.scene.axes["x"].lo == 3.0
    stack.undo()
    assert "layers" not in graph.settings or "x_range" not in graph.settings.get("layers", [{}])[0]
    assert ed.scene.axes["x"].lo == -2.0
    stack.redo()
    assert graph.settings["layers"][0]["x_range"] == [3.0, 10.0]
    assert window.isWindowModified()


def test_properties_widgets_write_settings_and_reload(window):
    graph = graph_with_series(window, "B", "C")
    ed = open_graph(window, graph)
    window.undo_stack.clear()
    ed.select(("series", 1))
    props = ed.properties
    line_symbol = ["Data", "Plot type", "Error bars", "Symbol", "Line", "Color", "Points"]
    assert props.section_names() == line_symbol
    assert ed.properties.selection.currentIndex() == [t for _, t in ed.targets()].index(("series", 1))
    props.show_section("Line")
    sec = props.section("Line")
    width = sec.field("Width")
    width.setValue(2.5)
    assert graph.settings["series"][1]["style"]["linewidth"] == 2.5
    ed.set_value(("series", 1, "kind"), "scatter", "Change plot type")
    assert props.section_names() == ["Data", "Plot type", "Error bars", "Symbol", "Color", "Points"]
    window.undo_stack.undo()
    assert props.section_names() == line_symbol
    ed.select(("axis", "y"))
    props.show_section("Title")
    ed.select(("axis", "x"))
    assert props._last_section["axis"] == "Title"


@pytest.mark.parametrize("location", ["tab", "detached", "overview"])
def test_properties_converts_all_series_in_place_with_one_undo(window, tmp_path, location):
    from xyplane.ui import board

    graph = graph_with_series(window, "B", "C")
    graph.settings["series"][1]["style"] = {"linewidth": 2.5}
    graph.settings["layers"] = [{"x_range": [2, 8], "y_title": "Original axis"}]
    editor = open_graph(window, graph)
    if location == "detached":
        window.detach_tab(editor)
    elif location == "overview":
        board.install(window)
        window.set_overview(True)
        window.current_editor().select([graph.id])
        editor = window.current_editor().graph_target()
    active = window.current_editor()
    open_nodes = tuple(window.open_items())
    before = copy.deepcopy(graph.settings)
    editor.select(("series", 1))
    editor.properties.show_section("Plot type")
    section = editor.properties.section("Plot type")
    tiles = {tile.ptype.id: tile for tile in section.findChildren(picker_mod.PlotTile)}
    assert not tiles["Pareto"].tile.isEnabled()
    assert tiles["Scatter_Matrix"].tile.isEnabled()
    assert tiles["Scatter_Matrix"].note.text() == "Changes all series and axes"
    window.undo_stack.clear()
    tiles["Scatter_Matrix"].tile.click()
    assert window.current_editor() is active and tuple(window.open_items()) == open_nodes
    assert editor.graph is graph and graph.settings["series"] == [] and graph.settings["layers"] == [{}]
    assert editor.scene.statistical.geometry[0] == "scatter-matrix"
    assert window.undo_stack.count() == 1
    window.commands.run("edit.undo")
    assert graph.settings == before and len(editor.scene.series) == 2
    window.commands.run("edit.redo")
    assert editor.scene.statistical.geometry[0] == "scatter-matrix"
    path = tmp_path / "converted.xyp"
    assert window.save_project(path)
    saved = xypfile.load(path)
    saved_graph = next(node for node in iter_nodes(saved.root) if node.id == graph.id)
    assert saved_graph.settings == graph.settings


def test_all_targets_build_sections(window):
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    for kind in st.ANNOTATION_TYPES:
        ed.add_annotation(kind)
    for label, target in ed.targets():
        ed.select(target)
        ed.view.grab()
        names = ed.properties.section_names()
        assert names, label
        for n in names:
            ed.properties.show_section(n)
    ed.select(next(t for l, t in ed.targets() if l == "Text 1"))
    assert ed.properties.section_names() == ["Text", "Box", "Position"]
    ed.select(next(t for l, t in ed.targets() if l == "Arrow 1"))
    assert ed.properties.section_names() == ["Line", "Ends", "Position"]
    ed.select(next(t for l, t in ed.targets() if l == "Ellipse 1"))
    assert ed.properties.section_names() == ["Line", "Fill", "Position"]


def test_copy_and_paste_graph_format_between_graphs(window):
    src = graph_with_series(window, "B", "C")
    src.name = "Source"
    src.settings["series"][0]["style"] = {"color": "#112233", "linewidth": 2.0}
    src.settings["series"][1]["style"] = {"color": "#445566"}
    src.settings["layers"] = [{"x_range": [1, 5], "x_scale": "log10", "x_title": "Secret title"}]
    src.settings["text"] = {"tick_pt": 12.0}
    src.settings["page"] = {"width_mm": 150.0}
    dst = graph_with_series(window, "B", "C", "B")
    dst.name = "Target"
    dst.settings["series"][2]["style"] = {"color": "#999999"}
    dst.settings["layers"] = [{"x_title": "Mine"}]

    ed_src = open_graph(window, src)
    assert not ed_src.page_bar.formats.paste.isEnabled()
    ed_src.page_bar.formats.copy_seg.activated.emit(0)
    assert ed_src.page_bar.formats.paste.isEnabled()
    ed_dst = open_graph(window, dst)
    assert "Style only from Source" in ed_dst.page_bar.formats.paste.tip_text()
    window.undo_stack.clear()
    ed_dst.page_bar.formats.paste.click()
    assert [s["style"] for s in dst.settings["series"]] == [{"color": "#112233", "linewidth": 2.0}, {"color": "#445566"}, {}]
    assert dst.settings["layers"][0] == {"x_title": "Mine"}
    assert dst.settings["text"]["tick_pt"] == 12.0 and "width_mm" not in dst.settings.get("page", {})
    window.undo_stack.undo()
    assert dst.settings["series"][2]["style"] == {"color": "#999999"}

    open_graph(window, src)
    ed_src.page_bar.formats.copy_seg.activated.emit(1)
    open_graph(window, dst)
    assert "All but data" in ed_dst.page_bar.formats.paste.tip_text()
    ed_dst.page_bar.formats.paste.click()
    layer = dst.settings["layers"][0]
    assert layer["x_range"] == [1, 5] and layer["x_scale"] == "log10" and layer["x_title"] == "Mine"
    assert dst.settings["page"]["width_mm"] == 150.0
    assert dst.settings["series"][0]["y"] == "B" and dst.settings["series"][1]["y"] == "C"


def menu_actions(menu):
    return {a.text(): a for a in menu.actions() if not a.isSeparator()}


def test_graph_right_click_menus_act_on_their_target(window, monkeypatch):
    g = graph_with_series(window, "B", "C")
    ed = open_graph(window, g)
    stack = window.undo_stack
    stack.clear()

    menu = menu_actions(ed.view.build_context_menu(("series", 0)))
    menu["Hide Series"].trigger()
    assert g.settings["series"][0]["hidden"] is True and stack.count() == 1

    menu = menu_actions(ed.view.build_context_menu(("frame",), QPointF(100, 80)))
    assert list(menu) == ["Rescale All", "Show All Series", "Add Text", "Copy Image", "Export…"]
    assert menu["Show All Series"].isEnabled()
    menu["Show All Series"].trigger()
    assert all("hidden" not in s for s in g.settings["series"])
    assert not menu_actions(ed.view.build_context_menu(("page",), QPointF(5, 5)))["Show All Series"].isEnabled()
    menu["Add Text"].trigger()
    ann = g.settings["annotations"][-1]
    assert ann["type"] == "text" and ann["x_mm"] == pytest.approx(100 / st.PT_PER_MM)
    assert ed.view._edit is not None
    ed.view.end_text_edit(commit=False)

    menu = menu_actions(ed.view.build_context_menu(("annot", ann["id"])))
    assert list(menu) == ["Edit Text", "Delete"]
    ed.select(("annot", ann["id"]))
    menu["Delete"].trigger()
    assert not any(a["id"] == ann["id"] for a in g.settings.get("annotations", []))

    g.settings.setdefault("layers", [{}])[0].update(y_range=[0, 5], y_step=1)
    menu = menu_actions(ed.view.build_context_menu(("axis", "y")))
    assert list(menu) == ["Rescale Axis", "Rescale All", "Show Grid", "Hide Axis"]
    assert not menu["Show Grid"].isChecked()
    menu["Rescale Axis"].trigger()
    assert "y_range" not in g.settings["layers"][0] and "y_step" not in g.settings["layers"][0]
    menu["Show Grid"].trigger()
    assert g.settings["layers"][0]["y_grid_major"] is True
    assert menu_actions(ed.view.build_context_menu(("axis", "y")))["Show Grid"].isChecked()
    menu["Hide Axis"].trigger()
    assert [g.settings["layers"][0][f"y_{k}"] for k in ("line", "ticks", "labels")] == [False, False, False]

    g.settings["legend"] = {"hidden": [1]}
    menu = menu_actions(ed.view.build_context_menu(("legend",)))
    assert list(menu) == ["Hide Legend", "Show All Entries"] and menu["Show All Entries"].isEnabled()
    menu["Show All Entries"].trigger()
    assert "hidden" not in g.settings["legend"]
    menu["Hide Legend"].trigger()
    assert g.settings["legend"]["show"] is False


def test_series_style_clipboard_is_separate_from_graph_format(window):
    g = graph_with_series(window, "B", "C")
    g.settings["series"][0]["style"] = {"color": "#AA0000", "marker": "circle"}
    g.settings["series"][0]["kind"] = "scatter"
    ed = open_graph(window, g)
    props_mod.copy_graph_format(ed, "style")
    menu = menu_actions(ed.view.build_context_menu(("series", 0)))
    assert list(menu) == ["Hide Series", "Copy Series Style", "Paste Series Style"]
    assert not menu["Paste Series Style"].isEnabled()
    menu["Copy Series Style"].trigger()
    assert props_mod.clipboard.series_style == {"color": "#AA0000", "marker": "circle"}
    assert props_mod.clipboard.graph_format["scope"] == "style"
    menu2 = menu_actions(ed.view.build_context_menu(("series", 1)))
    assert menu2["Paste Series Style"].isEnabled()
    menu2["Paste Series Style"].trigger()
    assert g.settings["series"][1]["style"] == {"color": "#AA0000", "marker": "circle"}
    assert g.settings["series"][1]["kind"] == "scatter"
    window.undo_stack.undo()
    assert g.settings["series"][1]["style"] == {}


def test_annotation_tools_create_move_delete_and_undo(window):
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    window.undo_stack.clear()
    scene = ed.scene
    f = scene.frame
    window.commands.run("graph.rect")
    assert ed.tool == "rect"
    ed.finish_shape("rect", QPointF(f.left() + 50, f.top() + 200), QPointF(f.left() + 150, f.top() + 260))
    ann = g.settings["annotations"][0]
    assert ann["type"] == "rect" and ann["name"] == "Rectangle 1" and ed.tool == "pointer"
    assert ann["w_mm"] == pytest.approx(100 / st.PT_PER_MM)
    assert ed.target == ("annot", ann["id"])
    ed.finish_shape("arrow", QPointF(f.left() + 10, f.bottom() - 10), QPointF(f.left() + 100, f.bottom() - 100))
    arrow = g.settings["annotations"][1]
    assert arrow["head_end"] and arrow["x2"] > arrow["x1"] and arrow["y2"] > arrow["y1"]
    ed.add_annotation("text", x_mm=40.0, y_mm=30.0)
    assert [a["type"] for a in g.settings["annotations"]] == ["rect", "arrow", "text"]
    window.undo_stack.undo()
    assert len(g.settings["annotations"]) == 2
    window.undo_stack.redo()

    x0 = ann["x_mm"]
    ed.move_annotation(ann["id"], dict(ann), QPointF(st.PT_PER_MM * 10, 0))
    assert ed.annotation(ann["id"])["x_mm"] == pytest.approx(x0 + 10)
    ed.select(("annot", ann["id"]))
    assert ed.delete_selected()
    assert [a["type"] for a in g.settings["annotations"]] == ["arrow", "text"]
    assert ed.target == ("frame",)
    window.undo_stack.undo()
    assert len(g.settings["annotations"]) == 3


def test_text_annotation_edit_on_graph(window):
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    ed.view.resize(600, 450)
    ann_id = ed.add_annotation("text", x_mm=30.0, y_mm=30.0)
    edit = ed.view.begin_text_edit(ann_id)
    assert edit is not None
    edit.setText("Peak 1")
    ed.view.end_text_edit(commit=True)
    assert ed.annotation(ann_id)["text"] == "Peak 1"
    edit = ed.view.begin_text_edit(ann_id)
    edit.setText("ignored")
    edit.cancelled = True
    ed.view.end_text_edit(commit=True)
    assert ed.annotation(ann_id)["text"] == "Peak 1"


def test_click_selects_targets(window):
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    ed.view.resize(800, 600)
    f = ed.scene.frame
    from PySide6.QtTest import QTest
    for pt, target in ((QPointF(f.center().x(), f.bottom() + 40), ("axis", "x")),
                       (QPointF(f.left() - 40, f.center().y()), ("axis", "y")),
                       (QPointF(f.center().x(), f.top() + 5), ("frame",))):
        QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(pt).toPoint())
        assert ed.target == target
    s = ed.scene.series[0]
    j = 5
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(QPointF(s.px[j], s.py[j])).toPoint())
    assert ed.target == ("series", 0)
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, ed.view.to_widget(QPointF(ed.scene.legend.rect.center())).toPoint())
    assert ed.target == ("legend",)
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, QPoint(1, 1))
    assert not ed.show_selection and ed.target == ("legend",)


def test_the_legend_drags_with_a_grabbing_hand_in_one_undo_step(window):
    from PySide6.QtTest import QTest
    g = graph_with_series(window, "B", "C")
    ed = open_graph(window, g)
    ed.view.resize(800, 600)
    QApplication.processEvents()
    rect = ed.scene.legend.rect
    frame = ed.scene.frame
    a = ed.view.to_widget(rect.center()).toPoint()
    ed.view.mouseMoveEvent(_mouse_event(ed.view, a))
    assert ed.view.cursor().shape() == Qt.OpenHandCursor
    window.undo_stack.clear()
    QTest.mousePress(ed.view, Qt.LeftButton, Qt.NoModifier, a)
    assert ed.target == ("legend",) and ed.view.cursor().shape() == Qt.ClosedHandCursor
    shift = QPointF(frame.width() / 4, frame.height() / 3)
    for step in (0.5, 1.0):
        b = ed.view.to_widget(rect.center() + shift * step).toPoint()
        ed.view.mouseMoveEvent(_mouse_event(ed.view, b))
    QTest.mouseRelease(ed.view, Qt.LeftButton, Qt.NoModifier, b)
    assert ed.view.cursor().shape() == Qt.OpenHandCursor
    legend = g.settings["legend"]
    assert legend["place"] == "free"
    moved = ed.scene.legend.rect.topLeft() - rect.topLeft()
    # The screen point rounds to whole pixels, so allow about one pixel of page distance.
    tol = 1.5 / ed.view.page_transform()[0]
    assert moved.x() == pytest.approx(shift.x(), abs=tol) and moved.y() == pytest.approx(shift.y(), abs=tol)
    assert legend["x_mm"] * st.PT_PER_MM == pytest.approx(ed.scene.legend.rect.left() - frame.left(), abs=0.01)
    assert window.undo_stack.count() == 1
    window.undo_stack.undo()
    assert "place" not in g.settings.get("legend", {}) and ed.scene.legend.rect == rect


def test_a_click_on_the_legend_without_moving_changes_nothing(window):
    from PySide6.QtTest import QTest
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    window.undo_stack.clear()
    a = ed.view.to_widget(ed.scene.legend.rect.center()).toPoint()
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, a)
    assert ed.target == ("legend",) and window.undo_stack.count() == 0


def test_a_dragged_legend_moves_with_the_frame(qapp):
    import importlib
    render = importlib.import_module("xyplane.plot.render")
    settings = {"legend": {"place": "free", "x_mm": 10.0, "y_mm": 5.0}}
    eff = st.effective(settings)
    frame = QRectF(100, 50, 400, 300)
    ss = type("S", (), {"index": 0, "name": "B"})()
    lg = render._make_legend(eff, [ss], [], frame)
    assert lg.rect.topLeft() == QPointF(100 + 10 * st.PT_PER_MM, 50 + 5 * st.PT_PER_MM)
    lg = render._make_legend(eff, [ss], [], frame.translated(30, 20))
    assert lg.rect.topLeft() == QPointF(130 + 10 * st.PT_PER_MM, 70 + 5 * st.PT_PER_MM)


def test_copy_all_format_carries_the_dragged_legend_place():
    fmt = st.extract_format({"legend": {"place": "free", "x_mm": 12.0, "y_mm": 3.0}}, "all")
    out = {}
    st.apply_format(out, fmt)
    assert out["legend"]["place"] == "free" and (out["legend"]["x_mm"], out["legend"]["y_mm"]) == (12.0, 3.0)
    assert "x_mm" not in st.extract_format({"legend": {"place": "free", "x_mm": 12.0}}, "style")["legend"]


def test_pan_tool_drag_and_wheel(window):
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    ed.view.resize(800, 600)
    ed.set_tool("pan_scale")
    from PySide6.QtTest import QTest
    f = ed.scene.frame
    a = ed.view.to_widget(f.center()).toPoint()
    b = a + ed.view.to_widget(QPointF(f.center().x() + f.width() / 10, f.center().y())).toPoint() - a
    QTest.mousePress(ed.view, Qt.LeftButton, Qt.NoModifier, a)
    ed.view.mouseMoveEvent(_mouse_event(ed.view, b))
    QTest.mouseRelease(ed.view, Qt.LeftButton, Qt.NoModifier, b)
    lo, hi = g.settings["layers"][0]["x_range"]
    assert (lo, hi) == pytest.approx((-3.4, 10.6), abs=0.2)

    ed.wheel_axis("y", 1, f.center())
    lo, hi = g.settings["layers"][0]["y_range"]
    assert hi - lo == pytest.approx((ed.scene.axes["y"].auto[1] - ed.scene.axes["y"].auto[0]) / 1.15, rel=0.05)
    assert not ed.wheel_axis("y", -60, f.center())  # beyond 100 x the original span
    window.commands.run("graph.rescale")
    assert "y_range" not in g.settings["layers"][0] and "x_range" not in g.settings["layers"][0]


def _mouse_event(widget, point):
    from PySide6.QtGui import QMouseEvent
    return QMouseEvent(QEvent.MouseMove, QPointF(point), widget.mapToGlobal(QPointF(point)), Qt.NoButton,
                       Qt.LeftButton, Qt.NoModifier)


def test_view_zoom_and_pan_keep_page_visible(window):
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    ed.view.resize(800, 600)
    pos = QPointF(400, 300)
    pt = ed.view.to_page(pos)
    ed.view.zoom_at(pos, 2.0)
    assert ed.view.zoom == 2.0
    assert ed.view.to_page(pos).x() == pytest.approx(pt.x())
    ed.view.fit_page()
    assert ed.view.zoom == 1.0


def test_imported_graph_opens_and_paints(window):
    g = Graph("Imported", {"short_name": "Graph1", "series": [
        {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "B", "kind": "symbol", "plot_type_id": 201, "layer": 0,
         "style": {"marker": "circle", "markersize": 7.0, "color": "#FF0000"}},
        {"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "C", "kind": "line", "plot_type_id": 200, "layer": 0,
         "y_err": "D", "style": {"dash": "dash", "linewidth": 1.5}}],
        "layers": [{"x_range": [0.0, 10.0], "y_range": [0.0, 100.0], "x_scale": "linear", "y_scale": "linear"}]})
    window.folder.children.append(g)
    ed = open_graph(window, g)
    ed.view.resize(600, 450)
    image = ed.view.grab().toImage()
    assert image.width() == 600
    assert [n for n, _ in ed.targets()][-2:] == ["Series 1: B", "Series 2: C"]
    ed.select(("series", 0))
    ed.properties.show_section("Symbol")
    ed.view.grab()


def test_empty_graph_opens(window):
    g = window.new_item("graph")
    ed = window.current_editor()
    assert isinstance(ed, GraphEditor) and ed.graph is g
    ed.view.grab()
    assert ed.properties.section_names() == ["Frame", "Position"]


def test_page_bar_shows_pixels_and_follows_the_page_size(window):
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    bar = ed.page_bar
    assert bar.pixels.text() == "3216 × 2462 px" and bar.height() == 36
    assert not hasattr(bar, "width_mm")
    # The page size is set in Properties now; the pixel size follows it.
    ed.set_value(("page", "width_mm"), 200.0, "Change page size")
    assert bar.pixels.text().startswith("2362 × ")
    assert bar.dpi.value() == 300 and not bar.dpi.isHidden()
    bar.format.setCurrentText("PDF")
    assert ed.export_format == "pdf"
    assert bar.pixels.text() == "Vector, same page size" and bar.dpi.isHidden()
    bar.format.setCurrentText("TIF")
    assert ed.export_format == "tif" and not bar.dpi.isHidden() and "px" in bar.pixels.text()
    bar.dpi.setValue(600)
    assert ed.export_dpi == 600 and bar.pixels.text() == "4724 × 4924 px"


def test_page_bar_puts_format_copy_left_and_export_settings_beside_copy(window):
    _, bar = _fit_bar(window, 1600)
    x = lambda w: w.mapTo(bar, QPoint(0, 0)).x()
    right = lambda w: x(w) + w.width()
    assert bar.stage == bar.FULL and x(bar.format_label) < x(bar.formats) < x(bar.format)
    # The export format, dpi and pixel size sit together next to Copy, with the free room to their left.
    assert x(bar.format) - right(bar.formats) > 100
    assert right(bar.format) + bar.GAP == x(bar.dpi) and right(bar.dpi) + bar.GAP == x(bar.pixels)
    assert right(bar.pixels) + bar.GAP == x(bar.copy)
    # Export sits from the right edge by the same gap as between Copy and Export.
    assert bar.width() - right(bar.export) == x(bar.export) - right(bar.copy) == bar.GAP


def test_export_from_editor(window, tmp_path):
    g = graph_with_series(window, "B")
    ed = open_graph(window, g)
    ed.export_dpi = 50
    ed.export_format = "png"
    assert ed.export_to(tmp_path / "out.png")
    assert (tmp_path / "out.png").stat().st_size > 500


# Picker

def test_picker_tiles_reasons_and_recent(window):
    sh = window.sheet
    ed = window.open_item(window.book)
    ed.selection = (window.book, sh, [sh.columns[0], sh.columns[1]])
    window.commands.run("plot.picker")
    picker = window.plot_picker
    assert picker.isVisible()
    assert len(picker_mod.PLOT_TYPES) == 53
    # Bar is a Plot menu entry only, so it has an icon but no picker tile.
    assert {t.icon for t in picker_mod.PLOT_TYPES} | {"Bar"} == {p.stem for p in (theme.ROOT / "icons" / "plot48").glob("*.svg")}
    available = {"Line", "Scatter", "Line_and_Symbol", "Drop_Lines", "Column", "Area", "Probability_Plot",
                 "Main_Effects",
                 "PCA_Scores", "PCA_Loadings", "Biplot", "Scree", "Dendrogram", "Marginal_Plot",
                 "Box", "Violin", "Histogram", "Strip", "Interval_Plot", "Q-Q_Plot", "Control_Chart",
                 "2D_Kernel_Density", "Polar", "Vector",
                 # These choose their columns under the preview, from any sheet of the project.
                 "Double_Y", "Multiple_Y_Axes", "Panels", "Stacked_Panels", "Offset_Lines", "Waterfall"}
    for index, category in enumerate(picker_mod.CATEGORIES, start=1):
        picker.categories.setCurrentRow(index)
        assert all(picker.cell(t.id).tile.isEnabled() == (t.id in available)
                   for t in picker_mod.PLOT_TYPES if t.category == category)
    picker.categories.setCurrentRow(4)
    assert picker.cell("Contour").note.text() == "Needs numeric X, Y and Z columns."
    assert picker.cell("Heatmap").note.text() == "Needs a Z column."
    picker.categories.setCurrentRow(1)
    assert picker.cell("Line_Series").note.text() == "Needs a Label column."
    assert picker.cell("Fill_Between").note.text() == "Needs two Y columns."
    picker.categories.setCurrentRow(3)
    assert picker.cell("Grouped_Box").note.text() == "Needs a Label column and a Y column."
    assert [c for c in picker_mod.CATEGORIES] == ["2D", "Multi-axis & Panels", "Statistics & Quality", "Contour & 3D",
                                                  "Special Coordinates"]
    picker.search.setText("sCaTtEr")
    assert {cell.ptype.id for cell in picker.cells.values()} == {"Scatter", "Scatter_Matrix", "3D_Scatter"}
    picker._hovered(picker_mod.BY_ID["Scatter_Matrix"])
    assert picker.preview.text() == "Needs three numeric columns."
    picker._hovered(picker_mod.BY_ID["Scatter"])
    assert picker.preview.pixmap() is not None and not picker.preview.pixmap().isNull()
    picker.cell("Scatter").tile.click()
    assert picker_mod.recent == ["Scatter"]
    g = window.current_editor().graph
    assert g.settings["series"][0]["kind"] == "scatter"
    assert not picker.isVisible()
    window.open_item(window.book)
    window.commands.run("plot.picker")
    assert window.plot_picker.categories.currentItem().text() == "Recent"
    assert window.plot_picker.cell("Scatter").tile.isEnabled()


def test_picker_layout_columns_widths_and_headings(window):
    ed = window.open_item(window.book)
    ed.selection = (window.book, window.sheet, [window.sheet.columns[0], window.sheet.columns[1]])
    window.commands.run("plot.picker")
    picker = window.plot_picker
    QApplication.processEvents()
    assert picker_mod.COLUMNS == 5 and picker.categories.width() == 188
    assert picker.preview.parentWidget().width() == 268
    assert (picker.preview.width(), picker.preview.height()) == (236, 160)
    for category in picker_mod.CATEGORIES:
        shown = [t.id for _, types in picker_mod.category_groups(category) for t in types]
        assert sorted(shown) == sorted(t.id for t in picker_mod.PLOT_TYPES if t.category == category)
    assert [title for title, _ in picker_mod.category_groups("Statistics & Quality")][:4] == [
        "Distribution", "Fit check", "Multivariate", "Quality"]
    assert [title for title, _ in picker_mod.category_groups("Contour & 3D")] == ["Contour & Map", "3D"]
    assert [title for title, _ in picker_mod.category_groups("Multi-axis & Panels")] == [""]
    picker.categories.setCurrentRow(1)
    QApplication.processEvents()
    headings = [label.text() for label in picker.scroll.widget().findChildren(QLabel, "PickerGroup")]
    assert headings == ["Lines & Area", "Column"]
    assert picker.grid_title.text() == "2D" and picker.grid_note.text() == "10 types"
    row = picker.cell("Line").geometry().y()
    assert picker.cell("Drop_Lines").geometry().y() == row and picker.cell("Area").geometry().y() > row
    assert picker.cell("Line").tile.height() == 76 and picker.cell("Line").tile.width() > 80


def test_picker_without_selection(window):
    window.commands.run("plot.picker")
    picker = window.plot_picker
    assert "No columns selected" in picker.summary.text()
    assert picker.cell("Line").note.text() == "Select columns in a sheet first."
    assert not picker.cell("Line").tile.isEnabled()
    window.commands.run("plot.picker")  # opening again reuses the same panel
    assert window.plot_picker is picker








def test_graph_toolbar_buttons_show_only_on_graph_tabs(window):
    pointer = next(b for b in window.findChildren(CommandButton)
                   if b.defaultAction() is window.commands.action("graph.pointer"))
    assert not shown(window, pointer)
    open_graph(window, graph_with_series(window, "B"))
    assert shown(window, pointer)
    window.open_item(window.book)
    assert not shown(window, pointer)


def test_toolbar_buttons_show_only_their_own_tip(window):
    from PySide6.QtGui import QHelpEvent
    from PySide6.QtWidgets import QToolTip
    pointer = next(b for b in window.findChildren(CommandButton)
                   if b.defaultAction() is window.commands.action("graph.pointer"))
    assert pointer.defaultAction().toolTip()
    QToolTip.hideText()
    event = QHelpEvent(QEvent.ToolTip, QPoint(4, 4), pointer.mapToGlobal(QPoint(4, 4)))
    # The action's Qt tooltip would be a second tip beside the button's own balloon.
    assert pointer.event(event) and not QToolTip.isVisible() and pointer.tip_text()


def test_closing_one_graph_tab_keeps_properties_of_the_other(window):
    first = graph_with_series(window, "B")
    second = graph_with_series(window, "C")
    ed_first, ed_second = open_graph(window, first), open_graph(window, second)
    assert window._properties.widget is ed_second.properties
    window.open_item(first)
    window.close_item(second)
    assert window.current_editor() is ed_first
    assert window._properties.widget is ed_first.properties
    window.close_item(first)
    assert window._properties.widget is None


def test_minimizing_the_window_keeps_properties(window):
    ed = open_graph(window, graph_with_series(window, "B"))
    window.showMinimized()
    QApplication.processEvents()
    assert window._properties.widget is ed.properties


def test_new_graph_from_columns_undoes(window):
    sheet = window.sheet
    graph = create_graph(window, window.book, sheet, [sheet.columns[0], sheet.columns[1]])
    assert graph in window.folder.children
    window.undo_stack.undo()
    assert graph not in window.folder.children
    assert window.open_items() == []
    window.undo_stack.redo()
    assert graph in window.folder.children


def test_create_graph_is_one_undo_step(window):
    sheet = window.sheet
    window.undo_stack.clear()
    graph = create_graph(window, window.book, sheet, [sheet.columns[0], sheet.columns[1]])
    assert window.undo_stack.count() == 1
    assert window.undo_stack.undoText().startswith("Plot ")
    assert graph.settings["series"][0]["y"] == "B"
    window.undo_stack.undo()
    assert graph not in window.folder.children
    window.undo_stack.redo()
    assert graph in window.folder.children and graph.settings["series"][0]["y"] == "B"


def _form_text(section, label):
    return section.field(label)


def test_data_section_follows_renamed_columns_and_stores_error_id(window):
    sheet = window.sheet
    graph = create_graph(window, window.book, sheet, [sheet.columns[0], sheet.columns[1]])
    ed = window.current_editor()
    ed.select(("series", 0))
    ed.properties.show_section("Data")
    sec = ed.properties.section("Data")
    assert _form_text(sec, "Y").text() == "B"
    sheet.columns[1].name = "Stress"
    sheet.columns[3].name = "Err"
    window.project_changed.emit(window.project)
    assert _form_text(sec, "Y").text() == "Stress"
    assert _form_text(sec, "Y error").text() == "None"
    err_sec = ed.properties.section("Error bars")
    combo = _form_text(err_sec, "Y error")
    assert [combo.itemText(n) for n in range(combo.count())] == ["None", "Err"]
    window.undo_stack.clear()
    combo.setCurrentIndex(1)
    ser = graph.settings["series"][0]
    assert ser["y_err_id"] == sheet.columns[3].id and ser["y_err"] == "Err"
    assert _form_text(sec, "Y error").text() == "Err"
    sheet.columns[3].name = "Err2"
    window.project_changed.emit(window.project)
    assert combo.currentText() == "Err2"
    combo.setCurrentIndex(0)
    assert "y_err_id" not in graph.settings["series"][0]
    sheet.columns.remove(sheet.columns[1])
    window.project_changed.emit(window.project)
    assert _form_text(sec, "Y").text() == "B (not found)"  # the saved name shows when the id points nowhere


def test_targets_list_only_drawn_series(window):
    graph = graph_with_series(window, "B", "C")
    graph.settings["series"][1]["layer"] = 1
    ed = open_graph(window, graph)
    labels = [n for n, _ in ed.targets()]
    assert "Series 1: B" in labels and not any(n.startswith("Series 2") for n in labels)
    assert len(ed.scene.series) == 1


def test_picker_plots_the_selection_it_was_opened_with(window):
    sh = window.sheet
    ed = window.open_item(window.book)
    ed.selection = (window.book, sh, [sh.columns[0], sh.columns[1]])
    window.commands.run("plot.picker")
    picker = window.plot_picker
    ed.selection = (window.book, sh, [sh.columns[0], sh.columns[2]])
    picker.cell("Scatter").tile.click()
    graph = window.current_editor().graph
    assert [s["y"] for s in graph.settings["series"]] == ["B"]


def test_annotation_path_without_id_edits_nothing(window):
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    first = ed.add_annotation("text", x_mm=10.0, y_mm=10.0)
    before = copy_of(graph.settings)
    assert ed.annotation_path("missing", "text") is None
    assert ed.annotation_path(first, "text") == ("annotations", 0, "text")
    assert not ed.set_value(ed.annotation_path("missing", "text"), "x", "Change text")
    assert not ed.move_annotation("missing", {"type": "text", "x_mm": 0, "y_mm": 0}, QPointF(5, 5))
    assert graph.settings == before
    ed.select(("annot", first))
    ed.properties.show_section("Text")
    ed.edit("Delete annotation", lambda s: s.__setitem__("annotations", []))
    ed.properties.refresh()


def copy_of(value):
    import copy
    return copy.deepcopy(value)


@pytest.mark.parametrize("width", [1100, 800, 700])
def test_page_bar_fields_are_not_cut_when_narrow(window, width):
    ed = open_graph(window, graph_with_series(window, "B"))
    bar = ed.page_bar
    ed.resize(width, 500)
    bar.setFixedWidth(width)
    QApplication.processEvents()
    assert bar.height() == 36
    rects = []
    fmt = bar.format if bar.format.isVisible() else bar.format_menu
    for w in (bar.formats, fmt, bar.dpi, bar.copy, bar.export):
        top_left = w.mapTo(bar, QPoint(0, 0))
        assert top_left.x() >= 0 and top_left.x() + w.width() <= width, w
        if hasattr(w, "edit"):
            assert w.edit.contentsRect().width() >= w.edit.fontMetrics().horizontalAdvance("2400"), w
        elif w is not bar.formats:
            assert w.width() >= w.sizeHint().width() - (2 if sys.platform == "darwin" else 1), w
        assert 0 <= top_left.y() and top_left.y() + w.height() <= bar.height(), w
        rects.append(QRect(top_left, w.size()))
    for i, a in enumerate(rects):
        assert all(not a.intersects(b) for b in rects[i + 1:]), (width, a)
    label = bar.pixels.mapTo(bar, QPoint(0, 0))
    assert label.x() + bar.pixels.width() <= bar.copy.mapTo(bar, QPoint(0, 0)).x()


def test_add_data_to_graph_undoes(window):
    graph = graph_with_series(window, "B", kind="scatter")
    sh = window.sheet
    window.undo_stack.clear()
    from xyplane.ui.graph import add_data_to_graph
    add_data_to_graph(window, graph, window.book, sh, [sh.columns[0], sh.columns[2]])
    assert [(s["y"], s["kind"]) for s in graph.settings["series"]] == [("B", "scatter"), ("C", "scatter")]
    assert window.undo_stack.count() == 1
    window.undo_stack.undo()
    assert [s["y"] for s in graph.settings["series"]] == ["B"]
    with pytest.raises(ValueError):
        add_data_to_graph(window, graph, window.book, sh, [sh.columns[0]])


def test_add_data_command_needs_columns_and_uses_chosen_graph(window, monkeypatch):
    graph = graph_with_series(window, "B")
    other = Graph("Other", {"series": []})
    window.folder.children.append(other)
    sheet_ed = window.open_item(window.book)
    assert not window.commands.get("plot.add_data").is_enabled()
    sheet_ed.selection = (window.book, window.sheet, [window.sheet.columns[0], window.sheet.columns[2]])
    assert window.commands.get("plot.add_data").is_enabled()
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Other", True))
    window.commands.run("plot.add_data")
    assert [s["y"] for s in other.settings["series"]] == ["C"]
    assert [s["y"] for s in graph.settings["series"]] == ["B"]
    assert window.current_editor().graph is other


def test_add_data_dialog_tells_same_name_graphs_apart(window, monkeypatch):
    plain = graph_with_series(window, "B")
    folder = Folder("Runs")
    first = Graph("Dup", {"series": []})
    second = Graph("Dup", {"series": []})
    folder.children.append(second)
    window.folder.children.extend([first, folder])
    window.refresh_tree()
    sheet_ed = window.open_item(window.book)
    sheet_ed.selection = (window.book, window.sheet, [window.sheet.columns[0], window.sheet.columns[2]])
    from PySide6.QtWidgets import QInputDialog
    seen = []

    def pick(parent, title, label, items, *a, **k):
        seen.extend(items)
        return next(i for i in items if "Runs" in i), True
    monkeypatch.setattr(QInputDialog, "getItem", pick)
    window.commands.run("plot.add_data")
    assert len(set(seen)) == len(seen) and "Dup (Folder 1/Runs)" in seen and "Dup (Folder 1)" in seen
    # Only names that repeat carry their folder.
    assert plain.name in seen
    assert [s["y"] for s in second.settings["series"]] == ["C"]
    assert first.settings["series"] == []


def test_new_graph_name_survives_a_non_ascii_digit_name(window):
    window.folder.children.append(Graph("Graph \u00b2", {"series": []}))
    window.folder.children.append(Graph("Graph 4", {"series": []}))
    sh = window.sheet
    graph = create_graph(window, window.book, sh, [sh.columns[0], sh.columns[1]])
    assert graph.name == "Graph 5"


def test_plot_menu_has_recent_and_category_submenus(window):
    menu = window.menu("Plot")
    subs = {a.text(): a.menu() for a in menu.actions() if a.menu() is not None}
    assert list(subs) == ["Recent", "2D", "Multi-axis & Panels", "Statistics & Quality", "Contour & 3D",
                          "Special Coordinates"]
    assert "Add Data to Graph\u2026" in [a.text() for a in menu.actions()]
    recent_menu = subs["Recent"]
    recent_menu.aboutToShow.emit()
    assert [a.text() for a in recent_menu.actions()] == ["Nothing plotted yet"]
    sh = window.sheet
    create_graph(window, window.book, sh, [sh.columns[0], sh.columns[1]], "scatter")
    recent_menu.aboutToShow.emit()
    assert [a.text() for a in recent_menu.actions()] == ["Scatter"]
    sheet_ed = window.open_item(window.book)
    sheet_ed.selection = (window.book, sh, [sh.columns[0], sh.columns[2]])
    before = len(window.folder.children)
    recent_menu.aboutToShow.emit()
    recent_menu.actions()[0].trigger()
    assert len(window.folder.children) == before + 1
    window.open_item(window.book)
    stats = subs["Statistics & Quality"]
    stats.aboutToShow.emit()
    actions = {a.text(): a for a in stats.actions()}
    assert not actions["Scatter Matrix"].isEnabled()
    assert actions["PCA Scores"].isEnabled()
    actions["PCA Scores"].trigger()
    assert window.current_editor().graph.settings["stat_plot"]["kind"] == "pca-scores"
    assert len(window.folder.children) == before + 2
    assert getattr(window, "plot_picker", None) is None


@pytest.mark.parametrize("width", [1600, 620, 540])
def test_copy_format_buttons_keep_their_text_when_the_bar_is_narrow(window, width):
    _, bar = _fit_bar(window, width)
    formats = bar.formats
    assert bar.stage != bar.MENU
    seg = formats.copy_seg
    # Every segment is as wide as its text needs: nothing is cut to "...".
    assert all(w >= b - 1 for w, b in zip(seg.segment_widths(), seg._basis()))
    seg_right = seg.mapTo(bar, seg.rect().topRight()).x()
    assert seg_right < formats.paste.mapTo(bar, formats.paste.rect().topLeft()).x()
    assert formats.paste.mapTo(bar, formats.paste.rect().topRight()).x() <= width


def test_a_short_bar_folds_the_format_buttons_into_one_menu(window):
    ed, bar = _fit_bar(window, 420)
    formats = bar.formats
    assert bar.stage == bar.MENU and formats.menu_button.isVisible() and not formats.paste.isVisible()
    assert not formats.paste_action.isEnabled()
    formats.menu.actions()[0].trigger()
    assert formats.paste_action.isEnabled()
    bar.setFixedWidth(1600)
    QApplication.processEvents()
    assert bar.stage == bar.FULL and formats.paste.isVisible() and not formats.menu_button.isVisible()
    assert formats.paste.isEnabled()


@pytest.mark.parametrize("width", [240, 270, 400])
def test_properties_section_buttons_do_not_overlap(window, width):
    ed = open_graph(window, graph_with_series(window, "B"))
    ed.select(("series", 0))
    props = ed.properties
    props.setFixedWidth(width)
    props.resize(width, 600)
    props.show()
    QApplication.processEvents()
    buttons = props.chips.buttons()
    assert len(buttons) == len(props.section_names()) >= 4
    assert props.chips.labels() == props.section_names()
    rects = [b.geometry() for b in buttons]
    widths = {r.width() for r in rects[:3]}
    assert max(widths) - min(widths) <= 1
    for i, a in enumerate(rects):
        assert props.chips.rect().contains(a), (width, i)
        for b in rects[i + 1:]:
            assert not a.intersects(b), (width, a, b)


def test_scroll_bar_keeps_the_right_edge_of_the_fields(window):
    ed = open_graph(window, graph_with_series(window, "B"))
    props = ed.properties
    props.setFixedWidth(280)
    props.resize(280, 900)
    props.show()
    QApplication.processEvents()
    assert props._body.contentsMargins().right() == 14
    props.setFixedHeight(260)
    QApplication.processEvents()
    bar = props.findChild(QScrollArea).verticalScrollBar()
    assert bar.maximum() > 0, props.height()
    assert props._body.contentsMargins().right() == max(0, 14 - bar.sizeHint().width())


def test_selection_has_no_page_and_shows_the_path(window):
    ed = open_graph(window, graph_with_series(window, "B", "C"))
    props = ed.properties
    assert "Page" not in [label for label, _ in ed.targets()]
    assert props.selection.accessibleName() == "Selection"
    ed.select(("series", 0))
    assert props.path.text() == f"Layer 1 › {window.book.name} › {window.sheet.name}"
    ed.select(("frame",))
    assert props.path.text() == f"{ed.graph.name} › Layer 1"
    ed.select(("page",))
    ed.set_value(("page", "background"), "#EEEEEE", "Change background")
    assert ed.target == ("page",) and props.section_names() == ["Page"]


@pytest.mark.parametrize("width", [240, 283, 400])
def test_every_section_stays_inside_the_panel_width(window, width):
    from PySide6.QtWidgets import QScrollArea

    ed = open_graph(window, graph_with_series(window, "B", "C"))
    for kind in st.ANNOTATION_TYPES:
        ed.add_annotation(kind)
    props = ed.properties
    props.setFixedWidth(width)
    props.resize(width, 700)
    props.show()
    scroll = props.findChild(QScrollArea)
    limit = scroll.viewport().mapTo(props, QPoint(scroll.viewport().width(), 0)).x()
    for label, target in ed.targets():
        ed.select(target)
        for name in props.section_names():
            props.show_section(name)
            QApplication.processEvents()
            assert scroll.widget().width() <= scroll.viewport().width(), (width, label, name)
            section = props.section(name)
            for w in section.findChildren(QWidget):
                if w.isVisibleTo(section) and w.parentWidget() is not None and not w.isWindow():
                    right = w.mapTo(props, QPoint(w.width(), 0)).x()
                    assert right <= limit, (width, label, name, w, right, limit)


def test_frame_section_has_ratio_box_with_arrows(window):
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    ed.select(("frame",))
    sec = ed.properties.section("Frame")
    box = sec.findChild(props_mod._RatioBox)
    assert box is not None and box.height() == 136
    d = st.DEFAULTS["frame"]
    assert box.box().width() / box.box().height() == pytest.approx(d["width_mm"] / d["height_mm"], rel=0.02)
    assert set(box.arrows) == {"Narrower", "Wider", "Shorter", "Taller"}
    assert box.arrows["Wider"].geometry().left() > box.box().right()
    assert box.arrows["Taller"].geometry().top() > box.box().bottom()
    sides = [c.text() for c in sec.findChildren(props_mod.CheckBox)]
    assert sides == ["Left", "Top", "Right", "Bottom"]


def test_ratio_boxes_show_all_digits_at_the_narrowest_panel(window, qapp):
    ed = open_graph(window, graph_with_series(window, "B"))
    ed.select(("frame",))
    sizes = window._split.sizes()
    sizes[1] += sizes[2] - 240
    sizes[2] = 240
    window._split.setSizes(sizes)
    qapp.processEvents()
    assert window._split.sizes()[2] == 240
    boxes = [f for f in ed.properties.findChildren(NumberField) if f.accessibleName().startswith("Ratio")]
    assert len(boxes) == 2
    for box in boxes:
        text = box.edit.text()
        assert box.edit.width() >= QFontMetrics(box.edit.font()).horizontalAdvance(text) + 16, text


def test_book_toolbar_order_is_plot_columns_kinds(window):
    from xyplane.ui import sheet as sheet_mod
    other = MainWindow(Project(Folder("Project", [])))
    install(other)
    sheet_mod.install(other)
    install_kind_buttons(other)
    ids = []
    for action in other._toolbar.actions():
        button = other._toolbar.widgetForAction(action)
        if isinstance(button, CommandButton) and action in other._kind_toolbar_actions["book"]:
            ids.append(button.command.id)
    other.close()
    assert ids == ["plot.picker", "data.add_column", "data.set_x", "data.set_y", "data.set_z", "data.set_yerr",
                   "data.set_values", "plot.line", "plot.scatter", "plot.line_symbol"]


def test_book_toolbar_has_plot_and_kind_buttons(window):
    buttons = {b.command.id: b for b in window.findChildren(CommandButton)}
    plot_button = buttons["plot.picker"]
    assert not shown(window, plot_button)
    window.open_item(window.book)
    for cid in ("plot.picker", "plot.line", "plot.scatter", "plot.line_symbol"):
        assert shown(window, buttons[cid]), cid
    assert plot_button.text() == "Plot" and plot_button.toolButtonStyle() == Qt.ToolButtonTextBesideIcon
    window.commands.refresh()
    assert plot_button.text() == "Plot"
    plot_button.click()
    assert window.plot_picker.isVisible()
    open_graph(window, graph_with_series(window, "B"))
    assert not shown(window, plot_button)


def test_clicking_book_source_in_properties_opens_book_and_sheet(qapp):
    from PySide6.QtWidgets import QPushButton
    from xyplane.ui import sheet as sheet_mod

    x = np.linspace(0, 5, 6)
    s1 = Sheet("First", [Column("A", x, role="X"), Column("B", x, role="Y")])
    s2 = Sheet("Second", [Column("A", x, role="X"), Column("B", x * 2, role="Y")])
    book = Book("DataBook", [s1, s2])
    g = Graph("PlotG", {"series": [{"book": book.name, "sheet": s2.name, "x": "A", "y": "B",
                                    "x_id": s2.columns[0].id, "y_id": s2.columns[1].id,
                                    "kind": "line", "style": {}}]})
    w = MainWindow(Project(Folder("Project", [book, g])))
    try:
        sheet_mod.install(w)
        install(w)
        install_kind_buttons(w)
        w.show()
        ed = w.open_item(g)
        ed.select(("series", 0))
        QApplication.processEvents()
        btn = next(b for b in ed.properties.findChildren(QPushButton) if b.accessibleName() == "Open source book")
        assert btn.text() == "DataBook / Second" and btn.isEnabled()
        btn.click()
        QApplication.processEvents()
        cur = w.current_editor()
        assert isinstance(cur, sheet_mod.SheetEditor) and cur.book is book
        assert cur.sheet is s2
    finally:
        w.setWindowModified(False)
        w.close()


def test_plot_tile_children_are_parented_and_icons_cached(qapp):
    ptype = picker_mod.BY_ID["Scatter_Matrix"]
    tile = picker_mod.PlotTile(ptype, "Needs three numeric columns.", lambda *_: None)
    try:
        assert tile.note.parentWidget() is tile
        assert not tile.note.isWindow()
        assert tile.tile.parentWidget() is tile
        assert not tile.tile.isWindow()
        assert picker_mod.icon_for(ptype) is picker_mod.icon_for(ptype)
    finally:
        tile.deleteLater()


def test_frame_resize_move_align_and_margins_undo(window):
    from PySide6.QtWidgets import QToolButton

    def named(section, name):
        return next(b for b in section.findChildren(QToolButton) if b.accessibleName() == name or b.text() == name)

    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    ed.select(("frame",))
    QApplication.processEvents()
    props = ed.properties

    props.show_section("Frame")
    old_w = graph.settings.get("frame", {}).get("width_mm", st.DEFAULTS["frame"]["width_mm"])
    old_h = graph.settings.get("frame", {}).get("height_mm", st.DEFAULTS["frame"]["height_mm"])
    old_pw = graph.settings.get("page", {}).get("width_mm", st.DEFAULTS["page"]["width_mm"])
    named(props.section("Frame"), "Wider").click()
    assert graph.settings["frame"]["width_mm"] == pytest.approx(old_w + 2.0)
    assert graph.settings["page"]["width_mm"] == pytest.approx(old_pw + 2.0)
    named(props.section("Frame"), "Shorter").click()
    assert graph.settings["frame"]["height_mm"] == pytest.approx(old_h - 2.0)

    props.show_section("Position")
    pos_sec = props.section("Position")
    old_left = graph.settings["frame"].get("left_mm", st.DEFAULTS["frame"]["left_mm"])
    named(pos_sec, "Move right").click()
    assert graph.settings["frame"]["left_mm"] == pytest.approx(old_left + 1.0)
    assert graph.settings["page"]["width_mm"] == pytest.approx(old_pw + 2.0)

    align = next(s for s in pos_sec.findChildren(SegmentedButton) if s.accessibleName() == "Align horizontally")
    align.activated.emit(0)
    left_aligned = graph.settings["frame"]["left_mm"]
    align.activated.emit(2)
    assert graph.settings["frame"]["left_mm"] > left_aligned

    named(pos_sec, "Reset margins").click()
    window.undo_stack.undo()
    assert graph.settings["frame"]["left_mm"] > left_aligned


def test_axis_grid_reverse_and_legend_items_properties(window):
    from PySide6.QtWidgets import QCheckBox, QToolButton

    graph = graph_with_series(window, "B", "C")
    ed = open_graph(window, graph)

    ed.select(("axis", "x"))
    QApplication.processEvents()
    props = ed.properties
    assert props.section_names() == ["Scale", "Title", "Ticks", "Labels", "Grid"]
    scale_sec = props.section("Scale")
    rev = next(c for c in scale_sec.findChildren(QCheckBox))
    rev.click()
    assert graph.settings["layers"][0]["x_reverse"] is True
    assert ed.scene.axes["x"].pos(0.0) > ed.scene.axes["x"].pos(10.0)

    props.show_section("Grid")
    grid_sec = props.section("Grid")
    grid_sec.findChildren(QCheckBox)[0].click()
    assert graph.settings["layers"][0]["x_grid_major"] is True

    ed.select(("legend",))
    QApplication.processEvents()
    props.show_section("Items")
    items_sec = props.section("Items")
    down = next(b for b in items_sec.findChildren(QToolButton) if b.accessibleName() == "Move series 1 down")
    down.click()
    assert graph.settings["legend"]["order"] == [1, 0]
    assert [ss.index for ss, _ in ed.scene.legend.rows] == [1, 0]

    chk = next(c for c in items_sec.findChildren(QCheckBox) if c.accessibleName() == "Show series 1 in legend")
    chk.click()
    assert graph.settings["legend"]["hidden"] == [0]
    assert [ss.index for ss, _ in ed.scene.legend.rows] == [1]

    next(b for b in items_sec.findChildren(QToolButton) if b.text() == "Reset items").click()
    assert "order" not in graph.settings.get("legend", {})
    assert "hidden" not in graph.settings.get("legend", {})


def test_plot_picker_mapping_and_plot_into_existing_graph(window):
    existing = graph_with_series(window, "B")
    sh = window.sheet
    ed = window.open_item(window.book)
    ed.selection = (window.book, sh, [sh.columns[0], sh.columns[2], sh.columns[3]])

    window.commands.run("plot.picker")
    picker = window.plot_picker
    assert "X: A" in picker.mapping_text()
    assert "Y: C" in picker.mapping_text()
    assert "YErr: D" in picker.mapping_text()
    assert picker.target_combo.count() == 2
    assert picker.target_combo.itemText(0) == "New graph"
    assert picker.target_combo.itemData(1) is existing

    picker.target_combo.setCurrentIndex(1)
    picker._hovered(picker_mod.BY_ID["Scatter"])
    assert picker.plot_button.isEnabled()
    picker.plot_button.click()
    assert not picker.isVisible()
    assert len(existing.settings["series"]) == 2
    assert existing.settings["series"][1]["y"] == "C"
    assert existing.settings["series"][1]["kind"] == "scatter"

    window.open_item(window.book)
    window.commands.run("plot.picker")
    picker.cancel_button.click()
    assert not picker.isVisible()
    assert len(existing.settings["series"]) == 2


# Series sections: where values come from, error bars, lists in All series, colors


def _live(section, cls):
    """The widgets of a kind that the user can see; rows that were replaced stay as children until Qt deletes them,
    and new rows show when Qt next runs its events."""
    QApplication.processEvents()
    return [w for w in section.findChildren(cls) if w.isVisibleTo(section)]


def _pixels(window, graph):
    image = plot.render_image(graph, window.project, dpi=96)
    return bytes(image.constBits())


def _series_with_errors(window, *ys, **style):
    graph = graph_with_series(window, *ys)
    graph.settings["series"][0]["y_err"] = "D"
    graph.settings["series"][0]["style"] = dict(style)
    return graph


def test_series_style_reads_old_values_as_the_nearest_new_ones():
    def style(**values):
        return st.series_style({"style": values}, 0, "line+symbol")

    assert style(marker_fill="filled")["marker_fill"] == "solid"
    assert style(marker_fill="hollow")["marker_fill"] == "white"
    assert style(marker_fill="light")["marker_fill"] == "light"
    assert style(marker_fill="odd")["marker_fill"] == "solid"
    assert style(fill_pattern="solid")["fill_pattern"] == "none"
    assert style(fill_pattern="cross")["fill_pattern"] == "grid"
    assert style(fill_pattern="diag_cross")["fill_pattern"] == "diag_cross"
    assert style(fill_pattern="horiz")["fill_pattern"] == "horiz"
    for old, new in (("shortdash", "dash"), ("shortdot", "dot"), ("shortdashdot", "dashdot"),
                     ("dashdotdot", "dashdot"), ("longdash", "longdash"), ("dash", "dash"), ("zigzag", "solid")):
        assert style(dash=old)["dash"] == new
    # Nothing new is set: the look of a graph saved earlier does not change.
    plain = style()
    assert (plain["bar_width"], plain["err_show"], plain["err_style"], plain["err_dir"], plain["err_cap"],
            plain["err_color"]) == (80.0, True, "bars", "both", 6.0, "series")
    assert plain["err_width"] == 0.75 and style(linewidth=2.0)["err_width"] == 2.0


def test_all_series_lists_apply_by_position_and_own_values_win():
    all_s = {"colors": ["#111111", "#222222"],
             "symbols": [{"marker": "circle", "fill": "none", "pattern": "dots"}, {"marker": "diamond"}],
             "lines": ["dash", "longdash", "dot"]}
    s0, s1, s2 = (st.series_style({}, i, "line+symbol", all_s) for i in range(3))
    assert [s["color"] for s in (s0, s1, s2)] == ["#111111", "#222222", "#111111"]
    assert [s["marker"] for s in (s0, s1, s2)] == ["circle", "diamond", "circle"]
    assert (s0["marker_fill"], s0["marker_pattern"], s1["marker_fill"], s1["marker_pattern"]) == (
        "none", "dots", "solid", "none")
    assert [s["dash"] for s in (s0, s1, s2)] == ["dash", "longdash", "dot"]
    assert s0["marker_color"] == "#111111"
    own = st.series_style({"style": {"color": "#ABCDEF", "dash": "solid"}}, 0, "line+symbol", all_s)
    assert own["color"] == "#ABCDEF" and own["dash"] == "solid" and own["marker_color"] == "#ABCDEF"
    single = st.series_style({}, 1, "line+symbol", {**all_s, "style": {"color": "#00FF00", "dash": "dot"}})
    assert single["color"] == "#00FF00" and single["dash"] == "dot"


def test_error_bar_settings_change_the_drawing(window):
    # The bars must stand out of the symbols, or a change in them would not show in the image.
    window.sheet.columns[3].values = np.full(11, 12.0)
    graph = _series_with_errors(window, "B", "C")
    open_graph(window, graph)
    style = graph.settings["series"][0]["style"]
    base = _pixels(window, graph)

    def drawn(**values):
        style.clear()
        style.update(values)
        return _pixels(window, graph)

    assert drawn(err_cap=6.0, err_show=True) == base  # the cap that was fixed before is the default
    variants = {name: drawn(**values) for name, values in {
        "hidden": {"err_show": False}, "no cap": {"err_cap": 0.0}, "wide cap": {"err_cap": 16.0},
        "band": {"err_style": "band"}, "plus": {"err_dir": "plus"}, "minus": {"err_dir": "minus"},
        "black": {"err_color": "black"}, "thick": {"err_width": 3.0}}.items()}
    assert all(image != base for image in variants.values())
    assert len(set(variants.values())) == len(variants)
    assert drawn(err_show=False) == drawn(err_show=False, err_cap=12.0)  # nothing drawn: nothing to differ


def test_symbol_fill_pattern_and_column_width_change_the_drawing(window):
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    style = graph.settings["series"][0].setdefault("style", {})

    def drawn(**values):
        style.clear()
        style.update(values)
        return _pixels(window, graph)

    fills = [drawn(marker_fill=fill) for fill in ("solid", "light", "white", "none")]
    assert len(set(fills)) == 4
    assert drawn(marker_fill="hollow") == drawn(marker_fill="white")  # the old name draws as the nearest new one
    assert drawn(marker_fill="white", marker_pattern="dots") != drawn(marker_fill="white")
    assert drawn(dash="longdash") != drawn(dash="dash")

    style.clear()
    ed.set_value(("series", 0, "kind"), "column", "Change plot type")
    ss = ed.scene.series[0]
    spacing = float(np.diff(np.sort(ss.px)).min())
    assert ss.half == pytest.approx(0.4 * spacing)
    ed.set_value(("series", 0, "style", "bar_width"), 100.0, "Change width")
    assert ed.scene.series[0].half == pytest.approx(0.5 * spacing)
    ed.set_value(("series", 0, "style", "bar_width"), 40.0, "Change width")
    assert ed.scene.series[0].half == pytest.approx(0.2 * spacing)


def test_series_sections_say_where_values_come_from_and_give_them_back(window):
    graph = graph_with_series(window, "B", "C")
    ed = open_graph(window, graph)
    ed.select(("series", 1))
    props = ed.properties
    props.show_section("Line")
    sec = props.section("Line")
    use_all = next(b for b in sec.findChildren(QToolButton) if b.text() == "Use All series")
    say = lambda: next(l for l in sec.findChildren(props_mod.ElidedLabel) if "series." in l.text()).text()
    assert use_all.isHidden() and say() == "From All series."
    window.undo_stack.clear()
    sec.field("Width").setValue(3.0)
    sec.field("Style").setCurrentIndex(sec.field("Style").findData("longdash"))
    assert not use_all.isHidden() and say() == "Set on this series."
    assert ed.scene.series[1].style["linewidth"] == 3.0 and ed.scene.series[1].style["dash"] == "longdash"
    assert ed.scene.series[0].style["linewidth"] == 0.5
    count = window.undo_stack.count()
    use_all.click()
    assert window.undo_stack.count() == count + 1
    assert not graph.settings["series"][1]["style"]
    assert use_all.isHidden() and ed.scene.series[1].style["dash"] == "solid"
    window.undo_stack.undo()
    assert graph.settings["series"][1]["style"]["linewidth"] == 3.0

    # The plot type has the same row, and it compares with the type set for All series.
    props.show_section("Plot type")
    type_sec = props.section("Plot type")
    type_back = next(b for b in type_sec.findChildren(QToolButton) if b.text() == "Use All series")
    assert type_back.isHidden()
    ed.set_value(("all_series", "kind"), "line+symbol", "All series type")
    ed.set_value(("series", 1, "kind"), "scatter", "Change plot type")
    props.show_section("Plot type")
    type_sec = props.section("Plot type")
    type_back = next(b for b in type_sec.findChildren(QToolButton) if b.text() == "Use All series")
    assert not type_back.isHidden()
    type_back.click()
    assert graph.settings["series"][1]["kind"] == "line+symbol"


def test_error_bars_section_writes_series_values_and_all_series_defaults(window):
    graph = graph_with_series(window, "B", "C")
    graph.settings["series"][0]["y_err"] = "D"
    ed = open_graph(window, graph)
    ed.select(("series", 0))
    props = ed.properties
    assert "Error bars" in props.section_names()
    props.show_section("Error bars")
    sec = props.section("Error bars")
    style = lambda: graph.settings["series"][0]["style"]
    sec.field("Style").setCurrentIndex(1)
    assert style()["err_style"] == "band"
    sec.field("Cap width").setValue(10.0)
    assert style()["err_cap"] == 10.0
    sec.field("Line width").setValue(1.5)
    assert style()["err_width"] == 1.5
    sec.field("Direction").setCurrentIndex(sec.field("Direction").findData("plus"))
    assert style()["err_dir"] == "plus"
    sec.field("Color").setCurrentIndex(sec.field("Color").findData("black"))
    assert style()["err_color"] == "black"
    sec.field("Show").setChecked(False)
    assert style()["err_show"] is False
    assert ed.scene.series[0].style["err_show"] is False and ed.scene.series[0].style["err_style"] == "band"
    next(b for b in sec.findChildren(QToolButton) if b.text() == "Use All series").click()
    assert not style() and ed.scene.series[0].style["err_style"] == "bars"

    # A series without a YErr column keeps the fields but they do nothing, so they are off.
    ed.select(("series", 1))
    props.show_section("Error bars")
    other = props.section("Error bars")
    assert not other.field("Cap width").isEnabled() and other.field("Y error").isEnabled()

    ed.select(("all_series",))
    props.show_section("Error bars")
    all_sec = props.section("Error bars")
    all_sec.field("Cap width").setValue(8.0)
    all_sec.field("Style").setCurrentIndex(1)
    assert graph.settings["all_series"]["style"]["err_cap"] == 8.0
    assert [s.style["err_cap"] for s in ed.scene.series] == [8.0, 8.0]
    ed.set_value(("series", 1, "style", "err_cap"), 3.0, "Change cap")
    assert [s.style["err_cap"] for s in ed.scene.series] == [8.0, 3.0]
    assert [s.style["err_style"] for s in ed.scene.series] == ["band", "band"]


def test_all_series_series_section_lists_source_and_own_values(window):
    graph = graph_with_series(window, "B", "C")
    ed = open_graph(window, graph)
    ed.select(("all_series",))
    props = ed.properties
    assert props.section_names()[0] == "Series"
    sec = props.section("Series")
    texts = [l.text() for l in _live(sec, props_mod.ElidedLabel)]
    assert "Book1 / Sheet1 · B" in texts and "Book1 / Sheet1 · C" in texts
    assert texts.count("All from here") == 2
    every = next(b for b in sec.findChildren(QToolButton) if b.text() == "Use All series for every series")
    assert every.isHidden()
    ed.set_value(("series", 1, "style", "linewidth"), 2.0, "Change width")
    props.show_section("Series")
    texts = [l.text() for l in _live(sec, props_mod.ElidedLabel)]
    assert "Own line" in texts and not every.isHidden()
    edit = next(b for b in _live(sec, QToolButton) if b.text() == "Edit")
    edit.click()
    assert ed.target == ("series", 0)


def test_all_series_symbol_and_line_lists_are_used_in_turn(window):
    graph = graph_with_series(window, "B", "C", "B")
    ed = open_graph(window, graph)
    ed.select(("all_series",))
    props = ed.properties
    props.show_section("Symbol")
    sec = props.section("Symbol")

    def boxes(name):
        return [c for c in _live(sec, QComboBox) if c.accessibleName().startswith(name + " of symbol")]

    assert len(boxes("Shape")) == 5 and boxes("Shape")[0].currentData() == "square"
    box = boxes("Shape")[0]
    box.setCurrentIndex(box.findData("diamond"))
    stored = graph.settings["all_series"]["symbols"]
    assert len(stored) == 5 and stored[0] == {"marker": "diamond", "fill": "solid", "pattern": "none"}
    assert ed.scene.series[0].style["marker"] == "diamond"
    box = boxes("Fill")[1]
    box.setCurrentIndex(box.findData("none"))
    assert ed.scene.series[1].style["marker_fill"] == "none"
    box = boxes("Pattern")[2]
    box.setCurrentIndex(box.findData("grid"))
    assert ed.scene.series[2].style["marker_pattern"] == "grid"
    # Take the list down to two symbols: the third series starts the list again.
    for _ in range(3):
        [b for b in _live(sec, QToolButton) if b.accessibleName().startswith("Remove symbol")][-1].click()
    assert len(graph.settings["all_series"]["symbols"]) == 2
    assert ed.scene.series[2].style["marker"] == ed.scene.series[0].style["marker"] == "diamond"
    assert not [b for b in _live(sec, QToolButton) if b.accessibleName() == "Remove symbol 3"]
    next(b for b in sec.findChildren(QToolButton) if b.text() == "+ Add symbol").click()
    assert len(graph.settings["all_series"]["symbols"]) == 3
    size = sec.field("Size")
    size.setValue(12.0)
    assert [s.style["markersize"] for s in ed.scene.series] == [12.0] * 3

    ed.select(("all_series",))
    props.show_section("Line")
    line_sec = props.section("Line")
    line_sec.field("Width").setValue(1.5)
    style_box = next(c for c in _live(line_sec, QComboBox) if c.accessibleName() == "Style of line style 1")
    style_box.setCurrentIndex(style_box.findData("longdash"))
    assert graph.settings["all_series"]["lines"] == ["longdash"]
    assert [s.style["dash"] for s in ed.scene.series] == ["longdash"] * 3
    next(b for b in line_sec.findChildren(QToolButton) if b.text() == "+ Add line style").click()
    assert graph.settings["all_series"]["lines"] == ["longdash", "longdash"]
    second = next(c for c in _live(line_sec, QComboBox) if c.accessibleName() == "Style of line style 2")
    second.setCurrentIndex(second.findData("dot"))
    assert [s.style["dash"] for s in ed.scene.series] == ["longdash", "dot", "longdash"]


def test_all_series_color_presets_go_to_series_in_order(window):
    from xyplane.ui.color_picker import preset_colors

    graph = graph_with_series(window, "B", "C")
    ed = open_graph(window, graph)
    ed.select(("all_series",))
    props = ed.properties
    props.show_section("Color")
    sec = props.section("Color")
    assert [name for name, _ in sec.presets] == ["Default", "Rainbow", "Pastel", "Deep", "Grays"]
    assert dict(sec.presets)["Default"].isChecked()
    ed.set_value(("all_series", "style", "color"), "#123456", "Change all series color")
    dict(sec.presets)["Rainbow"].click()
    rainbow = preset_colors("Rainbow")
    assert len(rainbow) == 12 and graph.settings["all_series"]["colors"] == rainbow
    assert "color" not in graph.settings["all_series"]["style"]
    assert [s.style["color"] for s in ed.scene.series] == rainbow[:2]
    assert dict(sec.presets)["Rainbow"].isChecked() and not dict(sec.presets)["Default"].isChecked()
    # The other presets are the colors the mockup defines.
    assert all(len(preset_colors(n)) == 12 for n in ("Default", "Rainbow", "Pastel", "Deep", "Grays"))
    assert preset_colors("Grays")[0] == "#000000" and preset_colors("Default") == list(st.PALETTE)
    dict(sec.presets)["Default"].click()
    assert "colors" not in graph.settings["all_series"]
    assert [s.style["color"] for s in ed.scene.series] == [st.PALETTE[0], st.PALETTE[1]]


def test_series_color_section_has_palette_and_free_picker(window):
    graph = graph_with_series(window, "B", "C")
    ed = open_graph(window, graph)
    ed.select(("series", 1))
    props = ed.properties
    props.show_section("Color")
    sec = props.section("Color")
    palette = sec.palette
    assert palette.color() == st.PALETTE[1]
    assert set(palette.rows) == {"Default", "Grays", "Shades of this color"}
    ed.set_value(("series", 1, "style", "marker_color"), "#999999", "Change symbol color")
    palette.rows["Default"].pick(3)
    # A symbol color of its own stays when the line beside it changes; a symbol in the series color follows.
    assert graph.settings["series"][1]["style"] == {"color": palette.rows["Default"].colors()[3], "marker_color": "#999999"}
    ed.set_value(("series", 1, "style", "marker_color"), palette.rows["Default"].colors()[3], "Change symbol color")
    palette.rows["Default"].pick(2)
    assert graph.settings["series"][1]["style"] == {"color": palette.rows["Default"].colors()[2]}
    assert ed.scene.series[1].style["marker_color"] == palette.rows["Default"].colors()[2]
    palette.hex.setText("#112233")
    palette.hex.textEdited.emit("#112233")
    assert graph.settings["series"][1]["style"]["color"] == "#112233"
    palette.picker.square.changed.emit(1.0, 1.0)
    assert graph.settings["series"][1]["style"]["color"] == QColor_name_of(palette.picker)
    assert ed.scene.series[0].style["color"] == st.PALETTE[0]


def QColor_name_of(picker):
    from PySide6.QtGui import QColor
    return QColor.fromHsvF(picker._hue / 360.0, 1.0, 1.0).name().upper()


def test_columns_section_and_all_series_columns_width(window):
    graph = graph_with_series(window, "B", "C", kind="column")
    ed = open_graph(window, graph)
    ed.select(("series", 0))
    props = ed.properties
    assert props.section_names() == ["Data", "Plot type", "Error bars", "Fill", "Columns", "Border", "Color", "Points"]
    props.show_section("Columns")
    sec = props.section("Columns")
    assert sec.field("Width").value() == 80.0
    sec.field("Width").setValue(50.0)
    assert graph.settings["series"][0]["style"]["bar_width"] == 50.0
    ed.select(("all_series",))
    assert props.section_names() == ["Series", "Plot type", "Color", "Columns", "Border", "Error bars"]
    props.show_section("Columns")
    all_sec = props.section("Columns")
    all_sec.field("Width").setValue(100.0)
    assert ed.scene.series[0].style["bar_width"] == 50.0 and ed.scene.series[1].style["bar_width"] == 100.0


def test_old_symbol_and_line_values_show_as_the_nearest_new_item(window):
    graph = graph_with_series(window, "B")
    graph.settings["series"][0]["style"] = {"marker_fill": "hollow", "fill_pattern": "cross", "dash": "shortdash"}
    ed = open_graph(window, graph)
    ed.select(("series", 0))
    props = ed.properties
    sec = props.section("Symbol")
    assert sec.field("Fill").currentData() == "white"
    line = props.section("Line")
    assert line.field("Style").currentData() == "dash"
    ed.set_value(("series", 0, "kind"), "column", "Change plot type")
    assert props.section("Fill").field("Pattern").currentData() == "grid"
    # The file still holds what it held until the user changes the value.
    assert graph.settings["series"][0]["style"]["marker_fill"] == "hollow"


def test_series_list_hides_and_shows_a_series_in_one_undo_step(window, tmp_path):
    graph = graph_with_series(window, "B", "C")
    ed = open_graph(window, graph)
    window.undo_stack.clear()
    lst = ed.properties.series_list
    rows = [lst.topLevelItem(i) for i in range(lst.topLevelItemCount())]
    assert [(r.text(0), r.text(1)) for r in rows] == [("B", ""), ("C", "")]
    assert all(r.checkState(0) == Qt.Checked for r in rows)
    assert ed.properties.series_field.isVisible() and not lst.rootIsDecorated()
    rows[0].setCheckState(0, Qt.Unchecked)
    # The list must not delete the item that is still being changed.
    assert shiboken6.isValid(rows[0])
    assert graph.settings["series"][0]["hidden"] is True
    assert [ss.name for ss in ed.scene.series] == ["C"] and window.undo_stack.count() == 1
    QApplication.processEvents()
    row = lst.topLevelItem(0)
    assert row.text(0) == "B" and row.checkState(0) == Qt.Unchecked
    assert [label for label, _ in ed.targets()][-2:] == ["Series 1: B", "Series 2: C"]
    path = tmp_path / "hidden.xyp"
    assert window.save_project(path)
    loaded = xypfile.load(path)
    again = next(n for n in iter_nodes(loaded.root) if n.id == graph.id)
    assert again.settings["series"][0]["hidden"] is True
    window.undo_stack.undo()
    assert "hidden" not in graph.settings["series"][0]
    assert [ss.name for ss in ed.scene.series] == ["B", "C"]
    assert lst.topLevelItem(0).checkState(0) == Qt.Checked


def test_series_settings_survive_save_and_open(window, tmp_path):
    graph = graph_with_series(window, "B", "C")
    graph.settings["series"][0]["y_err"] = "D"
    graph.settings["series"][0]["style"] = {
        "err_style": "band", "err_cap": 10.0, "err_dir": "plus", "err_color": "black", "err_width": 1.25,
        "err_show": True, "bar_width": 55.0, "marker_fill": "light", "marker_pattern": "dots",
        "fill_pattern": "diag_cross", "dash": "longdash"}
    graph.settings["all_series"] = {
        "kind": "line+symbol", "colors": ["#112233", "#445566"], "lines": ["dash", "dot"],
        "symbols": [{"marker": "circle", "fill": "none", "pattern": "grid"}, {"marker": "diamond"}]}
    graph.settings["series"][1]["point_styles"] = {"2": {"color": "#FF0000"}}
    before = _pixels(window, graph)
    path = tmp_path / "series.xyp"
    assert window.save_project(path)
    loaded = xypfile.load(path)
    again = next(n for n in iter_nodes(loaded.root) if n.id == graph.id)
    assert again.settings == graph.settings
    assert _pixels_of(loaded, again) == before
    scene_style = plot.build_scene(again, loaded).series[0].style
    assert (scene_style["err_style"], scene_style["err_cap"], scene_style["err_dir"], scene_style["err_color"],
            scene_style["marker_fill"], scene_style["marker_pattern"], scene_style["dash"]) == (
        "band", 10.0, "plus", "black", "light", "dots", "longdash")
    second = plot.build_scene(again, loaded).series[1].style
    assert (second["color"], second["marker"], second["dash"]) == ("#445566", "diamond", "dot")


def _pixels_of(project, graph):
    image = plot.render_image(graph, project, dpi=96)
    return bytes(image.constBits())


def _fit_bar(window, width):
    ed = open_graph(window, graph_with_series(window, "B"))
    bar = ed.page_bar
    ed.resize(width, 500)
    bar.setFixedWidth(width)
    QApplication.processEvents()
    return ed, bar


# The system font of macOS is a little wider than the Windows one.
NARROWEST_BAR = 424 if sys.platform == "darwin" else 420


@pytest.mark.parametrize("width", [NARROWEST_BAR, 500, 600, 700, 800, 1000, 1600])
def test_page_bar_never_overflows_and_keeps_copy_and_export(window, width):
    _, bar = _fit_bar(window, width)
    assert bar.minimumSizeHint().width() <= NARROWEST_BAR
    for w in (bar.copy, bar.export):
        assert w.isVisible()
        assert 0 <= w.mapTo(bar, QPoint(0, 0)).x() and w.mapTo(bar, QPoint(w.width(), 0)).x() <= width
        assert w.width() >= w.sizeHint().width() - 1
    shown = [w for w in (bar.format_label, bar.formats, bar.format, bar.format_menu, bar.dpi) if w.isVisible()]
    for w in shown:
        assert w.mapTo(bar, QPoint(w.width(), 0)).x() <= width, w
    rects = [QRect(w.mapTo(bar, QPoint(0, 0)), w.size()) for w in shown + [bar.copy, bar.export]]
    for i, a in enumerate(rects):
        assert all(not a.intersects(b) for b in rects[i + 1:]), (width, a)


def test_page_bar_folds_in_order_and_unfolds(window):
    _, bar = _fit_bar(window, 1600)
    assert bar.stage == bar.FULL and bar.format.isVisible() and not bar.format_menu.isVisible()
    assert bar.format_label.isVisible()
    bar.setFixedWidth(bar._needed(bar.FULL) - 1)
    QApplication.processEvents()
    assert bar.stage == bar.DROPDOWN and bar.format_menu.isVisible() and not bar.format.isVisible()
    assert bar.format_label.isVisible() and bar.dpi.isVisible()
    bar.setFixedWidth(bar._needed(bar.DROPDOWN) - 1)
    QApplication.processEvents()
    assert bar.stage == bar.COMPACT and not bar.format_label.isVisible() and bar.formats.paste.isVisible()
    bar.setFixedWidth(bar._needed(bar.COMPACT) - 1)
    QApplication.processEvents()
    assert bar.stage == bar.MENU and bar.formats.menu_button.isVisible() and bar.dpi.isVisible()
    bar.setFixedWidth(1600)
    QApplication.processEvents()
    assert bar.stage == bar.FULL and bar.format.isVisible() and bar.format_label.isVisible() and bar.dpi.isVisible()
    assert not bar.formats.menu_button.isVisible() and not bar.format_menu.isVisible()


def test_page_bar_format_menu_keeps_the_format_and_dpi(window):
    ed, bar = _fit_bar(window, 420)
    bar.dpi.setValue(600)
    bar.format_menu.setCurrentIndex(3)
    assert ed.export_format == "pdf" and bar.format.currentText() == "PDF" and not bar.dpi.isVisible()
    bar.setFixedWidth(1600)
    QApplication.processEvents()
    assert bar.dpi.value() == 600 and bar.format.currentText() == "PDF"


def test_selection_groups_axes_and_series_under_their_layer(window):
    graph = graph_with_series(window, "B", "C")
    for n, s in enumerate(graph.settings["series"]):
        s["layer"] = n
    graph.settings["layers"] = [{}, {}]
    graph.settings["layout"] = {"kind": "panels"}
    ed = open_graph(window, graph)
    props = ed.properties
    box = props.selection
    texts = [box.itemText(i) for i in range(box.count())]
    assert texts[:2] == ["Plot frame", "Legend"] and "All series" in texts
    one, two = texts.index("Layer 1"), texts.index("Layer 2")
    assert one < texts.index("X axis") < texts.index("Series 1: B") < two < texts.index("X axis 2") < texts.index(
        "Series 2: C")
    # A heading cannot be picked; a row under it selects its own target.
    assert not box.model().item(two).isEnabled()
    indent = Qt.UserRole + 1
    assert box.model().item(texts.index("X axis 2")).data(indent) == 1
    assert box.model().item(texts.index("Legend")).data(indent) is None
    box.setCurrentIndex(texts.index("Series 2: C"))
    assert ed.target == ("series", 1)
    ed.select(("axis", "x2"))
    assert box.currentText() == "X axis 2"


def test_selection_of_a_one_layer_graph_has_no_layer_headings(window):
    ed = open_graph(window, graph_with_series(window, "B", "C"))
    box = ed.properties.selection
    assert not [box.itemText(i) for i in range(box.count()) if box.itemText(i).startswith("Layer")]

def stat_graph(window, kind="box-plot"):
    sheet = window.sheet
    return create_graph(window, window.book, sheet, [sheet.columns[1], sheet.columns[2]], kind)


def test_statistical_graph_has_a_colors_section(window):
    from xyplane.ui.color_picker import preset_colors

    graph = stat_graph(window)
    ed = open_graph(window, graph)
    ed.select(("frame",))
    props = ed.properties
    assert "Color scale" not in props.section_names()
    props.show_section("Colors")
    sec = props.section("Colors")
    assert [sec.field(n).color() for n in ("B", "C")] == list(st.PALETTE[:2])
    sec.field("C")._pick("#12ab34")
    assert list(graph.settings["stat_plot"]["colors"].values()) == ["#12ab34"]
    assert [b["color"] for b in ed.scene.statistical.geometry[0]] == [st.PALETTE[0], "#12ab34"]
    dict(sec.presets)["Rainbow"].click()
    assert [b["color"] for b in ed.scene.statistical.geometry[0]] == preset_colors("Rainbow")[:2]
    assert dict(sec.presets)["Rainbow"].isChecked()
    dict(sec.presets)["Default"].click()
    assert "colors" not in graph.settings["stat_plot"] and dict(sec.presets)["Default"].isChecked()
    window.undo_stack.undo()
    assert sec.field("B").color() == preset_colors("Rainbow")[0]


def test_color_scale_section_shows_only_when_heights_have_colors(window):
    graph = graph_with_series(window, "B", kind="scatter")
    ed = open_graph(window, graph)
    ed.select(("frame",))
    props = ed.properties
    assert not {"Colors", "Color scale"} & set(props.section_names())
    ed.set_value(("series", 0, "style", "color_by"), window.sheet.columns[4].id, "Change color by")
    props.show_section("Color scale")
    sec = props.section("Color scale")
    first = ed.scene.series[0].marks["color"][0]
    dict(sec.scales)["blue_yellow"].click()
    assert graph.settings["color_scale"]["map"] == "blue_yellow" and dict(sec.scales)["blue_yellow"].isChecked()
    low, high = ed.scene.series[0].marks["color"][0], ed.scene.series[0].marks["color"][-1]
    assert low != first
    sec.field("Direction").setChecked(True)
    assert (ed.scene.series[0].marks["color"][0], ed.scene.series[0].marks["color"][-1]) == (high, low)


def test_error_bar_and_symbol_color_take_a_custom_color(window):
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    graph.settings["series"][0]["y_err"] = "D"
    ed.select(("series", 0))
    props = ed.properties
    style = graph.settings["series"][0]["style"]
    for section, key, word in (("Error bars", "err_color", "black"), ("Symbol", "marker_color", "series")):
        props.show_section(section)
        sec = props.section(section)
        combo, button = sec.field("Color"), sec.field("Custom color")
        button._pick("#12ab34")
        assert graph.settings["series"][0]["style"][key] == "#12ab34"
        assert combo.currentText() == "Custom" and button.color() == "#12ab34"
        combo.setCurrentIndex(combo.findData(word))
        assert combo.findText("Custom") < 0 and combo.currentData() == word
    style = graph.settings["series"][0]["style"]
    assert style["err_color"] == "black" and "marker_color" not in style
    assert button.color() == st.PALETTE[0]


def test_axis_title_and_legend_colors(window):
    graph = graph_with_series(window, "B")
    ed = open_graph(window, graph)
    ed.select(("axis", "x"))
    ed.properties.show_section("Title")
    ed.properties.section("Title").field("Color")._pick("#12ab34")
    assert ed.scene.axes["x"].texts[-1].color == "#12ab34" and ed.scene.axes["x"].texts[0].color == "#000000"
    ed.select(("legend",))
    sec = ed.properties.section("Legend")
    sec.field("Text color")._pick("#12ab34")
    sec.field("Frame color")._pick("#ab1234")
    sec.field("Fill color")._pick("#eeeeff")
    assert ed.scene.legend.fill_color == ""
    sec.field("Background").setChecked(True)
    assert (ed.scene.legend.text_color, ed.scene.legend.line_color, ed.scene.legend.fill_color) == (
        "#12ab34", "#ab1234", "#eeeeff")
