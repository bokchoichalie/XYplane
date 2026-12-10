"""Tests for WIKI Remaining Batch A: All series formatting, hollow markers, fill patterns, Reset size, and minimap."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QFormLayout, QPushButton

from xyplane import plot, xypfile
from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.plot import settings as st
from xyplane.ui import board, graph, sheet
from xyplane.ui.mainwindow import MainWindow, iter_nodes
from xyplane.ui.properties import _FrameMinimap


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _make_window(qapp, *y_names):
    cols = [Column("A", [1.0, 2.0, 3.0, 4.0], role="X")]
    for idx, name in enumerate(y_names):
        cols.append(Column(name, [10.0 + idx * 5 + x for x in range(4)]))
    project = Project(Folder("Project", [Book("Book1", [Sheet("Sheet1", cols)])]))
    w = MainWindow(project)
    for mod in (graph, sheet, board):
        mod.install(w)
    book = next(n for n in iter_nodes(w.project.root) if isinstance(n, Book))
    g = graph.create_graph(w, book, book.sheets[0], book.sheets[0].columns, "line+symbol")
    ed = w.open_item(g)
    w.resize(1280, 800)
    w.show()
    qapp.processEvents()
    return w, g, ed


def test_all_series_target_priority_and_reset_overrides(qapp):
    w1, g1, ed1 = _make_window(qapp, "B")
    try:
        assert ("All series", ("all_series",)) not in ed1.targets()
    finally:
        w1.setWindowModified(False)
        w1.close()

    w, g, ed = _make_window(qapp, "B", "C")
    try:
        targets = ed.targets()
        assert ("All series", ("all_series",)) in targets
        assert [t for _, t in targets][targets.index(("All series", ("all_series",))) + 1] == ("series", 0)

        # 1. Explicit series[1] override stays intact while all_series sets baseline for series[0]
        ed.select(("series", 1))
        ed.set_value(("series", 1, "style", "linewidth"), 4.0, "Override series 2 width")

        ed.select(("all_series",))
        props = ed.properties
        assert props.section_names() == ["Plot type", "Line", "Symbol", "Fill"]
        props.show_section("Line")
        sec = props.section("Line")
        width_spin = next(sp for sp in sec.findChildren(QDoubleSpinBox))
        width_spin.setValue(2.0)

        assert ed.scene.series[0].style["linewidth"] == 2.0
        assert ed.scene.series[1].style["linewidth"] == 4.0

        # 2. Reset series overrides clears per-series style overrides in 1 Undo step
        props.show_section("Plot type")
        type_sec = props.section("Plot type")
        rst_btn = next(b for b in type_sec.findChildren(QPushButton) if b.text() == "Reset series overrides")
        rst_btn.click()

        assert "style" not in g.settings["series"][1]
        assert ed.scene.series[1].style["linewidth"] == 2.0

        w.undo_stack.undo()
        assert g.settings["series"][1]["style"]["linewidth"] == 4.0
        assert ed.scene.series[1].style["linewidth"] == 4.0
    finally:
        w.setWindowModified(False)
        w.close()


def test_all_series_plot_type_changes_all_and_undoes(qapp):
    w, g, ed = _make_window(qapp, "B", "C")
    try:
        ed.select(("all_series",))
        props = ed.properties
        props.show_section("Plot type")
        sec = props.section("Plot type")
        cmb = next(c for c in sec.findChildren(QComboBox) if c.accessibleName() == "All series plot type")
        idx_col = cmb.findData("column")
        cmb.setCurrentIndex(idx_col)

        assert g.settings["all_series"]["kind"] == "column"
        assert [s["kind"] for s in g.settings["series"]] == ["column", "column"]
        assert [ss.kind for ss in ed.scene.series] == ["column", "column"]

        w.undo_stack.undo()
        assert [s["kind"] for s in g.settings["series"]] == ["line+symbol", "line+symbol"]
    finally:
        w.setWindowModified(False)
        w.close()


def test_hollow_markers_and_hatch_fill_patterns_render_and_save(qapp, tmp_path):
    w, g, ed = _make_window(qapp, "B", "C")
    try:
        # Hollow markers on series 0 via Properties Symbol section
        ed.select(("series", 0))
        ed.properties.show_section("Symbol")
        sym_sec = ed.properties.section("Symbol")
        fill_cmb = next(
            sym_sec.form.itemAt(row, QFormLayout.ItemRole.FieldRole).widget()
            for row in range(sym_sec.form.rowCount())
            if sym_sec.form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text() == "Fill"
        )
        fill_cmb.setCurrentIndex(fill_cmb.findData("hollow"))
        assert g.settings["series"][0]["style"]["marker_fill"] == "hollow"
        assert ed.scene.series[0].style["marker_fill"] == "hollow"

        img_hollow = plot.render_image(g, w.project, dpi=96)
        assert not img_hollow.isNull()

        # Switch to column and apply diagonal hatch pattern via Fill section
        ed.set_value(("series", 0, "kind"), "column", "Column kind")
        ed.properties.show_section("Fill")
        fill_sec = ed.properties.section("Fill")
        pat_cmb = next(
            fill_sec.form.itemAt(row, QFormLayout.ItemRole.FieldRole).widget()
            for row in range(fill_sec.form.rowCount())
            if fill_sec.form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text() == "Pattern"
        )
        pat_cmb.setCurrentIndex(pat_cmb.findData("diag_right"))
        assert g.settings["series"][0]["style"]["fill_pattern"] == "diag_right"
        assert ed.scene.series[0].style["fill_pattern"] == "diag_right"

        img_hatch = plot.render_image(g, w.project, dpi=96)
        assert not img_hatch.isNull()

        # Save / reload round-trip preserves marker_fill and fill_pattern
        save_path = tmp_path / "styles.xyp"
        assert w.save_project(save_path)
        reloaded = xypfile.load(save_path)
        rg = next(n for n in iter_nodes(reloaded.root) if n.id == g.id)
        assert rg.settings["series"][0]["style"]["marker_fill"] == "hollow"
        assert rg.settings["series"][0]["style"]["fill_pattern"] == "diag_right"
    finally:
        w.setWindowModified(False)
        w.close()


def test_frame_reset_size_and_minimap_drag(qapp):
    w, g, ed = _make_window(qapp, "B")
    try:
        ed.select(("frame",))
        props = ed.properties
        props.show_section("Frame")
        frame_sec = props.section("Frame")
        ed.set_value(("frame", "width_mm"), 120.0, "Shrink width")
        ed.set_value(("frame", "height_mm"), 90.0, "Shrink height")
        assert g.settings["frame"]["width_mm"] == 120.0

        reset_btn = next(b for b in frame_sec.findChildren(QPushButton) if b.text() == "Reset size")
        reset_btn.click()
        assert g.settings["frame"]["width_mm"] == st.DEFAULTS["frame"]["width_mm"]
        assert g.settings["frame"]["height_mm"] == st.DEFAULTS["frame"]["height_mm"]

        w.undo_stack.undo()
        assert g.settings["frame"]["width_mm"] == 120.0

        # Minimap drag moves frame within page bounds in 1 merged undo step
        props.show_section("Position")
        pos_sec = props.section("Position")
        minimap = pos_sec.findChild(_FrameMinimap)
        assert minimap is not None
        minimap.resize(220, 110)
        qapp.processEvents()

        old_left = st.get_path(g.settings, ("frame", "left_mm"), st.DEFAULTS["frame"]["left_mm"])
        old_top = st.get_path(g.settings, ("frame", "top_mm"), st.DEFAULTS["frame"]["top_mm"])
        _, _, _, _, _, _, _, _, frame_rect = minimap._geom()
        start = frame_rect.center().toPoint()
        end = (frame_rect.center() + QPointF(15.0, 10.0)).toPoint()

        undo_before = w.undo_stack.index()
        QTest.mousePress(minimap, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(minimap, (frame_rect.center() + QPointF(7.0, 5.0)).toPoint())
        QTest.mouseMove(minimap, end)
        QTest.mouseRelease(minimap, Qt.LeftButton, Qt.NoModifier, end)

        new_left = g.settings["frame"]["left_mm"]
        new_top = g.settings["frame"]["top_mm"]
        assert new_left > old_left and new_top > old_top
        assert w.undo_stack.index() == undo_before + 1

        w.undo_stack.undo()
        assert st.get_path(g.settings, ("frame", "left_mm"), st.DEFAULTS["frame"]["left_mm"]) == old_left
        assert st.get_path(g.settings, ("frame", "top_mm"), st.DEFAULTS["frame"]["top_mm"]) == old_top
    finally:
        w.setWindowModified(False)
        w.close()
