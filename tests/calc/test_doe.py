import itertools
import json

import numpy as np
import pytest

from xyplane.calc import doe


def near(a, b, tol=1e-9):
    a, b = np.asarray(a, float), np.asarray(b, float)
    assert a.shape == b.shape, f"{a.shape} vs {b.shape}"
    assert np.max(np.abs(a - b) / np.maximum(1, np.abs(b))) <= tol, f"{a} vs {b}"


# Etch-rate 2^3 example with 2 replicates (A gap, B gas flow, C power), standard order.
ETCH = [550, 669, 633, 642, 1037, 749, 1075, 729,
        604, 650, 601, 635, 1052, 868, 1063, 860]


def test_full_factorial_mixed_levels():
    d = doe.full_factorial([2, 3, 2], names=["T", "P", "S"])
    assert d.n_runs == 12
    assert d.kind == "full_factorial"
    near(d.actual[:4, 0], [-1, 1, -1, 1])
    near(d.actual[:6, 1], [-1, -1, 0, 0, 1, 1])
    assert len({tuple(r) for r in d.actual}) == 12
    r = doe.full_factorial([[10, 20], [1, 2, 4]], replicates=2)
    assert r.n_runs == 12
    near(r.coded[:, 0], np.tile([-1, 1], 6))
    near(r.actual[:, 1].max(), 4)


def test_factor_coding_round_trip():
    f = doe.Factor("T", (100.0, 200.0))
    near(f.to_coded([100, 150, 200]), [-1, 0, 1])
    near(f.to_actual([-1, 0, 1]), [100, 150, 200])


def test_fractional_half_fraction():
    d = doe.fractional_factorial(3)
    assert d.n_runs == 4
    near(d.coded[:, 2], d.coded[:, 0] * d.coded[:, 1])
    assert d.meta["resolution"] == 3
    assert "A + BC" in d.meta["aliases"]
    assert d.meta["defining_relation"] == ["I = ABC"]


def test_fractional_generator_and_aliases():
    d = doe.fractional_factorial(4, generators=["D=ABC"])
    assert d.n_runs == 8
    assert d.meta["resolution"] == 4
    assert "AB + CD" in d.meta["aliases"]
    assert "A + BCD" in d.meta["aliases"]
    neg = doe.fractional_factorial(3, generators=["C=-AB"])
    near(neg.coded[:, 2], -neg.coded[:, 0] * neg.coded[:, 1])
    assert "A - BC" in neg.meta["aliases"]


def test_fractional_resolution_default():
    d = doe.fractional_factorial(5, resolution=5)
    assert d.n_runs == 16
    d3 = doe.fractional_factorial(7, resolution=3)
    assert d3.n_runs == 8
    d4 = doe.fractional_factorial(6, resolution=4)
    assert d4.n_runs == 16 and d4.meta["resolution"] == 4
    with pytest.raises(ValueError):
        doe.fractional_factorial(7, resolution=8)
    assert doe.fractional_factorial(7, resolution=5).n_runs == 64


def test_fractional_table_columns_orthogonal():
    for k, options in doe._FRACTIONS.items():
        for gens in options:
            d = doe.fractional_factorial(k, generators=gens)
            near(d.coded.T @ d.coded, d.n_runs * np.eye(k))


def _balanced(oa):
    n, c = oa.shape
    for i, j in itertools.combinations(range(c), 2):
        li, lj = oa[:, i].max(), oa[:, j].max()
        counts = {(a, b): 0 for a in range(1, li + 1) for b in range(1, lj + 1)}
        for a, b in zip(oa[:, i], oa[:, j]):
            counts[(a, b)] += 1
        assert len(set(counts.values())) == 1, f"columns {i},{j} not balanced"


@pytest.mark.parametrize("name,runs,cols", [
    ("L4", 4, 3), ("L8", 8, 7), ("L9", 9, 4), ("L12", 12, 11),
    ("L16", 16, 15), ("L18", 18, 8), ("L27", 27, 13)])
def test_taguchi_arrays_orthogonal(name, runs, cols):
    oa = doe.taguchi_array(name)
    assert oa.shape == (runs, cols)
    _balanced(oa)


