import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

import xyplane
from xyplane.calc import fitter, regress
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.ui import analysis, analysis_ops, graph, sheet, statusbar, theme
from xyplane.ui.mainwindow import MainWindow

X = np.arange(1.0, 11.0)
DECAY = 5.0 * np.exp(-X / 4.0) + 1.0


@pytest.mark.parametrize("bad", [np.inf, np.nan])
def test_cond_returns_inf_for_nonfinite_jacobian(bad):
    A = np.array([[1.0, 2.0], [bad, 1.0], [3.0, 1.0]])
    assert fitter._cond(A) == float("inf")


def test_cond_returns_inf_on_linalg_error(monkeypatch):
    def boom(*a, **k):
        raise np.linalg.LinAlgError("SVD did not converge")
    monkeypatch.setattr(np.linalg, "cond", boom)
    assert fitter._cond(np.eye(2)) == float("inf")


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


@pytest.fixture
def window(qapp):
    book = Book("Book1", [Sheet("Sheet1", [Column("A", X, role="X"), Column("D", DECAY),
                                           Column("P", np.array([1.0, 0.0, 10.0, -2.0, np.nan, 100.0] * 2 + [5.0] * 4))])])
    w = MainWindow(Project(Folder("Project", [book])))
    sheet.install(w)
    graph.install(w)
    analysis.install(w)
    statusbar.install(w)
    w.show()
    w.book = book
    w.sheet = book.sheets[0]
    yield w
    w.setWindowModified(False)
    w.close()


def source(window, *names):
    sh = window.sheet
    return analysis.sheet_source(window.book, sh, [c for c in sh.columns if c.name in names])


def statistic(out, key):
    cols = {c.name: c for c in out.sheet.columns}
    keys = list(cols["Statistic"].values)
    return cols["Result"].values[keys.index(key)]


def test_nonlinear_fit_reports_convergence_and_condition(window):
    out = analysis.execute(window, "fit.nl", source(window, "A", "D"), params={"model": "ExpDec1"})
    assert statistic(out, "Converged (1 = Yes, 0 = No)") == 1
    assert int(statistic(out, "Iterations")) > 0
    cond = float(statistic(out, "Condition number"))
    assert np.isfinite(cond) and 1.0 <= cond < 1e12


def test_linear_fit_reports_design_matrix_condition(window):
    out = analysis.execute(window, "fit.linear", source(window, "A", "D"))
    assert np.isfinite(float(statistic(out, "Condition number")))
    keys = list(next(c for c in out.sheet.columns if c.name == "Statistic").values)
    assert not any(k.startswith("Converged") for k in keys)


def test_multiple_regression_reports_design_matrix_condition(window):
    out = analysis.execute(window, "fit.multi", source(window, "A", "D"),
                           {"y": next(c for c in window.sheet.columns if c.name == "D"),
                            "xs": [next(c for c in window.sheet.columns if c.name == "A")]})
    assert 1.0 <= float(statistic(out, "Condition number")) < 1e12
    r = regress.fitmr(DECAY, [X, 2 * X])
    assert r["diag"]["cond"] > analysis_ops.ILL_CONDITIONED
    assert "ill-conditioned" in analysis_ops._fit_warning(r)


def test_global_fit_reports_convergence_and_condition(window):
    window.sheet.columns.append(Column("E", 3.0 * np.exp(-X / 4.0) + 0.5))
    cols = {c.name: c for c in window.sheet.columns}
    out = analysis.execute(window, "fit.global", source(window, "A", "D", "E"),
                           {"x": cols["A"], "ys": [cols["D"], cols["E"]]}, {"model": "ExpDec1", "shared": "t1"})
    assert statistic(out, "Converged (1 = Yes, 0 = No)") == 1
    assert int(statistic(out, "Iterations")) > 0
    cond = float(statistic(out, "Condition number"))
    assert np.isfinite(cond) and 1.0 <= cond < 1e12


def test_ill_conditioned_polynomial_warns():
    x = np.linspace(1000.0, 1010.0, 12)
    y = np.sin(x)
    r = regress.fit_report(x, y, {"model": "Polynomial", "order": 9})
    assert r["diag"]["cond"] > analysis_ops.ILL_CONDITIONED
    assert "ill-conditioned" in analysis_ops._fit_warning(r)


def test_well_conditioned_fit_has_no_warning():
    x = np.arange(1.0, 11.0)
    r = regress.fit_report(x, 2 * x + 1, {"model": "Linear"})
    assert analysis_ops._fit_warning(r) == ""


def test_offset_x_linear_fit_is_not_flagged():
    x = 1e7 + np.arange(11.0)
    r = regress.fit_report(x, 2 * x + 1, {"model": "Linear"})
    assert r["diag"]["cond"] < analysis_ops.ILL_CONDITIONED
    assert analysis_ops._fit_warning(r) == ""


def test_condition_number_ignores_x_units():
    x = 1e7 + np.arange(11.0)
    y = 2 * x + 1
    a = regress.fit_report(x, y, {"model": "Linear"})["diag"]["cond"]
    b = regress.fit_report(x * 1000.0, y, {"model": "Linear"})["diag"]["cond"]
    assert abs(a - b) <= 1e-6 * a


def test_unconverged_fit_warns():
    assert "did not converge" in analysis_ops._fit_warning({"diag": {"converged": False, "cond": 3.0}})


