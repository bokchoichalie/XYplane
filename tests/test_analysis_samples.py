import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

from xyplane.ui import analysis_samples as samples
from xyplane.ui.analysis_core import check_inputs, run_op
from xyplane.ui.analysis_ops import OPS

PLAIN = [op for op in OPS.values() if op.make is None]


def run(op_id):
    op = OPS[op_id]
    sample = samples.build(op)
    check_inputs(op, sample.chosen)
    return sample, run_op(sample.project, op, sample.chosen, op.resolve(sample.params))


def table(result, name):
    return list(dict(result.tables)[name])


def items(result, key="Item", value="Value"):
    return dict(zip(table(result, key), table(result, value)))


def test_a_make_analysis_has_no_sample():
    for op in OPS.values():
        if op.make is not None:
            assert samples.build(op) is None


MAKES = [op for op in OPS.values() if op.make is not None]


@pytest.mark.parametrize("op", MAKES, ids=lambda op: op.id)
def test_a_make_analysis_has_example_settings_with_named_factors_and_real_levels(op):
    from xyplane.ui import doe_ops
    params = samples.make_params(op)
    assert params["names"] and "levels" in params or "ranges" in params
    made = doe_ops.make_design(op, op.resolve(params), None)
    factors = [c for c in made.columns if c.name not in ("Run order", "Response")]
    assert [c.name for c in factors][:2] == [n.strip() for n in params["names"].split(",")][:2]
    first = factors[0].values
    assert len(np.unique(first)) >= 2 and first.max() > 10
    assert samples.make_params(OPS["stats.t2"]) == {}


def test_the_example_of_a_full_factorial_names_temperature_pressure_and_time():
    from xyplane.ui import doe_ops
    op = OPS["doe.full"]
    made = doe_ops.make_design(op, op.resolve(samples.make_params(op)), None)
    values = {c.name: set(c.values) for c in made.columns}
    assert values["Temperature"] == {150, 175, 200} and values["Pressure"] == {1, 2, 3}
    assert values["Time"] == {10, 30}


@pytest.mark.parametrize("op", PLAIN, ids=lambda op: op.id)
def test_sample_runs_and_shows_real_columns(op):
    assert op.id in samples._BUILDERS
    sample, result = run(op.id)
    assert sample.story and sample.story[0].isupper()
    names = [n for n, _ in result.tables]
    assert all(name in names for name in sample.show), [n for n in sample.show if n not in names]
    assert result.tables or result.curves
    for col in sample.sheet.columns:
        assert col.is_numeric is False or not np.isnan(col.values).all()


@pytest.mark.parametrize("op", [op for op in PLAIN if op.design], ids=lambda op: op.id)
def test_design_sample_has_a_design_and_a_complete_response(op):
    sample = samples.build(op)
    assert sample.book.meta["doe"]
    responses = [c for c in sample.sheet.columns if c.name.startswith(("Response", "Cost"))]
    assert responses and all(np.isfinite(c.values).all() for c in responses)
    if op.id == "doe.taguchi_an":
        assert all((c.values > 0).all() for c in responses)


def test_a_sample_is_the_same_every_time():
    op = OPS["stats.t2"]
    a, b = samples.build(op), samples.build(op)
    assert all(np.array_equal(p.values, q.values) for p, q in zip(a.sheet.columns, b.sheet.columns))


def test_tensile_strength_is_above_the_stress_at_break():
    _, result = run("materials.tensile")
    values = items(result)
    assert values["Tensile Strength (MPa)"] > values["Stress at Break (MPa)"] + 20


def test_steel_modulus_is_about_200_gpa():
    _, result = run("materials.modulus")
    assert items(result)["Modulus (GPa)"] == pytest.approx(200.0, rel=0.05)


def test_the_yield_strength_lies_below_the_tensile_strength():
    _, yielded = run("materials.yield")
    _, tensile = run("materials.tensile")
    assert 300 < items(yielded)["Yield Strength (MPa)"] < items(tensile)["Tensile Strength (MPa)"]


@pytest.mark.parametrize("op_id", ["peaks.find", "peaks.integrate", "peaks.fwhm", "peaks.fit"])
def test_the_spectrum_has_three_bands(op_id):
    _, result = run(op_id)
    assert table(result, "Peak") == [1, 2, 3]
    centers = table(result, "X" if op_id == "peaks.find" else "Center")
    assert centers == pytest.approx([450, 530, 620], abs=3)


def test_the_fft_shows_the_two_tones():
    _, result = run("signal.fft")
    freq, amp = np.array(table(result, "Frequency")), np.array(table(result, "Amplitude"))
    top = freq[np.argsort(amp)[-2:]]
    assert sorted(top) == pytest.approx([16, 40], abs=0.5)


