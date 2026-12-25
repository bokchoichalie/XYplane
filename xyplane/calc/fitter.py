import math

import numpy as np
from scipy.optimize import curve_fit
from scipy.stats import t as t_dist

from .userfunc import derived_values, user_model

N_CURVE = 1000


def _expdec1(x, y0, A1, t1):
    return y0 + A1 * np.exp(-x / t1)


def _expdec2(x, y0, A1, t1, A2, t2):
    return y0 + A1 * np.exp(-x / t1) + A2 * np.exp(-x / t2)


def _expgro1(x, y0, A1, t1):
    return y0 + A1 * np.exp(x / t1)


def _allometric1(x, a, b):
    return a * np.power(x, b)


def _boltzmann(x, A1, A2, x0, dx):
    return A2 + (A1 - A2) / (1 + np.exp((x - x0) / dx))


def _logistic(x, A1, A2, x0, p):
    return A2 + (A1 - A2) / (1 + np.power(x / x0, p))


def _doseresp(x, A1, A2, LOGx0, p):
    return A1 + (A2 - A1) / (1 + np.power(10.0, (LOGx0 - x) * p))


def _hill(x, Vmax, k, n):
    xn = np.power(np.abs(x), n)
    return Vmax * xn / (np.power(k, n) + xn)


def _hill1(x, START, END, k, n):
    xn = np.power(np.abs(x), n)
    return START + (END - START) * xn / (np.power(k, n) + xn)


def _michaelis(x, Vmax, Km):
    return Vmax * x / (Km + x)


def _sgompertz(x, a, xc, k):
    return a * np.exp(-np.exp(np.clip(-k * (x - xc), -700, 700)))


def _slogistic1(x, a, xc, k):
    return a / (1 + np.exp(np.clip(-k * (x - xc), -700, 700)))


def _gauss(x, y0, xc, w, A):
    return y0 + (A / (w * math.sqrt(math.pi / 2))) * np.exp(-2 * ((x - xc) / w) ** 2)


def _gaussamp(x, y0, xc, w, A):
    return y0 + A * np.exp(-((x - xc) ** 2) / (2 * w ** 2))


def _lorentz(x, y0, xc, w, A):
    return y0 + (2 * A / math.pi) * (w / (4 * (x - xc) ** 2 + w ** 2))


def _exp_init(x, y, sign):
    span = float(np.ptp(x)) or 1.0
    best = None
    for t in span * np.array([0.02, 0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1, 1.5, 2, 3, 5, 10]):
        e = np.exp(np.clip(sign * x / t, -700, 700))
        M = np.column_stack([np.ones_like(x), e])
        coef, *_ = np.linalg.lstsq(M, y, rcond=None)
        rss = float(np.sum((M @ coef - y) ** 2))
        if best is None or rss < best[0]:
            best = (rss, coef[0], coef[1], t)
    return [best[1], best[2], best[3]]


def _init_expdec1(x, y):
    return _exp_init(x, y, -1)


def _init_expgro1(x, y):
    return _exp_init(x, y, 1)


def _init_expdec2(x, y):
    y0, A, t = _exp_init(x, y, -1)
    return [y0, A / 2, t / 3, A / 2, t * 3]


def _init_allometric1(x, y):
    m = (x > 0) & (y > 0)
    if m.sum() >= 2:
        b, ln_a = np.polyfit(np.log(x[m]), np.log(y[m]), 1)
        return [math.exp(ln_a), b]
    return [1.0, 1.0]


