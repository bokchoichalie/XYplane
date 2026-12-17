"""Checks of calc results against published certified values, closed-form hand
results, and independent numpy/scipy implementations.

Test names say which kind of reference is used: "certified" (NIST StRD values),
"exact" (analytic solution), or "crosscheck" (independent library, not a
certification).
"""
import numpy as np
import pytest
from scipy import optimize
from scipy import stats as sps

from xyplane.calc import fitter, hypotest, regress, stats


def rel(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return float(np.max(np.abs(a - b) / np.maximum(np.abs(b), 1e-300)))


def lre(a, b):
    """Log relative error: number of correct significant digits."""
    e = rel(a, b)
    return 16.0 if e == 0 else -np.log10(e)


# ---- descriptive statistics -------------------------------------------------

def test_certified_numacc1():
    d = stats.describe([10000001, 10000003, 10000002], ["mean", "sd"])
    assert lre(d["mean"], 10000002.0) >= 12
    assert lre(d["sd"], 1.0) >= 9


@pytest.mark.parametrize("name, base, mean, sd", [
    ("NumAcc2", 1.1, 1.2, 0.1),
    ("NumAcc3", 1000000.1, 1000000.2, 0.1),
    ("NumAcc4", 10000000.1, 10000000.2, 0.1),
])
def test_certified_numacc_large_offset(name, base, mean, sd):
    # NIST layout: one value at the mean, then 500 pairs at mean -/+ 0.1; n = 1001.
    x = [mean] + [base, base + 0.2] * 500
    d = stats.describe(x, ["n", "mean", "sd"])
    assert d["n"] == 1001
    assert lre(d["mean"], mean) >= 11
    # Floating-point representation of the inputs limits the digits at 1e7.
    assert lre(d["sd"], sd) >= 7


def test_crosscheck_describe_large_offset_small_variance():
    rng = np.random.default_rng(11)
    x = 1e7 + rng.normal(0, 1e-3, 500)
    d = stats.describe(list(x), ["mean", "sd", "sem", "var"])
    xl = x.astype(np.longdouble)
    sd = float(np.sqrt(np.sum((xl - xl.mean()) ** 2) / (len(x) - 1)))
    assert lre(d["sd"], sd) >= 8
    assert lre(d["var"], sd ** 2) >= 8
    assert lre(d["sem"], sd / np.sqrt(len(x))) >= 8


# ---- linear and polynomial regression ---------------------------------------

def _wampler_x():
    return np.arange(0.0, 21.0)


def test_certified_wampler1_polynomial_order5():
    x = _wampler_x()
    y = 1 + x + x ** 2 + x ** 3 + x ** 4 + x ** 5
    r = fitter.fit(x, y, {"model": "Polynomial", "order": 5})
    assert "error" not in r
    assert lre([p["value"] for p in r["params"]], np.ones(6)) >= 7
    assert r["stats"]["r2"] == pytest.approx(1.0, abs=1e-12)


def test_certified_wampler2_polynomial_order5():
    x = _wampler_x()
    cert = np.array([1, 0.1, 0.01, 0.001, 1e-4, 1e-5])
    y = np.vander(x, 6, increasing=True) @ cert
    r = fitter.fit(x, y, {"model": "Polynomial", "order": 5})
    assert "error" not in r
    assert lre([p["value"] for p in r["params"]], cert) >= 7
    assert r["stats"]["r2"] == pytest.approx(1.0, abs=1e-12)


def test_exact_line_with_known_residuals():
    # Residuals (+1, -1, -1, +1) at x = 0..3 are orthogonal to 1 and x, so the
    # fit is y = 2x + 1 with RSS = 4 and se(b) = sqrt(RSS/2 / Sxx) = sqrt(2/5).
    x = np.array([0.0, 1, 2, 3])
    y = 1 + 2 * x + np.array([1.0, -1, -1, 1])
    r = regress.fit_report(x, y, {"model": "Linear"})
    a, b = r["params"]
    assert lre(a["value"], 1.0) >= 12 and lre(b["value"], 2.0) >= 12
    assert lre(b["se"], np.sqrt(2 / 5)) >= 12
    assert lre(a["se"], np.sqrt(2 * (1 / 4 + 2.25 / 5))) >= 12
    assert lre(r["stats"]["rss"], 4.0) >= 12
    assert lre(r["stats"]["r2"], 1 - 4 / 24) >= 12
    assert lre(b["t"], 2 / np.sqrt(2 / 5)) >= 12


@pytest.mark.parametrize("order", [2, 4, 5, 6])
def test_crosscheck_polynomial_near_collinear(order):
    # Raw monomials over x in [10, 30] are nearly collinear; polyfit is the reference.
    rng = np.random.default_rng(order)
    x = np.linspace(10, 30, 41)
    y = 3 + 0.2 * x + 1e-3 * x ** 2 + rng.normal(0, 0.05, x.size)
    r = fitter.fit(x, y, {"model": "Polynomial", "order": order})
    assert "error" not in r
    ref = np.polynomial.polynomial.Polynomial.fit(x, y, order).convert().coef
    yhat = np.polynomial.polynomial.polyval(x, ref)
    got = np.vander(x, order + 1, increasing=True) @ np.array([p["value"] for p in r["params"]])
    # Coefficients are ill-conditioned; the fitted curve is what users rely on.
    assert np.max(np.abs(got - yhat)) <= 1e-7 * np.max(np.abs(y))
    assert lre(r["stats"]["rss"], float(np.sum((y - yhat) ** 2))) >= 6


def test_crosscheck_linear_report_large_offset():
    rng = np.random.default_rng(3)
    x = 1e7 + np.arange(30.0)
    y = 5 + 0.5 * (x - 1e7) + rng.normal(0, 0.1, 30)
    r = regress.fit_report(x, y, {"model": "Linear"})
    lr = sps.linregress(x, y)
    assert lre(r["params"][1]["value"], lr.slope) >= 7
    assert lre(r["stats"]["r2"], lr.rvalue ** 2) >= 7


def test_crosscheck_linear_se_large_offset():
    rng = np.random.default_rng(3)
    x = 1e7 + np.arange(30.0)
    y = 5 + 0.5 * (x - 1e7) + rng.normal(0, 0.1, 30)
    r = regress.fit_report(x, y, {"model": "Linear"})
    lr = sps.linregress(x, y)
    assert lre(r["params"][1]["se"], lr.stderr) >= 5


def test_crosscheck_polynomial_se_large_offset():
    # Reference: fit in the centered variable t = x - x0 in float64 (well conditioned), then map
    # the covariance back with the exact binomial transform of x -> t.
    from math import comb
    rng = np.random.default_rng(5)
    x0 = 1e4
    x = x0 + np.linspace(0, 20, 41)
    y = 2 + 0.3 * (x - x0) + 0.01 * (x - x0) ** 2 + rng.normal(0, 0.05, x.size)
    r = fitter.fit(x, y, {"model": "Polynomial", "order": 2})
    assert "error" not in r
    t = x - x0
    T = np.vander(t, 3, increasing=True)
    c = np.linalg.solve(T.T @ T, T.T @ y)
    s2 = np.sum((y - T @ c) ** 2) / (len(x) - 3)
    cov_t = s2 * np.linalg.inv(T.T @ T)
    # y = sum_k c_k (x - x0)^k  ->  coefficient j of x: sum_k c_k C(k,j) (-x0)^(k-j)
    M = np.array([[comb(k, j) * (-x0) ** (k - j) if k >= j else 0.0 for k in range(3)]
                  for j in range(3)])
    cov_x = M @ cov_t @ M.T
    ref = np.sqrt(np.diag(cov_x)).astype(float)
    got = np.array([p["se"] for p in r["params"]])
    assert lre(got, ref) >= 4


def _normal_equations(X, y, w, scaled):
    A = X.T @ (w[:, None] * X)
    c = np.linalg.solve(A, X.T @ (w * y))
    s2 = np.sum(w * (y - X @ c) ** 2) / (len(y) - X.shape[1]) if scaled else 1.0
    return c, np.sqrt(np.diag(np.linalg.inv(A) * s2))


def _wdata():
    rng = np.random.default_rng(11)
    x = np.linspace(0, 10, 25)
    yerr = rng.uniform(0.1, 0.5, x.size)
    y = 1.5 + 0.8 * x + rng.normal(0, 1, x.size) * yerr * 2
    return x, y, yerr


@pytest.mark.parametrize("scale_err", [True, False])
def test_crosscheck_linear_weighted_scale_err(scale_err):
    x, y, yerr = _wdata()
    r = fitter.fit(x, y, {"model": "Linear", "weight": "instrumental", "scale_err": scale_err}, yerr=yerr)
    assert "error" not in r
    c, se = _normal_equations(np.column_stack([np.ones_like(x), x]), y, 1 / yerr ** 2, scale_err)
    assert lre(np.array([p["value"] for p in r["params"]]), c) >= 9
    assert lre(np.array([p["se"] for p in r["params"]]), se) >= 9


def test_crosscheck_linear_unweighted_scale_err_false_still_scaled():
    # Without weights there is no known sigma, so the residual variance scaling stays on.
    x, y, _ = _wdata()
    r = fitter.fit(x, y, {"model": "Linear", "scale_err": False})
    c, se = _normal_equations(np.column_stack([np.ones_like(x), x]), y, np.ones_like(x), True)
    assert lre(np.array([p["se"] for p in r["params"]]), se) >= 9


@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("scale_err", [True, False])
def test_crosscheck_linear_fixed_intercept(weighted, scale_err):
    x, y, yerr = _wdata()
    fix = 1.0
    cfg = {"model": "Linear", "fix_intercept": fix, "scale_err": scale_err}
    if weighted:
        cfg["weight"] = "instrumental"
    r = fitter.fit(x, y, cfg, yerr=yerr if weighted else None)
    assert "error" not in r
    w = 1 / yerr ** 2 if weighted else np.ones_like(x)
    c, se = _normal_equations(x[:, None], y - fix, w, scale_err or not weighted)
    assert r["params"][0]["value"] == fix
    assert lre(r["params"][1]["value"], c[0]) >= 9
    assert lre(r["params"][1]["se"], se[0]) >= 9


@pytest.mark.parametrize("scale_err", [True, False])
def test_crosscheck_polynomial_weighted_scale_err(scale_err):
    x, y, yerr = _wdata()
    r = fitter.fit(x, y, {"model": "Polynomial", "order": 2, "weight": "instrumental",
                          "scale_err": scale_err}, yerr=yerr)
    assert "error" not in r
    c, se = _normal_equations(np.vander(x, 3, increasing=True), y, 1 / yerr ** 2, scale_err)
    assert lre(np.array([p["value"] for p in r["params"]]), c) >= 8
    assert lre(np.array([p["se"] for p in r["params"]]), se) >= 8


def test_crosscheck_fitmr_vs_numpy():
    rng = np.random.default_rng(21)
    X = rng.normal(0, 1, (25, 3))
    y = 1 + X @ np.array([2.0, -1.0, 0.5]) + rng.normal(0, 0.3, 25)
    mr = regress.fitmr(y, [X[:, 0], X[:, 1], X[:, 2]])
    A = np.column_stack([np.ones(25), X])
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    res = y - A @ coef
    s2 = res @ res / (25 - 4)
    se = np.sqrt(np.diag(s2 * np.linalg.inv(A.T @ A)))
    assert lre([p["value"] for p in mr["params"]], coef) >= 10
    assert lre([p["se"] for p in mr["params"]], se) >= 10


# ---- nonlinear fitting -------------------------------------------------------

MISRA1A_X = [77.6, 114.9, 141.1, 190.8, 239.9, 289.0, 332.8, 378.4, 434.8, 477.3, 536.8, 593.1, 689.1, 760.0]
MISRA1A_Y = [10.07, 14.73, 17.94, 23.93, 29.61, 35.18, 40.02, 44.82, 50.76, 55.05, 61.01, 66.40, 75.47, 81.78]
MISRA1A_B = [2.3894212918e+02, 5.5015643181e-04]
MISRA1A_SE = [2.7070075241e+00, 7.2668688436e-06]
MISRA1A_RSS = 1.2455138894e-01


@pytest.mark.parametrize("start", [[500.0, 1e-4], [250.0, 5e-4]])
def test_certified_misra1a(start):
    cfg = {"model": "User", "init": start,
           "user": {"name": "Misra1a", "expr": "b1*(1-exp(-b2*x))", "params": ["b1", "b2"]}}
    r = fitter.fit(MISRA1A_X, MISRA1A_Y, cfg)
    assert "error" not in r
    assert lre([p["value"] for p in r["params"]], MISRA1A_B) >= 6
    assert lre([p["se"] for p in r["params"]], MISRA1A_SE) >= 5
    assert lre(r["stats"]["rss"], MISRA1A_RSS) >= 6


def test_crosscheck_builtin_expdec1_vs_curve_fit():
    rng = np.random.default_rng(5)
    x = np.linspace(0, 6, 40)
    y = 0.5 + 3 * np.exp(-x / 1.7) + rng.normal(0, 0.02, x.size)
    r = fitter.fit(x, y, {"model": "ExpDec1"})
    assert "error" not in r
    popt, pcov = optimize.curve_fit(lambda t, y0, a, tau: y0 + a * np.exp(-t / tau), x, y, p0=[0.5, 3, 1.7])
    assert lre([p["value"] for p in r["params"]], popt) >= 6
    assert lre([p["se"] for p in r["params"]], np.sqrt(np.diag(pcov))) >= 4


def test_crosscheck_global_fit_shared_se_vs_curve_fit():
    rng = np.random.default_rng(8)
    x1, x2 = np.linspace(0, 6, 30), np.linspace(0, 8, 25)
    y1 = 0.5 + 3.0 * np.exp(-x1 / 1.7) + rng.normal(0, 0.02, x1.size)
    y2 = 1.2 + 2.0 * np.exp(-x2 / 1.7) + rng.normal(0, 0.02, x2.size)
    init = [{"y0": 0.5, "A1": 3.0, "t1": 1.7}, {"y0": 1.2, "A1": 2.0, "t1": 1.7}]
    r = fitter.global_fit([(x1, y1), (x2, y2)], "ExpDec1", ["t1"], init=init)

    def joined(t, y01, a1, y02, a2, tau):
        return np.concatenate([y01 + a1 * np.exp(-x1 / tau), y02 + a2 * np.exp(-x2 / tau)])
    popt, pcov = optimize.curve_fit(joined, np.zeros(x1.size + x2.size), np.concatenate([y1, y2]), p0=[0.5, 3.0, 1.2, 2.0, 1.7],
                                  xtol=1e-15, ftol=1e-15, gtol=1e-15)
    a, b = r["params"]
    got = [a[0]["value"], a[1]["value"], b[0]["value"], b[1]["value"], a[2]["value"]]
    se = [a[0]["se"], a[1]["se"], b[0]["se"], b[1]["se"], a[2]["se"]]
    assert lre(got, popt) >= 6
    assert lre(se, np.sqrt(np.diag(pcov))) >= 4


# ---- hypothesis tests --------------------------------------------------------

def test_exact_one_way_anova():
    # Group means 2, 3, 6: SSB = 26, SSW = 6, F(2,6) = 13, and p = (1 + 2F/6)^-3 = 27/4096.
    g = [("a", [1, 2, 3]), ("b", [2, 3, 4]), ("c", [5, 6, 7])]
    out = hypotest.one_way_anova(g, tukey=False)
    m, e, t = out["table"]
    assert (m["df"], e["df"], t["df"]) == (2, 6, 8)
    assert lre([m["ss"], e["ss"]], [26.0, 6.0]) >= 12
    assert lre(m["f"], 13.0) >= 12
    assert lre(m["p"], 27 / 4096) >= 10
    assert lre(out["fit"]["r2"], 26 / 32) >= 12


def test_crosscheck_one_way_anova_vs_scipy():
    rng = np.random.default_rng(9)
    groups = [rng.normal(mu, 1.0, n) for mu, n in ((0, 8), (0.5, 11), (1.2, 9), (0.1, 7))]
    out = hypotest.one_way_anova([(f"g{i}", list(v)) for i, v in enumerate(groups)], tukey=False)
    ref = sps.f_oneway(*groups)
    assert lre(out["table"][0]["f"], ref.statistic) >= 10
    assert lre(out["table"][0]["p"], ref.pvalue) >= 9


def test_exact_one_sample_t():
    # mean 3, sd sqrt(2.5), n 5: t = 3 / sqrt(0.5), df 4.
    out = hypotest.one_sample([1, 2, 3, 4, 5], "x", mu=0.0)
    t = out["tests"][0]
    assert lre(t["t"], 3 / np.sqrt(0.5)) >= 12
    assert t["df"] == 4
    assert lre(t["p"], 2 * sps.t.sf(3 / np.sqrt(0.5), 4)) >= 10
    tc = sps.t.ppf(0.975, 4)
    assert lre(t["ci"], [3 - tc * np.sqrt(0.5), 3 + tc * np.sqrt(0.5)]) >= 10


def test_exact_two_sample_pooled_t():
    # Equal variance: sp2 = (2*1 + 2*4) / 4 = 2.5, se = sqrt(2.5 * 2/3), diff = -2.
    out = hypotest.two_sample([1, 2, 3], [2, 4, 6], "a", "b")
    t = out["tests"][0]
    se = np.sqrt(2.5 * 2 / 3)
    assert lre(t["t"], -2 / se) >= 12
    assert t["df"] == 4
    assert lre(t["diff"], -2.0) >= 12


def test_crosscheck_two_sample_and_paired_t_vs_scipy():
    rng = np.random.default_rng(13)
    a = rng.normal(10, 2, 12)
    b = rng.normal(11, 3, 9)
    out = hypotest.two_sample(list(a), list(b))
    for test, eq in zip(out["tests"], (True, False)):
        ref = sps.ttest_ind(a, b, equal_var=eq)
        assert lre(test["t"], ref.statistic) >= 11
        assert lre(test["p"], ref.pvalue) >= 9
    c = a + rng.normal(0.4, 0.5, a.size)
    pr = hypotest.paired(list(a), list(c))["tests"][0]
    ref = sps.ttest_rel(a, c)
    assert lre(pr["t"], ref.statistic) >= 11
    assert lre(pr["p"], ref.pvalue) >= 9

