import math

import numpy as np
import pytest

from xyplane.calc import stats
from xyplane.calc.stats import bin_auto, discfreq, dist_calc, freq2d, median_ci


def near(a, b, tol=1e-9):
    return a is not None and b is not None and abs(a - b) <= tol * max(1, abs(b))


G12 = [2.1, 2.3, 2.2, 2.4, 2.25, 3.9, 2.15, 2.35, 2.6, 1.9, 2.05, 2.45]
T = ["a", "b", "a", "c", "b", "a", None, "B", "a"]


def test_discfreq():
    assert discfreq(T) == [("a", 4), ("b", 3), ("c", 1)]
    assert discfreq([1, 2, 2, 3, 3, 3, 5, 0.5, 2]) == [(2, 3), (3, 3), (0.5, 1), (1, 1), (5, 1)]
    assert discfreq(T, True, False, "vasc") == [("", 1), ("B", 1), ("a", 4), ("b", 2), ("c", 1)]


X = [0.5, 1.2, 2.7, 3.3, 4.9, 5.0, 1.1, 2.2, 3.9, 4.4]
Y = [10, 12, 15, 11, 19, 20, 13, 14, 18, 16]


def test_bin_auto_and_freq2d():
    xb, yb = bin_auto(X), bin_auto(Y)
    assert xb == (0.0, 1.0, 6) and yb == (8, 2, 7)
    cnt = freq2d(X, Y, xb, yb)
    assert [r[1] for r in cnt] == [1, 0, 0, 1, 0, 0] and [r[6] for r in cnt] == [0, 0, 0, 0, 0, 1] and [r[5] for r in cnt] == [0, 0, 0, 1, 1, 0]
    assert freq2d(X, Y, xb, yb, "freq")[1][2] == 20
    mean = freq2d(X, Y, (0, 2, 3), (10, 5, 2), "mean")
    assert near(mean[0][0], 11.6666666666667) and mean[0][1] is None and mean[1] == [12.5, 16.5] and mean[2] == [None, 17.5]


def test_bin_auto_22_cases():
    auto = [([0.03, 0.2, 0.5, 0.97], -0.5, 0.5, 4), ([0, 1.5, 7.3], -4, 4, 3), ([1, 13], -14.4, 14.4, 2), ([3.0, 3.1, 3.4], 2.8, 0.2, 4), ([-2, 5, 17], -10, 10, 3),
            ([i / 10 for i in range(1, 31)], 0, 0.5, 7), ([12, 47, 88, 102, 150], 0, 50, 4), ([0.001, 0.0042], 0, 0.00384, 2)]
    for r, st in ((6, 3), (12, 7), (16, 9), (5, 3), (14, 8), (7, 4), (18, 10)):
        auto.append(([round(v + 0.013, 4) for v in (0, r / 3, 2 * r / 3, r)], -st, st, 4 if r == 6 else 3))
    for n_, a0, st, nb in ((6, 2, 2, 4), (17, 2, 2, 7), (64, 0, 5, 6), (65, 0, 5, 7), (9, 2, 2, 5)):
        auto.append(([round(math.sqrt(i) * 3.7 + 0.011, 4) for i in range(1, n_ + 1)], a0, st, nb))
    bad = [(d[:3], bin_auto(d)) for d, a0, st, nb in auto if not (near(bin_auto(d)[0], a0) and near(bin_auto(d)[1], st) and bin_auto(d)[2] == nb)]
    assert not bad, bad


def test_median_ci():
    lo, hi = median_ci(G12)
    assert near(lo, 2.11315592203898) and near(hi, 2.43684407796102)


DIST_VALUES = [("normal", (0.5, 2), 1.3, "pdf", 0.184135070151662), ("lognormal", (0.2, 0.5), 1.3, "pdf", 0.609001699840054),
               ("lognormal", (0.2, 0.5), 1.3, "cdf", 0.549630764529721), ("exponential", (2,), 1.3, "pdf", 0.148547156428668),
               ("exponential", (2,), 1.3, "cdf", 0.925726421785666), ("gamma", (2, 1.5), 1.3, "pdf", 0.242869111049461),
               ("gamma", (2, 1.5), 1.3, "cdf", 0.215345948917127), ("beta", (2, 3), 0.3, "cdf", 0.3483),
               ("weibull", (2, 1.5), 1.3, "cdf", 0.407880468782734), ("rayleigh", (2,), 1.3, "cdf", 0.190428351332113),
               ("binomial", (10, 0.4), 3, "pdf", 0.214990848), ("binomial", (10, 0.4), 3, "cdf", 0.382280601592232),
               ("t", (5,), 1.3, "cdf", 0.874849682914661), ("chi2", (3,), 1.3, "cdf", 0.270866923728752),
               ("f", (3, 7), 1.3, "cdf", 0.652502853608935), ("poisson", (2.5,), 3, "pdf", 0.213763017249736)]
DIST_INVERSE = [("normal", (0, 1), -0.524400512708041), ("lognormal", (0.2, 0.5), 0.939694688115593), ("exponential", (2,), 0.178337471969366),
                ("gamma", (2, 1.5), 1.64602381605524), ("beta", (2, 3), 0.272383942075105), ("weibull", (2, 1.5), 1.00587742983144),
                ("t", (5,), -0.559429644469361), ("chi2", (3,), 1.42365224303528), ("f", (3, 7), 0.490297106744788)]


@pytest.mark.parametrize("kind,par,x,key,val", DIST_VALUES)
def test_dist_calc(kind, par, x, key, val):
    assert near(dist_calc(kind, par, x)[key], val, 1e-9)


@pytest.mark.parametrize("kind,par,val", DIST_INVERSE)
def test_dist_calc_inverse(kind, par, val):
    assert near(dist_calc(kind, par, p=0.3)["inv"], val, 1e-9)


def test_normalize_range():
    assert list(stats.normalize([0.5, 1.5, 2.5, 3.5, 4.5], "range")) == [0, 0.25, 0.5, 0.75, 1]
    assert stats.NORM_METHODS[0][0] == "range"
    assert stats.DEFAULT_ROW == ["mean", "sd"]
