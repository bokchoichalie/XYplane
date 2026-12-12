import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QDropEvent, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from xyplane import xypfile
from xyplane.model import Board, Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import settings as st
from xyplane.ui import board as board_mod
from xyplane.ui import figure, theme
from xyplane.ui import properties as props_mod
from xyplane.ui.board import BoardEditor
from xyplane.ui.graph import GraphEditor, install as install_graph
from xyplane.ui.commands import CommandButton
from xyplane.ui.mainwindow import NODE_MIME, MainWindow, dragged_node_ids


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(qapp):
    x = np.linspace(0, 10, 11)
    sheet = Sheet("Sheet1", [Column("A", x, role="X"), Column("B", x ** 2), Column("C", x * 3)])
    graphs = [Graph(f"G{i}", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "A", "y": y,
                                         "kind": "line+symbol", "style": {}}]})
              for i, y in enumerate("BCBC", 1)]
    graphs[1].settings["frame"] = {"width_mm": 120.0}
    graphs[2].settings["legend"] = {"place": "outside_right"}
    folder = Folder("Run", graphs[2:])
    board = Board("Board 1")
    w = MainWindow(Project(Folder("Project", [Book("Book1", [sheet]), graphs[0], graphs[1], folder, board])))
    w.register_editor("book", lambda item, win: QLabel(item.name))
    install_graph(w)
    board_mod.install(w)
    props_mod.clipboard.clear()
    w.show()
    w.graphs, w.board = graphs, board
    yield w
    w.setWindowModified(False)
    w.close()


def open_board(window):
    editor = window.open_item(window.board)
    assert isinstance(editor, BoardEditor)
    editor.canvas.resize(900, 600)
    return editor


def fill(editor, window, n=4):
    editor.add_graphs(window.graphs[:n])


# Tab split

def shown(window, button):
    window._toolbar.layout().activate()
    return button.isVisible()


def test_split_open_and_close(window):
    tabs = [window.new_item("book") for _ in range(3)]
    widgets = [window.open_item(n) for n in tabs]
    assert not window.is_split and window._tabs is window.tab_areas[0]

    assert window.split_tab(widgets[2], "right")
    assert window.is_split and window.split_orientation == Qt.Horizontal
    first, second = window.tab_areas
    assert [first.widget(i) for i in range(first.count())] == widgets[:2]
    assert second.widget(0) is widgets[2] and second.tabText(0) == tabs[2].name
    assert window.current_editor() is widgets[2]

    assert window.close_split()
    assert not window.is_split and window.tab_areas[0].count() == 3
    assert window.current_editor() is widgets[2]


def test_split_down_and_move_to_other_side(window):
    nodes = [window.new_item("book") for _ in range(3)]
    widgets = [window.open_item(n) for n in nodes]
    window.split_tab(widgets[0], "down")
    assert window.split_orientation == Qt.Vertical
    first, second = window.tab_areas
    assert second.indexOf(widgets[0]) >= 0
    assert window.move_tab_to_other_side(widgets[1])
    assert second.count() == 2 and first.count() == 1
    assert window.move_tab_to_other_side(widgets[0])
    assert first.count() == 2 and second.count() == 1


def test_split_collapses_when_an_area_empties(window):
    nodes = [window.new_item("book") for _ in range(2)]
    widgets = [window.open_item(n) for n in nodes]
    window.split_tab(widgets[1], "right")
    assert window.is_split
    window.close_item(nodes[1])
    assert not window.is_split
    assert window.tab_areas[0].count() == 1
    window.close_item(nodes[0])
    assert window._center.currentIndex() == 0


def test_lone_tab_does_not_split_and_menu_states(window):
    node = window.new_item("book")
    widget = window.open_item(node)
    assert not window.split_tab(widget, "right")
    menu = window.tab_menu(window._tabs, 0)
    states = {a.text(): a.isEnabled() for a in menu.actions() if a.text()}
    assert states == {"Split right": False, "Split down": False, "Move to other side": False,
                      "Move to new window": True}
    window.new_item("book")
    states = {a.text(): a.isEnabled() for a in window.tab_menu(window._tabs, 0).actions() if a.text()}
    assert states["Split right"] and states["Split down"] and not states["Move to other side"]


def test_opening_a_tab_of_the_other_area_activates_it(window):
    nodes = [window.new_item("book") for _ in range(2)]
    widgets = [window.open_item(n) for n in nodes]
    window.split_tab(widgets[1], "right")
    window.open_item(nodes[0])
    assert window._tabs is window.tab_areas[0]
    window.open_item(nodes[1])
    assert window._tabs is window.tab_areas[1]


def test_new_project_closes_split(window):
    widgets = [window.open_item(window.new_item("book")) for _ in range(2)]
    window.split_tab(widgets[1], "right")
    window.setWindowModified(False)
    window.new_project()
    assert not window.is_split and window.open_items() == []


# Layout

def test_arrange_aligns_boxes_and_uses_offsets(window):
    editor = open_board(window)
    fill(editor, window)
    entries = editor.entries()
    lay = figure.arrange(entries, 2, 2, 5.0, 5.0)
    margins = [figure.card_margins(s) for _, s in entries]
    max_l = max(m[0] for m in margins)
    max_t = max(m[1] for m in margins)
    max_r = max(m[2] for m in margins)
    box_w = max(s.frame.width() for _, s in entries) / st.PT_PER_MM
    assert lay.cell_w == pytest.approx(max_l + box_w + max_r)
    assert lay.width == pytest.approx(2 * lay.cell_w + 3 * 5.0)
    p = lay.placements
    assert (p[0].col, p[0].row, p[1].col, p[1].row, p[2].col, p[2].row) == (0, 0, 1, 0, 0, 1)
    assert p[0].box.left() == pytest.approx(5.0 + max_l) == pytest.approx(p[2].box.left())
    assert p[1].box.left() == pytest.approx(5.0 + lay.cell_w + 5.0 + max_l) == pytest.approx(p[3].box.left())
    assert p[0].box.top() == pytest.approx(5.0 + max_t) == pytest.approx(p[1].box.top())
    assert p[2].box.top() == pytest.approx(5.0 + lay.cell_h + 5.0 + max_t)
    wide = figure.arrange(entries, 2, 2, 12.0, 8.0)
    assert wide.placements[1].box.left() - wide.placements[0].box.left() == pytest.approx(lay.cell_w + 12.0)
    assert wide.placements[2].box.top() - wide.placements[0].box.top() == pytest.approx(lay.cell_h + 8.0)
    assert wide.placements[0].box.left() == pytest.approx(12.0 + max_l)


def test_fit_columns_follow_the_view_shape(window):
    editor = open_board(window)
    fill(editor, window)
    entries = editor.entries()
    assert figure.fit_columns(entries, 5, 5, 4000, 300) == 4
    assert figure.fit_columns(entries, 5, 5, 300, 4000) == 1
    assert figure.fit_columns(entries[:1], 5, 5, 900, 600) == 1


def test_grid_scrolls_along_the_longer_side(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="grid", cols=2, rows=6)
    tall = editor.geometry(800, 500)
    assert tall.layout.rows == 6 and tall.scroll_y and not tall.scroll_x
    assert tall.content.width() == pytest.approx(800)
    editor.set_layout(cols=6, rows=2)
    wide = editor.geometry(800, 500)
    assert wide.layout.by_column and wide.scroll_x and not wide.scroll_y
    second = wide.layout.placements[1]
    assert (second.col, second.row) == (0, 1)
    editor.set_layout(cols=2, rows=2)
    exact = editor.geometry(800, 500)
    assert not exact.scroll_x and not exact.scroll_y


def test_fit_and_grid_with_same_shape_put_graphs_at_the_same_place(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="grid", cols=2, rows=2)
    grid = editor.geometry(900, 600)
    fit_cols = figure.fit_columns(editor.entries(), 5, 5, 900, 600 - board_mod.TAB_H)
    editor.set_layout(mode="fit")
    fit = editor.geometry(900, 600)
    if fit_cols == 2:
        assert fit.origin == grid.origin and fit.scale == pytest.approx(grid.scale)


