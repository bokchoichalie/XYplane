import math

import numpy as np
from scipy import stats as ss

from . import fitter

RES_TYPES = [("regular", "Regular"), ("standardized", "Standardized"), ("studentized", "Studentized"), ("deleted", "Studentized Deleted")]


def _jacobian(model, cfg, xs, params):
    vals = [p["value"] for p in params]
    free = [j for j, p in enumerate(params) if not p.get("fixed") and p["se"] == p["se"]]
    if model == "Linear":
        if cfg.get("fix_intercept") not in (None, ""):
            return xs[:, None]
        return np.column_stack([np.ones_like(xs), xs])
    if model == "Polynomial":
        return np.vander(xs, int(cfg.get("order", 2)) + 1, increasing=True)
    m = fitter.NL_MODELS[model] if model in fitter.NL_MODELS else fitter.user_model(cfg)
    free = [j for j, p in enumerate(params) if not p.get("fixed")]
    return fitter._num_grad(m["f"], xs, vals, free)


def fit_report(x, y, cfg, yerr=None, level=95.0):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    r = fitter.fit(x, y, cfg, yerr)
    if r.get("error"):
        return r
    res = np.array([np.nan if v is None else v for v in r["residuals"]], float)
    used = np.flatnonzero(np.isfinite(res))
    xs, ys = x[used], y[used]
    yhat = ys - res[used]
    weighted = r["weight"] == "Instrumental"
    w = 1 / np.asarray(yerr, float)[used] ** 2 if weighted else np.ones_like(ys)
    st = r["stats"]
    n, dof, rss = st["n"], st["dof"], st["rss"]
    tc = float(ss.t.ppf(1 - (1 - level / 100) / 2, dof)) if dof > 0 else float("nan")
    for p in r["params"]:
        if p.get("fixed") or not p["se"]:
            p["t"] = p["prob"] = p["lcl"] = p["ucl"] = None
            continue
        p["t"] = p["value"] / p["se"]
        p["prob"] = float(2 * ss.t.sf(abs(p["t"]), dof)) if dof > 0 else None
        p["lcl"], p["ucl"] = p["value"] - tc * p["se"], p["value"] + tc * p["se"]
    model = cfg.get("model", "Linear")
    lin = model in ("Linear", "Polynomial")
    fixint = model == "Linear" and cfg.get("fix_intercept") not in (None, "")
    k = n - dof
    ybar = float(np.sum(w * ys) / np.sum(w))
    tss = float(np.sum(w * (ys - ybar) ** 2))
    an = []
    mse = rss / dof if dof > 0 else float("nan")

    def row(name, df, sq, f=False):
        ms = sq / df if df else float("nan")
        return {"name": name, "df": df, "ss": sq, "ms": ms}
    if lin:
        if fixint:
            ref = float(cfg["fix_intercept"])
            tot = float(np.sum(w * (ys - ref) ** 2))
            an = [row("Model", k, tot - rss), row("Error", dof, rss), row("Total", n, tot)]
        else:
            an = [row("Model", k - 1, tss - rss), row("Error", dof, rss), row("Total", n - 1, tss)]
    else:
        unc = float(np.sum(w * ys ** 2))
        an = [row("Regression", k - 1, tss - rss), row("Residual", dof, rss), row("Uncorrected Total", n, unc), row("Corrected Total", n - 1, tss)]
    if an[0]["df"] > 0 and dof > 0 and mse > 0:
        an[0]["f"] = an[0]["ms"] / mse
        an[0]["prob"] = float(ss.f.sf(an[0]["f"], an[0]["df"], dof))
    r["anova"] = an
    try:
        J = np.asarray(_jacobian(model, cfg, xs, r["params"]), float)
        sw = np.sqrt(w)[:, None]
        A = J * sw
        h = np.einsum("ij,jk,ik->i", A, np.linalg.pinv(A.T @ A), A)
    except Exception:
        h = np.full(len(ys), np.nan)
    rr = (ys - yhat) * np.sqrt(w)
    s = math.sqrt(mse) if mse == mse and mse > 0 else float("nan")
    with np.errstate(all="ignore"):
        stud = rr / (s * np.sqrt(1 - h))
        sdel2 = ((dof) * s ** 2 - rr ** 2 / (1 - h)) / (dof - 1) if dof > 1 else np.full(len(ys), np.nan)
        dele = rr / (np.sqrt(sdel2) * np.sqrt(1 - h))
    full = lambda v: _full(len(y), used, v)
    r["resid"] = {"regular": full(ys - yhat), "standardized": full(rr / s), "studentized": full(stud), "deleted": full(dele)}
    r["leverage"] = full(h)
    r["used"], r["x"], r["y"], r["yhat"], r["w"] = used, xs, ys, yhat, w
    r["level"] = level
    r["root_mse"] = s
    return r


