"""The analysis operations: what each one asks for (inputs, parameters) and how it calls xyplane.calc.

An Op is data plus one run(inputs, params) -> Result function. The ANALYSIS panel builds its form from the Op,
and the tests call run() through analysis.execute() without a panel. Run functions never touch the project."""

import re

import numpy as np
from scipy import stats as sps
from scipy.interpolate import CubicSpline
from scipy.signal import hilbert

from xyplane.calc import analysis as calc_analysis
from xyplane import units
from xyplane.calc import fitter, hypotest, materials, multivariate, peaks, regress, signals, stats
from xyplane.ui.analysis_core import AnalysisError, Curve, Field, Input, Op, Result
from xyplane.ui.doe_ops import DOE_OPS, DOE_ORDER
from xyplane.ui.numbers import format_result as _fr
from xyplane.ui.reliability_ops import RELIABILITY_OPS, RELIABILITY_ORDER


# Helpers

def _numeric(col):
    if not col.is_numeric:
        raise AnalysisError(f"Column {col.name} is not numeric.")
    return col.values


def xy_values(inp):
    """X and Y as float arrays of the same length. Without an X column, X is the row number."""
    y = _numeric(inp["y"])
    xc = inp.get("x")
    if xc is None:
        return np.arange(1, len(y) + 1, dtype=float), y.astype(float)
    x = _numeric(xc)
    n = min(len(x), len(y))
    return x[:n].astype(float), y[:n].astype(float)


def _finite(x, y):
    mask = np.isfinite(x) & np.isfinite(y)
    return mask, x[mask], y[mask]


def _spread(mask, values):
    out = np.full(mask.size, np.nan)
    out[mask] = values
    return out


def _floats(values):
    return np.array([np.nan if v is None else v for v in values], dtype=float)


def _kv(items, key="Statistic", value="Result"):
    return [(key, [k for k, _ in items]), (value, [v for _, v in items])]


def _ordinal(n):
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def _values(col):
    return [float(v) if col.is_numeric else str(v) for v in col.values]


def _yes_no(flag):
    return "--" if flag is None else ("Yes" if flag else "No")


# Fitting

def _fit_tables(r):
    ps = r["params"]
    tables = [("Parameter", [p["name"] for p in ps]), ("Value", [p["value"] for p in ps]),
              ("Standard Error", [p["se"] for p in ps]), ("t-Value", [p.get("t") for p in ps]),
              ("Prob>|t|", [p.get("prob") for p in ps]), ("Lower CL", [p.get("lcl") for p in ps]),
              ("Upper CL", [p.get("ucl") for p in ps])]
    s = r["stats"]
    items = [("Number of Points", s["n"]), ("Degrees of Freedom", s["dof"]), ("Residual Sum of Squares", s["rss"]),
             ("Reduced Chi-Sqr", s["reduced_chisq"]), ("R-Square (COD)", s["r2"]), ("Adj. R-Square", s["adj_r2"])]
    if "pearson_r" in s:
        items.append(("Pearson's r", s["pearson_r"]))
    if r.get("root_mse") is not None:
        items.append(("Root MSE", r["root_mse"]))
    diag = r.get("diag") or {}
    if "converged" in diag:
        # The Result column is numeric, so a Yes/No word would read back as an empty cell.
        items.append(("Converged (1 = Yes, 0 = No)", 1 if diag["converged"] else 0))
    if diag.get("iterations") is not None:
        items.append(("Iterations", diag["iterations"]))
    if "cond" in diag:
        items.append(("Condition number", diag["cond"]))
    tables += _kv(items)
    an = r.get("anova", [])
    if an:
        tables += [("Source", [a["name"] for a in an]), ("DF", [a["df"] for a in an]),
                   ("Sum of Squares", [a["ss"] for a in an]), ("Mean Square", [a.get("ms") for a in an]),
                   ("F Value", [a.get("f") for a in an]), ("Prob>F", [a.get("prob") for a in an])]
    return tables


ILL_CONDITIONED = 1e12


def _fit_warning(r):
    diag = r.get("diag") or {}
    if diag.get("converged") is False:
        return "The fit did not converge. The parameters are not reliable."
    if diag.get("cond", 0.0) > ILL_CONDITIONED:
        return "The fit is ill-conditioned. The parameters may not be reliable."
    return ""


def _fit(inp, p, cfg, title):
    x, y = xy_values(inp)
    r = regress.fit_report(x, y, cfg)
    if r.get("error"):
        raise AnalysisError(r["error"])
    xc = regress.curve_x(r["x"], p["npts"])
    yc = regress.model_eval(cfg, r, xc)
    name = inp["y"].name
    return Result(_fit_tables(r),
                  [Curve(f"{name}_Fit", yc, xc, f"{name}_FitX", f"{title} of {name}", r.get("equation", ""))],
                  " ".join(s for s in (f"{title} of {name}: {r.get('equation', '')}", _fit_warning(r)) if s))


def _run_fit_linear(inp, p):
    cfg = {"model": "Linear"}
    if p["fix_intercept"] is not None:
        cfg["fix_intercept"] = p["fix_intercept"]
    return _fit(inp, p, cfg, "Linear fit")


def _run_fit_poly(inp, p):
    return _fit(inp, p, {"model": "Polynomial", "order": p["order"]}, "Polynomial fit")


def _run_fit_nl(inp, p):
    return _fit(inp, p, {"model": p["model"]}, f"{p['model']} fit")


def _split_list(text):
    return [t for t in re.split(r"[,;\s]+", text.strip()) if t]


def _run_fit_user(inp, p):
    try:
        init = [float(v) for v in _split_list(p["init"])]
    except ValueError:
        raise AnalysisError("Initial values must be numbers.") from None
    user = {"name": p["name"].strip() or "User", "expr": p["expr"], "params": _split_list(p["params"]), "init": init}
    return _fit(inp, p, {"model": "User", "user": user}, f"{user['name']} fit")


# Calculus

def _run_diff(inp, p):
    x, y = xy_values(inp)
    d = calc_analysis.differentiate(x, y, p["order"], p["smooth"], p["polyorder"], p["npts"])
    name = inp["y"].name
    text = f"{_ordinal(p['order'])} derivative of {name}"
    if p["smooth"]:
        text += f" (SG {p['npts']} pts, order {p['polyorder']})"
    suffix = "Diff" if p["order"] == 1 else f"Diff{p['order']}"
    return Result(curves=[Curve(f"{name}_{suffix}", _floats(d), long_name=text, comment=text)], note=text)


def _run_integrate(inp, p):
    x, y = xy_values(inp)
    r = calc_analysis.integrate(x, y, p["area_type"], p["baseline"])
    name = inp["y"].name
    items = [("Area", r["area"]), ("X1", r["x1"]), ("X2", r["x2"]), ("Ymax", r["ymax"]), ("Xmax", r["xmax"]),
             ("FWHM", r["fwhm"])]
    text = f"Integral of {name}"
    return Result(_kv(items, "Item", "Value"),
                  [Curve(f"{name}_Integ", _floats(r["cumulative"]), long_name=f"Cumulative {text.lower()}",
                         comment=text, plot=False)], text)


# Signal

_SMOOTH_LABEL = {"sg": "SG", "aav": "adjacent averaging", "pf": "percentile filter", "fft": "FFT filter"}


def _run_smooth(inp, p):
    x, y = xy_values(inp)
    s = calc_analysis.smooth(x, y, p["method"], p["npts"], p["polyorder"], p["boundary"], p["weight"], p["percent"])
    name = inp["y"].name
    text = f"{p['npts']} pts {_SMOOTH_LABEL[p['method']]} smooth of {name}"
    return Result(curves=[Curve(f"{name}_Smooth", _floats(s), long_name=text, comment=text)], note=text)


def _run_interp(inp, p):
    x, y = xy_values(inp)
    r = calc_analysis.interpolate(x, y, p["method"], p["npts"], p["x1"], p["x2"], sf=p["sf"])
    name = inp["y"].name
    text = f"{p['method']} interpolation of {name}"
    return Result(curves=[Curve(f"{name}_Interp", _floats(r["y"]), _floats(r["x"]), f"{name}_InterpX",
                                text, text)], note=text)


def _run_fft(inp, p):
    y = _numeric(inp["y"])
    xc = inp.get("x")
    dt = signals.interval_of(None if xc is None else _numeric(xc), len(y))
    r = signals.fft1(y, dt, p["win"])
    items = [("Frequency", r["freq"]), ("Real", r["re"]), ("Imaginary", r["im"]), ("Amplitude", r["amp"]),
             ("Phase", r["phase"]), ("Power", r["power"])]
    return Result(items, note=f"FFT of {inp['y'].name}, {p['win']} window, dt = {dt:g}, phase in degrees")


def _run_fft_filter(inp, p):
    x, y = xy_values(inp)

    def auto(key, off):
        return off if p[key] is None else p[key]
    out = signals.fft_filter(x, y, p["kind"], auto("cutoff", 0.0), auto("freq1", 0.0), auto("freq2", -1.0),
                             auto("passf", -1.0), auto("stop", -1.0), auto("threshold", -1.0), p["offset"])
    name = inp["y"].name
    label = dict(signals.FILTERS)[p["kind"]]
    text = f"{label} FFT filter of {name}"
    return Result(curves=[Curve(f"{name}_Filtered", out, long_name=text, comment=text)], note=text)


def _run_corr(inp, p):
    lag, r = signals.corr1(_numeric(inp["a"]), _numeric(inp["b"]), p["dt"], p["kind"], p["norm"])
    return Result([("Lag", lag), ("Correlation", r)],
                  note=f"{p['kind']} correlation of {inp['a'].name} and {inp['b'].name}")


# Curves

def _run_normalize(inp, p):
    x, y = xy_values(inp)
    out = calc_analysis.normalize_curve(y, p["method"], p["val"], v1=p["v1"], v2=p["v2"])
    name = inp["y"].name
    text = f"{dict(NORMALIZE_CHOICES)[p['method']]} of {name}"
    return Result(curves=[Curve(f"{name}_Norm", np.asarray(out, float), long_name=text, comment=text)], note=text)


def _run_subtract_line(inp, p):
    x, y = xy_values(inp)
    mask, xs, ys = _finite(x, y)
    if xs.size < 2:
        raise AnalysisError("At least 2 numeric points are required.")
    pts = [xs[0] if p["x1"] is None else p["x1"], ys[0] if p["y1"] is None else p["y1"],
           xs[-1] if p["x2"] is None else p["x2"], ys[-1] if p["y2"] is None else p["y2"]]
    _, out = calc_analysis.subtract_line(x, y, *pts)
    name = inp["y"].name
    text = f"{name} minus the line through ({pts[0]:g}, {pts[1]:g}) and ({pts[2]:g}, {pts[3]:g})"
    return Result(curves=[Curve(f"{name}_SubLine", _spread(mask, out), long_name=text, comment=text)], note=text)


# Peaks

def _run_find_peaks(inp, p):
    x, y = xy_values(inp)
    r = peaks.find_peaks(x, y, p["method"], p["direction"], p["npts"], p["smooth"], p["filt"], p["value"])
    c, lo, hi = r["center"], r["left"], r["right"]
    items = [("Peak", list(range(1, len(c) + 1))), ("Row", [i + 1 for i in c]), ("X", [x[i] for i in c]),
             ("Height", [y[i] for i in c]), ("Left X", [x[i] for i in lo]), ("Right X", [x[i] for i in hi])]
    return Result(items, note=f"{len(c)} peaks found in {inp['y'].name}")


def _run_baseline(inp, p):
    x, y = xy_values(inp)
    mask, xs, ys = _finite(x, y)
    if xs.size < 3:
        raise AnalysisError("At least 3 numeric points are required.")
    anchors = None
    if p["mode"] == "user":
        anchors = peaks.anchor_points(xs, ys, p["anchors"], p["anchor_method"])
    base = peaks.baseline(xs, ys, p["mode"], p["const"], p["cval"], anchors, p["connect"], p["order"],
                          p["als_lambda"], p["als_p"])
    name = inp["y"].name
    text = f"{dict(peaks.BASE_MODES)[p['mode']]} baseline of {name}"
    full = _spread(mask, base)
    return Result(curves=[Curve(f"{name}_Base", full, long_name=text, comment=text),
                          Curve(f"{name}_Corr", y - full, long_name=f"{name} minus baseline",
                                comment=text, plot=False)], note=text)


def _auto_centers(xs, ys, percent):
    pk = peaks.find_peaks(xs, ys, "max", "p", 2, 0, "hp", percent)
    return pk["center"]


