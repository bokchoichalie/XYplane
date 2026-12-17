"""Analyze > Materials > Elastic Modulus: units, the three methods, load-displacement input, and the refusals."""

import importlib
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from xyplane import xypfile
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.ui import analysis, graph, sheet, theme
from xyplane.ui.analysis_core import AnalysisError
from xyplane.ui.mainwindow import MainWindow

# Strain in %, stress in MPa: 0.05, 0.10, 0.15 % at 100, 200, 300 MPa is 200 GPa, then yielding.
STRAIN = np.array([0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50])
STRESS = np.array([0.0, 100.0, 200.0, 300.0, 380.0, 420.0, 450.0])


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(qapp):
    book = Book("Book1", [Sheet("Sheet1", [
        Column("Strain", STRAIN, role="X", unit="%"), Column("Stress", STRESS, unit="MPa"),
        # The same test as a 50 mm gauge length and a 20 mm² section: displacement in mm, load in kN.
        Column("Disp", STRAIN / 100 * 50, role="X", unit="mm"), Column("Load", STRESS * 20 / 1000, unit="kN"),
        Column("Bare", STRESS)])])
    w = MainWindow(Project(Folder("Project", [book])))
    sheet.install(w)
    graph.install(w)
    analysis.install(w)
    w.show()
    w.book = book
    w.sheet = book.sheets[0]
    yield w
    w.setWindowModified(False)
    w.close()


def col(window, name):
    return next(c for c in window.sheet.columns if c.name == name)


def run(window, x="Strain", y="Stress", op="materials.modulus", **params):
    src = analysis.sheet_source(window.book, window.sheet, [col(window, x), col(window, y)])
    return analysis.execute(window, op, src, {"x": col(window, x), "y": col(window, y)}, params)


def item(out, name):
    keys = list(next(c for c in out.sheet.columns if c.name == "Item").values)
    return float(next(c for c in out.sheet.columns if c.name == "Value").values[keys.index(name)])


def test_fit_reads_the_column_units_and_gives_gpa(window):
    out = run(window, x1=0.05, x2=0.15)
    assert out.sheet.name == "Modulus1"
    assert item(out, "Modulus (GPa)") == pytest.approx(200.0)
    assert item(out, "R-Square") == pytest.approx(1.0) and item(out, "Points") == 3
    assert item(out, "From X") == pytest.approx(0.05) and item(out, "To X") == pytest.approx(0.15)
    line = col(window, "Stress_Modulus")
    assert "E = 200 GPa (Fit, X 0.05 to 0.15) of Stress" in line.comments
    lx = col(window, "Stress_ModulusX").values
    assert lx[0] == pytest.approx(0.05) and lx[-1] == pytest.approx(0.15)
    # The line is drawn in the units of the data: MPa against %.
    assert line.values[-1] == pytest.approx(300.0)


def test_result_note_follows_the_result_digits(window):
    from xyplane import prefs
    prefs.set_result_digits(3)
    run(window, x1=0.0512345, x2=0.15)
    assert "X 0.0512 to 0.15" in col(window, "Stress_Modulus").comments


def test_result_in_mpa(window):
    assert item(run(window, x1=0.05, x2=0.15, out_unit="MPa"), "Modulus (MPa)") == pytest.approx(200000.0)


def test_chord_and_tangent(window):
    chord = run(window, method="chord", x1=0.05, x2=0.25)
    assert item(chord, "Modulus (GPa)") == pytest.approx((400.0 - 100.0) / 0.20 * 100 / 1000)
    tangent = run(window, method="tangent", at=0.10, points=3)
    assert item(tangent, "Modulus (GPa)") == pytest.approx(200.0)


def test_load_displacement_with_area_and_gauge_length(window):
    out = run(window, "Disp", "Load", data="load", area=20.0, gauge=50.0, x1=0.025, x2=0.075)
    assert item(out, "Modulus (GPa)") == pytest.approx(200.0)


@pytest.mark.parametrize("params, message", [
    ({}, "Enter the X range"),
    ({"x1": 0.05}, "Enter the X range"),
    ({"method": "tangent"}, "tangent point"),
    ({"x1": 0.15, "x2": 0.05}, "below its end"),
])
def test_a_missing_or_bad_range_is_refused(window, params, message):
    count = window.undo_stack.count()
    with pytest.raises(AnalysisError, match=message):
        run(window, **params)
    assert window.undo_stack.count() == count and len(window.book.sheets) == 1