def test_offsets_are_editable_and_stored(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(h_offset_mm=9.0, v_offset_mm=3.0)
    assert window.board.settings["layout"]["h_offset_mm"] == 9.0
    narrow = editor.figure_layout()
    assert narrow.off_h == 9.0 and narrow.off_v == 3.0
    editor.set_layout(h_offset_mm=-4)
    assert editor.layout_settings()["h_offset_mm"] == 0.0
    with pytest.raises(ValueError):
        editor.set_layout(color="red")


# Board content

def test_add_remove_and_undo(window):
    editor = open_board(window)
    g = window.graphs
    assert editor.add_graph(g[0]) and editor.add_graph(g[1]) and editor.add_graph(g[2], index=0)
    assert [x.name for x in editor.graphs()] == ["G3", "G1", "G2"]
    assert editor.add_graph(g[2])
    assert [x.name for x in editor.graphs()] == ["G1", "G2", "G3"]
    assert editor.remove_graph(g[1])
    assert [x.name for x in editor.graphs()] == ["G1", "G3"]
    assert g[1] in [n for n in window.project.root.children]
    window.undo_stack.undo()
    assert [x.name for x in editor.graphs()] == ["G1", "G2", "G3"]


def test_deleted_graph_is_skipped(window):
    editor = open_board(window)
    fill(editor, window, 2)
    window.project.root.children.remove(window.graphs[0])
    assert [x.name for x in editor.graphs()] == ["G2"]


def test_trash_removes_only_from_the_board(window):
    editor = open_board(window)
    fill(editor, window, 2)
    canvas = editor.canvas
    pl = canvas.geometry_now().layout.placements[0]
    inside = canvas.geometry_now().rect_to_view(pl.card).center()
    QTest.mouseMove(canvas, inside.toPoint())
    assert canvas._hover == window.graphs[0].id
    tab = canvas.tab_rect(pl, "G1")
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.NoModifier, canvas.trash_rect(tab).center().toPoint())
    assert [x.name for x in editor.graphs()] == ["G2"]
    assert window.graphs[0] in window.project.root.children


def test_click_selects_and_ctrl_click_adds(window):
    editor = open_board(window)
    fill(editor, window, 3)
    canvas = editor.canvas
    layout = canvas.geometry_now().layout
    centers = [canvas.geometry_now().rect_to_view(p.card).center().toPoint() for p in layout.placements]
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.NoModifier, centers[0])
    assert editor.selected == [window.graphs[0].id]
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.ControlModifier, centers[1])
    assert editor.selected == [window.graphs[0].id, window.graphs[1].id]
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.ControlModifier, centers[0])
    assert editor.selected == [window.graphs[1].id]
    QTest.mouseClick(canvas, Qt.LeftButton, Qt.NoModifier, QPointF(2, canvas.height() - 2).toPoint())
    assert editor.selected == []


def test_handle_drop_swaps_or_moves_last(window):
    editor = open_board(window)
    fill(editor, window, 3)
    editor.set_layout(mode="grid", cols=2, rows=2)
    canvas = editor.canvas
    geo = canvas.geometry_now()
    cell = lambda j: geo.rect_to_view(geo.layout.expanded(geo.layout.cells[j][3])).center()
    assert canvas.drop_handle(window.graphs[0].id, cell(2))
    assert [x.name for x in editor.graphs()] == ["G3", "G2", "G1"]
    assert canvas.drop_handle(window.graphs[2].id, cell(3))
    assert [x.name for x in editor.graphs()] == ["G2", "G1", "G3"]


def test_tree_drag_and_drop(window):
    item = window._tree_items[window.graphs[0].id]
    mime = window._tree.mimeData([item])
    assert mime.hasFormat(NODE_MIME)
    editor = open_board(window)
    folder = next(n for n in window.project.root.children if isinstance(n, Folder))
    for ids, expected in (([window.graphs[0].id], ["G1"]), ([folder.id], ["G3", "G4", "G1"])):
        data = QMimeData()
        data.setData(NODE_MIME, "\n".join(ids).encode())
        event = QDropEvent(QPointF(450, 300), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
        editor.canvas.dropEvent(event)
    assert [x.name for x in editor.graphs()] == expected
    other = QMimeData()
    other.setText("x")
    event = QDropEvent(QPointF(1, 1), Qt.CopyAction, other, Qt.LeftButton, Qt.NoModifier)
    editor.canvas.dropEvent(event)
    assert len(editor.graphs()) == 3


# Paste graph format

def test_paste_format_on_many_graphs_is_one_undo_step(window):
    source = window.open_item(window.graphs[0])
    assert isinstance(source, GraphEditor)
    source.edit("Style", lambda s: (s.setdefault("text", {}).update({"tick_pt": 30.0}),
                                    s["series"][0].__setitem__("style", {"color": "#123456"})))
    props_mod.copy_graph_format(source, "style")

    editor = open_board(window)
    fill(editor, window)
    editor.select([window.graphs[1].id, window.graphs[2].id, window.graphs[3].id])
    assert editor.can_paste_format()
    depth = window.undo_stack.count()
    assert editor.paste_format() == 3
    assert window.undo_stack.count() == depth + 1
    for g in window.graphs[1:]:
        assert g.settings["text"]["tick_pt"] == 30.0
        assert g.settings["series"][0]["style"]["color"] == "#123456"
    window.undo_stack.undo()
    assert all(g.settings.get("text", {}).get("tick_pt") != 30.0 for g in window.graphs[1:])


def test_paste_needs_a_copied_format_and_a_selection(window):
    editor = open_board(window)
    fill(editor, window, 2)
    editor.select([window.graphs[0].id])
    assert not editor.can_paste_format() and editor.paste_format() == 0
    props_mod.clipboard.graph_format = st.extract_format(window.graphs[1].settings, "style")
    editor.select([])
    assert not editor.can_paste_format()


# Project file

def test_board_settings_round_trip_in_xyp(window, tmp_path):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="grid", cols=3, rows=2, h_offset_mm=7.5, v_offset_mm=2.0)
    editor.set_export(format="pdf", dpi=600, width_mm=180.0)
    path = tmp_path / "p.xyp"
    xypfile.save(window.project, path)
    loaded = xypfile.load(path)
    board = next(n for n in loaded.root.children if isinstance(n, Board))
    assert board.settings == window.board.settings

    other = MainWindow(loaded)
    install_graph(other)
    board_mod.install(other)
    other.show()
    try:
        ed = other.open_item(board)
        assert [g.name for g in ed.graphs()] == ["G1", "G2", "G3", "G4"]
        assert ed.layout_settings() == {"mode": "grid", "cols": 3, "rows": 2, "h_offset_mm": 7.5, "v_offset_mm": 2.0}
        assert ed.export_settings() == {"format": "pdf", "dpi": 600, "width_mm": 180.0, "panel_letters": False}
    finally:
        other.setWindowModified(False)
        other.close()


def test_bad_settings_fall_back_to_defaults():
    s = {"layout": {"mode": "tiles", "cols": "x", "rows": 99, "h_offset_mm": -3}, "graphs": ["a", "a", 5],
         "export": {"format": "bmp", "dpi": 0}}
    assert board_mod.layout_settings(s) == {"mode": "fit", "cols": 2, "rows": 8, "h_offset_mm": 0.0, "v_offset_mm": 5.0}
    assert board_mod.export_settings(s) == {"format": "png", "dpi": 1, "width_mm": 90.0, "panel_letters": False}
    assert board_mod.graph_ids(s) == ["a"]


# Figure

