"""The Reliability operations: life data, probability plots, accelerated life, fatigue, degradation, growth and
system reliability. Each one reads columns, calls xyplane.calc.reliability and returns a Result.

A censor column is optional. A blank cell or 0 is a failure; any other number is a censored (suspended) unit."""

import numpy as np

from xyplane.calc import reliability as rel
from xyplane.ui.analysis_core import AnalysisError, Curve, Field, Input, Op, Result

_DIST = (("weibull", "Weibull"), ("lognormal", "Lognormal"), ("exponential", "Exponential"))
_METHOD = (("mle", "Maximum likelihood"), ("rry", "Rank regression (Y on X)"), ("rrx", "Rank regression (X on Y)"))
_PARAMS = {"weibull": ("Shape (beta)", "Scale (eta)"), "lognormal": ("Log mean (mu)", "Log SD (sigma)"),
           "exponential": ("Mean life",)}
_PAPER = {"weibull": ("ln(Time)", "ln(-ln(1 - F))"), "lognormal": ("ln(Time)", "Normal quantile of F"),
          "exponential": ("Time", "-ln(1 - F)")}

_CONF = Field("conf", "Confidence level", "float", 0.95, lo=0.5, hi=0.999, decimals=3)
_BP = Field("bp", "B life (%)", "text", "10", tip="Percent failed, separated by commas")
_TIME = (Input("t", "Time", "num"), Input("c", "Censor (1 = censored)", "opt"))


# Reading the columns

def _flags(col, n):
    """A boolean array of n items: True where the column holds a number other than 0."""
    out = np.zeros(n, bool)
    if col is not None:
        v = np.asarray(col.values, float)[:n]
        out[:len(v)] = np.nan_to_num(v, nan=0.0) != 0
    return out


def _life(inp):
    t = np.asarray(inp["t"].values, float)
    ok = np.isfinite(t)
    return t[ok], _flags(inp.get("c"), t.size)[ok]


def _pairs(*cols):
    """The rows where every column holds a number, as float arrays."""
    n = min(len(c.values) for c in cols)
    arr = [np.asarray(c.values, float)[:n] for c in cols]
    ok = np.all([np.isfinite(a) for a in arr], axis=0)
    return [a[ok] for a in arr], ok


def _percents(text):
    try:
        out = [float(v) for v in str(text).replace(";", ",").split(",") if v.strip()]
    except ValueError:
        raise AnalysisError("B life must be numbers separated by commas.") from None
    if any(not 0 < v < 100 for v in out):
        raise AnalysisError("B life percents must be between 0 and 100.")
    return out


def _kv(items, key="Item", value="Value"):
    return [(key, [k for k, _ in items]), (value, [v for _, v in items])]


def _fit_tables(fit):
    names = _PARAMS[fit["dist"]]
    keys = rel.PARAM_NAMES[fit["dist"]]
    tables = [("Parameter", list(names)), ("Estimate", [fit["params"][k] for k in keys]),
              ("Lower CL", [fit["ci"][k][0] for k in keys]), ("Upper CL", [fit["ci"][k][1] for k in keys])]
    items = [("Number of Observations", fit["n"]), ("Failures", fit["n_fail"]), ("Censored", fit["n_cens"]),
             ("Log-Likelihood", fit["loglik"]), ("AIC", fit["aic"]), ("BIC", fit["bic"])]
    if "r2" in fit:
        items.append(("R-Square", fit["r2"]))
    tables += _kv(items, "Statistic", "Result")
    if fit["bp"]:
        ps = list(fit["bp"])
        tables += [("B Life Percent", [round(p * 100, 9) for p in ps]), ("B Life Time", [fit["bp"][p]["t"] for p in ps]),
                   ("B Life Lower CL", [fit["bp"][p]["lo"] for p in ps]),
                   ("B Life Upper CL", [fit["bp"][p]["hi"] for p in ps])]
    return tables


# Life data

def _run_weibull(inp, p):
    t, c = _life(inp)
    fit = rel.fit_life(t, c, "weibull", p["method"], p["conf"], [v / 100 for v in _percents(p["bp"])])
    return Result(_fit_tables(fit), note=f"Weibull fit of {inp['t'].name}, {dict(_METHOD)[p['method']].lower()}, "
                                         f"{p['conf'] * 100:g}% confidence")


