import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import copy

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from xyplane.calc import analysis as calc_analysis
from xyplane.calc import hypotest, regress, signals
from xyplane.model import Book, Column, Folder, Graph, Note, Project, Sheet
from xyplane.plot.data import ColumnIndex, resolve_series
from xyplane import xypfile
from xyplane.ui import analysis, analysis_samples, graph, sheet, theme
from xyplane.ui import analysis_panel as analysis_panel_mod
from xyplane.ui import board as board_ui
from xyplane.ui.kit import SEMIBOLD
from xyplane.ui.mainwindow import MainWindow, iter_nodes

X = np.arange(1.0, 11.0)
Y = 3.0 * X + 2.0 + np.array([0.1, -0.2, 0.15, -0.05, 0.2, -0.1, 0.05, -0.15, 0.1, -0.05])
Y2 = np.array([4.1, 5.0, 6.2, 7.9, 8.1, 9.7, 11.2, 12.0, 12.8, 14.5])
DECAY = 5.0 * np.exp(-X / 4.0) + 1.0


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(qapp):
    book = Book("Book1", [Sheet("Sheet1", [
        Column("A", X, role="X"), Column("B", Y), Column("C", Y2), Column("D", DECAY),
        Column("G", np.array(["a", "b"] * 5), role="Label")])])
    folder = Folder("Folder 1", [book])
    w = MainWindow(Project(Folder("Project", [folder])))
    sheet.install(w)
    graph.install(w)
    analysis.install(w)
    w.show()
    w.folder = folder
    w.book = book
    w.sheet = book.sheets[0]
    yield w
    w.setWindowModified(False)
    w.close()


def source(window, *names):
    sh = window.sheet
    return analysis.sheet_source(window.book, sh, [c for c in sh.columns if c.name in names])


def column(sh, name):
    return next(c for c in sh.columns if c.name == name)


def value_of(sh, key_column, key, value_column):
    keys = list(column(sh, key_column).values)
    return float(column(sh, value_column).values[keys.index(key)])


def test_install_fills_menus(window):
    actions = window.menu("Analyze").actions()
    assert actions[0].text() == "Browse Analyses…" and actions[1].isSeparator()
    assert window.menu("Statistics").actions()[0].text() == "Browse Analyses…"
    analyze = {a.text(): [i.text() for i in a.menu().actions()] for a in actions if a.menu() is not None}
    assert list(analyze) == ["Recent", "Fitting", "Signal", "Calculus", "Peaks", "Curves", "Data Reduction",
                             "Materials"]
    assert analyze["Materials"] == ["Elastic Modulus…", "Offset Yield Strength…", "Tensile Strength…", "Toughness…"]
    assert analyze["Fitting"] == ["Linear Fit\u2026", "Polynomial Fit\u2026", "Nonlinear Fit\u2026", "User Function Fit\u2026",
                                  "Multiple Regression\u2026", "Global Fit\u2026", "Simulate Curve\u2026"]
    assert analyze["Signal"][:3] == ["Smooth\u2026", "FFT\u2026", "IFFT\u2026"] and "Envelope\u2026" in analyze["Signal"]
    assert analyze["Calculus"][-1] == "Polygon Area\u2026" and "FWHM\u2026" in analyze["Peaks"]
    assert analyze["Data Reduction"] == ["By Group\u2026", "Evenly Spaced\u2026", "Duplicate X\u2026"]
    assert "Trace Interpolation\u2026" in analyze["Curves"] and "3D Interpolation\u2026" in analyze["Curves"]
    stat = {a.text(): [i.text() for i in a.menu().actions()] for a in window.menu("Statistics").actions()
            if a.menu() is not None}
    assert list(stat) == ["Recent", "Descriptive", "Tests", "ANOVA", "Multivariate"]
    assert stat["Multivariate"] == ["Principal Component Analysis…", "Hierarchical Clustering…",
                                    "K-Means Clustering…", "Discriminant Analysis…", "PLS Regression…",
                                    "Correlation Matrix…"]
    assert "2D Frequency\u2026" in stat["Descriptive"] and "Distribution\u2026" in stat["Descriptive"]
    assert "Correlation Coefficient\u2026" in stat["Tests"]
    assert "Grubbs Test\u2026" in stat["Tests"] and "Two-Way ANOVA\u2026" in stat["ANOVA"]
    doe_menu = {a.text(): [i.text() for i in a.menu().actions()] for a in window.menu("DOE").actions()}
    assert list(doe_menu) == ["Recent", "Create Design", "Modify Design", "Analyze", "Plots", "Optimize"]
    assert doe_menu["Create Design"] == ["Full Factorial…", "Fractional Factorial…", "Taguchi Array…",
                                         "Central Composite…", "Box–Behnken…"]
    assert doe_menu["Modify Design"] == ["Add Center Points…", "Randomize Run Order"]
    assert doe_menu["Analyze"] == ["Factorial…", "Taguchi…", "Response Surface…"]
    assert doe_menu["Plots"] == ["Main Effects…", "Interaction…", "Effects Pareto…",
                                 "Response Surface Grid…"]
    assert doe_menu["Optimize"] == ["Optimum Settings…", "Desirability…"]
    rel_menu = {a.text(): [i.text() for i in a.menu().actions()] if a.menu() else None
                for a in window.menu("Reliability").actions()}
    assert list(rel_menu) == ["Recent", "Life Data", "Probability Plot…",
                              "Reliability and Hazard Plots…", "Accelerated Life…", "Fatigue",
                              "Degradation Analysis…", "Reliability Growth…", "System Reliability…"]
    assert rel_menu["Life Data"] == ["Weibull Analysis…", "Distribution Comparison…"]
    assert len(rel_menu["Fatigue"]) == 3
    assert not any("Not available" in a.text() for m in ("DOE", "Reliability") for a in window.menu(m).actions())


def test_commands_need_a_sheet_or_graph(window):
    cmd = window.commands.get("analysis.fit.linear")
    assert not cmd.is_enabled()
    window.open_item(window.book)
    assert cmd.is_enabled()


def test_linear_fit_writes_result_sheet_and_curve(window):
    out = analysis.execute(window, "fit.linear", source(window, "A", "B"))
    slope, intercept = np.polyfit(X, Y, 1)
    assert out.sheet.name == "FitLin1"
    assert window.book.sheets[-1] is out.sheet
    assert value_of(out.sheet, "Parameter", "Slope", "Value") == pytest.approx(slope)
    assert value_of(out.sheet, "Parameter", "Intercept", "Value") == pytest.approx(intercept)
    assert value_of(out.sheet, "Statistic", "R-Square (COD)", "Result") > 0.99
    xc, yc = column(window.sheet, "B_FitX"), column(window.sheet, "B_Fit")
    assert len(xc.values) == 200 and xc.role == "X" and yc.role == "Y"
    assert yc.values[0] == pytest.approx(slope * xc.values[0] + intercept)
    assert analysis.execute(window, "fit.linear", source(window, "A", "B")).sheet.name == "FitLin2"


def test_fixed_intercept(window):
    out = analysis.execute(window, "fit.linear", source(window, "A", "B"), params={"fix_intercept": 2.0})
    assert value_of(out.sheet, "Parameter", "Intercept", "Value") == 2.0


def test_curve_in_new_sheet(window):
    out = analysis.execute(window, "calc.diff", source(window, "A", "B"), place="sheet", sheet_name="Slope")
    assert out.sheet.name == "Slope"
    assert [c.name for c in out.sheet.columns] == ["A", "B_Diff"]
    assert [c.name for c in window.sheet.columns] == ["A", "B", "C", "D", "G"]


def test_descriptive_statistics(window):
    out = analysis.execute(window, "stats.describe", source(window, "B", "C"))
    assert out.sheet.name == "DescStats1"
    assert value_of(out.sheet, "Column", "B", "Mean") == pytest.approx(Y.mean())
    assert value_of(out.sheet, "Column", "C", "Standard Deviation") == pytest.approx(Y2.std(ddof=1))
    assert value_of(out.sheet, "Column", "B", "N Total") == 10


def test_quantities_follow_the_parameter(window):
    out = analysis.execute(window, "stats.describe", source(window, "B"), params={"quantities": ["mean", "max"]})
    assert [c.name for c in out.sheet.columns] == ["Column", "Mean", "Maximum"]


def test_t_tests_match_calc(window):
    b, c = column(window.sheet, "B"), column(window.sheet, "C")
    out = analysis.execute(window, "stats.t2", source(window, "B", "C"))
    expect = hypotest.two_sample(Y, Y2, "B", "C")["tests"]
    assert list(column(out.sheet, "p-value").values[:2]) == pytest.approx([t["p"] for t in expect])
    assert list(column(out.sheet, "t Value").values[:2]) == pytest.approx([t["t"] for t in expect])
    out = analysis.execute(window, "stats.t1", source(window, "B"), params={"mu": 5.0, "alt": "upper"})
    assert column(out.sheet, "p-value").values[0] == pytest.approx(hypotest.one_sample(Y, "B", 5.0, "upper")["tests"][0]["p"])
    out = analysis.execute(window, "stats.paired", source(window, "B", "C"), {"a": b, "b": c})
    assert column(out.sheet, "p-value").values[0] == pytest.approx(hypotest.paired(Y, Y2, "B", "C")["tests"][0]["p"])


def test_one_way_anova_and_outlier_tests(window):
    out = analysis.execute(window, "stats.anova1", source(window, "B", "C"))
    expect = hypotest.one_way_anova([("B", Y), ("C", Y2)])
    assert value_of(out.sheet, "Source", "Model", "p-value") == pytest.approx(expect["table"][0]["p"])
    assert "Tukey Pair" in [c.name for c in out.sheet.columns]
    window.sheet.columns[2].values = np.array([4.0, 4.1, 4.2, 3.9, 4.0, 9.5, 4.1, 4.0])
    out = analysis.execute(window, "stats.qtest", source(window, "C"))
    assert value_of(out.sheet, "Item", "Outlier Value", "Value") == 9.5
    assert column(out.sheet, "Result").values[0] == "Outlier"


def test_two_way_anova_with_text_factors(window):
    sh = window.sheet
    sh.columns.append(Column("H", np.array(["u", "u", "v", "v"] * 2 + ["u", "v"]), role="Label"))
    out = analysis.execute(window, "stats.anova2", source(window, "B"), {"y": column(sh, "B"), "fa": column(sh, "G"),
                                                                       "fb": column(sh, "H")})
    assert column(out.sheet, "Source").values[0] == "G"
    assert 0 <= value_of(out.sheet, "Source", "G", "p-value") <= 1


def test_differentiate_adds_a_column(window):
    out = analysis.execute(window, "calc.diff", source(window, "A", "B"))
    assert len(out.columns) == 1 and out.sheet is None
    d = column(window.sheet, "B_Diff")
    assert list(d.values) == pytest.approx(calc_analysis.differentiate(X, Y))
    assert d.comments == "1st derivative of B"
    again = analysis.execute(window, "calc.diff", source(window, "A", "B"), params={"order": 2})
    assert again.columns[0].name == "B_Diff2"


def test_smooth_note_names_the_method(window):
    analysis.execute(window, "signal.smooth", source(window, "A", "B"))
    assert column(window.sheet, "B_Smooth").comments == "5 pts SG smooth of B"


def test_graph_source_makes_a_result_graph_and_leaves_the_graph_alone(window):
    sh = window.sheet
    g = graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line+symbol")
    assert len(g.settings["series"]) == 1
    src = analysis.source_from_window(window)
    assert src.graph is g and src.y is column(sh, "D") and src.x is column(sh, "A")
    out = analysis.execute(window, "fit.nl", src, params={"model": "ExpDec1"})
    assert len(g.settings["series"]) == 1
    child = out.plot
    assert child is analysis.result_graph(window.project, g.settings["analyses"][0])
    assert child.name.startswith(f"{g.name} · ") and window.parent_folder(child) is window.parent_folder(g)
    series = child.settings["series"]
    assert len(series) == 2 and series[0] == g.settings["series"][0] and out.series == series[1:]
    assert "analyses" not in child.settings
    fit = resolve_series(ColumnIndex(window.project), series[1])
    assert fit.ycol is column(sh, "D_Fit") and fit.xcol is column(sh, "D_FitX")
    assert fit.y.max() == pytest.approx(DECAY.max(), rel=0.05)
    names = [name for name, _ in window.open_item(child).targets()]
    assert any("Series 2" in n for n in names)
    assert value_of(out.sheet, "Parameter", "t1", "Value") == pytest.approx(4.0, rel=1e-3)


def test_same_x_curve_series_uses_the_input_x(window):
    sh = window.sheet
    graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "B")], "line")
    out = analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    s = out.plot.settings["series"][1]
    assert s["x_id"] == column(sh, "A").id and s["y"] == "B_Smooth"


def test_undo_and_redo_restore_book_and_graph(window):
    sh = window.sheet
    g = graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line")
    stack = window.undo_stack
    count = stack.count()
    out = analysis.execute(window, "fit.nl", analysis.source_from_window(window), params={"model": "ExpDec1"})
    child = out.plot
    assert len(window.book.sheets) == 2 and len(sh.columns) == 7 and len(g.settings["series"]) == 1
    assert child in list(iter_nodes(window.project.root)) and stack.count() == count + 1
    stack.undo()
    assert [s.name for s in window.book.sheets] == ["Sheet1"]
    assert [c.name for c in sh.columns] == ["A", "B", "C", "D", "G"]
    assert child not in list(iter_nodes(window.project.root)) and "analyses" not in g.settings
    stack.redo()
    assert [s.name for s in window.book.sheets] == ["Sheet1", f"{g.name} · Nonlinear Fit 1"]
    assert len(sh.columns) == 7 and len(g.settings["series"]) == 1
    assert child in list(iter_nodes(window.project.root)) and len(child.settings["series"]) == 2


def test_open_sheet_editor_follows_the_result(window):
    editor = window.open_item(window.book)
    out = analysis.execute(window, "stats.describe", analysis.source_from_window(window))
    assert editor.sheet is out.sheet
    assert editor.tabs.count() == 2
    window.undo_stack.undo()
    assert editor.tabs.count() == 1 and editor.sheet is window.sheet


def test_failure_changes_nothing(window):
    before = window.undo_stack.count()
    with pytest.raises(ValueError):
        analysis.execute(window, "fit.user", source(window, "A", "B"), params={"expr": "a*y", "params": "a"})
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "stats.describe", source(window, "G"), {"cols": [column(window.sheet, "G")]})
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "calc.diff", source(window, "A", "B"), params={"nope": 1})
    assert window.undo_stack.count() == before and len(window.book.sheets) == 1
    assert len(window.sheet.columns) == 5


# The ANALYSIS panel

def row_text(panel, row):
    """'name  ·  state' of one analysis of the Analysis box."""
    return panel.picker.itemData(row, Qt.AccessibleTextRole)


def decay_graph(window):
    sh = window.sheet
    return graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line")