def test_a_column_without_unit_needs_a_unit_choice(window):
    with pytest.raises(AnalysisError, match="Bare has no stress unit"):
        run(window, y="Bare", x1=0.05, x2=0.15)
    out = run(window, y="Bare", x1=0.05, x2=0.15, stress_unit="MPa")
    assert item(out, "Modulus (GPa)") == pytest.approx(200.0)


def test_load_needs_area_and_gauge_length(window):
    with pytest.raises(AnalysisError, match="cross-section area"):
        run(window, "Disp", "Load", data="load", gauge=50.0, x1=0.025, x2=0.075)
    with pytest.raises(AnalysisError, match="gauge length"):
        run(window, "Disp", "Load", data="load", area=20.0, x1=0.025, x2=0.075)


def test_undo_removes_the_result_and_the_project_keeps_the_record(window, tmp_path):
    g = Graph("G", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "Strain", "y": "Stress",
                                "x_id": col(window, "Strain").id, "y_id": col(window, "Stress").id,
                                "kind": "line", "style": {}}]})
    window.project.root.children.append(g)
    src = analysis.graph_source(window.project, g)
    out = analysis.execute(window, "materials.modulus", src, params={"x1": 0.05, "x2": 0.15})
    assert len(g.settings["series"]) == 1
    assert any(s.get("name", "").startswith("Fit modulus line") for s in out.plot.settings["series"])
    record = g.settings["analyses"][0]
    assert record["op"] == "materials.modulus" and record["params"]["x1"] == 0.05
    path = tmp_path / "m.xyp"
    xypfile.save(window.project, path)
    again = xypfile.load(path)
    graph_again = next(n for n in again.root.children if isinstance(n, Graph))
    assert graph_again.settings["analyses"][0]["params"]["x2"] == 0.15
    window.undo_stack.undo()
    assert out.sheet not in window.book.sheets and not g.settings.get("analyses")


def test_offset_yield_in_the_units_of_the_data(window):
    out = run(window, op="materials.yield", x1=0.05, x2=0.15)
    # The 0.2 % offset line is 2000 (e - 0.2) MPa with e in %. It meets the curve between 0.30 and 0.50 %,
    # where the curve is 420 + 150 (e - 0.30).
    e = (0.2 * 2000 + 420 - 150 * 0.30) / (2000 - 150)
    assert item(out, "Strain at Yield (X units)") == pytest.approx(e)
    assert item(out, "Yield Strength (MPa)") == pytest.approx(2000 * (e - 0.2))
    assert item(out, "Modulus (GPa)") == pytest.approx(200.0)
    line = col(window, "Stress_Offset").values
    lx = col(window, "Stress_OffsetX").values
    assert lx[0] == pytest.approx(0.2) and line[0] == pytest.approx(0.0, abs=1e-9)
    assert lx[-1] == pytest.approx(e)
    with pytest.raises(AnalysisError, match="elastic range"):
        run(window, op="materials.yield")


def test_tensile_strength_and_toughness(window):
    out = run(window, op="materials.tensile", out_unit="GPa")
    assert item(out, "Tensile Strength (GPa)") == pytest.approx(0.45)
    assert item(out, "Strain at Tensile Strength (X units)") == pytest.approx(0.50)
    assert item(out, "Strain at Break (X units)") == pytest.approx(0.50)
    out = run(window, op="materials.toughness")
    # MPa times a strain ratio (% / 100) is MJ/m³.
    assert item(out, "Toughness (MJ/m³)") == pytest.approx(np.trapezoid(STRESS, STRAIN / 100))
    out = run(window, "Disp", "Load", op="materials.toughness", data="load", area=20.0, gauge=50.0)
    assert item(out, "Toughness (MJ/m³)") == pytest.approx(np.trapezoid(STRESS, STRAIN / 100))


def test_toughness_shades_the_area_under_the_curve_unless_turned_off(window):
    g = Graph("G", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "Strain", "y": "Stress",
                                "x_id": col(window, "Strain").id, "y_id": col(window, "Stress").id,
                                "kind": "line", "style": {}}]})
    window.project.root.children.append(g)
    src = analysis.graph_source(window.project, g)
    columns = len(window.sheet.columns)
    out = analysis.execute(window, "materials.toughness", src, params={"shade": False})
    assert out.plot is None and len(window.sheet.columns) == columns
    window.undo_stack.undo()
    out = analysis.execute(window, "materials.toughness", src)
    assert len(g.settings["series"]) == 1
    area = out.plot.settings["series"][-1]
    assert area["kind"] == "area" and area["name"] == "Toughness area of Stress"
    assert np.array_equal(col(window, "Stress_Area").values, STRESS)
    assert np.array_equal(col(window, "Stress_AreaX").values, STRAIN)
    window.undo_stack.undo()
    assert len(g.settings["series"]) == 1 and len(window.sheet.columns) == columns