def test_correlation_finds_the_pair_that_belongs_together():
    _, result = run("stats.corr")
    pairs = {(a, b): (c, p) for a, b, c, p in zip(*(table(result, k) for k in
                                                    ("Column A", "Column B", "Coefficient", "p-value")))}
    coefficient, p = pairs[("Temperature", "Pressure")]
    assert coefficient > 0.8 and p < 0.001
    for pair in (("Temperature", "Humidity"), ("Pressure", "Humidity")):
        assert abs(pairs[pair][0]) < 0.4 and pairs[pair][1] > 0.05


@pytest.mark.parametrize("op_id", ["stats.qtest", "stats.grubbs"])
def test_the_outlier_tests_catch_the_odd_value(op_id):
    _, result = run(op_id)
    assert table(result, "Result") == ["Outlier"]
    assert items(result)["Outlier Value"] == pytest.approx(13.6)


@pytest.mark.parametrize("op_id", ["stats.t1", "stats.t2", "stats.paired"])
def test_the_t_tests_see_the_difference(op_id):
    _, result = run(op_id)
    assert min(table(result, "p-value")) < 0.05


def test_normality_flags_only_the_skewed_column():
    _, result = run("stats.normality")
    normal = {}
    for column, answer in zip(table(result, "Column"), table(result, "Normal")):
        normal.setdefault(column, []).append(answer)
    assert set(normal["Shaft diameter"]) == {"Yes"} and "No" in normal["Repair time"]


def test_two_way_anova_has_replicates_in_every_cell():
    sample, result = run("stats.anova2")
    assert len(sample.chosen["y"].values) == 18
    assert all(np.isfinite(v) for v in table(result, "F Value")[:3])


def test_discrete_frequency_counts_each_grade():
    _, result = run("stats.discfreq")
    assert sorted(table(result, "Value")) == ["High", "Low", "Mid"] and sum(table(result, "Count")) == 80


def test_clusters_and_groups_are_found():
    _, kmeans = run("stats.kmeans")
    assert table(kmeans, "Size") == [15, 15, 15]
    _, lda = run("stats.lda")
    assert items(lda)["Accuracy"] > 0.9


def test_duplicate_x_has_repeated_x_values():
    _, result = run("reduce.dup")
    assert table(result, "Count") == [3.0] * 8


def test_global_fit_shares_one_decay_time():
    _, result = run("fit.global")
    shared = [v for p, s, v in zip(table(result, "Parameter"), table(result, "Shared"), table(result, "Value"))
              if p == "t1" and s == "Yes"]
    assert len(shared) == 2 and shared[0] == pytest.approx(3.0, rel=0.1)


def test_the_polygon_is_a_closed_loop_with_a_real_area():
    _, result = run("calc.polygon")
    assert items(result)["Area"] > 200


def test_acceleration_gives_a_physical_activation_energy():
    _, result = run("rel.alt")
    assert items(result, "Parameter", "Estimate")["Activation energy (eV)"] == pytest.approx(0.7, abs=0.15)


def test_the_fatigue_samples_have_both_failures_and_runouts():
    sample, result = run("rel.basquin")
    assert items(result, "Parameter", "Value")["Runouts"] > 0
    failed = samples.build(OPS["rel.logistic"]).chosen["f"].values
    assert 0 < failed.sum() < len(failed)


def test_the_life_data_has_censored_units():
    _, result = run("rel.weibull")
    assert items(result, "Statistic", "Result")["Censored"] > 0


def test_the_factorial_design_gives_a_clear_temperature_effect():
    _, result = run("doe.factorial")
    effects = dict(zip(table(result, "Term"), table(result, "Effect")))
    assert effects["Temperature"] == pytest.approx(12.0, abs=1.0)


def test_the_central_composite_optimum_lies_inside_the_design():
    _, result = run("doe.optimum")
    assert all(abs(v) <= 1.0 + 1e-9 for v in table(result, "Coded"))


def test_materials_range_is_where_the_stress_rises_from_a_tenth_to_two_fifths_of_its_peak():
    from xyplane.model import Column
    from xyplane.ui import analysis_samples
    strain = np.linspace(0, 12, 601)
    stress = np.minimum(2000 * strain, 350 + 10 * strain)
    chosen = {"x": Column("Strain", strain, role="X"), "y": Column("Stress", stress)}
    params = analysis_samples.mark_params(OPS["materials.modulus"], chosen)
    # 10 % and 40 % of the 470 peak, on the straight part that ends near 0.175: far inside the first 2 % of X.
    assert params["x1"] == pytest.approx(0.024, abs=0.02) and params["x2"] == pytest.approx(0.094, abs=0.02)
    assert params["x2"] < 0.175
    # Without a rising curve the share of the X range stays.
    flat = {"x": chosen["x"], "y": Column("Stress", np.zeros_like(strain))}
    assert analysis_samples.mark_params(OPS["materials.modulus"], flat)["x1"] == pytest.approx(0.24)
