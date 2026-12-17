"""The DOE operations: Create Design, Analyze, Plots and Optimize as Ops, and the Modify Design commands.

A design is a book whose Book.meta["doe"] holds doe.to_meta(design). Its first sheet has the columns Run order,
one column of actual values per factor and an empty Response column. The Ops that read a design set `design=True`,
so analysis_core.run_op() hands them inp["design"] read from the book of their input columns."""

import numpy as np
from PySide6.QtWidgets import QInputDialog

from xyplane.calc import doe
from xyplane.model import Book, Column
from xyplane.ui.analysis_core import AnalysisError, Field, Input, Made, Op, Result, commit
from xyplane.ui.commands import Command

RUN_ORDER = "Run order"
RESPONSE = "Response"
_KINDS = (("rotatable", "Rotatable"), ("face", "Face-centered"), ("inscribed", "Inscribed"))
_SN = (("larger", "Larger is better"), ("smaller", "Smaller is better"), ("nominal", "Nominal is best"))
_GOALS = ("max", "min", "target")


# Reading the text fields

def _items(text):
    return [t.strip() for t in str(text).split(",") if t.strip()]


def _level_sets(text, k=None):
    """'10/20, 1/2/3' becomes [[10, 20], [1, 2, 3]]. Blank gives None."""
    out = []
    for part in _items(text):
        try:
            out.append([float(v) for v in part.split("/") if v.strip()])
        except ValueError:
            raise AnalysisError("Write levels as numbers separated by '/', and factors separated by commas.") from None
    if not out:
        return None
    if k is not None and len(out) != k:
        raise AnalysisError(f"Give the levels of {k} factors, separated by commas. Got {len(out)}.")
    return out


def _ranges(text, k):
    sets = _level_sets(text, k)
    if sets is None:
        return None
    if any(len(s) != 2 for s in sets):
        raise AnalysisError("Give two values per factor, written low/high.")
    return [(min(s), max(s)) for s in sets]


def _names(text):
    return _items(text) or None


# Create Design

def _plan(design):
    clash = [n for n in design.names if n in (RUN_ORDER, RESPONSE)] + [
        n for n in set(design.names) if design.names.count(n) > 1]
    if clash:
        raise AnalysisError(f"Factor names must be unique and not {RUN_ORDER!r} or {RESPONSE!r}: {clash[0]}")
    n = design.n_runs
    cols = [Column(RUN_ORDER, design.run_order.astype(float), role="X")]
    cols += [Column(f.name, design.actual[:, j].copy(), role="Y") for j, f in enumerate(design.factors)]
    cols.append(Column(RESPONSE, np.full(n, np.nan), role="Y"))
    return Made("Design", cols, {"doe": doe.to_meta(design)}, "Design")


def _no_run(inp, p):
    return Result()


def _make_full(p):
    k = p["factors"]
    if p["replicates"] < 1:
        raise AnalysisError("Replicates must be 1 or more.")
    sets = _level_sets(p["levels"], k)
    return _plan(doe.full_factorial(sets or [2] * k, _names(p["names"]), p["replicates"]))


def _make_frac(p):
    gens = _items(p["generators"]) or None
    return _plan(doe.fractional_factorial(p["factors"], gens, p["resolution"] or None, _names(p["names"]),
                                          _ranges(p["ranges"], p["factors"])))


def make_design(op, params, book):
    if op.id == "doe.taguchi":
        return _make_taguchi(params, book)
    return op.make(params)


def _make_taguchi(p, book=None):
    array = p["array"]
    k = p["factors"] or None
    sets = _level_sets(p["levels"])
    names = _names(p["names"])
    if sets is not None and k is not None and len(sets) != k:
        raise AnalysisError(f"Give the levels of {k} factors, separated by commas. Got {len(sets)}.")
    count = k or len(names or sets or ())
    if book is not None and array == "L16" and count in doe.TAGUCHI_L16_MODERATE_COUNTS:
        previous = doe.from_meta(book.meta["doe"])
        if previous.meta.get("array") == array and previous.k == count:
            return _reapply_l16(book, previous, names, sets)
    return _plan(doe.taguchi(array, names, sets, k))