def test_offset_yield_range_drags_on_the_graph(window):
    g = graph.create_graph(window, window.book, window.sheet, [col(window, "Strain"), col(window, "Stress")], "line")
    ed = window.open_item(g)
    ed.view.resize(800, 600)
    QApplication.processEvents()
    analysis.run_command(window, analysis.OPS["materials.yield"])
    assert marks(ed)["marks"] == [None, None]
    drag(ed.view, at_x(ed, 0.04), at_x(ed, 0.14))
    panel = window.analysis_panel
    assert float(panel.fields["x2"][1].text()) == pytest.approx(0.14, abs=0.002)
    assert any("x" in o for o in ed.overlays)


# The range on the graph

def modulus_on_graph(window):
    g = graph.create_graph(window, window.book, window.sheet, [col(window, "Strain"), col(window, "Stress")], "line")
    ed = window.open_item(g)
    ed.view.resize(800, 600)
    QApplication.processEvents()
    rec = analysis.run_command(window, analysis.OPS["materials.modulus"])
    return ed, rec


def marks(ed):
    return next(o for o in ed.overlays if "marks" in o)


def at_x(ed, x):
    """The widget point over X value `x`, halfway down the frame."""
    from xyplane.plot.render import overlay_axes
    x_axis, _, frame = overlay_axes(ed.scene, marks(ed))
    return ed.view.to_widget(QPointF(float(x_axis.pos(np.array([x]))[0]), frame.center().y())).toPoint()


def hover(view, pt, buttons=Qt.NoButton):
    """A mouse move sent to the view itself: after other tests QTest.mouseMove can lose it."""
    QApplication.sendEvent(view, QMouseEvent(QEvent.MouseMove, QPointF(pt), view.mapToGlobal(QPointF(pt)),
                                             Qt.NoButton, buttons, Qt.NoModifier))


def drag(view, a, b):
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, a)
    for t in (0.5, 1.0):
        hover(view, a + (b - a) * t, Qt.LeftButton)
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, b)


def test_drag_across_the_graph_sets_the_range_and_a_line_moves_it(window):
    ed, rec = modulus_on_graph(window)
    panel = window.analysis_panel
    assert marks(ed)["marks"] == [None, None] and marks(ed)["input_series"] == 0
    assert not any("x" in o for o in ed.overlays)
    drag(ed.view, at_x(ed, 0.05), at_x(ed, 0.15))
    x1, x2 = (float(panel.fields[k][1].text()) for k in ("x1", "x2"))
    assert x1 == pytest.approx(0.05, abs=0.002) and x2 == pytest.approx(0.15, abs=0.002)
    assert marks(ed)["marks"] == [x1, x2]
    # The form calculates at once, so the modulus line shows as a preview.
    assert any("x" in o for o in ed.overlays)
    before = window.undo_stack.count()
    hover(ed.view, at_x(ed, x2))
    assert ed.view.cursor().shape() == Qt.SizeHorCursor
    drag(ed.view, at_x(ed, x2), at_x(ed, 0.20))
    assert float(panel.fields["x2"][1].text()) == pytest.approx(0.20, abs=0.002)
    assert float(panel.fields["x1"][1].text()) == x1
    # Every edit of the form merges into one undo step, as typing does.
    assert window.undo_stack.count() == before
    window.undo_stack.undo()
    assert panel.record()["params"]["x1"] is None


def test_a_click_sets_the_tangent_point_and_a_plain_click_still_selects(window):
    ed, rec = modulus_on_graph(window)
    panel = window.analysis_panel
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, at_x(ed, 0.10))
    assert panel.fields["x1"][1].text() == "" and ed.target is not None
    panel.fields["method"][1].setCurrentIndex(panel.fields["method"][1].findData("tangent"))
    assert marks(ed)["marks"] == [None]
    QTest.mouseClick(ed.view, Qt.LeftButton, Qt.NoModifier, at_x(ed, 0.10))
    assert float(panel.fields["at"][1].text()) == pytest.approx(0.10, abs=0.002)


