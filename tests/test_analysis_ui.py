import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from xyplane.calc import analysis as calc_analysis
from xyplane.calc import hypotest, regress, signals
from xyplane.model import Book, Column, Folder, Graph, Note, Project, Sheet
from xyplane.plot.data import ColumnIndex, resolve_series
from xyplane import xypfile
from xyplane.ui import analysis, graph, sheet, theme
from xyplane.ui import board as board_ui
from xyplane.ui.mainwindow import MainWindow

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


def source(window, *names):
    sh = window.sheet
    return analysis.sheet_source(window.book, sh, [c for c in sh.columns if c.name in names])


def column(sh, name):
    return next(c for c in sh.columns if c.name == name)


def value_of(sh, key_column, key, value_column):
    keys = list(column(sh, key_column).values)
    return float(column(sh, value_column).values[keys.index(key)])


def test_install_fills_menus(window):
    analyze = {a.text(): [i.text() for i in a.menu().actions()] for a in window.menu("Analyze").actions()}
    assert list(analyze) == ["Recent", "Fitting", "Signal", "Calculus", "Peaks", "Curves", "Data Reduction"]
    assert analyze["Fitting"] == ["Linear Fit\u2026", "Polynomial Fit\u2026", "Nonlinear Fit\u2026", "User Function Fit\u2026",
                                  "Multiple Regression\u2026", "Global Fit\u2026", "Simulate Curve\u2026"]
    assert analyze["Signal"][:3] == ["Smooth\u2026", "FFT\u2026", "IFFT\u2026"] and "Envelope\u2026" in analyze["Signal"]
    assert analyze["Calculus"][-1] == "Polygon Area\u2026" and "FWHM\u2026" in analyze["Peaks"]
    assert analyze["Data Reduction"] == ["By Group\u2026", "Evenly Spaced\u2026", "Duplicate X\u2026"]
    assert "Trace Interpolation\u2026" in analyze["Curves"] and "3D Interpolation\u2026" in analyze["Curves"]
    stat = {a.text(): [i.text() for i in a.menu().actions()] for a in window.menu("Statistics").actions()}
    assert list(stat) == ["Recent", "Descriptive", "Tests", "ANOVA"]
    assert "2D Frequency\u2026" in stat["Descriptive"] and "Distribution\u2026" in stat["Descriptive"]
    assert "Correlation Coefficient\u2026" in stat["Tests"]
    assert "Grubbs Test\u2026" in stat["Tests"] and "Two-Way ANOVA\u2026" in stat["ANOVA"]
    for name in ("DOE", "Reliability"):
        assert [a.text() for a in window.menu(name).actions()] == ["Not available yet"]
    assert not window.commands.get("doe.unavailable").is_enabled()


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


def test_graph_source_adds_series(window):
    sh = window.sheet
    g = graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line+symbol")
    assert len(g.settings["series"]) == 1
    src = analysis.source_from_window(window)
    assert src.graph is g and src.y is column(sh, "D") and src.x is column(sh, "A")
    out = analysis.execute(window, "fit.nl", src, params={"model": "ExpDec1"})
    series = g.settings["series"]
    assert len(series) == 2 and out.series == series[1:]
    fit = resolve_series(ColumnIndex(window.project), series[1])
    assert fit.ycol is column(sh, "D_Fit") and fit.xcol is column(sh, "D_FitX")
    assert fit.y.max() == pytest.approx(DECAY.max(), rel=0.05)
    names = [name for name, _ in window.current_editor().targets()]
    assert any("Series 2" in n for n in names)
    assert value_of(out.sheet, "Parameter", "t1", "Value") == pytest.approx(4.0, rel=1e-3)


def test_same_x_curve_series_uses_the_input_x(window):
    sh = window.sheet
    g = graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "B")], "line")
    analysis.execute(window, "signal.smooth", analysis.source_from_window(window))
    s = g.settings["series"][1]
    assert s["x_id"] == column(sh, "A").id and s["y"] == "B_Smooth"


def test_undo_and_redo_restore_book_and_graph(window):
    sh = window.sheet
    g = graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line")
    stack = window.undo_stack
    analysis.execute(window, "fit.nl", analysis.source_from_window(window), params={"model": "ExpDec1"})
    assert len(window.book.sheets) == 2 and len(sh.columns) == 7 and len(g.settings["series"]) == 2
    stack.undo()
    assert [s.name for s in window.book.sheets] == ["Sheet1"]
    assert [c.name for c in sh.columns] == ["A", "B", "C", "D", "G"]
    assert len(g.settings["series"]) == 1
    stack.redo()
    assert [s.name for s in window.book.sheets] == ["Sheet1", "FitNL1"]
    assert len(sh.columns) == 7 and len(g.settings["series"]) == 2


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