def _reapply_l16(book, previous, names, levels):
    columns = previous.meta.get("columns")
    if not columns:
        raise AnalysisError("The saved L16 design has no column assignment.")
    check_table(book, previous)
    design = doe.taguchi("L16", names, levels, previous.k, columns=columns)
    design.run_order = previous.run_order
    design.meta.update(previous.meta)
    made = _plan(design)
    # Responses follow the displayed rows, which may have been sorted by run order.
    _, by_name = _design_columns(book, previous)
    row_by_run = {run: index for index, run in enumerate(previous.run_order)}
    rows = [row_by_run[run] for run in by_name[RUN_ORDER].values]
    for col in made.columns[:-1]:
        col.values = col.values[rows]
    return made


def _make_ccd(p):
    return _plan(doe.central_composite(p["factors"], p["kind"], p["center_points"], _names(p["names"]),
                                       _ranges(p["ranges"], p["factors"])))


def _make_bbd(p):
    return _plan(doe.box_behnken(p["factors"], p["center_points"], _names(p["names"]),
                                 _ranges(p["ranges"], p["factors"])))


_NAMES = Field("names", "Factor names", "text", "", tip="Separated by commas. Blank: A, B, C, ...")
_RANGES = Field("ranges", "Ranges", "text", "", tip="Low/high of each factor, factors separated by commas, "
                                                    "for example 10/20, 100/200. Blank: -1/1")


def _factors(default, lo=2, hi=26):
    return Field("factors", "Number of factors", "int", default, lo=lo, hi=hi)


def _create(op_id, title, prefix, make, fields, tip):
    return Op(op_id, title, ("DOE", "Create Design"), prefix, _no_run, (), fields, make=make, tip=tip)


_CREATE = (
    _create("doe.full", "Full Factorial", "FullFactorial", _make_full,
            (_factors(3, 1), _NAMES,
             Field("levels", "Levels", "text", "", tip="Levels of each factor written a/b/c, factors separated by "
                                                       "commas. Blank: two levels, -1 and 1"),
             Field("replicates", "Replicates", "int", 1, lo=1, hi=100)),
            "Every combination of the factor levels"),
    _create("doe.frac", "Fractional Factorial", "FracFactorial", _make_frac,
            (_factors(4, 3, 8), _NAMES, _RANGES,
             Field("generators", "Generators", "text", "", tip="For example D=ABC. Blank: standard fraction"),
             Field("resolution", "Minimum resolution", "int", 0, lo=0, hi=8, tip="0: half fraction")),
            "Two-level design with fewer runs"),
    _create("doe.taguchi", "Taguchi Array", "TaguchiArray", _make_taguchi,
            (Field("array", "Orthogonal array", "choice", "L8", tuple((a, a) for a in doe.TAGUCHI_ARRAYS)),
             Field("factors", "Number of factors", "int", 0, lo=0, hi=26, tip="0: use the names, the levels or "
                                                                              "every column of the array"),
             _NAMES, Field("levels", "Levels", "text", "", tip="Levels of each factor written a/b/c, factors "
                                                              "separated by commas. Blank: 1, 2, 3")),
            "Orthogonal array from L4 to L27"),
    _create("doe.ccd", "Central Composite", "CentralComposite", _make_ccd,
            (_factors(3), Field("kind", "Type", "choice", "rotatable", _KINDS),
             Field("center_points", "Center points", "int", 3, lo=0, hi=100), _NAMES, _RANGES),
            "Factorial, star and center points for a second-order model"),
    _create("doe.bbd", "Box–Behnken", "BoxBehnken", _make_bbd,
            (_factors(3, 3, 5), Field("center_points", "Center points", "int", 3, lo=0, hi=100), _NAMES, _RANGES),
            "Three-level design for a second-order model without corner runs"),
)


# Analyze

def check_table(book, design):
    """Raise AnalysisError when the factor columns of the design table differ from the design in Book.meta["doe"].
    Rows may be in another order when the Run order column moved with them."""
    sheet, by_name = _design_columns(book, design)
    cols = [by_name[n] for n in (RUN_ORDER, *design.names)]
    want = np.column_stack([design.run_order.astype(float), design.actual])
    wrong = AnalysisError("The design table no longer matches its design. Recreate the design or undo the edits.")
    if any(not c.is_numeric or len(c.values) != len(want) for c in cols):
        raise wrong
    have = np.column_stack([np.asarray(c.values, float) for c in cols])
    # Sort by run order first, then by the factors, so a reordered table lines up with the design.
    have = have[np.lexsort(have.T[::-1])]
    want = want[np.lexsort(want.T[::-1])]
    if not np.allclose(have, want, rtol=1e-9, atol=1e-12, equal_nan=True):
        raise wrong