def test_menu_command_adds_a_preview_and_opens_the_panel(window):
    g = decay_graph(window)
    panel = window.analysis_panel
    assert not window.analysis_expanded
    assert panel.hint.text() == "No analyses yet. Use the Analyze or Statistics menu." and not panel.hint.isHidden()
    rec = analysis.run_command(window, analysis.OPS["fit.nl"])
    assert window.analysis_expanded and window._analysis.widget is panel
    assert panel.owner is g and panel.current == rec["id"] and panel.hint.isHidden()
    assert row_text(panel, 0) == "Nonlinear Fit 1  \u00b7  Preview"
    assert len(window.book.sheets) == 1 and len(g.settings["series"]) == 1
    assert set(panel.inputs) == {"x", "y"} and set(panel.fields) == {"model", "npts"}
    assert rec["inputs"] == {"x": column(window.sheet, "A").id, "y": column(window.sheet, "D").id}
    assert window.commands.get("analysis.fit.nl").is_enabled()


def test_apply_writes_and_revert_restores_the_applied_form(window):
    g = decay_graph(window)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    npts = panel.fields["npts"][1]
    npts.setValue(7)
    assert panel.record()["params"]["npts"] == 7
    panel.revert()
    assert panel.fields["npts"][1].value() == 5 and panel.status(panel.record()) == "Preview"
    panel.fields["npts"][1].setValue(9)
    out = panel.apply()
    rec = panel.record()
    sh = window.sheet
    assert panel.status(rec) == "Applied" and row_text(panel, 0).endswith("Applied")
    assert column(sh, "D_Smooth").comments == "9 pts SG smooth of D"
    child = analysis.result_graph(window.project, rec)
    assert len(g.settings["series"]) == 1 and out.series == child.settings["series"][1:]
    assert window.current_editor().graph is g
    child.settings["series"][1]["style"] = {"linewidth": 4.0, "color": "#123456"}
    assert not panel.place.isEnabled()
    panel.fields["npts"][1].setValue(7)
    assert panel.status(panel.record()) == "Changed"
    panel.revert()
    assert panel.fields["npts"][1].value() == 9 and panel.status(panel.record()) == "Applied"
    smooth_id = column(sh, "D_Smooth").id
    panel.fields["npts"][1].setValue(7)
    panel.apply()
    assert column(sh, "D_Smooth").id == smooth_id and column(sh, "D_Smooth").comments == "7 pts SG smooth of D"
    assert len(g.settings["series"]) == 1 and len(sh.columns) == 6
    # Applying again updates the same result graph and keeps the style given to it there.
    assert analysis.result_graph(window.project, panel.record()) is child and len(child.settings["series"]) == 2
    assert child.settings["series"][1]["style"]["color"] == "#123456"
    assert list(column(sh, "D_Smooth").values) == pytest.approx(calc_analysis.smooth(X, DECAY, "sg", 7, 2, "none", False, 50.0))
    window.undo_stack.undo()
    assert column(sh, "D_Smooth").comments == "9 pts SG smooth of D"
    assert panel.record()["applied"]["params"]["npts"] == 9 and panel.status(panel.record()) == "Changed"


def test_apply_error_stays_in_the_panel(window):
    decay_graph(window)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["fit.poly"])
    panel.fields["order"][1].setValue(9)
    before = window.undo_stack.count()
    assert panel.apply() is None
    assert "points" in panel.error.text().lower() or panel.error.text()
    assert window.undo_stack.count() == before and len(window.sheet.columns) == 5
    assert panel.status(panel.record()) == "Preview"


def smooth_of(sh, name):
    return calc_analysis.smooth(X, column(sh, name).values, "sg", 5, 2, "none", False, 50.0)


def test_input_edit_recalculates_the_result_in_one_undo_step(window):
    g = decay_graph(window)
    sh = window.sheet
    stack = window.undo_stack
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    rec = g.settings["analyses"][0]
    assert analysis.status_of(window.project, rec) == "Applied" and rec["outputs"]["target"] == sh.id
    old = column(sh, "D_Smooth").values.copy()
    smooth_id = column(sh, "D_Smooth").id
    editor = window.open_item(window.book)
    count = stack.count()
    editor.edit_cells([(sheet.HEADER_ROWS + 2, 3, "9.5")])
    rec = g.settings["analyses"][0]
    assert stack.count() == count + 1 and analysis.status_of(window.project, rec) == "Applied"
    new = column(sh, "D_Smooth").values.copy()
    assert column(sh, "D_Smooth").id == smooth_id and not np.allclose(new, old)
    assert list(new) == pytest.approx(smooth_of(sh, "D"))
    assert len(g.settings["series"]) == 1
    assert len(analysis.result_graph(window.project, rec).settings["series"]) == 2
    stack.undo()
    assert stack.index() == count
    assert column(sh, "D").values[2] == pytest.approx(DECAY[2])
    assert list(column(sh, "D_Smooth").values) == pytest.approx(old)
    assert analysis.status_of(window.project, g.settings["analyses"][0]) == "Applied" and stack.count() == count + 1
    stack.redo()
    assert column(sh, "D").values[2] == pytest.approx(9.5)
    assert list(column(sh, "D_Smooth").values) == pytest.approx(new)
    assert analysis.status_of(window.project, g.settings["analyses"][0]) == "Applied" and stack.count() == count + 1


def test_unapplied_form_edit_does_not_recalculate(window):
    g = decay_graph(window)
    sh = window.sheet
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    panel = window.analysis_panel
    old = column(sh, "D_Smooth").values.copy()
    panel.fields["npts"][1].setValue(9)
    assert panel.status(panel.record()) == "Changed"
    editor = window.open_item(window.book)
    editor.edit_cells([(sheet.HEADER_ROWS + 2, 3, "9.5")])
    assert list(column(sh, "D_Smooth").values) == pytest.approx(old)
    window.open_item(g)
    assert panel.status(panel.record()) == "Changed"


def test_failed_recalculation_marks_error_and_keeps_the_result(window):
    g = decay_graph(window)
    sh = window.sheet
    stack = window.undo_stack
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    old = column(sh, "D_Smooth").values.copy()
    editor = window.open_item(window.book)
    count = stack.count()
    editor.edit_cells([(sheet.HEADER_ROWS + 1, 3, "abc")])
    assert stack.count() == count + 1
    rec = g.settings["analyses"][0]
    assert not column(sh, "D").is_numeric
    assert analysis.status_of(window.project, rec) == "Error" and "numeric" in rec["error"]["message"]
    assert list(column(sh, "D_Smooth").values) == pytest.approx(old)
    window.open_item(g)
    assert "numeric" in window.analysis_panel.error.text()
    stack.undo()
    assert column(sh, "D").is_numeric and analysis.status_of(window.project, g.settings["analyses"][0]) == "Applied"
    stack.redo()
    assert analysis.status_of(window.project, g.settings["analyses"][0]) == "Error"


def test_chained_analyses_follow_once_and_a_cycle_stops(window):
    sh = window.sheet
    stack = window.undo_stack
    first = analysis.execute(window, "signal.smooth", source(window, "A", "D"))
    a_col = first.columns[0]
    second = analysis.execute(window, "signal.smooth", analysis.sheet_source(window.book, sh, [column(sh, "A"), a_col]))
    b_col = second.columns[0]
    first_rec, second_rec = window.book.meta["analyses"]
    assert a_col.name == "D_Smooth" and second_rec["inputs"]["y"] == a_col.id
    editor = window.open_item(window.book)
    count = stack.count()
    editor.edit_cells([(sheet.HEADER_ROWS + 2, 3, "9.5")])
    assert stack.count() == count + 1
    assert list(a_col.values) == pytest.approx(smooth_of(sh, "D"))
    assert list(b_col.values) == pytest.approx(calc_analysis.smooth(X, a_col.values, "sg", 5, 2, "none", False, 50.0))
    assert [analysis.status_of(window.project, r) for r in window.book.meta["analyses"]] == ["Applied", "Applied"]
    # Close the loop: the first analysis now reads the result of the second.
    first_rec, second_rec = window.book.meta["analyses"]
    for r in (first_rec, first_rec["applied"]):
        r["inputs"]["y"] = b_col.id
    editor.edit_cells([(sheet.HEADER_ROWS + 3, 3, "7.5")])
    first_rec, second_rec = window.book.meta["analyses"]
    assert analysis.status_of(window.project, first_rec) == "Error" and "own result" in first_rec["error"]["message"]
    count = stack.count()
    editor.edit_cells([(sheet.HEADER_ROWS + 4, 3, "6.5")])
    assert stack.count() == count + 1
    # The undo step is one macro, and no later command runs the loop again.
    stack.undo()
    assert stack.index() == count
    assert column(sh, "D").values[4] == pytest.approx(DECAY[4])


def test_stale_record_does_not_touch_other_commands(window):
    sh = window.sheet
    stack = window.undo_stack
    analysis.execute(window, "signal.smooth", source(window, "A", "D"))
    column(sh, "D").values = DECAY * 2.0
    rec = window.book.meta["analyses"][0]
    assert analysis.status_of(window.project, rec) == "Changed"
    other = Book("Other", [Sheet("S", [Column("P", np.arange(4.0))])])
    window.add_nodes(None, [other])
    board_ui.install(window)
    board = window.new_item("board")
    ed = window.open_item(board)
    steps = [
        lambda: graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line"),
        lambda: window.push_add_nodes([Note("N")], "Add note"),
        lambda: ed.edit("Board edit", lambda s: s.__setitem__("zz", 1)),
        lambda: window.open_item(other).edit_cells([(sheet.HEADER_ROWS + 1, 0, "9")]),
    ]
    for step in steps:
        count, nodes = stack.count(), len(window.folder.children)
        step()
        assert stack.count() == count + 1
        added = len(window.folder.children)
        stack.undo()
        assert len(window.folder.children) == nodes
        stack.redo()
        assert len(window.folder.children) == added
        assert analysis.status_of(window.project, rec) == "Changed"
    assert list(column(other.sheets[0], "P").values)[1] == 9.0


def test_apply_recalculates_the_analyses_that_read_its_result(window):
    sh = window.sheet
    stack = window.undo_stack
    first = analysis.execute(window, "signal.smooth", source(window, "A", "D"))
    a_col = first.columns[0]
    second = analysis.execute(window, "signal.smooth", analysis.sheet_source(window.book, sh, [column(sh, "A"), a_col]))
    b_col = second.columns[0]
    panel = window.analysis_panel
    window.open_item(window.book)
    panel.select(window.book.meta["analyses"][0]["id"])
    panel.fields["npts"][1].setValue(9)
    count = stack.count()
    assert panel.apply() is not None
    assert stack.count() == count + 1
    assert list(a_col.values) == pytest.approx(calc_analysis.smooth(X, column(sh, "D").values, "sg", 9, 2, "none", False, 50.0))
    assert list(b_col.values) == pytest.approx(calc_analysis.smooth(X, a_col.values, "sg", 5, 2, "none", False, 50.0))
    assert [analysis.status_of(window.project, r) for r in window.book.meta["analyses"]] == ["Applied", "Applied"]
    stack.undo()
    # The edit of the form is an earlier step, so the first record shows its pending form.
    assert [analysis.status_of(window.project, r) for r in window.book.meta["analyses"]] == ["Changed", "Applied"]
    assert list(a_col.values) == pytest.approx(smooth_of(sh, "D"))
    assert list(b_col.values) == pytest.approx(calc_analysis.smooth(X, a_col.values, "sg", 5, 2, "none", False, 50.0))


def test_recalculation_keeps_the_sheet_tab(window):
    sh = window.sheet
    out = analysis.execute(window, "signal.smooth", source(window, "A", "D"), place="sheet")
    editor = window.open_item(window.book)
    editor.sheet_index = 0
    editor.edit_cells([(sheet.HEADER_ROWS + 2, 3, "9.5")])
    assert editor.sheet_index == 0
    assert list(column(out.sheet, "D_Smooth").values) == pytest.approx(smooth_of(sh, "D"))


def test_apply_with_an_unsaved_form_is_one_undo_step(window):
    g = decay_graph(window)
    sh = window.sheet
    stack = window.undo_stack
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    box = panel.fields["npts"][1]
    box.blockSignals(True)
    box.setValue(9)
    box.blockSignals(False)
    assert panel.record()["params"]["npts"] == 5
    count = stack.count()
    assert panel.apply() is not None
    assert stack.count() == count + 1
    assert panel.record()["applied"]["params"]["npts"] == 9 and len(sh.columns) == 6
    stack.undo()
    rec = panel.record()
    assert stack.index() == count and rec["applied"] is None and rec["params"]["npts"] == 5
    assert len(sh.columns) == 5 and len(g.settings["series"]) == 1 and panel.status(rec) == "Preview"
    stack.redo()
    assert panel.status(panel.record()) == "Applied" and len(sh.columns) == 6


def test_apply_after_a_saved_form_edit_undoes_back_to_that_edit(window):
    g = decay_graph(window)
    stack = window.undo_stack
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    panel.fields["npts"][1].setValue(9)
    count = stack.count()
    panel.apply()
    assert stack.count() == count + 1
    stack.undo()
    assert panel.record()["params"]["npts"] == 9 and panel.status(panel.record()) == "Preview"
    assert len(g.settings["series"]) == 1


def test_panel_follows_the_current_tab(window):
    g = decay_graph(window)
    panel = window.analysis_panel
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    assert panel.owner is g and panel.picker.count() == 1 and window._analysis.widget is panel
    window.open_item(window.book)
    assert panel.owner is window.book and panel.picker.count() == 0 and not panel.hint.isHidden()
    analysis.execute(window, "stats.describe", analysis.source_from_window(window))
    assert [r["name"] for r in panel.records()] == ["Descriptive Statistics 1"]
    window.open_item(g)
    assert panel.owner is g and [r["name"] for r in panel.records()] == ["Smooth 1"]
    note = window.new_item("note")
    window.open_item(note)
    assert panel.owner is None and window._analysis.widget is None


# Overlays on the graph

def graph_editor(window):
    return window.current_editor()


def preview_curves(editor):
    return [o for o in editor.overlays if "series" not in o]


def test_preview_overlay_follows_the_form_and_leaves_the_model_alone(window):
    g = decay_graph(window)
    panel, ed = window.analysis_panel, graph_editor(window)
    settings, sheets = copy.deepcopy(g.settings), len(window.sheet.columns)
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    curves = preview_curves(ed)
    assert len(curves) == 1 and curves[0]["color"] == "#E53935"
    assert curves[0]["input_series"] == 0
    assert list(curves[0]["y"]) == pytest.approx(calc_analysis.smooth(X, DECAY, "sg", 5, 2, "none", False, 50.0))
    panel.fields["npts"][1].setValue(9)
    assert list(preview_curves(ed)[0]["y"]) == pytest.approx(
        calc_analysis.smooth(X, DECAY, "sg", 9, 2, "none", False, 50.0))
    saved = copy.deepcopy(g.settings)
    saved.pop("analyses")
    settings.pop("analyses", None)
    assert saved == settings and len(window.sheet.columns) == sheets
    panel.fields["npts"][1].setValue(99)
    assert preview_curves(ed) == [] and panel.error.text()


def test_overlay_goes_away_on_apply_revert_remove_and_tab_change(window):
    g = decay_graph(window)
    panel, ed = window.analysis_panel, graph_editor(window)
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert preview_curves(ed)
    panel.apply()
    assert preview_curves(ed) == [] and len(g.settings["series"]) == 1
    panel.fields["npts"][1].setValue(7)
    assert len(preview_curves(ed)) == 1
    panel.revert()
    assert preview_curves(ed) == []
    panel.fields["npts"][1].setValue(7)
    assert preview_curves(ed)
    window.open_item(window.book)
    assert ed.overlays == []
    window.open_item(g)
    assert preview_curves(ed)
    panel.remove()
    assert ed.overlays == []