def test_taguchi_known_rows():
    oa = doe.taguchi_array("L9")
    near(oa[:, 0], [1, 1, 1, 2, 2, 2, 3, 3, 3])
    near(oa[3], [2, 1, 2, 3])
    near(oa[4], [2, 2, 3, 1])
    l8 = doe.taguchi_array("L8")
    near(l8[:, 0], [1, 1, 1, 1, 2, 2, 2, 2])
    near(l8[1], [1, 1, 1, 2, 2, 2, 2])
    l18 = doe.taguchi_array("L18")
    assert set(l18[:, 0]) == {1, 2} and set(l18[:, 1]) == {1, 2, 3}


def test_taguchi_design_levels():
    d = doe.taguchi("L9", names=["A", "B", "C"], levels=[[10, 20, 30], [1, 2, 3], [5, 6, 7]])
    assert d.n_runs == 9 and d.k == 3
    near(d.actual[:, 0], [10, 10, 10, 20, 20, 20, 30, 30, 30])
    near(d.coded[:, 0], [-1, -1, -1, 0, 0, 0, 1, 1, 1])
    with pytest.raises(ValueError):
        doe.taguchi("L9", levels=[[1, 2]])
    with pytest.raises(ValueError):
        doe.taguchi("L9", n_factors=5)


@pytest.mark.parametrize("array,k,levels", [("L8", 3, 2), ("L16", 4, 2), ("L27", 3, 3)])
def test_taguchi_default_columns_hold_independent_factors(array, k, levels):
    d = doe.taguchi(array, n_factors=k)
    combos = {tuple(r) for r in d.actual.tolist()}
    assert len(combos) == levels ** k
    assert len(d.meta["columns"]) == k


@pytest.mark.parametrize("expected", [
    [1, 2, 4, 7, 8, 11],
    [1, 2, 4, 7, 8, 11, 13],
    [1, 2, 4, 7, 8, 11, 13, 14],
])
def test_taguchi_l16_assignments_match_the_factor_assignment_table(expected):
    design = doe.taguchi("L16", n_factors=len(expected))
    assert design.meta["columns"] == expected
    near(design.actual, doe.taguchi_array("L16")[:, np.asarray(expected) - 1])
    for a, b in itertools.combinations(design.coded.T, 2):
        near((a * b) @ design.coded, np.zeros(design.k))


def test_taguchi_l16_other_default_sizes_keep_the_previous_columns():
    assert doe.taguchi("L16", n_factors=5).meta["columns"] == [1, 2, 4, 8, 15]
    assert doe.taguchi("L16", n_factors=9).meta["columns"] == [1, 2, 4, 8, 15, 3, 5, 6, 7]


def test_taguchi_columns_argument():
    d = doe.taguchi("L8", columns=[1, 2, 3])
    oa = doe.taguchi_array("L8")
    near(d.actual, oa[:, :3])
    assert len({tuple(r) for r in d.actual.tolist()}) == 4
    assert d.meta["columns"] == [1, 2, 3]
    with pytest.raises(ValueError):
        doe.taguchi("L8", columns=[1, 1])
    with pytest.raises(ValueError):
        doe.taguchi("L8", columns=[1, 8])
    with pytest.raises(ValueError):
        doe.taguchi("L8", n_factors=3, columns=[1, 2])


def test_taguchi_l4_l9_keep_first_columns():
    near(doe.taguchi("L9", n_factors=3).actual, doe.taguchi_array("L9")[:, :3])
    near(doe.taguchi("L4", n_factors=3).actual, doe.taguchi_array("L4"))


def test_ccd_alpha_and_layout():
    near(doe.ccd_alpha(2), 4 ** 0.25)
    near(doe.ccd_alpha(3), 8 ** 0.25)
    near(doe.ccd_alpha(4), 16 ** 0.25)
    assert doe.ccd_alpha(3, "face") == 1.0
    d = doe.central_composite(3, "rotatable", center_points=6)
    assert d.n_runs == 8 + 6 + 6
    near(np.abs(d.coded).max(), 8 ** 0.25)
    face = doe.central_composite(3, "face", center_points=0)
    near(np.abs(face.coded).max(), 1.0)
    assert face.n_runs == 14
    ins = doe.central_composite(3, "inscribed", center_points=0)
    near(np.abs(ins.coded).max(), 1.0)
    near(np.abs(ins.coded[:8]), np.full((8, 3), 1.0 / 8 ** 0.25))
    frac = doe.central_composite(5, factorial_generators=["E=ABCD"], center_points=0)
    assert frac.n_runs == 16 + 10
    near(frac.meta["alpha"], 16 ** 0.25)