@pytest.mark.parametrize("op_id", ["reduce.even", "reduce.group"])
def test_a_blank_data_range_sits_at_the_data_ends_and_a_drag_fills_only_that_field(window, op_id):
    g = graph.create_graph(window, window.book, window.sheet, [col(window, "Strain"), col(window, "Stress")], "line")
    ed = window.open_item(g)
    ed.view.resize(800, 600)
    QApplication.processEvents()
    analysis.run_command(window, analysis.OPS[op_id])
    panel = window.analysis_panel
    if op_id == "reduce.even":
        assert not any("marks" in o for o in ed.overlays)
        panel.fields["range"][1].setCurrentIndex(panel.fields["range"][1].findData("part"))
    assert marks(ed)["marks"] == [0.0, 0.5]
    # A blank range is the whole data, so no drag across the graph is waiting: a click still selects.
    assert ed.view._mark_grab(QPointF(at_x(ed, 0.25))) is None
    drag(ed.view, at_x(ed, 0.5), at_x(ed, 0.3))
    assert panel.fields["start"][1].text() == ""
    assert float(panel.fields["end"][1].text()) == pytest.approx(0.3, abs=0.002)
    assert marks(ed)["marks"][0] == 0.0


def test_evenly_spaced_keeps_original_points_by_default(window):
    x = np.r_[0, 0, 0, 0.5, 1, 2, 5, 30, 80, 120, 200, 300, 450, 600.0]
    y = np.r_[0, 4, 8, 15, 20, 23, 25, 25, 27, 28, 31, 34, 39, 44.0]
    window.sheet.columns += [Column("T", x, role="X"), Column("S", y)]
    g = graph.create_graph(window, window.book, window.sheet, [col(window, "T"), col(window, "S")], "scatter")
    ed = window.open_item(g)
    analysis.run_command(window, analysis.OPS["reduce.even"])
    panel = window.analysis_panel
    assert panel.fields["subgroup"][1].currentData() == "keep"
    assert not panel.fields["keep"][1].isHidden() and panel.fields["method"][1].isHidden()
    panel.fields["keep"][1].setValue(5)
    shown = next(o for o in ed.overlays if "y" in o)
    assert len(shown["x"]) == 5
    # Nothing is averaged: every point shown is a row of the data.
    assert all(np.any((x == a) & (y == b)) for a, b in zip(shown["x"], shown["y"]))


def test_evenly_spaced_over_all_data_previews_the_chosen_number_of_points(window):
    x = np.linspace(0, 10, 100)
    window.sheet.columns += [Column("T", x, role="X"), Column("S", np.sin(x))]
    g = graph.create_graph(window, window.book, window.sheet, [col(window, "T"), col(window, "S")], "scatter")
    ed = window.open_item(g)
    analysis.run_command(window, analysis.OPS["reduce.even"])
    panel = window.analysis_panel
    panel.fields["subgroup"][1].setCurrentIndex(panel.fields["subgroup"][1].findData("bins"))

    def preview():
        return next(o for o in ed.overlays if "y" in o)
    for n in (20, 7):
        panel.fields["bins"][1].setValue(n)
        assert len(preview()["x"]) == n and preview()["like_input"] is True
    assert not panel.fields["start"][1].isVisibleTo(panel) and not any("marks" in o for o in ed.overlays)
    # Each digit typed updates the preview; the text is not reformatted while typing.
    box = panel.fields["bins"][1].edit
    box.clear()
    QTest.keyClicks(box, "2")
    assert len(preview()["x"]) == 2 and box.text() == "2"
    QTest.keyClicks(box, "5")
    assert len(preview()["x"]) == 25
    # The reduced points are drawn in the style of the scatter series, not as a red curve.
    image = ed.view.grab().toImage()
    red = sum(1 for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)
              if (c := image.pixelColor(x, y)).red() > 200 and c.green() < 90 and c.blue() < 90)
    assert red == 0
    # The result replaces the original: All data hides the whole series, a range only the points inside it.
    render = importlib.import_module("xyplane.plot.render")
    scene = ed.scene
    # Show original (on at first) keeps the series, faded; off, the result replaces it.
    assert preview()["show_original"] is True and render._replacing(scene, ed.overlays) == {}
    undo_count = window.undo_stack.count()
    panel.original_box.setChecked(False)
    assert window.undo_stack.count() == undo_count and "original" not in panel.record()["params"]
    assert "range_x" not in preview() and render._replacing(scene, ed.overlays) == {0: None}
    assert render._without(scene.series_by_index(0), None) is None
    panel.fields["range"][1].setCurrentIndex(panel.fields["range"][1].findData("part"))
    marks(ed)["on_move"]([2.0, 8.0])
    assert preview()["range_x"] == [2.0, 8.0]
    ss = scene.series_by_index(0)
    kept = render._without(ss, render._replacing(scene, ed.overlays)[0])
    shown = np.isfinite(kept.px)
    assert shown.sum() == np.sum((x < 2.0) | (x > 8.0))


