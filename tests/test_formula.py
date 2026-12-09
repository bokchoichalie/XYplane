import numpy as np
import pytest

from xyplane.formula import FormulaError, evaluate, recalculate, references
from xyplane.model import Column, Sheet

NAN = np.nan


def sheet():
    return Sheet("S", [
        Column("A", [1.0, 2.0, 3.0, 4.0], role="X"),
        Column("B", [10.0, 20.0, 30.0, 40.0], long_name="Stress", unit="MPa"),
        Column("C", [2.0, 4.0]),
        Column("T", ["a", "b"], role="Label"),
    ])


def run(text, s=None):
    return evaluate(text, s or sheet())


def test_arithmetic():
    np.testing.assert_array_equal(run("A * 2 + 1"), [3, 5, 7, 9])
    np.testing.assert_array_equal(run("B / A - A % 2"), [9, 10, 9, 10])
    np.testing.assert_array_equal(run("-A ** 2"), [-1, -4, -9, -16])


def test_caret_is_power_with_power_precedence():
    np.testing.assert_array_equal(run("A^2 + 1"), [2, 5, 10, 17])


def test_functions_and_constants():
    np.testing.assert_allclose(run("sin(A * pi / 2)"), [1, 0, -1, 0], atol=1e-12)
    np.testing.assert_allclose(run("log10(B)"), np.log10([10, 20, 30, 40]))
    np.testing.assert_array_equal(run("round(B / 3, 1)"), [3.3, 6.7, 10.0, 13.3])
    np.testing.assert_allclose(run("atan2(A, A)"), np.full(4, np.pi / 4))


def test_aggregates_broadcast():
    np.testing.assert_allclose(run("(B - mean(B)) / std(B)"), (np.array([10, 20, 30, 40]) - 25) / np.std([10, 20, 30, 40], ddof=1))
    np.testing.assert_array_equal(run("max(A) - min(A) + sum(A) + median(A)"), np.full(4, 15.5))


def test_where_and_comparisons():
    np.testing.assert_array_equal(run("where(A > 2, A, 0)"), [0, 0, 3, 4])
    np.testing.assert_array_equal(run("where(1 < A <= 3, 1, 0)"), [0, 1, 1, 0])
    np.testing.assert_array_equal(run("where(A < 2 or A == 4, 1, 0)"), [1, 0, 0, 1])
    np.testing.assert_array_equal(run("where(not A > 2, 1, 0)"), [1, 1, 0, 0])


def test_row_number_starts_at_one():
    np.testing.assert_array_equal(run("i * 0.5"), [0.5, 1, 1.5, 2])


def test_braced_long_name_then_short_name():
    np.testing.assert_array_equal(run("{Stress} / 10"), [1, 2, 3, 4])
    np.testing.assert_array_equal(run("{ A } + 0"), [1, 2, 3, 4])
    with pytest.raises(FormulaError, match="unknown column"):
        run("{Strain}")


def test_short_column_padded_with_nan():
    np.testing.assert_array_equal(run("C + A"), [3, 6, NAN, NAN])
    np.testing.assert_array_equal(run("C * 2"), [4, 8])


def test_constant_formula_uses_sheet_length():
    np.testing.assert_array_equal(run("7"), np.full(4, 7.0))
    np.testing.assert_array_equal(evaluate("1", Sheet("E")), [])


def test_invalid_math_gives_nan_or_inf():
    np.testing.assert_array_equal(run("log(A - 1)"), [-np.inf, 0, np.log(2), np.log(3)])
    np.testing.assert_array_equal(run("sqrt(A - 3)"), [NAN, NAN, 0, 1])
    np.testing.assert_array_equal(run("(A - 2) / (A - 2)"), [1, NAN, 1, 1])
    assert np.isinf(run("9**9**9")).all()


def test_column_name_wins_over_row_number():
    s = Sheet("S", [Column("i", [5.0, 6.0]), Column("V", [1.0, 2.0])])
    np.testing.assert_array_equal(evaluate("i * V", s), [5, 12])


def test_function_name_is_not_a_column_reference():
    s = Sheet("S", [Column("sin", [1.0, 2.0]), Column("A", [0.0, 0.0])])
    assert [c.name for c in references("sin(A)", s)] == ["A"]


@pytest.mark.parametrize("text", [
    "A.__class__", "'abc'", "lambda: 1", "[1, 2]", "A[0]", "__import__('os')",
    "sin(x=A)", "open(A)", "A if A else B", "True", "A // 2", "A & B", "(A := 1)",
])
def test_rejected(text):
    with pytest.raises(FormulaError):
        run(text)


def test_wrong_argument_count_does_not_touch_other_columns():
    s = sheet()
    with pytest.raises(FormulaError, match="argument"):
        evaluate("sin(A, B)", s)
    np.testing.assert_array_equal(s.columns[1].values, [10, 20, 30, 40])


def test_errors():
    with pytest.raises(FormulaError, match="unknown name"):
        run("Q + 1")
    with pytest.raises(FormulaError, match="text"):
        run("T + 1")
    with pytest.raises(FormulaError, match="syntax"):
        run("A +")
    with pytest.raises(FormulaError, match="empty"):
        run("  ")
    s = Sheet("S", [Column("A", [1.0]), Column("A", [2.0])])
    with pytest.raises(FormulaError, match="ambiguous"):
        evaluate("A", s)


def test_self_reference():
    s = sheet()
    with pytest.raises(FormulaError, match="own column"):
        evaluate("A + 1", s, target=s.columns[0])


def test_target_length_ignored_for_constant_formula():
    s = Sheet("S", [Column("A", [1.0, 2.0]), Column("F", np.zeros(9), formula="3")])
    assert recalculate(s) == {}
    np.testing.assert_array_equal(s.columns[1].values, [3, 3])


def test_recalculate_follows_dependencies():
    s = Sheet("S", [
        Column("D", formula="E + 1"),
        Column("E", formula="A * 10"),
        Column("A", [1.0, 2.0]),
    ])
    assert recalculate(s) == {}
    np.testing.assert_array_equal(s.columns[0].values, [11, 21])
    np.testing.assert_array_equal(s.columns[1].values, [10, 20])


def test_recalculate_reports_cycles_and_dependents():
    s = Sheet("S", [
        Column("P", [1.0], formula="Q + 1"),
        Column("Q", [1.0], formula="P + 1"),
        Column("R", [5.0], formula="P * 2"),
        Column("Bad", [7.0], formula="nope"),
        Column("Ok", formula="1 + 1"),
    ])
    errors = recalculate(s)
    ids = {c.name: c.id for c in s.columns}
    assert errors[ids["P"]] == errors[ids["Q"]] == "circular reference"
    assert errors[ids["R"]] == "column P has an error"
    assert "unknown name" in errors[ids["Bad"]]
    assert ids["Ok"] not in errors
    np.testing.assert_array_equal(s.columns[2].values, [5])
    np.testing.assert_array_equal(s.columns[3].values, [7])
