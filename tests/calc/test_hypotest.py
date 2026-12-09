import math

import numpy as np
from scipy import stats as sps

from xyplane.calc.hypotest import grubbs, normality, qtest, two_way_anova


def near(a, b, tol=1e-9):
    return a is not None and b is not None and abs(a - b) <= tol * max(1, abs(b))


A = [2.1, 2.3, 2.2, 2.4, 2.25, 3.9, 2.15, 2.35]
B = [5.1, 4.9, 5.0, 5.3, 4.2, 5.05, 5.15]
G12 = [2.1, 2.3, 2.2, 2.4, 2.25, 3.9, 2.15, 2.35, 2.6, 1.9, 2.05, 2.45]


def test_grubbs():
    g = grubbs(A, 0.05)
    assert g["ox"] == 3.9 and g["index"] == 6 and near(g["stat"], 2.43929418287658) and near(g["crit"], 2.12664508719547) and near(g["p"], 5.8786523045549E-05) and g["sig"]
    g = grubbs(B, 0.01)
    assert g["index"] == 5 and near(g["stat"], 2.1243949624194) and near(g["crit"], 2.13910598942647) and near(g["p"], 0.0130612824977433) and not g["sig"]
    g = grubbs(G12)
    assert (near(g["stat"], 2.9505015606604) and near(g["crit"], 2.41155951843165) and near(g["p"], 0.000149498233807356)
            and near(g["lo"], 1.15127500684613) and near(g["hi"], 3.62372499315387) and near(g["sem"], 0.147982006481951))


def test_qtest():
    q = qtest(A)
    assert q["index"] == 6 and near(q["stat"], 0.833333333333333) and q["crit"] == 0.526 and q["sig"]
    q = qtest(B, 0.1)
    assert q["ox"] == 4.2 and near(q["stat"], 0.636363636363637) and q["crit"] == 0.507 and q["sig"]
    qa = [1.0, 1.9, 3.2, 4.1, 5.3, 6.2, 7.0, 8.4, 9.1, 13.5]
    crit = [qtest(qa[:n], a)["crit"] for n in range(3, 11) for a in (0.1, 0.05, 0.01)]
    assert crit == [0.941, 0.97, 0.994, 0.765, 0.829, 0.926, 0.642, 0.71, 0.821, 0.56, 0.625, 0.74, 0.507, 0.568, 0.68, 0.468, 0.526, 0.634,
                    0.437, 0.493, 0.598, 0.412, 0.466, 0.568]


def _balanced():
    rng = np.random.default_rng(3)
    la, lb, r_ = 3, 2, 4
    fa = np.repeat(np.arange(la), lb * r_)
    fb = np.tile(np.repeat(np.arange(lb), r_), la)
    y = 10 + fa * 1.5 + fb * 0.8 + (fa * fb) * 0.6 + rng.normal(0, 1, fa.size)
    return la, lb, r_, fa, fb, y


def test_two_way_anova_balanced():
    la, lb, r_, fa, fb, y = _balanced()
    j = two_way_anova(list(y), list(fa.astype(float)), list(fb.astype(float)))
    gm = y.mean()
    ssa = lb * r_ * sum((y[fa == i].mean() - gm) ** 2 for i in range(la))
    ssb = la * r_ * sum((y[fb == k].mean() - gm) ** 2 for k in range(lb))
    cm = np.array([[y[(fa == i) & (fb == k)].mean() for k in range(lb)] for i in range(la)])
    sse = sum(((y[(fa == i) & (fb == k)] - cm[i, k]) ** 2).sum() for i in range(la) for k in range(lb))
    ssab = ((y - gm) ** 2).sum() - ssa - ssb - sse
    t = {r["source"]: r for r in j["table"]}
    assert near(t["A"]["ss"], ssa) and near(t["B"]["ss"], ssb) and near(t["A * B"]["ss"], ssab) and near(t["Error"]["ss"], sse)
    assert t["Error"]["df"] == la * lb * (r_ - 1) and t["A * B"]["df"] == 2
    mse = sse / t["Error"]["df"]
    bf = j["compare"]["A"]["bonferroni"][0]
    se = math.sqrt(mse * 2 / (lb * r_))
    assert bf["a"] == "1" and bf["b"] == "0" and near(bf["diff"], y[fa == 1].mean() - y[fa == 0].mean()) and near(bf["se"], se)
    assert near(bf["p"], min(1, 3 * 2 * sps.t.sf(abs(bf["diff"] / se), t["Error"]["df"])))
    j2 = two_way_anova(list(y), list(fa), list(fb), tukey=True, bonferroni=False)
    tk = j2["compare"]["B"]["tukey"][0]
    assert near(tk["p"], sps.studentized_range.sf(abs(tk["diff"]) / tk["se"] * math.sqrt(2), 2, t["Error"]["df"]))


