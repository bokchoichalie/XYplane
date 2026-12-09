import math

import numpy as np
from scipy import stats as sps

ALTS = {"two": "two-sided", "upper": "greater", "lower": "less"}
ALT_TEXT = {"two": "<>", "upper": ">", "lower": "<"}


class TestError(ValueError):
    pass


def _clean(values, name):
    x = np.array([v if isinstance(v, (int, float)) and not isinstance(v, bool) else np.nan for v in values], float)
    x = x[np.isfinite(x)]
    if x.size < 2:
        raise TestError(f"{name}: at least 2 numeric values are required.")
    return x


def _desc(name, x):
    sd = float(np.std(x, ddof=1))
    return {"name": name, "n": int(x.size), "mean": float(np.mean(x)), "sd": sd, "sem": sd / math.sqrt(x.size)}


def _ci(center, se, df, alpha, alt):
    if alt == "two":
        t = sps.t.ppf(1 - alpha / 2, df)
        return center - t * se, center + t * se
    t = sps.t.ppf(1 - alpha, df)
    return (center - t * se, math.inf) if alt == "upper" else (-math.inf, center + t * se)


def _decide(p, alpha):
    return bool(p < alpha)


def one_sample(values, name="", mu=0.0, alt="two", alpha=0.05):
    x = _clean(values, name)
    d = _desc(name, x)
    r = sps.ttest_1samp(x, mu, alternative=ALTS[alt])
    lo, hi = _ci(d["mean"], d["sem"], x.size - 1, alpha, alt)
    return {"kind": "one", "desc": [d], "mu": mu, "alt": alt, "alpha": alpha,
            "tests": [{"label": "", "t": float(r.statistic), "df": x.size - 1, "p": float(r.pvalue),
                       "reject": _decide(r.pvalue, alpha), "diff": d["mean"] - mu, "ci": [lo, hi]}]}


def two_sample(v1, v2, n1="", n2="", alt="two", alpha=0.05):
    a, b = _clean(v1, n1), _clean(v2, n2)
    d1, d2 = _desc(n1, a), _desc(n2, b)
    diff = d1["mean"] - d2["mean"]
    tests = []
    for label, eq in (("Equal Variance Assumed", True), ("Equal Variance Not Assumed", False)):
        r = sps.ttest_ind(a, b, equal_var=eq, alternative=ALTS[alt])
        if eq:
            df = a.size + b.size - 2
            sp2 = ((a.size - 1) * d1["sd"] ** 2 + (b.size - 1) * d2["sd"] ** 2) / df
            se = math.sqrt(sp2 * (1 / a.size + 1 / b.size))
        else:
            v1_, v2_ = d1["sd"] ** 2 / a.size, d2["sd"] ** 2 / b.size
            se = math.sqrt(v1_ + v2_)
            df = (v1_ + v2_) ** 2 / (v1_ ** 2 / (a.size - 1) + v2_ ** 2 / (b.size - 1))
        lo, hi = _ci(diff, se, df, alpha, alt)
        tests.append({"label": label, "t": float(r.statistic), "df": float(df), "p": float(r.pvalue),
                      "reject": _decide(r.pvalue, alpha), "diff": diff, "ci": [lo, hi]})
    return {"kind": "two", "desc": [d1, d2], "mu": 0.0, "alt": alt, "alpha": alpha, "tests": tests}


def paired(v1, v2, n1="", n2="", alt="two", alpha=0.05):
    x1 = np.array([v if isinstance(v, (int, float)) and not isinstance(v, bool) else np.nan for v in v1], float)
    x2 = np.array([v if isinstance(v, (int, float)) and not isinstance(v, bool) else np.nan for v in v2], float)
    n = min(x1.size, x2.size)
    x1, x2 = x1[:n], x2[:n]
    ok = np.isfinite(x1) & np.isfinite(x2)
    a, b = x1[ok], x2[ok]
    if a.size < 2:
        raise TestError("At least 2 rows with values in both columns are required")
    dd = a - b
    d = _desc(f"{n1}-{n2}", dd)
    r = sps.ttest_rel(a, b, alternative=ALTS[alt])
    lo, hi = _ci(d["mean"], d["sem"], dd.size - 1, alpha, alt)
    return {"kind": "paired", "desc": [_desc(n1, a), _desc(n2, b), d], "mu": 0.0, "alt": alt, "alpha": alpha,
            "tests": [{"label": "", "t": float(r.statistic), "df": dd.size - 1, "p": float(r.pvalue),
                       "reject": _decide(r.pvalue, alpha), "diff": d["mean"], "ci": [lo, hi]}]}