def needed(panel, key):
    return panel.fields[key][1]


def test_blank_fields_the_analysis_needs_glow_orange_until_filled(window):
    ed, rec = modulus_on_graph(window)
    panel = window.analysis_panel
    assert panel.needed_fields() == ["x1", "x2"]
    x1 = needed(panel, "x1")
    # The setup starts at Input; the needed fields of Method glow when that step comes.
    assert panel.chips.current_label() == "Input" and x1.needed and not x1.pulsing()
    assert panel.next_step()
    assert x1.needed and x1.pulsing() and x1.isVisibleTo(panel) and x1.placeholderText() == "Required"
    # Next stays on a step whose needed fields are blank, and makes them glow again.
    x1._stop_pulse()
    assert not panel.next_step() and panel.chips.current_label() == "Method" and x1.pulsing()
    assert not needed(panel, "at").needed
    panel.fields["method"][1].setCurrentIndex(panel.fields["method"][1].findData("tangent"))
    assert panel.needed_fields() == ["at"] and needed(panel, "at").needed and not needed(panel, "x1").needed
    panel.fields["method"][1].setCurrentIndex(panel.fields["method"][1].findData("fit"))
    drag(ed.view, at_x(ed, 0.05), at_x(ed, 0.15))
    assert panel.needed_fields() == [] and not needed(panel, "x1").needed and not needed(panel, "x2").needed
    needed(panel, "x2").setText("")
    assert panel.needed_fields() == ["x2"]
    # Apply with a blank needed field fails and makes the field glow again.
    needed(panel, "x2")._stop_pulse()
    assert panel.apply() is None
    assert needed(panel, "x2").needed and needed(panel, "x2").pulsing()


def test_load_data_needs_area_and_gauge_length(window):
    ed, rec = modulus_on_graph(window)
    panel = window.analysis_panel
    data = panel.fields["data"][1]
    data.setCurrentIndex(data.findData("load"))
    assert set(panel.needed_fields()) == {"x1", "x2", "area", "gauge"}
    needed(panel, "area").setText("20")
    assert "area" not in panel.needed_fields() and "gauge" in panel.needed_fields()


def test_one_of_two_fields_is_enough(window, qapp):
    from xyplane.ui.analysis_panel import AnalysisPanel
    from xyplane.ui.analysis_ops import OPS
    fields = {f.key: f for f in OPS["stats.dist"].fields}
    assert fields["x"].need == fields["p"].need != ""
    window.open_item(window.book)
    panel = window.analysis_panel
    analysis.run_command(window, OPS["stats.dist"])
    assert isinstance(panel, AnalysisPanel) and panel.needed_fields() == []
    needed(panel, "x").setText("")
    panel._on_edit()
    assert panel.needed_fields() == ["x", "p"]
    needed(panel, "p").setText("0.5")
    panel._on_edit()
    assert panel.needed_fields() == []


def test_the_glow_fades_to_a_still_mark(qapp):
    from xyplane.ui import kit
    field = kit.TextField()
    field.pulse()
    assert not field.pulsing()
    field.set_needed(True)
    field.pulse()
    field._set_glow(1 / (2 * kit.NEEDED_PULSES))
    assert field.glow == pytest.approx(1.0) and field.pulsing()
    field._pulse.setCurrentTime(kit.NEEDED_PULSE_MS)
    assert not field.pulsing() and field.glow == 0.0 and field.needed
    field.set_needed(False)
    assert not field.needed


def test_marks_move_only_with_the_pointer_tool(window):
    ed, rec = modulus_on_graph(window)
    ed.set_tool("zoom")
    assert ed.view._mark_grab(QPointF(at_x(ed, 0.10))) is None
    ed.set_tool("pointer")
    assert ed.view._mark_grab(QPointF(at_x(ed, 0.10)))[0] == "mark_new"
    # The legend keeps its own drag while the range is empty.
    legend = ed.view.to_widget(ed.scene.legend.rect.center())
    assert ed.view._mark_grab(legend) is None