def test_figure_files(window, tmp_path):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="grid", cols=2, rows=2)
    width_mm, height_mm = editor.figure_size(width_mm=90.0)
    assert width_mm == 90.0

    png, _, _ = editor.export_figure(tmp_path / "f.png", dpi=100, width_mm=90.0)
    image = QImage(str(png))
    assert image.width() == round(90 / 25.4 * 100)
    assert image.height() == pytest.approx(height_mm / 25.4 * 100, abs=1)
    assert image.pixelColor(0, 0).name() == "#ffffff"

    svg, _, _ = editor.export_figure(tmp_path / "f.svg", width_mm=90.0)
    assert "<svg" in svg.read_text(encoding="utf-8")[:500]
    pdf, _, _ = editor.export_figure(tmp_path / "f.pdf", width_mm=90.0)
    assert pdf.read_bytes().startswith(b"%PDF")

    actual = editor.figure_layout()
    natural_w, _ = figure.figure_size(actual)
    editor.set_export(width_mm=0.0)
    big, _, _ = editor.export_figure(tmp_path / "actual.png", dpi=20)
    assert QImage(str(big)).width() == round(natural_w / 25.4 * 20)


def test_figure_of_selected_cards_only(window, tmp_path):
    editor = open_board(window)
    fill(editor, window)
    editor.set_export(width_mm=0.0)
    editor.select([window.graphs[0].id])
    _, w_all, _ = editor.export_figure(tmp_path / "all.png", dpi=20)
    _, w_one, _ = editor.export_figure(tmp_path / "one.png", dpi=20, selected_only=True)
    assert w_one < w_all


def test_figure_errors(window, tmp_path):
    editor = open_board(window)
    with pytest.raises(ValueError):
        editor.export_figure(tmp_path / "e.png")
    fill(editor, window, 1)
    with pytest.raises(ValueError):
        editor.export_figure(tmp_path / "e.bmp", fmt="bmp")


def test_board_view_paints_and_panel_follows_settings(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="grid", cols=2, rows=2)
    editor.select([window.graphs[0].id])
    image = editor.canvas.grab().toImage()
    assert image.width() == 900 and image.height() == 600
    panel = editor.panel
    assert panel.mode.currentText() == "Grid" and not panel.grid_row.isHidden() and not panel.offset_row.isHidden()
    assert panel.h_offset.value() == 5.0
    panel.h_offset.setValue(11.0)
    assert window.board.settings["layout"]["h_offset_mm"] == 11.0
    assert isinstance(window._properties.widget, board_mod.OverviewPanel)
    assert window._properties.widget.layout_panel.isAncestorOf(panel)
    panel.mode.setCurrentText("Fit")
    assert window.board.settings["layout"]["mode"] == "fit" and panel.grid_row.isHidden()
    panel.mode.setCurrentText("Free")
    assert panel.offset_row.isHidden() and panel.grid_row.isHidden()


def test_folding_properties_in_a_board_keeps_the_layout_panels(window):
    editor = open_board(window)
    fill(editor, window, 2)
    editor.select([window.graphs[0].id])
    QApplication.processEvents()
    props = window._properties
    overview = props.widget
    assert not props.folds_alone
    props.header.fold.click()
    QApplication.processEvents()
    assert props.collapsed and overview._stack.isHidden() and overview.format_row.isHidden()
    assert overview.layout_panel.isVisible() and props.maximumHeight() > 1000
    # A graph tab folds the whole panel; back on the board the fold state carries over.
    window.open_item(window.graphs[0])
    QApplication.processEvents()
    assert props.folds_alone and props.widget.isHidden()
    window.open_item(window.board)
    QApplication.processEvents()
    assert overview._stack.isHidden() and overview.layout_panel.isVisible()
    props.set_collapsed(False)
    assert not overview._stack.isHidden() and not overview.format_row.isHidden()


def test_board_panel_shows_the_output_size_and_vector_formats(window):
    editor = open_board(window)
    fill(editor, window, 2)
    panel = editor.panel
    editor.set_export(format="png", dpi=300, width_mm=90.0)
    w, h = editor.figure_size()
    assert panel.size_label.text() == f"{w:.1f} × {h:.1f} mm · {round(w / 25.4 * 300)} × {round(h / 25.4 * 300)} px"
    assert not panel.dpi_row.isHidden() and panel.vector_label.isHidden()
    panel.format.setCurrentText("PDF")
    assert editor.export_settings()["format"] == "pdf"
    assert panel.dpi_row.isHidden() and not panel.vector_label.isHidden()
    assert panel.size_label.text() == f"{w:.1f} × {h:.1f} mm"
    panel.format.setCurrentText("SVG")
    assert editor.export_settings()["format"] == "svg"


def test_graph_edit_redraws_board(window):
    editor = open_board(window)
    fill(editor, window, 2)
    before = editor.scene_of(window.graphs[0])
    graph_editor = window.open_item(window.graphs[0])
    graph_editor.set_value(("frame", "width_mm"), 150.0, "Frame")
    window.open_item(window.board)
    assert editor.scene_of(window.graphs[0]) is not before


def test_board_toolbar_buttons_show_only_on_board_tabs(window):
    button = next(b for b in window.findChildren(CommandButton)
                  if b.defaultAction() is window.commands.action("board.fit"))
    assert not shown(window, button)
    editor = open_board(window)
    assert editor.editor_kind == "board" and shown(window, button)
    window.open_item(window.graphs[0])
    assert not shown(window, button)
    window.open_item(window.board)
    window.close_item(window.graphs[0])
    assert isinstance(window._properties.widget, board_mod.OverviewPanel)
    assert window._properties.widget.layout_panel.isAncestorOf(editor.panel)


# Free layout, zoom, notes, duplicate, undo merge, letters, formats

def test_free_layout_keeps_places_and_round_trips(window, tmp_path):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="grid", cols=2, rows=2)
    before = {pl.graph_id: (pl.card.x(), pl.card.y()) for pl in editor.figure_layout().placements}
    editor.set_layout(mode="free")
    assert editor.is_free() and editor.panel.mode.currentText() == "Free"
    shown = {pl.graph_id: (pl.card.x(), pl.card.y()) for pl in editor.geometry(900, 600).layout.placements}
    assert all(shown[k] == pytest.approx(before[k], abs=0.01) for k in before)

    g = window.graphs[0]
    editor.move_items([g.id], 30.0, 12.5)
    x, y = editor.free_positions()[g.id]
    assert (x, y) == pytest.approx((before[g.id][0] + 30.0, before[g.id][1] + 12.5), abs=0.01)
    window.undo_stack.undo()
    assert editor.free_positions()[g.id] == pytest.approx(before[g.id], abs=0.01)
    window.undo_stack.redo()

    editor.set_layout(mode="fit")
    editor.set_layout(mode="free")
    assert editor.free_positions()[g.id] == pytest.approx((x, y))

    path = tmp_path / "p.xyp"
    xypfile.save(window.project, path)
    loaded = xypfile.load(path)
    board = next(n for n in loaded.root.children if isinstance(n, Board))
    assert board.settings == window.board.settings
    assert board_mod.free_positions(board.settings)[g.id] == pytest.approx((x, y))


def test_free_card_drag_moves_selected_cards_in_one_step(window):
    editor = open_board(window)
    fill(editor, window, 3)
    editor.set_layout(mode="free")
    canvas = editor.canvas
    geo = canvas.geometry_now()
    ids = [window.graphs[0].id, window.graphs[1].id]
    editor.select(ids)
    pl = next(p for p in geo.layout.placements if p.graph_id == ids[0])
    start = geo.rect_to_view(pl.card).center()
    canvas._press = {"kind": "move", "id": ids[0], "ids": ids, "notes": [], "start": start, "pos": start,
                     "active": False, "additive": False}
    stack = window.undo_stack
    n = stack.count()
    before = {p.graph_id: p.card.topLeft() for p in geo.layout.placements}
    # Upward: the cascade ends at the bottom edge of the workspace, so a move down would leave it further.
    end = start + QPointF(60, -30)
    canvas._move_press(canvas._press, end)
    canvas._press["active"] = True
    k = editor.free_scale()
    moved = {p.graph_id: p.card.topLeft() for p in canvas.geometry_now().layout.placements}
    assert moved[ids[0]].x() == pytest.approx(before[ids[0]].x() + 64 / k)
    canvas.mouseReleaseEvent(type("E", (), {"position": lambda self: end})())
    assert stack.count() == n + 1
    after = editor.free_positions()
    assert after[ids[1]][1] == pytest.approx(before[ids[1]].y() - 32 / k, abs=0.01)
    third = window.graphs[2].id
    assert third not in after or after[third] == pytest.approx((before[third].x(), before[third].y()), abs=0.01)