def _response(col, design):
    y = np.asarray(col.values, float)
    if len(y) != design.n_runs:
        raise AnalysisError(f"Column {col.name} has {len(y)} rows, but the design has {design.n_runs} runs.")
    bad = np.flatnonzero(~np.isfinite(y))
    if bad.size:
        raise AnalysisError(f"Column {col.name} is empty in row {bad[0] + 1}. Enter the response of every run.")
    return y


def _kv(items):
    return [("Statistic", [k for k, _ in items]), ("Result", [v for _, v in items])]


def _anova(rows):
    return [("Source", [r["source"] for r in rows]), ("DF", [r["df"] for r in rows]),
            ("Sum of Squares", [r["ss"] for r in rows]), ("Mean Square", [r["ms"] for r in rows]),
            ("F Value", [r["f"] for r in rows]), ("Prob>F", [r["p"] for r in rows])]


def _run_factorial(inp, p):
    design = inp["design"]
    y = _response(inp["y"], design)
    r = doe.factorial_analysis(design, y, p["max_order"] or None)
    nt = len(r["terms"])
    tables = [("Term", r["terms"]), ("Effect", r["effects"]), ("Coefficient", r["coef"]),
              ("Term Sum of Squares", r["ss"][:nt])]
    items = [("Intercept", r["intercept"]), ("R-Square", r["r2"])]
    if r["curvature"] is not None:
        items.append(("Curvature", r["curvature"]))
    tables += _kv(items) + _anova(r["anova"])
    note = f"Factorial analysis of {inp['y'].name}, {design.n_runs} runs, error from {r['error_source']}"
    if r["dropped"]:
        note += f". Aliased terms left out: {', '.join(r['dropped'])}"
    return Result(tables, note=note)


def _run_taguchi(inp, p):
    design = inp["design"]
    cols = inp["ys"]
    y = np.column_stack([_response(c, design) for c in cols])
    if p["kind"] == "nominal" and y.shape[1] < 2:
        raise AnalysisError("Nominal is best needs at least 2 response columns (repeats).")
    if p["kind"] == "larger" and np.any(y <= 0):
        raise AnalysisError("Larger is better needs positive responses.")
    r = doe.taguchi_analysis(design, y if y.shape[1] > 1 else y[:, 0], p["kind"])
    factor, level, sn, mean = [], [], [], []
    for j, name in enumerate(r["factors"]):
        for i, lv in enumerate(r["levels"][j]):
            factor.append(name)
            level.append(lv)
            sn.append(r["level_sn"][j][i])
            mean.append(r["level_mean"][j][i])
    tables = [("Factor", factor), ("Level", level), ("Mean S/N", sn), ("Mean Response", mean),
              ("Summary Factor", r["factors"]), ("Delta", r["delta"]), ("Rank", r["rank"]),
              ("Best Level", r["best_levels"]), ("Run", list(range(1, design.n_runs + 1))),
              ("S/N Ratio", r["sn"]), ("Run Mean", r["mean"])]
    return Result(tables, note=f"Taguchi analysis, {dict(_SN)[p['kind']].lower()}, {y.shape[1]} response column(s)")


def _run_rsm(inp, p):
    design = inp["design"]
    r = doe.rsm_fit(design, _response(inp["y"], design))
    tables = [("Term", r["terms"]), ("Coefficient", r["coef"])]
    items = [("R-Square", r["r2"]), ("Adj. R-Square", r["adj_r2"]), ("Root MSE", r["rmse"])]
    if r["stationary_value"] is not None:
        items.append(("Stationary Value", r["stationary_value"]))
    tables += _kv(items)
    if r["stationary_coded"] is not None:
        tables += [("Factor", r["names"]), ("Stationary Coded", r["stationary_coded"]),
                   ("Stationary Actual", r["stationary_actual"])]
    tables += _anova(r["anova"])
    return Result(tables, note=f"Second-order model of {inp['y'].name}, stationary point: {r['stationary_type']}")


# Plots

def _line_graph(title, x_title, y_title, series):
    return {"name": title, "x_title": x_title, "y_title": y_title, "series": series}