def _sigmoid_init(x, y):
    o = np.argsort(x)
    xs, ys = x[o], y[o]
    k = max(1, len(xs) // 10)
    A1, A2 = float(np.mean(ys[:k])), float(np.mean(ys[-k:]))
    mid = (A1 + A2) / 2
    x0 = float(xs[np.argmin(np.abs(ys - mid))])
    return A1, A2, x0, float(np.ptp(xs)) or 1.0


def _init_boltzmann(x, y):
    A1, A2, x0, span = _sigmoid_init(x, y)
    return [A1, A2, x0, span / 10]


def _init_logistic(x, y):
    A1, A2, x0, _ = _sigmoid_init(x, y)
    if x0 <= 0:
        pos = x[x > 0]
        x0 = float(np.median(pos)) if pos.size else 1.0
    return [A1, A2, x0, 2.0]


def _init_doseresp(x, y):
    A1, A2, x0, span = _sigmoid_init(x, y)
    return [A1, A2, x0, 10 / (span * math.log(10))]


def _half_x(x, y, top):
    o = np.argsort(x)
    xs, ys = x[o], y[o]
    k = float(xs[np.argmin(np.abs(ys - top / 2))])
    if k <= 0:
        pos = xs[xs > 0]
        k = float(np.median(pos)) if pos.size else 1.0
    return k


def _init_hill(x, y):
    top = float(np.max(y))
    return [top, _half_x(x, y, top), 1.0]


def _init_hill1(x, y):
    A1, A2, x0, _ = _sigmoid_init(x, y)
    return [A1, A2, x0 if x0 > 0 else _half_x(x, y - A1, A2 - A1), 1.0]


def _init_michaelis(x, y):
    top = float(np.max(y))
    return [top, _half_x(x, y, top)]


def _init_sgrowth(x, y, g=None):
    A1, A2, x0, span = _sigmoid_init(x, y)
    if g is None:
        return [A2, x0, 10 / span]
    best = None
    lo, hi = float(np.min(x)), float(np.max(x))
    for xc in np.linspace(lo - 0.5 * span, hi + 0.5 * span, 25):
        for k in np.array([0.1, 0.2, 0.5, 1, 2, 5, 10, 20]) / span:
            with np.errstate(all="ignore"):
                b = g(x, xc, k)
                den = float(np.sum(b * b))
                if not np.isfinite(den) or den == 0:
                    continue
                a = float(np.sum(b * y)) / den
                rss = float(np.sum((a * b - y) ** 2))
            if np.isfinite(rss) and (best is None or rss < best[0]):
                best = (rss, a, xc, k)
    return [best[1], best[2], best[3]] if best else [A2, x0, 10 / span]


def _init_sgompertz(x, y):
    return _init_sgrowth(x, y, lambda t, xc, k: np.exp(-np.exp(-k * (t - xc))))


def _init_slogistic1(x, y):
    return _init_sgrowth(x, y, lambda t, xc, k: 1 / (1 + np.exp(-k * (t - xc))))


def _peak_init(x, y):
    o = np.argsort(x)
    xs, ys = x[o], y[o]
    k = max(1, len(xs) // 10)
    y0 = float(np.median(np.concatenate([ys[:k], ys[-k:]])))
    d = ys - y0
    i = int(np.argmax(np.abs(d)))
    h = float(d[i])
    above = np.where(np.abs(d) >= abs(h) / 2)[0]
    fwhm = float(xs[above[-1]] - xs[above[0]]) if above.size > 1 else float(np.ptp(xs)) / 10 or 1.0
    return y0, float(xs[i]), max(fwhm, 1e-12), h


def _init_gauss(x, y):
    y0, xc, fwhm, h = _peak_init(x, y)
    w = fwhm / math.sqrt(2 * math.log(2))
    return [y0, xc, w, h * w * math.sqrt(math.pi / 2)]


def _init_gaussamp(x, y):
    y0, xc, fwhm, h = _peak_init(x, y)
    return [y0, xc, fwhm / (2 * math.sqrt(2 * math.log(2))), h]


def _init_lorentz(x, y):
    y0, xc, fwhm, h = _peak_init(x, y)
    return [y0, xc, fwhm, h * math.pi * fwhm / 2]


INF = np.inf
NL_MODELS = {
    "ExpDec1": dict(f=_expdec1, p=["y0", "A1", "t1"], init=_init_expdec1,
                    eq="y = A1*exp(-x/t1) + y0", cat="Exponential"),
    "ExpDec2": dict(f=_expdec2, p=["y0", "A1", "t1", "A2", "t2"], init=_init_expdec2,
                    eq="y = A1*exp(-x/t1) + A2*exp(-x/t2) + y0", cat="Exponential"),
    "ExpGro1": dict(f=_expgro1, p=["y0", "A1", "t1"], init=_init_expgro1,
                    eq="y = A1*exp(x/t1) + y0", cat="Exponential"),
    "Allometric1": dict(f=_allometric1, p=["a", "b"], init=_init_allometric1,
                        eq="y = a*x^b", cat="Power"),
    "Boltzmann": dict(f=_boltzmann, p=["A1", "A2", "x0", "dx"], init=_init_boltzmann,
                      eq="y = A2 + (A1-A2)/(1 + exp((x-x0)/dx))", cat="Growth/Sigmoidal"),
    "Logistic": dict(f=_logistic, p=["A1", "A2", "x0", "p"], init=_init_logistic,
                     eq="y = A2 + (A1-A2)/(1 + (x/x0)^p)", cat="Growth/Sigmoidal",
                     bounds=([-INF, -INF, -INF, 0], [INF, INF, INF, INF])),
    "DoseResp": dict(f=_doseresp, p=["A1", "A2", "LOGx0", "p"], init=_init_doseresp,
                     eq="y = A1 + (A2-A1)/(1 + 10^((LOGx0-x)*p))", cat="Growth/Sigmoidal"),
    "Hill": dict(f=_hill, p=["Vmax", "k", "n"], init=_init_hill,
                 eq="y = Vmax*x^n/(k^n + x^n)", cat="Growth/Sigmoidal",
                 bounds=([-INF, 0, -INF], [INF, INF, INF])),
    "Hill1": dict(f=_hill1, p=["START", "END", "k", "n"], init=_init_hill1,
                  eq="y = START + (END-START)*x^n/(k^n + x^n)", cat="Growth/Sigmoidal",
                  bounds=([-INF, -INF, 0, -INF], [INF, INF, INF, INF])),
    "MichaelisMenten": dict(f=_michaelis, p=["Vmax", "Km"], init=_init_michaelis,
                            eq="y = Vmax*x/(Km + x)", cat="Growth/Sigmoidal"),
    "SGompertz": dict(f=_sgompertz, p=["a", "xc", "k"], init=_init_sgompertz,
                      eq="y = a*exp(-exp(-k*(x-xc)))", cat="Growth/Sigmoidal"),
    "Slogistic1": dict(f=_slogistic1, p=["a", "xc", "k"], init=_init_slogistic1,
                       eq="y = a/(1 + exp(-k*(x-xc)))", cat="Growth/Sigmoidal"),
    "Gauss": dict(f=_gauss, p=["y0", "xc", "w", "A"], init=_init_gauss,
                  eq="y = y0 + (A/(w*sqrt(PI/2)))*exp(-2*((x-xc)/w)^2)", cat="Peak Functions",
                  bounds=([-INF, -INF, 0, -INF], [INF, INF, INF, INF])),
    "GaussAmp": dict(f=_gaussamp, p=["y0", "xc", "w", "A"], init=_init_gaussamp,
                     eq="y = y0 + A*exp(-(x-xc)^2/(2*w^2))", cat="Peak Functions",
                     bounds=([-INF, -INF, 0, -INF], [INF, INF, INF, INF])),
    "Lorentz": dict(f=_lorentz, p=["y0", "xc", "w", "A"], init=_init_lorentz,
                    eq="y = y0 + (2*A/PI)*(w/(4*(x-xc)^2 + w^2))", cat="Peak Functions",
                    bounds=([-INF, -INF, 0, -INF], [INF, INF, INF, INF])),
}

MODEL_LIST = ["Linear", "Polynomial"] + list(NL_MODELS)


def _stats(y, yhat, w, n_par, centered=True, ref=0.0):
    n = len(y)
    dof = n - n_par
    rss = float(np.sum(w * (y - yhat) ** 2))
    if centered:
        ybar = float(np.sum(w * y) / np.sum(w))
        tss = float(np.sum(w * (y - ybar) ** 2))
        df_tot = n - 1
    else:
        tss = float(np.sum(w * (y - ref) ** 2))
        df_tot = n
    r2 = 1 - rss / tss if tss > 0 else float("nan")
    red = rss / dof if dof > 0 else float("nan")
    adj = 1 - (rss / dof) / (tss / df_tot) if dof > 0 and tss > 0 else float("nan")
    return {"n": n, "dof": dof, "rss": rss, "reduced_chisq": red, "r2": r2, "adj_r2": adj}


def _linear_ls(X, y, w, scale_err, weighted):
    sw = np.sqrt(w)
    # Column-scaled SVD of the weighted design: forming X^T W X squares the
    # condition number, and the rank cut then drops real directions (e.g. x ~ 1e7
    # with a narrow span). Scaling first keeps those directions above the cut.
    A = X * sw[:, None]
    norm = np.linalg.norm(A, axis=0)
    norm[norm == 0] = 1.0
    u, s, vt = np.linalg.svd(A / norm, full_matrices=False)
    keep = s > s.max() * max(A.shape) * np.finfo(float).eps if s.size else s > 0
    vs = vt[keep].T / s[keep]
    coef = (vs @ (u[:, keep].T @ (y * sw))) / norm
    yhat = X @ coef
    dof = len(y) - X.shape[1]
    rss = float(np.sum(w * (y - yhat) ** 2))
    xtwx_inv = (vs @ vs.T) / np.outer(norm, norm)
    s2 = rss / dof if dof > 0 else float("nan")
    cov = xtwx_inv * (s2 if (scale_err or not weighted) else 1.0)
    return coef, np.sqrt(np.clip(np.diag(cov), 0, None)), yhat, cov


def _cond(A):
    # A diagnostic must never fail the fit: SVD raises on nan/inf input (e.g. an
    # overflowing Jacobian), so report an unbounded condition number instead.
    A = np.asarray(A, float)
    if not np.all(np.isfinite(A)):
        return float("inf")
    try:
        with np.errstate(all="ignore"):
            # The solvers normalise columns, so the reported number must not depend on the units of x.
            norms = np.linalg.norm(A, axis=0) if A.ndim == 2 else None
            if norms is not None:
                A = A / np.where(norms > 0, norms, 1.0)
            c = float(np.linalg.cond(A))
    except np.linalg.LinAlgError:
        return float("inf")
    return c if np.isfinite(c) else float("inf")


def _grad_step(v):
    return 1e-6 * max(abs(v), 1e-3)


def _num_grad(f, t, p, free):
    G = np.empty((len(t), len(free)))
    for k, j in enumerate(free):
        h = _grad_step(p[j])
        pp, pm = list(p), list(p)
        pp[j] += h
        pm[j] -= h
        G[:, k] = (np.asarray(f(t, *pp), float) - np.asarray(f(t, *pm), float)) / (2 * h)
    return G


# How far the smallest singular value must stand above the rounding error of the numeric Jacobian.
# The solver differentiates with a smaller step, so its own Jacobian is much noisier than this one.
NOISE_MARGIN = 1e3


def _grad_cond(f, t, p, free, sw=1.0):
    """Condition number of the Jacobian, or inf where rounding error alone could explain its smallest singular value.

    Rounding error gives a singular numeric Jacobian a large but finite condition number, so parameters that
    the data cannot tell apart (b and c in b*c*x) would otherwise look identifiable.
    """
    with np.errstate(all="ignore"):
        G = _num_grad(f, t, p, free) * np.reshape(sw, (-1, 1))
        c = _cond(G)
        size = np.linalg.norm(np.asarray(f(t, *p), float) * sw)
        steps = np.array([_grad_step(p[j]) for j in free])
        noise = np.linalg.norm(np.finfo(float).eps * size / steps / np.linalg.norm(G, axis=0))
        return c if c * noise * NOISE_MARGIN < 1 else float("inf")


def fit(x, y, cfg, yerr=None):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    n_all = len(y)
    ok = np.isfinite(x) & np.isfinite(y)
    weighted = cfg.get("weight") == "instrumental" and yerr is not None
    if weighted:
        yerr = np.asarray(yerr, float)
        ok &= np.isfinite(yerr) & (yerr > 0)
    rng = cfg.get("range") or [None, None]
    if rng[0] is not None:
        ok &= x >= float(rng[0])
    if rng[1] is not None:
        ok &= x <= float(rng[1])
    ok_idx = np.flatnonzero(ok)
    x, y = x[ok], y[ok]
    w = 1 / yerr[ok] ** 2 if weighted else np.ones_like(y)
    fixed_cfg = cfg.get("fixed") if isinstance(cfg.get("fixed"), dict) else {}
    grad = None
    cov = None
    scale_err = cfg.get("scale_err", True)
    model = cfg.get("model", "Linear")
    out = {"model": model, "weight": "Instrumental" if weighted else "No Weighting"}

    try:
        if model == "Linear":
            fix = cfg.get("fix_intercept")
            if fix is None or fix == "":
                X = np.column_stack([np.ones_like(x), x])
                need = 3
            else:
                fix = float(fix)
                X = x[:, None]
                need = 2
            if len(x) < need:
                raise ValueError(f"At least {need} data points are required.")
            diag = {"cond": _cond(X * np.sqrt(w)[:, None])}
            if fix is None or fix == "":
                coef, se, yhat, cov = _linear_ls(X, y, w, scale_err, weighted)
                params = [("Intercept", coef[0], se[0]), ("Slope", coef[1], se[1])]
                st = _stats(y, yhat, w, 2)
                b = coef[1]
                st["pearson_r"] = math.copysign(math.sqrt(max(st["r2"], 0)), b)
                func = lambda t: coef[0] + coef[1] * t
                grad = lambda t: np.column_stack([np.ones_like(t), t])
            else:
                coef, se, yhat, cov = _linear_ls(X, y - fix, w, scale_err, weighted)
                yhat = yhat + fix
                params = [("Intercept", fix, 0.0), ("Slope", coef[0], se[0])]
                st = _stats(y, yhat, w, 1, centered=False, ref=fix)
                func = lambda t: fix + coef[0] * t
                grad = lambda t: np.asarray(t, float)[:, None]
            out["equation"] = "y = a + b*x"
        elif model == "Polynomial":
            order = int(cfg.get("order", 2))
            if not 1 <= order <= 9:
                raise ValueError("Polynomial order must be between 1 and 9")
            if len(x) <= order + 1:
                raise ValueError(f"At least {order + 2} data points are required.")
            X = np.vander(x, order + 1, increasing=True)
            diag = {"cond": _cond(X * np.sqrt(w)[:, None])}
            coef, se, yhat, cov = _linear_ls(X, y, w, scale_err, weighted)
            params = [("Intercept", coef[0], se[0])] + [(f"B{k}", coef[k], se[k]) for k in range(1, order + 1)]
            st = _stats(y, yhat, w, order + 1)
            func = lambda t: np.vander(np.atleast_1d(t), order + 1, increasing=True) @ coef
            grad = lambda t: np.vander(np.atleast_1d(t), order + 1, increasing=True)
            out["equation"] = "y = Intercept + " + " + ".join(f"B{k}*x^{k}" for k in range(1, order + 1))
        elif model in NL_MODELS or model == "User":
            m = NL_MODELS[model] if model in NL_MODELS else user_model(cfg)
            if model == "User":
                out["model"] = str((cfg.get("user") or {}).get("name") or "User")
            names = m["p"]
            npar = len(names)
            fixed = {}
            for k, v in fixed_cfg.items():
                if k in names and v is not None and v != "":
                    fixed[k] = float(v)
            free = [j for j, nm in enumerate(names) if nm not in fixed]
            if not free:
                raise ValueError("Cannot fix all parameters")
            if len(x) <= len(free):
                raise ValueError(f"At least {len(free) + 1} data points are required.")
            p0 = cfg.get("init") or m["init"](x, y)
            p0 = [float(v) for v in p0]
            for j, nm in enumerate(names):
                if nm in fixed:
                    p0[j] = fixed[nm]
            lo, hi = m.get("bounds", ([-INF] * npar, [INF] * npar))
            p0 = [min(max(v, l + 1e-12 if np.isfinite(l) else v), h) if j in free else v
                  for j, (v, l, h) in enumerate(zip(p0, lo, hi))]
            full = list(p0)

            def f_free(t, *pf):
                q = list(full)
                for k, j in enumerate(free):
                    q[j] = pf[k]
                return m["f"](t, *q)

            sigma = 1 / np.sqrt(w) if weighted else None
            pf, pcov, info, _, ier = curve_fit(f_free, x, y, p0=[p0[j] for j in free], sigma=sigma,
                                           bounds=([lo[j] for j in free], [hi[j] for j in free]),
                                           absolute_sigma=weighted and not scale_err, maxfev=20000, full_output=True)
            popt = np.array(full, float)
            popt[free] = pf
            se = np.zeros(npar)
            se[free] = np.sqrt(np.clip(np.diag(pcov), 0, None)) if np.all(np.isfinite(pcov)) else np.nan
            cov = pcov
            if model == "ExpDec2" and not fixed and popt[2] > popt[4]:
                order_idx = [0, 3, 4, 1, 2]
                popt, se = popt[order_idx], np.asarray(se)[order_idx]
                cov = pcov[np.ix_(order_idx, order_idx)]
            yhat = m["f"](x, *popt)
            params = [(nm, popt[j], se[j], nm in fixed) for j, nm in enumerate(names)]
            st = _stats(y, yhat, w, len(free))
            func = lambda t: m["f"](t, *popt)
            free_now = [j for j, nm in enumerate(names) if nm not in fixed]
            grad = lambda t: _num_grad(m["f"], np.asarray(t, float), list(popt), free_now)
            # A covariance of inf means the Jacobian was rank deficient: the parameters are not identifiable.
            diag = {"converged": ier in (1, 2, 3, 4) and bool(np.all(np.isfinite(pcov))), "iterations": int(info["nfev"]),
                    "cond": _grad_cond(m["f"], x, list(popt), free_now, np.sqrt(w))}
            out["equation"] = m["eq"]
        else:
            raise ValueError(f"Unknown model: {model}")
    except Exception as e:
        out["error"] = str(e)
        return out

    out["params"] = [{"name": p[0], "value": float(p[1]), "se": float(p[2]), **({"fixed": True} if len(p) > 3 and p[3] else {})}
                     for p in params]
    if model == "User" and (cfg.get("user") or {}).get("derived"):
        out["derived"] = derived_values(cfg, [p["value"] for p in out["params"]])
    out["diag"] = diag
    out["stats"] = st
    res_full = np.full(n_all, np.nan)
    res_full[ok_idx] = y - yhat
    out["residuals"] = [float(v) if np.isfinite(v) else None for v in res_full]
    xmin, xmax = float(np.min(x)), float(np.max(x))
    if cfg.get("xscale") == "log" and xmin > 0:
        xc = np.geomspace(xmin, xmax, N_CURVE)
    else:
        xc = np.linspace(xmin, xmax, N_CURVE)
    with np.errstate(all="ignore"):
        yc = np.asarray(func(xc), float)
    clean = lambda a: [float(v) if np.isfinite(v) else None for v in np.asarray(a, float).tolist()]
    out["curve"] = {"x": xc.tolist(), "y": clean(yc)}
    want_c, want_p = bool(cfg.get("conf_band")), bool(cfg.get("pred_band"))
    dof = st["dof"]
    if (want_c or want_p) and grad is not None and cov is not None and dof > 0 and np.all(np.isfinite(cov)):
        level = float(cfg.get("band_level") or 95)
        level = min(max(level, 50.0), 99.99)
        tv = float(t_dist.ppf(1 - (1 - level / 100) / 2, dof))
        with np.errstate(all="ignore"):
            G = np.asarray(grad(xc), float)
            var_mean = np.einsum("ij,jk,ik->i", G, np.asarray(cov, float), G)
            s2 = st["reduced_chisq"] if (scale_err or not weighted) else 1.0
            if want_c:
                d = tv * np.sqrt(np.clip(var_mean, 0, None))
                out["curve"]["lcb"], out["curve"]["ucb"] = clean(yc - d), clean(yc + d)
            if want_p:
                d = tv * np.sqrt(np.clip(var_mean + s2, 0, None))
                out["curve"]["lpb"], out["curve"]["upb"] = clean(yc - d), clean(yc + d)
        out["band_level"] = level
    return out


def fmt(v, sig=6):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "--"
    if v == 0:
        return "0"
    return f"{v:.{sig}g}"


def fmt5(v):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "--"
    if v != 0 and not (1e-3 <= abs(v) < 1e7):
        m, e = f"{v:.5E}".split("E")
        return f"{m.rstrip('0').rstrip('.')}E{int(e)}"
    s = f"{v:.5f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def table_rows(res, plot_name, style=None):
    if "error" in res:
        return [("Plot", plot_name), ("Error", res["error"])]
    st = res["stats"]
    if style == "dialog":
        rows = [("Equation", res["equation"]), ("Plot", plot_name)]
        if res["model"] not in ("Linear", "Polynomial"):
            rows.insert(0, ("Model", res["model"]))
        for p in res["params"]:
            rows.append((p["name"], f"{fmt5(p['value'])} (Fixed)" if p.get("fixed") else f"{fmt5(p['value'])} ± {fmt5(p['se'])}"))
        return rows + [("R-Square (COD)", fmt5(st["r2"])), ("Adj. R-Square", fmt5(st["adj_r2"]))]
    rows = [("Plot", plot_name)]
    if res["model"] not in ("Linear", "Polynomial"):
        rows.insert(0, ("Model", res["model"]))
    rows.append(("Equation", res["equation"]))
    rows.append(("Weight", res["weight"]))
    for p in res["params"]:
        rows.append((p["name"], f"{fmt(p['value'])} (Fixed)" if p.get("fixed") else f"{fmt(p['value'])} ± {fmt(p['se'])}"))
    if res["model"] == "Linear":
        rows.append(("Residual Sum of Squares", fmt(st["rss"])))
        if "pearson_r" in st:
            rows.append(("Pearson's r", fmt(st["pearson_r"])))
    else:
        rows.append(("Reduced Chi-Sqr", fmt(st["reduced_chisq"])))
    rows.append(("R-Square (COD)", fmt(st["r2"])))
    rows.append(("Adj. R-Square", fmt(st["adj_r2"])))
    return rows


GLOBAL_DERIVED = {"ExpDec1": [("k", lambda p: 1 / p["t1"], lambda p, se: se["t1"] / p["t1"] ** 2),
                              ("thalf", lambda p: p["t1"] * math.log(2), lambda p, se: se["t1"] * math.log(2))]}


def global_fit(datasets, model, shared=(), fixed=None, init=None, user=None, maxfev=20000):
    from scipy.optimize import least_squares
    from scipy.stats import f as f_dist
    m = NL_MODELS[model] if model in NL_MODELS else user_model({"user": user})
    names = list(m["p"])
    fixed = {k: float(v) for k, v in (fixed or {}).items() if k in names}
    shared = [s for s in shared if s in names and s not in fixed]
    D = []
    for x, y in datasets:
        x, y = np.asarray(x, float), np.asarray(y, float)
        ok = np.isfinite(x) & np.isfinite(y)
        D.append((x[ok], y[ok]))
    if not D or any(len(x) < 2 for x, _ in D):
        raise ValueError("Each dataset must have at least 2 points")
    p0 = []
    for i, (x, y) in enumerate(D):
        g = (init or [None] * len(D))[i] if init and i < len(init) else None
        if g:
            v = [float(g.get(nm, 1.0)) for nm in names]
        else:
            try:
                v = list(map(float, m["init"](x, y))) if m.get("init") else [1.0] * len(names)
            except Exception:
                v = [1.0] * len(names)
        p0.append(v)
    slots = []
    idx = {}
    for i in range(len(D)):
        for j, nm in enumerate(names):
            if nm in fixed:
                continue
            key = ("*", nm) if nm in shared else (i, nm)
            if key not in idx:
                idx[key] = len(slots)
                slots.append(p0[0][j] if nm in shared else p0[i][j])

    def unpack(q):
        return [[fixed[nm] if nm in fixed else q[idx[("*", nm) if nm in shared else (i, nm)]] for nm in names] for i in range(len(D))]

    def resid(q):
        P = unpack(q)
        with np.errstate(all="ignore"):
            r = np.concatenate([np.asarray(m["f"](x, *P[i]), float) - y for i, (x, y) in enumerate(D)])
        return np.where(np.isfinite(r), r, 1e10)
    q0 = np.array(slots, float)
    sol = least_squares(resid, q0, method="lm", max_nfev=maxfev, xtol=1e-15, ftol=1e-15, gtol=1e-15)
    q = sol.x
    r = resid(q)
    J = sol.jac
    n = len(r)
    npar = len(q)
    dof = n - npar
    rss = float(r @ r)
    red = rss / dof if dof > 0 else float("nan")
    try:
        # Column-scaled SVD of J avoids squaring its condition number as J^T J would.
        jn = np.linalg.norm(J, axis=0)
        jn[jn == 0] = 1.0
        _, js, jvt = np.linalg.svd(J / jn, full_matrices=False)
        jk = js > js.max() * max(J.shape) * np.finfo(float).eps if js.size else js > 0
        jv = jvt[jk].T / js[jk]
        cov = (jv @ jv.T) / np.outer(jn, jn) * red
        se = np.sqrt(np.clip(np.diag(cov), 0, None))
    except Exception:
        se = np.full(npar, np.nan)
    tc = lambda t: float(2 * t_dist.sf(abs(t), dof)) if dof > 0 else None
    P = unpack(q)
    y_all = np.concatenate([y for _, y in D])
    cond = _grad_cond(lambda _, *v: resid(v) + y_all, r, list(q), range(npar))
    out, der, per, yh = [], [], [], []
    for i, (x, y) in enumerate(D):
        rows = []
        pv, ps = {}, {}
        for j, nm in enumerate(names):
            if nm in fixed:
                rows.append({"name": nm, "value": fixed[nm], "se": 0.0, "t": None, "prob": None, "fixed": True, "shared": False})
                pv[nm], ps[nm] = fixed[nm], 0.0
                continue
            k = idx[("*", nm) if nm in shared else (i, nm)]
            t = q[k] / se[k] if se[k] else None
            rows.append({"name": nm, "value": float(q[k]), "se": float(se[k]), "t": t, "prob": tc(t) if t is not None else None,
                         "fixed": False, "shared": nm in shared})
            pv[nm], ps[nm] = float(q[k]), float(se[k])
        out.append(rows)
        der.append([{"name": dn, "value": float(fv(pv)), "se": float(fs(pv, ps))} for dn, fv, fs in GLOBAL_DERIVED.get(model, [])])
        yhat = np.asarray(m["f"](x, *P[i]), float)
        yh.append(yhat)
        ri = float(np.sum((y - yhat) ** 2))
        ti = float(np.sum((y - y.mean()) ** 2))
        per.append({"n": len(y), "rss": ri, "r2": 1 - ri / ti if ti > 0 else float("nan")})
    tss = float(np.sum((y_all - y_all.mean()) ** 2))
    unc = float(np.sum(y_all ** 2))
    glob = {"n": n, "dof": dof, "reduced_chisq": red, "rss": rss, "r2": 1 - rss / tss if tss > 0 else float("nan"),
            "adj_r2": 1 - red / (tss / (n - 1)) if tss > 0 and dof > 0 else float("nan"), "converged": bool(sol.success)}
    dfr = npar - 1
    msr = (tss - rss) / dfr if dfr > 0 else float("nan")
    fv_ = msr / red if dfr > 0 and red > 0 else float("nan")
    anova = [{"name": "Regression", "df": dfr, "ss": tss - rss, "ms": msr, "f": fv_, "prob": float(f_dist.sf(fv_, dfr, dof)) if fv_ == fv_ else None},
             {"name": "Residual", "df": dof, "ss": rss, "ms": red},
             {"name": "Uncorrected Total", "df": n, "ss": unc}, {"name": "Corrected Total", "df": n - 1, "ss": tss}]
    return {"model": model, "names": names, "shared": shared, "params": out, "derived": der, "stats": {"per": per, "global": glob},
            "anova": anova, "yhat": yh, "data": D, "values": P,
            "diag": {"converged": bool(sol.success), "iterations": int(sol.nfev), "cond": cond}}