def _drag_first_card(window, dx, dy=0.0, snap=True):
    """Drag the first of three Free cards by (dx, dy) px; dx may be a function of the card's left edge.
    Returns (card view rect before the drag, shift in px)."""
    editor = open_board(window)
    fill(editor, window, 3)
    editor.set_layout(mode="free")
    canvas = editor.canvas
    geo = canvas.geometry_now()
    a = window.graphs[0].id
    rect = geo.rect_to_view(next(p.card for p in geo.layout.placements if p.graph_id == a))
    if callable(dx):
        dx = dx(rect.left())
    start = rect.center()
    press = {"kind": "move", "id": a, "ids": [a], "notes": [], "start": start, "pos": start,
             "active": True, "additive": False}
    canvas._move_press(press, start + QPointF(dx, dy), snap=snap)
    k = editor.free_scale()
    return rect, editor.preview_move[2] * k, editor.preview_move[3] * k


def test_free_drag_snaps_to_workspace_edge(window):
    # 5 px short of the workspace's left edge: the card lands on it.
    rect, dx, _ = _drag_first_card(window, lambda left: -left + 5)
    assert rect.left() + dx == pytest.approx(0.0)


def test_free_drag_alt_turns_off_snap(window):
    rect, dx, _ = _drag_first_card(window, lambda left: -left + 5, snap=False)
    assert rect.left() + dx == pytest.approx(5.0)


def test_free_drag_far_left_stops_at_workspace_edge(window):
    for snap in (True, False):
        rect, dx, _ = _drag_first_card(window, -5000, snap=snap)
        assert rect.left() + dx == pytest.approx(0.0)


def test_snap_axis_to_other_card_edges(window):
    canvas = open_board(window).canvas
    work = QRectF(0, 0, 900, 600)
    moving = QRectF(100, 100, 100, 50)
    others = [QRectF(300, 300, 80, 80)]
    # Right edge 5 px short of the other card's left edge: opposite sides meet.
    assert moving.right() + canvas._snap_axis(95, moving, others, work, True) == pytest.approx(300.0)
    # Left edge 3 px past the other card's left edge: the same sides line up.
    assert moving.left() + canvas._snap_axis(203, moving, others, work, True) == pytest.approx(300.0)
    # The workspace's right edge snaps too.
    assert moving.right() + canvas._snap_axis(692, moving, others, work, True) == pytest.approx(900.0)


def test_snap_axis_beyond_8_px_does_not_snap_to_an_edge(window):
    canvas = open_board(window).canvas
    work = QRectF(0, 0, 900, 600)
    moving = QRectF(100, 100, 100, 50)
    others = [QRectF(300, 300, 80, 80)]
    # 20 px from the nearest edge: only the 8 px grid rounds the offset.
    assert canvas._snap_axis(80, moving, others, work, True) == pytest.approx(80.0)
    assert canvas._snap_axis(85,moving, others, work, True) == pytest.approx(88.0)


def test_keep_inside_workspace(window):
    keep = board_mod.BoardCanvas._keep_inside
    # A card that fits stops at both workspace edges.
    assert keep(-500, 100, 200, 0, 900) == pytest.approx(-100)
    assert keep(900, 100, 200, 0, 900) == pytest.approx(700)
    # A card already past an edge may move back in but not further out.
    assert keep(-30, -10, 200, 0, 900) == pytest.approx(0)
    assert keep(30, -10, 200, 0, 900) == pytest.approx(30)
    # A card larger than the workspace keeps its near edge inside, with a strip to grab on the far side.
    assert keep(-500, 20, 1220, 0, 900) == pytest.approx(-20)
    assert keep(2000, 20, 1220, 0, 900) == pytest.approx(900 - board_mod.GRAB_PX - 20)


def test_keep_inside_for_a_card_that_fits_but_sticks_out(window):
    keep = board_mod.BoardCanvas._keep_inside
    # Past the far edge: it may move back in but not further out, and the card may go in fully.
    assert keep(60, 800, 1000, 0, 900) == pytest.approx(0)
    assert keep(-60, 800, 1000, 0, 900) == pytest.approx(-60)
    assert keep(-5000, 800, 1000, 0, 900) == pytest.approx(-800)
    # Past the near edge: it may go in until its far edge meets the workspace edge, and no further.
    assert keep(800, -10, 190, 0, 900) == pytest.approx(710)
    assert keep(-30, -10, 190, 0, 900) == pytest.approx(0)
    # The same on the vertical axis, where the limits are the top and bottom.
    assert keep(40, 500, 700, 0, 600) == pytest.approx(0)
    assert keep(-700, 500, 700, 0, 600) == pytest.approx(-500)


def test_snap_axis_on_the_far_edge_and_the_vertical_axis(window):
    canvas = open_board(window).canvas
    work = QRectF(0, 0, 900, 600)
    moving = QRectF(100, 100, 100, 50)
    # Right edge 5 px short of the workspace edge, and bottom edge 6 px short.
    assert moving.right() + canvas._snap_axis(695, moving, [], work, True) == pytest.approx(900.0)
    assert moving.bottom() + canvas._snap_axis(444, moving, [], work, False) == pytest.approx(600.0)
    # Top edge 3 px past the workspace top, and a bottom edge that meets another card's top edge.
    assert moving.top() + canvas._snap_axis(-103, moving, [], work, False) == pytest.approx(0.0)
    others = [QRectF(0, 300, 80, 80)]
    assert moving.bottom() + canvas._snap_axis(147, moving, others, work, False) == pytest.approx(300.0)


def test_zoom_in_out_and_fit(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="free")
    assert editor.zoom == 1.0
    editor.zoom_in()
    assert editor.zoom == pytest.approx(board_mod.ZOOM_STEP)
    assert editor.canvas.geometry_now().scale == pytest.approx(board_mod.FREE_PX_PER_MM * board_mod.ZOOM_STEP)
    editor.zoom_out()
    editor.zoom_out()
    assert editor.zoom == pytest.approx(1 / board_mod.ZOOM_STEP)
    for _ in range(40):
        editor.zoom_in()
    assert editor.zoom == board_mod.ZOOM_RANGE[1]

    editor.zoom_fit()
    geo = editor.canvas.geometry_now()
    for pl in geo.layout.placements:
        r = geo.rect_to_view(pl.card)
        assert r.left() >= 0 and r.top() >= 0 and r.right() <= 900 and r.bottom() <= 600


def test_zoom_keeps_the_anchor_point(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="free")
    anchor = QPointF(300, 200)
    before = editor.canvas.geometry_now().to_board(anchor)
    editor.zoom_in(anchor)
    after = editor.canvas.geometry_now().to_board(anchor)
    assert (after.x(), after.y()) == pytest.approx((before.x(), before.y()))