def test_each_applied_analysis_gets_its_own_result_graph(window):
    g = decay_graph(window)
    rec = analysis.run_command(window, analysis.OPS["signal.smooth"])
    window.analysis_panel.apply()
    other = analysis.run_command(window, analysis.OPS["signal.smooth"])
    window.analysis_panel.apply()
    first, second = (analysis.result_graph(window.project, r) for r in g.settings["analyses"])
    assert first is not second and len(g.settings["series"]) == 1
    assert [s["y"] for s in first.settings["series"]] == ["D", "D_Smooth"]
    assert [s["y"] for s in second.settings["series"]] == ["D", "D_Smooth2"]
    assert (first.name, second.name) == (f"{g.name} · {rec['name']}", f"{g.name} · {other['name']}")


def test_chosen_analysis_curve_is_drawn_at_3_pt(window):
    # Results applied by earlier versions sit on the analysed graph; choosing their analysis marks them.
    g = decay_graph(window)
    ed = graph_editor(window)
    rec = analysis.run_command(window, analysis.OPS["signal.smooth"])
    window.analysis_panel.apply()
    child = analysis.result_graph(window.project, g.settings["analyses"][0])
    g.settings["series"].append(copy.deepcopy(child.settings["series"][1]))
    window.analysis_panel.select(rec["id"])
    assert ed.overlays == [{"series": 1, "width": 3.0}]


def test_export_and_copy_have_no_overlay(window, tmp_path):
    decay_graph(window)
    ed = graph_editor(window)
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert preview_curves(ed)

    def red(image):
        return sum(1 for x in range(image.width()) for y in range(image.height())
                   if (c := QColor(image.pixel(x, y))).red() > 200 and c.green() < 90 and c.blue() < 90)
    path = tmp_path / "g.png"
    assert ed.export_to(str(path))
    assert red(QImage(str(path))) == 0
    ed.copy_image()
    assert red(QGuiApplication.clipboard().image()) == 0
    assert ed.overlays


def test_show_on_graph_off_writes_columns_only(window):
    g = decay_graph(window)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert panel.show_box.isChecked() and panel.record().get("show", True) is True
    panel.show_box.setChecked(False)
    assert panel.record()["show"] is False
    assert preview_curves(graph_editor(window)) == []
    panel.apply()
    assert len(g.settings["series"]) == 1 and "D_Smooth" in [c.name for c in window.sheet.columns]
    assert panel.status(panel.record()) == "Applied"
    assert analysis.result_graph(window.project, panel.record()) is None
    assert sum(isinstance(n, Graph) for n in iter_nodes(window.project.root)) == 1


def test_analysis_list_survives_the_xyp_file(window, tmp_path):
    g = decay_graph(window)
    analysis.execute(window, "fit.nl", analysis.source_from_window(window), params={"model": "ExpDec1"})
    window.open_item(g)
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    path = tmp_path / "project.xyp"
    xypfile.save(window.project, path)
    project = xypfile.load(path)
    g2 = next(n for n in iter_nodes(project.root) if isinstance(n, Graph) and n.id == g.id)
    w2 = MainWindow(project)
    try:
        sheet.install(w2)
        graph.install(w2)
        analysis.install(w2)
        w2.open_item(g2)
        panel = w2.analysis_panel
        assert [r["name"] for r in panel.records()] == ["Nonlinear Fit 1", "Smooth 1"]
        assert [panel.status(r) for r in panel.records()] == ["Applied", "Preview"]
        assert panel.picker.count() == 2
        sh2 = next(n for n in iter_nodes(project.root) if isinstance(n, Book)).sheets[0]
        next(c for c in sh2.columns if c.name == "D").values = DECAY * 1.5
        panel.refresh()
        assert row_text(panel, 0) == "Nonlinear Fit 1  \u00b7  Changed"
        panel.select(panel.records()[0]["id"])
        assert panel.apply() is not None
        child = analysis.result_graph(project, panel.records()[0])
        assert len(g2.settings["series"]) == 1 and len(child.settings["series"]) == 2
        assert sum(isinstance(n, Graph) for n in iter_nodes(project.root)) == 2
        fit = next(c for c in sh2.columns if c.name == "D_Fit")
        assert fit.values.max() == pytest.approx(DECAY.max() * 1.5, rel=0.05)
        assert panel.status(panel.records()[0]) == "Applied"
    finally:
        w2.setWindowModified(False)
        w2.close()


def test_book_analysis_survives_the_xyp_file(window, tmp_path):
    analysis.execute(window, "signal.smooth", source(window, "A", "B"))
    path = tmp_path / "book.xyp"
    xypfile.save(window.project, path)
    project = xypfile.load(path)
    book2 = next(n for n in iter_nodes(project.root) if isinstance(n, Book))
    assert [r["name"] for r in book2.meta["analyses"]] == ["Smooth 1"]
    w2 = MainWindow(project)
    try:
        sheet.install(w2)
        graph.install(w2)
        analysis.install(w2)
        w2.open_item(book2)
        panel = w2.analysis_panel
        assert panel.owner is book2 and [panel.status(r) for r in panel.records()] == ["Applied"]
        next(c for c in book2.sheets[0].columns if c.name == "B").values = Y * 2
        panel.refresh()
        assert row_text(panel, 0) == "Smooth 1  ·  Changed"
        assert panel.apply() is not None and panel.status(panel.record()) == "Applied"
    finally:
        w2.setWindowModified(False)
        w2.close()


def test_every_form_opens_with_its_defaults(window):
    window.open_item(window.book)
    panel = window.analysis_panel
    for op in analysis.OPS.values():
        rec = analysis.run_command(window, op)
        assert panel.current == rec["id"]
        assert set(panel.fields) == {f.key for f in op.fields} and set(panel.inputs) == {s.key for s in op.inputs}
        inputs, params = panel._collect(op)
        assert params == op.resolve({}), op.id
        assert inputs == rec["inputs"], op.id
        assert panel.status(rec) == "Preview"
    assert len(panel.records()) == len(analysis.OPS)


def test_analyses_are_picked_in_a_box_set_off_from_the_panel_title(window):
    decay_graph(window)
    window.show()
    window.expand_analysis(True)
    panel = window.analysis_panel
    assert panel.top.isHidden() and not panel.hint.isHidden()
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    first = panel.current
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    QApplication.processEvents()
    assert not panel.top.isHidden() and panel.picker.count() == 2
    assert panel.picker.currentText() == "Smooth 2" and panel.picker.font().weight() == SEMIBOLD
    # The box sits 8 px under the panel title with no label of its own, and a rule sets it off from the form.
    assert panel.picker.mapTo(panel, QPoint(0, 0)).y() == 8
    assert panel._scroll.geometry().top() >= panel.top.geometry().bottom()
    panel.picker.setCurrentIndex(0)
    assert panel.current == first and panel.state_label.text() == "Preview"


def test_analysis_picker_groups_every_analysis_once_and_draws_it(window):
    from xyplane.ui import analysis_picker as ap

    groups = ap.categories()
    listed = [op.id for ops in groups.values() for op in ops]
    assert sorted(listed) == sorted(analysis.OPS) and len(listed) == len(set(listed))
    assert list(groups)[:2] == ["Fitting", "Signal"] and "Statistics: Descriptive" in groups

    def colors(pixmap):
        image = pixmap.toImage()
        return {QColor(image.pixel(x, y)).name() for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)}

    # A picture is the analysis run on sample data: a curve result in red, a table result as a table.
    assert QColor(ap.RESULT_COLOR).name() in colors(ap.thumbnail(analysis.OPS["signal.smooth"]))
    # A fit over a narrow part of a real X stays on its input curve.
    gray = [QColor(c) for c in colors(ap.thumbnail(analysis.OPS["materials.modulus"]))]
    assert any(c.blue() > c.red() and c.red() < 215 and c.saturation() < 90 for c in gray)
    table = colors(ap.thumbnail(analysis.OPS["stats.describe"]))
    assert QColor(theme.META_BG).name() in table and QColor(ap.RESULT_COLOR).name() not in table
    # The elastic modulus picture fits the straight start of the sample steel curve, about 200 GPa.
    op = analysis.OPS["materials.modulus"]
    sample = analysis_samples.build(op)
    result = ap.calculate(sample.project, op, sample.chosen, sample.params)
    items, values = (list(v) for _, v in result.tables[:2])
    assert float(values[items.index("Modulus (GPa)")]) == pytest.approx(200.0, rel=0.05)


def test_analysis_picker_starts_the_steps(window):
    window.open_item(window.book)
    window.show()
    window.commands.action("analysis.browse").trigger()
    picker = window.analysis_picker
    QApplication.processEvents()
    assert picker.isVisible() and picker.categories.currentItem().text() == "Fitting"
    assert not picker.start_button.isEnabled()
    picker.search.setText("smooth")
    assert [op.id for op in picker.shown_ops()] == ["signal.smooth"]
    picker.tiles["signal.smooth"].click()
    assert picker.chosen.id == "signal.smooth" and picker.tiles["signal.smooth"].isChecked()
    assert picker.step_labels() == ["Input", "Method", "Output", "Result"] and picker.start_button.isEnabled()
    picker.start_button.click()
    QApplication.processEvents()
    work = picker.work
    # The dialog turns to the work screen: the preview, and a panel of its own without its list and buttons.
    assert picker.isVisible() and picker.screens.currentWidget() is work
    assert work.panel.embedded and not work.panel.top.isVisible() and not work.panel.next_button.isVisible()
    assert work.panel.record()["op"] == "signal.smooth" and work.panel.stepping
    assert work.panel.chips.current_label() == "Input" and work.next_button.text() == "Next"
    assert not work.preview.pixmap().isNull()
    assert window.analysis_panel.record()["op"] == "signal.smooth"


def _start_work(window, op_id="signal.smooth", search="smooth"):
    window.open_item(window.book)
    picker = analysis.open_picker(window)
    picker.search.setText(search)
    picker.tiles[op_id].click()
    picker.start_button.click()
    QApplication.processEvents()
    return picker, picker.work


def test_analysis_work_screen_steps_with_next_then_applies(window):
    picker, work = _start_work(window)
    record_id = work.record_id
    labels = work.panel.chips.labels()
    for n in range(len(labels) - 1):
        work.next_button.click()
        assert work.panel.chips.current_label() == labels[n + 1]
    assert work.next_button.text() == "Apply"
    work.next_button.click()
    QApplication.processEvents()
    rec = analysis.find_record(window.book, record_id)
    assert not picker.isVisible() and work.panel is None
    assert rec is not None and rec.get("applied") is not None
    assert analysis.status_of(window.project, rec) == "Applied"


def test_analysis_panel_shows_a_hint_while_the_dialog_sets_up(window):
    from xyplane.ui import analysis_picker as ap
    main = window.analysis_panel
    picker, work = _start_work(window)
    assert main.hint.text() == ap.SETTING_UP_HINT and not main.hint.isHidden()
    assert main._scroll.isHidden() and main.top.isHidden()
    record_id = work.record_id
    picker.close()
    # Closing keeps the record, and the panel shows its form again.
    assert main.hint.isHidden() and not main._scroll.isHidden() and main.current == record_id


def test_analysis_work_screen_back_goes_a_step_back_then_to_the_list(window):
    picker, work = _start_work(window)
    record_id = work.record_id
    work.next_button.click()
    assert work.panel.chips.current_label() == "Method"
    work.back_button.click()
    assert work.panel.chips.current_label() == "Input" and work.panel is not None
    work.back_button.click()
    # Back from the first step drops the analysis and shows the analyses again.
    assert picker.isVisible() and picker.screens.currentIndex() == 0 and work.panel is None
    assert analysis.find_record(window.book, record_id) is None
    picker.close()


def test_analysis_work_screen_cancel_removes_and_closing_keeps(window):
    picker, work = _start_work(window)
    record_id = work.record_id
    work.cancel_button.click()
    assert not picker.isVisible() and analysis.find_record(window.book, record_id) is None
    picker, work = _start_work(window)
    record_id = work.record_id
    picker.close()
    # Closed on the way, the analysis waits in the panel as a menu command leaves it.
    assert work.panel is None and analysis.find_record(window.book, record_id) is not None


def test_analysis_work_screen_goes_on_in_the_panel_from_the_same_step(window):
    picker, work = _start_work(window)
    record_id = work.record_id
    work.next_button.click()
    work.panel_button.click()
    panel = window.analysis_panel
    assert not picker.isVisible() and panel.current == record_id
    assert panel.stepping and panel.chips.current_label() == "Method"


def test_analysis_work_screen_preview_follows_the_dialog_size(window):
    from xyplane.ui import analysis_picker as ap
    picker, work = _start_work(window)
    picker.resize(1400, 860)
    QApplication.processEvents()
    work.update_preview()
    big = work.preview.pixmap().size()
    assert big == work.preview.size() and big.width() > 700
    picker.resize(400, 300)
    QApplication.processEvents()
    work.update_preview()
    small = work.preview.pixmap().size()
    assert small.width() < big.width() and small.width() >= ap.WORK_PREVIEW_MIN.width()
    assert picker.height() < 600
    picker.close()


def test_analysis_work_screen_preview_follows_the_form(window):
    picker, work = _start_work(window)
    before = work.preview.pixmap().toImage()
    work.next_button.click()
    key = next(k for k, (f, w) in work.panel.fields.items() if f.kind in ("int", "float") and w.isVisible())
    f, w = work.panel.fields[key]
    from xyplane.ui.analysis_panel import set_widget_value
    set_widget_value(f, w, (f.default or 1) * 3)
    work.panel._on_edit()
    QApplication.processEvents()
    assert work.preview.pixmap().toImage() != before
    picker.close()


def _design_work(window):
    return _start_work(window, "doe.full", "full")


def test_design_work_screen_previews_the_default_design_not_the_example(window):
    picker, work = _design_work(window)
    text = work.values.text()
    # An untouched form makes factors A, B, C on Apply, so the preview must say so and not name the example.
    assert text.startswith("8 runs. A is across, B is up. C is the marker.")
    assert "Temperature" not in text
    picker.close()


def test_design_work_screen_preview_follows_the_factor_names(window):
    from xyplane.ui.analysis_panel import set_widget_value
    picker, work = _design_work(window)
    f, w = work.panel.fields["names"]
    set_widget_value(f, w, "Dose, Age, Rate")
    work.panel._on_edit()
    QApplication.processEvents()
    text = work.values.text()
    assert text.startswith("8 runs. Dose is across, Age is up. Rate is the marker.")
    assert "Temperature" not in text and "A is across" not in text
    picker.close()