def decay_graph(window):
    sh = window.sheet
    return graph.create_graph(window, window.book, sh, [column(sh, "A"), column(sh, "D")], "line")


def test_menu_command_adds_a_preview_and_opens_the_panel(window):
    g = decay_graph(window)
    panel = window.analysis_panel
    assert not window.analysis_expanded
    assert panel.hint.text() == "No analyses yet. Use the Analyze menu." and not panel.hint.isHidden()
    rec = analysis.run_command(window, analysis.OPS["fit.nl"])
    assert window.analysis_expanded and window._analysis.widget is panel
    assert panel.owner is g and panel.current == rec["id"] and panel.hint.isHidden()
    assert panel.list.item(0).text() == "Nonlinear Fit 1  \u00b7  Preview"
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
    assert panel.status(rec) == "Applied" and panel.list.item(0).text().endswith("Applied")
    assert column(sh, "D_Smooth").comments == "9 pts SG smooth of D"
    assert len(g.settings["series"]) == 2 and out.series == g.settings["series"][1:]
    assert not panel.place.isEnabled()
    panel.fields["npts"][1].setValue(7)
    assert panel.status(panel.record()) == "Changed"
    panel.revert()
    assert panel.fields["npts"][1].value() == 9 and panel.status(panel.record()) == "Applied"
    smooth_id = column(sh, "D_Smooth").id
    panel.fields["npts"][1].setValue(7)
    panel.apply()
    assert column(sh, "D_Smooth").id == smooth_id and column(sh, "D_Smooth").comments == "7 pts SG smooth of D"
    assert len(g.settings["series"]) == 2 and len(sh.columns) == 6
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
    assert len(g.settings["series"]) == 2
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
        count, nodes = stack.count(), len(window.project.root.children)
        step()
        assert stack.count() == count + 1
        added = len(window.project.root.children)
        stack.undo()
        assert len(window.project.root.children) == nodes
        stack.redo()
        assert len(window.project.root.children) == added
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
    assert panel.owner is g and panel.list.count() == 1 and window._analysis.widget is panel
    window.open_item(window.book)
    assert panel.owner is window.book and panel.list.count() == 0 and not panel.hint.isHidden()
    analysis.execute(window, "stats.describe", analysis.source_from_window(window))
    assert [r["name"] for r in panel.records()] == ["Descriptive Statistics 1"]
    window.open_item(g)
    assert panel.owner is g and [r["name"] for r in panel.records()] == ["Smooth 1"]
    note = window.new_item("note")
    window.open_item(note)
    assert panel.owner is None and window._analysis.widget is None


def test_analysis_list_survives_the_xyp_file(window, tmp_path):
    g = decay_graph(window)
    analysis.execute(window, "fit.nl", analysis.source_from_window(window), params={"model": "ExpDec1"})
    analysis.run_command(window, analysis.OPS["signal.smooth"])
    path = tmp_path / "project.xyp"
    xypfile.save(window.project, path)
    project = xypfile.load(path)
    g2 = next(n for n in project.root.children if isinstance(n, Graph))
    w2 = MainWindow(project)
    try:
        sheet.install(w2)
        graph.install(w2)
        analysis.install(w2)
        w2.open_item(g2)
        panel = w2.analysis_panel
        assert [r["name"] for r in panel.records()] == ["Nonlinear Fit 1", "Smooth 1"]
        assert [panel.status(r) for r in panel.records()] == ["Applied", "Preview"]
        assert panel.list.count() == 2
        sh2 = next(n for n in project.root.children if isinstance(n, Book)).sheets[0]
        next(c for c in sh2.columns if c.name == "D").values = DECAY * 1.5
        panel.refresh()
        assert panel.list.item(0).text() == "Nonlinear Fit 1  \u00b7  Changed"
        panel.select(panel.records()[0]["id"])
        assert panel.apply() is not None
        assert len(g2.settings["series"]) == 2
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
    book2 = next(n for n in project.root.children if isinstance(n, Book))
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
        assert panel.list.item(0).text() == "Smooth 1  ·  Changed"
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
    assert panel.list.item(0).text().endswith("Input missing")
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
    assert window.analysis_panel.list.count() == 1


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
    assert names(g) == [] and panel.list.count() == 0
    stack.undo()
    assert g.settings["analyses"][0]["params"]["npts"] == 9 and panel.list.count() == 1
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
    assert window.book.meta["analyses"] == [] and panel.list.count() == 0
    stack.undo()
    assert window.book.meta["analyses"][0]["params"]["npts"] == 9 and panel.list.count() == 1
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
