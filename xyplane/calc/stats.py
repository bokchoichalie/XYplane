import math

import numpy as np
from scipy import stats as sps

QUANTITIES = [
    ("n", "N Total"), ("missing", "N Missing"), ("mean", "Mean"), ("sd", "Standard Deviation"),
    ("sem", "SE of Mean"), ("lcl", "Lower 95% CI of Mean"), ("ucl", "Upper 95% CI of Mean"),
    ("var", "Variance"), ("sum", "Sum"), ("skewness", "Skewness"), ("kurtosis", "Kurtosis"),
    ("uss", "Uncorrected Sum of Squares"), ("css", "Corrected Sum of Squares"),
    ("cv", "Coefficient of Variation"), ("mad", "Mean Absolute Deviation"),
    ("sdx2", "SD times 2"), ("sdx3", "SD times 3"), ("geomean", "Geometric Mean"), ("geosd", "Geometric SD"),
    ("min", "Minimum"), ("q1", "Q1"), ("median", "Median"), ("q3", "Q3"), ("max", "Maximum"),
    ("iqr", "Interquartile Range (Q3-Q1)"), ("range", "Range"),
]
QNAME = dict(QUANTITIES)
DEFAULT_COL = ["n", "mean", "sd", "sem", "sum", "min", "median", "max"]
DEFAULT_ROW = ["mean", "sd"]


def _numeric(values):
    return np.array([v if isinstance(v, (int, float)) and not isinstance(v, bool) else np.nan for v in values], float)


def percentile(x, p):
    x = np.sort(x)
    n = len(x)
    if n == 0:
        return float("nan")
    pos = (n + 1) * p
    j = int(math.floor(pos))
    g = pos - j
    if j < 1:
        return float(x[0])
    if j >= n:
        return float(x[-1])
    return float((1 - g) * x[j - 1] + g * x[j])


def quartile(x, p):
    x = np.sort(x)
    n = len(x)
    if n == 0:
        return float("nan")
    pos = n * p
    j = int(math.floor(pos + 1e-9))
    if abs(pos - round(pos)) < 1e-9:
        j = int(round(pos))
        if j <= 0:
            return float(x[0])
        if j >= n:
            return float(x[-1])
        return float((x[j - 1] + x[j]) / 2)
    return float(x[min(n - 1, j)])


def describe(values, quantities=None):
    q = quantities or DEFAULT_COL
    raw = _numeric(values)
    x = raw[np.isfinite(raw)]
    n = x.size
    nan = float("nan")
    mean = float(np.mean(x)) if n else nan
    sd = float(np.std(x, ddof=1)) if n > 1 else nan
    out = {}
    for k in q:
        if k == "n":
            v = n
        elif k == "missing":
            v = int(raw.size - n)
        elif k == "mean":
            v = mean
        elif k == "sd":
            v = sd
        elif k == "sem":
            v = sd / math.sqrt(n) if n > 1 else nan
        elif k in ("lcl", "ucl"):
            if n > 1:
                h = sps.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
                v = mean - h if k == "lcl" else mean + h
            else:
                v = nan
        elif k == "var":
            v = sd ** 2
        elif k == "sum":
            v = float(np.sum(x)) if n else nan
        elif k == "skewness":
            v = float(sps.skew(x, bias=False)) if n > 2 else nan
        elif k == "kurtosis":
            v = float(sps.kurtosis(x, bias=False)) if n > 3 else nan
        elif k == "uss":
            v = float(np.sum(x ** 2)) if n else nan
        elif k == "css":
            v = float(np.sum((x - mean) ** 2)) if n else nan
        elif k == "cv":
            v = sd / mean if n > 1 and mean != 0 else nan
        elif k == "mad":
            v = float(np.mean(np.abs(x - mean))) if n else nan
        elif k == "sdx2":
            v = 2 * sd
        elif k == "sdx3":
            v = 3 * sd
        elif k in ("geomean", "geosd"):
            if n and np.all(x > 0):
                lx = np.log(x)
                v = float(np.exp(np.mean(lx))) if k == "geomean" else (
                    float(np.exp(np.std(lx, ddof=1))) if n > 1 else nan)
            else:
                v = nan
        elif k == "min":
            v = float(np.min(x)) if n else nan
        elif k == "max":
            v = float(np.max(x)) if n else nan
        elif k == "median":
            v = quartile(x, 0.5)
        elif k == "q1":
            v = quartile(x, 0.25)
        elif k == "q3":
            v = quartile(x, 0.75)
        elif k == "iqr":
            v = quartile(x, 0.75) - quartile(x, 0.25)
        elif k == "range":
            v = float(np.ptp(x)) if n else nan
        else:
            raise ValueError(f"Unknown statistic: {k}")
        out[k] = v
    return out


def row_stats(columns, quantities=None):
    q = quantities or DEFAULT_ROW
    nrows = max((len(c) for c in columns), default=0)
    res = {k: [] for k in q}
    for r in range(nrows):
        vals = [c[r] if r < len(c) else None for c in columns]
        d = describe(vals, q)
        empty = all(v is None or (isinstance(v, float) and not math.isfinite(v)) for v in vals)
        for k in q:
            res[k].append(None if empty else d[k])
    return res