def _run_main(inp, p):
    design = inp["design"]
    d = doe.main_effects_data(design, _response(inp["y"], design))
    tables, series = [], []
    for name in design.names:
        e = d[name]
        tables += [(f"{name} Level", e["levels"]), (f"{name} Coded", e["coded"]), (f"{name} Mean", e["means"])]
        series.append({"x": f"{name} Coded", "y": f"{name} Mean", "kind": "line+symbol", "name": name})
    return Result(tables, note=f"Main effects of {inp['y'].name}, grand mean {d['grand_mean']:g}",
                  graph=_line_graph("Main effects", "Coded level", "Mean response", series),
                  starts=tuple(f"{name} Level" for name in design.names))


def _run_interaction(inp, p):
    design = inp["design"]
    if design.k < 2:
        raise AnalysisError("Interaction plots need at least 2 factors.")
    data = doe.interaction_data(design, _response(inp["y"], design))
    tables, series = [], []
    for d in data:
        a, b = d["factors"]
        fa = design.factors[design.names.index(a)]
        xname = f"{a}*{b}: {a} Coded"
        tables.append((xname, fa.to_coded(d["x_levels"])))
        for lv, means in zip(d["line_levels"], d["means"]):
            ycol = f"{a}*{b}: {b}={lv:g}"
            tables.append((ycol, means))
            series.append({"x": xname, "y": ycol, "kind": "line+symbol", "name": ycol})
    return Result(tables, note=f"Interaction means of {inp['y'].name}",
                  graph=_line_graph("Interaction", "Coded level", "Mean response", series),
                  starts=tuple(s["x"] for s in series))


def _run_pareto(inp, p):
    design = inp["design"]
    r = doe.factorial_analysis(design, _response(inp["y"], design), p["max_order"] or None)
    if not len(r["terms"]):
        raise AnalysisError("The design has no effects to rank.")
    d = doe.pareto_data(r["effects"], r["terms"], p["alpha"])
    tables = [("Term", d["labels"]), ("Effect", d["effects"]), ("Absolute Effect", d["abs_effects"])]
    tables += [("Item", ["Pseudo Standard Error", "Margin of Error", "Simultaneous Margin of Error"]),
               ("Value", [d["pse"], d["me"], d["sme"]])]
    graph = {"name": "Effects Pareto", "stat_plot": {"kind": "effects-pareto", "report": True,
                                                     "columns": ["Term", "Absolute Effect", "Value"]}}
    return Result(tables, note=f"Effects of {inp['y'].name} ranked by size, Lenth reference lines at "
                               f"{(1 - p['alpha']) * 100:g}%", graph=graph)


def _run_surface(inp, p):
    design = inp["design"]
    k = design.k
    i, j = p["fx"] - 1, p["fy"] - 1
    if not (0 <= i < k and 0 <= j < k) or i == j:
        raise AnalysisError(f"Choose two different factor numbers from 1 to {k}.")
    model = doe.rsm_fit(design, _response(inp["y"], design))
    g = doe.response_surface_grid(model, i, j, p["n"])
    xn, yn = g["names"]
    tables = [(f"{yn} \\ {xn}", g["y"])]
    tables += [(f"{xn}={x:.6g}", g["Z"][:, c]) for c, x in enumerate(g["x"])]
    tables += [(f"Grid {xn}", g["X"].ravel()), (f"Grid {yn}", g["Y"].ravel()), ("Predicted", g["Z"].ravel())]
    others = ", ".join(n for m, n in enumerate(design.names) if m not in (i, j)) or "none"
    kind = p["view"]
    graph = {"name": "Response Surface" if kind == "surface" else "Response Contour",
             "x_title": xn, "y_title": yn,
             "stat_plot": {"kind": kind, "columns": [f"Grid {xn}", f"Grid {yn}", "Predicted"]}}
    return Result(tables, note=f"Predicted {inp['y'].name} over {xn} and {yn}, other factors ({others}) at their center",
                  graph=graph)


# Optimize

def _run_optimum(inp, p):
    design = inp["design"]
    model = doe.rsm_fit(design, _response(inp["y"], design))
    lim = p["limit"]
    r = doe.rsm_optimize(model, p["goal"], [(-lim, lim)] * design.k)
    tables = [("Factor", r["names"]), ("Coded", r["coded"]), ("Actual", r["actual"]),
              ("Item", [f"Predicted {inp['y'].name}"]), ("Value", [r["value"]])]
    return Result(tables, note=f"{'Maximum' if p['goal'] == 'max' else 'Minimum'} of {inp['y'].name} "
                               f"within coded -{lim:g} to {lim:g}")