def test_unidentifiable_parameter_is_not_reported_as_converged():
    # b and c only appear as b*c, so the Jacobian is rank deficient.
    cfg = {"model": "User", "user": {"name": "T", "expr": "a + b*c*x", "params": ["a", "b", "c"], "init": [0.0, 1.0, 1.0]}}
    x = np.arange(1.0, 11.0)
    r = fitter.fit(x, 3 * x + 1, cfg)
    assert "error" in r or r["diag"]["converged"] is False or r["diag"]["cond"] > analysis_ops.ILL_CONDITIONED


def user_fit(expr, names, y, init, x=X, **cfg):
    return fitter.fit(x, y, {"model": "User", "user": {"name": "T", "expr": expr, "params": names, "init": init}, **cfg})


# The result of the rounding error depends on the start values, so one start proves little.
STARTS = [(0.3, 0.7, 4.0), (1.0, 1.0, 1.0), (2.0, 0.2, 9.0), (5.0, 3.0, 0.6), (0.1, 8.0, 2.5)]


@pytest.mark.parametrize("start", STARTS)
@pytest.mark.parametrize("expr", ["a + b*c*x", "a + (b+c)*x"])
def test_parameters_that_cannot_be_told_apart_warn_from_any_start(expr, start):
    for y in (3 * X + 1, 3 * X + 1 + 0.3 * np.sin(7 * X)):
        assert analysis_ops._fit_warning(user_fit(expr, ["a", "b", "c"], y, list(start)))


def test_fixing_one_of_them_removes_the_warning():
    r = user_fit("a + b*c*x", ["a", "b", "c"], 3 * X + 1, [0.0, 1.0, 2.0], fixed={"c": 2.0})
    assert analysis_ops._fit_warning(r) == ""
    assert r["params"][1]["value"] == pytest.approx(1.5)


@pytest.mark.parametrize("start", STARTS)
def test_identifiable_user_fits_do_not_warn(start):
    a, b, c = start
    assert analysis_ops._fit_warning(user_fit("a + b*x", ["a", "b"], 3 * X + 1, [a, b])) == ""
    assert analysis_ops._fit_warning(user_fit("a + b*x", ["a", "b"], 3 * X + 1e6, [a, b])) == ""
    assert analysis_ops._fit_warning(user_fit("a + b*x + c*x^2", ["a", "b", "c"], X ** 2 + X + 1, [a, b, c])) == ""


TRUE = {"ExpDec1": [1, 5, 4], "ExpDec2": [1, 3, 1, 2, 5], "ExpGro1": [1, 5, 4], "Allometric1": [2, 1.5],
        "Boltzmann": [1, 5, 5, 1], "Logistic": [1, 5, 5, 3], "DoseResp": [1, 5, 5, 0.5], "Hill": [5, 4, 2],
        "Hill1": [1, 5, 4, 2], "MichaelisMenten": [5, 3], "SGompertz": [5, 4, 0.8], "Slogistic1": [5, 4, 0.8],
        "Gauss": [1, 5, 2, 6], "GaussAmp": [1, 5, 2, 6], "Lorentz": [1, 5, 2, 6]}


@pytest.mark.parametrize("scale", [1e-6, 1.0, 1e6])
@pytest.mark.parametrize("model", list(fitter.NL_MODELS))
def test_built_in_models_do_not_warn(model, scale):
    x = np.linspace(0.2, 12.0, 40)
    y = fitter.NL_MODELS[model]["f"](x, *TRUE[model]) * scale
    assert analysis_ops._fit_warning(fitter.fit(x, y, {"model": model})) == ""


def test_global_fit_warns_only_when_parameters_cannot_be_told_apart():
    sets = [(X, 3 * X + 1), (X, 3 * X + 2)]
    bad = fitter.global_fit(sets, "User", ["b", "c"], user={"name": "T", "expr": "a + b*c*x", "params": ["a", "b", "c"]})
    good = fitter.global_fit(sets, "User", ["b"], user={"name": "T", "expr": "a + b*x", "params": ["a", "b"]})
    assert analysis_ops._fit_warning(bad)
    assert analysis_ops._fit_warning(good) == ""


def test_result_sheet_origin_records_app_version(window):
    out = analysis.execute(window, "fit.linear", source(window, "A", "D"))
    assert out.sheet.origin["app_version"] == xyplane.__version__
    assert out.sheet.origin["owner"]
    again = analysis.execute(window, "calc.diff", source(window, "A", "D"), place="sheet", sheet_name="Slope")
    assert again.sheet.origin["app_version"] == xyplane.__version__


def test_points_not_drawn_on_a_log_axis_are_counted(window):
    g = Graph("G1", {"series": [{"book": "Book1", "sheet": "Sheet1", "x": "A", "y": "P", "kind": "scatter",
                                 "style": {}}]})
    window.project.root.children.append(g)
    g.settings["layers"] = [{"y_range": [1, 1000], "y_scale": "log10"}]
    ed = window.open_item(g)
    # 0 and -2 appear twice each; the empty cell (NaN) does not count.
    assert ed.scene is not None and ed.hidden_points == 4
    assert "4 points not shown" in statusbar.hidden_text(ed.hidden_points)
    assert window.status_items.hidden_label.text() == statusbar.hidden_text(4)
    g.settings["layers"] = [{"y_range": [-10, 1000], "y_scale": "linear"}]
    ed._invalidate()
    assert ed.scene is not None and ed.hidden_points == 0
    assert statusbar.hidden_text(0) == ""