def test_design_work_screen_apply_makes_the_columns_the_preview_named(window):
    import re
    from xyplane.ui.analysis_panel import set_widget_value
    picker, work = _design_work(window)
    before = {id(n) for n in iter_nodes(window.project.root)}
    for key, value in (("names", "Dose, Age, Rate"), ("levels", "1/2, 10/20/30, 5/6")):
        f, w = work.panel.fields[key]
        set_widget_value(f, w, value)
    work.panel._on_edit()
    QApplication.processEvents()
    named = re.match(r"\d+ runs\. (\w+) is across, (\w+) is up\. (\w+) is the marker\.", work.values.text()).groups()
    labels = work.panel.chips.labels()
    for _ in range(len(labels) - 1):
        work.next_button.click()
    work.next_button.click()
    QApplication.processEvents()
    made = [n for n in iter_nodes(window.project.root) if hasattr(n, "sheets") and id(n) not in before]
    assert len(made) == 1
    names = [c.name for c in made[0].sheets[0].columns]
    assert list(named) == ["Dose", "Age", "Rate"] and [n for n in names if n in named] == list(named)
    assert "Temperature" not in names


# Settings that cannot make a picture of two factors or more, or a design at all.
@pytest.mark.parametrize("op_id, params, runs", [
    ("doe.full", {"factors": 1, "names": "Solo", "levels": "1/2/3"}, 3),
    ("doe.full", {"factors": 1}, 2),
])
def test_design_note_with_one_factor_says_a_picture_needs_two(op_id, params, runs):
    from xyplane.ui import analysis_picker as ap
    from xyplane.ui.analysis_ops import OPS
    op = OPS[op_id]
    assert ap._design_runs(op, params) == runs
    assert ap.design_note(op, params) == "It is made as a new table on Apply. A picture needs two factors or more."
    assert ap._design_plot(op, params) is None


@pytest.mark.parametrize("replicates", [0, -2])
def test_a_design_without_replicates_is_refused(replicates):
    from xyplane.ui import analysis_picker as ap
    from xyplane.ui import doe_ops
    from xyplane.ui.analysis_core import AnalysisError
    from xyplane.ui.analysis_ops import OPS
    op = OPS["doe.full"]
    params = {"factors": 3, "replicates": replicates}
    assert next(f for f in op.fields if f.key == "replicates").lo == 1
    assert ap._design_runs(op, params) is None
    assert ap.design_note(op, params) == "This design cannot be made with these settings."
    with pytest.raises(AnalysisError):
        doe_ops.make_design(op, op.resolve(params), None)


def test_design_note_for_many_factors_names_only_the_first_three():
    from xyplane.ui import analysis_picker as ap
    from xyplane.ui.analysis_ops import OPS
    op = OPS["doe.full"]
    params = {"factors": 4, "names": "P, Q, R, S"}
    note = ap.design_note(op, params)
    assert note == "16 runs. P is across, Q is up. R is the marker."
    assert "S" not in ap._design_plot(op, params)[0]
    ap.picture(op, {}, None, ap.PREVIEW_SIZE, params=params)
    frac = OPS["doe.frac"]
    assert ap.design_note(frac, {"factors": 5, "names": "A, B, C, D, E"}).endswith("C is the marker.")


@pytest.mark.parametrize("op_id, params", [
    ("doe.full", {"factors": 2, "levels": "1, 2/3"}),
    ("doe.full", {"factors": 2, "levels": "1/2/3"}),
    ("doe.full", {"factors": 2, "names": "U, V", "levels": "5, 1/2"}),
    ("doe.full", {"factors": 2, "levels": "x/y, 1/2"}),
    ("doe.full", {"factors": 3, "names": "A, A, B"}),
    ("doe.full", {"factors": 2, "names": "Run order, B"}),
    ("doe.full", {"factors": 0}),
    ("doe.full", {"factors": "many"}),
    ("doe.frac", {"factors": 4, "ranges": "1/2"}),
    ("doe.frac", {"factors": 4, "generators": "Z=QQ"}),
    ("doe.taguchi", {"array": "L99"}),
    ("doe.taguchi", {"array": "L9", "factors": 9}),
    ("doe.ccd", {"factors": 2, "ranges": "1/2/3, 4/5"}),
    ("doe.bbd", {"factors": 1}),
])
def test_design_note_with_bad_settings_only_says_it_cannot_be_made(op_id, params):
    from xyplane.ui import analysis_picker as ap
    from xyplane.ui.analysis_ops import OPS
    op = OPS[op_id]
    note = ap.design_note(op, params)
    assert note == "This design cannot be made with these settings."
    assert ap._design_runs(op, params) is None and ap._design_plot(op, params) is None
    assert not ap.picture(op, {}, None, ap.PREVIEW_SIZE, params=params).isNull()


def test_analysis_picker_waits_for_data(window):
    assert window.current_editor() is None
    picker = analysis.open_picker(window)
    picker.search.setText("smooth")
    picker.tiles["signal.smooth"].click()
    assert not picker.start_button.isEnabled() and picker.reason.text() == "Open a sheet or a graph with data first."
    assert picker.step_labels() == ["Input", "Method", "Output", "Result"]
    picker.close()


def test_analysis_picker_preview_leaves_the_project_alone(window):
    window.open_item(window.book)
    nodes = len(list(iter_nodes(window.project.root)))
    values = window.book.sheets[0].columns[1].values.copy()
    picker = analysis.open_picker(window)
    picker.search.setText("smooth")
    picker.tiles["signal.smooth"].click()
    for index in range(len(picker.chips)):
        picker.pick_step(index)
    assert window.book.meta.get("analyses") is None
    assert len(list(iter_nodes(window.project.root))) == nodes
    assert np.array_equal(window.book.sheets[0].columns[1].values, values)
    picker.close()


def test_analysis_picker_reads_the_data_again_when_it_is_shown(window):
    picker = analysis.open_picker(window)
    picker.search.setText("smooth")
    picker.tiles["signal.smooth"].click()
    assert not picker.start_button.isEnabled() and picker.reason.text()
    picker.close()
    window.open_item(window.book)
    analysis.open_picker(window)
    assert picker.chosen.id == "signal.smooth" and picker.search.text() == "smooth"
    assert picker.start_button.isEnabled() and picker.reason.text() == ""
    assert picker.tiles["signal.smooth"].isChecked() and picker.tiles["signal.smooth"].toolTip() != (
        "Open a sheet or a graph with data first.")
    picker.close()


def test_analysis_picker_follows_the_tab_while_it_stays_open(window):
    assert window.current_editor() is None
    picker = analysis.open_picker(window)
    picker.search.setText("smooth")
    picker.tiles["signal.smooth"].click()
    assert not picker.start_button.isEnabled() and picker.step_labels() == ["Input", "Method", "Output", "Result"]
    window.open_item(window.book)
    assert picker.isVisible() and picker.chosen.id == "signal.smooth"
    assert picker.start_button.isEnabled() and picker.reason.text() == ""
    picker.close()


def test_analysis_picker_stops_its_timer_while_hidden(window):
    window.open_item(window.book)
    picker = analysis.open_picker(window)
    picker.search.setText("smooth")
    picker.tiles["signal.smooth"].click()
    assert picker.timer.isActive()
    picker.close()
    assert not picker.timer.isActive() and picker.reveal.state() != picker.reveal.State.Running
    assert picker.motion.state() != picker.motion.State.Running
    analysis.open_picker(window)
    assert picker.timer.isActive() and picker.playing
    picker.close()


def test_a_new_analysis_is_set_up_one_step_at_a_time(window):
    decay_graph(window)
    window.show()
    window.expand_analysis(True)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])

    def shown(button):
        QApplication.processEvents()
        return button.isVisible()

    def enabled():
        return [b.isEnabled() for b in panel.chips.buttons()]

    assert panel.stepping and panel.step_label.text() == "Step 1 of 3: Input"
    assert enabled() == [True, False, False]
    assert not shown(panel.back_button) and shown(panel.next_button)
    assert not shown(panel.apply_button) and not shown(panel.revert_button) and shown(panel.remove_button)
    panel.next_button.click()
    assert panel.step_label.text() == "Step 2 of 3: Method" and enabled() == [True, True, False]
    assert shown(panel.back_button) and shown(panel.next_button)
    panel.back_button.click()
    assert panel.chips.current_label() == "Input" and enabled() == [True, True, False]
    panel.chips.buttons()[1].click()
    panel.next_button.click()
    assert panel.step_label.text() == "Step 3 of 3: Output" and enabled() == [True, True, True]
    assert not shown(panel.next_button) and shown(panel.apply_button)
    # A form rebuild keeps the step reached.
    panel.refresh(force=True)
    assert panel.chips.current_label() == "Output" and enabled() == [True, True, True]
    panel.apply_button.click()
    assert panel.status(panel.record()) == "Applied" and not panel.stepping
    assert panel.step_label.isHidden() and shown(panel.apply_button) and shown(panel.revert_button)
    assert not shown(panel.next_button) and not shown(panel.back_button)


def test_form_is_laid_out_as_rows_chips_and_one_section(window):
    decay_graph(window)
    window.show()
    window.expand_analysis(True)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert panel.chips.labels() == ["Input", "Method", "Output"] and panel.chips.current_label() == "Input"
    assert [p.isHidden() for p in panel._pages] == [False, True, True]
    panel.next_button.click()
    assert [p.isHidden() for p in panel._pages] == [True, False, True]
    panel.fields["npts"][1].setValue(9)
    assert panel.chips.current_label() == "Method"  # an edit keeps the chosen section
    assert panel.state_label.text() == "Preview"
    assert panel.picker.itemData(0, analysis_panel_mod.NAME_ROLE) == "Smooth 1"
    assert panel.picker.itemData(0, analysis_panel_mod.STATE_ROLE) == "Preview"
    assert panel.apply() is not None
    assert panel.state_label.text() == "Applied" and row_text(panel, 0).endswith("Applied")
    # After the first Apply every section is a chip away, as before.
    assert all(b.isEnabled() for b in panel.chips.buttons())
    panel.chips.buttons()[2].click()
    assert [p.isHidden() for p in panel._pages] == [True, True, False]
    widths = {b.width() for b in panel.chips.buttons()}
    assert max(widths) - min(widths) <= 1
    QApplication.processEvents()
    scroll = panel._scroll
    assert panel._host.width() <= scroll.viewport().width()
    for button in (panel.apply_button, panel.revert_button, panel.remove_button):
        assert button.height() == 24 and button.isVisibleTo(panel._host)


def test_form_shows_only_the_parameters_that_apply(window):
    window.open_item(window.book)
    window.show()
    window.expand_analysis(True)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    polyorder, percent = panel.fields["polyorder"][1], panel.fields["percent"][1]
    assert not polyorder.isHidden() and percent.isHidden()
    panel.fields["method"][1].setCurrentIndex(2)
    assert not percent.isHidden() and polyorder.isHidden()
    assert panel.record()["params"]["method"] == "pf"


def test_recent_menu_lists_the_commands_used(window):
    window.open_item(window.book)
    menu = next(a.menu() for a in window.menu("Analyze").actions() if a.text() == "Recent")
    menu.aboutToShow.emit()
    assert [a.text() for a in menu.actions()] == ["No recent analyses"]
    analysis.run_command(window, analysis.OPS["fit.linear"])
    analysis.run_command(window, analysis.OPS["signal.fft"])
    analysis.run_command(window, analysis.OPS["stats.describe"])
    menu.aboutToShow.emit()
    assert [a.text() for a in menu.actions()] == ["FFT\u2026", "Linear Fit\u2026"]


def test_deleted_input_column_is_reported(window):
    g = decay_graph(window)
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    panel = window.analysis_panel
    window.sheet.columns.remove(column(window.sheet, "A"))
    panel.refresh()
    assert row_text(panel, 0).endswith("Input missing")
    assert panel.apply() is None and "no longer exists" in panel.error.text()


# New menu items

def test_ifft_restores_a_two_sided_spectrum(window):
    sh = window.sheet
    spec = signals.fft1(Y + 0j, 1.0, "rect", st="twoside")
    sh.columns += [Column("Re", spec["re"]), Column("Im", spec["im"])]
    out = analysis.execute(window, "signal.ifft", source(window, "Re", "Im"),
                           {"re": column(sh, "Re"), "im": column(sh, "Im")}, {"df": 0.1})
    assert list(column(out.sheet, "Real").values) == pytest.approx(Y)
    assert list(column(out.sheet, "Imaginary").values) == pytest.approx(np.zeros(10), abs=1e-9)
    assert list(column(out.sheet, "Time").values) == pytest.approx(np.arange(10.0))


def test_polygon_area_of_a_square(window):
    sh = window.sheet
    sh.columns += [Column("PX", np.array([0.0, 1.0, 1.0, 0.0]), role="X"), Column("PY", np.array([0.0, 0.0, 1.0, 1.0]))]
    out = analysis.execute(window, "calc.polygon", source(window, "PX", "PY"))
    assert value_of(out.sheet, "Item", "Area", "Value") == pytest.approx(1.0)
    assert value_of(out.sheet, "Item", "Points", "Value") == 4
    sh.columns += [Column("QY", np.array([2.0, 2.0, 0.0, 0.0]))]
    again = analysis.execute(window, "calc.polygon", source(window, "PX", "QY"), params={"area_type": "abs"})
    assert value_of(again.sheet, "Item", "Area", "Value") == pytest.approx(2.0)
    clockwise = analysis.execute(window, "calc.polygon", source(window, "PX", "QY"))
    assert value_of(clockwise.sheet, "Item", "Area", "Value") == pytest.approx(-2.0)


def test_multiple_regression_matches_least_squares(window):
    sh = window.sheet
    defaults = analysis.default_inputs(analysis.OPS["fit.multi"], source(window))
    assert defaults["y"].name == "B" and [c.name for c in defaults["xs"]] == ["C", "D"]
    out = analysis.execute(window, "fit.multi", source(window, "A", "B", "D"),
                           {"y": column(sh, "B"), "xs": [column(sh, "A"), column(sh, "D")]})
    A = np.c_[np.ones(10), X, DECAY]
    coef = np.linalg.lstsq(A, Y, rcond=None)[0]
    assert [value_of(out.sheet, "Parameter", n, "Value") for n in ("Intercept", "A", "D")] == pytest.approx(list(coef))
    rss = float(np.sum((Y - A @ coef) ** 2))
    assert value_of(out.sheet, "Statistic", "R-Square (COD)", "Result") == pytest.approx(1 - rss / np.sum((Y - Y.mean()) ** 2))
    assert value_of(out.sheet, "Variable", "D", "VIF") >= 1.0
    assert list(column(sh, "B_Fit").values) == pytest.approx(list(A @ coef))
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "fit.multi", source(window), {"y": column(sh, "B"), "xs": [column(sh, "B")]})


def test_data_reduction_by_group_and_duplicate_x(window):
    sh = window.sheet
    sh.columns += [Column("PX", np.array([1.0, 1.0, 2.0, 3.0, 3.0, 3.0]), role="X"),
                   Column("PY", np.array([2.0, 4.0, 5.0, 1.0, 2.0, 3.0]))]
    out = analysis.execute(window, "reduce.dup", source(window, "PX", "PY"))
    assert list(column(sh, "PY_DedupX").values) == [1.0, 2.0, 3.0]
    assert list(column(sh, "PY_Dedup").values) == [3.0, 5.0, 2.0]
    assert list(column(out.sheet, "Duplicate X").values) == [1.0, 3.0]
    assert list(column(out.sheet, "Count").values) == [2.0, 3.0]
    analysis.execute(window, "reduce.group", source(window, "A", "B"), params={"subgroup": "points", "points": 2})
    ox, oy = calc_analysis.reduce_by_group(X, Y, "points", points=2)
    assert list(column(sh, "B_RedX").values) == pytest.approx(list(ox))
    assert list(ox) == pytest.approx([1.5, 3.5, 5.5, 7.5, 9.5])
    assert list(column(sh, "B_Red").values) == pytest.approx(list(oy))
    assert list(oy) == pytest.approx([Y[i:i + 2].mean() for i in range(0, 10, 2)])