def _per_response(text, m, what, default=None, kind=float):
    """One value per response from a comma list. One value applies to all. Blank gives `default(i)`."""
    tokens = [t.strip() for t in str(text).split(",")]
    if tokens == [""]:
        tokens = []
    if len(tokens) == 1:
        tokens = tokens * m
    if tokens and len(tokens) != m:
        raise AnalysisError(f"{what}: give one value per response ({m}), or one value for all.")
    out = []
    for i in range(m):
        t = tokens[i] if tokens else ""
        if t == "":
            out.append(default(i) if default else None)
            continue
        try:
            out.append(kind(t))
        except ValueError:
            raise AnalysisError(f"{what}: {t!r} is not valid.") from None
    return out


def _run_desirability(inp, p):
    design = inp["design"]
    cols = inp["ys"]
    m = len(cols)
    ys = [_response(c, design) for c in cols]
    goals = _per_response(p["goals"], m, "Goals", lambda i: "max", str)
    bad = [g for g in goals if g not in _GOALS]
    if bad:
        raise AnalysisError(f"Goals must be max, min or target: {bad[0]}")
    lows = _per_response(p["lows"], m, "Lower limits", lambda i: float(ys[i].min()))
    highs = _per_response(p["highs"], m, "Upper limits", lambda i: float(ys[i].max()))
    targets = _per_response(p["targets"], m, "Targets")
    weights = _per_response(p["importance"], m, "Importance", lambda i: 1.0)
    specs = [{"goal": g, "low": lo, "high": hi, "target": t, "importance": w}
             for g, lo, hi, t, w in zip(goals, lows, highs, targets, weights)]
    models = [doe.rsm_fit(design, y) for y in ys]
    r = doe.optimize_desirability(models, specs)
    tables = [("Factor", r["names"]), ("Coded", r["coded"]), ("Actual", r["actual"]),
              ("Response", [c.name for c in cols]), ("Predicted", r["y"]), ("Desirability", r["d"]),
              ("Item", ["Overall Desirability"]), ("Value", [r["D"]])]
    return Result(tables, note=f"Overall desirability of {', '.join(c.name for c in cols)}")


_Y = (Input("y", "Response", "num"),)
_YS = (Input("ys", "Responses (one column each)", "nums"),)
_LIMIT = Field("limit", "Search limit (coded)", "float", 1.0, lo=0.1, hi=5.0, tip="The search box is -limit to +limit")
_ORDER_FIELD = Field("max_order", "Highest interaction order", "int", 0, lo=0, hi=26, tip="0: every order")


def _op(op_id, title, group, prefix, run, inputs, fields, tip):
    return Op(op_id, title, ("DOE", group), prefix, run, inputs, fields, tables=True, design=True, tip=tip)


DOE_OPS = _CREATE + (
    _op("doe.factorial", "Factorial", "Analyze", "Factorial", _run_factorial, _Y, (_ORDER_FIELD,),
        "Effects, coefficients and ANOVA of a two-level design"),
    _op("doe.taguchi_an", "Taguchi", "Analyze", "TaguchiAnalysis", _run_taguchi, _YS,
        (Field("kind", "Signal-to-noise ratio", "choice", "larger", _SN),),
        "Signal-to-noise ratio and mean response of each factor level"),
    _op("doe.rsm", "Response Surface", "Analyze", "RSM", _run_rsm, _Y, (),
        "Second-order model with ANOVA and stationary point"),
    _op("doe.main", "Main Effects", "Plots", "MainEffects", _run_main, _Y, (),
        "Mean response at each factor level"),
    _op("doe.inter", "Interaction", "Plots", "Interaction", _run_interaction, _Y, (),
        "Mean response for each pair of factor levels"),
    _op("doe.pareto", "Effects Pareto", "Plots", "Pareto", _run_pareto, _Y,
        (Field("alpha", "Significance level", "float", 0.05, lo=0.0001, hi=0.5), _ORDER_FIELD),
        "Effects ranked by size with Lenth reference lines"),
    _op("doe.surface", "Response Surface Grid", "Plots", "SurfaceGrid", _run_surface, _Y,
        (Field("fx", "X factor (number)", "int", 1, lo=1, hi=26), Field("fy", "Y factor (number)", "int", 2, lo=1, hi=26),
         Field("n", "Grid points per side", "int", 21, lo=3, hi=201),
         Field("view", "Plot", "choice", "surface", (("surface", "Surface"), ("contour", "Contour")))),
        "Predicted response on a grid of two factors"),
    _op("doe.optimum", "Optimum Settings", "Optimize", "Optimum", _run_optimum, _Y,
        (Field("goal", "Goal", "choice", "max", (("max", "Maximize"), ("min", "Minimize"))), _LIMIT),
        "Factor settings that maximize or minimize the fitted surface"),
    _op("doe.desirability", "Desirability", "Optimize", "Desirability", _run_desirability, _YS,
        (Field("goals", "Goals", "text", "max", tip="max, min or target for each response, separated by commas"),
         Field("lows", "Lower limits", "text", "", tip="Blank: lowest response value"),
         Field("highs", "Upper limits", "text", "", tip="Blank: highest response value"),
         Field("targets", "Targets", "text", "", tip="Needed for the goal target"),
         Field("importance", "Importance", "text", "", tip="Blank: 1 for each response")),
        "Settings with the best overall desirability of several responses"),
)
DOE_ORDER = tuple(op.id for op in DOE_OPS)