def _run_integrate_peaks(inp, p):
    x, y = xy_values(inp)
    mask, xs, ys = _finite(x, y)
    rows = np.flatnonzero(mask)
    centers = _auto_centers(xs, ys, p["min_height"])
    if not centers:
        raise AnalysisError("No peaks found. Lower the minimum height.")
    res = peaks.integrate_peaks(xs, ys, centers)
    items = [("Peak", [r["index"] for r in res]), ("Row", [int(rows[r["row"] - 1]) + 1 for r in res]),
             ("Center", [r["center"] for r in res]), ("Height", [r["height"] for r in res]),
             ("Area", [r["area"] for r in res]), ("Area %", [r["pct"] for r in res]),
             ("FWHM", [r["fwhm"] for r in res]), ("Start X", [r["x1"] for r in res]),
             ("End X", [r["x2"] for r in res]), ("Centroid", [r["centroid"] for r in res])]
    return Result(items, note=f"{len(res)} peaks integrated in {inp['y'].name}")


def _run_peak_fit(inp, p):
    x, y = xy_values(inp)
    try:
        centers = [float(v) for v in _split_list(p["centers"])]
    except ValueError:
        raise AnalysisError("Peak centers must be numbers.") from None
    if not centers:
        mask, xs, ys = _finite(x, y)
        centers = [float(xs[i]) for i in _auto_centers(xs, ys, p["min_height"])]
    r = peaks.multi_peak_fit(x, y, centers, p["func"])
    ps = r["params"]
    pk = r["peaks"]
    name = inp["y"].name
    tables = [("Parameter", [q["name"] for q in ps]), ("Value", [q["value"] for q in ps]),
              ("Standard Error", [q["se"] for q in ps]),
              ("Peak", list(range(1, len(pk) + 1))), ("Center", [q["center"] for q in pk]),
              ("Height", [q["height"] for q in pk]), ("Area", [q["area"] for q in pk]),
              ("FWHM", [q["fwhm"] for q in pk])]
    s = r["stats"]
    tables += _kv([("Number of Points", s["n"]), ("Degrees of Freedom", s["dof"]),
                   ("Residual Sum of Squares", s["rss"]), ("Reduced Chi-Sqr", s["reduced_chisq"]),
                   ("R-Square (COD)", s["r2"]), ("Adj. R-Square", s["adj_r2"])])
    text = f"{len(pk)}-peak {r['func']} fit of {name}"
    return Result(tables, [Curve(f"{name}_PeakFit", r["curve"]["y"], r["curve"]["x"], f"{name}_PeakFitX",
                                 text, text)], text)


# Statistics

def _run_describe(inp, p):
    cols = inp["cols"]
    q = p["quantities"] or stats.DEFAULT_COL
    rows = [stats.describe(c.values, q) for c in cols]
    tables = [("Column", [c.name for c in cols])] + [(stats.QNAME[k], [d[k] for d in rows]) for k in q]
    return Result(tables, note=f"Descriptive statistics of {', '.join(c.name for c in cols)}")


def _run_row_stats(inp, p):
    cols = inp["cols"]
    q = p["quantities"] or stats.DEFAULT_ROW
    res = stats.row_stats([list(c.values) for c in cols], q)
    names = ", ".join(c.name for c in cols)
    return Result(curves=[Curve(f"Row{stats.QNAME[k].replace(' ', '')}", _floats(res[k]),
                                long_name=f"{stats.QNAME[k]} of {names}", comment=f"Row {stats.QNAME[k].lower()} of {names}",
                                plot=False) for k in q])


def _run_freq(inp, p):
    col = inp["y"]
    values = col.values.tolist()
    if p["mode"] == "auto":
        start, step, count = stats.bin_auto(values)
    else:
        if p["step"] <= 0 or p["count"] < 1:
            raise AnalysisError("Bin step must be greater than 0 and the bin count at least 1.")
        start, step, count = p["start"], p["step"], p["count"]
    x = col.values[np.isfinite(col.values)]
    edges = start + step * np.arange(count + 1)
    n, _ = np.histogram(x, edges)
    total = int(n.sum())
    return Result([("Bin Start", edges[:-1]), ("Bin End", edges[1:]), ("Bin Center", edges[:-1] + step / 2),
                   ("Count", n), ("Cumulative Count", np.cumsum(n)),
                   ("Percent", n / total * 100 if total else np.zeros(count))],
                  note=f"Frequency count of {col.name}, bins of width {step:g} from {start:g}")


def _run_discfreq(inp, p):
    col = inp["y"]
    rows = stats.discfreq(_values(col), p["sensitive"], True, p["sort"])
    total = sum(n for _, n in rows)
    return Result([("Value", [v for v, _ in rows]), ("Count", [n for _, n in rows]),
                   ("Percent", [n / total * 100 for _, n in rows])], note=f"Discrete frequency of {col.name}")


_ALT = (("two", "Two-sided"), ("upper", "Greater than"), ("lower", "Less than"))


def _t_tables(r):
    d, t = r["desc"], r["tests"]
    tables = [("Sample", [q["name"] for q in d]), ("N", [q["n"] for q in d]), ("Mean", [q["mean"] for q in d]),
              ("SD", [q["sd"] for q in d]), ("SEM", [q["sem"] for q in d]),
              ("Test", [q["label"] or "t-Test" for q in t]), ("t Value", [q["t"] for q in t]),
              ("DF", [q["df"] for q in t]), ("p-value", [q["p"] for q in t]),
              ("Difference", [q["diff"] for q in t]), ("Lower CI", [q["ci"][0] for q in t]),
              ("Upper CI", [q["ci"][1] for q in t]), ("Reject H0", [_yes_no(q["reject"]) for q in t])]
    return tables


def _run_t1(inp, p):
    c = inp["y"]
    r = hypotest.one_sample(c.values, c.name, p["mu"], p["alt"], p["alpha"])
    return Result(_t_tables(r), note=f"One-sample t-test of {c.name}, H0: mean = {p['mu']:g}")


def _run_t2(inp, p):
    a, b = inp["a"], inp["b"]
    r = hypotest.two_sample(a.values, b.values, a.name, b.name, p["alt"], p["alpha"])
    return Result(_t_tables(r), note=f"Two-sample t-test of {a.name} and {b.name}")


def _run_paired(inp, p):
    a, b = inp["a"], inp["b"]
    r = hypotest.paired(a.values, b.values, a.name, b.name, p["alt"], p["alpha"])
    return Result(_t_tables(r), note=f"Paired t-test of {a.name} and {b.name}")


def _pair_table(rows, prefix, extra):
    return [(f"{prefix} Pair", [f"{r['a']} - {r['b']}" for r in rows]),
            (f"{prefix} Difference", [r["diff"] for r in rows]), (f"{prefix} SE", [r["se"] for r in rows])] + [
        (f"{prefix} {label}", [r[key] for r in rows]) for label, key in extra] + [
        (f"{prefix} Lower CI", [r["ci"][0] for r in rows]), (f"{prefix} Upper CI", [r["ci"][1] for r in rows]),
        (f"{prefix} Significant", [_yes_no(r["reject"]) for r in rows])]


def _anova_table(table):
    return [("Source", [r["source"] for r in table]), ("DF", [r["df"] for r in table]),
            ("Sum of Squares", [r["ss"] for r in table]), ("Mean Square", [r.get("ms") for r in table]),
            ("F Value", [r.get("f") for r in table]), ("p-value", [r.get("p") for r in table])]


def _desc_table(desc):
    return [("Group", [d["name"] for d in desc]), ("N", [d["n"] for d in desc]), ("Mean", [d["mean"] for d in desc]),
            ("SD", [d["sd"] for d in desc]), ("SEM", [d["sem"] for d in desc])]


def _run_anova1(inp, p):
    cols = inp["cols"]
    r = hypotest.one_way_anova([(c.name, c.values) for c in cols], p["alpha"], p["tukey"], p["bonferroni"])
    tables = _anova_table(r["table"]) + _desc_table(r["desc"])
    tables += _kv([("R-Square", r["fit"]["r2"]), ("Adj. R-Square", r["fit"]["adj_r2"]),
                   ("Root MSE", r["fit"]["rmse"]), ("Grand Mean", r["fit"]["mean"])])
    if "tukey" in r:
        tables += _pair_table(r["tukey"], "Tukey", [("q", "q"), ("p", "p")])
    if "bonferroni" in r:
        tables += _pair_table(r["bonferroni"], "Bonferroni", [("t", "t"), ("p", "p")])
    return Result(tables, note=f"One-way ANOVA of {', '.join(c.name for c in cols)}")


def _factor(col):
    if col.is_numeric:
        return [None if np.isnan(v) else float(v) for v in col.values]
    return [str(v) for v in col.values]


def _run_anova2(inp, p):
    y, fa, fb = inp["y"], inp["fa"], inp["fb"]
    r = hypotest.two_way_anova(_numeric(y), _factor(fa), _factor(fb), p["alpha"], p["interaction"], False, False,
                               (fa.name, fb.name))
    tables = _anova_table(r["table"]) + _desc_table(r["desc"])
    tables += _kv([("R-Square", r["fit"]["r2"]), ("Root MSE", r["fit"]["rmse"]), ("Grand Mean", r["fit"]["mean"])])
    return Result(tables, note=f"Two-way ANOVA of {y.name} by {fa.name} and {fb.name}")


NORMALITY_TESTS = (("sw", "Shapiro-Wilk"), ("ks", "Kolmogorov-Smirnov"), ("lf", "Lilliefors"),
                   ("ad", "Anderson-Darling"), ("dk", "D'Agostino K-Squared"), ("cs", "Chen-Shapiro"))


def _run_normality(inp, p):
    cols = inp["cols"]
    if not p["tests"]:
        raise AnalysisError("Select at least one test.")
    res = hypotest.normality([(c.name, c.values.tolist()) for c in cols], p["tests"], p["alpha"])
    label = dict(NORMALITY_TESTS)
    rows = [(r["name"], row) for r in res for row in r["rows"]]
    return Result([("Column", [n for n, _ in rows]), ("Test", [label[r["test"]] for _, r in rows]),
                   ("N", [r["n"] for _, r in rows]), ("Statistic", [r["stat"] for _, r in rows]),
                   ("p-value", [r["p"] for _, r in rows]), ("Normal", [_yes_no(r["normal"]) for _, r in rows])],
                  note=f"Normality test at alpha = {p['alpha']:g}")


def _outlier(r, name, test, with_p):
    items = [("N", r["n"]), ("Mean", r["mean"]), ("SD", r["sd"]), ("Outlier Value", r["ox"]), ("Row", r["index"]),
             ("Statistic", r["stat"]), ("Critical Value", r["crit"])]
    if with_p:
        items.append(("p-value", r["p"]))
    items.append(("Alpha", r["alpha"]))
    tables = _kv(items, "Item", "Value") + [("Result", ["Outlier" if r["sig"] else "No outlier"])]
    return Result(tables, note=f"{test} of {name}")


def _run_grubbs(inp, p):
    c = inp["y"]
    return _outlier(hypotest.grubbs(c.values, p["alpha"]), c.name, "Grubbs test", True)


def _run_qtest(inp, p):
    c = inp["y"]
    return _outlier(hypotest.qtest(c.values, p["alpha"]), c.name, "Dixon's Q test", False)


# More fitting

def _run_fit_multi(inp, p):
    y, xs = inp["y"], inp["xs"]
    if any(c is y for c in xs):
        raise AnalysisError("The dependent column cannot also be an independent column.")
    fixed = p["fix_intercept"]
    r = regress.fitmr(_numeric(y), [_numeric(c) for c in xs], fixed is not None, fixed or 0.0)
    if r.get("error"):
        raise AnalysisError(r["error"])
    rename = {f"A{j + 1}": c.name for j, c in enumerate(xs)}
    for q in r["params"]:
        q["name"] = rename.get(q["name"], q["name"])
    tables = _fit_tables({**r, "root_mse": r["stats"]["root_mse"]})
    tables += [("Variable", [c.name for c in xs]), ("VIF", r["vif"])]
    text = f"Multiple regression of {y.name} on {', '.join(c.name for c in xs)}"
    return Result(tables, [Curve(f"{y.name}_Fit", r["fitted"], long_name=f"Fitted {y.name}", comment=text, plot=False),
                           Curve(f"{y.name}_Resid", r["resid"]["regular"], long_name=f"Residual of {y.name}",
                                 comment=text, plot=False)], " ".join(s for s in (text, _fit_warning(r)) if s))


