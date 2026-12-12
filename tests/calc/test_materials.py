import numpy as np
import pytest

from xyplane.calc import materials


def test_fit_gives_200_gpa_for_the_reference_points():
    strain = np.array([0.0005, 0.0010, 0.0015])
    stress = np.array([100e6, 200e6, 300e6])
    r = materials.modulus_fit(strain, stress, 0.0005, 0.0015)
    assert r["modulus"] == pytest.approx(200e9)
    assert r["intercept"] == pytest.approx(0.0, abs=1e-3) and r["r2"] == pytest.approx(1.0) and r["n"] == 3


def test_fit_uses_only_the_points_in_the_range():
    strain = np.linspace(0, 0.004, 9)
    # Elastic up to 0.002, then a much flatter line.
    stress = np.where(strain <= 0.002, 200e9 * strain, 400e6 + 10e9 * (strain - 0.002))
    r = materials.modulus_fit(strain, stress, 0.0005, 0.0015)
    assert r["modulus"] == pytest.approx(200e9) and r["n"] == 3


def test_fit_matches_numpy_on_noisy_data():
    rng = np.random.default_rng(3)
    strain = np.linspace(0, 0.002, 41)
    stress = 70e9 * strain + 5e6 + rng.normal(0, 2e6, strain.size)
    r = materials.modulus_fit(strain, stress, 0.0002, 0.0018)
    inside = (strain >= 0.0002) & (strain <= 0.0018)
    slope, intercept = np.polyfit(strain[inside], stress[inside], 1)
    assert r["modulus"] == pytest.approx(slope) and r["intercept"] == pytest.approx(intercept)
    assert 0 < r["se"] < 0.05 * slope and 0.9 < r["r2"] < 1


def test_fit_through_the_origin():
    strain = np.array([0.001, 0.002, 0.003])
    stress = np.array([210e6, 400e6, 600e6])
    r = materials.modulus_fit(strain, stress, 0.001, 0.003, through_origin=True)
    assert r["modulus"] == pytest.approx(np.dot(strain, stress) / np.dot(strain, strain))
    assert r["intercept"] == 0.0


def test_chord_reads_the_curve_between_two_strains():
    strain = np.array([0.0, 0.001, 0.002, 0.004])
    stress = np.array([0.0, 200e6, 300e6, 400e6])
    # 0.1 % lies on a point; 0.3 % is between 300 and 400 MPa.
    r = materials.modulus_chord(strain, stress, 0.001, 0.003)
    assert r["modulus"] == pytest.approx((350e6 - 200e6) / 0.002)
    assert np.isnan(r["r2"]) and r["n"] == 2


def test_tangent_is_the_local_slope():
    strain = np.linspace(0, 0.01, 101)
    stress = 1e12 * strain - 5e13 * strain ** 2
    r = materials.modulus_tangent(strain, stress, 0.002, points=5)
    # The slope of a parabola over a symmetric window is the derivative at the middle.
    assert r["modulus"] == pytest.approx(1e12 - 1e14 * 0.002)
    assert r["start"] == pytest.approx(0.0018) and r["end"] == pytest.approx(0.0022)


def test_the_part_after_the_peak_is_not_used():
    strain = np.array([0.0, 0.001, 0.002, 0.003, 0.004])
    stress = np.array([0.0, 200e6, 400e6, 300e6, 100e6])
    with pytest.raises(ValueError, match="rising part"):
        materials.modulus_chord(strain, stress, 0.001, 0.0035)
    assert materials.modulus_fit(strain, stress, 0.0, 0.004)["n"] == 3


