"""The pictures of the analysis picker, drawn from results made by hand so no sample data is involved."""

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from xyplane.model import Column
from xyplane.ui import analysis_picker as ap, theme
from xyplane.ui.analysis_core import Curve, Result
from xyplane.ui.analysis_ops import OPS

SIZE = ap.PREVIEW_SIZE


@pytest.fixture(scope="module", autouse=True)
def _app():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


def count(pixmap, kind):
    """Pixels that are clearly red (the result) or clearly gray (the input)."""
    image = pixmap.toImage()
    n = 0
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            r, g, b = c.red(), c.green(), c.blue()
            if kind == "red" and r > 200 and g < 100 and b < 100:
                n += 1
            if kind == "gray" and abs(r - 0x9A) < 12 and abs(g - 0xA5) < 12 and abs(b - 0xB1) < 12:
                n += 1
    return n


def column(name, values):
    return Column(name, np.asarray(values, dtype=float))


X = np.linspace(0.0, 10.0, 60)


def test_graph_series_are_drawn_in_red_without_the_input():
    op = OPS["fit.linear"]
    chosen = {"x": column("X", X), "y": column("A", X)}
    result = Result([("T", X), ("V", X * X)], graph={"series": [{"x": "T", "y": "V", "kind": "line"}]})
    pixmap = ap.picture(op, chosen, result, SIZE)
    assert count(pixmap, "red") > 100
    assert count(pixmap, "gray") == 0


def test_graph_series_on_a_log_axis_drop_non_positive_values():
    op = OPS["fit.linear"]
    t = np.array([-1.0, 1.0, 10.0, 100.0])
    result = Result([("T", t), ("V", t)], graph={"x_scale": "log10", "y_scale": "log10",
                                                 "series": [{"x": "T", "y": "V", "kind": "scatter"}]})
    assert count(ap.picture(op, {}, result, SIZE), "red") > 20


def test_show_columns_come_before_the_first_ones():
    result = Result([("A", ["x", "y"]), ("B", ["u", "v"]), ("C", ["p", "q"]), ("Wanted", [0.5, 0.25]),
                     ("Row", [1.0, 2.0])])
    assert [name for name, _ in ap._ordered_columns(result, ())] == ["A", "B", "C", "Wanted", "Row"]
    assert [name for name, _ in ap._ordered_columns(result, ("Wanted",))] == ["Wanted", "A", "B", "C", "Row"]
    assert [name for name, _ in ap._ordered_columns(result, ("Row", "Wanted"))] == ["Row", "Wanted", "A", "B", "C"]


def test_two_table_columns_are_drawn_as_a_curve():
    op = OPS["signal.fft"]
    f = np.linspace(0, 5, 80)
    result = Result([("Index", np.arange(80.0)), ("Frequency", f), ("Amplitude", np.exp(-(f - 2) ** 2))])
    pixmap = ap.picture(op, {}, result, SIZE, show=("Frequency", "Amplitude"))
    assert count(pixmap, "red") > 100
    # Without `show` the same result is a grid of text.
    assert count(ap.picture(op, {}, result, SIZE), "red") == 0


def test_a_short_table_pair_marks_points_on_the_input():
    op = OPS["peaks.find"]
    chosen = {"x": column("X", X), "y": column("A", np.sin(X))}
    result = Result([("X", [1.5, 4.7, 8.0]), ("Height", [1.0, 0.0, 0.9])])
    pixmap = ap.picture(op, chosen, result, SIZE, show=("X", "Height"))
    assert count(pixmap, "red") > 30
    assert count(pixmap, "gray") > 100


def test_every_input_key_is_drawn_in_gray():
    op = OPS["signal.conv"]
    chosen = {"sig": column("S", np.sin(X)), "resp": column("R", np.cos(X))}
    result = Result(curves=[Curve("Out", np.sin(X) * 0.9)])
    pixmap = ap.picture(op, chosen, result, SIZE)
    assert count(pixmap, "gray") > 100
    assert count(pixmap, "red") > 100


def test_a_result_on_other_axes_is_drawn_alone():
    op = OPS["fit.linear"]
    chosen = {"x": column("X", X), "y": column("A", X)}
    elsewhere = Result(curves=[Curve("F", X * 0.01, x=X + 500.0)])
    assert count(ap.picture(op, chosen, elsewhere, SIZE), "gray") == 0
    far_scale = Result(curves=[Curve("F", X * 100.0, x=X)])
    assert count(ap.picture(op, chosen, far_scale, SIZE), "gray") == 0
    same = Result(curves=[Curve("F", X + 1.5, x=X)])
    assert count(ap.picture(op, chosen, same, SIZE), "gray") > 10