def test_note_cards_round_trip_and_undo(window, tmp_path):
    editor = open_board(window)
    fill(editor, window, 2)
    note_id = editor.add_note("First run", at=(10.0, 20.0))
    assert editor.is_free() and editor.selected_notes == [note_id]
    assert board_mod.notes_of(window.board.settings)[0]["text"] == "First run"
    editor.set_note_text(note_id, "Second run")
    editor.move_items([], 5.0, 5.0, [note_id])
    note = editor.notes()[0]
    assert (note["x"], note["y"], note["text"]) == (15.0, 25.0, "Second run")

    path = tmp_path / "p.xyp"
    xypfile.save(window.project, path)
    loaded = xypfile.load(path)
    board = next(n for n in loaded.root.children if isinstance(n, Board))
    assert board_mod.notes_of(board.settings) == board_mod.notes_of(window.board.settings)

    editor.canvas.grab()
    editor.select([], notes=[note_id])
    editor.remove_selected()
    assert editor.notes() == []
    window.undo_stack.undo()
    assert len(editor.notes()) == 1


def test_notes_with_bad_fields_are_repaired():
    s = {"notes": [{"id": "a", "text": 5, "x": "q", "w": -3}, {"text": "no id"}, "junk"]}
    assert board_mod.notes_of(s) == [{"id": "a", "text": "5", "x": 0.0, "y": 0.0, "w": 5.0, "h": 28.0}]
    assert board_mod.free_positions({"free": {"a": [1, 2], "b": [1], "c": "zz", 3: [0, 0]}}) == {"a": (1.0, 2.0)}


def test_duplicate_board_is_one_undo_step(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="free")
    editor.add_note("keep", at=(1.0, 2.0))
    n = window.undo_stack.count()
    copy_ = editor.duplicate_board()
    assert window.undo_stack.count() == n + 1
    assert copy_.name == "Board 1 copy" and copy_.settings == window.board.settings
    assert copy_.settings is not window.board.settings
    assert copy_ in window.project.root.children
    copy_.settings["graphs"].append("x")
    assert "x" not in window.board.settings["graphs"]
    window.undo_stack.undo()
    assert copy_ not in window.project.root.children
    window.undo_stack.redo()
    assert copy_ in window.project.root.children
    assert editor.duplicate_board().name == "Board 1 copy 2"


def test_undo_merge_has_a_time_limit(window):
    editor = open_board(window)
    fill(editor, window)
    stack = window.undo_stack
    editor.set_layout(h_offset_mm=6.0)
    n = stack.count()
    editor.set_layout(h_offset_mm=7.0)
    assert stack.count() == n
    stack.command(stack.count() - 1)._stamp -= board_mod.MERGE_WINDOW_S + 1
    editor.set_layout(h_offset_mm=8.0)
    assert stack.count() == n + 1
    stack.undo()
    assert editor.layout_settings()["h_offset_mm"] == 7.0


def test_panel_letters(window, tmp_path):
    assert [figure.panel_letter(i) for i in (0, 1, 25, 26, 27)] == ["(a)", "(b)", "(z)", "(aa)", "(ab)"]
    editor = open_board(window)
    fill(editor, window, 2)
    editor.set_layout(mode="grid", cols=2, rows=1)
    editor.set_export(panel_letters=False)
    plain, _, _ = editor.export_figure(tmp_path / "plain.png", dpi=150, width_mm=90.0)
    editor.set_export(panel_letters=True)
    assert editor.panel.letters.isChecked()
    lettered, _, _ = editor.export_figure(tmp_path / "letters.png", dpi=150, width_mm=90.0)
    a, b = QImage(str(plain)), QImage(str(lettered))
    assert a.size() == b.size() and a != b
    layout = editor.figure_layout()
    bounds = figure.figure_bounds(layout)
    k = b.width() / bounds.width()
    pl = layout.placements[0]
    x0 = round((pl.card.x() - bounds.x()) * k)
    y0 = round((pl.card.y() - bounds.y()) * k)
    box = (slice(y0, y0 + round(5 * k)), slice(x0, x0 + round(10 * k)))
    diff = sum(1 for yy in range(box[0].start, box[0].stop) for xx in range(box[1].start, box[1].stop)
               if a.pixel(xx, yy) != b.pixel(xx, yy))
    assert diff > 10


@pytest.mark.parametrize("fmt, magic", [("png", b"\x89PNG"), ("jpg", b"\xff\xd8"), ("tif", None), ("pdf", b"%PDF"),
                                        ("svg", b"<?xml")])
def test_figure_formats(window, tmp_path, fmt, magic):
    editor = open_board(window)
    fill(editor, window)
    path, w, h = editor.export_figure(tmp_path / f"f.{fmt}", dpi=60, width_mm=90.0)
    data = path.read_bytes()
    assert data
    if magic:
        assert data.startswith(magic) or magic == b"<?xml" and b"<svg" in data[:600]
    if fmt == "tif":
        assert data[:4] in (b"II*\x00", b"MM\x00*")
    if fmt in ("png", "jpg", "tif"):
        assert QImage(str(path)).width() == round(90 / 25.4 * 60)
    assert w == 90.0
    assert [f.lower() for f in editor.panel.format.items()] == list(figure.FIGURE_FORMATS)


def test_width_presets(window):
    editor = open_board(window)
    fill(editor, window)
    panel = editor.panel
    assert [panel.width_preset.itemText(i) for i in range(panel.width_preset.count())] == [
        "Actual size", "90 mm", "180 mm", "Custom"]
    panel.width_preset.setCurrentIndex(1)
    panel._pick_width(1)
    assert editor.export_settings()["width_mm"] == 90.0
    panel._pick_width(2)
    assert editor.export_settings()["width_mm"] == 180.0
    editor.set_export(width_mm=123.0)
    assert panel.width_preset.currentText() == "Custom"


def test_tree_drop_in_free_places_the_card_at_the_pointer(window):
    editor = open_board(window)
    editor.add_graphs(window.graphs[:1])
    editor.set_layout(mode="free")
    canvas = editor.canvas
    mime = QMimeData()
    mime.setData(NODE_MIME, window.graphs[1].id.encode())
    pos = QPointF(500, 300)
    canvas.dropEvent(QDropEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    at = canvas.geometry_now().to_board(pos)
    assert editor.free_positions()[window.graphs[1].id] == pytest.approx((at.x(), at.y()), abs=0.01)


def test_free_board_exports_the_fit_arrangement(window, tmp_path):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="free")
    editor.move_items([window.graphs[0].id], 400.0, 0.0)
    layout = editor.figure_layout()
    assert layout.cols == figure.fit_columns(editor.entries(), 5.0, 5.0, *editor.view_size())
    editor.set_export(width_mm=0.0)
    path, w, _ = editor.export_figure(tmp_path / "free.png", dpi=40)
    assert w == pytest.approx(figure.figure_size(layout)[0])

def test_new_board_exports_at_90_mm_and_saved_width_stays():
    assert board_mod.export_settings({})["width_mm"] == 90.0
    assert board_mod.export_settings({"export": {"width_mm": 0.0}})["width_mm"] == 0.0
    assert board_mod.export_settings({"export": {"width_mm": 180.0}})["width_mm"] == 180.0


def test_remove_command_is_enabled_for_a_selected_note_only(window):
    editor = open_board(window)
    fill(editor, window, 1)
    editor.select([])
    editor.add_note("memo", at=(1.0, 2.0))
    assert editor.selected_notes and not editor.selected
    window.commands.refresh()
    assert window.commands.get("board.remove").is_enabled()
    editor.select([])
    window.commands.refresh()
    assert not window.commands.get("board.remove").is_enabled()


def test_number_square_moves_right_when_panel_letters_are_on(window):
    editor = open_board(window)
    fill(editor, window)
    pl = editor.figure_layout().placements[0]
    canvas = editor.canvas
    area = canvas.area_rect(pl)
    assert canvas.number_rect(pl).left() == area.left()
    editor.set_export(panel_letters=True)
    square = canvas.number_rect(pl)
    assert square.right() == area.right() and square.left() > area.left() + 16


# Overview, Save as board, tree numbers, card resize

def tree_icon_width(window, node):
    return window._tree_items[node.id].icon(0).actualSize(window._tree.iconSize()).width()


