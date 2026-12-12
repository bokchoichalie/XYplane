"""Analyze > Materials > Elastic Modulus: units, the three methods, load-displacement input, and the refusals."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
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


def run(window, x="Strain", y="Stress", **params):
    src = analysis.sheet_source(window.book, window.sheet, [col(window, x), col(window, y)])
    return analysis.execute(window, "materials.modulus", src, {"x": col(window, x), "y": col(window, y)}, params)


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
    assert any(s.get("name", "").startswith("Fit modulus line") for s in g.settings["series"])
    record = g.settings["analyses"][0]
    assert record["op"] == "materials.modulus" and record["params"]["x1"] == 0.05
    path = tmp_path / "m.xyp"
    xypfile.save(window.project, path)
    again = xypfile.load(path)
    graph_again = next(n for n in again.root.children if isinstance(n, Graph))
    assert graph_again.settings["analyses"][0]["params"]["x2"] == 0.15
    window.undo_stack.undo()
    assert out.sheet not in window.book.sheets and not g.settings.get("analyses")