def _run_fit_global(inp, p):
    cols = inp["ys"]
    xc = inp.get("x")
    sets = []
    for c in cols:
        y = _numeric(c)
        x = np.arange(1, len(y) + 1, dtype=float) if xc is None else _numeric(xc)
        n = min(len(x), len(y))
        sets.append((x[:n], y[:n]))
    try:
        r = fitter.global_fit(sets, p["model"], _split_list(p["shared"]))
    except np.linalg.LinAlgError as e:
        raise AnalysisError(f"The fit failed: {e}") from None
    rows = [(c.name, q) for c, ps in zip(cols, r["params"]) for q in ps]
    tables = [("Dataset", [n for n, _ in rows]), ("Parameter", [q["name"] for _, q in rows]),
              ("Value", [q["value"] for _, q in rows]), ("Standard Error", [q["se"] for _, q in rows]),
              ("Shared", [_yes_no(q["shared"]) for _, q in rows])]
    g = r["stats"]["global"]
    d = r["diag"]
    tables += _kv([("Number of Points", g["n"]), ("Degrees of Freedom", g["dof"]), ("Residual Sum of Squares", g["rss"]),
                   ("Reduced Chi-Sqr", g["reduced_chisq"]), ("R-Square (COD)", g["r2"]), ("Adj. R-Square", g["adj_r2"]),
                   ("Converged (1 = Yes, 0 = No)", 1 if d["converged"] else 0), ("Iterations", d["iterations"]),
                   ("Condition number", d["cond"])])
    an = r["anova"]
    tables += [("Source", [a["name"] for a in an]), ("DF", [a["df"] for a in an]), ("Sum of Squares", [a["ss"] for a in an]),
               ("Mean Square", [a.get("ms") for a in an]), ("F Value", [a.get("f") for a in an]),
               ("Prob>F", [a.get("prob") for a in an])]
    text = f"Global {p['model']} fit of {', '.join(c.name for c in cols)}"
    curves = [Curve(f"{c.name}_GFit", yh, x, f"{c.name}_GFitX", text, text)
              for c, (x, _), yh in zip(cols, r["data"], r["yhat"])]
    return Result(tables, curves, " ".join(s for s in (text, _fit_warning(r)) if s))


def _run_simulate(inp, p):
    names = regress.param_names(p["model"], p["order"])
    given = _split_list(p["values"])
    try:
        values = [float(v) for v in given] if given else [1.0] * len(names)
    except ValueError:
        raise AnalysisError("Parameter values must be numbers.") from None
    if len(values) != len(names):
        raise AnalysisError(f"{p['model']} needs {len(names)} values: {', '.join(names)}.")
    if not p["xmax"] > p["xmin"]:
        raise AnalysisError("To X must be greater than From X.")
    x, y = regress.simulate(p["model"], values, p["xmin"], p["xmax"], p["npts"], p["noise"], p["order"], None,
                            p["seed"])
    text = f"Simulated {p['model']} curve, {', '.join(f'{n} = {v:g}' for n, v in zip(names, values))}"
    return Result(curves=[Curve("Sim", y, x, "SimX", text, text)], note=text)


# More signal

def _run_ifft(inp, p):
    re = _numeric(inp["re"])
    im = None if inp.get("im") is None else _numeric(inp["im"])
    r = signals.ifft1(re, im, p["df"], p["shift"], p["win"])
    items = [("Time", r["time"]), ("Real", r["re"]), ("Imaginary", r["im"]), ("Amplitude", r["amp"]),
             ("Phase", r["phase"])]
    return Result(items, note=f"Inverse FFT of {inp['re'].name}, {p['win']} window, phase in degrees")


def _run_conv(inp, p):
    t, out = signals.conv(_numeric(inp["sig"]), _numeric(inp["resp"]), p["dt"], p["norm"], p["wrap"], p["circular"])
    name = inp["sig"].name
    text = f"Convolution of {name} with {inp['resp'].name}"
    return Result(curves=[Curve(f"{name}_Conv", out, t, f"{name}_ConvX", text, text)], note=text)


def _run_deconv(inp, p):
    t, out = signals.deconv(_numeric(inp["sig"]), _numeric(inp["resp"]), p["dt"], p["norm"], p["wrap"])
    name = inp["sig"].name
    text = f"Deconvolution of {name} by {inp['resp'].name}"
    return Result(curves=[Curve(f"{name}_Deconv", out, t, f"{name}_DeconvX", text, text)], note=text)


def _peak_envelope(xs, ys, sign):
    """Spline through the local maxima (sign 1) or minima (sign -1). Before the first and after the last peak the
    envelope keeps the value of the nearest peak: an end point is not a peak, and a spline extrapolated there
    swings away from the data."""
    z = sign * ys
    keep = np.flatnonzero((z[1:-1] > z[:-2]) & (z[1:-1] >= z[2:])) + 1
    if keep.size == 0:
        keep = np.array([0, len(ys) - 1])
    if keep.size < 3:
        return np.interp(xs, xs[keep], ys[keep])
    inside = (xs >= xs[keep[0]]) & (xs <= xs[keep[-1]])
    out = np.interp(xs, xs[keep], ys[keep])
    out[inside] = CubicSpline(xs[keep], ys[keep])(xs[inside])
    return out


def _run_envelope(inp, p):
    x, y = xy_values(inp)
    mask, xs, ys = _finite(x, y)
    if xs.size < 4:
        raise AnalysisError("At least 4 numeric points are required.")
    if p["method"] == "hilbert":
        mid = float(ys.mean())
        amp = np.abs(hilbert(ys - mid))
        up, low = mid + amp, mid - amp
        label = "Hilbert"
    else:
        if np.any(np.diff(xs) <= 0):
            raise AnalysisError("X must increase for the peak envelope.")
        up, low = _peak_envelope(xs, ys, 1), _peak_envelope(xs, ys, -1)
        label = "Peak spline"
    name = inp["y"].name
    text = f"{label} envelope of {name}"
    return Result(curves=[Curve(f"{name}_EnvUp", _spread(mask, up), long_name=f"Upper {text.lower()}", comment=text),
                          Curve(f"{name}_EnvLow", _spread(mask, low), long_name=f"Lower {text.lower()}", comment=text)],
                  note=text)


# More calculus and peaks

def _run_polygon(inp, p):
    x, y = xy_values(inp)
    mask = np.isfinite(x) & np.isfinite(y)
    area = calc_analysis.polygon_area(x, y, p["area_type"])
    return Result(_kv([("Area", area), ("Points", int(mask.sum()))], "Item", "Value"),
                  note=f"Polygon area of {inp['y'].name}")


def _run_fwhm(inp, p):
    x, y = xy_values(inp)
    mask, xs, ys = _finite(x, y)
    centers = _auto_centers(xs, ys, p["min_height"])
    if not centers:
        raise AnalysisError("No peaks found. Lower the minimum height.")
    res = peaks.integrate_peaks(xs, ys, centers)
    items = [("Peak", [r["index"] for r in res]), ("Center", [r["center"] for r in res]),
             ("Height", [r["height"] for r in res]), ("FWHM", [r["fwhm"] for r in res]),
             ("Start X", [r["x1"] for r in res]), ("End X", [r["x2"] for r in res])]
    return Result(items, note=f"FWHM of {len(res)} peaks in {inp['y'].name}")


# Materials

def _or_none(value):
    """None for NaN, so a value that does not exist for the method (R² of a chord) stays blank."""
    return None if np.isnan(value) else value


def _unit_factor(choice, col, group):
    """The factor from the values of `col` to the base unit of `group`. "auto" reads the unit of the column."""
    if choice != "auto":
        return units.UNITS[choice].factor
    unit = units.UNITS.get((col.unit or "").strip())
    if unit is None or unit.group != group:
        raise AnalysisError(f"Column {col.name} has no {group.lower()} unit. Choose the unit.")
    return unit.factor


def _stress_strain(inp, p):
    """(x, y, xf, yf): the input values and the factors that make them a strain ratio and a stress in Pa."""
    x, y = xy_values(inp)
    xcol, ycol = inp.get("x"), inp["y"]
    if xcol is None:
        raise AnalysisError("Choose the strain column as X.")
    load = p["data"] == "load"
    xf = _unit_factor(p["disp_unit"] if load else p["strain_unit"], xcol, "Length" if load else "Strain")
    yf = _unit_factor(p["load_unit"] if load else p["stress_unit"], ycol, "Force" if load else "Stress")
    if load:
        if not p["area"] or p["area"] <= 0:
            raise AnalysisError("Enter the cross-section area.")
        if not p["gauge"] or p["gauge"] <= 0:
            raise AnalysisError("Enter the gauge length.")
        # Displacement over the gauge length is the strain; load over the area is the stress (mm and mm² to SI).
        xf, yf = xf / (p["gauge"] * 1e-3), yf / (p["area"] * 1e-6)
    return x, y, xf, yf


def _materials(call):
    try:
        return call()
    except ValueError as e:
        raise AnalysisError(str(e)) from None


def _run_modulus(inp, p):
    x, y, xf, yf = _stress_strain(inp, p)
    ycol = inp["y"]
    method = p["method"]
    if method == "tangent":
        if p["at"] is None:
            raise AnalysisError("Enter the X of the tangent point, or click it on the graph.")
    elif p["x1"] is None or p["x2"] is None:
        raise AnalysisError("Enter the X range: From X and To X, or drag across the graph.")
    strain, stress = x * xf, y * yf
    try:
        if method == "fit":
            r = materials.modulus_fit(strain, stress, p["x1"] * xf, p["x2"] * xf, p["origin"])
        elif method == "chord":
            r = materials.modulus_chord(strain, stress, p["x1"] * xf, p["x2"] * xf)
        else:
            r = materials.modulus_tangent(strain, stress, p["at"] * xf, p["points"])
    except ValueError as e:
        raise AnalysisError(str(e)) from None
    out = p["out_unit"]
    scale = units.UNITS[out].factor
    start, end = r["start"] / xf, r["end"] / xf
    name = ycol.name
    label = dict(materials.METHODS)[method]
    text = f"E = {_fr(r['modulus'] / scale)} {out} ({label}, X {_fr(start)} to {_fr(end)}) of {name}"
    items = [(f"Modulus ({out})", r["modulus"] / scale), ("Intercept (Y units)", r["intercept"] / yf),
             ("R-Square", _or_none(r["r2"])), ("Points", r["n"]), (f"Standard Error ({out})", _or_none(r["se"] / scale)),
             ("From X", start), ("To X", end)]
    line_x = np.linspace(start, end, 50)
    line_y = (r["modulus"] * line_x * xf + r["intercept"]) / yf
    return Result(_kv(items, "Item", "Value"),
                  [Curve(f"{name}_Modulus", line_y, line_x, f"{name}_ModulusX", f"{label} modulus line of {name}",
                         text)], text)


def _run_yield(inp, p):
    x, y, xf, yf = _stress_strain(inp, p)
    if p["x1"] is None or p["x2"] is None:
        raise AnalysisError("Enter the elastic range: From X and To X, or drag across the graph.")
    offset = p["offset"] / 100
    r = _materials(lambda: materials.offset_yield(x * xf, y * yf, p["x1"] * xf, p["x2"] * xf, offset))
    out = p["out_unit"]
    scale = units.UNITS[out].factor
    name = inp["y"].name
    at = r["strain"] / xf
    text = f"Yield strength = {_fr(r['stress'] / scale)} {out} ({p['offset']:g} % offset, at X {_fr(at)}) of {name}"
    items = [(f"Yield Strength ({out})", r["stress"] / scale), ("Strain at Yield (X units)", at),
             ("Modulus (GPa)", r["modulus"] / 1e9), ("R-Square", _or_none(r["r2"])), ("Offset (%)", p["offset"])]
    # The offset line runs from where it crosses zero stress up to the yield point.
    start = (offset - r["intercept"] / r["modulus"]) / xf
    line_x = np.linspace(start, at, 50)
    line_y = (r["modulus"] * (line_x * xf - offset) + r["intercept"]) / yf
    return Result(_kv(items, "Item", "Value"),
                  [Curve(f"{name}_Offset", line_y, line_x, f"{name}_OffsetX", f"Offset line of {name}", text)], text)


def _run_tensile(inp, p):
    x, y, xf, yf = _stress_strain(inp, p)
    r = _materials(lambda: materials.tensile_strength(x * xf, y * yf))
    out = p["out_unit"]
    scale = units.UNITS[out].factor
    name = inp["y"].name
    text = f"Tensile strength = {_fr(r['stress'] / scale)} {out} at X {_fr(r['strain'] / xf)} of {name}"
    items = [(f"Tensile Strength ({out})", r["stress"] / scale), ("Strain at Tensile Strength (X units)", r["strain"] / xf),
             (f"Stress at Break ({out})", r["break_stress"] / scale), ("Strain at Break (X units)", r["break_strain"] / xf)]
    return Result(_kv(items, "Item", "Value"), note=text)