def test_overview_toggle_lists_all_graphs_and_returns_to_the_tab(window):
    tab = window.open_item(window.board)
    assert window.current_editor() is tab and window._center.currentWidget() is window._tab_split
    action = window.commands.action("view.overview")
    assert action.isEnabled() and action.isCheckable() and not action.isChecked()
    action.trigger()
    assert window.overview_active and action.isChecked()
    overview = window.current_editor()
    assert isinstance(overview, board_mod.OverviewEditor) and overview.editor_kind == "board"
    assert window._center.currentWidget() is overview and not window._tab_split.isVisible()
    assert [g.name for g in overview.graphs()] == ["G1", "G2", "G3", "G4"]
    assert overview.layout_settings()["mode"] == "fit"
    action.trigger()
    assert not window.overview_active and not action.isChecked()
    assert window.current_editor() is tab and window._center.currentWidget() is window._tab_split


def test_tree_overview_is_a_view_and_survives_project_reload(window, tmp_path):
    editor = window.open_item(window.board)
    tree = window._tree
    item = window._overview_tree_item
    count = window.undo_stack.count()
    tree.setCurrentItem(item)
    tree.itemClicked.emit(item, 0)
    assert window.overview_active and editor in window.all_editors()
    assert not window.commands.action("tree.delete").isEnabled()
    assert not window.delete_selected_items() and window.undo_stack.count() == count
    graph = window.graphs[0]
    assert dragged_node_ids(tree.mimeData([item, window._tree_items[graph.id]])) == [graph.id]
    window.set_overview(False)
    assert window.current_editor() is editor
    path = tmp_path / "board.xyp"
    assert window.save_project(path)
    assert all(node.name != "Overview" for node in xypfile.load(path).root.children)
    assert window.open_project(path)
    item = window._overview_tree_item
    assert tree.topLevelItem(tree.topLevelItemCount() - 1) is item
    tree.itemActivated.emit(item, 0)
    assert window.overview_active and not window.all_editors()


def test_overview_works_without_open_tabs_and_open_item_leaves_it(window):
    window.set_overview(True)
    assert window._center.currentWidget() is window.current_editor()
    window.set_overview(False)
    assert window._center.currentIndex() == 0
    window.set_overview(True)
    window.open_item(window.graphs[0])
    assert not window.overview_active and isinstance(window.current_editor(), GraphEditor)


def test_overview_trash_keeps_graph_in_project_and_new_graphs_join(window):
    window.set_overview(True)
    overview = window.current_editor()
    overview.canvas.resize(900, 600)
    assert overview.remove_graph(window.graphs[0])
    assert [g.name for g in overview.graphs()] == ["G2", "G3", "G4"]
    assert window.graphs[0] in window.project.root.children
    overview.undo_stack.undo()
    assert len(overview.graphs()) == 4
    overview.remove_graph(window.graphs[1])
    new = window.new_item("graph")
    assert [g.name for g in overview.graphs()] == ["G1", "G3", "G4", new.name]


def test_overview_board_only_commands_and_panel(window):
    window.set_overview(True)
    reg = window.commands
    assert reg.get("board.fit").is_enabled() and reg.get("board.save_as").is_enabled()
    assert not reg.get("board.add_note").is_enabled() and not reg.get("board.duplicate").is_enabled()
    panel = window.current_editor().panel
    assert panel.copy_button.isEnabled() and panel.export_button.isEnabled() and panel.full_screen_button.isEnabled()
    assert not hasattr(panel, "note_button") and not hasattr(panel, "duplicate_button")


def test_overview_pastes_graph_format_on_selected_graphs(window):
    source = window.open_item(window.graphs[0])
    source.edit("Style", lambda s: s["series"][0].__setitem__("style", {"color": "#123456"}))
    props_mod.copy_graph_format(source, "style")
    window.set_overview(True)
    overview = window.current_editor()
    overview.select([window.graphs[1].id, window.graphs[2].id])
    assert overview.can_paste_format()
    stack = window.undo_stack
    n = stack.count()
    assert overview.paste_format() == 2
    assert stack.count() == n + 1
    color = lambda g: g.settings["series"][0].get("style", {}).get("color")
    assert color(window.graphs[1]) == color(window.graphs[2]) == "#123456"
    assert color(window.graphs[3]) != "#123456"
    stack.undo()
    assert color(window.graphs[1]) != "#123456"


def test_overview_edits_use_their_own_undo_stack_and_do_not_mark_the_project(window):
    window.set_overview(True)
    overview = window.current_editor()
    overview.canvas.resize(900, 600)
    project_steps = window.undo_stack.count()
    assert window.active_undo_stack is overview.undo_stack
    assert overview.set_layout(mode="grid", cols=3, rows=2) and overview.remove_graph(window.graphs[3])
    assert overview.undo_stack.count() == 2 and window.undo_stack.count() == project_steps
    assert not window.isWindowModified() and window.undo_stack.isClean()
    window.commands.action("edit.undo").trigger()
    assert [g.name for g in overview.graphs()] == ["G1", "G2", "G3", "G4"]
    assert window.commands.get("edit.redo").is_enabled()
    window.commands.action("edit.redo").trigger()
    assert len(overview.graphs()) == 3
    # With the Overview off, Undo is the project's: it must not touch the Overview.
    window.set_overview(False)
    assert window.active_undo_stack is window.undo_stack and not window.commands.get("edit.undo").is_enabled()
    window.commands.action("edit.undo").trigger()
    assert overview.undo_stack.count() == 2 and len(overview.graphs()) == 3
    assert overview.layout_settings()["mode"] == "grid"


def test_overview_paste_format_is_a_project_edit(window):
    source = window.open_item(window.graphs[0])
    source.edit("Style", lambda s: s["series"][0].__setitem__("style", {"color": "#123456"}))
    props_mod.copy_graph_format(source, "style")
    window.undo_stack.setClean()
    window.set_overview(True)
    overview = window.current_editor()
    overview.select([window.graphs[1].id])
    assert overview.paste_format() == 1
    assert window.isWindowModified() and overview.undo_stack.count() == 0


def test_overview_graph_buttons_and_properties_follow_the_selected_graph(window):
    window.set_overview(True)
    overview = window.current_editor()
    graph_actions = window._kind_toolbar_actions["graph"]
    assert all(a.isVisible() for a in graph_actions)
    reg = window.commands
    # The first graph is picked when the Overview opens, and the tree shows it.
    assert overview.selected == [window.graphs[0].id]
    assert overview.tree_badges()[window.graphs[0].id] == (1, True)
    assert overview.graph_target().graph is window.graphs[0] and reg.get("graph.rescale").is_enabled()
    assert isinstance(window._properties.widget, board_mod.OverviewPanel)
    panel = window._properties.widget
    assert panel._stack.currentWidget() is overview.graph_target().properties

    overview.select([window.graphs[1].id])
    target = overview.graph_target()
    assert isinstance(target, GraphEditor) and target.graph is window.graphs[1]
    assert overview.graph_target() is target
    assert reg.get("graph.rescale").is_enabled()
    assert reg.get("graph.pointer").is_enabled() and reg.get("graph.fit_page").is_enabled()
    assert panel._stack.currentWidget() is target.properties

    target.set_ranges({"x": (1, 2)})
    assert window.graphs[1].settings["layers"][0]["x_range"] == [1.0, 2.0]
    steps = window.undo_stack.count()
    reg.action("graph.rescale_x").trigger()
    assert "x_range" not in window.graphs[1].settings["layers"][0]
    assert window.undo_stack.count() == steps + 1 and window.isWindowModified()
    # Properties edit the graph itself, on the project stack.
    assert target.properties.editor is target
    assert target.set_value(("frame", "width_mm"), 77.0, "Change width")
    assert window.graphs[1].settings["frame"]["width_mm"] == 77.0 and overview.undo_stack.count() == 0

    overview.select([window.graphs[2].id, window.graphs[0].id])
    assert overview.graph_target().graph is window.graphs[0]
    overview.select([])
    assert overview.graph_target() is None
    assert panel._stack.currentWidget() is panel._hint


