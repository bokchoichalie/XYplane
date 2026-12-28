"""The features of the program that code and AI chats reach through headless.Session."""

import copy
import json

import numpy as np
import pytest

from xyplane.headless import HeadlessError, Session

PNG = b"\x89PNG\r\n\x1a\n"
N = 30
X = np.linspace(1, 10, N)
RNG = np.random.default_rng(3)
WAVE = 5 * np.exp(-(X - 5) ** 2) + 0.1 + RNG.normal(0, 0.01, N)


@pytest.fixture
def session():
    with Session() as s:
        yield s


def values(array):
    return [float(v) for v in array]


def add_run(session):
    return session.add_book("Run", {
        "t": values(X), "a": values(2 * X + 3), "ea": [0.5] * N, "b": values(WAVE), "eb": [0.1] * N,
        "c": values(RNG.normal(5, 1, N)), "z": values(X ** 2),
        "group": [["Low", "Mid", "High"][i % 3] for i in range(N)],
    }, units={"t": "s"}, roles={"ea": "YErr", "eb": "YErr", "z": "Z", "group": "Label"})


def add_grid(session):
    x, y = (a.ravel() for a in np.meshgrid(np.linspace(-2, 2, 7), np.linspace(-2, 2, 7)))
    return session.add_book("Grid", {"X": values(x), "Y": values(y), "Z": values(np.exp(-x ** 2 - y ** 2)),
                                     "dX": values(-y), "dY": values(x), "dZ": [0.2] * len(x)}, roles={"Z": "Z"})


def graph_node(session, graph):
    return session._find((type(session._item(graph)),), graph, "graph")


# Graph kinds

KIND_COLUMNS = {
    "pareto": {"label": "group"}, "effects-pareto": {"y": "a", "label": "group"}, "smith": {"y": ["a", "b"]},
    "ternary": {"y": ["a", "b", "c"]}, "ternary-contour": {"y": ["a", "b", "c"], "z": "z"},
    "interaction": {"x": ["t", "a"], "y": "c"}, "kde-2d": {"x": "a", "y": "c"},
}
GRID_KINDS = {"contour": {}, "surface": {}, "heatmap": {}, "polar-contour": {}, "scatter-3d": {}, "bars-3d": {},
              "trajectory-3d": {}, "waterfall-3d": {}, "vector": {"y": ["Y", "dX", "dY"], "z": None},
              "vector-3d": {"x": ["X", "dX"], "y": ["Y", "dY"], "z": ["Z", "dZ"]}}


def test_every_kind_draws_and_describes_itself(session):
    run, grid = add_run(session), add_grid(session)
    kinds = session.plot_kinds()
    assert {"line", "bar", "heatmap", "contour", "surface", "histogram", "double-y", "ternary"} <= {
        k["kind"] for k in kinds}
    for info in kinds:
        kind = info["kind"]
        assert info["label"] and info["needs"]
        if kind in GRID_KINDS:
            graph = session.plot(grid, kind=kind, **{"x": "X", "y": "Y", "z": "Z", **GRID_KINDS[kind]})
        else:
            graph = session.plot(run, kind=kind, **KIND_COLUMNS.get(kind, {"x": "t", "y": ["a", "b", "c"]}))
        json.dumps(session.get_format(graph), allow_nan=False)
        # The options that a kind lists must be the ones that it takes back.
        defaults = {key: option["default"] for key, option in info.get("options", {}).items()}
        if defaults:
            session.set_format(graph, {"options": defaults})
        assert session.render_png(graph, dpi=20).startswith(PNG), kind


def test_missing_columns_come_from_the_sheet_roles(session):
    grid = add_grid(session)
    graph = session.plot(grid, y="Y", kind="contour")
    spec = graph_node(session, graph).settings["stat_plot"]
    sheet = session._find(object, grid, "book").sheets[0]
    assert spec["columns"] == [sheet.columns[i].id for i in range(3)]
    matrix = session.plot(grid, z=["dX", "dY"], kind="heatmap")
    assert len(graph_node(session, matrix).settings["stat_plot"]["columns"]) == 2
    with pytest.raises(HeadlessError, match="Needs a Label column"):
        session.plot(grid, kind="pareto")