def test_ccd_rotatability():
    d = doe.central_composite(3, "rotatable", center_points=4)
    near(np.sum(d.coded[:, 0] ** 4), 3 * np.sum(d.coded[:, 0] ** 2 * d.coded[:, 1] ** 2))


def test_box_behnken_runs():
    assert doe.box_behnken(3, center_points=0).n_runs == 12
    assert doe.box_behnken(3, center_points=3).n_runs == 15
    assert doe.box_behnken(4, center_points=0).n_runs == 24
    d = doe.box_behnken(3, center_points=0)
    assert np.all(np.sum(d.coded != 0, axis=1) == 2)
    with pytest.raises(ValueError):
        doe.box_behnken(2)


def test_add_center_points_and_randomize():
    d = doe.full_factorial([2, 2], names=["T", "P"])
    d = doe.fractional_factorial(3, ranges=[(0, 10), (100, 200), (5, 7)])
    c = doe.add_center_points(d, 3)
    assert c.n_runs == 7
    near(c.actual[-1], [5, 150, 6])
    near(c.coded[-1], [0, 0, 0])
    assert c.meta["center_points"] == 3
    near(c.run_order, np.arange(1, 8))
    r1 = doe.randomize_run_order(c, seed=7)
    r2 = doe.randomize_run_order(c, seed=7)
    r3 = doe.randomize_run_order(c, seed=8)
    near(r1.run_order, r2.run_order)
    assert sorted(r1.run_order) == list(range(1, 8))
    assert not np.array_equal(r1.run_order, r3.run_order)
    near(r1.coded, c.coded)


def test_meta_round_trip():
    d = doe.randomize_run_order(doe.add_center_points(doe.fractional_factorial(4), 2), seed=1)
    m = doe.to_meta(d)
    m2 = json.loads(json.dumps(m))
    back = doe.from_meta(m2)
    assert back.kind == d.kind
    assert back.names == d.names
    near(back.coded, d.coded)
    near(back.actual, d.actual)
    near(back.run_order, d.run_order)
    assert back.meta["aliases"] == d.meta["aliases"]
    assert back.factors[0].levels == d.factors[0].levels


def test_factorial_analysis_textbook_2cubed():
    d = doe.full_factorial([2, 2, 2], replicates=2)
    r = doe.factorial_analysis(d, ETCH)
    exp = {"A": -101.625, "B": 7.375, "C": 306.125, "A*B": -24.875,
           "A*C": -153.625, "B*C": -2.125, "A*B*C": 5.625}
    for t, e in zip(r["terms"], r["effects"]):
        near(e, exp[t])
    near(r["coef"], np.array([exp[t] for t in r["terms"]]) / 2)
    near(r["intercept"], np.mean(ETCH))
    assert r["error_source"] == "pure"
    near(r["pure_error"]["ss"], 18020.5)
    assert r["pure_error"]["df"] == 8
    near(r["ss"][r["terms"].index("C")], 16 * 306.125 ** 2 / 4)
    rows = {x["source"]: x for x in r["anova"]}
    near(rows["Total"]["ss"], np.sum((np.array(ETCH) - np.mean(ETCH)) ** 2))
    near(rows["Total"]["ss"], rows["Model"]["ss"] + rows["Residual"]["ss"])
    near(rows["C"]["f"], rows["C"]["ms"] / (18020.5 / 8))
    assert rows["C"]["p"] < 0.001
    assert rows["B"]["p"] > 0.5


def test_factorial_analysis_2squared_text_example():
    y = [28, 36, 18, 31, 25, 32, 19, 30, 27, 32, 23, 29]
    d = doe.full_factorial([2, 2], replicates=3)
    r = doe.factorial_analysis(d, y)
    near(r["effects"], [8.3333333333, -5.0, 1.6666666667], 1e-8)
    rows = {x["source"]: x for x in r["anova"]}
    near(rows["A"]["ss"], 208.3333333333, 1e-8)
    near(rows["B"]["ss"], 75.0)
    near(rows["A*B"]["ss"], 8.3333333333, 1e-8)
    near(rows["Residual"]["ss"], 31.3333333333, 1e-8)
    near(rows["A"]["f"], 53.1914893617, 1e-8)


def test_factorial_unreplicated_has_no_error():
    d = doe.full_factorial([2, 2, 2])
    r = doe.factorial_analysis(d, [1, 5, 2, 9, 4, 3, 8, 7.5])
    assert r["error_source"] == "none"
    assert np.isnan([x["f"] for x in r["anova"] if x["source"] == "A"][0])
    r2 = doe.factorial_analysis(d, [1, 5, 2, 9, 4, 3, 8, 7.5], max_order=2)
    assert r2["error_source"] == "residual"
    assert r2["residual"]["df"] == 1