def one_way_anova(groups, alpha=0.05, tukey=True, bonferroni=False):
    if len(groups) < 2:
        raise TestError("At least 2 levels (columns) are required")
    data = [(name, _clean(v, name)) for name, v in groups]
    xs = [x for _, x in data]
    allx = np.concatenate(xs)
    grand = float(np.mean(allx))
    ss_model = float(sum(x.size * (np.mean(x) - grand) ** 2 for x in xs))
    ss_error = float(sum(np.sum((x - np.mean(x)) ** 2) for x in xs))
    df_model, df_error = len(xs) - 1, allx.size - len(xs)
    ms_model, ms_error = ss_model / df_model, ss_error / df_error
    f, p = sps.f_oneway(*xs)
    out = {"kind": "anova", "desc": [_desc(n, x) for n, x in data], "alpha": alpha,
           "table": [{"source": "Model", "df": df_model, "ss": ss_model, "ms": ms_model, "f": float(f), "p": float(p)},
                     {"source": "Error", "df": df_error, "ss": ss_error, "ms": ms_error},
                     {"source": "Total", "df": allx.size - 1, "ss": ss_model + ss_error}],
           "reject": _decide(p, alpha)}
    ss_tot = ss_model + ss_error
    rmse = math.sqrt(ms_error)
    out["fit"] = {"r2": ss_model / ss_tot if ss_tot else float("nan"), "cv": rmse / grand if grand else float("nan"), "rmse": rmse,
                  "mean": grand, "adj_r2": 1 - ms_error / (ss_tot / (allx.size - 1)) if ss_tot else float("nan")}
    k = len(xs)
    m = k * (k - 1) // 2

    def se_of(i, j):
        return math.sqrt(ms_error * (1 / xs[i].size + 1 / xs[j].size))
    if bonferroni:
        tc = float(sps.t.ppf(1 - alpha / (2 * m), df_error))
        rows = []
        for i in range(k):
            for j in range(i + 1, k):
                diff = float(np.mean(xs[j]) - np.mean(xs[i]))
                se = se_of(i, j)
                tv = diff / se
                pb = min(1.0, m * 2 * float(sps.t.sf(abs(tv), df_error)))
                rows.append({"a": data[j][0], "b": data[i][0], "diff": diff, "se": se, "t": tv, "p": pb, "reject": _decide(pb, alpha),
                             "ci": [diff - tc * se, diff + tc * se]})
        out["bonferroni"] = rows
    if tukey:
        res = sps.tukey_hsd(*xs)
        ci = res.confidence_interval(confidence_level=1 - alpha)
        pairs = []
        for i in range(len(xs)):
            for j in range(i + 1, len(xs)):
                diff = float(np.mean(xs[j]) - np.mean(xs[i]))
                se = se_of(i, j)
                pairs.append({"a": data[j][0], "b": data[i][0], "diff": diff, "se": se, "q": abs(diff) / se * math.sqrt(2), "p": float(res.pvalue[i, j]),
                              "reject": _decide(res.pvalue[i, j], alpha),
                              "ci": [float(-ci.high[i, j]), float(-ci.low[i, j])]})
        out["tukey"] = pairs
    return out

_LF_N = [4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 25, 30]
_LF_20 = [.300, .285, .265, .247, .233, .223, .215, .206, .199, .190, .183, .177, .173, .169, .166, .163, .160, .142, .131]
_LF_15 = [.319, .299, .277, .258, .244, .233, .224, .217, .212, .202, .194, .187, .182, .177, .173, .169, .166, .147, .136]


def _lillie_dw(d, n):
    if n > 100:
        d, n = d * (n / 100) ** 0.49, 100
    return math.exp(-7.01256 * d * d * (n + 2.78019) + 2.99587 * d * math.sqrt(n + 2.78019) - 0.122119
                    + 0.974598 / math.sqrt(n) + 1.67997 / n)


def _lillie_p(d, n):
    p = _lillie_dw(d, n)
    if p <= 0.1:
        return p
    if n > 30:
        d20, d15 = 0.736 / math.sqrt(n), 0.768 / math.sqrt(n)
    else:
        d20, d15 = float(np.interp(n, _LF_N, _LF_20)), float(np.interp(n, _LF_N, _LF_15))
    lo, hi = d15, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _lillie_dw(mid, n) > 0.1 else (lo, mid)
    d10 = (lo + hi) / 2
    if d <= d20:
        return 0.2
    if d <= d15:
        return 0.2 - 0.05 * (d - d20) / (d15 - d20)
    return 0.15 - 0.05 * (d - d15) / (d10 - d15)