def test_series_keep_the_order_and_the_error_columns_that_were_named(session):
    run = add_run(session)
    graph = session.plot(run, "t", ["b", "a"], kind="scatter", yerr=["eb", "ea"])
    series = graph_node(session, graph).settings["series"]
    assert [(s["x"], s["y"], s["y_err"]) for s in series] == [("t", "b", "eb"), ("t", "a", "ea")]
    graph = session.plot(run, ["a", "b"], ["c", "t"], yerr=[None, "ea"])
    series = graph_node(session, graph).settings["series"]
    assert [(s["x"], s["y"], s.get("y_err")) for s in series] == [("a", "c", None), ("b", "t", "ea")]
    with pytest.raises(HeadlessError, match="one x for each y"):
        session.plot(run, ["a", "b"], ["c", "t", "z"])
    with pytest.raises(HeadlessError, match="takes no yerr"):
        session.plot(run, "t", ["a", "b"], kind="fill_between", yerr="ea")
    with pytest.raises(HeadlessError, match="takes no z"):
        session.plot(run, "t", "a", kind="line", z="z")


def test_points_take_color_and_size_from_a_column(session):
    run = add_run(session)
    graph = session.plot(run, "t", "a", kind="scatter", z="z", options={"size_by": "c", "marker": "circle"})
    columns = {c.name: c.id for c in session._find(object, run, "book").sheets[0].columns}
    style = graph_node(session, graph).settings["series"][0]["style"]
    assert style == {"size_by": columns["c"], "color_by": columns["z"], "marker": "circle"}


@pytest.mark.parametrize("kind, options, message", [
    ("histogram", {"bin": 5}, "no option 'bin'. Options: bins, y"),
    ("histogram", {"bins": 2.5}, "bins must be a whole number"),
    ("histogram", {"y": "sum"}, "y must be one of"),
    ("violin", {"inner": "x"}, "inner must be one of"),
    ("panels", {"cols": 99}, "cols must be a whole number from 1 to 12"),
    ("scatter", {"markr": 1}, "Unknown key 'markr'"),
    ("scatter", {"marker": "heart"}, "marker must be one of: square"),
])
def test_wrong_options_are_refused(session, kind, options, message):
    run = add_run(session)
    with pytest.raises(HeadlessError) as e:
        session.plot(run, "t", ["a", "b"], kind=kind, options=options)
    assert message in str(e.value)
    assert session.summary()["graphs"] == []


def test_options_reach_the_graph(session):
    run = add_run(session)
    session.plot(run, y="c", kind="histogram", options={"bins": 7}, name="H")
    session.plot(run, "t", ["a", "b"], kind="panels", options={"cols": 1}, name="P")
    assert session.get_format("H")["options"] == {"bins": 7, "y": "count"}
    assert session.get_format("P")["options"]["cols"] == 1
    session.set_format("P", {"options": {"cols": None}})
    assert "cols" not in graph_node(session, "P").settings["layout"]


# Format

def test_set_format_changes_every_part(session):
    run = add_run(session)
    session.plot(run, "t", ["a", "b"], kind="double-y", name="G")
    session.set_format("G", {
        "frame": {"width_mm": 120, "color": "#333333"}, "text": {"tick_pt": 14}, "legend": {"place": "outside_right"},
        "axes": {"x": {"range": [0, 12], "step": 3, "grid_major": True}, "y2": {"title": "Signal", "scale": "log10"}},
        "series": {"0": {"color": "#C0392B", "marker": "circle", "name": "Line A"}, "b": {"dash": "dash", "layer": 1}},
        "all_series": {"colors": ["#112233", "#445566"]}})
    look = session.get_format("G")
    assert look["frame"]["width_mm"] == 120 and look["text"]["tick_pt"] == 14
    assert look["axes"]["x"] == {"range": [0.0, 12.0], "step": 3, "grid_major": True}
    assert look["axes"]["y2"]["title"] == "Signal"
    assert (look["series"][0]["color"], look["series"][0]["name"]) == ("#C0392B", "Line A")
    assert look["series"][1]["color"] == "#445566" and look["series"][1]["dash"] == "dash"
    assert session.render_png("G", dpi=30).startswith(PNG)
    session.set_format("G", {"axes": {"x": {"range": None}}, "series": {"Line A": None}})
    look = session.get_format("G")
    assert "range" not in look["axes"]["x"] and [s["y"] for s in look["series"]] == ["b"]