def test_overview_draws_on_the_selected_graph_and_preserves_undo_stacks(window, tmp_path):
    window.set_overview(True)
    overview = window.current_editor()
    graph = window.graphs[0]
    overview.select([graph.id])
    view = overview.canvas._graph_view(graph.id)
    start = view.to_widget(view.editor.scene.frame.center()).toPoint()
    window.commands.run("graph.arrow")
    before = window.undo_stack.count()
    QTest.mousePress(overview.canvas, Qt.LeftButton, pos=start)
    QTest.mouseMove(overview.canvas, start + QPoint(25, 18))
    QTest.mouseRelease(overview.canvas, Qt.LeftButton, pos=start + QPoint(25, 18))
    assert graph.settings["annotations"][0]["type"] == "arrow"
    assert window.undo_stack.count() == before + 1 and overview.undo_stack.count() == 0
    window.undo_stack.undo()
    assert not graph.settings.get("annotations")
    window.undo_stack.redo()
    assert graph.settings["annotations"]
    window.commands.run("graph.text")
    text_at = start - QPoint(25, 18)
    QTest.mouseClick(overview.canvas, Qt.LeftButton, pos=text_at)
    assert [a["type"] for a in graph.settings["annotations"]] == ["arrow", "text"]
    assert window.commands.action("graph.pointer").isChecked()
    text_view = overview.canvas._graph_view(graph.id)
    annotation = text_view.editor.scene.annotations[-1]
    QTest.mouseDClick(overview.canvas, Qt.LeftButton, pos=text_view.to_widget(annotation.bounds.center()).toPoint())
    assert text_view._edit is not None and text_view._edit.parentWidget() is overview.canvas
    text_view._edit.setText("Sample note")
    QTest.keyClick(text_view._edit, Qt.Key_Return)
    assert graph.settings["annotations"][-1]["text"] == "Sample note"
    path = tmp_path / "overview-tools.xyp"
    assert window.save_project(path)
    reopened = xypfile.load(path)
    assert next(node for node in reopened.root.children if node.id == graph.id).settings == graph.settings


def test_graph_buttons_are_shown_on_board_tab_and_in_overview(window):
    graph_actions = window._kind_toolbar_actions["graph"]
    assert not any(a.isVisible() for a in graph_actions)
    window.open_item(window.board)
    assert all(a.isVisible() for a in graph_actions)
    window.set_overview(True)
    assert all(a.isVisible() for a in graph_actions)
    buttons = [w.command.id for action in window._toolbar.actions() if action.isVisible()
               and isinstance(w := window._toolbar.widgetForAction(action), CommandButton)]
    assert buttons.index("view.overview") < buttons.index("board.save_as") < buttons.index("graph.pointer")
    window.set_overview(False)
    assert all(a.isVisible() for a in graph_actions)
    window.close_item(window.board)
    assert not any(a.isVisible() for a in graph_actions)


def test_overview_full_screen_keeps_grid_arrangement_and_discards_view_changes(window):
    window.set_overview(True)
    overview = window.current_editor()
    overview.set_layout(mode="grid", cols=3, rows=2)
    overview.select([window.graphs[1].id])
    undo_count = overview.undo_stack.count()
    view = overview.show_full_screen()
    QApplication.processEvents()
    assert view.isFullScreen()
    layout = overview.figure_layout()
    assert (view.arrangement.cols, view.arrangement.rows, view.arrangement.by_column) == (3, 2, True)
    assert [(p.graph_id, p.col, p.row) for p in view.arrangement.placements] == [
        (p.graph_id, p.col, p.row) for p in layout.placements]
    assert len(view.findChildren(QPushButton)) == 2
    initial = view._scale()
    anchor = QPoint(200, 200)
    wheel = QWheelEvent(QPointF(anchor), QPointF(view.mapToGlobal(anchor)), QPoint(), QPoint(0, 120),
                        Qt.NoButton, Qt.NoModifier, Qt.ScrollUpdate, False)
    QApplication.sendEvent(view, wheel)
    assert view._scale() == pytest.approx(initial * 1.1)
    QTest.mousePress(view, Qt.LeftButton, pos=anchor)
    QTest.mouseMove(view, anchor + QPoint(70, 75))
    QTest.mouseRelease(view, Qt.LeftButton, pos=anchor + QPoint(70, 75))
    assert not view.pan.isNull()
    QTest.keyClick(view, Qt.Key_0)
    assert view.zoom == 1 and view.pan.isNull()
    QTest.keyClick(view, Qt.Key_Escape)
    assert not view.isVisible()
    assert window.overview_active and window.current_editor() is overview
    assert overview.selected == [window.graphs[1].id] and overview.undo_stack.count() == undo_count


def test_full_screen_detached_free_board_uses_fit_without_changing_the_board(window):
    editor = open_board(window)
    assert editor.show_full_screen() is None
    fill(editor, window)
    editor.set_layout(mode="free")
    editor.set_zoom(2)
    detached = window.detach_tab(editor)
    layout = editor.figure_layout()
    view = editor.show_full_screen()
    assert view.arrangement.cols == layout.cols and view.zoom == 1
    exit_button = next(button for button in view.findChildren(QPushButton) if button.text() == "Exit full screen")
    exit_button.click()
    assert detached.isVisible() and editor.is_free() and editor.zoom == 2


def test_new_project_drops_the_overview_state(window):
    window.set_overview(True)
    first = window.current_editor()
    first.set_layout(mode="grid", cols=3, rows=2)
    first.select([window.graphs[0].id])
    window.setWindowModified(False)
    window.new_project()
    assert not window.overview_active and window._overview is None
    assert window.active_undo_stack is window.undo_stack
    window.set_overview(True)
    second = window.current_editor()
    assert second is not first and second.layout_settings()["mode"] == "fit"
    assert second.selected == [] and second.undo_stack.count() == 0 and second.graphs() == []


def test_save_as_board_from_overview_is_one_undo_step(window):
    window.set_overview(True)
    overview = window.current_editor()
    overview.canvas.resize(900, 600)
    overview.set_layout(mode="grid", cols=3, rows=2)
    overview.remove_graph(window.graphs[3])
    stack, root = window.undo_stack, window.project.root
    n, count = stack.count(), len(root.children)
    board = overview.save_as_board()
    assert board is not None and board.name == "Board 2" and stack.count() == n + 1
    assert board in root.children and len(root.children) == count + 1
    assert board.settings["graphs"] == [g.id for g in window.graphs[:3]]
    assert board.settings["layout"]["mode"] == "grid" and board.settings["layout"]["cols"] == 3
    assert window._tree_items[board.id] is window._tree.currentItem()
    stack.undo()
    assert board not in root.children and board.id not in window._tree_items
    stack.redo()
    assert board in root.children


def test_save_as_board_uses_two_or_more_selected_graphs_and_keeps_free_places(window, tmp_path):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="free")
    editor.move_items([window.graphs[1].id], 40.0, 10.0)
    editor.resize_card(window.graphs[1].id, 50.0, 40.0)
    editor.select([window.graphs[1].id])
    assert len(editor.save_as_board().settings["graphs"]) == 4
    editor.select([window.graphs[1].id, window.graphs[2].id])
    shown = {pl.graph_id: pl.card for pl in editor.free_layout_now().placements}
    board = editor.save_as_board()
    assert board.settings["graphs"] == [window.graphs[1].id, window.graphs[2].id]
    assert board.settings["layout"]["mode"] == "free"
    places = board_mod.free_positions(board.settings)
    for gid in board.settings["graphs"]:
        assert places[gid] == pytest.approx((shown[gid].x(), shown[gid].y()), abs=0.01)
    assert set(board_mod.free_sizes(board.settings)) == {window.graphs[1].id}
    path = tmp_path / "p.xyp"
    xypfile.save(window.project, path)
    saved = {b.id: b for b in xypfile.load(path).root.children if isinstance(b, Board)}
    assert saved[board.id].settings == board.settings
    window.undo_stack.undo()
    assert board not in window.project.root.children