def test_a_curve_made_for_no_graph_is_still_drawn_when_it_is_the_only_one():
    op = OPS["fit.linear"]
    result = Result(curves=[Curve("F", X, x=X, plot=False)])
    assert count(ap.picture(op, {}, result, SIZE), "red") > 100


def test_a_failed_calculation_is_a_plain_frame_without_red():
    op = OPS["fit.linear"]
    chosen = {"x": column("X", X), "y": column("A", np.random.default_rng(1).normal(size=X.size))}
    pixmap = ap.picture(op, chosen, None, SIZE)
    assert count(pixmap, "red") == 0
    assert count(pixmap, "gray") == 0


def test_a_make_analysis_shows_its_design_points():
    makes = [op_id for op_id, op in OPS.items() if op.make is not None]
    assert sorted(makes) == ["doe.bbd", "doe.ccd", "doe.frac", "doe.full", "doe.taguchi"]
    for op_id in makes:
        assert count(ap.picture(OPS[op_id], {}, None, SIZE), "red") > 30, op_id


def test_a_design_picture_names_its_factors_and_follows_the_given_settings():
    op = OPS["doe.full"]
    plot = ap._design_plot(op)
    assert plot[0] == ["Temperature", "Pressure", "Time"]
    assert len(plot[1][0]) == 18
    assert ap.design_note(op) == "18 runs. Temperature is across, Pressure is up. Time is the marker."
    own = {"factors": 2, "names": "Dose, Age", "levels": "1/2, 10/20/30"}
    assert ap._design_plot(op, own)[0] == ["Dose", "Age"]
    assert ap.design_note(op, own) == "6 runs. Dose is across, Age is up."
    assert ap.picture(op, {}, None, SIZE).toImage() != ap.picture(op, {}, None, SIZE, params=own).toImage()
    assert ap.design_note(op, {"factors": 3, "names": "A, A, B"}) == "This design cannot be made with these settings."


def test_an_example_design_is_more_than_its_corners():
    op = OPS["doe.ccd"]
    runs = {tuple(pair) for pair in zip(*ap._design_plot(op)[1])}
    assert len(runs) == 9


def test_area_results_are_filled():
    op = OPS["calc.integrate"]
    chosen = {"x": column("X", X), "y": column("A", np.sin(X) + 1.5)}
    result = Result([("Item", ["Area", "X1", "X2"]), ("Value", [3.0, 2.0, 6.0])])
    plain = Result([("Item", ["Area"]), ("Value", [3.0])])
    assert count(ap.picture(op, chosen, result, SIZE), "red") > 3 * count(ap.picture(op, chosen, plain, SIZE), "red")


def test_nan_cells_are_blank_and_numbers_have_four_significant_digits():
    assert ap._cell(float("nan")) == ""
    assert ap._cell(0.123456789) == "0.1235"


def test_a_histogram_draws_bars_even_when_the_input_has_row_numbers():
    op = OPS["stats.freq"]
    chosen = {"y": column("D", np.full(300, 24.9))}
    centers = np.linspace(24.8, 25.0, 8)
    result = Result([("Bin Center", centers), ("Count", [1, 6, 45, 117, 90, 30, 8, 3])])
    pixmap = ap.picture(op, chosen, result, SIZE, show=("Bin Center", "Count"))
    assert count(pixmap, "red") > 2000
    assert count(pixmap, "gray") == 0


def test_peaks_are_marked_on_the_input_and_the_index_column_is_no_axis():
    op = OPS["peaks.find"]
    chosen = {"x": column("X", X), "y": column("A", np.sin(X))}
    result = Result([("Peak", [1.0, 2.0, 3.0]), ("X", [1.5, 4.7, 8.0]), ("Height", [1.0, 0.0, 0.9]),
                     ("Row", [9.0, 28.0, 48.0])])
    pixmap = ap.picture(op, chosen, result, SIZE, show=("Peak", "X", "Height", "Row"))
    assert count(pixmap, "gray") > 100
    assert 30 < count(pixmap, "red") < 400


def test_the_highest_point_of_a_tensile_curve_is_marked():
    op = OPS["materials.tensile"]
    strain = np.linspace(0, 12, 80)
    chosen = {"x": column("Strain", strain), "y": column("Stress", 400 - (strain - 8) ** 2)}
    result = Result([("Item", ["Tensile Strength (MPa)", "Strain at Tensile Strength (X units)"]),
                     ("Value", [400.0, 8.0])])
    pixmap = ap.picture(op, chosen, result, SIZE, show=("Item", "Value"))
    assert count(pixmap, "gray") > 100
    assert 8 < count(pixmap, "red") < 100