@pytest.mark.parametrize("changes, message", [
    ({"colour": 1}, "Unknown key 'colour'"),
    ({"axes": {"z": {}}}, "Unknown axis 'z'"),
    ({"axes": {"x": {"range": [5, 1]}}}, "Invalid range"),
    ({"axes": {"x": {"scale": "log2"}}}, "scale must be one of"),
    ({"frame": {"width_mm": 0}}, "width_mm must be a number from 1"),
    ({"text": {"color": "reddish"}}, "color must be a color"),
    ({"legend": {"show": "yes"}}, "show must be true or false"),
    ({"series": {"5": {}}}, "No series at position 5"),
    ({"series": {"q": {}}}, "No series is named 'q'. Series: 0: a"),
    ({"series": {"0": {"layer": 1}}}, "more than one layer"),
    ({"series": {"0": {"kind": "fill_between"}}}, "needs one more column"),
    ({"series": {"0": {"size_by": "nope"}}}, "No column 'nope'"),
    ({"options": {"bins": 3}}, "has no options"),
    ({"view_3d": {"turn": 5}}, "3D graph"),
    ({"annotations": {"Text 9": {}}}, "No annotation is named"),
])
def test_a_wrong_format_changes_nothing(session, changes, message):
    graph = session.plot(add_run(session), "t", "a")
    before = copy.deepcopy(graph_node(session, graph).settings)
    with pytest.raises(HeadlessError) as e:
        session.set_format(graph, {"page": {"width_mm": 200}, **changes})
    assert message in str(e.value)
    assert graph_node(session, graph).settings == before


def test_annotations_and_copied_format(session):
    run = add_run(session)
    one, two = session.plot(run, "t", "a"), session.plot(run, "t", "b")
    session.set_axis(one, "x", minimum=0, maximum=10)
    session.set_axis(one, "y", minimum=0, maximum=20)
    name = session.annotate(one, "text", x=5, y=10, text="Middle", font_pt=12)
    placed = session.get_format(one)["annotations"][0]
    frame = session.get_format(one)["frame"]
    assert placed["x_mm"] == pytest.approx(frame["left_mm"] + frame["width_mm"] / 2, abs=0.01)
    assert placed["y_mm"] == pytest.approx(frame["top_mm"] + frame["height_mm"] / 2, abs=0.01)
    session.annotate(one, "arrow", x1=1, y1=2, x2=5, y2=10, dash="dashdotdot")
    session.set_format(one, {"annotations": {name: {"text": "Center"}, "Arrow 1": None}})
    assert [a["text"] for a in session.get_format(one)["annotations"]] == ["Center"]
    with pytest.raises(HeadlessError, match="Unknown annotation 'star'"):
        session.annotate(one, "star")
    session.set_format(one, {"text": {"tick_pt": 11}})
    session.copy_format(one, two)
    assert session.get_format(two)["text"]["tick_pt"] == 11 and "range" not in session.get_format(two)["axes"]["x"]
    session.copy_format(one, [two], scope="all")
    assert session.get_format(two)["axes"]["x"]["range"] == [0.0, 10.0]


def test_add_series(session):
    run = add_run(session)
    graph = session.plot(run, "t", "a", kind="scatter")
    session.add_series(graph, run, "b", kind="line", yerr="eb")
    assert [(s["y"], s["kind"]) for s in session.get_format(graph)["series"]] == [("a", "scatter"), ("b", "line")]
    panels = session.plot(run, "t", ["a", "b"], kind="panels")
    session.add_series(panels, run, "c", layer=2)
    assert "y3" in session.get_format(panels)["axes"]
    with pytest.raises(HeadlessError, match="layer must be from 0 to 3"):
        session.add_series(panels, run, "c", layer=5)
    with pytest.raises(HeadlessError, match="takes no more series"):
        session.add_series(session.plot(run, y="a", kind="histogram"), run, "b")