def _run_toughness(inp, p):
    x, y, xf, yf = _stress_strain(inp, p)
    r = _materials(lambda: materials.toughness(x * xf, y * yf))
    name = inp["y"].name
    # 1 MJ/m³ is 1e6 J/m³, the same number as MPa over a strain ratio.
    text = f"Toughness = {_fr(r['toughness'] / 1e6)} MJ/m³ up to X {_fr(r['break_strain'] / xf)} of {name}"
    items = [("Toughness (MJ/m³)", r["toughness"] / 1e6), ("Strain at Break (X units)", r["break_strain"] / xf)]
    curves = []
    if p["shade"]:
        ok = np.isfinite(x) & np.isfinite(y)
        curves.append(Curve(f"{name}_Area", y[ok], x[ok], f"{name}_AreaX", f"Toughness area of {name}", text,
                            kind="area"))
    return Result(_kv(items, "Item", "Value"), curves, text)


# More curves

def _x_or_rows(col, n):
    return np.arange(1, n + 1, dtype=float) if col is None else _numeric(col)


def _curve_dicts(inp):
    xc = inp.get("x")
    return [{"x": _x_or_rows(xc, len(c.values)), "y": c.values} for c in inp["ys"]]


def _run_average(inp, p):
    r = calc_analysis.average_curves(_curve_dicts(inp), p["avex"], p["npts"], p["interp"], p["x1"], p["x2"], p["tol"])
    xs = _floats(r["x"])
    names = ", ".join(c.name for c in inp["ys"])
    text = f"Average of {names}"
    return Result(curves=[Curve("Avg", _floats(r["mean"]), xs, "AvgX", text, text),
                          Curve("AvgSD", _floats(r["sd"]), xs, long_name=f"Standard deviation, {text.lower()}",
                                comment=text, plot=False),
                          Curve("AvgSE", _floats(r["se"]), xs, long_name=f"Standard error, {text.lower()}",
                                comment=text, plot=False),
                          Curve("AvgN", _floats(r["n"]), xs, long_name=f"Number of curves, {text.lower()}",
                                comment=text, plot=False)], note=text)


def _run_merge(inp, p):
    x, y = calc_analysis.merge_curves(_curve_dicts(inp), p["sortx"])
    text = f"Merge of {', '.join(c.name for c in inp['ys'])}"
    return Result(curves=[Curve("Merged", y, x, "MergedX", text, text)], note=text)


_CURVE_OP_LABEL = {"add": "Add", "sub": "Subtract", "mul": "Multiply", "div": "Divide", "pow": "Power",
                   "custom": "Formula"}


def _run_curve_math(inp, p):
    x, y = xy_values(inp)
    ry = inp.get("ry")
    if ry is None:
        xs, out = calc_analysis.curve_math(x, y, p["op"], const=p["const"], formula=p["formula"])
    else:
        rx = _x_or_rows(inp.get("rx"), len(ry.values))
        xs, out = calc_analysis.curve_math(x, y, p["op"], rx, _numeric(ry), p["const"], p["common"], p["formula"])
    name = inp["y"].name
    text = f"{_CURVE_OP_LABEL[p['op']]} curve math of {name}"
    return Result(curves=[Curve(f"{name}_Math", out, xs, f"{name}_MathX", text, text)], note=text)


def _run_column_math(inp, p):
    b = inp.get("b")
    out = calc_analysis.column_math(_numeric(inp["a"]), p["op"], None if b is None else _numeric(b), p["const"],
                                    p["formula"])
    name = inp["a"].name
    text = f"{_CURVE_OP_LABEL[p['op']]} column math of {name}"
    return Result(curves=[Curve(f"{name}_Math", out, long_name=text, comment=text, plot=False)], note=text)


def _run_trace(inp, p):
    cols = inp["cols"]
    if len(cols) < 2:
        raise AnalysisError("Select at least 2 columns.")
    out = calc_analysis.trace_interp([_numeric(c) for c in cols], p["method"], p["npts"])
    text = f"{p['method']} trace interpolation of {', '.join(c.name for c in cols)}"
    xs = out[0]
    curves = [Curve(f"{cols[1].name}_Trace", out[1], xs, f"{cols[0].name}_Trace", text, text)]
    curves += [Curve(f"{c.name}_Trace", o, long_name=text, comment=text, plot=False) for c, o in zip(cols[2:], out[2:])]
    return Result(curves=curves, note=text)


def _run_interp2(inp, p):
    def grid(lo, hi, n, key):
        vals = _numeric(inp[key])
        fin = vals[np.isfinite(vals)]
        if fin.size == 0:
            raise AnalysisError("No numeric XYZ points.")
        return np.linspace(fin.min() if lo is None else lo, fin.max() if hi is None else hi, n)
    gx = grid(p["x1"], p["x2"], p["ncols"], "x")
    gy = grid(p["y1"], p["y2"], p["nrows"], "y")
    GY, GX = np.meshgrid(gy, gx, indexing="ij")
    z = calc_analysis.interp2(_numeric(inp["x"]), _numeric(inp["y"]), _numeric(inp["z"]), GX.ravel(), GY.ravel(),
                              p["method"], p["radius"], p["nq"], p["nw"], p["smooth"])
    return Result([("X", GX.ravel()), ("Y", GY.ravel()), ("Z", z)],
                  note=f"{dict(INTERP2_CHOICES)[p['method']]} interpolation of {inp['z'].name}")


def _run_interp3(inp, p):
    rng = [p[k] for k in ("x1", "x2", "y1", "y2", "z1", "z2")]
    gx, gy, gz, f = calc_analysis.interp3(_numeric(inp["x"]), _numeric(inp["y"]), _numeric(inp["z"]),
                                          _numeric(inp["f"]), p["pts"], rng)
    return Result([("X", gx), ("Y", gy), ("Z", gz), ("F", f)], note=f"3D interpolation of {inp['f'].name}")


# Data reduction

def _run_reduce_group(inp, p):
    x, y = xy_values(inp)
    ox, oy = calc_analysis.reduce_by_group(x, y, p["subgroup"], p["divide"], p["points"], p["xincr"], p["groups"],
                                           p["start"], p["end"], p["xstats"], p["ystats"])
    name = inp["y"].name
    text = f"{dict(REDUCE_GROUP)[p['subgroup']]} reduction of {name}"
    return Result(curves=[Curve(f"{name}_Red", oy, ox, f"{name}_RedX", text, text)], note=text)


def _run_reduce_even(inp, p):
    x, y = xy_values(inp)
    part = p["range"] == "part"
    ox, oy = calc_analysis.reduce_even(x, y, p["subgroup"], p["dx"], p["bins"], p["rfactor"], p["rfre"],
                                       p["start"] if part else None, p["end"] if part else None, p["method"],
                                       p["variation"], p["seed"], p["keep"])
    name = inp["y"].name
    text = f"{dict(REDUCE_EVEN)[p['subgroup']]} reduction of {name}"
    return Result(curves=[Curve(f"{name}_Even", oy, ox, f"{name}_EvenX", text, text)], note=text)


def _run_reduce_dup(inp, p):
    x, y = xy_values(inp)
    ox, oy, cx, cn = calc_analysis.reduce_dup_x(x, y, p["method"], p["tol"])
    name = inp["y"].name
    text = f"Duplicate X reduction of {name} by {p['method']}"
    tables = [("Duplicate X", cx), ("Count", cn)] if cx.size else []
    return Result(tables, [Curve(f"{name}_Dedup", oy, ox, f"{name}_DedupX", text, text)], text)


# More statistics

def _bins(col, mode, start, step, count, label):
    if mode == "auto":
        return stats.bin_auto(col.values.tolist())
    if step <= 0 or count < 1:
        raise AnalysisError(f"{label} bin width must be greater than 0 and the bin count at least 1.")
    return start, step, count


def _run_freq2d(inp, p):
    a, b = inp["a"], inp["b"]
    xb = _bins(a, p["mode"], p["xstart"], p["xstep"], p["xcount"], "X")
    yb = _bins(b, p["mode"], p["ystart"], p["ystep"], p["ycount"], "Y")
    n = min(len(a.values), len(b.values))
    grid = stats.freq2d(a.values[:n].tolist(), b.values[:n].tolist(), xb, yb, p["stat"])
    ycenters = [yb[0] + yb[1] * (j + 0.5) for j in range(yb[2])]
    tables = [(f"{a.name} bin", [xb[0] + xb[1] * (i + 0.5) for i in range(xb[2])])]
    tables += [(f"{b.name} {c:g}", [row[j] for row in grid]) for j, c in enumerate(ycenters)]
    return Result(tables, note=f"2D frequency of {a.name} and {b.name}, {dict(FREQ2D_STATS)[p['stat']].lower()}")


def _run_distribution(inp, p):
    name, _, spec, _ = stats.DISTS[p["dist"]]
    given = _split_list(p["params"])
    try:
        values = [float(v) for v in given] if given else [float(d) for _, _, d in spec]
    except ValueError:
        raise AnalysisError("Distribution parameters must be numbers.") from None
    if len(values) != len(spec):
        raise AnalysisError(f"{name} needs {len(spec)} parameters: {', '.join(label for _, label, _ in spec)}.")
    if p["x"] is None and p["p"] is None:
        raise AnalysisError("Enter X or a cumulative probability.")
    try:
        r = stats.dist_calc(p["dist"], values, p["x"], p["p"])
    except ValueError as e:
        raise AnalysisError(str(e)) from None
    items = [(label, v) for (_, label, _), v in zip(spec, values)]
    if p["x"] is not None:
        items += [("X", p["x"]), ("Density" if not stats.DISTS[p["dist"]][3] else "Probability", r["pdf"]),
                  ("Cumulative probability", r["cdf"]), ("Survival probability", r["sf"])]
    if p["p"] is not None:
        items += [("Probability", p["p"]), ("Inverse", r["inv"])]
    return Result(_kv(items, "Item", "Value"), note=f"{name} distribution")


_COEFFICIENTS = (("pearson", "Pearson"), ("spearman", "Spearman"), ("kendall", "Kendall"))


def _run_corr_coef(inp, p):
    cols = inp["cols"]
    if len(cols) < 2:
        raise AnalysisError("Select at least 2 columns.")
    fn = {"pearson": sps.pearsonr, "spearman": sps.spearmanr, "kendall": sps.kendalltau}[p["method"]]
    rows = []
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            n = min(len(a.values), len(b.values))
            u, v = a.values[:n], b.values[:n]
            ok = np.isfinite(u) & np.isfinite(v)
            u, v = u[ok], v[ok]
            if u.size < 3 or np.ptp(u) == 0 or np.ptp(v) == 0:
                rows.append((a.name, b.name, int(u.size), np.nan, np.nan))
                continue
            res = fn(u, v)
            rows.append((a.name, b.name, int(u.size), float(res[0]), float(res[1])))
    label = dict(_COEFFICIENTS)[p["method"]]
    return Result([("Column A", [r[0] for r in rows]), ("Column B", [r[1] for r in rows]),
                   ("N", [r[2] for r in rows]), ("Coefficient", [r[3] for r in rows]),
                   ("p-value", [r[4] for r in rows])], note=f"{label} correlation of {', '.join(c.name for c in cols)}")


# Multivariate

def _complete_rows(cols, min_cols=1, extra=None):
    """(names, matrix of the rows where every column is a number, row mask). `extra` is a list of per-row flags
    that must also hold. The mask has one item per row of the shortest column."""
    if len(cols) < min_cols:
        raise AnalysisError(f"Select at least {min_cols} column{'s' if min_cols != 1 else ''}.")
    n = min(len(c.values) for c in cols)
    if extra is not None:
        n = min(n, len(extra))
    arr = np.column_stack([_numeric(c)[:n].astype(float) for c in cols])
    mask = np.isfinite(arr).all(axis=1)
    if extra is not None:
        mask &= np.asarray(extra, dtype=bool)[:n]
    return [c.name for c in cols], arr[mask], mask