def test_save_as_board_without_graphs_does_nothing(window):
    editor = open_board(window)
    assert editor.save_as_board() is None
    assert not window.commands.get("board.save_as").is_enabled()


def test_tree_shows_board_numbers_left_of_the_icon(window):
    g = window.graphs
    editor = open_board(window)
    editor.add_graphs([g[2], g[0]])
    assert window._badges == {g[2].id: (1, False), g[0].id: (2, False)}
    wide = tree_icon_width(window, g[0])
    assert wide > 16 and tree_icon_width(window, g[1]) == wide and window._tree.iconSize().width() == wide
    editor.select([g[0].id])
    assert window._badges[g[0].id] == (2, True) and window._badges[g[2].id] == (1, False)
    editor.remove_graph(g[2])
    assert window._badges == {g[0].id: (1, True)}
    window.open_item(g[1])
    assert window._badges is None and window._tree.iconSize().width() == 16
    window.set_overview(True)
    assert [window._badges[x.id][0] for x in g] == [1, 2, 3, 4]
    window.set_overview(False)
    assert window._badges is None


def test_tree_badge_icon_colors(window):
    from xyplane.ui import mainwindow as mw
    base = theme.icon("Graph")
    plain = mw._badge_icon(base, (3, False)).pixmap(36, 16).toImage()
    chosen = mw._badge_icon(base, (3, True)).pixmap(36, 16).toImage()
    blank = mw._badge_icon(base, None).pixmap(36, 16).toImage()
    assert plain.pixelColor(1, 1).name().upper() == theme.ACCENT.upper()
    assert chosen.pixelColor(1, 1).name().upper() == theme.ORANGE.upper()
    assert blank.pixelColor(1, 1).alpha() == 0


def test_resize_graph_card_keeps_aspect_saves_mm_and_undoes(window, tmp_path):
    editor = open_board(window)
    fill(editor, window, 2)
    g = window.graphs[0]
    assert not editor.resize_card(g.id, 50, 50)
    editor.set_layout(mode="free")
    nw, nh = editor.natural_card_mm(g)
    stack = window.undo_stack
    n = stack.count()
    assert editor.resize_card(g.id, nw / 2, nh * 3)
    assert stack.count() == n + 1
    w, h = editor.free_sizes()[g.id]
    assert (w, h) == pytest.approx((nw / 2, nh / 2), abs=0.01)
    placements = {p.graph_id: p for p in editor.free_layout_now().placements}
    assert placements[g.id].card.width() == pytest.approx(w, abs=0.01)
    assert placements[g.id].scale == pytest.approx(0.5, abs=0.001)
    assert placements[window.graphs[1].id].scale == 1.0
    path = tmp_path / "p.xyp"
    xypfile.save(window.project, path)
    saved = next(b for b in xypfile.load(path).root.children if isinstance(b, Board))
    assert board_mod.free_sizes(saved.settings)[g.id] == pytest.approx((w, h))
    stack.undo()
    assert "free_size" not in window.board.settings
    stack.redo()
    assert g.id in editor.free_sizes()
    assert editor.resize_card(g.id, nw, nh) and g.id not in editor.free_sizes()
    assert editor.resize_card(g.id, 0.1, 0.1)
    assert min(editor.free_sizes()[g.id]) == pytest.approx(figure.MIN_CARD_MM, abs=0.01)


def test_resize_note_card_and_bad_size_entries(window):
    editor = open_board(window)
    fill(editor, window, 2)
    note = editor.add_note("x", at=(5, 5))
    assert editor.resize_card(note, 60.0, 40.0)
    n = board_mod.notes_of(window.board.settings)[0]
    assert (n["w"], n["h"]) == (60.0, 40.0)
    assert editor.resize_card(note, 1.0, 1.0)
    n = board_mod.notes_of(window.board.settings)[0]
    assert (n["w"], n["h"]) == (board_mod.NOTE_MIN_MM,) * 2
    window.undo_stack.undo()
    # Two quick resizes of one card are one undo step.
    assert board_mod.notes_of(window.board.settings)[0]["w"] == board_mod.NOTE_SIZE_MM[0]
    assert board_mod.free_sizes({"graphs": []}) == {}
    assert board_mod.free_sizes({"free_size": {"a": [10, 0], "b": "x", "c": [20, 30], 4: [1, 1]}}) == {"c": (20.0, 30.0)}


def test_drag_the_corner_handle_resizes_a_card_in_one_step(window):
    editor = open_board(window)
    fill(editor, window, 2)
    editor.set_layout(mode="free")
    canvas = editor.canvas
    g = window.graphs[0]
    editor.select([g.id])
    handles = dict(canvas.resize_handles())
    assert set(handles) == {g.id}
    start = handles[g.id].center()
    assert canvas.hit(start) == ("resize", g.id)
    nw, _ = editor.natural_card_mm(g)
    k = editor.free_scale()
    stack = window.undo_stack
    n = stack.count()
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start.toPoint())
    end = start + QPointF(-nw * k / 2, 0)
    canvas._move_press(canvas._press, end)
    canvas._press["active"] = True
    assert editor.preview_resize is not None and stack.count() == n
    canvas.mouseReleaseEvent(type("E", (), {"position": lambda self: end})())
    assert stack.count() == n + 1 and editor.preview_resize is None
    assert editor.free_sizes()[g.id][0] == pytest.approx(nw / 2, abs=nw * 0.03)
    assert editor.selected == [g.id]

    note = editor.add_note("m", at=(0, 80))
    handle = dict(canvas.resize_handles())[note]
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, handle.center().toPoint())
    end = handle.center() + QPointF(30, 20)
    canvas._move_press(canvas._press, end)
    canvas._press["active"] = True
    canvas.mouseReleaseEvent(type("E", (), {"position": lambda self: end})())
    grown = board_mod.notes_of(window.board.settings)[0]
    assert grown["w"] == pytest.approx(board_mod.NOTE_SIZE_MM[0] + 30 / k, abs=0.01)
    assert grown["h"] == pytest.approx(board_mod.NOTE_SIZE_MM[1] + 20 / k, abs=0.01)


def test_resized_cards_do_not_change_the_figure_export(window):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="free")
    before = editor.figure_size()
    editor.resize_card(window.graphs[0].id, 20.0, 20.0)
    assert editor.figure_size() == pytest.approx(before)


def test_no_resize_handles_outside_free_mode(window):
    editor = open_board(window)
    fill(editor, window)
    editor.select([window.graphs[0].id])
    assert editor.canvas.resize_handles() == []


def test_board_copy_button_puts_figure_on_clipboard(window):
    from PySide6.QtGui import QGuiApplication

    editor = open_board(window)
    fill(editor, window)
    QGuiApplication.clipboard().clear()
    editor.panel.copy_button.click()
    img = QGuiApplication.clipboard().image()
    assert not img.isNull() and img.width() > 0 and img.height() > 0
    assert editor.panel.copy_button.text() == "Copied"


def test_board_tab_supports_direct_graph_editing_and_properties(window):
    editor = open_board(window)
    fill(editor, window, 2)
    assert editor.graph_target() is None and not window.commands.get("graph.rescale").is_enabled()
    editor.select([window.graphs[0].id])
    target = editor.graph_target()
    assert target is not None and target.graph is window.graphs[0]
    assert window.commands.get("graph.rescale").is_enabled()
    panel = window._properties.widget
    assert isinstance(panel, board_mod.OverviewPanel)
    assert panel._stack.currentWidget() is target.properties