def _run_compare(inp, p):
    t, c = _life(inp)
    r = rel.compare_distributions(t, c, conf=p["conf"])["results"]
    dist = dict(_DIST)
    params = [", ".join(f"{k} = {x['params'][k]:.6g}" for k in rel.PARAM_NAMES[x["dist"]]) for x in r]
    tables = [("Distribution", [dist[x["dist"]] for x in r]), ("Log-Likelihood", [x["loglik"] for x in r]),
              ("AIC", [x["aic"] for x in r]), ("BIC", [x["bic"] for x in r]),
              ("Delta AIC", [x["delta_aic"] for x in r]), ("Anderson-Darling", [x["ad"] for x in r]),
              ("Parameters", params)]
    return Result(tables, note=f"Distributions ranked by AIC for {inp['t'].name}. Best: {dist[r[0]['dist']]}")


# Plots

def _run_probability(inp, p):
    t, c = _life(inp)
    d = rel.probability_plot(t, c, p["dist"], p["method"], p["conf"])
    line, band = d["line"], d["band"]
    tables = [("Failure Time", d["t"]), ("Unreliability", d["F"]), ("Point X", d["x"]), ("Point Y", d["y"]),
              ("Line Time", line["t"]), ("Line X", line["x"]), ("Line Y", line["y"]),
              ("Lower Y", band["y_lo"]), ("Upper Y", band["y_hi"])] + _fit_tables(d["fit"])
    x_title, y_title = _PAPER[p["dist"]]
    dash = {"dash": "dash"}
    graph = {"name": "Probability plot", "x_title": x_title, "y_title": y_title,
             "series": [{"x": "Point X", "y": "Point Y", "kind": "scatter", "name": "Failures"},
                        {"x": "Line X", "y": "Line Y", "kind": "line", "name": "Fit"},
                        {"x": "Line X", "y": "Lower Y", "kind": "line", "name": "Lower bound", "style": dash},
                        {"x": "Line X", "y": "Upper Y", "kind": "line", "name": "Upper bound", "style": dash}]}
    if p["dist"] == "weibull":
        graph.update(x_title="Time", y_title="Unreliability (%)", stat_plot={"kind": "probability", "report": True})
    return Result(tables, note=f"{dict(_DIST)[p['dist']]} probability plot of {inp['t'].name}; coordinates are "
                               f"probability-paper values ({x_title} against {y_title})", graph=graph)


_CURVES = (("reliability", "Reliability R(t)", "Reliability"), ("unreliability", "Unreliability F(t)", "Unreliability"),
           ("hazard", "Hazard h(t)", "Hazard"), ("density", "Density f(t)", "Density"))


def _run_rhplot(inp, p):
    t, c = _life(inp)
    fit = rel.fit_life(t, c, p["dist"], p["method"], 0.95, [])
    top = p["t_max"] if p["t_max"] else 1.5 * float(t.max())
    if top <= 0:
        raise AnalysisError("The last time must be positive.")
    grid = np.linspace(top / p["npts"], top, p["npts"])
    f = rel.life_functions(p["dist"], fit["params"], grid)
    cols = {"reliability": ("Reliability R(t)", f["R"]), "unreliability": ("Unreliability F(t)", f["F"]),
            "density": ("Density f(t)", f["pdf"]), "hazard": ("Hazard h(t)", f["h"])}
    tables = [("Time", grid)] + [cols[k] for k in ("reliability", "unreliability", "density", "hazard")]
    tables += _fit_tables(fit)
    label = cols[p["plot"]][0]
    graph = {"name": label, "x_title": "Time", "y_title": label,
             "series": [{"x": "Time", "y": label, "kind": "line", "name": label}]}
    return Result(tables, note=f"{dict(_DIST)[p['dist']]} reliability functions of {inp['t'].name}", graph=graph)


# Accelerated life