def test_numpy_values_are_taken_as_plain_numbers(session, tmp_path):
    run = add_run(session)
    graph = session.plot(run, "t", "a", kind="scatter", options={"markersize": np.int64(9)})
    session.plot(run, y="c", kind="histogram", options={"bins": np.int64(7)})
    session.set_axis(graph, "x", minimum=np.int64(0), maximum=X.max())
    session.set_format(graph, {"axes": {"y": {"range": np.array([0, 30]), "step": np.int64(10)}},
                               "series": {np.int64(0): {"masked": np.flatnonzero(X > 9)}},
                               "legend": {"show": np.bool_(False)}})
    session.annotate(graph, "text", x=np.int64(2), y=X.mean(), text="Mean", font_pt=np.int64(12))
    session.edit_rows(run, delete=np.array([N - 1]))
    look = session.get_format(graph)
    assert look["axes"]["y"]["range"] == [0.0, 30.0] and look["series"][0]["markersize"] == 9
    session.save(tmp_path / "n.xyp")
    json.dumps(look)


# Analyses

def test_linear_fit_of_a_sheet_and_of_a_graph(session):
    run = add_run(session)
    result = session.run_analysis("fit.linear", run, inputs={"x": "t", "y": "a"})
    numbers = [v for column in result["table"].values() for v in column if isinstance(v, float)]
    assert any(v == pytest.approx(2.0) for v in numbers) and any(v == pytest.approx(3.0) for v in numbers)
    assert result["analysis"] == "Linear Fit 1" and result["columns"]
    json.dumps(result, allow_nan=False)
    graph = session.plot(run, "t", ["a", "b"], kind="scatter")
    on_graph = session.run_analysis("fit.linear", graph, series="b")
    shown = session.get_format(on_graph["graph"])["series"]
    slope = np.polyfit(X, WAVE, 1)
    fitted = session.read_data(run, columns=on_graph["columns"][-1])["columns"][0]["values"]
    assert len(shown) == 3 and len(session.get_format(graph)["series"]) == 2
    assert np.nanmin(np.abs(np.array(fitted, float) - np.polyval(slope, X[0]))) < 1e-9
    assert [a["name"] for a in session.summary()["graphs"][0]["analyses"]] == ["Linear Fit 1"]


def test_an_analysis_follows_the_data_and_runs_again(session):
    run = add_run(session)
    result = session.run_analysis("stats.describe", run)
    before = session.read_data(run, sheet=result["sheet"])
    session.set_column(run, "a", values=[7.0] * N)
    after = session.read_data(run, sheet=result["sheet"])
    assert before != after
    fit = session.run_analysis("fit.poly", run, inputs={"x": "t", "y": "b"}, params={"order": 2})
    again = session.run_analysis("fit.poly", run, params={"order": 4}, update=fit["analysis"])
    assert again["sheet"] == fit["sheet"] and again["table"] != fit["table"]
    session.delete_analysis(run, fit["analysis"])
    with pytest.raises(HeadlessError, match="No analysis"):
        session.delete_analysis(run, fit["analysis"])
    with pytest.raises(HeadlessError, match="No Polynomial"):
        session.run_analysis("fit.poly", run, update="Nope 1")


def test_analysis_errors_are_one_line(session):
    run = add_run(session)
    for call, message in (
            (lambda: session.run_analysis("fit.cubic", run), "Unknown analysis 'fit.cubic'"),
            (lambda: session.run_analysis("fit.linear"), "Give the book or the graph"),
            (lambda: session.run_analysis("fit.linear", run, inputs={"q": "a"}), "has no input 'q'. Inputs: x, y"),
            (lambda: session.run_analysis("fit.linear", run, inputs={"x": "t", "y": "group"}), "not numeric"),
            (lambda: session.run_analysis("fit.poly", run, params={"degree": 3}), "Unknown parameter: degree")):
        with pytest.raises(HeadlessError) as e:
            call()
        assert message in str(e.value) and "\n" not in str(e.value)
    assert len(session.summary()["books"][0]["sheets"]) == 1


def test_list_analyses_gives_details_for_a_query():
    every = Session.list_analyses()
    assert len(every) > 80 and "params" not in every[0]
    detail, = Session.list_analyses("fit.poly")
    assert detail["inputs"][0]["key"] == "x" and any(p["key"] == "order" for p in detail["params"])
    assert {a["id"] for a in Session.list_analyses("anova")} >= {"stats.anova1", "stats.anova2"}