def test_new_items_run_with_their_defaults(window):
    ids = ["fit.global", "fit.simulate", "signal.conv", "signal.deconv", "signal.envelope", "curve.average",
           "curve.merge", "curve.math", "curve.column_math", "curve.trace", "reduce.even", "stats.freq2d",
           "stats.dist", "stats.corr", "curve.interp3", "curve.interp2"]
    for op_id in ids:
        out = analysis.execute(window, op_id, source(window, "A", "B", "C", "D"))
        assert out.sheet is not None or out.columns, op_id


def test_distribution_and_correlation_values(window):
    out = analysis.execute(window, "stats.dist", source(window), params={"dist": "normal", "x": 1.0, "p": 0.975})
    assert value_of(out.sheet, "Item", "Cumulative probability", "Value") == pytest.approx(0.8413447, abs=1e-6)
    assert value_of(out.sheet, "Item", "Inverse", "Value") == pytest.approx(1.959964, abs=1e-6)
    out = analysis.execute(window, "stats.corr", source(window, "B", "C"))
    assert column(out.sheet, "Coefficient").values[0] == pytest.approx(np.corrcoef(Y, Y2)[0, 1])
    sim = analysis.execute(window, "fit.simulate", source(window), params={"model": "Linear", "values": "1, 2", "xmin": 0.0, "xmax": 4.0, "npts": 5})
    assert list(column(window.sheet, "Sim").values) == pytest.approx([1, 3, 5, 7, 9])

# Undo of the analysis records

def set_title(window, g, title):
    graph.push_settings(window, g, "Title", lambda s: s.__setitem__("title", title))


def names(g):
    return [r["name"] for r in g.settings.get("analyses", [])]


def test_graph_analysis_record_undoes_with_other_graph_edits(window):
    g = decay_graph(window)
    stack = window.undo_stack
    set_title(window, g, "T1")
    analysis.run_command(window, analysis.OPS["fit.nl"])
    assert names(g) == ["Nonlinear Fit 1"]
    stack.undo()
    assert names(g) == [] and g.settings["title"] == "T1"
    stack.redo()
    assert names(g) == ["Nonlinear Fit 1"] and g.settings["title"] == "T1"
    stack.undo()
    stack.undo()
    assert names(g) == [] and g.settings.get("title") != "T1"
    stack.redo()
    stack.redo()
    assert names(g) == ["Nonlinear Fit 1"] and g.settings["title"] == "T1"
    assert window.analysis_panel.picker.count() == 1


def test_remove_and_edit_are_undo_steps(window):
    g = decay_graph(window)
    stack = window.undo_stack
    panel = window.analysis_panel
    set_title(window, g, "T1")
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    count = stack.count()
    panel.fields["npts"][1].setValue(7)
    panel.fields["npts"][1].setValue(9)
    assert stack.count() == count + 1 and g.settings["analyses"][0]["params"]["npts"] == 9
    panel.remove()
    assert names(g) == [] and panel.picker.count() == 0
    stack.undo()
    assert g.settings["analyses"][0]["params"]["npts"] == 9 and panel.picker.count() == 1
    stack.undo()
    assert g.settings["analyses"][0]["params"]["npts"] == 5
    assert panel.fields["npts"][1].value() == 5
    stack.undo()
    assert names(g) == [] and g.settings["title"] == "T1"
    stack.undo()
    assert names(g) == [] and g.settings.get("title") != "T1"
    for _ in range(4):
        stack.redo()
    assert names(g) == []
    assert g.settings["title"] == "T1"


def test_revert_is_an_undo_step(window):
    g = decay_graph(window)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    panel.fields["npts"][1].setValue(9)
    panel.revert()
    assert g.settings["analyses"][0]["params"]["npts"] == 5
    window.undo_stack.undo()
    assert g.settings["analyses"][0]["params"]["npts"] == 9


def test_book_analysis_records_undo(window):
    window.open_item(window.book)
    panel = window.analysis_panel
    stack = window.undo_stack
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert [r["name"] for r in panel.records()] == ["Smooth 1"]
    count = stack.count()
    panel.fields["npts"][1].setValue(7)
    panel.fields["npts"][1].setValue(9)
    assert stack.count() == count + 1 and window.book.meta["analyses"][0]["params"]["npts"] == 9
    panel.remove()
    assert window.book.meta["analyses"] == [] and panel.picker.count() == 0
    stack.undo()
    assert window.book.meta["analyses"][0]["params"]["npts"] == 9 and panel.picker.count() == 1
    stack.undo()
    assert window.book.meta["analyses"][0]["params"]["npts"] == 5
    stack.undo()
    assert window.book.meta["analyses"] == []
    stack.redo()
    stack.redo()
    stack.redo()
    assert window.book.meta["analyses"] == []


def test_apply_stops_on_a_form_error(window):
    window.open_item(window.book)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["curve.average"])
    count = panel.owner.meta["analyses"][0]
    box = panel.fields["npts"][1]
    box.setText("abc")
    assert "number" in panel.error.text().lower()
    before = (window.undo_stack.count(), len(window.sheet.columns), len(window.book.sheets))
    assert panel.apply() is None
    assert "number" in panel.error.text().lower()
    assert (window.undo_stack.count(), len(window.sheet.columns), len(window.book.sheets)) == before
    assert window.book.meta["analyses"][0]["applied"] is None and count["applied"] is None
    box.setText("20")
    assert panel.error.text() == "" and panel.apply() is not None


def test_undo_gives_back_the_unit_of_a_result_column(window):
    sh = window.sheet
    column(sh, "A").unit = "s"
    out = analysis.execute(window, "signal.smooth", source(window, "A", "B"), place="sheet")
    shared = column(out.sheet, "A")
    assert shared.unit == "s"
    column(sh, "A").unit = "ms"
    rec = window.book.meta["analyses"][0]
    analysis.apply_record(window, window.book, rec)
    assert shared.unit == "ms"
    window.undo_stack.undo()
    assert shared.unit == "s"


def test_recent_list_is_not_stored_on_the_window(window):
    window.open_item(window.book)
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert "_analysis_recent" not in window.__dict__
    assert analysis._recent[window] == ["signal.smooth"]


# New calculations

def test_envelope_of_a_sine_is_its_amplitude(window):
    t = np.linspace(0, 20 * np.pi, 2000)
    sh = window.sheet
    sh.columns += [Column("T", t, role="X"), Column("S", 2.0 * np.sin(t))]
    for method in ("hilbert", "peaks"):
        analysis.execute(window, "signal.envelope", source(window, "T", "S"), params={"method": method})
        up, low = column(sh, "S_EnvUp").values, column(sh, "S_EnvLow").values
        assert up[700:1300] == pytest.approx(2.0, abs=0.05), method
        assert low[700:1300] == pytest.approx(-2.0, abs=0.05), method
        if method == "peaks":
            assert up == pytest.approx(2.0, abs=0.05)
            assert low == pytest.approx(-2.0, abs=0.05)
        window.undo_stack.undo()


def test_correlation_coefficients_match_scipy(window):
    from scipy import stats as sps

    rng = np.random.default_rng(3)
    a = rng.normal(size=40)
    b = 0.6 * a + rng.normal(size=40)
    window.sheet.columns += [Column("P", a), Column("Q", b)]
    for method, fn in (("pearson", sps.pearsonr), ("spearman", sps.spearmanr), ("kendall", sps.kendalltau)):
        out = analysis.execute(window, "stats.corr", source(window, "P", "Q"), params={"method": method})
        want = fn(a, b)
        assert column(out.sheet, "Coefficient").values[0] == pytest.approx(float(want[0]), rel=1e-12), method
        assert column(out.sheet, "p-value").values[0] == pytest.approx(float(want[1]), rel=1e-12), method
        assert column(out.sheet, "N").values[0] == 40


def multivariate_columns(window):
    rng = np.random.default_rng(2)
    a = rng.normal(size=12) * 3
    b = 0.5 * a + rng.normal(size=12)
    c = rng.normal(size=12)
    window.sheet.columns += [Column("P1", a), Column("P2", b), Column("P3", c)]
    return a, b, c


def test_pca_writes_a_result_sheet_and_scores(window):
    a, b, c = multivariate_columns(window)
    out = analysis.execute(window, "stats.pca", source(window, "P1", "P2", "P3"))
    assert out.sheet.name == "PCA1"
    z = np.column_stack([a, b, c])
    z = (z - z.mean(axis=0)) / z.std(axis=0, ddof=1)
    eig = np.linalg.svd(z, compute_uv=False) ** 2 / 11
    assert list(column(out.sheet, "Eigenvalue").values) == pytest.approx(list(eig))
    assert column(out.sheet, "Explained Variance").values.sum() == pytest.approx(1.0)
    assert list(column(out.sheet, "Variable").values[:3]) == ["P1", "P2", "P3"]
    assert {"PC1", "PC2", "PC3", "Biplot Score PC1", "Biplot Arrow X"} <= {c.name for c in out.sheet.columns}
    assert out.plot.settings["stat_plot"]["kind"] == "biplot"
    s1 = column(window.sheet, "PCA_PC1")
    assert len(s1.values) == 12 and np.abs(s1.values) == pytest.approx(np.abs(z @ np.linalg.svd(z)[2][0]))


def test_pca_leaves_gaps_for_incomplete_rows(window):
    a, b, c = multivariate_columns(window)
    column(window.sheet, "P2").values[4] = np.nan
    analysis.execute(window, "stats.pca", source(window, "P1", "P2", "P3"), params={"ncomp": 2})
    s = column(window.sheet, "PCA_PC1").values
    assert np.isnan(s[4]) and np.isfinite(np.delete(s, 4)).all()
    assert "PCA_PC3" not in [c.name for c in window.sheet.columns]


def test_pca_plot_options_use_the_same_analysis_and_reapply_in_place(window):
    from xyplane.plot import build_scene

    multivariate_columns(window)
    out = analysis.execute(window, "stats.pca", source(window, "P1", "P2", "P3"), params={"plot": "pca-loadings"})
    graph = out.plot
    assert window.current_editor().graph is graph
    scene = build_scene(graph, window.project)
    assert [name for _, _, name in scene.statistical.labels] == ["P1", "P2", "P3"]
    assert [x for x, _, _ in scene.statistical.labels] == pytest.approx(column(out.sheet, "PC1").values)
    window.close_item(graph)
    book_editor = window.open_item(window.book)
    record = window.book.meta["analyses"][-1]
    updated = analysis.apply_record(window, window.book, record,
                                    form={"params": {**record["params"], "plot": "pca-scree"}})
    assert updated.plot is None and window.current_editor() is book_editor
    assert not window.all_editors("graph")
    assert [node for node in window.folder.children if isinstance(node, Graph)] == [graph]
    scene = build_scene(graph, window.project)
    assert scene.axes["x"].labels == ["PC1", "PC2", "PC3"]
    assert scene.series[0].data.y == pytest.approx(column(out.sheet, "Eigenvalue").values)
    window.undo_stack.undo()
    assert graph.settings["stat_plot"]["kind"] == "pca-loadings"
    window.undo_stack.redo()
    assert graph.settings["stat_plot"]["kind"] == "pca-scree"


def test_other_multivariate_items_write_results(window):
    a, b, c = multivariate_columns(window)
    cols = ("P1", "P2", "P3")
    out = analysis.execute(window, "stats.hcluster", source(window, *cols), params={"method": "ward", "nclusters": 2})
    assert len(column(out.sheet, "Distance").values[:11]) == 11
    assert out.plot.settings["stat_plot"]["kind"] == "dendrogram"
    assert set(column(window.sheet, "HClust_Cluster").values) == {1.0, 2.0}
    out = analysis.execute(window, "stats.kmeans", source(window, *cols), params={"k": 2})
    assert list(column(out.sheet, "Size").values[:2]) == pytest.approx(
        [(column(window.sheet, "KMeans_Cluster").values == j).sum() for j in (1.0, 2.0)])
    out = analysis.execute(window, "stats.lda", source(window, "G", *cols),
                           {"g": column(window.sheet, "G"), "cols": [column(window.sheet, n) for n in cols]})
    # The group column has 10 rows, so the analysis uses the first 10 rows.
    assert value_of(out.sheet, "Item", "Observations", "Value") == 10
    assert len(column(window.sheet, "LDA_Predicted").values) == 10
    out = analysis.execute(window, "stats.pls", source(window, *cols),
                           {"y": column(window.sheet, "P1"), "xs": [column(window.sheet, "P2"), column(window.sheet, "P3")]},
                           {"ncomp": 2, "standardize": False})
    ols = np.linalg.lstsq(np.c_[np.ones(12), b, c], a, rcond=None)[0]
    assert list(column(out.sheet, "Coefficient").values[:2]) == pytest.approx(list(ols[1:]))
    assert value_of(out.sheet, "Item", "Intercept", "Value") == pytest.approx(ols[0])
    out = analysis.execute(window, "stats.corrmatrix", source(window, *cols), params={"method": "spearman"})
    assert column(out.sheet, "P1").values[0] == pytest.approx(1.0)
    assert len(column(out.sheet, "Pair X").values) == 3


def test_multivariate_errors_are_reported(window):
    multivariate_columns(window)
    sh = window.sheet
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "stats.pca", source(window, "P1"))
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "stats.kmeans", source(window, "P1", "P2"), params={"k": 99})
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "stats.lda", source(window, "G"), {"g": column(sh, "G"), "cols": [column(sh, "G")]})
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "stats.pls", source(window, "P1"),
                         {"y": column(sh, "P1"), "xs": [column(sh, "P1"), column(sh, "P2")]})


def test_fwhm_of_a_unit_gaussian(window):
    x = np.linspace(-8, 8, 1601)
    window.sheet.columns += [Column("GX", x, role="X"), Column("GY", np.exp(-x ** 2 / 2))]
    out = analysis.execute(window, "peaks.fwhm", source(window, "GX", "GY"))
    assert len(column(out.sheet, "FWHM").values) == 1
    assert column(out.sheet, "FWHM").values[0] == pytest.approx(2 * np.sqrt(2 * np.log(2)), abs=0.01)
    assert column(out.sheet, "Center").values[0] == pytest.approx(0.0, abs=0.01)


def test_freq2d_counts_match_histogram2d(window):
    rng = np.random.default_rng(5)
    a = rng.uniform(0, 5, 300)
    b = rng.uniform(0, 4, 300)
    window.sheet.columns += [Column("FA", a), Column("FB", b)]
    params = {"mode": "manual", "stat": "count", "xstart": 0.0, "xstep": 1.0, "xcount": 5,
              "ystart": 0.0, "ystep": 2.0, "ycount": 2}
    out = analysis.execute(window, "stats.freq2d", source(window, "FA", "FB"), params=params)
    want, _, _ = np.histogram2d(a, b, bins=[np.arange(0, 6.0), np.arange(0, 6.0, 2.0)])
    got = np.column_stack([c.values for c in out.sheet.columns[1:]])
    assert got.shape == want.shape == (5, 2)
    assert got == pytest.approx(want)
    assert got.sum() == 300