def _run_alt(inp, p):
    (s, t), ok = _pairs(inp["s"], inp["t"])
    c = _flags(inp.get("c"), len(ok))[:len(ok)][ok]
    use = p["use_stress"]
    f = rel.accelerated_life(s, t, c, p["model"], p["dist"], use, p["temp_unit"], p["conf"],
                             [v / 100 for v in _percents(p["bp"])])
    shape = f["shape_name"]
    items = [("Intercept (a)", f["a"], np.nan, np.nan), ("Slope (b)", f["b"], *f["ci"]["b"]),
             (f"Shape ({shape})", f["shape"], *f["ci"]["shape"])]
    items.append(("Activation energy (eV)", f["ea_ev"], np.nan, np.nan) if p["model"] == "arrhenius"
                 else ("Power-law exponent (n)", f["power_n"], np.nan, np.nan))
    if "use" in f:
        u = f["use"]
        items.append((f"Scale at use stress {use:g}", u["scale"], *u["scale_ci"]))
        items += [(f"B{pc * 100:g} life at use stress", v["t"], v["lo"], v["hi"]) for pc, v in u["bp"].items()]
    tables = [("Parameter", [i[0] for i in items]), ("Estimate", [i[1] for i in items]),
              ("Lower CL", [i[2] for i in items]), ("Upper CL", [i[3] for i in items])]
    tables += _kv([("Number of Observations", f["n"]), ("Failures", f["n_fail"]), ("Log-Likelihood", f["loglik"]),
                   ("AIC", f["aic"])], "Statistic", "Result")
    label = "Arrhenius" if p["model"] == "arrhenius" else "Inverse power law"
    return Result(tables, note=f"{label} life-stress model with {dict(_DIST)[p['dist']]} life, ln(scale) = a + b x")


# Fatigue

def _run_basquin(inp, p):
    (s, n), ok = _pairs(inp["s"], inp["n"])
    ro = _flags(inp.get("ro"), len(ok))[:len(ok)][ok]
    f = rel.basquin_fit(s, n, ro, p["method"], p["conf"])
    items = [("c0 (intercept of log10 N)", f["c0"]), ("c1 (slope of log10 N)", f["c1"]), ("m (N = C S^-m)", f["m"]),
             ("m Lower CL", f["m_ci"][0]), ("m Upper CL", f["m_ci"][1]), ("A (S = A N^b)", f["A"]),
             ("b", f["b"]), ("Scatter sigma (log10 N)", f["sigma"]), ("Points used", f["n"]),
             ("Runouts", f["n_runout"])]
    if "r2" in f:
        items.append(("R-Square", f["r2"]))
    cycles = np.geomspace(float(n.min()), float(n.max()), 100)
    tables = _kv(items, "Parameter", "Value")
    tables += [("Failure Cycles", n[~ro]), ("Failure Stress", s[~ro])]
    series = [{"x": "Failure Cycles", "y": "Failure Stress", "kind": "scatter", "name": "Failures"}]
    if ro.any():
        tables += [("Runout Cycles", n[ro]), ("Runout Stress", s[ro])]
        series.append({"x": "Runout Cycles", "y": "Runout Stress", "kind": "scatter", "name": "Runouts"})
    tables += [("Curve Cycles", cycles), ("Curve Stress", rel.basquin_strength(f, cycles, p["prob"]))]
    series.append({"x": "Curve Cycles", "y": "Curve Stress", "kind": "line", "name": "Basquin fit"})
    graph = {"name": "S-N curve", "x_title": "Cycles to failure", "y_title": "Stress", "x_scale": "log10",
             "y_scale": "log10", "series": series}
    return Result(tables, note=f"Basquin S-N fit, {dict(_BASQUIN)[p['method']].lower()}; "
                               f"curve at failure probability {p['prob']:g}", graph=graph,
                  starts=("Parameter", "Failure Cycles", "Runout Cycles", "Curve Cycles"))


_BASQUIN = (("ls", "Least squares"), ("mle", "Maximum likelihood with runouts"))


def _run_staircase(inp, p):
    (s, f), _ = _pairs(inp["s"], inp["f"])
    r = rel.fatigue_limit_staircase(s, f != 0)
    items = [("Fatigue Limit (mean)", r["mean"]), ("Standard Deviation", r["sd"]), ("Level Spacing", r["d"]),
             ("Events Analysed", r["n_events"])]
    note = f"Staircase test, Dixon-Mood method, {r['event']}s analysed"
    if not r["sd_valid"]:
        note += ". The SD formula does not hold here, so SD is approximated as 0.53 times the spacing"
    return Result(_kv(items), note=note)


def _run_logistic(inp, p):
    (s, f), _ = _pairs(inp["s"], inp["f"])
    r = rel.fatigue_limit_logistic(s, f != 0, p["prob"], p["conf"])
    tables = [("Item", ["Stress at the chosen failure probability", "Logistic a", "Logistic b"]),
              ("Value", [r["limit"], r["a"], r["b"]]),
              ("Lower CL", [r["limit_ci"][0], np.nan, np.nan]), ("Upper CL", [r["limit_ci"][1], np.nan, np.nan])]
    return Result(tables, note=f"Logistic fatigue limit at failure probability {p['prob']:g}")


# Degradation, growth, system

