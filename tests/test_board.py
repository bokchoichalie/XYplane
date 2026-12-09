import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt
from PySide6.QtGui import QDropEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from xyplane import xypfile
from xyplane.model import Board, Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import settings as st
from xyplane.ui import board as board_mod
from xyplane.ui import figure, theme
from xyplane.ui import properties as props_mod
from xyplane.ui.board import BoardEditor
from xyplane.ui.graph import GraphEditor, install as install_graph
from xyplane.ui.commands import CommandButton
from xyplane.ui.mainwindow import NODE_MIME, MainWindow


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
    assert states == {"Split right": False, "Split down": False, "Move to other side": False}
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
    assert editor.panel.paste_button.isEnabled()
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
    assert panel.mode_buttons["grid"].isChecked() and panel.cols.isEnabled()
    assert panel.h_offset.value() == 5.0
    panel.h_offset.setValue(11.0)
    assert window.board.settings["layout"]["h_offset_mm"] == 11.0
    assert window._properties.widget is panel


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
    assert window._properties.widget is editor.panel


# Free layout, zoom, notes, duplicate, undo merge, letters, formats

def test_free_layout_keeps_places_and_round_trips(window, tmp_path):
    editor = open_board(window)
    fill(editor, window)
    editor.set_layout(mode="grid", cols=2, rows=2)
    before = {pl.graph_id: (pl.card.x(), pl.card.y()) for pl in editor.figure_layout().placements}
    editor.set_layout(mode="free")
    assert editor.is_free() and editor.panel.mode_buttons["free"].isChecked()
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
    end = start + QPointF(60, 30)
    canvas._move_press(canvas._press, end)
    canvas._press["active"] = True
    k = editor.free_scale()
    moved = {p.graph_id: p.card.topLeft() for p in canvas.geometry_now().layout.placements}
    assert moved[ids[0]].x() == pytest.approx(before[ids[0]].x() + 60 / k)
    canvas.mouseReleaseEvent(type("E", (), {"position": lambda self: end})())
    assert stack.count() == n + 1
    after = editor.free_positions()
    assert after[ids[1]][1] == pytest.approx(before[ids[1]].y() + 30 / k, abs=0.01)
    third = window.graphs[2].id
    assert third not in after or after[third] == pytest.approx((before[third].x(), before[third].y()), abs=0.01)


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
    assert editor.panel.zoom_label.text() == f"Zoom {editor.zoom * 100:.0f}%"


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
    assert [editor.panel.format.itemData(i) for i in range(editor.panel.format.count())] == list(figure.FIGURE_FORMATS)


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