# The inputs that an analysis needs when the first columns of the sheet do not fit it: columns, inputs, params.
STRAIN = np.concatenate([np.linspace(0, 0.002, 11), np.linspace(0.003, 0.2, 40)])
STRESS = np.where(STRAIN <= 0.002, 200000 * STRAIN, 400 + 300 * np.sqrt(np.maximum(STRAIN - 0.002, 0)))
TENSILE = ({"e": values(STRAIN), "s": values(STRESS)}, {"units": {"e": "mm/mm", "s": "MPa"}})
FACTORS = {"y": values(RNG.normal(5, 1, 24)), "u": [float(i % 2) for i in range(24)],
           "v": [float(i // 2 % 3) for i in range(24)],
           "w": values(RNG.normal(3, 1, 24)), "q": values(RNG.normal(1, 1, 24))}
MANY = ("w", "q", "y")
SPECIAL = {
    "materials.modulus": (*TENSILE, {}, {"x1": 0.0, "x2": 0.002}),
    "materials.yield": (*TENSILE, {}, {"x1": 0.0, "x2": 0.002}),
    "materials.tensile": (*TENSILE, {}, {}),
    "materials.toughness": (*TENSILE, {}, {}),
    "stats.qtest": ({"y": [1.0, 1.1, 1.2, 1.15, 3.0]}, {"roles": {"y": "Y"}}, {}, {}),
    "stats.anova1": (FACTORS, {}, {"cols": MANY}, {}),
    "stats.anova2": (FACTORS, {}, {"y": "y", "fa": "u", "fb": "v"}, {}),
    "stats.pca": (FACTORS, {}, {"cols": MANY}, {}),
    "stats.hcluster": (FACTORS, {}, {"cols": MANY}, {}),
    "stats.kmeans": (FACTORS, {}, {"cols": MANY}, {}),
    "stats.lda": (FACTORS, {}, {"g": "u", "cols": MANY}, {}),
    "stats.pls": (FACTORS, {}, {"y": "y", "xs": ("w", "q")}, {}),
    "rel.weibull": ({"t": [120.0, 190, 260, 300, 410, 500, 500], "c": [0.0, 0, 0, 0, 0, 1, 1]}, {},
                    {"t": "t", "c": "c"}, {}),
    "rel.staircase": ({"s": [400.0, 420, 400, 420, 400, 380, 400, 420, 400, 380, 400, 420],
                       "f": [0.0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 0, 1]}, {}, {"s": "s", "f": "f"}, {}),
    "rel.logistic": ({"s": [380.0, 390, 400, 410, 420, 430, 440, 450], "f": [0.0, 0, 1, 0, 1, 0, 1, 1]}, {},
                     {"s": "s", "f": "f"}, {}),
    "rel.degrade": ({"u": [float(i // 4) for i in range(16)], "t": [float(i % 4) for i in range(16)],
                     "y": [0.1 + 0.2 * (i % 4) * (1 + i // 4) for i in range(16)]}, {},
                    {"u": "u", "t": "t", "y": "y"}, {}),
    "rel.system": ({"x": [0.0, 1, 2], "r1": [1.0, 0.9, 0.8], "r2": [1.0, 0.95, 0.7]}, {},
                   {"x": "x", "rs": ("r1", "r2")}, {}),
}


def test_every_analysis_runs_without_a_window():
    """Each analysis of the menus either writes a result here or says in one line what data it needs."""
    with Session() as session:
        run = add_run(session)
        needs_data = []
        for info in session.list_analyses():
            op = info["id"]
            detail, = session.list_analyses(op)
            if op.startswith("doe."):
                continue
            if op in SPECIAL:
                columns, more, inputs, params = SPECIAL[op]
                book = session.add_book(op, columns, **more)
                result = session.run_analysis(op, book, inputs={k: v if isinstance(v, str) else list(v)
                                                                for k, v in inputs.items()}, params=params)
            else:
                free = ["b", "c", "z", "a", "t"]
                inputs = {i["key"]: "t" if i["key"] == "x" else free.pop(0) for i in detail["inputs"]
                          if "or more" not in i["columns"] and "or none" not in i["columns"]}
                inputs.update({i["key"]: free[:2] for i in detail["inputs"] if "or more" in i["columns"]})
                try:
                    result = session.run_analysis(op, run, inputs=inputs)
                except HeadlessError as e:
                    needs_data.append((op, str(e)))
                    continue
            json.dumps(result, allow_nan=False)
            assert result.get("table") or result.get("columns"), op
        assert needs_data == []


def test_design_of_experiments_from_the_plan_to_the_optimum(session):
    made = session.run_analysis("doe.ccd", params={"factors": 2, "names": "Temp, Time", "ranges": "20/80, 1/5"})
    book = made["book"]
    runs = session.read_data(book)["rows"]
    assert session.add_center_points(book, 2) == runs + 2
    session.randomize_runs(book, seed=4)
    table = session.read_data(book)
    order, first, second, response = table["columns"][:4]
    assert sorted(order["values"]) == list(range(1, runs + 3))
    u, v = (np.array(c["values"]) for c in (first, second))
    u, v = ((w - w.mean()) / np.ptp(w) for w in (u, v))
    session.set_column(book, response["name"], values=values(10 - 30 * (u - .1) ** 2 - 20 * v ** 2 + u))
    for op in ("doe.rsm", "doe.main", "doe.inter", "doe.surface", "doe.optimum", "doe.desirability"):
        assert session.run_analysis(op, book)["table"], op
    two_level = session.run_analysis("doe.full", params={"factors": 3})["book"]
    session.set_column(two_level, "Response", values=[1.0, 3, 2, 5, 4, 7, 6, 9.5])
    for op in ("doe.factorial", "doe.pareto"):
        assert session.run_analysis(op, two_level)["table"], op
    array = session.run_analysis("doe.taguchi")["book"]
    session.set_column(array, "Response", values=values(np.arange(1, session.read_data(array)["rows"] + 1)))
    assert session.run_analysis("doe.taguchi_an", array)["table"]
    for op in ("doe.frac", "doe.bbd"):
        assert session.run_analysis(op)["book"], op
    with pytest.raises(HeadlessError, match="not a design table"):
        session.randomize_runs(add_run(session))


# Sheets

def test_formulas_units_and_columns(session):
    book = session.add_book("B", {"x": [1, 2, None], "load": [10, 20, 30]}, units={"load": "N"})
    added = session.set_column(book, "stress", formula="load / 2", unit="MPa", title="Stress (MPa)")
    assert added == {"column": "stress", "added": True, "formula_errors": {}}
    session.set_column(book, "load", values=[2, 4, 6])
    read = session.read_data(book, columns=["x", "stress"], start=1, count=2)
    assert read["rows"] == 3 and [c["values"] for c in read["columns"]] == [[2.0, None], [2.0, 3.0]]
    session.set_column(book, "load", unit="kN", convert=True)
    assert session.read_data(book, columns="load")["columns"][0]["values"] == pytest.approx([0.002, 0.004, 0.006])
    session.set_column(book, "load", name="force")
    assert session.set_column(book, "x", role="Label")["formula_errors"] == {"stress": "unknown name: load"}
    for call, message in (
            (lambda: session.set_column(book, "nope", unit="s"), "No column 'nope'"),
            (lambda: session.set_column(book, "q", formula="force +"), "Formula error"),
            (lambda: session.set_column(book, "x", name="force"), "unique"),
            (lambda: session.set_column(book, "force", unit="s", convert=True), "Cannot convert"),
            (lambda: session.set_column(book, "x", role="T"), "Unknown role")):
        with pytest.raises(HeadlessError, match=message):
            call()
    assert [c["name"] for c in session.read_data(book)["columns"]] == ["x", "force", "stress"]


def test_rows_sheets_and_protected_columns(session):
    run = add_run(session)
    graph = session.plot(run, "t", "a")
    session.edit_rows(run, insert_at=1, count=2)
    assert session.read_data(run, columns="a", count=4)["columns"][0]["values"][1:3] == [None, None]
    session.edit_rows(run, delete=[1, 2])
    assert session.read_data(run, columns="a")["columns"][0]["values"] == values(2 * X + 3)
    with pytest.raises(HeadlessError, match="the sheet has 30 rows"):
        session.edit_rows(run, delete=[30])
    with pytest.raises(HeadlessError, match="Graph 1. Pass force=True"):
        session.delete_columns(run, "a")
    session.delete_columns(run, ["ea", "eb"])
    assert session.add_sheet(run, {"p": [1, 2]}) == "Sheet2"
    session.rename(run, "Extra", sheet="Sheet2")
    session.delete(run, sheet="Extra")
    with pytest.raises(HeadlessError, match="at least one sheet"):
        session.delete(run, sheet="Sheet1")
    session.delete_columns(run, "a", force=True)
    assert session.render_png(graph, dpi=20).startswith(PNG)


def test_import_options_and_data_export(session, tmp_path):
    text = tmp_path / "d.dat"
    text.write_text("made by a machine\nTime;Load\ns;N\n1;2\n2;4\n", encoding="utf-8")
    book = session.import_file(text, name="Machine", separator="semicolon", skip=1, header=2)
    assert [(c["name"], c["unit"]) for c in session.read_data(book)["columns"]] == [("Time", "s"), ("Load", "N")]
    out = session.export_data(book, tmp_path / "out.xlsx")
    session.export_data(book, tmp_path / "out.csv", sheet="Sheet1")
    again = session.import_file(out, name="Again")
    assert session.read_data(again)["columns"][1]["values"] == [2.0, 4.0]
    with pytest.raises(HeadlessError, match="already exists"):
        session.export_data(book, tmp_path / "out.csv")
    with pytest.raises(HeadlessError, match="Unsupported table type"):
        session.export_data(book, tmp_path / "out.pdf")


# Project tree and boards

def test_board_figure(session, tmp_path):
    run = add_run(session)
    graphs = [session.plot(run, "t", y, name=f"G {y}") for y in ("a", "b", "c")]
    board = session.add_board(graphs, columns=1, width_mm=90, letters=True)
    tall = session.export(board, tmp_path / "tall.png", dpi=50)
    session.set_board(board, graphs=["G c", "G a"], columns=2, gap_mm=2)
    wide = session.export(board, tmp_path / "wide.png", dpi=50, transparent=True)
    from PySide6.QtGui import QImage
    tall, wide = QImage(tall), QImage(wide)
    assert tall.width() == wide.width() == round(90 / 25.4 * 50) and tall.height() > tall.width() > wide.height()
    assert wide.pixelColor(0, 0).alpha() == 0 and tall.pixelColor(0, 0).alpha() == 255
    assert session.summary()["boards"][0]["graphs"] == [graphs[2], graphs[0]]
    assert session.render_png(board, dpi=30).startswith(PNG)
    with pytest.raises(HeadlessError, match="columns must be"):
        session.set_board(board, columns=9)
    with pytest.raises(HeadlessError, match="at least one graph"):
        session.add_board([])


def test_tree_items(session, tmp_path):
    run = add_run(session)
    session.plot(run, "t", "a", name="G")
    folder = session.add_folder("Results")
    inner = session.add_folder("Inner", parent=folder)
    session.move("G", inner)
    note = session.add_note("First", name="Log")
    session.set_note(note, "Second")
    copy_id = session.duplicate("G", name="G2")
    session.rename("Run", "Raw")
    with pytest.raises(HeadlessError, match="G, G2. Pass force=True"):
        session.delete("Raw")
    with pytest.raises(HeadlessError, match="into itself"):
        session.move(folder, inner)
    with pytest.raises(HeadlessError, match="Give the folder"):
        session.move("G")
    path = session.save(tmp_path / "p.xyp")
    session.delete(folder)
    assert session.summary()["graphs"] == [] and "folders" in session.summary()
    session.close()
    with Session(path) as again:
        assert again.read_note("Log") == "Second" and again.summary()["graphs"][1]["id"] == copy_id
        assert again.render_png("G2", dpi=20).startswith(PNG)


def test_edits_reach_an_open_window(session):
    """The window holds tabs and Undo steps of its own, which must not bring old data back."""
    run = add_run(session)
    graph = session.plot(run, "t", "a")
    session.run("graph.set_range", item=graph, axis="x", minimum=1, maximum=3)
    window = session._window
    window.open_item(session._find(object, run, "book"))
    session.set_column(run, "a", values=[1.0] * N)
    session.set_axis(graph, "y", minimum=0, maximum=2)
    late = session.plot(run, "t", "b", name="Late")
    assert late in window._tree_items
    assert not window.undo_stack.canUndo()
    assert session.read_data(run, columns="a")["columns"][0]["values"] == [1.0] * N
    assert session.get_format(graph)["axes"]["x"]["range"] == [1.0, 3.0]
    session.delete(graph)
    assert graph not in window._tree_items and all(e.graph.id != graph for e in window.all_editors("graph"))