def _run_degradation(inp, p):
    n = min(len(inp["u"].values), len(inp["t"].values), len(inp["y"].values))
    ids = np.asarray(inp["u"].values[:n])
    t = np.asarray(inp["t"].values, float)[:n]
    y = np.asarray(inp["y"].values, float)[:n]
    ok = np.isfinite(t) & np.isfinite(y)
    if ids.dtype.kind == "f":
        ok &= np.isfinite(ids)
    else:
        ok &= ids != ""
    r = rel.degradation_fit(ids[ok], t[ok], y[ok], p["threshold"], p["model"], p["dist"], p["conf"],
                            [v / 100 for v in _percents(p["bp"])], p["direction"])
    units = [f"{u:g}" if isinstance(u, (float, np.floating)) else str(u) for u in r["ids"]]
    tables = [("Unit", units), ("Intercept (a)", r["a"]), ("Rate (b)", r["b"]), ("Pseudo Life", r["t_star"]),
              ("Censored", r["censored"].astype(float))] + _fit_tables(r["life"])
    return Result(tables, note=f"{p['model'].capitalize()} degradation paths to {p['threshold']:g}, "
                               f"{dict(_DIST)[p['dist']]} life")


def _run_growth(inp, p):
    t = np.asarray(inp["t"].values, float)
    t = np.sort(t[np.isfinite(t)])
    f = rel.crow_amsaa(t, p["end"], p["conf"])
    tables = [("Parameter", ["Shape (beta)", "Scale (lambda)", "Unbiased beta", "Instantaneous MTBF",
                             "Cumulative MTBF", "Failures", "Test time"]),
              ("Estimate", [f["beta"], f["lam"], f["beta_unbiased"], f["mtbf_inst"], f["mtbf_cum"], f["n"], f["T"]]),
              ("Lower CL", [f["beta_ci"][0]] + [np.nan] * 6), ("Upper CL", [f["beta_ci"][1]] + [np.nan] * 6)]
    grid = np.linspace(f["T"] / 100, f["T"], 100)
    c = rel.crow_amsaa_curve(f, grid)
    tables += [("Time", grid), ("Expected Failures", c["N"]), ("Instantaneous MTBF", c["mtbf_inst"]),
               ("Cumulative MTBF", c["mtbf_cum"]), ("Failure Time", t), ("Failure Count", np.arange(1.0, len(t) + 1))]
    graph = {"name": "Reliability growth", "x_title": "Time", "y_title": "Cumulative failures",
             "series": [{"x": "Failure Time", "y": "Failure Count", "kind": "scatter", "name": "Observed"},
                        {"x": "Time", "y": "Expected Failures", "kind": "line", "name": "Crow-AMSAA"}]}
    trend = "growth" if f["beta"] < 1 else "no growth"
    return Result(tables, note=f"Crow-AMSAA, {f['terminated']}-terminated test, beta < 1 means growth: {trend}",
                  graph=graph)


_STRUCTURES = (("series", "Series"), ("parallel", "Parallel"), ("kofn", "k out of n"))


def _run_system(inp, p):
    cols = inp["rs"]
    n = min(len(c.values) for c in cols)
    r = np.array([np.asarray(c.values, float)[:n] for c in cols])
    if np.any((r < 0) | (r > 1)):
        raise AnalysisError("Component reliabilities must be between 0 and 1.")
    if p["structure"] == "series":
        out = rel.series_reliability(r)
    elif p["structure"] == "parallel":
        out = rel.parallel_reliability(r)
    else:
        out = rel.k_out_of_n(p["k"], r)
    label = dict(_STRUCTURES)[p["structure"]].lower()
    text = f"System reliability of {len(cols)} components, {label}" + (f", k = {p['k']}" if p["structure"] == "kofn" else "")
    return Result(curves=[Curve("System_R", np.asarray(out, float), long_name="System reliability", comment=text)],
                  note=text)


def _op(op_id, title, group, prefix, run, inputs, fields, tip, **kw):
    return Op(op_id, title, ("Reliability", group), prefix, run, inputs, fields, tables=True, tip=tip, **kw)


_FAILED = Input("f", "Failed (1 = failure, 0 = runout)", "num")
_STRESS = Input("s", "Stress", "num")