def test_hcluster_uses_sheet_row_numbers_with_a_missing_row(window):
    a = np.array([1.0, 1.2, np.nan, 5.0, 5.1, 9.0, 9.3, 1.1])
    b = np.array([2.0, 2.1, 2.0, 6.0, 6.2, 1.0, 1.2, 2.2])
    window.sheet.columns += [Column("HA", a), Column("HB", b)]
    out = analysis.execute(window, "stats.hcluster", source(window, "HA", "HB"))
    rows = {1, 2, 4, 5, 6, 7, 8}
    assert set(column(out.sheet, "Leaf Row").values) == rows
    joined = np.concatenate([column(out.sheet, "Joined A").values, column(out.sheet, "Joined B").values])
    assert {int(v) for v in joined if v <= len(a)} <= rows
    assert all(v > len(a) for v in joined if v not in rows and v != 3)
    assert 3 not in joined


# DOE

from xyplane.calc import doe, reliability as rel
from xyplane.ui.analysis_core import find_sheet
from xyplane.ui import doe_ops


def make_design(window, op_id, params=None):
    out = analysis.execute(window, op_id, source(window, "A"), params=params)
    book, sh = find_sheet(window.project, out.sheet.id)
    return book, sh


def design_source(book):
    return analysis.sheet_source(book, book.sheets[0])


def test_full_factorial_makes_a_design_book_and_undoes(window):
    stack = window.undo_stack
    before = len(window.folder.children)
    book, sh = make_design(window, "doe.full", {"factors": 3, "names": "T, P, C", "levels": "10/20, 1/3, 0/1"})
    assert len(window.folder.children) == before + 1
    assert [c.name for c in sh.columns] == ["Run order", "T", "P", "C", "Response"]
    assert len(sh.columns[0].values) == 8 and np.isnan(column(sh, "Response").values).all()
    assert sorted(set(column(sh, "T").values)) == [10.0, 20.0]
    assert book.meta["doe"] == doe.to_meta(doe.full_factorial([[10, 20], [1, 3], [0, 1]], ["T", "P", "C"]))
    assert not window.book.meta.get("analyses")
    assert book.meta["analyses"][0]["outputs"]["book"] == book.id
    stack.undo()
    assert len(window.folder.children) == before
    assert not window.book.meta.get("analyses")
    stack.redo()
    assert len(window.folder.children) == before + 1
    assert book.meta["analyses"][0]["outputs"]["book"] == book.id


def test_other_designs_are_created(window):
    for op_id, params, runs in (("doe.frac", {"factors": 4}, 8), ("doe.taguchi", {"array": "L9", "factors": 3}, 9),
                                ("doe.ccd", {"factors": 2, "center_points": 2, "ranges": "0/10, 5/15"}, 10),
                                ("doe.bbd", {"factors": 3}, 15)):
        book, sh = make_design(window, op_id, params)
        assert len(sh.columns[0].values) == runs, op_id
        assert doe.from_meta(book.meta["doe"]).n_runs == runs
    with pytest.raises(analysis.AnalysisError):
        make_design(window, "doe.full", {"factors": 3, "names": "A, B, Response"})


def test_factorial_analysis_effects_match_calc(window):
    book, sh = make_design(window, "doe.full", {"factors": 3})
    design = doe.from_meta(book.meta["doe"])
    y = 10 + 3 * design.coded[:, 0] - 2 * design.coded[:, 1] + 1.5 * design.coded[:, 0] * design.coded[:, 2]
    y = y + np.array([0.1, -0.2, 0.05, 0.0, -0.1, 0.15, 0.0, -0.05])
    column(sh, "Response").values[:] = y
    out = analysis.execute(window, "doe.factorial", design_source(book))
    want = doe.factorial_analysis(design, y)
    assert out.sheet in book.sheets
    assert list(column(out.sheet, "Effect").values) == pytest.approx(list(want["effects"]))
    assert list(column(out.sheet, "Term").values) == want["terms"]
    assert value_of(out.sheet, "Statistic", "R-Square", "Result") == pytest.approx(want["r2"])
    assert list(column(out.sheet, "Source").values)[0] == "Model"


def test_analysis_asks_for_the_responses(window):
    book, sh = make_design(window, "doe.full", {"factors": 2})
    with pytest.raises(analysis.AnalysisError, match="empty"):
        analysis.execute(window, "doe.factorial", design_source(book))
    with pytest.raises(analysis.AnalysisError, match="design table"):
        analysis.execute(window, "doe.factorial", source(window, "B"), inputs={"y": column(window.sheet, "B")})


def test_taguchi_and_response_surface_run(window):
    book, sh = make_design(window, "doe.taguchi", {"array": "L9", "factors": 4})
    design = doe.from_meta(book.meta["doe"])
    rng = np.random.default_rng(2)
    y1 = 5 + design.actual[:, 0] + rng.normal(0, 0.1, 9)
    y2 = y1 + rng.normal(0, 0.1, 9)
    column(sh, "Response").values[:] = y1
    sh.columns.append(Column("Repeat", y2))
    out = analysis.execute(window, "doe.taguchi_an", design_source(book), params={"kind": "nominal"})
    want = doe.taguchi_analysis(design, np.column_stack([y1, y2]), "nominal")
    assert list(column(out.sheet, "S/N Ratio").values) == pytest.approx(list(want["sn"]))
    assert list(column(out.sheet, "Rank").values) == list(want["rank"])
    with pytest.raises(analysis.AnalysisError):
        analysis.execute(window, "doe.taguchi_an", design_source(book), inputs={"ys": [column(sh, "Response")]},
                         params={"kind": "nominal"})

    book, sh = make_design(window, "doe.ccd", {"factors": 2, "center_points": 4, "ranges": "0/10, 20/40"})
    design = doe.from_meta(book.meta["doe"])
    x1, x2 = design.coded[:, 0], design.coded[:, 1]
    y = 50 + 4 * x1 + 2 * x2 - 3 * x1 ** 2 - 2 * x2 ** 2 + x1 * x2 + rng.normal(0, 0.05, design.n_runs)
    column(sh, "Response").values[:] = y
    out = analysis.execute(window, "doe.rsm", design_source(book))
    want = doe.rsm_fit(design, y)
    assert list(column(out.sheet, "Coefficient").values) == pytest.approx(list(want["coef"]))
    assert list(column(out.sheet, "Stationary Actual").values) == pytest.approx(list(want["stationary_actual"]))
    opt = analysis.execute(window, "doe.optimum", design_source(book))
    assert column(opt.sheet, "Actual").values[0] == pytest.approx(doe.rsm_optimize(want, "max", [(-1, 1)] * 2)["actual"][0])
    des = analysis.execute(window, "doe.desirability", design_source(book), params={"goals": "max"})
    assert 0 <= value_of(des.sheet, "Item", "Overall Desirability", "Value") <= 1
    from xyplane.plot import build_scene
    out = analysis.execute(window, "doe.surface", design_source(book), params={"n": 5})
    assert build_scene(out.plot, window.project).statistical.geometry[0] == "surface"
    record = book.meta["analyses"][-1]
    analysis.apply_record(window, book, record, form={"params": {**record["params"], "view": "contour"}})
    assert build_scene(out.plot, window.project).statistical.geometry[0] == "contour"
    window.undo_stack.undo()
    assert build_scene(out.plot, window.project).statistical.geometry[0] == "surface"
    window.undo_stack.redo()
    assert build_scene(out.plot, window.project).statistical.geometry[0] == "contour"


def test_design_plots_write_columns_and_graphs(window):
    book, sh = make_design(window, "doe.full", {"factors": 3})
    design = doe.from_meta(book.meta["doe"])
    y = 5 + 2 * design.coded[:, 0] + design.coded[:, 1] * design.coded[:, 2] + np.arange(8) * 0.01
    column(sh, "Response").values[:] = y
    graphs = lambda: [n for n in window.folder.children if isinstance(n, Graph)]
    out = analysis.execute(window, "doe.main", design_source(book))
    want = doe.main_effects_data(design, y)
    assert list(column(out.sheet, "A Mean").values) == pytest.approx(list(want["A"]["means"]))
    assert len(graphs()) == 1 and len(graphs()[0].settings["series"]) == 3
    assert graphs()[0].settings["series"][0]["kind"] == "line+symbol"
    window.undo_stack.undo()
    assert not graphs() and len(book.sheets) == 1
    window.undo_stack.redo()
    assert len(graphs()) == 1
    out = analysis.execute(window, "doe.inter", design_source(book))
    assert len(graphs()) == 2 and any(c.name.startswith("A*B") for c in out.sheet.columns)
    from xyplane.plot import build_scene
    out = analysis.execute(window, "doe.pareto", design_source(book))
    scene = build_scene(out.plot, window.project)
    assert scene.series[0].data.y == pytest.approx(column(out.sheet, "Absolute Effect").values)
    assert [series.name for series in scene.series[1:]] == ["ME", "SME"]
    assert scene.series[1].data.y[0] == pytest.approx(column(out.sheet, "Value").values[1])
    assert len(graphs()) == 3 and np.all(np.diff(column(out.sheet, "Absolute Effect").values) <= 0)
    ccd, csh = make_design(window, "doe.ccd", {"factors": 3})
    runs = np.arange(len(csh.columns[0].values))
    column(csh, "Response").values[:] = runs ** 0.5 + np.sin(runs)
    out = analysis.execute(window, "doe.surface", design_source(ccd), params={"n": 5})
    assert len(out.sheet.columns[0].values) == 5 and len(column(out.sheet, "Predicted").values) == 25


def test_modify_design_adds_center_points_and_randomizes(window):
    book, sh = make_design(window, "doe.full", {"factors": 2})
    window.open_item(book)
    assert window.commands.get("doe.randomize").is_enabled()
    assert doe_ops.add_center_points(window, book, 2) == 6
    assert len(sh.columns[0].values) == 6 and len(column(sh, "Response").values) == 6
    assert list(column(sh, "A").values[4:]) == [0.0, 0.0] and np.isnan(column(sh, "Response").values[5])
    assert doe.from_meta(book.meta["doe"]).meta["center_points"] == 2
    order = doe_ops.randomize_run_order(window, book, seed=3)
    assert sorted(order) == [1, 2, 3, 4, 5, 6] and list(column(sh, "Run order").values) == [float(v) for v in order]
    assert book.meta["doe"]["meta"]["randomized"] is True
    window.undo_stack.undo()
    assert list(column(sh, "Run order").values) == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    window.undo_stack.undo()
    assert len(sh.columns[0].values) == 4 and book.meta["doe"]["meta"]["center_points"] == 0
    window.open_item(window.book)
    assert not window.commands.get("doe.randomize").is_enabled()


# Reliability

LIFE = np.array([105.0, 150.0, 210.0, 240.0, 310.0, 380.0, 450.0, 500.0, 520.0, 600.0])
CENS = np.array([0, 0, 0, 1, 0, 0, np.nan, 1, 0, 0.0])


def test_weibull_analysis_matches_calc_and_uses_the_censor_column(window):
    window.sheet.columns += [Column("LT", LIFE), Column("LC", CENS)]
    t, c = column(window.sheet, "LT"), column(window.sheet, "LC")
    out = analysis.execute(window, "rel.weibull", source(window, "LT"), inputs={"t": t, "c": c})
    want = rel.fit_life(LIFE, np.nan_to_num(CENS) != 0)
    assert value_of(out.sheet, "Parameter", "Shape (beta)", "Estimate") == pytest.approx(want["params"]["beta"])
    assert value_of(out.sheet, "Parameter", "Scale (eta)", "Estimate") == pytest.approx(want["params"]["eta"])
    assert value_of(out.sheet, "Statistic", "Censored", "Result") == 2
    plain = analysis.execute(window, "rel.weibull", source(window, "LT"), inputs={"t": t, "c": None})
    assert value_of(plain.sheet, "Parameter", "Shape (beta)", "Estimate") == pytest.approx(
        rel.fit_life(LIFE)["params"]["beta"])
    assert column(out.sheet, "B Life Time").values[0] == pytest.approx(want["bp"][0.1]["t"])


def test_probability_plot_writes_columns_and_a_graph(window):
    window.sheet.columns += [Column("LT", LIFE), Column("LC", CENS)]
    inputs = {"t": column(window.sheet, "LT"), "c": column(window.sheet, "LC")}
    out = analysis.execute(window, "rel.probplot", source(window, "LT"), inputs=inputs)
    want = rel.probability_plot(LIFE, np.nan_to_num(CENS) != 0)
    assert list(column(out.sheet, "Point Y").values) == pytest.approx(list(want["y"]))
    assert list(column(out.sheet, "Upper Y").values) == pytest.approx(list(want["band"]["y_hi"]))
    g = out.plot
    assert g is not None and g in window.folder.children
    assert window.current_editor().graph is g
    assert [s["kind"] for s in g.settings["series"]] == ["scatter", "line", "line", "line"]
    assert g.settings["layers"][0]["x_title"] == "Time"
    from xyplane.plot import build_scene
    scene = build_scene(g, window.project)
    assert scene.axes["y"].title == "Unreliability (%)"
    assert scene.axes["y"].labels
    for tick, label in zip(scene.axes["y"].ticks.major, scene.axes["y"].labels):
        assert tick == pytest.approx(np.log(-np.log1p(-float(label) / 100)))
    window.undo_stack.undo()
    assert g not in window.folder.children
    assert not window.all_editors("graph")
    window.undo_stack.redo()
    assert g in window.folder.children


def test_apply_opens_the_first_result_graph_from_the_analysis_panel(window, tmp_path):
    multivariate_columns(window)
    book_editor = window.open_item(window.book)
    window.commands.action("analysis.stats.pca").trigger()
    before = window.undo_stack.index()
    window.analysis_panel.apply_button.click()

    result = window.current_editor().graph
    assert result in window.folder.children and window.undo_stack.index() == before + 1
    assert window.all_editors("book") == [book_editor]
    path = tmp_path / "analysis-plot.xyp"
    assert window.save_project(path) and window.open_project(path)
    book, saved = window.project.root.children[0].children
    record = book.meta["analyses"][0]
    assert record["outputs"]["graph"] == saved.id == result.id
    editor = window.open_item(book)
    analysis.apply_record(window, book, record)
    assert window.current_editor() is editor and not window.all_editors("graph")
    assert window.project.root.children[0].children == [book, saved]