NORM_METHODS = [
    ("range", "Normalize to [0, 1]"), ("specify", "Divided by a specified value"),
    ("range100", "Normalize to [0, 100]"), ("customrange", "Normalize to [v1, v2]"),
    ("snd", "Z scores (standardize to N(0, 1))"), ("max", "Divided by Max"), ("min", "Divided by Min"),
    ("mean", "Divided by Mean"), ("median", "Divided by Median"), ("sd", "Divided by SD"),
    ("norm", "Divided by Norm"), ("mode", "Divided by Mode"), ("sum", "Divided by Sum"),
    ("ref", "Use Reference Column"),
]


def _mode(x):
    vals, counts = np.unique(x, return_counts=True)
    return float(vals[np.argmax(counts)])


def _stat(x, kind):
    return {"min": np.min, "max": np.max, "mean": np.mean, "median": lambda a: percentile(a, 0.5)}[kind](x)


def normalize(values, method, value=None, v1=0.0, v2=1.0, ref=None, ref_type="max"):
    raw = _numeric(values)
    ok = np.isfinite(raw)
    x = raw[ok]
    if x.size == 0:
        raise ValueError("The column has no values")
    with np.errstate(all="ignore"):
        if method == "specify":
            if not value:
                raise ValueError("Enter the value to divide by (cannot be 0)")
            out = raw / float(value)
        elif method in ("range", "range100", "customrange"):
            lo, hi = np.min(x), np.max(x)
            if hi == lo:
                raise ValueError("Cannot normalize to range: maximum equals minimum")
            unit = (raw - lo) / (hi - lo)
            if method == "range":
                out = unit
            elif method == "range100":
                out = 100 * unit
            else:
                out = float(v1) + unit * (float(v2) - float(v1))
        elif method == "snd":
            sd = np.std(x, ddof=1)
            out = (raw - np.mean(x)) / sd
        elif method in ("max", "min", "mean", "median", "sd", "norm", "mode", "sum"):
            d = {"max": np.max(x), "min": np.min(x), "mean": np.mean(x), "median": percentile(x, 0.5),
                 "sd": np.std(x, ddof=1) if x.size > 1 else np.nan, "norm": np.sqrt(np.sum(x ** 2)),
                 "mode": _mode(x), "sum": np.sum(x)}[method]
            if not np.isfinite(d) or d == 0:
                raise ValueError("The divisor is 0 or cannot be calculated")
            out = raw / d
        elif method == "ref":
            r = _numeric(ref or [])
            r = r[np.isfinite(r)]
            if r.size == 0:
                raise ValueError("The Reference Column has no values")
            s = _stat(x, ref_type)
            if s == 0:
                raise ValueError("The reference statistic of the input column is 0")
            out = raw * (_stat(r, ref_type) / s)
        else:
            raise ValueError(f"Unknown normalization method: {method}")
    return [float(v) if np.isfinite(v) else None for v in out]


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _missing(v):
    return v is None or (isinstance(v, str) and v == "") or (isinstance(v, float) and not math.isfinite(v))


def discfreq(values, sensitive=False, exclude_missing=True, sort="cdesc"):
    seen, order = {}, []
    for v in values:
        if _missing(v):
            if exclude_missing:
                continue
            v = ""
        key = v if (sensitive or not isinstance(v, str)) else v.lower()
        if isinstance(key, float) and key.is_integer():
            key = float(key)
        if key not in seen:
            seen[key] = [v, 0]
            order.append(key)
        seen[key][1] += 1

    def vkey(k):
        return (0, k, "") if isinstance(k, (int, float)) else (1, 0, str(seen[k][0]) if sensitive else str(k))
    if sort == "cat":
        keys = order
    elif sort in ("vasc", "vdesc"):
        keys = sorted(order, key=vkey, reverse=sort == "vdesc")
    else:
        keys = sorted(sorted(order, key=vkey), key=lambda k: seen[k][1], reverse=sort == "cdesc")
    return [(seen[k][0], seen[k][1]) for k in keys]


def _round1(v):
    e = math.floor(math.log10(v))
    return math.floor(v / 10 ** e + 0.5) * 10 ** e


def bin_auto(vals):
    x = np.asarray([v for v in vals if _is_num(v)], float)
    n = x.size
    if n == 0:
        raise ValueError("No values")
    lo, hi = float(x.min()), float(x.max())
    r = hi - lo
    if r == 0:
        step = abs(lo) * 0.2 if lo else 1.0
    elif n <= 2:
        step = 1.2 * r
    else:
        step = _round1(1.1 * r / min(6, math.ceil(n / 2)))
    ex = 0.075 * step
    a = math.floor((lo - ex) / step + 1e-9) * step
    b = math.floor((hi + ex) / step + 1e-9) * step + step
    return a, step, max(1, int(round((b - a) / step)))