# Modify Design

def design_book(window):
    """The book of the current tab when it is a DOE design, else None."""
    editor = window.current_editor()
    book = getattr(editor, "book", None) if getattr(editor, "editor_kind", None) == "book" else None
    return book if isinstance(book, Book) and book.meta.get("doe") else None


def _design_columns(book, design):
    sheet = book.sheets[0]
    by_name = {c.name: c for c in sheet.columns}
    missing = [n for n in (RUN_ORDER, *design.names) if n not in by_name]
    if missing:
        raise AnalysisError(f"The design table has lost the column {missing[0]}.")
    return sheet, by_name


def add_center_points(window, book, n=1):
    """Append n center-point runs to the design of `book`. Other columns (the responses) get blanks.
    One undo step. Returns the new run count."""
    design = doe.from_meta(book.meta["doe"])
    new = doe.add_center_points(design, n)
    sheet, by_name = _design_columns(book, design)
    old_n = design.n_runs

    def change():
        for c in sheet.columns:
            base = c.values[:old_n]
            if c.name == RUN_ORDER:
                tail = new.run_order[old_n:].astype(float)
            elif c.name in design.names:
                tail = new.actual[old_n:, design.names.index(c.name)]
            else:
                tail = np.full(n, np.nan) if c.is_numeric else np.full(n, "", dtype=str)
            if len(base) < old_n:
                base = np.concatenate([base, np.full(old_n - len(base), np.nan) if c.is_numeric
                                       else np.full(old_n - len(base), "", dtype=str)])
            c.values = np.concatenate([base, tail])
        book.meta["doe"] = doe.to_meta(new)

    commit(window, "Add center points", book, None, change, follow=False)
    return new.n_runs


def randomize_run_order(window, book, seed=None):
    """Give the runs of the design of `book` a random run order. One undo step. Returns the run order."""
    design = doe.from_meta(book.meta["doe"])
    new = doe.randomize_run_order(design, seed)
    sheet, by_name = _design_columns(book, design)

    def change():
        by_name[RUN_ORDER].values = new.run_order.astype(float)
        book.meta["doe"] = doe.to_meta(new)

    commit(window, "Randomize run order", book, None, change, follow=False)
    return new.run_order


def _ask_center_points(window):
    book = design_book(window)
    if book is None:
        return
    n, ok = QInputDialog.getInt(window, "Add center points", "Number of center points", 1, 1, 100)
    if ok:
        try:
            add_center_points(window, book, n)
        except ValueError as e:
            window.status_message(str(e))


def _randomize(window):
    book = design_book(window)
    if book is None:
        return
    try:
        randomize_run_order(window, book)
    except ValueError as e:
        window.status_message(str(e))


def install_modify(window, menu):
    """Register the Modify Design commands and put them into `menu`."""
    reg = window.commands.register
    for command_id, text, tip, run in (
            ("doe.add_center", "Add Center Points…", "Add runs at the center of every factor",
             lambda: _ask_center_points(window)),
            ("doe.randomize", "Randomize Run Order", "Give the runs a random run order", lambda: _randomize(window))):
        reg(Command(command_id, text, "", "", tip, run, lambda: design_book(window) is not None))
        menu.addAction(window.commands.action(command_id))