def _chen_shapiro(x):
    x = np.sort(np.asarray(x, float))
    n = x.size
    h = sps.norm.ppf((np.arange(1, n + 1) - 0.375) / (n + 0.25))
    return float(np.sqrt(n) * (1 - np.sum(np.diff(x) / np.diff(h)) / ((n - 1) * np.std(x, ddof=1))))


_CS_CACHE = {}


def _cs_crit(n, alpha):
    if n not in _CS_CACHE:
        rng = np.random.default_rng(1995)
        z = np.sort(rng.standard_normal((200_000, n)), axis=1)
        h = sps.norm.ppf((np.arange(1, n + 1) - 0.375) / (n + 0.25))
        _CS_CACHE[n] = np.sqrt(n) * (1 - np.sum(np.diff(z, axis=1) / np.diff(h), axis=1) / ((n - 1) * z.std(axis=1, ddof=1)))
    v = _CS_CACHE[n]
    return float(np.quantile(v, 0.9)), float(np.quantile(v, 0.95)), float(np.quantile(v, 1 - alpha))


def _vals_rows(values):
    out, rows = [], []
    for i, v in enumerate(values):
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out.append(float(v))
            rows.append(i + 1)
    return np.array(out, float), rows


def grubbs(values, alpha=0.05):
    x, rows = _vals_rows(values)
    n = x.size
    if n < 3:
        raise TestError("At least 3 values are required")
    mean, sd = float(x.mean()), float(x.std(ddof=1))
    if sd == 0:
        raise TestError("All values are identical")
    g = np.abs(x - mean) / sd
    i = int(np.argmax(g))
    G = float(g[i])
    t = sps.t.ppf(1 - alpha / (2 * n), n - 2)
    crit = (n - 1) / math.sqrt(n) * math.sqrt(t * t / (n - 2 + t * t))
    den = (n - 1) ** 2 - n * G * G
    p = 0.0 if den <= 0 else min(1.0, n * 2 * float(sps.t.sf(math.sqrt(n * (n - 2) * G * G / den), n - 2)))
    return {"n": n, "mean": mean, "sd": sd, "sem": sd / math.sqrt(n), "ox": float(x[i]), "index": rows[i], "stat": G, "crit": float(crit),
            "p": p, "sig": G > crit, "alpha": alpha, "lo": mean - crit * sd, "hi": mean + crit * sd}


Q_CRIT = {0.1: [0.941, 0.765, 0.642, 0.560, 0.507, 0.468, 0.437, 0.412],
          0.05: [0.970, 0.829, 0.710, 0.625, 0.568, 0.526, 0.493, 0.466],
          0.01: [0.994, 0.926, 0.821, 0.740, 0.680, 0.634, 0.598, 0.568]}


def qtest(values, alpha=0.05):
    x, rows = _vals_rows(values)
    n = x.size
    if not 3 <= n <= 10:
        raise TestError("Dixon's Q-test requires 3 to 10 values")
    if alpha not in Q_CRIT:
        raise TestError("Significance level must be 0.1, 0.05, or 0.01")
    o = np.argsort(x, kind="stable")
    s = x[o]
    r = s[-1] - s[0]
    if r == 0:
        raise TestError("All values are identical")
    ql, qh = (s[1] - s[0]) / r, (s[-1] - s[-2]) / r
    k = int(o[-1]) if qh >= ql else int(o[0])
    q = float(max(ql, qh))
    crit = Q_CRIT[alpha][n - 3]
    sd = float(x.std(ddof=1))
    return {"n": n, "mean": float(x.mean()), "sd": sd, "sem": sd / math.sqrt(n), "ox": float(x[k]), "index": rows[k], "stat": q, "crit": crit,
            "sig": q > crit, "alpha": alpha}


def _levels(vals):
    u = list(dict.fromkeys(vals))
    try:
        return sorted(u, key=float)
    except (TypeError, ValueError):
        return sorted(u, key=str)