def freq2d(x, y, xb, yb, stat="count", base=None):
    pts = [(float(a), float(b), (float(c) if _is_num(c) else None) if base is not None else float(b))
           for a, b, c in zip(x, y, base if base is not None else y) if _is_num(a) and _is_num(b)]
    tot = len(pts)
    cells = [[[] for _ in range(yb[2])] for _ in range(xb[2])]

    def idx(v, bb):
        k = math.floor((v - bb[0]) / bb[1] + 1e-12)
        if k < 0 and len(bb) > 3 and bb[3]:
            k = 0
        if k >= bb[2] and len(bb) > 4 and bb[4]:
            k = bb[2] - 1
        return k if 0 <= k < bb[2] else None
    for a, b, c in pts:
        i, j = idx(a, xb), idx(b, yb)
        if i is not None and j is not None:
            cells[i][j].append(c)
    out = []
    for row in cells:
        r = []
        for c in row:
            v = [u for u in c if u is not None]
            if stat == "count":
                r.append(len(c))
            elif stat == "freq":
                r.append(len(c) / tot * 100 if tot else 0)
            elif not v:
                r.append(None)
            else:
                r.append({"min": min(v), "max": max(v), "mean": float(np.mean(v)), "median": float(np.median(v)), "sum": float(np.sum(v))}[stat])
        out.append(r)
    return out


def median_ci(x, conf=0.95):
    x = np.sort(np.asarray(x, float))
    n = x.size
    if n < 2:
        return float("nan"), float("nan")
    gam = [1 - 2 * float(sps.binom.cdf(d - 1, n, 0.5)) for d in range(1, n // 2 + 2)]
    d = max([k + 1 for k, g in enumerate(gam) if g >= conf] or [1])
    if d >= n - d + 1 or d >= len(gam) or gam[d - 1] == conf:
        return float(x[d - 1]), float(x[n - d])
    I = (gam[d - 1] - conf) / (gam[d - 1] - gam[d])
    lam = (n - d) * I / (d + (n - 2 * d) * I)
    return float((1 - lam) * x[d - 1] + lam * x[d]), float((1 - lam) * x[n - d] + lam * x[n - d - 1])


DISTS = {
    "normal": ("Normal", lambda a, b: sps.norm(a, b), [("mu", "Mean (mu)", 0), ("sigma", "SD (sigma)", 1)], False),
    "lognormal": ("Lognormal", lambda a, b: sps.lognorm(b, scale=math.exp(a)), [("mu", "mu (log mean)", 0), ("sigma", "sigma (log SD)", 1)], False),
    "exponential": ("Exponential", lambda a: sps.expon(scale=1 / a), [("lambda", "Rate (lambda)", 1)], False),
    "gamma": ("Gamma", lambda a, b: sps.gamma(a, scale=b), [("a", "Shape (a)", 2), ("b", "Scale (b)", 1)], False),
    "beta": ("Beta", lambda a, b: sps.beta(a, b), [("a", "a", 2), ("b", "b", 3)], False),
    "weibull": ("Weibull", lambda a, b: sps.weibull_min(b, scale=a), [("a", "Scale (a)", 1), ("b", "Shape (b)", 2)], False),
    "t": ("Student's t", lambda v: sps.t(v), [("df", "DF", 10)], False),
    "chi2": ("Chi-Square", lambda v: sps.chi2(v), [("df", "DF", 5)], False),
    "f": ("F", lambda a, b: sps.f(a, b), [("df1", "Numerator DF", 5), ("df2", "Denominator DF", 10)], False),
    "uniform": ("Uniform", lambda a, b: sps.uniform(a, b - a), [("a", "Lower (a)", 0), ("b", "Upper (b)", 1)], False),
    "cauchy": ("Cauchy", lambda a, b: sps.cauchy(a, b), [("loc", "Location", 0), ("scale", "Scale", 1)], False),
    "logistic": ("Logistic", lambda a, b: sps.logistic(a, b), [("loc", "Location", 0), ("scale", "Scale", 1)], False),
    "rayleigh": ("Rayleigh", lambda b: sps.rayleigh(scale=b), [("b", "Scale (b)", 1)], False),
    "binomial": ("Binomial", lambda n, p: sps.binom(int(n), p), [("n", "Trials (n)", 10), ("p", "Probability (p)", 0.5)], True),
    "poisson": ("Poisson", lambda lam: sps.poisson(lam), [("lambda", "Mean (lambda)", 1)], True),
}


def dist_calc(kind, params, x=None, p=None):
    name, mk, _ps, disc = DISTS[kind]
    d = mk(*[float(v) for v in params])
    out = {}
    if x is not None:
        out["pdf"] = float(d.pmf(x) if disc else d.pdf(x))
        out["cdf"] = float(d.cdf(x))
        out["sf"] = float(d.sf(x))
    if p is not None:
        if not 0 <= p <= 1:
            raise ValueError("Cumulative probability must be between 0 and 1")
        out["inv"] = float(d.ppf(p))
    return out