@pytest.mark.parametrize("call, message", [
    (lambda s, t: materials.modulus_fit(s, t, 0.002, 0.001), "below its end"),
    (lambda s, t: materials.modulus_fit(s, t, 0.00051, 0.00059), "fewer than 2"),
    (lambda s, t: materials.modulus_tangent(s, t, 0.001, points=9), "fewer than 9"),
    (lambda s, t: materials.modulus_tangent(s, t, 0.5), "within the rising part"),
])
def test_bad_ranges_are_refused(call, message):
    strain = np.array([0.0, 0.0005, 0.001, 0.0015, 0.002])
    stress = strain * 200e9
    with pytest.raises(ValueError, match=message):
        call(strain, stress)


def test_missing_values_are_skipped_and_falling_strain_is_refused():
    strain = np.array([0.0, np.nan, 0.001, 0.002])
    stress = np.array([0.0, 50e6, 200e6, 400e6])
    assert materials.modulus_fit(strain, stress, 0.0, 0.002)["n"] == 3
    with pytest.raises(ValueError, match="must increase"):
        materials.modulus_fit([0.0, 0.002, 0.001, 0.003], [0.0, 100.0, 200.0, 300.0], 0.0, 0.003)


# Elastic to 0.2 % at 400 MPa (200 GPa), then hardening at 10 GPa.
BILINEAR_STRAIN = np.linspace(0, 0.01, 1001)
BILINEAR_STRESS = np.where(BILINEAR_STRAIN <= 0.002, 200e9 * BILINEAR_STRAIN, 400e6 + 10e9 * (BILINEAR_STRAIN - 0.002))


def test_offset_yield_meets_the_moved_line():
    r = materials.offset_yield(BILINEAR_STRAIN, BILINEAR_STRESS, 0.0005, 0.0015)
    # 200e9 (e - 0.002) = 400e6 + 10e9 (e - 0.002) gives e - 0.002 = 400e6 / 190e9.
    e = 0.002 + 400e6 / 190e9
    assert r["strain"] == pytest.approx(e, rel=1e-6)
    assert r["stress"] == pytest.approx(400e6 + 10e9 * (e - 0.002), rel=1e-6)
    assert r["modulus"] == pytest.approx(200e9) and r["offset"] == 0.002


def test_offset_yield_follows_the_offset_and_the_intercept():
    shifted = BILINEAR_STRESS + 20e6
    r = materials.offset_yield(BILINEAR_STRAIN, shifted, 0.0005, 0.0015, offset=0.001)
    e = 0.002 + (400e6 - 200e9 * 0.001) / 190e9
    assert r["intercept"] == pytest.approx(20e6, rel=1e-6)
    assert r["strain"] == pytest.approx(e, rel=1e-6)


def test_offset_yield_is_refused_when_the_line_never_meets_the_curve():
    strain = np.linspace(0, 0.003, 31)
    with pytest.raises(ValueError, match="does not meet"):
        materials.offset_yield(strain, 200e9 * strain, 0.0005, 0.0015)
    with pytest.raises(ValueError, match="above zero"):
        materials.offset_yield(BILINEAR_STRAIN, BILINEAR_STRESS, 0.0005, 0.0015, offset=0.0)


def test_tensile_strength_and_break():
    strain = np.array([0.0, 0.01, 0.05, 0.10, np.nan, 0.15])
    stress = np.array([0.0, 300e6, 450e6, 400e6, 500e6, 350e6])
    r = materials.tensile_strength(strain, stress)
    assert (r["stress"], r["strain"]) == (450e6, 0.05)
    assert (r["break_strain"], r["break_stress"]) == (0.15, 350e6)


def test_toughness_is_the_area_under_the_whole_curve():
    strain = np.array([0.0, 0.002, 0.10, 0.20])
    stress = np.array([0.0, 400e6, 400e6, 300e6])
    r = materials.toughness(strain, stress)
    area = 0.5 * 0.002 * 400e6 + 0.098 * 400e6 + 0.1 * 350e6
    assert r["toughness"] == pytest.approx(area) and r["break_strain"] == 0.20
    with pytest.raises(ValueError, match="must not fall"):
        materials.toughness([0.0, 0.2, 0.1], [0.0, 1.0, 2.0])