def test_a_polygon_is_a_closed_filled_outline():
    op = OPS["calc.polygon"]
    t = np.linspace(0, 2 * np.pi, 60, endpoint=False)
    chosen = {"x": column("X", np.cos(t)), "y": column("Y", np.sin(t))}
    result = Result([("Item", ["Area", "Points"]), ("Value", [3.1, 60.0])])
    pixmap = ap.picture(op, chosen, result, SIZE, show=("Item", "Value"))
    image = pixmap.toImage()
    centre = image.pixelColor(image.width() // 2, image.height() // 2)
    assert centre.red() > 240 and centre.green() < 245 and centre.blue() < 245


def test_row_number_curves_give_way_to_the_show_table():
    op = OPS["fit.multi"]
    chosen = {"y": column("Y", X), "xs": [column("T", X), column("P", X)]}
    result = Result([("Parameter", ["a", "b"]), ("Value", [1.0, 2.0])],
                    [Curve("Fit", X * 1.1, plot=False), Curve("Resid", X * 0.1, plot=False)])
    assert count(ap.picture(op, chosen, result, SIZE, show=("Parameter", "Value")), "red") == 0
    # Without a table to show the curves are still the picture.
    assert count(ap.picture(op, chosen, result, SIZE), "red") > 100


def test_a_grid_of_three_columns_is_a_heat_map():
    op = OPS["doe.surface"]
    gx, gy = np.meshgrid(np.linspace(0, 1, 8), np.linspace(0, 1, 8))
    result = Result([("Grid A", gx.ravel()), ("Grid B", gy.ravel()), ("Predicted", (gx + gy).ravel())])
    pixmap = ap.picture(op, {}, result, SIZE, show=("Grid A", "Grid B", "Predicted"))
    assert count(pixmap, "red") > 100
    image = pixmap.toImage()
    colors = {image.pixelColor(x, y).name() for x in range(0, image.width(), 6) for y in range(0, image.height(), 6)}
    assert len(colors) > 6
    # A curve with a second value is not a grid.
    f = np.linspace(0, 5, 40)
    curve = Result([("T", f), ("Real", np.sin(f)), ("Amp", np.cos(f))])
    assert ap._heat_sets([(n, v) for n, v in curve.tables]) is None


def test_points_of_the_input_stay_visible_under_a_fit():
    op = OPS["fit.linear"]
    chosen = {"x": column("X", X[:30]), "y": column("A", X[:30] + np.sin(X[:30] * 7))}
    result = Result(curves=[Curve("F", X[:30], x=X[:30])])
    assert count(ap.picture(op, chosen, result, SIZE), "gray") > 30


def test_zoom_window_is_a_close_up_of_a_result_on_a_sliver_of_the_input():
    x = np.linspace(0, 12, 200)
    inputs = [(x, np.minimum(200 * x, 350 + 5 * x), "input")]
    fit = np.linspace(0.03, 0.14, 20)
    x0, x1, y0, y1 = ap.zoom_window(inputs, [(fit, 200 * fit, "line")])
    # It starts where the curve starts and reaches past the fit, far short of the whole curve.
    assert x0 == 0 and 0.14 < x1 < 0.5 and y0 < 0 < 200 * 0.14 < y1 < 400
    wide = np.linspace(1, 6, 20)
    assert ap.zoom_window(inputs, [(wide, 200 * wide, "line")]) is None


def test_modulus_and_yield_pictures_carry_a_close_up_and_the_yield_point():
    from xyplane.ui import analysis_samples
    from PySide6.QtGui import QColor
    a = QColor(theme.ACCENT)

    def accent(c):
        return abs(c.red() - a.red()) + abs(c.green() - a.green()) + abs(c.blue() - a.blue()) < 40

    for op_id in ("materials.modulus", "materials.yield"):
        op = OPS[op_id]
        sample = analysis_samples.build(op)
        result = ap.calculate(sample.project, op, sample.chosen, sample.params)
        window = ap.picture_zoom(op, sample.chosen, result, SIZE, sample.show)
        assert window is not None and window[1] < 1.0
        image = ap.picture(op, sample.chosen, result, SIZE, sample.show).toImage()
        edges = sum(1 for x in range(SIZE.width()) for y in range(0, SIZE.height(), 3)
                    if accent(image.pixelColor(x, y)))
        # The two sides of the close-up frame, one pixel in every third row.
        assert edges >= 80
        # Too small for a close-up.
        assert ap.picture_zoom(op, sample.chosen, result, ap.THUMB_SIZE, sample.show) is None
    dot = ap._yield_dot(result)
    assert dot and dot[0][2] == "dots" and dot[0][1][0] == pytest.approx(350.9, abs=0.1)