def two_way_anova(y, fa, fb, alpha=0.05, interaction=True, bonferroni=True, tukey=False, names=("A", "B")):
    rows = [(float(v), a, b) for v, a, b in zip(y, fa, fb)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and a not in (None, "") and b not in (None, "")]
    if len(rows) < 3:
        raise TestError("At least 3 rows with data and both factor values are required")
    yy = np.array([r[0] for r in rows])
    def lvl(v):
        return int(v) if isinstance(v, float) and v.is_integer() else v
    A = [lvl(r[1]) for r in rows]
    B = [lvl(r[2]) for r in rows]
    la, lb = _levels(A), _levels(B)
    a, b = len(la), len(lb)
    if a < 2 or b < 2:
        raise TestError("Both factors must have at least 2 levels")
    ia = np.array([la.index(v) for v in A])
    ib = np.array([lb.index(v) for v in B])
    cells = np.zeros((a, b), int)
    np.add.at(cells, (ia, ib), 1)
    if interaction and cells.min() == 0:
        raise TestError("Interaction requires data in every combination of levels")

    def eff(idx, k):
        m = np.zeros((idx.size, k - 1))
        for j in range(k - 1):
            m[idx == j, j] = 1
        m[idx == k - 1, :] = -1
        return m
    Xa, Xb = eff(ia, a), eff(ib, b)
    Xab = np.column_stack([Xa[:, i] * Xb[:, j] for i in range(a - 1) for j in range(b - 1)]) if interaction else np.zeros((yy.size, 0))
    blocks = {"A": Xa, "B": Xb, "AB": Xab}
    terms = ["A", "B"] + (["AB"] if interaction else [])

    def sse(ts):
        X = np.column_stack([np.ones(yy.size)] + [blocks[t] for t in ts])
        beta, *_ = np.linalg.lstsq(X, yy, rcond=None)
        r = yy - X @ beta
        return float(r @ r), X, beta
    sse_full, X, beta = sse(terms)
    n = yy.size
    df_model = sum(blocks[t].shape[1] for t in terms)
    df_err = n - 1 - df_model
    if df_err <= 0:
        raise TestError("Error degrees of freedom is 0 (each cell needs at least 2 values)")
    mse = sse_full / df_err
    sst = float(np.sum((yy - yy.mean()) ** 2))
    label = {"A": names[0], "B": names[1], "AB": f"{names[0]} * {names[1]}"}
    table = []
    for t in terms:
        ss = sse([u for u in terms if u != t])[0] - sse_full
        df = blocks[t].shape[1]
        f = ss / df / mse
        table.append({"source": label[t], "df": df, "ss": ss, "ms": ss / df, "f": f, "p": float(sps.f.sf(f, df, df_err))})
    ssm = sst - sse_full
    fm = ssm / df_model / mse
    table += [{"source": "Model", "df": df_model, "ss": ssm, "ms": ssm / df_model, "f": fm, "p": float(sps.f.sf(fm, df_model, df_err))},
              {"source": "Error", "df": df_err, "ss": sse_full, "ms": mse}, {"source": "Corrected Total", "df": n - 1, "ss": sst}]
    for r in table:
        if "p" in r:
            r["reject"] = _decide(r["p"], alpha)
    grand = float(yy.mean())
    rmse = math.sqrt(mse)
    out = {"kind": "anova2", "alpha": alpha, "table": table, "names": list(names), "n": n,
           "fit": {"r2": ssm / sst if sst else float("nan"), "cv": rmse / grand if grand else float("nan"), "rmse": rmse, "mean": grand}}
    def desc(mask):
        v = yy[mask]
        sd = float(np.std(v, ddof=1)) if v.size > 1 else float("nan")
        return {"n": int(v.size), "mean": float(v.mean()) if v.size else float("nan"), "sd": sd, "sem": sd / math.sqrt(v.size) if v.size > 1 else float("nan")}
    out["desc"] = ([{"name": f"{names[0]} {l}", **desc(ia == i)} for i, l in enumerate(la)] + [{"name": f"{names[1]} {l}", **desc(ib == j)} for j, l in enumerate(lb)] +
                   ([{"name": f"{names[0]} {la[i]} * {names[1]} {lb[j]}", **desc((ia == i) & (ib == j))} for i in range(a) for j in range(b)] if interaction else []))
    def compare(groups):
        kk = len(groups)
        m = kk * (kk - 1) // 2
        res = {}
        pairs = []
        for i in range(kk):
            for j in range(i + 1, kk):
                (ni, vi), (nj, vj) = groups[i], groups[j]
                if vi.size == 0 or vj.size == 0:
                    continue
                diff = float(vj.mean() - vi.mean())
                se = math.sqrt(mse * (1 / vi.size + 1 / vj.size))
                pairs.append((str(nj), str(ni), diff, se))
        if bonferroni and m:
            tc = float(sps.t.ppf(1 - alpha / (2 * m), df_err))
            res["bonferroni"] = []
            for na, nb, diff, se in pairs:
                tv = diff / se
                p = min(1.0, m * 2 * float(sps.t.sf(abs(tv), df_err)))
                res["bonferroni"].append({"a": na, "b": nb, "diff": diff, "se": se, "t": tv, "p": p, "reject": _decide(p, alpha),
                                          "ci": [diff - tc * se, diff + tc * se]})
        if tukey and m:
            qc = float(sps.studentized_range.ppf(1 - alpha, kk, df_err))
            res["tukey"] = []
            for na, nb, diff, se in pairs:
                q = abs(diff) / se * math.sqrt(2)
                p = float(sps.studentized_range.sf(q, kk, df_err))
                h = qc / math.sqrt(2) * se
                res["tukey"].append({"a": na, "b": nb, "diff": diff, "se": se, "q": q, "p": p, "reject": _decide(p, alpha), "ci": [diff - h, diff + h]})
        return res
    out["compare"] = {names[0]: compare([(la[i], yy[ia == i]) for i in range(a)]),
                      names[1]: compare([(lb[j], yy[ib == j]) for j in range(b)])}
    if interaction:
        out["interact"] = ([{"title": f"{names[1]} within {names[0]} = {la[i]}", **compare([(lb[j], yy[(ia == i) & (ib == j)]) for j in range(b)])}
                            for i in range(a)] +
                           [{"title": f"{names[0]} within {names[1]} = {lb[j]}", **compare([(la[i], yy[(ia == i) & (ib == j)]) for i in range(a)])}
                            for j in range(b)])
    return out