def test_two_way_anova_type3_unbalanced():
    la, lb, r_, fa, fb, y = _balanced()
    keep = np.ones(fa.size, bool)
    keep[[0, 1, 9, 17]] = False
    ju = two_way_anova(list(y[keep]), list(fa[keep]), list(fb[keep]))
    yu, au, bu = y[keep], fa[keep], fb[keep]
    X = np.zeros((yu.size, la * lb))
    X[np.arange(yu.size), au * lb + bu] = 1
    mu = np.linalg.lstsq(X, yu, rcond=None)[0]
    covm = np.linalg.pinv(X.T @ X)
    L = np.zeros((la - 1, la * lb))
    for i in range(la - 1):
        L[i, i * lb:(i + 1) * lb] = 1 / lb
        L[i, (la - 1) * lb:] = -1 / lb
    Lm = L @ mu
    ss3 = float(Lm @ np.linalg.solve(L @ covm @ L.T, Lm))
    tu = {r["source"]: r for r in ju["table"]}
    assert near(tu["A"]["ss"], ss3, 1e-8)


def test_two_way_anova_reference_values():
    y = [12.041, 7.444, 10.418, 11.432, 11.547, 11.784, 9.98, 8.768, 8.135, 14.823, 11.726, 11.147, 13.219, 12.832, 10.245, 10.909, 11.782, 11.061]
    a = ["a1"] * 9 + ["a2"] * 9
    b = ["b1"] * 3 + ["b2"] * 4 + ["b3"] * 2 + ["b1"] * 3 + ["b2"] * 2 + ["b3"] * 4
    o = two_way_anova(y, a, b, names=("FacA", "FacB"))
    t = {r["source"]: r for r in o["table"]}
    assert all(abs(t[k]["ss"] - v) < 2e-5 for k, v in (("FacA", 22.51964), ("FacB", 15.58133), ("FacA * FacB", 0.4908), ("Model", 31.78808), ("Error", 22.15527)))
    ba = o["compare"]["FacA"]["bonferroni"][0]
    assert abs(ba["diff"] - 1.79944) < 1e-5 and abs(ba["se"] - 0.64053) < 1e-5 and abs(ba["p"] - 0.01577) < 1e-5
    bi = o["interact"][0]["bonferroni"][0]
    assert o["interact"][0]["title"] == "FacB within FacA = a1" and abs(bi["p"] - 0.78981) < 1e-5 and abs(bi["ci"][0] + 1.6664) < 1e-4


def test_two_way_anova_empty_cell_raises():
    try:
        two_way_anova([1, 2, 3, 4], ["a", "a", "b", "b"], ["x", "y", "x", "x"])
    except Exception:
        return
    raise AssertionError("empty cell must raise")


def test_normality_group_value():
    res = normality([("a x", G12[0::2])], ["sw"])[0]["rows"][0]
    assert near(res["stat"], sps.shapiro(G12[0::2]).statistic, 1e-12)
