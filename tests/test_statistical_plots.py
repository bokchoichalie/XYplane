import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.ui import board, graph, sheet
from xyplane.ui.mainwindow import MainWindow, graphs_using_book, iter_nodes
from xyplane.ui.picker import BY_ID, plot_settings, preview_image, unavailable_reason


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def data_book():
    x = np.tile(np.arange(3, dtype=float), 3)
    y = np.repeat(np.arange(3, dtype=float), 3)
    cols = [
        Column("Level", x, role="X"),
        Column("Time", np.arange(1, 10), role="Y"),
        Column("Height", x + y ** 2, role="Z"),
        Column("Group", y, role="X"),
        Column("Defect", ["A", "B", "A", "C", "A", "B", "", "A", ""], role="Label"),
        Column("Row", y, role="Y"),
    ]
    return Book("Sample", [Sheet("Data", cols)])


@pytest.mark.parametrize("tile_id, indices", [
    ("Pareto", [4]), ("Effects_Pareto", [4, 1]), ("Probability_Plot", [1]), ("Contour", [0, 5, 2]),
    ("Response_Surface", [0, 5, 2]), ("PCA_Scores", [0, 1]), ("Biplot", [0, 1]),
    ("PCA_Loadings", [0, 1]), ("Scree", [0, 1]),
    ("Dendrogram", [0, 1]), ("Scatter_Matrix", [0, 1, 2]), ("Main_Effects", [0, 1]),
    ("Interaction", [0, 3, 1]),
])
def test_picker_preview_and_export_draw_statistical_data(qapp, tile_id, indices):
    book = data_book()
    sh = book.sheets[0]
    selected = [sh.columns[i] for i in indices]
    ptype = BY_ID[tile_id]
    assert not unavailable_reason(ptype, selected)
    preview = preview_image(book, sh, selected, ptype.kind)
    assert not preview.isNull()
    g = Graph(tile_id, plot_settings(book, sh, selected, ptype.kind))
    proj = Project(Folder("Project", [book, g]))
    scene = plot.build_scene(g, proj)
    assert scene.statistical is not None
    assert scene.series or scene.statistical.geometry or scene.statistical.labels
    image = plot.render_image(g, proj, dpi=72)
    blank = plot.render_image(Graph("Empty"), proj, dpi=72)
    assert image != blank
    if tile_id == "Pareto":
        assert scene.axes["x"].labels == ["A", "B", "C"]
        assert scene.series[0].data.y.tolist() == [4, 2, 1]
        assert scene.statistical.cumulative[1] == pytest.approx([400 / 7, 600 / 7, 100])
        assert scene.axes["right"].title == "Cumulative (%)"
    if tile_id == "Contour":
        xy, z, triangles, _ = scene.statistical.geometry[1]
        assert z == pytest.approx(xy[:, 0] + xy[:, 1] ** 2)
        assert len(triangles) == 8


def test_pareto_round_trip_overview_detached_and_undo(qapp, tmp_path):
    book = data_book()
    folder = Folder("Folder 1", [book])
    window = MainWindow(Project(Folder("Project", [folder])))
    for module in (graph, sheet, board):
        module.install(window)
    window.show()
    try:
        sh = book.sheets[0]
        window.open_item(book)
        window.commands.run("plot.picker")
        window.plot_picker.search.setText("pareto")
        window.plot_picker.cell("Pareto").tile.click()
        editor = window.current_editor()
        g = editor.graph
        assert graphs_using_book(window.project, book) == [g]
        assert window.undo_stack.count() == 1
        window.detach_tab(editor)
        assert editor.scene.series[0].data.y.tolist() == [4, 2, 1]
        plot.export(g, window.project, tmp_path / "pareto.svg", "svg")
        assert "Cumulative (%)" in (tmp_path / "pareto.svg").read_text(encoding="utf-8")
        window.return_to_main(editor)
        window.set_overview(True)
        overview = window.current_editor()
        overview.select([g.id])
        assert overview.graph_target().scene.series[0].data.y.tolist() == [4, 2, 1]
        window.undo_stack.undo()
        assert g not in folder.children
        window.undo_stack.redo()
        assert g in folder.children
        path = tmp_path / "statistical.xyp"
        assert window.save_project(path)
        assert window.open_project(path)
        reopened = next(node for node in iter_nodes(window.project.root) if isinstance(node, Graph))
        assert reopened.settings == g.settings
        assert window.open_item(reopened).scene.series[0].data.y.tolist() == [4, 2, 1]
    finally:
        window.setWindowModified(False)
        window.close()


def test_contour_rejects_collinear_points_and_survives_a_missing_column(qapp):
    book = data_book()
    sh = book.sheets[0]
    x, y, z = (sh.columns[i] for i in (0, 5, 2))
    settings = plot_settings(book, sh, [x, y, z], "contour")
    y.values = 2 * x.values
    with pytest.raises(ValueError, match="noncollinear"):
        plot_settings(book, sh, [x, y, z], "contour")
    sh.columns.remove(z)
    scene = plot.build_scene(Graph("Contour", settings), Project(Folder("Project", [book])))
    assert not scene.series and scene.statistical is None