def _anderson_statistic(x):
    # SciPy 1.17 asks for `method`; the statistic is the same with or without it. SciPy before 1.17 has no `method`.
    try:
        return float(sps.anderson(x, "norm", method="interpolate").statistic)
    except TypeError:
        return float(sps.anderson(x, "norm").statistic)


def normality(cols, tests, alpha=0.05):
    out = []
    for name, vals in cols:
        x = np.array([v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)], float)
        n = int(x.size)
        rows = []
        for t in tests:
            stat = p = None
            extra = {}
            try:
                if t == "sw" and 3 <= n <= 5000:
                    stat, p = sps.shapiro(x)
                elif t == "ks" and n >= 2 and np.std(x, ddof=1) > 0:
                    stat = sps.kstest((x - x.mean()) / np.std(x, ddof=1), "norm").statistic
                    p = min(1.0, 2 * float(sps.ksone.sf(stat, n)))
                elif t == "lf" and n >= 4 and np.std(x, ddof=1) > 0:
                    stat = float(sps.kstest((x - x.mean()) / np.std(x, ddof=1), "norm").statistic)
                    p = _lillie_p(stat, n)
                elif t == "ad" and n >= 3:
                    stat = _anderson_statistic(x)
                    a2 = stat * (1 + 0.75 / n + 2.25 / n ** 2)
                    if a2 >= 0.6:
                        p = math.exp(1.2937 - 5.709 * a2 + 0.0186 * a2 ** 2)
                    elif a2 >= 0.34:
                        p = math.exp(0.9177 - 4.279 * a2 - 1.38 * a2 ** 2)
                    elif a2 >= 0.2:
                        p = 1 - math.exp(-8.318 + 42.796 * a2 - 59.938 * a2 ** 2)
                    else:
                        p = 1 - math.exp(-13.436 + 101.14 * a2 - 223.73 * a2 ** 2)
                    p = min(1.0, max(0.0, p))
                elif t == "dk" and n >= 8:
                    stat, p = sps.normaltest(x)
                    extra = {"skew": [float(v) for v in sps.skewtest(x)], "kurt": [float(v) for v in sps.kurtosistest(x)] if n >= 5 else None}
                elif t == "cs" and n >= 3 and np.std(x, ddof=1) > 0:
                    stat = _chen_shapiro(x)
                    c10, c5, ca = _cs_crit(n, alpha)
                    extra = {"crit10": c10, "crit5": c5}
                    rows.append({"test": t, "n": n, "stat": float(stat), "p": None, "normal": bool(stat <= ca), **extra})
                    continue
            except Exception:
                stat = p = None
            rows.append({"test": t, "n": n, "stat": None if stat is None else float(stat), "p": None if p is None else float(p),
                         "normal": None if p is None else bool(p >= alpha), **extra})
        out.append({"name": name, "rows": rows})
    return out