RELIABILITY_OPS = (
    _op("rel.weibull", "Weibull Analysis", "Life Data", "Weibull", _run_weibull, _TIME,
        (Field("method", "Method", "choice", "mle", _METHOD), _CONF, _BP),
        "Weibull shape and scale with confidence limits and B life"),
    _op("rel.compare", "Distribution Comparison", "Life Data", "DistCompare", _run_compare, _TIME, (_CONF,),
        "Fit Weibull, lognormal and exponential and rank them by AIC"),
    _op("rel.probplot", "Probability Plot", None, "ProbPlot", _run_probability, _TIME,
        (Field("dist", "Distribution", "choice", "weibull", _DIST), Field("method", "Method", "choice", "mle", _METHOD),
         _CONF),
        "Points, fitted line and confidence band on probability paper"),
    _op("rel.rhplot", "Reliability and Hazard Plots", None, "RelHazard", _run_rhplot, _TIME,
        (Field("dist", "Distribution", "choice", "weibull", _DIST), Field("method", "Method", "choice", "mle", _METHOD),
         Field("plot", "Plot", "choice", "reliability", tuple((k, label) for k, label, _ in _CURVES)),
         Field("t_max", "Last time", "optfloat", None, tip="Blank: 1.5 times the longest time"),
         Field("npts", "Points", "int", 100, lo=10, hi=10000)),
        "Reliability, unreliability, density and hazard of the fitted distribution"),
    _op("rel.alt", "Accelerated Life", None, "AccLife", _run_alt,
        (_STRESS, Input("t", "Time", "num"), Input("c", "Censor (1 = censored)", "opt")),
        (Field("model", "Life-stress model", "choice", "arrhenius",
               (("arrhenius", "Arrhenius"), ("inverse_power", "Inverse power law"))),
         Field("dist", "Distribution", "choice", "weibull", (("weibull", "Weibull"), ("lognormal", "Lognormal"))),
         Field("temp_unit", "Temperature unit", "choice", "C", (("C", "Celsius"), ("K", "Kelvin")),
               when=("model", ("arrhenius",))),
         Field("use_stress", "Use stress", "optfloat", None, tip="Blank: no extrapolation"), _CONF, _BP),
        "Life-stress fit and life at a use stress"),
    _op("rel.basquin", "S-N Curve (Basquin)", "Fatigue", "SNCurve", _run_basquin,
        (_STRESS, Input("n", "Cycles", "num"), Input("ro", "Runout (1 = runout)", "opt")),
        (Field("method", "Method", "choice", "ls", _BASQUIN), _CONF,
         Field("prob", "Curve failure probability", "float", 0.5, lo=0.001, hi=0.999)),
        "Basquin fit of stress against cycles to failure"),
    _op("rel.staircase", "Fatigue Limit (Staircase)", "Fatigue", "Staircase", _run_staircase,
        (_STRESS, _FAILED), (), "Fatigue limit from an up-and-down test (Dixon-Mood)"),
    _op("rel.logistic", "Fatigue Limit (Logistic)", "Fatigue", "FatigueLogit", _run_logistic,
        (_STRESS, _FAILED),
        (Field("prob", "Failure probability", "float", 0.5, lo=0.001, hi=0.999), _CONF),
        "Stress at a failure probability by logistic regression"),
    _op("rel.degrade", "Degradation Analysis", None, "Degrade", _run_degradation,
        (Input("u", "Unit", "any"), Input("t", "Time", "num"), Input("y", "Measurement", "num")),
        (Field("threshold", "Failure threshold", "float", 1.0, lo=-1e12),
         Field("model", "Path", "choice", "linear", (("linear", "Linear"), ("exponential", "Exponential"))),
         Field("direction", "Direction", "choice", "auto",
               (("auto", "Auto"), ("increasing", "Increasing"), ("decreasing", "Decreasing")),
               tip="Auto: from the sign of the mean fitted slope"),
         Field("dist", "Distribution", "choice", "weibull", _DIST), _CONF, _BP),
        "Life distribution from the degradation path of each unit"),
    _op("rel.growth", "Reliability Growth", None, "Growth", _run_growth,
        (Input("t", "Cumulative failure times", "num"),),
        (Field("end", "Test end time", "optfloat", None, tip="Blank: the test ended at the last failure"), _CONF),
        "Crow-AMSAA fit of cumulative failures"),
    Op("rel.system", "System Reliability", ("Reliability", None), "SysRel", _run_system,
       (Input("x", "X", "x"), Input("rs", "Components (one column each)", "nums")),
       (Field("structure", "Structure", "choice", "series", _STRUCTURES),
        Field("k", "k (working components needed)", "int", 1, lo=1, hi=1000, when=("structure", ("kofn",)))),
       curves=True, tip="Reliability of components in series, in parallel or k out of n"),
)
RELIABILITY_ORDER = tuple(op.id for op in RELIABILITY_OPS)