def test_factorial_fraction_drops_aliased_terms():
    d = doe.fractional_factorial(3)
    r = doe.factorial_analysis(d, [10, 20, 15, 30])
    assert r["terms"] == ["A", "B", "C"]
    assert r["dropped"] == ["A*B", "A*C", "B*C", "A*B*C"]


def test_factorial_curvature_with_center_points():
    d = doe.add_center_points(doe.full_factorial([2, 2]), 4)
    y = np.array([10, 20, 12, 22, 17, 17.5, 16.5, 17.0])
    r = doe.factorial_analysis(d, y)
    near(r["curvature"], 17.0 - 16.0)
    near(r["effects"][0], 10.0)
    rows = {x["source"]: x for x in r["anova"]}
    assert "Curvature" in rows
    assert r["pure_error"]["df"] == 3
    near(rows["Curvature"]["ss"], 4 * 4 / 8 * (17.0 - 16.0) ** 2)


def test_no_curvature_term_for_three_level_design():
    d = doe.full_factorial([3, 3])
    y = np.array([1.0, 2.5, 4.0, 2.0, 3.0, 5.5, 3.5, 6.0, 8.0])
    r = doe.factorial_analysis(d, y)
    assert r["curvature"] is None
    assert "Curvature" not in [x["source"] for x in r["anova"]]


