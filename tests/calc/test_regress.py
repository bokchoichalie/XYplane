import numpy as np
from scipy import stats as sst

from xyplane.calc import fitter, regress


def near(a, b, tol=1e-8):
    a, b = np.asarray(a, float), np.asarray(b, float)
    e = float(np.max(np.abs(a - b) / np.maximum(1, np.abs(b)))) if a.shape == b.shape else float("inf")
    assert e <= tol, f"{a} vs {b} (err {e:.3g})"


def test_fitmr():
    rng = np.random.default_rng(5)
    n = 15
    x1, x2, x3 = rng.uniform(0, 10, n), rng.uniform(-5, 5, n), rng.uniform(1, 3, n)
    ym = 2 + 0.5 * x1 - 1.2 * x2 + 3 * x3 + rng.standard_normal(n) * 0.7
    mr = regress.fitmr(ym, [x1, x2, x3])
    near([p["value"] for p in mr["params"]], [2.0338390696208783, 0.5359586764752873, -1.1558830871292216, 2.9053406132750212])
    near([p["se"] for p in mr["params"]], [0.8683283324604089, 0.07474267345586932, 0.07398043175829774, 0.4658480156798686])
    near([p["prob"] for p in mr["params"]], [0.03901738119429675, 1.8196138400744248e-05, 7.4144141311689405e-09, 6.378451953912404e-05], 1e-6)
    near([mr["stats"]["r2"], mr["stats"]["adj_r2"], mr["stats"]["root_mse"], mr["anova"][0]["f"]],
         [0.970384399058538, 0.9623074169835938, 0.8530497346194034, 120.14195278070456])
    mf = regress.fitmr(ym, [x1, x2, x3], True, 1)
    near([mf["stats"]["r2"], mf["stats"]["adj_r2"], mf["anova"][0]["f"], mf["anova"][2]["ss"]],
         [0.9949116919415393, 0.9936396149269241, 782.115925773962, 1775.8700129564697])


def test_linear_report():
    xl = np.arange(1, 11.0)
    yl = np.array([2.1, 3.9, 6.2, 7.8, 10.1, 12.2, 13.8, 16.1, 18.3, 19.7])
    rl = regress.fit_report(xl, yl, {"model": "Linear"})
    lr = sst.linregress(xl, yl)
    near(rl["params"][1]["t"], lr.slope / lr.stderr)
    near(rl["params"][1]["prob"], lr.pvalue, 1e-6)
    near(rl["anova"][0]["f"], (lr.slope / lr.stderr) ** 2)
    assert [a["name"] for a in rl["anova"]] == ["Model", "Error", "Total"] and rl["anova"][2]["df"] == 9
    near(rl["leverage"], 1 / 10 + (xl - xl.mean()) ** 2 / np.sum((xl - xl.mean()) ** 2))
    xg = np.linspace(-3, 3, 41)
    rg = regress.fit_report(xg, 1 + 4 * np.exp(-2 * (xg / 1.2) ** 2) + 0.05 * np.sin(np.arange(41)), {"model": "Gauss"})
    assert [a["name"] for a in rg["anova"]] == ["Regression", "Residual", "Uncorrected Total", "Corrected Total"]
    assert rg["anova"][0]["df"] == 3 and rg["anova"][1]["df"] == 37


def test_nonlinear_anova():
    r7 = np.random.default_rng(7)
    ex = np.linspace(0, 5, 15)
    ey = 1 + 4 * np.exp(-ex / 1.3) + 0.1 * r7.normal(0, 1, 15)
    an = regress.fit_report(ex, ey, {"model": "ExpDec1"})["anova"]
    assert [a["df"] for a in an] == [2, 12, 15, 14]
    near([a["ss"] for a in an], [19.91803815479787, 0.05287380870856699, 84.77586432959673, 19.97091196350644], 1e-8)
    near(an[0]["f"], 2260.253835457547, 1e-7)


def test_global_fit():
    r8 = np.random.default_rng(8)
    gx1 = np.linspace(0, 5, 12)
    y1 = 1 + 4 * np.exp(-gx1 / 1.3) + 0.1 * r8.normal(0, 1, 12)
    y2 = 0.5 + 2 * np.exp(-gx1 / 1.3) + 0.1 * r8.normal(0, 1, 12)
    gr = fitter.global_fit([(gx1, y1), (gx1, y2)], "ExpDec1", shared=["t1"])
    v = [p["value"] for p in gr["params"][0]] + [p["value"] for p in gr["params"][1]]
    e = [p["se"] for p in gr["params"][0]] + [p["se"] for p in gr["params"][1]]
    near(v, [1.0920649292552307, 3.7339413642757813, 1.213522883433745, 0.5116128791372461, 2.125948721059734, 1.213522883433745], 1e-7)
    near(e, [0.051845050491946765, 0.08524562909917494, 0.06175619512958586, 0.040585220374486, 0.08523313841827007, 0.06175619512958586], 1e-6)
    gl = gr["stats"]["global"]
    assert gl["n"] == 24 and gl["dof"] == 19
    near([gl["reduced_chisq"], gl["r2"], gl["adj_r2"]], [0.007711425668585745, 0.9943214044625603, 0.9931259106652046], 1e-8)
    near([s["rss"] for s in gr["stats"]["per"]], [0.06455840037451127, 0.0819586873286179], 1e-6)
    near([s["r2"] for s in gr["stats"]["per"]], [0.9956574090161352, 0.9832059618462363], 1e-8)
    assert [a["df"] for a in gr["anova"]] == [4, 19, 24, 23]
    near(gr["anova"][0]["f"], 831.7244360965069, 1e-7)
    near([d["value"] for d in gr["derived"][0]], [0.824047089388568, 0.8411499651970755], 1e-7)