def _calc(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as e:
        raise AnalysisError(str(e)) from None


def _names(cols):
    return ", ".join(c.name for c in cols)


def _run_pca(inp, p):
    cols = inp["cols"]
    names, a, mask = _complete_rows(cols, 2)
    r = _calc(multivariate.pca, a, p["standardize"], p["ncomp"] or None)
    k = r["loadings"].shape[1]
    pcs = [f"PC{j + 1}" for j in range(k)]
    count = len(r["eigenvalues"])
    tables = [("Component", list(range(1, count + 1))), ("Eigenvalue", r["eigenvalues"]),
              ("Explained Variance", r["explained"]), ("Cumulative Variance", r["cumulative"]),
              ("Variable", names)] + [(pc, r["loadings"][:, j]) for j, pc in enumerate(pcs)]
    if k >= 2:
        # Arrows run from the origin to each variable; a blank row lets one line series draw all of them.
        ax, ay = [], []
        for u, v in r["biplot_loadings"][:, :2]:
            ax += [0.0, u, np.nan]
            ay += [0.0, v, np.nan]
        tables += [("Biplot Score PC1", r["biplot_scores"][:, 0]), ("Biplot Score PC2", r["biplot_scores"][:, 1]),
                   ("Biplot Variable", names), ("Biplot Loading PC1", r["biplot_loadings"][:, 0]),
                   ("Biplot Loading PC2", r["biplot_loadings"][:, 1]), ("Biplot Arrow X", ax), ("Biplot Arrow Y", ay)]
    text = f"PCA of {_names(cols)}, {'standardized' if p['standardize'] else 'centered'}, {len(a)} observations"
    curves = [Curve(f"PCA_{pc}", _spread(mask, r["scores"][:, j]), long_name=f"{pc} score", comment=text, plot=False)
              for j, pc in enumerate(pcs)]
    kind = p["plot"] if k >= 2 else "pca-scree"
    if kind == "pca-scores":
        tables.extend([("Score PC1", r["scores"][:, 0]), ("Score PC2", r["scores"][:, 1])])
    title, plot_columns = {
        "biplot": ("PCA Biplot", ["Biplot Score PC1", "Biplot Score PC2",
                                 "Biplot Loading PC1", "Biplot Loading PC2", "Biplot Variable"]),
        "pca-loadings": ("PCA Loadings", ["PC1", "PC2", "Variable"]),
        "pca-scores": ("PCA Scores", ["Score PC1", "Score PC2"]),
        "pca-scree": ("Scree Plot", ["Component", "Eigenvalue"]),
    }[kind]
    graph = {"name": title, "legend": False, "stat_plot": {"kind": kind, "report": True, "columns": plot_columns}}
    return Result(tables, curves, text, graph=graph)


_LINKAGE_LABEL = (("single", "Single"), ("complete", "Complete"), ("average", "Average"), ("ward", "Ward"))
_METRIC_LABEL = (("euclidean", "Euclidean"), ("sqeuclidean", "Squared Euclidean"), ("cityblock", "City block"),
                 ("chebyshev", "Chebyshev"), ("correlation", "Correlation"), ("cosine", "Cosine"))


def _run_hcluster(inp, p):
    cols = inp["cols"]
    names, a, mask = _complete_rows(cols, 1)
    # The form hides Distance for Ward linkage, so a value left over from an earlier choice must not apply.
    metric = "euclidean" if p["method"] == "ward" else p["metric"]
    r = _calc(multivariate.hcluster, a, p["method"], metric, p["nclusters"], p["standardize"])
    z = r["linkage"]
    rows = np.flatnonzero(mask) + 1
    n = len(rows)

    def joined(idx):
        # Observations use sheet row numbers like Leaf Row. A merged cluster gets a number after the last row,
        # so it cannot collide with a row of the sheet.
        idx = idx.astype(int)
        return np.where(idx < n, rows[np.minimum(idx, n - 1)], mask.size + (idx - n) + 1)
    tables = [("Step", list(range(1, len(z) + 1))), ("Joined A", joined(z[:, 0])), ("Joined B", joined(z[:, 1])),
              ("Distance", z[:, 2]), ("Size", z[:, 3]),
              ("Leaf Order", list(range(1, len(r["leaves"]) + 1))), ("Leaf Row", rows[r["leaves"]]),
              ("Dendrogram X", r["dendrogram_x"]), ("Dendrogram Y", r["dendrogram_y"])]
    tables += _kv([("Clusters", p["nclusters"]), ("Cophenetic Correlation", r["cophenetic"])], "Item", "Value")
    label = dict(_LINKAGE_LABEL)[p["method"]].lower()
    text = f"{label} linkage clustering of {_names(cols)}, {dict(_METRIC_LABEL)[metric].lower()} distance"
    graph = {"name": "Dendrogram", "legend": False,
             "stat_plot": {"kind": "dendrogram", "report": True,
                           "columns": ["Dendrogram X", "Dendrogram Y", "Leaf Row"]}}
    return Result(tables, [Curve("HClust_Cluster", _spread(mask, r["labels"].astype(float)),
                                 long_name="Cluster number", comment=text, plot=False)], text, graph=graph)


def _run_kmeans(inp, p):
    cols = inp["cols"]
    names, a, mask = _complete_rows(cols, 1)
    r = _calc(multivariate.kmeans, a, p["k"], p["seed"], p["max_iter"])
    k = p["k"]
    tables = [("Cluster", list(range(1, k + 1))), ("Size", r["sizes"])]
    tables += [(f"Center {n}", r["centers"][:, j]) for j, n in enumerate(names)]
    tables += _kv([("Inertia", r["inertia"]), ("Iterations", r["iterations"])], "Item", "Value")
    text = f"K-means clustering of {_names(cols)}, k = {k}"
    return Result(tables, [Curve("KMeans_Cluster", _spread(mask, r["labels"] + 1.0), long_name="Cluster number",
                                 comment=text, plot=False)], text)


def _group_labels(col, n):
    """Text label of each row of a group column, None where the value is missing."""
    if col.is_numeric:
        return [None if np.isnan(v) else f"{v:g}" for v in col.values[:n]]
    return [str(v) if str(v) != "" else None for v in col.values[:n]]


def _run_lda(inp, p):
    g, cols = inp["g"], inp["cols"]
    if any(c is g for c in cols):
        raise AnalysisError("The group column cannot also be a feature column.")
    n = min([len(g.values)] + [len(c.values) for c in cols])
    labels = _group_labels(g, n)
    names, a, mask = _complete_rows(cols, 1, [v is not None for v in labels])
    kept = [labels[i] for i in np.flatnonzero(mask)]
    r = _calc(multivariate.lda, a, kept, p["priors"])
    classes = r["classes"]
    m = r["axes"].shape[1]
    lds = [f"LD{j + 1}" for j in range(m)]
    tables = [("Class", classes), ("Constant", r["constants"])]
    tables += [(f"Function {c}", r["coefficients"][:, j]) for j, c in enumerate(names)]
    tables += [("Axis Variable", names)] + [(f"Axis {ld}", r["axes"][:, j]) for j, ld in enumerate(lds)]
    tables += [("Axis", list(range(1, m + 1))), ("Axis Eigenvalue", r["eigenvalues"]),
               ("Axis Proportion", r["proportion"])]
    tables += [("Actual", classes)] + [(f"Predicted {c}", r["confusion"][:, j]) for j, c in enumerate(classes)]
    correct = int(np.trace(r["confusion"]))
    tables += _kv([("Accuracy", r["accuracy"]), ("Correct", correct), ("Observations", len(a))], "Item", "Value")
    text = f"Discriminant analysis of {g.name} by {_names(cols)}"
    pred = np.full(n, "", dtype=object)
    pred[np.flatnonzero(mask)] = r["predicted"]
    curves = [Curve("LDA_Predicted", [str(v) for v in pred], long_name=f"Predicted {g.name}", comment=text,
                    plot=False)]
    curves += [Curve(f"LDA_{ld}", _spread(mask, r["scores"][:, j]), long_name=f"{ld} score", comment=text, plot=False)
               for j, ld in enumerate(lds)]
    return Result(tables, curves, text)


def _run_pls(inp, p):
    y, xs = inp["y"], inp["xs"]
    if any(c is y for c in xs):
        raise AnalysisError("The dependent column cannot also be an independent column.")
    names, a, mask = _complete_rows(list(xs) + [y], 2)
    r = _calc(multivariate.pls, a[:, :-1], a[:, -1], p["ncomp"], p["standardize"])
    k = p["ncomp"]
    coef = r["coefficients"][:, 0]
    tables = [("Variable", names[:-1]), ("Coefficient", coef),
              ("Component", list(range(1, k + 1))), ("R2 of X", r["r2x"]), ("Cumulative R2 of X", r["cumulative_r2x"]),
              ("R2 of Y", r["r2y"]), ("Cumulative R2 of Y", r["cumulative_r2y"])]
    sse = float(((a[:, -1] - r["predicted"][:, 0]) ** 2).sum())
    tables += _kv([("Intercept", float(r["intercept"][0])), ("R-Square", float(r["r2"][0])),
                   ("Root MSE", float(np.sqrt(sse / max(len(a) - k - 1, 1)))), ("Components", k),
                   ("Observations", len(a))], "Item", "Value")
    text = f"PLS regression of {y.name} on {_names(xs)}, {k} components"
    curves = [Curve(f"{y.name}_PLSFit", _spread(mask, r["predicted"][:, 0]), long_name=f"Predicted {y.name}",
                    comment=text, plot=False),
              Curve(f"{y.name}_PLSResid", _spread(mask, a[:, -1] - r["predicted"][:, 0]),
                    long_name=f"Residual of {y.name}", comment=text, plot=False)]
    curves += [Curve(f"PLS_T{j + 1}", _spread(mask, r["scores"][:, j]), long_name=f"Component {j + 1} score",
                     comment=text, plot=False) for j in range(k)]
    return Result(tables, curves, text, starts=("Variable", "Component", "Item"))


def _run_corr_matrix(inp, p):
    cols = inp["cols"]
    if len(cols) < 2:
        raise AnalysisError("Select at least 2 columns.")
    n = min(len(c.values) for c in cols)
    a = np.column_stack([_numeric(c)[:n].astype(float) for c in cols])
    names = [c.name for c in cols]
    r = _calc(multivariate.correlation_matrix, a, p["method"])
    pairs = multivariate.scatter_pairs(a, p["method"])
    tables = [("Variable", names)] + [(nm, r["r"][:, j]) for j, nm in enumerate(names)]
    tables += [("Pair X", [names[q["i"]] for q in pairs]), ("Pair Y", [names[q["j"]] for q in pairs]),
               ("Pair N", [q["n"] for q in pairs]), ("Pair Coefficient", [q["r"] for q in pairs]),
               ("Pair p-value", [q["p"] for q in pairs]), ("Pair Slope", [q["slope"] for q in pairs]),
               ("Pair Intercept", [q["intercept"] for q in pairs])]
    label = dict(_COEFFICIENTS)[p["method"]]
    graph = {"name": "Scatter Matrix", "legend": False,
             "stat_plot": {"kind": "scatter-matrix", "column_ids": [c.id for c in cols]}}
    return Result(tables, note=f"{label} correlation matrix of {_names(cols)}", graph=graph,
                  starts=("Variable", "Pair X"))


# Registry

def _opt(key, label, tip="", when=None, need=""):
    return Field(key, label, "optfloat", None, tip=tip, when=when, need=need)


_ON_GRAPH = "In the units of the X column. On the graph, drag the line, or drag across the graph to set it"
_BLANK_FIRST = "Blank: first X. On the graph, drag the line"
_BLANK_LAST = "Blank: last X. On the graph, drag the line"
_SS_INPUTS = (Input("x", "Strain (X)", "x"), Input("y", "Stress (Y)", "num"))
_SS_FIELDS = (
    Field("data", "Data", "choice", "stress", (("stress", "Stress-strain"), ("load", "Load-displacement"))),
    Field("strain_unit", "Strain unit", "choice", "auto", (("auto", "From column"), ("%", "%"), ("mm/mm", "mm/mm")),
          when=("data", ("stress",))),
    Field("stress_unit", "Stress unit", "choice", "auto",
          (("auto", "From column"), ("Pa", "Pa"), ("kPa", "kPa"), ("MPa", "MPa"), ("GPa", "GPa")),
          when=("data", ("stress",))),
    Field("disp_unit", "Displacement unit", "choice", "auto",
          (("auto", "From column"), ("µm", "µm"), ("mm", "mm"), ("m", "m")), when=("data", ("load",))),
    Field("load_unit", "Load unit", "choice", "auto", (("auto", "From column"), ("N", "N"), ("kN", "kN")),
          when=("data", ("load",))),
    _opt("area", "Cross-section area (mm²)", "", ("data", ("load",)), "area"),
    _opt("gauge", "Gauge length (mm)", "", ("data", ("load",)), "gauge"),
)
_STRENGTH_UNITS = (("MPa", "MPa"), ("GPa", "GPa"))


def _npts(default=1000):
    return Field("npts", "Curve points", "int", default, lo=2, hi=100000)


NORMALIZE_CHOICES = (("range", "Normalize to [0, 1]"), ("range100", "Normalize to [0, 100]"),
                     ("customrange", "Normalize to [v1, v2]"), ("snd", "Z scores"), ("max", "Divided by max"),
                     ("min", "Divided by min"), ("mean", "Divided by mean"), ("median", "Divided by median"),
                     ("sd", "Divided by SD"), ("norm", "Divided by norm"), ("sum", "Divided by sum"),
                     ("specify", "Divided by a value"))
_ALPHA = Field("alpha", "Significance level", "float", 0.05, lo=0.0001, hi=0.5)
_XY = (Input("x", "X", "x"), Input("y", "Y", "num"))
_TWO = (Input("a", "Column A", "num"), Input("b", "Column B", "num"))
_QUANTITIES = tuple(stats.QUANTITIES)
_FIND = (
    Field("method", "Method", "choice", "max", tuple(peaks.METHODS)),
    Field("direction", "Direction", "choice", "b", (("b", "Both"), ("p", "Positive"), ("n", "Negative"))),
    Field("npts", "Neighbor points", "int", 2, lo=1, hi=1000, when=("method", ("max",))),
    Field("smooth", "Smoothing points", "int", 0, lo=0, hi=1001),
    Field("filt", "Filter", "choice", "hp", tuple(peaks.FILTERS)),
    Field("value", "Filter value", "float", 10.0, lo=0, decimals=4),
)

def _labels(keys, names=None):
    names = names or {}
    return tuple((k, names.get(k, k.capitalize())) for k in keys)


INTERP2_CHOICES = (("nr", "Nearest neighbor"), ("rs", "Renka-Cline Shepard"), ("ta", "Triangulation"),
                   ("wa", "Weighted average"), ("rc", "Cloug-Tocher"), ("tps", "Thin plate spline"),
                   ("rk", "Kriging"), ("sp", "Smoothing spline"))
REDUCE_GROUP = (("points", "Every N points"), ("groups", "Number of groups"), ("inc", "X increment"))
REDUCE_EVEN = (("keep", "Keep points"), ("ratio", "Every N points"), ("inter", "X interval"),
               ("bins", "Number of points"), ("freq", "Frequency"))
FREQ2D_STATS = (("count", "Count"), ("freq", "Percent"))
_REDUCE_X = _labels(calc_analysis.REDUCEXY_X, {"ave": "Mean", "xatminy": "X at minimum Y", "xatmaxy": "X at maximum Y",
                                                "begin": "Group start", "center": "Group center", "end": "Group end"})
_REDUCE_Y = _labels(calc_analysis.REDUCEXY_Y, {"ave": "Mean", "sd": "SD", "se": "SE", "rms": "RMS"})
_CURVE_OPS = tuple((k, _CURVE_OP_LABEL[k]) for k in calc_analysis.CURVE_OPS)
_RANGE = tuple(_opt(k, label, "Blank: range of the data")
               for k, label in (("x1", "From X"), ("x2", "To X"), ("y1", "From Y"), ("y2", "To Y")))
_AVG_RANGE = (_opt("x1", "From X", "", ("avex", ("custom",))), _opt("x2", "To X", "", ("avex", ("custom",))))
_NL_FUNCS = tuple((k, k) for k in fitter.NL_MODELS)

_OPS = (
    Op("fit.multi", "Multiple Regression", ("Analyze", "Fitting"), "FitMR", _run_fit_multi,
       (Input("y", "Dependent (Y)", "num"), Input("xs", "Independent", "nums")),
       (_opt("fix_intercept", "Fixed intercept", "Leave blank to fit the intercept"),),
       tables=True, curves=True, tip="Fit Y as a linear function of several columns"),
    Op("fit.global", "Global Fit", ("Analyze", "Fitting"), "FitGlobal", _run_fit_global,
       (Input("x", "X", "x"), Input("ys", "Datasets (one Y column each)", "nums")),
       (Field("model", "Function", "choice", "ExpDec1", _NL_FUNCS),
        Field("shared", "Shared parameters", "text", "", tip="Parameter names separated by commas; blank: none")),
       tables=True, curves=True, tip="Fit one function to several Y columns with shared parameters"),
    Op("fit.simulate", "Simulate Curve", ("Analyze", "Fitting"), "Sim", _run_simulate, (),
       (Field("model", "Function", "choice", "Linear",
              (("Linear", "Linear"), ("Polynomial", "Polynomial")) + _NL_FUNCS),
        Field("order", "Polynomial order", "int", 2, lo=1, hi=9, when=("model", ("Polynomial",))),
        Field("values", "Parameter values", "text", "", tip="Numbers in the order of the function parameters. Blank: 1 each"),
        Field("xmin", "From X", "float", 0.0, lo=-1e12), Field("xmax", "To X", "float", 10.0, lo=-1e12),
        Field("npts", "Points", "int", 100, lo=2, hi=1000000),
        Field("noise", "Noise (% of range)", "float", 0.0, lo=0, hi=100),
        Field("seed", "Noise seed", "int", 1, lo=0, hi=2_000_000_000)),
       curves=True, tip="Add the curve of a function with the parameter values you give"),
    Op("signal.ifft", "IFFT", ("Analyze", "Signal"), "IFFT", _run_ifft,
       (Input("re", "Real", "num"), Input("im", "Imaginary", "opt")),
       (Field("df", "Frequency step", "float", 1.0, lo=1e-12, decimals=6),
        Field("shift", "Spectrum is centered on zero", "bool", True),
        Field("win", "Window", "choice", "rect", tuple(signals.WINDOWS))),
       tables=True, tip="Inverse Fourier transform"),
    Op("signal.conv", "Convolution", ("Analyze", "Signal"), "Conv", _run_conv,
       (Input("sig", "Signal", "num"), Input("resp", "Response", "num")),
       (Field("dt", "Step", "float", 1.0, lo=1e-12, decimals=6), Field("norm", "Normalize the response", "bool", False),
        Field("wrap", "Wrap the response", "bool", False), Field("circular", "Circular", "bool", False)),
       curves=True, tip="Convolve a signal with a response"),
    Op("signal.deconv", "Deconvolution", ("Analyze", "Signal"), "Deconv", _run_deconv,
       (Input("sig", "Signal", "num"), Input("resp", "Response", "num")),
       (Field("dt", "Step", "float", 1.0, lo=1e-12, decimals=6), Field("norm", "Normalize the response", "bool", True),
        Field("wrap", "Wrap the response", "bool", False)),
       curves=True, tip="Remove a response from a signal"),
    Op("signal.envelope", "Envelope", ("Analyze", "Signal"), "Envelope", _run_envelope, _XY,
       (Field("method", "Method", "choice", "hilbert", (("hilbert", "Hilbert transform"), ("peaks", "Peak spline"))),),
       curves=True, tip="Add the upper and lower envelope of Y"),
    Op("calc.polygon", "Polygon Area", ("Analyze", "Calculus"), "PolyArea", _run_polygon, _XY,
       (Field("area_type", "Area", "choice", "math", (("math", "Mathematical"), ("abs", "Absolute"))),),
       tables=True, tip="Area of the polygon the points describe"),
    Op("peaks.fwhm", "FWHM", ("Analyze", "Peaks"), "FWHM", _run_fwhm, _XY,
       (Field("min_height", "Minimum height (%)", "float", 10.0, lo=0, hi=100),),
       tables=True, tip="Full width at half maximum of each peak"),
    Op("curve.average", "Average Curves", ("Analyze", "Curves"), "AvgCurve", _run_average,
       (Input("x", "X", "x"), Input("ys", "Curves (one Y column each)", "nums")),
       (Field("avex", "Averaged X", "choice", "common", (("common", "Common range"), ("same", "Same X values"),
                                                          ("full", "Full range"), ("custom", "Custom range"))),
        Field("npts", "Points", "optfloat", None, tip="Blank: automatic", when=("avex", ("common", "full", "custom"))),
        Field("interp", "Interpolation", "choice", "linear", (("linear", "Linear"), ("spline", "Cubic spline")),
              when=("avex", ("common", "full", "custom")))) + _AVG_RANGE
       + (Field("tol", "X tolerance", "float", 1e-6, lo=0, decimals=8, when=("avex", ("same",))),),
       curves=True, tip="Average several curves and add the SD and SE"),
    Op("curve.merge", "Merge Curves", ("Analyze", "Curves"), "Merge", _run_merge,
       (Input("x", "X", "x"), Input("ys", "Curves (one Y column each)", "nums")),
       (Field("sortx", "Sort by X", "choice", "asc", (("asc", "Ascending"), ("desc", "Descending"), ("none", "Keep order"))),),
       curves=True, tip="Join several curves into one"),
    Op("curve.math", "Curve Math", ("Analyze", "Curves"), "CurveMath", _run_curve_math,
       _XY + (Input("rx", "Reference X", "opt"), Input("ry", "Reference Y", "opt")),
       (Field("op", "Operation", "choice", "add", _CURVE_OPS),
        _opt("const", "Constant", "Used when there is no reference curve. Blank: 0"),
        Field("common", "Use the common X range", "bool", False),
        Field("formula", "Formula in y1 and y2", "text", "", when=("op", ("custom",)), need="formula")),
       curves=True, tip="Combine a curve with a constant or a reference curve"),
    Op("curve.column_math", "Column Math", ("Analyze", "Curves"), "ColMath", _run_column_math,
       (Input("a", "Column A", "num"), Input("b", "Column B", "opt")),
       (Field("op", "Operation", "choice", "add", _CURVE_OPS),
        _opt("const", "Constant", "Used when there is no column B. Blank: 0"),
        Field("formula", "Formula in x1 and x2", "text", "", when=("op", ("custom",)), need="formula")),
       curves=True, tip="Row-by-row arithmetic on columns"),
    Op("curve.trace", "Trace Interpolation", ("Analyze", "Curves"), "Trace", _run_trace,
       (Input("cols", "Columns (X, Y, ...)", "nums"),),
       (Field("method", "Method", "choice", "linear", (("linear", "Linear"), ("spline", "Cubic spline"),
                                                        ("bspline", "Cubic B-spline"))),
        _opt("npts", "Points", "Blank: automatic")),
       curves=True, tip="Resample a path by its length"),
    Op("curve.interp2", "2D Interpolation", ("Analyze", "Curves"), "Interp2D", _run_interp2,
       (Input("x", "X", "num"), Input("y", "Y", "num"), Input("z", "Z", "num")),
       (Field("method", "Method", "choice", "ta", INTERP2_CHOICES),
        Field("ncols", "Columns", "int", 20, lo=2, hi=1000), Field("nrows", "Rows", "int", 20, lo=2, hi=1000))
       + _RANGE + (Field("radius", "Radius", "float", 2.0, lo=1e-12, when=("method", ("wa",))),
                   Field("nq", "Quadratic points", "int", 18, lo=1, hi=1000, when=("method", ("rs",))),
                   Field("nw", "Weighted points", "int", 9, lo=1, hi=1000, when=("method", ("rs",))),
                   _opt("smooth", "Smoothing", "Blank: default", ("method", ("rk", "sp")))),
       tables=True, tip="Interpolate scattered XYZ points onto a grid"),
    Op("curve.interp3", "3D Interpolation", ("Analyze", "Curves"), "Interp3D", _run_interp3,
       (Input("x", "X", "num"), Input("y", "Y", "num"), Input("z", "Z", "num"), Input("f", "Value", "num")),
       (Field("pts", "Points per axis", "int", 10, lo=2, hi=200),)
       + tuple(_opt(k, label, "Blank: range of the data") for k, label in (
           ("x1", "From X"), ("x2", "To X"), ("y1", "From Y"), ("y2", "To Y"), ("z1", "From Z"), ("z2", "To Z"))),
       tables=True, tip="Interpolate scattered XYZ and value points onto a grid"),
    Op("reduce.group", "By Group", ("Analyze", "Data Reduction"), "ReduceGroup", _run_reduce_group, _XY,
       (Field("subgroup", "Group by", "choice", "points", REDUCE_GROUP),
        Field("points", "Points per group", "int", 10, lo=1, hi=1000000, when=("subgroup", ("points",))),
        Field("groups", "Number of groups", "int", 10, lo=1, hi=1000000, when=("subgroup", ("groups",))),
        _opt("xincr", "X increment", "Blank: automatic", ("subgroup", ("inc",))),
        Field("divide", "Divide", "choice", "src", (("src", "The data range"), ("range", "From X to X")),
              when=("subgroup", ("groups", "inc"))),
        _opt("start", "From X", _BLANK_FIRST), _opt("end", "To X", _BLANK_LAST),
        Field("xstats", "X of a group", "choice", "ave", _REDUCE_X),
        Field("ystats", "Y of a group", "choice", "ave", _REDUCE_Y)),
       curves=True, marks=("start", "end"), marks_blank="ends", preview_points=True, tip="Replace groups of points by one point each"),
    Op("reduce.even", "Evenly Spaced", ("Analyze", "Data Reduction"), "ReduceEven", _run_reduce_even, _XY,
       (Field("subgroup", "Spacing", "choice", "keep", REDUCE_EVEN),
        Field("keep", "Points to keep", "int", 50, lo=2, hi=1000000, when=("subgroup", ("keep",)),
              tip="Original points evenly spread over the rows; nothing is averaged"),
        Field("rfactor", "Points per group", "int", 4, lo=1, hi=1000000, when=("subgroup", ("ratio",))),
        Field("variation", "X spacing tolerance (%)", "float", 5.0, lo=0, hi=100, when=("subgroup", ("ratio",))),
        Field("dx", "X interval", "float", 0.25, lo=1e-12, when=("subgroup", ("inter",))),
        Field("bins", "Points", "int", 10, lo=1, hi=1000000, when=("subgroup", ("bins",)),
              tip="The range is cut into this many bins of equal X width; each gives one point"),
        Field("rfre", "Frequency", "float", 8.0, lo=1e-12, when=("subgroup", ("freq",))),
        Field("range", "Range", "choice", "all", (("all", "All data"), ("part", "From X to X"))),
        _opt("start", "From X", _BLANK_FIRST, ("range", ("part",))),
        _opt("end", "To X", _BLANK_LAST, ("range", ("part",))),
        Field("method", "Y of a group", "choice", "ymeanxbinc", (("yfirstxfirst", "First point"),
                                                                  ("ymeanxbinc", "Mean of the group"),
                                                                  ("yranxbinc", "Random point")),
              when=("subgroup", ("ratio", "inter", "bins", "freq"))),
        Field("seed", "Random seed", "int", 1, lo=0, hi=2_000_000_000, when=("method", ("yranxbinc",)))),
       curves=True, marks=("start", "end"), marks_blank="ends", preview_points=True,
       tip="Keep fewer points of a curve, evenly spread"),
    Op("reduce.dup", "Duplicate X", ("Analyze", "Data Reduction"), "ReduceDup", _run_reduce_dup, _XY,
       (Field("method", "Y of duplicates", "choice", "mean", _labels(calc_analysis.REDUCEDUP_Y, {"sd": "SD", "se": "SE", "rms": "RMS"})),
        Field("tol", "X tolerance", "float", 1e-8, lo=0, decimals=10)),
       tables=True, curves=True, preview_points=True, tip="Combine the points that share an X value"),
    Op("stats.freq2d", "2D Frequency", ("Statistics", "Descriptive"), "Freq2D", _run_freq2d,
       (Input("a", "X", "num"), Input("b", "Y", "num")),
       (Field("mode", "Bins", "choice", "auto", (("auto", "Automatic"), ("manual", "Manual"))),
        Field("stat", "Value", "choice", "count", FREQ2D_STATS),
        Field("xstart", "X first bin start", "float", 0.0, lo=-1e12, when=("mode", ("manual",))),
        Field("xstep", "X bin width", "float", 1.0, lo=1e-12, when=("mode", ("manual",))),
        Field("xcount", "X bins", "int", 10, lo=1, hi=1000, when=("mode", ("manual",))),
        Field("ystart", "Y first bin start", "float", 0.0, lo=-1e12, when=("mode", ("manual",))),
        Field("ystep", "Y bin width", "float", 1.0, lo=1e-12, when=("mode", ("manual",))),
        Field("ycount", "Y bins", "int", 10, lo=1, hi=1000, when=("mode", ("manual",)))),
       tables=True, tip="Count the points in a grid of X and Y bins"),
    Op("stats.dist", "Distribution", ("Statistics", "Descriptive"), "Dist", _run_distribution, (),
       (Field("dist", "Distribution", "choice", "normal", tuple((k, v[0]) for k, v in stats.DISTS.items())),
        Field("params", "Parameters", "text", "", tip="Numbers separated by commas. Blank: defaults"),
        Field("x", "X", "optfloat", 0.0, tip="Density and cumulative probability at X", need="x or p"),
        _opt("p", "Cumulative probability", "Gives the X for this probability", need="x or p")),
       tables=True, tip="Density, cumulative probability and inverse of a distribution"),
    Op("stats.corr", "Correlation Coefficient", ("Statistics", "Tests"), "CorrCoef", _run_corr_coef,
       (Input("cols", "Columns", "nums"),),
       (Field("method", "Coefficient", "choice", "pearson", _COEFFICIENTS),),
       tables=True, tip="Correlation of each pair of columns, with p-values"),
    Op("fit.linear", "Linear Fit", ("Analyze", "Fitting"), "FitLin", _run_fit_linear, _XY,
       (_opt("fix_intercept", "Fixed intercept", "Leave blank to fit the intercept"), _npts(200)),
       tables=True, curves=True, tip="Fit a straight line to Y against X"),
    Op("fit.poly", "Polynomial Fit", ("Analyze", "Fitting"), "FitPoly", _run_fit_poly, _XY,
       (Field("order", "Order", "int", 2, lo=1, hi=9), _npts(200)),
       tables=True, curves=True, tip="Fit a polynomial to Y against X"),
    Op("fit.nl", "Nonlinear Fit", ("Analyze", "Fitting"), "FitNL", _run_fit_nl, _XY,
       (Field("model", "Function", "choice", "ExpDec1", tuple((k, k) for k in fitter.NL_MODELS)), _npts(200)),
       tables=True, curves=True, tip="Fit a built-in nonlinear function"),
    Op("fit.user", "User Function Fit", ("Analyze", "Fitting"), "FitUser", _run_fit_user, _XY,
       (Field("name", "Name", "text", "User"), Field("expr", "Formula in x", "text", "a*x + b"),
        Field("params", "Parameters", "text", "a, b", tip="Names separated by commas"),
        Field("init", "Initial values", "text", "1, 1", tip="Numbers separated by commas"), _npts(200)),
       tables=True, curves=True, tip="Fit a formula you type"),
    Op("calc.diff", "Differentiate", ("Analyze", "Calculus"), "Diff", _run_diff, _XY,
       (Field("order", "Order", "int", 1, lo=1, hi=9),
        Field("smooth", "Savitzky-Golay smoothing", "bool", False),
        Field("polyorder", "Polynomial order", "int", 2, lo=1, hi=9, when=("smooth", (True,))),
        Field("npts", "Window points", "int", 5, lo=3, hi=1001, when=("smooth", (True,)))),
       curves=True, tip="Add the derivative of Y with respect to X"),
    Op("calc.integrate", "Integrate", ("Analyze", "Calculus"), "Integ", _run_integrate, _XY,
       (Field("area_type", "Area", "choice", "math", (("math", "Mathematical"), ("abs", "Absolute"))),
        Field("baseline", "Subtract a line between the ends", "bool", False)),
       tables=True, curves=True, tip="Integrate Y over X with the trapezoid rule"),
    Op("signal.smooth", "Smooth", ("Analyze", "Signal"), "Smooth", _run_smooth, _XY,
       (Field("method", "Method", "choice", "sg", (("sg", "Savitzky-Golay"), ("aav", "Adjacent averaging"),
                                                    ("pf", "Percentile filter"), ("fft", "FFT filter"))),
        Field("npts", "Window points", "int", 5, lo=2, hi=100001),
        Field("polyorder", "Polynomial order", "int", 2, lo=1, hi=9, when=("method", ("sg",))),
        Field("boundary", "Boundary", "choice", "none", tuple((b, b.capitalize()) for b in calc_analysis.BOUNDARIES),
              when=("method", ("sg", "aav", "pf"))),
        Field("weight", "Weighted", "bool", False, when=("method", ("aav",))),
        Field("percent", "Percentile", "float", 50.0, lo=0, hi=100, when=("method", ("pf",)))),
       curves=True, tip="Add a smoothed copy of Y"),
    Op("signal.interp", "Interpolate", ("Analyze", "Signal"), "Interp", _run_interp, _XY,
       (Field("method", "Method", "choice", "linear", (("linear", "Linear"), ("spline", "Cubic spline"),
                                                        ("bspline", "Cubic B-spline"), ("akima", "Akima"))),
        Field("npts", "Points", "int", 100, lo=2, hi=1000000), _opt("x1", "From X", "Blank: first X"),
        _opt("x2", "To X", "Blank: last X"),
        Field("sf", "Smoothing factor", "float", 0.0, lo=0, when=("method", ("bspline",)))),
       curves=True, tip="Add Y values at evenly spaced X"),
    Op("signal.fft", "FFT", ("Analyze", "Signal"), "FFT", _run_fft, _XY,
       (Field("win", "Window", "choice", "rect", tuple(signals.WINDOWS)),),
       tables=True, tip="Fourier transform of Y"),
    Op("signal.fft_filter", "FFT Filter", ("Analyze", "Signal"), "FFTFilter", _run_fft_filter, _XY,
       (Field("kind", "Filter", "choice", "low", tuple(signals.FILTERS)),
        _opt("cutoff", "Cutoff frequency", "Blank: 25 % of the Nyquist frequency", ("kind", ("low", "high"))),
        _opt("freq1", "Lower frequency", "Blank: 25 %", ("kind", ("bandpass", "bandblock"))),
        _opt("freq2", "Upper frequency", "Blank: 75 %", ("kind", ("bandpass", "bandblock"))),
        _opt("passf", "Pass frequency", "Blank: 25 %", ("kind", ("lowpp",))),
        _opt("stop", "Stop frequency", "Blank: 75 %", ("kind", ("lowpp",))),
        _opt("threshold", "Threshold", "Blank: 10 % of the largest amplitude", ("kind", ("threshold",))),
        Field("offset", "Keep the DC offset", "bool", True, when=("kind", ("high", "bandpass", "bandblock")))),
       curves=True, tip="Add Y with some frequencies removed"),
    Op("signal.corr", "Correlation", ("Analyze", "Signal"), "Corr", _run_corr, _TWO,
       (Field("kind", "Type", "choice", "linear", (("linear", "Linear"), ("circular", "Circular"))),
        Field("norm", "Normalize", "bool", False), Field("dt", "Lag step", "float", 1.0, lo=1e-12)),
       tables=True, tip="Cross-correlation of two columns"),
    Op("peaks.find", "Find Peaks", ("Analyze", "Peaks"), "FindPeaks", _run_find_peaks, _XY, _FIND,
       tables=True, tip="List the peaks of Y"),
    Op("peaks.baseline", "Baseline", ("Analyze", "Signal"), "Baseline", _run_baseline, _XY,
       (Field("mode", "Mode", "choice", "user", tuple(m for m in peaks.BASE_MODES if m[0] != "none")),
        Field("const", "Constant", "choice", "min", tuple(peaks.CONST_KINDS), when=("mode", ("const",))),
        Field("cval", "Custom value", "float", 0.0, lo=-1e12, when=("mode", ("const",))),
        Field("anchors", "Anchor points", "int", 8, lo=2, hi=1000, when=("mode", ("user",))),
        Field("anchor_method", "Find anchors by", "choice", "d2", tuple(peaks.ANCHOR_METHODS),
              when=("mode", ("user",))),
        Field("connect", "Connect with", "choice", "line", tuple(peaks.CONNECT), when=("mode", ("user",))),
        Field("order", "Polynomial order", "int", 2, lo=1, hi=9, when=("mode", ("user",))),
        Field("als_lambda", "Smoothness", "float", 1e4, lo=0, decimals=1, when=("mode", ("als",))),
        Field("als_p", "Asymmetry", "float", 0.001, lo=0, hi=1, decimals=6, when=("mode", ("als",)))),
       curves=True, tip="Add a baseline and the data minus the baseline"),
    Op("peaks.integrate", "Integrate Peaks", ("Analyze", "Peaks"), "IntPeaks", _run_integrate_peaks, _XY,
       (Field("min_height", "Minimum height (%)", "float", 10.0, lo=0, hi=100),),
       tables=True, tip="Area, width and center of each peak"),
    Op("peaks.fit", "Multi-peak Fit", ("Analyze", "Peaks"), "PeakFit", _run_peak_fit, _XY,
       (Field("func", "Peak function", "choice", "Gauss", tuple(peaks.PEAK_FUNCS)),
        Field("centers", "Peak centers (X)", "text", "", tip="Numbers separated by commas. Blank: find peaks"),
        Field("min_height", "Minimum height (%)", "float", 10.0, lo=0, hi=100)),
       tables=True, curves=True, tip="Fit a sum of peaks"),
    Op("curve.normalize", "Normalize", ("Statistics", "Descriptive"), "Norm", _run_normalize, _XY,
       (Field("method", "Method", "choice", "range", NORMALIZE_CHOICES),
        Field("val", "Divisor", "float", 1.0, lo=-1e12, when=("method", ("specify",))),
        Field("v1", "Lower value", "float", 0.0, lo=-1e12, when=("method", ("customrange",))),
        Field("v2", "Upper value", "float", 1.0, lo=-1e12, when=("method", ("customrange",)))),
       curves=True, tip="Add a rescaled copy of Y"),
    Op("curve.subtract_line", "Subtract Line", ("Analyze", "Curves"), "SubLine", _run_subtract_line, _XY,
       (_opt("x1", "X1", "Blank: first point"), _opt("y1", "Y1", "Blank: first point"),
        _opt("x2", "X2", "Blank: last point"), _opt("y2", "Y2", "Blank: last point")),
       curves=True, tip="Subtract the line through two points"),
    Op("stats.describe", "Descriptive Statistics", ("Statistics", "Descriptive"), "DescStats", _run_describe,
       (Input("cols", "Columns", "nums"),),
       (Field("quantities", "Statistics", "multi", list(stats.DEFAULT_COL), _QUANTITIES),),
       tables=True, tip="Mean, SD, median and more for each column"),
    Op("stats.row_stats", "Row Statistics", ("Statistics", "Descriptive"), "RowStats", _run_row_stats,
       (Input("cols", "Columns", "nums"),),
       (Field("quantities", "Statistics", "multi", list(stats.DEFAULT_ROW), _QUANTITIES),),
       curves=True, tip="Statistics across the columns, row by row"),
    Op("stats.freq", "Frequency Count", ("Statistics", "Descriptive"), "Freq", _run_freq,
       (Input("y", "Column", "num"),),
       (Field("mode", "Bins", "choice", "auto", (("auto", "Automatic"), ("manual", "Manual"))),
        Field("start", "First bin start", "float", 0.0, lo=-1e12, when=("mode", ("manual",))),
        Field("step", "Bin width", "float", 1.0, lo=1e-12, when=("mode", ("manual",))),
        Field("count", "Number of bins", "int", 10, lo=1, hi=100000, when=("mode", ("manual",)))),
       tables=True, tip="Count the values in bins"),
    Op("stats.discfreq", "Discrete Frequency", ("Statistics", "Descriptive"), "DiscFreq", _run_discfreq,
       (Input("y", "Column", "any"),),
       (Field("sensitive", "Case sensitive", "bool", False),
        Field("sort", "Sort by", "choice", "cdesc", (("cdesc", "Count, descending"), ("vasc", "Value, ascending"),
                                                      ("vdesc", "Value, descending"), ("cat", "First appearance")))),
       tables=True, tip="Count each distinct value"),
    Op("stats.t1", "One-Sample t-Test", ("Statistics", "Tests"), "OneSampleT", _run_t1,
       (Input("y", "Column", "num"),),
       (Field("mu", "Test mean", "float", 0.0, lo=-1e12), Field("alt", "Alternative", "choice", "two", _ALT), _ALPHA),
       tables=True, tip="Compare the mean of a column with a value"),
    Op("stats.t2", "Two-Sample t-Test", ("Statistics", "Tests"), "TwoSampleT", _run_t2, _TWO,
       (Field("alt", "Alternative", "choice", "two", _ALT), _ALPHA),
       tables=True, tip="Compare the means of two independent columns"),
    Op("stats.paired", "Paired t-Test", ("Statistics", "Tests"), "PairedT", _run_paired, _TWO,
       (Field("alt", "Alternative", "choice", "two", _ALT), _ALPHA),
       tables=True, tip="Compare two columns of paired rows"),
    Op("stats.normality", "Normality Test", ("Statistics", "Tests"), "Normality", _run_normality,
       (Input("cols", "Columns", "nums"),),
       (Field("tests", "Tests", "multi", ["sw", "lf", "ad"], NORMALITY_TESTS), _ALPHA),
       tables=True, tip="Test whether each column is normally distributed"),
    Op("stats.grubbs", "Grubbs Test", ("Statistics", "Tests"), "Grubbs", _run_grubbs,
       (Input("y", "Column", "num"),), (_ALPHA,), tables=True, tip="Test the most extreme value as an outlier"),
    Op("stats.qtest", "Q Test", ("Statistics", "Tests"), "QTest", _run_qtest,
       (Input("y", "Column", "num"),),
       (Field("alpha", "Significance level", "choice", 0.05, ((0.1, "0.1"), (0.05, "0.05"), (0.01, "0.01"))),),
       tables=True, tip="Dixon's Q test for an outlier, 3 to 10 values"),
    Op("stats.pca", "Principal Component Analysis", ("Statistics", "Multivariate"), "PCA", _run_pca,
       (Input("cols", "Variables", "nums"),),
       (Field("standardize", "Standardize the variables", "bool", True),
        Field("ncomp", "Components", "int", 0, lo=0, hi=1000, tip="0: all components"),
        Field("plot", "Plot", "choice", "biplot", (("biplot", "Biplot"), ("pca-scores", "Scores"),
                                                    ("pca-loadings", "Loadings"), ("pca-scree", "Scree")),
              tip="Two-component views use PC1 and PC2. With one component, show the scree plot.")),
       tables=True, curves=True, tip="Scores, loadings, explained variance, scree and biplot data"),
    Op("stats.hcluster", "Hierarchical Clustering", ("Statistics", "Multivariate"), "HClust", _run_hcluster,
       (Input("cols", "Variables", "nums"),),
       (Field("method", "Linkage", "choice", "average", _LINKAGE_LABEL),
        Field("metric", "Distance", "choice", "euclidean", _METRIC_LABEL, when=("method", ("single", "complete", "average"))),
        Field("nclusters", "Clusters", "int", 3, lo=1, hi=100000),
        Field("standardize", "Standardize the variables", "bool", False)),
       tables=True, curves=True, tip="Cluster rows, with the linkage table and dendrogram coordinates"),
    Op("stats.kmeans", "K-Means Clustering", ("Statistics", "Multivariate"), "KMeans", _run_kmeans,
       (Input("cols", "Variables", "nums"),),
       (Field("k", "Clusters (k)", "int", 3, lo=1, hi=100000),
        Field("seed", "Random seed", "int", 1, lo=0, hi=2_000_000_000),
        Field("max_iter", "Maximum iterations", "int", 100, lo=1, hi=100000)),
       tables=True, curves=True, tip="Cluster rows around k centers"),
    Op("stats.lda", "Discriminant Analysis", ("Statistics", "Multivariate"), "LDA", _run_lda,
       (Input("g", "Group", "any"), Input("cols", "Variables", "nums")),
       (Field("priors", "Prior probabilities", "choice", "proportional",
              (("proportional", "Group sizes"), ("equal", "Equal"))),),
       tables=True, curves=True, tip="Linear discriminant functions, classification table and accuracy"),
    Op("stats.pls", "PLS Regression", ("Statistics", "Multivariate"), "PLS", _run_pls,
       (Input("y", "Dependent (Y)", "num"), Input("xs", "Independent", "nums")),
       (Field("ncomp", "Components", "int", 2, lo=1, hi=1000),
        Field("standardize", "Standardize the variables", "bool", True)),
       tables=True, curves=True, tip="Partial least squares regression (NIPALS)"),
    Op("stats.corrmatrix", "Correlation Matrix", ("Statistics", "Multivariate"), "CorrMatrix", _run_corr_matrix,
       (Input("cols", "Variables", "nums"),),
       (Field("method", "Coefficient", "choice", "pearson", _COEFFICIENTS[:2]),),
       tables=True, tip="Correlation of every pair of columns, with scatter matrix data"),
    Op("stats.anova1", "One-Way ANOVA", ("Statistics", "ANOVA"), "OneWayANOVA", _run_anova1,
       (Input("cols", "Groups (one column each)", "nums"),),
       (_ALPHA, Field("tukey", "Tukey comparison", "bool", True), Field("bonferroni", "Bonferroni comparison", "bool", False)),
       tables=True, tip="Compare the means of several columns"),
    Op("stats.anova2", "Two-Way ANOVA", ("Statistics", "ANOVA"), "TwoWayANOVA", _run_anova2,
       (Input("y", "Data", "num"), Input("fa", "Factor A", "any"), Input("fb", "Factor B", "any")),
       (_ALPHA, Field("interaction", "Include interaction", "bool", True)),
       tables=True, tip="Effect of two factors on one data column"),
    Op("materials.modulus", "Elastic Modulus", ("Analyze", "Materials"), "Modulus", _run_modulus, _SS_INPUTS,
       _SS_FIELDS + (
        Field("method", "Method", "choice", "fit", materials.METHODS,
              tip="Fit: line through the points in the range. Chord: line between two points. Tangent: slope at "
                  "one point"),
        _opt("x1", "From X", _ON_GRAPH, ("method", ("fit", "chord")), "x1"),
        _opt("x2", "To X", _ON_GRAPH, ("method", ("fit", "chord")), "x2"),
        _opt("at", "At X", _ON_GRAPH, ("method", ("tangent",)), "at"),
        Field("points", "Points", "int", 5, lo=2, hi=1001, when=("method", ("tangent",)),
              tip="Measured points nearest to At X"),
        Field("origin", "Line through the origin", "bool", False, when=("method", ("fit",))),
        Field("out_unit", "Result unit", "choice", "GPa", (("GPa", "GPa"), ("MPa", "MPa")))),
       tables=True, curves=True, marks=("x1", "x2", "at"), tip="Elastic modulus from the slope of a stress-strain curve"),
    Op("materials.yield", "Offset Yield Strength", ("Analyze", "Materials"), "Yield", _run_yield, _SS_INPUTS,
       _SS_FIELDS + (
        _opt("x1", "From X", _ON_GRAPH + ". The elastic line is fitted over this range", need="x1"),
        _opt("x2", "To X", _ON_GRAPH, need="x2"),
        Field("offset", "Offset (%)", "float", 0.2, lo=0.001, hi=10.0, decimals=3, tip="Strain offset in percent"),
        Field("out_unit", "Result unit", "choice", "MPa", _STRENGTH_UNITS)),
       tables=True, curves=True, marks=("x1", "x2"),
       tip="Stress where the elastic line, moved by the offset strain, meets the curve"),
    Op("materials.tensile", "Tensile Strength", ("Analyze", "Materials"), "Tensile", _run_tensile, _SS_INPUTS,
       _SS_FIELDS + (Field("out_unit", "Result unit", "choice", "MPa", _STRENGTH_UNITS),),
       tables=True, tip="Highest stress of the curve, and the strain and stress at its last point"),
    Op("materials.toughness", "Toughness", ("Analyze", "Materials"), "Toughness", _run_toughness, _SS_INPUTS,
       _SS_FIELDS + (Field("shade", "Shade the area", "bool", True,
                           tip="Add the area under the curve to the graph as a filled series"),),
       tables=True, curves=True, tip="Area under the whole stress-strain curve, in MJ/m³"),
)

# The order of the menu items inside each submenu.
_ORDER = (
    "fit.linear", "fit.poly", "fit.nl", "fit.user", "fit.multi", "fit.global", "fit.simulate",
    "signal.smooth", "signal.fft", "signal.ifft", "signal.fft_filter", "signal.conv", "signal.deconv", "signal.corr",
    "signal.interp", "peaks.baseline", "signal.envelope",
    "calc.integrate", "calc.diff", "calc.polygon",
    "peaks.find", "peaks.integrate", "peaks.fwhm", "peaks.fit",
    "curve.average", "curve.merge", "curve.math", "curve.column_math", "curve.subtract_line", "curve.trace",
    "curve.interp2", "curve.interp3",
    "reduce.group", "reduce.even", "reduce.dup",
    "materials.modulus", "materials.yield", "materials.tensile", "materials.toughness",
    "stats.describe", "stats.row_stats", "stats.freq", "stats.discfreq", "stats.freq2d", "stats.dist",
    "curve.normalize",
    "stats.t1", "stats.t2", "stats.paired", "stats.normality", "stats.corr", "stats.grubbs", "stats.qtest",
    "stats.anova1", "stats.anova2",
    "stats.pca", "stats.hcluster", "stats.kmeans", "stats.lda", "stats.pls", "stats.corrmatrix",
) + DOE_ORDER + RELIABILITY_ORDER
_BY_ID = {op.id: op for op in _OPS + DOE_OPS + RELIABILITY_OPS}
assert sorted(_ORDER) == sorted(_BY_ID), "every operation needs a place in _ORDER"
OPS = {op_id: _BY_ID[op_id] for op_id in _ORDER}
SUBMENUS = {"Analyze": ("Recent", "Fitting", "Signal", "Calculus", "Peaks", "Curves", "Data Reduction",
                        "Materials"),
            "Statistics": ("Recent", "Descriptive", "Tests", "ANOVA", "Multivariate"),
            "DOE": ("Recent", "Create Design", "Modify Design", "Analyze", "Plots", "Optimize"),
            "Reliability": ("Recent",)}