def test_other_reliability_items_run(window):
    rng = np.random.default_rng(4)
    stress = np.repeat([300.0, 320.0, 340.0], 6)
    life = rng.weibull(2.0, 18) * np.exp(-12 + 6000.0 / (stress + 273.15))
    sn_s = np.array([400.0, 400, 400, 350, 350, 350, 300, 300, 300, 250, 250])
    sn_n = np.array([2e4, 3e4, 2.5e4, 8e4, 6e4, 9e4, 3e5, 2e5, 4e5, 1e6, 1.2e6])
    stair_s = np.array([300.0, 310, 300, 310, 320, 310, 300, 310, 320, 310])
    stair_f = np.array([0.0, 1, 0, 0, 1, 1, 0, 1, 1, 0])
    unit = np.repeat([1.0, 2, 3, 4], 4)
    tm = np.tile([0.0, 10, 20, 30], 4)
    deg = unit * 0.5 + tm * np.repeat([0.2, 0.25, 0.3, 0.35], 4)
    window.sheet.columns += [Column("RS", stress), Column("RT", life), Column("NS", sn_s), Column("NN", sn_n),
                             Column("SS", stair_s), Column("SF", stair_f), Column("DU", unit), Column("DT", tm),
                             Column("DY", deg), Column("GT", np.cumsum(rng.exponential(10, 12)))]
    sh = window.sheet
    c = lambda n: column(sh, n)
    run = lambda op, inputs, params=None: analysis.execute(window, op, source(window, "RS"), inputs=inputs,
                                                          params=params)
    out = run("rel.compare", {"t": c("RT")})
    assert len(column(out.sheet, "AIC").values) == 3
    assert run("rel.rhplot", {"t": c("RT")}, {"plot": "hazard"}).plot is not None
    out = run("rel.alt", {"s": c("RS"), "t": c("RT")}, {"use_stress": 100.0})
    assert value_of(out.sheet, "Parameter", "Slope (b)", "Estimate") > 0
    fit = rel.basquin_fit(sn_s, sn_n)
    out = run("rel.basquin", {"s": c("NS"), "n": c("NN")})
    assert value_of(out.sheet, "Parameter", "m (N = C S^-m)", "Value") == pytest.approx(fit["m"])
    assert out.plot.settings["layers"][0]["x_scale"] == "log10"
    out = run("rel.staircase", {"s": c("SS"), "f": c("SF")})
    assert value_of(out.sheet, "Item", "Fatigue Limit (mean)", "Value") == pytest.approx(
        rel.fatigue_limit_staircase(stair_s, stair_f != 0)["mean"])
    out = run("rel.logistic", {"s": c("SS"), "f": c("SF")})
    assert column(out.sheet, "Value").values[0] == pytest.approx(
        rel.fatigue_limit_logistic(stair_s, stair_f != 0)["limit"])
    out = run("rel.degrade", {"u": c("DU"), "t": c("DT"), "y": c("DY")}, {"threshold": 10.0})
    assert len(column(out.sheet, "Pseudo Life").values) == 4
    out = run("rel.growth", {"t": c("GT")})
    assert value_of(out.sheet, "Parameter", "Failures", "Estimate") == 12
    window.sheet.columns += [Column("R1", [0.9, 0.8, 0.7]), Column("R2", [0.95, 0.9, 0.8])]
    out = run("rel.system", {"x": None, "rs": [c("R1"), c("R2")]}, {"structure": "parallel"})
    assert list(column(window.sheet, "System_R").values) == pytest.approx([0.995, 0.98, 0.94])


def test_show_on_graph_toggle_is_one_undo_step(window):
    g = decay_graph(window)
    panel, stack = window.analysis_panel, window.undo_stack
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    panel.apply()
    child = analysis.result_graph(window.project, panel.record())
    assert len(child.settings["series"]) == 2
    count = stack.count()
    panel.show_box.setChecked(False)
    assert len(child.settings["series"]) == 1 and stack.count() == count + 1
    assert child in list(iter_nodes(window.project.root)) and len(g.settings["series"]) == 1
    assert "D_Smooth" in [c.name for c in window.sheet.columns]
    assert panel.record()["show"] is False and panel.status(panel.record()) == "Applied"
    panel.show_box.setChecked(True)
    assert len(child.settings["series"]) == 2 and stack.count() == count + 2
    assert child.settings["series"][1]["y"] == "D_Smooth"
    stack.undo()
    assert len(child.settings["series"]) == 1 and panel.record()["show"] is False
    stack.undo()
    assert len(child.settings["series"]) == 2 and panel.record()["show"] is True
    stack.redo()
    assert len(child.settings["series"]) == 1 and len(g.settings["series"]) == 1


def test_show_on_graph_after_an_apply_without_it_makes_the_result_graph(window):
    g = decay_graph(window)
    panel, stack = window.analysis_panel, window.undo_stack
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    panel.show_box.setChecked(False)
    panel.apply()
    assert analysis.result_graph(window.project, panel.record()) is None
    count = stack.count()
    panel.show_box.setChecked(True)
    child = analysis.result_graph(window.project, panel.record())
    assert child is not None and [s["y"] for s in child.settings["series"]] == ["D", "D_Smooth"]
    assert stack.count() == count + 1 and len(g.settings["series"]) == 1
    stack.undo()
    assert child not in list(iter_nodes(window.project.root))
    assert analysis.result_graph(window.project, panel.record()) is None


def test_result_graph_panel_shows_and_changes_the_analysis_that_made_it(window):
    g = decay_graph(window)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    panel.apply()
    rec = panel.record()
    child = analysis.result_graph(window.project, rec)
    ed = window.open_item(child)
    assert panel.view is child and panel.owner is g and panel.record() is rec
    assert panel.picker.itemData(0, analysis_panel_mod.NAME_ROLE) == f"{rec['name']} (from {g.name})"
    assert ed.overlays == [{"series": 1, "width": 3.0}]
    panel.fields["npts"][1].setValue(9)
    assert preview_curves(ed) and panel.status(panel.record()) == "Changed"
    panel.apply()
    rec = panel.record()
    assert window.current_editor() is ed and len(g.settings["series"]) == 1
    assert column(window.sheet, "D_Smooth").comments == "9 pts SG smooth of D"
    assert analysis.result_graph(window.project, rec) is child and len(child.settings["series"]) == 2
    # An analysis of the result graph itself comes after the one that made it.
    own = analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert [r["id"] for r in panel.records()] == [rec["id"], own["id"]] and panel.owner is child
    assert own in child.settings["analyses"] and len(g.settings["analyses"]) == 1
    panel.select(rec["id"])
    panel.remove()
    assert [r["id"] for r in panel.records()] == [own["id"]] and not g.settings.get("analyses")


def _tree_parent(window, node):
    parent = window._tree_items[node.id].parent()
    return parent.data(0, Qt.UserRole) if parent is not None else None


def test_result_graph_sits_under_its_graph_in_the_tree(window):
    g = decay_graph(window)
    panel, stack = window.analysis_panel, window.undo_stack
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    panel.apply()
    child = analysis.result_graph(window.project, panel.record())
    folder = window.parent_folder(g)
    assert window.parent_folder(child) is folder and _tree_parent(window, child) is g
    assert window._tree_items[g.id].isExpanded() and window.folder_of(child) is folder
    assert window._tree.drop_folder(window._tree.visualItemRect(window._tree_items[child.id]).center()) is folder
    panel.remove()
    assert _tree_parent(window, child) is folder and child in list(iter_nodes(window.project.root))
    stack.undo()
    assert _tree_parent(window, child) is g
    window.push_remove_nodes([g])
    assert _tree_parent(window, child) is folder
    stack.undo()
    assert _tree_parent(window, child) is g


def test_tree_links_a_result_graph_to_its_books_and_graphs(window):
    g = decay_graph(window)
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    child = analysis.result_graph(window.project, g.settings["analyses"][0])
    window.open_item(child)
    window.open_item(g)
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    other = analysis.result_graph(window.project, g.settings["analyses"][1])
    tree = window._tree
    tree.setCurrentItem(window._tree_items[child.id])
    assert tree.links == [(child.id, [window.book.id, g.id])]
    tree.setCurrentItem(window._tree_items[g.id])
    assert tree.links == [(g.id, [window.book.id, child.id, other.id])]


def test_graph_fold_arrow_sits_after_the_name(window):
    from PySide6.QtTest import QTest
    g = decay_graph(window)
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    window.show()
    QApplication.processEvents()
    tree, item = window._tree, window._tree_items[g.id]
    assert tree.arrow_after_name(item) and item.isExpanded()
    arrow = tree.name_arrow_rect(item)
    name = tree.text_rect(item)
    assert arrow.left() == name.left() + tree.fontMetrics().horizontalAdvance(g.name) + tree.NAME_ARROW_GAP
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=arrow.center())
    assert not item.isExpanded()
    QTest.mouseDClick(tree.viewport(), Qt.LeftButton, pos=arrow.center())
    assert tree.state() != tree.State.EditingState
    folded = item.isExpanded()
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=tree.icon_rect(item).center() - QPoint(14, 0))
    assert tree.currentItem() is item and item.isExpanded() == folded
    item.setText(0, "A long graph name that does not fit in the tree")
    assert tree.shown_name(item).endswith("…") and tree.name_arrow_rect(item).right() <= name.right()


def test_result_graph_moves_with_its_graph_and_not_alone(window):
    g = decay_graph(window)
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    child = analysis.result_graph(window.project, g.settings["analyses"][0])
    other = Folder("Other")
    window.push_add_nodes([other], "Add folder", folder=window.project.root)
    assert not window._tree.can_move([child.id], other)
    assert window.push_move_nodes([child], other) == []
    assert window._tree.can_move([g.id, child.id], other)
    window.push_move_nodes([g], other)
    assert window.parent_folder(g) is other and window.parent_folder(child) is other
    assert _tree_parent(window, child) is g
    window.undo_stack.undo()
    assert window.parent_folder(child) is window.parent_folder(g) is not other and _tree_parent(window, child) is g


def test_table_only_analysis_of_a_graph_makes_no_result_graph(window):
    g = decay_graph(window)
    out = analysis.execute(window, "stats.describe", analysis.source_from_window(window))
    assert out.plot is None and out.sheet is not None
    assert [n for n in iter_nodes(window.project.root) if isinstance(n, Graph)] == [g]


def test_overlay_preview_is_skipped_for_ops_without_curves(window, monkeypatch):
    from xyplane.ui import analysis_panel
    decay_graph(window)
    calls = []
    real = analysis_panel.run_op
    monkeypatch.setattr(analysis_panel, "run_op", lambda *a, **k: calls.append(a[1].id) or real(*a, **k))
    analysis.run_command(window, analysis.OPS["stats.describe"])
    window.analysis_panel.refresh()
    assert calls == []
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    assert "signal.smooth" in calls


def _graph_result(window):
    sh = window.sheet
    g = graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line")
    out = analysis.execute(window, "fit.nl", analysis.source_from_window(window), params={"model": "ExpDec1"})
    editor = window.current_editor()
    assert editor.book is window.book and editor.sheet is out.sheet
    return g, out.sheet, editor


@pytest.mark.parametrize("placement", ["closed", "open", "split"])
def test_applying_graph_analysis_opens_result_next_to_source(window, placement):
    book_editor = window.open_item(window.book) if placement != "closed" else None
    g = decay_graph(window)
    graph_editor = window.current_editor()
    window.new_item("note")
    if placement == "split":
        assert window.split_tab(graph_editor, "right")
    window.open_item(g)
    area_count = len(window.tab_areas)
    analysis.run_command(window, analysis.OPS["fit.nl"])
    stack = window.undo_stack
    before = stack.index()
    window.analysis_panel.apply_button.click()

    editor = window.current_editor()
    assert editor.book is window.book and (book_editor is None or book_editor is editor)
    assert len(window.tab_areas) == area_count
    area = next(area for area in window.tab_areas if area.indexOf(graph_editor) >= 0)
    result_index = area.indexOf(graph_editor) + 1
    assert area.widget(result_index) is editor and editor.sheet.origin["owner"] == g.id
    # The tab keeps the book name, so the book stays known; the tip names the analysis.
    assert area.tabText(result_index) == window.book.name != editor.sheet.name
    assert area.tabToolTip(result_index) == f"{window.book.name} · Nonlinear Fit"
    assert stack.index() == before + 1
    stack.undo()
    assert area.tabText(result_index) == window.book.name and len(window.book.sheets) == 1
    stack.redo()
    assert len(window.book.sheets) == 2 and len(window.all_editors("book")) == 1


def test_result_sheet_tab_shows_the_result_icon(window):
    decay_graph(window)
    analysis.run_command(window, analysis.OPS["fit.nl"])
    window.analysis_panel.apply_button.click()
    tabs = window.current_editor().tabs
    assert [tabs.tabIconName(i) for i in range(tabs.count())] == ["", "Result"]
    assert tabs._tabs[0].icon().isNull() and not tabs._tabs[1].icon().isNull()
    window.undo_stack.undo()
    assert [tabs.tabIconName(i) for i in range(tabs.count())] == [""]


@pytest.mark.parametrize("placement", ["detached graph", "detached book", "overview"])
def test_result_opens_with_detached_windows_or_overview(window, placement):
    g = decay_graph(window)
    src = analysis.source_from_window(window)
    graph_editor = window.current_editor()
    detached = None
    if placement == "detached graph":
        detached = window.detach_tab(graph_editor)
    elif placement == "detached book":
        detached = window.detach_tab(window.open_item(window.book))
    else:
        board_ui.install(window)
        assert window.set_overview(True)
    out = analysis.execute(window, "fit.nl", src, params={"model": "ExpDec1"})
    editor = window.current_editor()
    assert editor.book is window.book and editor.sheet is out.sheet
    if detached is not None:
        assert detached in window.detached_windows
        assert detached.editor is (graph_editor if placement == "detached graph" else editor)
    else:
        assert not window.overview_active
    editor.source_button.click()
    assert window.current_editor() is graph_editor


def test_detached_graph_has_its_own_analysis_panel(window):
    g = decay_graph(window)
    main_panel, editor = window.analysis_panel, window.current_editor()
    win = window.detach_tab(editor)
    panel = win.analysis_panel
    assert panel is not None and panel is not main_panel and panel.owner is g
    assert window._analysis.widget is not main_panel or main_panel.owner is not g
    assert win.analysis.widget is panel and win.analysis.collapsed
    rec = analysis.run_command(window, analysis.OPS["fit.nl"])
    assert not window.analysis_expanded and not win.analysis.collapsed
    assert panel.current == rec["id"] and panel.picker.count() == 1
    assert [o for o in editor.overlays if "series" not in o]
    # The form of the detached panel works on the detached editor.
    panel.apply_button.click()
    assert panel.record()["applied"] is not None
    window.return_to_main(win)
    assert win.analysis_panel is None and panel._disposed
    assert not [o for o in editor.overlays if "series" not in o]
    assert main_panel.owner is g and window._analysis.widget is main_panel


def test_panel_goes_to_the_detached_window_only_for_its_own_owner(window):
    g = decay_graph(window)
    main_panel, editor = window.analysis_panel, window.current_editor()
    win = window.detach_tab(editor)
    assert window.active_detached_window is win
    # The owner is the book, not the graph of the active detached window: the main panel shows it.
    main_panel.show_record(window.book, "none")
    assert main_panel.owner is window.book and win.analysis_panel.owner is g
    rec = analysis.run_command(window, analysis.OPS["fit.nl"])
    assert win.analysis_panel.current == rec["id"] and main_panel.owner is window.book


def test_closing_a_detached_graph_retires_its_panel(window):
    g = decay_graph(window)
    editor = window.current_editor()
    win = window.detach_tab(editor)
    panel = win.analysis_panel
    analysis.run_command(window, analysis.OPS["fit.nl"])
    assert [o for o in editor.overlays if "series" not in o]
    hooks = list(window.data_edit_hooks)
    window.close_item(g)
    assert window.detached_windows == [] and panel._disposed and win.analysis_panel is None
    assert panel._hook not in window.data_edit_hooks and len(window.data_edit_hooks) == len(hooks) - 1
    assert not [o for o in editor.overlays if "series" not in o]