def _full(n, used, v):
    out = np.full(n, np.nan)
    out[used] = v
    return out


def curve_x(xs, npts=1000, kind="linear", margin=0.0):
    lo, hi = float(np.min(xs)), float(np.max(xs))
    if kind == "same":
        return np.sort(np.asarray(xs, float))
    if kind == "log" and lo > 0:
        a, b = math.log10(lo), math.log10(hi)
        d = (b - a) * margin / 100
        return np.logspace(a - d, b + d, int(npts))
    d = (hi - lo) * margin / 100
    return np.linspace(lo - d, hi + d, int(npts))


def model_eval(cfg, r, xc):
    vals = [p["value"] for p in r["params"]]
    model = cfg.get("model", "Linear")
    xc = np.asarray(xc, float)
    if model == "Linear":
        return vals[0] + vals[1] * xc
    if model == "Polynomial":
        return np.vander(xc, len(vals), increasing=True) @ np.asarray(vals)
    m = fitter.NL_MODELS[model] if model in fitter.NL_MODELS else fitter.user_model(cfg)
    with np.errstate(all="ignore"):
        return np.asarray(m["f"](xc, *vals), float)


def fitmr(Y, Xs, fixint=False, intercept=0.0, level=95.0):
    Y = np.asarray(Y, float)
    X = np.column_stack([np.asarray(c, float)[:len(Y)] for c in Xs]) if Xs else np.empty((len(Y), 0))
    ok = np.isfinite(Y) & np.all(np.isfinite(X), axis=1)
    used = np.flatnonzero(ok)
    y, Xu = Y[ok], X[ok]
    n, q = Xu.shape
    if q < 1:
        return {"error": "At least one independent variable is required"}
    A = Xu if fixint else np.column_stack([np.ones(n), Xu])
    yy = y - intercept if fixint else y
    k = A.shape[1]
    if n <= k:
        return {"error": f"At least {k + 1} points are required"}
    coef, *_ = np.linalg.lstsq(A, yy, rcond=None)
    yhat = A @ coef + (intercept if fixint else 0)
    dof = n - k
    rss = float(np.sum((y - yhat) ** 2))
    mse = rss / dof
    cov = np.linalg.pinv(A.T @ A) * mse
    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    names = [f"A{j + 1}" for j in range(q)]
    params = ([] if not fixint else [{"name": "Intercept", "value": float(intercept), "se": 0.0, "fixed": True}])
    labels = names if fixint else ["Intercept"] + names
    tc = float(ss.t.ppf(1 - (1 - level / 100) / 2, dof))
    for j, nm in enumerate(labels):
        t = coef[j] / se[j] if se[j] else None
        params.append({"name": nm, "value": float(coef[j]), "se": float(se[j]), "t": t,
                       "prob": float(2 * ss.t.sf(abs(t), dof)) if t is not None else None,
                       "lcl": float(coef[j] - tc * se[j]), "ucl": float(coef[j] + tc * se[j])})
    if fixint:
        tot = float(np.sum(y ** 2))
        an = [{"name": "Model", "df": k, "ss": tot - rss}, {"name": "Error", "df": dof, "ss": rss}, {"name": "Total", "df": n, "ss": tot}]
    else:
        tot = float(np.sum((y - y.mean()) ** 2))
        an = [{"name": "Model", "df": k - 1, "ss": tot - rss}, {"name": "Error", "df": dof, "ss": rss}, {"name": "Total", "df": n - 1, "ss": tot}]
    for a in an:
        a["ms"] = a["ss"] / a["df"] if a["df"] else float("nan")
    an[0]["f"] = an[0]["ms"] / mse if mse > 0 else float("nan")
    an[0]["prob"] = float(ss.f.sf(an[0]["f"], an[0]["df"], dof))
    r2 = 1 - rss / tot if tot > 0 else float("nan")
    adj = 1 - (rss / dof) / (tot / (n if fixint else n - 1)) if tot > 0 else float("nan")
    vif = []
    for j in range(q):
        others = np.delete(Xu, j, axis=1)
        B = np.column_stack([np.ones(n), others])
        c, *_ = np.linalg.lstsq(B, Xu[:, j], rcond=None)
        e = Xu[:, j] - B @ c
        t2 = float(np.sum((Xu[:, j] - Xu[:, j].mean()) ** 2))
        rj = 1 - float(np.sum(e * e)) / t2 if t2 > 0 else float("nan")
        vif.append(1 / (1 - rj) if q > 1 and rj < 1 else 1.0)
    h = np.einsum("ij,jk,ik->i", A, np.linalg.pinv(A.T @ A), A)
    s = math.sqrt(mse)
    rr = y - yhat
    with np.errstate(all="ignore"):
        stud = rr / (s * np.sqrt(1 - h))
        dele = rr / (np.sqrt((dof * mse - rr ** 2 / (1 - h)) / (dof - 1)) * np.sqrt(1 - h)) if dof > 1 else np.full(n, np.nan)
    full = lambda v: _full(len(Y), used, v)
    return {"model": "Multiple Linear Regression", "params": params, "anova": an, "vif": vif,
            "diag": {"cond": fitter._cond(A)},
            "stats": {"n": n, "dof": dof, "rss": rss, "reduced_chisq": mse, "r2": r2, "adj_r2": adj, "root_mse": s, "norm_res": math.sqrt(rss),
                      "r": math.sqrt(max(r2, 0)) if r2 == r2 else float("nan")},
            "resid": {"regular": full(rr), "standardized": full(rr / s), "studentized": full(stud), "deleted": full(dele)},
            "fitted": full(yhat), "used": used, "y": y, "yhat": yhat, "level": level, "weight": "No Weighting"}


def simulate(model, params, xmin=0.0, xmax=10.0, npts=100, noise=0.0, order=2, user=None, seed=None):
    x = np.linspace(float(xmin), float(xmax), int(npts))
    vals = [float(v) for v in params]
    if model == "Linear":
        y = vals[0] + vals[1] * x
    elif model == "Polynomial":
        y = np.vander(x, len(vals), increasing=True) @ np.asarray(vals)
    else:
        m = fitter.NL_MODELS[model] if model in fitter.NL_MODELS else fitter.user_model({"user": user})
        with np.errstate(all="ignore"):
            y = np.asarray(m["f"](x, *vals), float)
    if noise:
        fin = y[np.isfinite(y)]
        span = float(np.ptp(fin)) if fin.size else 0.0
        y = y + np.random.default_rng(seed).standard_normal(len(y)) * span * float(noise) / 100
    return x, y


def param_names(model, order=2, user=None):
    if model == "Linear":
        return ["Intercept", "Slope"]
    if model == "Polynomial":
        return ["Intercept"] + [f"B{k}" for k in range(1, int(order) + 1)]
    if model in fitter.NL_MODELS:
        return list(fitter.NL_MODELS[model]["p"])
    return list((user or {}).get("params") or [])