def test_nan_input_is_rejected():
    d = doe.full_factorial([2, 2])
    with pytest.raises(ValueError, match="finite"):
        doe.factorial_analysis(d, [1.0, 2.0, np.nan, 4.0])
    ccd = doe.central_composite(2, center_points=3)
    y = np.arange(ccd.n_runs, dtype=float)
    y[0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        doe.rsm_fit(ccd, y)


def test_nominal_sn_needs_repeats():
    d = doe.taguchi("L4", n_factors=3)
    with pytest.raises(ValueError, match="2 or more repeats"):
        doe.taguchi_analysis(d, [1.0, 2.0, 3.0, 4.0], "nominal")
    with pytest.raises(ValueError, match="2 or more repeats"):
        doe.taguchi_analysis(d, np.ones((4, 1)), "nominal")


def test_sn_ratio_formulas():
    y = np.array([[2.0, 4.0], [1.0, 1.0]])
    near(doe.sn_ratio(y, "larger"), [-10 * np.log10((1 / 4 + 1 / 16) / 2), 0.0])
    near(doe.sn_ratio(y, "smaller"), [-10 * np.log10((4 + 16) / 2), 0.0])
    near(doe.sn_ratio(y[:1], "nominal"), [10 * np.log10(9.0 / 2.0)])
    assert np.isnan(doe.sn_ratio([1.0, 2.0], "nominal")).all()
    with pytest.raises(ValueError):
        doe.sn_ratio(y, "bogus")


def test_taguchi_analysis_level_means():
    d = doe.taguchi("L4", names=["A", "B", "C"])
    y = np.array([[10.0, 12.0], [20.0, 22.0], [30.0, 28.0], [40.0, 42.0]])
    r = doe.taguchi_analysis(d, y, "larger")
    sn = doe.sn_ratio(y, "larger")
    near(r["sn"], sn)
    la = d.factors[0].level_index(d.actual[:, 0])
    near(r["level_sn"][0], [sn[la == 0].mean(), sn[la == 1].mean()])
    near(r["level_mean"][0], [y[la == 0].mean(), y[la == 1].mean()])
    near(r["delta"][0], abs(sn[la == 0].mean() - sn[la == 1].mean()))
    assert sorted(r["rank"]) == [1, 2, 3]
    assert r["best_levels"][0] in (1.0, 2.0)


def _quad(x1, x2):
    return 5 + 2 * x1 - 3 * x2 - 1.5 * x1 ** 2 - 2 * x2 ** 2 + 1.0 * x1 * x2


def _surface_model(kind="rotatable"):
    d = doe.central_composite(2, kind, center_points=5, names=["T", "P"],
                              ranges=[(10, 20), (100, 200)])
    y = _quad(d.coded[:, 0], d.coded[:, 1])
    return d, y, doe.rsm_fit(d, y)


def test_rsm_recovers_exact_quadratic():
    d, y, m = _surface_model()
    near(m["coef"], [5, 2, -3, 1.0, -1.5, -2], 1e-9)
    assert m["terms"] == ["Intercept", "T", "P", "T*P", "T^2", "P^2"]
    near(m["r2"], 1.0)
    near(m["fitted"], y)
    B = np.array([[-1.5, 0.5], [0.5, -2.0]])
    xs = -0.5 * np.linalg.solve(B, [2, -3])
    near(m["stationary_coded"], xs)
    near(m["stationary_actual"], [15 + 5 * xs[0], 150 + 50 * xs[1]])
    near(m["stationary_value"], _quad(*xs))
    assert m["stationary_type"] == "maximum"
    near(doe.rsm_predict(m, [[0.3, -0.2], [0, 0]]), [_quad(0.3, -0.2), 5.0])


def test_rsm_stationary_types():
    d = doe.central_composite(2, "face", center_points=3)
    x1, x2 = d.coded[:, 0], d.coded[:, 1]
    assert doe.rsm_fit(d, 1 + x1 ** 2 + x2 ** 2)["stationary_type"] == "minimum"
    assert doe.rsm_fit(d, 1 + x1 ** 2 - x2 ** 2)["stationary_type"] == "saddle"
    assert doe.rsm_fit(d, 1 + x1 + x2 ** 2 + x1 * 0)["stationary_type"] == "ridge"


def test_rsm_anova_and_lack_of_fit():
    d, y, m = _surface_model()
    rng = np.random.default_rng(3)
    noisy = doe.rsm_fit(d, y + rng.normal(0, 0.1, y.size))
    rows = {r["source"]: r for r in noisy["anova"]}
    assert rows["Model"]["df"] == 5
    near(rows["Total"]["ss"], rows["Model"]["ss"] + rows["Residual"]["ss"])
    assert rows["Pure error"]["df"] == 4
    assert rows["Lack of fit"]["df"] == rows["Residual"]["df"] - 4
    assert 0 < noisy["r2"] < 1


def test_rsm_requires_estimable_model():
    d = doe.full_factorial([2, 2])
    with pytest.raises(ValueError):
        doe.rsm_fit(d, [1, 2, 3, 4])


def test_response_surface_grid():
    d, y, m = _surface_model()
    g = doe.response_surface_grid(m, 0, 1, n=5)
    assert g["Z"].shape == (5, 5)
    near(g["x"], [10, 12.5, 15, 17.5, 20])
    near(g["y"], [100, 125, 150, 175, 200])
    near(g["Z"][0, 4], _quad(1.0, -1.0))
    near(g["Z"][4, 0], _quad(-1.0, 1.0))
    near(g["X"][0], g["x"])
    near(g["Y"][:, 0], g["y"])


def test_main_effects_and_interaction_data():
    d = doe.full_factorial([2, 2, 2], replicates=2)
    me = doe.main_effects_data(d, ETCH)
    y = np.array(ETCH)
    near(me["A"]["levels"], [-1, 1])
    near(me["A"]["means"], [y[d.actual[:, 0] < 0].mean(), y[d.actual[:, 0] > 0].mean()])
    near(me["C"]["means"][1] - me["C"]["means"][0], 306.125)
    near(me["grand_mean"], y.mean())
    ia = doe.interaction_data(d, ETCH, pairs=[(0, 2)])
    assert ia[0]["factors"] == ("A", "C")
    cell = y[(d.actual[:, 0] > 0) & (d.actual[:, 2] < 0)].mean()
    near(ia[0]["means"][0, 1], cell)
    assert len(doe.interaction_data(d, ETCH)) == 3


def test_lenth_and_pareto():
    near(doe.lenth_pse([1, 2, 3, 4, 100]), 3.75)
    near(doe.lenth_pse([-4, 3, -2, 1, 100]), 3.75)
    p = doe.pareto_data([1, -2, 3, 4, -100], list("abcde"))
    assert p["labels"] == ["e", "d", "c", "b", "a"]
    near(p["abs_effects"], [100, 4, 3, 2, 1])
    near(p["pse"], 3.75)
    from scipy import stats
    near(p["me"], stats.t.ppf(0.975, 5 / 3) * 3.75)
    assert p["sme"] > p["me"]
    d = doe.full_factorial([2, 2, 2], replicates=2)
    r = doe.factorial_analysis(d, ETCH)
    pd = doe.pareto_data(r["effects"], r["terms"])
    assert pd["labels"][0] == "C"


def test_rsm_optimize():
    d, y, m = _surface_model()
    r = doe.rsm_optimize(m, "max")
    near(r["coded"], m["stationary_coded"], 1e-6)
    near(r["value"], m["stationary_value"], 1e-9)
    near(r["actual"], m["stationary_actual"], 1e-6)
    lo = doe.rsm_optimize(m, "min")
    grid = np.array(list(itertools.product(np.linspace(-1, 1, 41), repeat=2)))
    near(lo["value"], doe.rsm_predict(m, grid).min(), 1e-3)
    assert np.all(np.abs(lo["coded"]) <= 1 + 1e-9)
    near(lo["value"], doe.rsm_predict(m, lo["coded"]))
    box = doe.rsm_optimize(m, "max", actual_bounds=[(10, 12), (100, 120)])
    assert 10 - 1e-9 <= box["actual"][0] <= 12 + 1e-9
    assert 100 - 1e-9 <= box["actual"][1] <= 120 + 1e-9


def test_desirability_bounds():
    assert doe.desirability(5, "max", 5, 10) == 0.0
    assert doe.desirability(10, "max", 5, 10) == 1.0
    assert doe.desirability(12, "max", 5, 10) == 1.0
    assert doe.desirability(2, "max", 5, 10) == 0.0
    near(doe.desirability(7.5, "max", 5, 10), 0.5)
    near(doe.desirability(7.5, "max", 5, 10, weight=2), 0.25)
    near(doe.desirability(7.5, "max", 5, 10, target=8), 0.5 / 0.6)
    assert doe.desirability(5, "min", 5, 10) == 1.0
    assert doe.desirability(10, "min", 5, 10) == 0.0
    near(doe.desirability(7.5, "min", 5, 10), 0.5)
    assert doe.desirability(3, "min", 5, 10) == 1.0
    assert doe.desirability(11, "min", 5, 10) == 0.0
    assert doe.desirability(7, "target", 5, 10, target=7) == 1.0
    assert doe.desirability(5, "target", 5, 10, target=7) == 0.0
    assert doe.desirability(10, "target", 5, 10, target=7) == 0.0
    near(doe.desirability(6, "target", 5, 10, target=7), 0.5)
    near(doe.desirability(8.5, "target", 5, 10, target=7), 0.5)
    near(doe.desirability(6, "target", 5, 10, target=7, weight=(2, 1)), 0.25)
    near(doe.desirability(np.array([5, 7.5, 10]), "max", 5, 10), [0, 0.5, 1])
    with pytest.raises(ValueError):
        doe.desirability(1, "max", 5, 5)
    with pytest.raises(ValueError):
        doe.desirability(1, "bogus", 5, 10)


def test_overall_desirability():
    near(doe.overall_desirability([0.25, 1.0]), 0.5)
    near(doe.overall_desirability([0.25, 1.0], importance=[1, 1]), 0.5)
    near(doe.overall_desirability([0.5, 0.5], importance=[3, 1]), 0.5)
    assert doe.overall_desirability([0.0, 1.0]) == 0.0
    near(doe.overall_desirability([np.array([0.25, 1.0]), np.array([1.0, 1.0])]), [0.5, 1.0])
    near(doe.overall_desirability([0.2, 0.8], importance=[1, 3]), 0.2 ** 0.25 * 0.8 ** 0.75)


def test_optimize_desirability_two_responses():
    d = doe.central_composite(2, "face", center_points=3, names=["T", "P"])
    x1, x2 = d.coded[:, 0], d.coded[:, 1]
    m1 = doe.rsm_fit(d, 10 + 4 * x1 - 2 * x1 ** 2 + 0 * x2)
    m2 = doe.rsm_fit(d, 20 - 5 * x2 + x2 ** 2)
    specs = [{"goal": "max", "low": 8, "high": 12},
             {"goal": "min", "low": 14, "high": 26}]
    r = doe.optimize_desirability([m1, m2], specs)
    near(r["coded"][0], 1.0, 1e-4)
    near(r["coded"][1], 1.0, 1e-4)
    near(r["y"], [12.0, 16.0], 1e-6)
    near(r["d"], [1.0, 1.0 - 2 / 12], 1e-5)
    near(r["D"], np.sqrt(1.0 * (1.0 - 2 / 12)), 1e-5)
    none = doe.optimize_desirability([m1], [{"goal": "max", "low": 100, "high": 200}])
    assert none["D"] == 0.0