def test_result_sheet_shows_source_line(window):
    g, result, editor = _graph_result(window)
    assert result.name == f"{g.name} · Nonlinear Fit 1"
    assert result.origin["owner"] == g.id
    assert not editor.source_bar.isHidden()
    assert editor.source_label.text() == f"From {g.name} · Sheet1 (A, D)"
    assert editor.source_button.text() == "Show graph" and editor.source_button.isEnabled()
    assert not any("From " in c.comments for c in result.columns)
    editor.sheet_index = 0
    editor.after_restore()
    assert editor.source_bar.isHidden()


def test_show_graph_opens_the_tab_and_selects_the_record(window):
    g, result, editor = _graph_result(window)
    editor.source_button.click()
    assert window.current_editor().graph is g
    panel = window.analysis_panel
    assert panel.owner is g and panel.current == result.origin["record"]
    assert window.analysis_expanded


def test_show_graph_of_a_book_analysis_goes_to_the_input_sheet(window):
    out = analysis.execute(window, "fit.linear", source(window, "A", "B"))
    editor = window.open_item(window.book)
    editor.sheet_index = window.book.sheets.index(out.sheet)
    editor.after_restore()
    assert editor.source_label.text() == "From Book1 · Sheet1 (A, B)"
    editor.source_button.click()
    assert window.current_editor() is editor and editor.sheet is window.sheet
    assert window.analysis_panel.owner is window.book


def test_source_deleted_keeps_the_result_and_comes_back_with_the_graph(window):
    g, result, editor = _graph_result(window)
    parent = window.parent_folder(g)
    window.remove_nodes([g])
    assert editor.source_label.text() == "Source deleted"
    assert not editor.source_button.isEnabled() and not editor.source_bar.isHidden()
    assert result in window.book.sheets
    window.add_nodes(parent, [g])
    assert editor.source_label.text().startswith("From ") and editor.source_button.isEnabled()


def test_source_line_survives_save_and_open(window, tmp_path):
    g, result, _ = _graph_result(window)
    path = tmp_path / "r.xyp"
    xypfile.save(window.project, path)
    loaded = xypfile.load(path)
    folder = loaded.root.children[0]
    book = folder.children[0]
    sh = book.sheets[1]
    assert sh.origin == result.origin
    info = analysis.origin_info(loaded, sh)
    assert info["alive"] and info["text"] == f"From {g.name} · Sheet1 (A, D)"
    folder.children[:] = [n for n in folder.children if not isinstance(n, Graph)]
    assert analysis.origin_info(loaded, sh) == {"alive": False, "text": "Source deleted", "owner": None, "record": None}


# Review fixes

def test_source_line_follows_rename_remove_and_undo(window):
    out = analysis.execute(window, "fit.linear", source(window, "A", "B"))
    editor = window.open_item(window.book)
    editor.sheet_index = window.book.sheets.index(out.sheet)
    editor.after_restore()
    stack = window.undo_stack
    assert editor.source_label.text() == "From Book1 · Sheet1 (A, B)"
    col = column(window.sheet, "A")
    editor.sheet_index = 0
    editor._commit("Rename column", lambda: setattr(col, "name", "AA"))
    editor.sheet_index = window.book.sheets.index(out.sheet)
    editor.after_restore()
    assert editor.source_label.text() == "From Book1 · Sheet1 (AA, B)"
    stack.undo()
    assert editor.source_label.text() == "From Book1 · Sheet1 (A, B)"
    window.analysis_panel.set_owner(window.book)
    window.analysis_panel.select(window.book.meta["analyses"][0]["id"])
    window.analysis_panel.remove()
    assert editor.source_label.text() == "Source deleted"
    stack.undo()
    assert editor.source_label.text() == "From Book1 · Sheet1 (A, B)"


def test_source_text_is_not_searched_again_on_selection(window, monkeypatch):
    out = analysis.execute(window, "fit.linear", source(window, "A", "B"))
    editor = window.open_item(window.book)
    editor.sheet_index = window.book.sheets.index(out.sheet)
    editor.after_restore()
    calls = []
    real = analysis.origin_info
    monkeypatch.setattr(analysis, "origin_info", lambda *a: calls.append(a) or real(*a))
    editor._on_selection()
    editor._update_panel()
    assert calls == []
    window.undo_stack.undo()
    assert calls


def test_design_is_created_without_an_open_book_and_undoes(window):
    window.close_item(window.book)
    assert window.current_editor() is None
    assert window.commands.get("analysis.doe.full").is_enabled()
    before = len(window.folder.children)
    out = analysis.execute(window, "doe.full", None, params={"factors": 2})
    book, _ = find_sheet(window.project, out.sheet.id)
    assert len(window.folder.children) == before + 1
    assert book.meta["analyses"][0]["outputs"]["book"] == book.id
    window.undo_stack.undo()
    assert len(window.folder.children) == before
    window.undo_stack.redo()
    assert len(window.folder.children) == before + 1 and book.meta["analyses"][0]["op"] == "doe.full"


def test_run_command_for_a_design_moves_its_record_to_the_new_book(window):
    window.close_item(window.book)
    record = analysis.run_command(window, analysis.OPS["doe.full"])
    assert record is not None and window.book.meta["analyses"][0]["id"] == record["id"]
    before = len(window.folder.children)
    window.analysis_panel.apply()
    assert len(window.folder.children) == before + 1
    assert not window.book.meta.get("analyses")
    book = window.folder.children[-1]
    assert [r["id"] for r in book.meta["analyses"]] == [record["id"]]
    window.undo_stack.undo()
    assert [r["id"] for r in window.book.meta["analyses"]] == [record["id"]]


def test_create_design_from_an_empty_project(window, tmp_path):
    window._set_project(Project(), None)
    stack = window.undo_stack
    window.commands.action("analysis.doe.full").trigger()
    panel = window.analysis_panel
    assert panel.record()["op"] == "doe.full" and window.analysis_expanded
    panel.fields["factors"][1].setValue(2)
    panel.fields["names"][1].setText("Temperature, Pressure")
    assert not window.project.root.children and stack.count() == 0 and not window.isWindowModified()

    panel.apply_button.click()
    # A design book does not lie right under the project, so the same step made a folder for it.
    folder, = window.project.root.children
    book, = folder.children
    assert window.current_editor().book is book
    assert [c.name for c in book.sheets[0].columns] == ["Run order", "Temperature", "Pressure", "Response"]
    assert stack.index() == 1
    stack.undo()
    assert not window.project.root.children
    stack.redo()
    assert window.project.root.children[0].children[0] is book
    path = tmp_path / "design.xyp"
    assert window.save_project(path) and window.open_project(path)
    saved, = window.project.root.children[0].children
    assert saved.meta["doe"] == book.meta["doe"]


def test_reapplying_a_design_rejects_a_user_column_name_collision(window):
    book, sh = make_design(window, "doe.full", {"factors": 2})
    editor = window.current_editor()
    supplied = Column("Temperature", [3.0, 4.0, 5.0, 6.0])
    editor._commit("Add measured column", lambda: sh.columns.append(supplied))
    editor._commit("Edit input", lambda: supplied.values.fill(0))
    stack = window.undo_stack
    stack.undo()
    names = [c.name for c in sh.columns]
    index = stack.index()
    saved_plan = copy.deepcopy(book.meta["doe"])
    with pytest.raises(analysis.AnalysisError, match="column named 'Temperature' already exists"):
        analysis.apply_record(window, book, book.meta["analyses"][0],
                              form={"params": {"factors": 2, "names": "Temperature, Pressure"}})
    assert stack.index() == index and stack.canRedo()
    assert [c.name for c in sh.columns] == names and book.meta["doe"] == saved_plan
    assert list(column(sh, "Temperature").values) == [3.0, 4.0, 5.0, 6.0]


def test_applying_a_design_record_again_updates_the_book_in_place(window):
    book, sh = make_design(window, "doe.full", {"factors": 2})
    count = len(window.folder.children)
    column(sh, "Response").values[:] = [1.0, 2.0, 3.0, 4.0]
    record = book.meta["analyses"][0]
    stack = window.undo_stack
    steps = stack.count()
    analysis.apply_record(window, book, record, form={"params": {"factors": 2, "names": "T, P"}})
    assert len(window.folder.children) == count and stack.count() == steps + 1
    assert [c.name for c in sh.columns] == ["Run order", "T", "P", "Response"]
    assert list(column(sh, "Response").values) == [1.0, 2.0, 3.0, 4.0]
    assert book.meta["doe"] == doe.to_meta(doe.full_factorial([2, 2], ["T", "P"]))
    assert "kept" in window.statusBar().currentMessage()
    analysis.apply_record(window, book, book.meta["analyses"][0], form={"params": {"factors": 3}})
    assert len(sh.columns[0].values) == 8 and [c.name for c in sh.columns][-1] == "Response"
    assert np.isnan(column(sh, "Response").values).all() and "cleared" in window.statusBar().currentMessage()
    stack.undo()
    assert len(sh.columns[0].values) == 4 and list(column(sh, "Response").values) == [1.0, 2.0, 3.0, 4.0]
    assert [c.name for c in sh.columns] == ["Run order", "T", "P", "Response"]


@pytest.mark.parametrize("count", [6, 7, 8])
def test_saved_l16_keeps_legacy_assignment_and_response_alignment(window, tmp_path, count):
    book, sh = make_design(window, "doe.taguchi", {"array": "L16", "factors": count})
    columns = [1, 2, 4, 8, 15, 3, 5, 6][:count]
    legacy = doe.randomize_run_order(doe.taguchi("L16", columns=columns), seed=9)
    book.meta["doe"] = doe.to_meta(legacy)
    order = np.argsort(legacy.run_order)
    sh.columns[0].values = legacy.run_order[order].astype(float)
    for i, factor in enumerate(legacy.names):
        column(sh, factor).values = legacy.actual[order, i].copy()
    column(sh, "Response").values = (10 * order + 1).astype(float)
    old_values = {c.id: c.values.copy() for c in sh.columns}
    path = tmp_path / "legacy-l16.xyp"
    assert window.save_project(path) and window.open_project(path)
    saved = next(node for node in iter_nodes(window.project.root) if node.id == book.id)
    sheet = saved.sheets[0]
    assert saved.meta["doe"] == doe.to_meta(legacy)
    for col in sheet.columns:
        np.testing.assert_array_equal(col.values, old_values[col.id])

    window.open_item(saved)
    window.analysis_panel.apply_button.click()
    assert not window.analysis_panel.error.text()
    assert saved.meta["doe"] == doe.to_meta(legacy)
    for col in sheet.columns:
        np.testing.assert_array_equal(col.values, old_values[col.id])

    params = dict(saved.meta["analyses"][0]["params"], names=", ".join(f"Factor {i}" for i in range(count)))
    window.analysis_panel.fields["names"][1].setText(params["names"])
    window.analysis_panel.apply_button.click()
    assert saved.meta["doe"]["meta"]["columns"] == columns
    assert sheet.columns[1].name == "Factor 0"
    for col in sheet.columns:
        np.testing.assert_array_equal(col.values, old_values[col.id])
    window.undo_stack.undo()
    assert saved.meta["doe"] == doe.to_meta(legacy) and sheet.columns[1].name == "A"
    window.undo_stack.redo()
    assert sheet.columns[1].name == "Factor 0"


def test_show_toggle_error_goes_to_the_panel_and_unchecks(window, monkeypatch):
    from xyplane.ui import analysis_panel
    decay_graph(window)
    panel = window.analysis_panel
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    panel.apply()

    def fail(*a, **k):
        raise analysis.AnalysisError("The sheet of the analysis no longer exists.")

    monkeypatch.setattr(analysis_panel, "set_show", fail)
    panel.show_box.setChecked(False)
    assert panel.error.text() == "The sheet of the analysis no longer exists."
    assert panel.show_box.isChecked()


def test_result_graph_uses_the_spec_name(window):
    window.sheet.columns += [Column("LT", LIFE)]
    inputs = {"t": column(window.sheet, "LT")}
    first = analysis.execute(window, "rel.probplot", source(window, "LT"), inputs=inputs).plot
    second = analysis.execute(window, "rel.probplot", source(window, "LT"), inputs=inputs).plot
    assert (first.name, second.name) == ("Probability plot 1", "Probability plot 2")


def test_degradation_direction_is_passed_to_calc(window):
    unit = np.repeat([1.0, 2, 3], 4)
    tm = np.tile([0.0, 10, 20, 30], 3)
    y = 10 - tm * np.repeat([0.2, 0.25, 0.3], 4)
    window.sheet.columns += [Column("DU", unit), Column("DT", tm), Column("DY", y)]
    c = lambda n: column(window.sheet, n)
    inputs = {"u": c("DU"), "t": c("DT"), "y": c("DY")}
    out = analysis.execute(window, "rel.degrade", source(window, "DU"), inputs=inputs,
                           params={"threshold": 2.0, "direction": "decreasing"})
    want = rel.degradation_fit(unit, tm, y, 2.0, direction="decreasing")
    assert list(column(out.sheet, "Pseudo Life").values) == pytest.approx(list(want["t_star"]))
    assert [f.key for f in analysis.OPS["rel.degrade"].fields][2] == "direction"
    with pytest.raises(analysis.AnalysisError):
        analysis.OPS["rel.degrade"].resolve({"direction": "sideways"})


def test_design_analysis_checks_the_table_against_the_design(window):
    book, sh = make_design(window, "doe.full", {"factors": 2})
    column(sh, "Response").values[:] = [1.0, 2.5, 3.0, 4.5]
    analysis.execute(window, "doe.factorial", design_source(book))
    order = [3, 1, 0, 2]
    for c in sh.columns:
        c.values = c.values[order]
    analysis.execute(window, "doe.factorial", design_source(book))
    column(sh, "A").values[0] = 99.0
    with pytest.raises(analysis.AnalysisError, match="no longer matches its design"):
        analysis.execute(window, "doe.factorial", design_source(book))


def test_analysis_panel_rebuild_hides_widgets_and_apply_rebuilds_once(window, monkeypatch):
    g = decay_graph(window)
    panel = window.analysis_panel
    orig_build = panel._build_form
    orig_drop = panel._drop_layout
    builds = []
    visible_orphans = []
    import livewidgets
    before_top = set(livewidgets.top_level_widgets())

    def spy_build(*a, **k):
        builds.append(1)
        return orig_build(*a, **k)

    def spy_drop(layout):
        orig_drop(layout)
        for tl in livewidgets.top_level_widgets():
            if tl not in before_top and tl is not window and tl.isVisible():
                visible_orphans.append(tl)

    monkeypatch.setattr(panel, "_build_form", spy_build)
    monkeypatch.setattr(panel, "_drop_layout", spy_drop)

    analysis.run_command(window, analysis.OPS["fit.nl"])
    assert len(builds) == 1
    assert visible_orphans == []

    builds.clear()
    out = panel.apply()
    assert out is not None
    assert len(builds) <= 1
    assert visible_orphans == []

    # Panning/zooming axes on the graph does not rebuild the analysis form.
    ed = window.open_item(g)
    builds.clear()
    for step in range(3):
        ed.set_ranges({"x": [0.0 + step, 10.0 + step], "y": [0.0, 8.0]})
    assert builds == []
    assert visible_orphans == []

