import numpy as np
import pytest

from xyplane.calc import userfunc


def test_user_model_evaluates_expression():
    m = userfunc.user_model({"user": {"expr": "a*exp(-x/b)+c^2", "params": ["a", "b", "c"], "init": [1, 2, 3]}})
    x = np.linspace(0, 4, 5)
    assert np.allclose(m["f"](x, 2.0, 1.5, 0.5), 2.0 * np.exp(-x / 1.5) + 0.25)
    assert m["p"] == ["a", "b", "c"] and m["init"](x, x) == [1.0, 2.0, 3.0]


def test_constants_and_derived_values():
    cfg = {"user": {"expr": "a*x+k", "params": ["a"], "constants": {"k": 3}, "derived": [{"name": "d", "expr": "a*2+k"}]}}
    assert np.allclose(userfunc.user_model(cfg)["f"]([1.0, 2.0], 2.0), [5.0, 7.0])
    assert userfunc.derived_values(cfg, [2.0]) == [{"name": "d", "value": 7.0}]


def test_log_is_natural_log_and_log10_is_base_ten():
    x = np.array([1.0, 10.0, 100.0])
    m = userfunc.user_model({"user": {"expr": "a*log(x)", "params": ["a"]}})
    assert np.allclose(m["f"](x, 2.0), 2.0 * np.log(x))
    m = userfunc.user_model({"user": {"expr": "a*log10(x)+ln(x)", "params": ["a"]}})
    assert np.allclose(m["f"](x, 2.0), 2.0 * np.log10(x) + np.log(x))


@pytest.mark.parametrize("expr", ["__import__('os')", "a*y", "a", "a*x**2.0.0", "sin(x, 2)", "x.real"])
def test_rejects_unsafe_or_invalid(expr):
    with pytest.raises(userfunc.UserFuncError):
        userfunc.compile_func(expr, ["a"])
