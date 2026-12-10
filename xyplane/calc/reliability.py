"""Reliability calculations: pure functions on arrays, no plotting.

Conventions
- `times` are positive. `censored` is a boolean array, True = right-censored
  (suspension). Omitted means all observations are failures.
- Distribution names: "weibull" (beta, eta), "lognormal" (mu, sigma of ln t),
  "exponential" (mean). Parameters travel as plain dicts.
- Results are dicts of floats and numpy arrays.
- Confidence intervals are two-sided and use `conf` (default 0.95).

Methods that need a choice are described in the docstring of the function.
"""
import math

import numpy as np
from scipy import optimize
from scipy import stats as sps

DISTS = ("weibull", "lognormal", "exponential")
PARAM_NAMES = {"weibull": ("beta", "eta"), "lognormal": ("mu", "sigma"), "exponential": ("mean",)}
# Parameters estimated on the log scale keep their intervals positive.
_LOG_PARAM = {"weibull": (True, True), "lognormal": (False, True), "exponential": (True,)}
BOLTZMANN_EV = 8.617333262e-5


def _clean(times, censored=None):
    t = np.asarray(times, float).ravel()
    if censored is None:
        c = np.zeros(len(t), bool)
    else:
        c = np.asarray(censored, bool).ravel()
    if len(c) != len(t):
        raise ValueError("times and censored must have the same length")
    if len(t) == 0:
        raise ValueError("no data")
    if not np.all(np.isfinite(t)) or np.any(t <= 0):
        raise ValueError("times must be finite and positive")
    return t, c


def _check_dist(dist):
    if dist not in DISTS:
        raise ValueError("dist must be one of %s" % (DISTS,))


def _z(conf):
    return float(sps.norm.ppf(1 - (1 - conf) / 2))


def _frozen(dist, p):
    if dist == "weibull":
        return sps.weibull_min(p["beta"], scale=p["eta"])
    if dist == "lognormal":
        return sps.lognorm(p["sigma"], scale=math.exp(p["mu"]))
    _check_dist(dist)
    return sps.expon(scale=p["mean"])


def _to_theta(dist, p):
    if dist == "weibull":
        return np.array([math.log(p["beta"]), math.log(p["eta"])])
    if dist == "lognormal":
        return np.array([p["mu"], math.log(p["sigma"])])
    return np.array([math.log(p["mean"])])


def _from_theta(dist, th):
    if dist == "weibull":
        return {"beta": math.exp(th[0]), "eta": math.exp(th[1])}
    if dist == "lognormal":
        return {"mu": float(th[0]), "sigma": math.exp(th[1])}
    return {"mean": math.exp(th[0])}


def _num_grad(f, th, h=1e-5):
    th = np.asarray(th, float)
    g = np.zeros(len(th))
    for i in range(len(th)):
        d = np.zeros(len(th))
        d[i] = h * max(1.0, abs(th[i]))
        g[i] = (f(th + d) - f(th - d)) / (2 * d[i])
    return g


def _num_hess(f, th, h=1e-4):
    th = np.asarray(th, float)
    k = len(th)
    step = h * np.maximum(1.0, np.abs(th))
    f0 = f(th)
    H = np.zeros((k, k))
    for i in range(k):
        ei = np.zeros(k)
        ei[i] = step[i]
        H[i, i] = (f(th + ei) - 2 * f0 + f(th - ei)) / step[i] ** 2
        for j in range(i + 1, k):
            ej = np.zeros(k)
            ej[j] = step[j]
            H[i, j] = H[j, i] = (f(th + ei + ej) - f(th + ei - ej)
                                 - f(th - ei + ej) + f(th - ei - ej)) / (4 * step[i] * step[j])
    return H


def _cov_from_hess(H):
    # A non-positive-definite Hessian means the likelihood is flat or the
    # estimate sits on a boundary. Return NaN instead of a misleading interval.
    k = len(H)
    try:
        if not np.all(np.linalg.eigvalsh((H + H.T) / 2) > 0):
            raise np.linalg.LinAlgError
        return np.linalg.inv(H)
    except np.linalg.LinAlgError:
        return np.full((k, k), np.nan)


def loglikelihood(dist, params, times, censored=None):
    """Log-likelihood with right censoring."""
    t, c = _clean(times, censored)
    fr = _frozen(dist, params)
    with np.errstate(all="ignore"):
        ll = float(np.sum(fr.logpdf(t[~c])) + np.sum(fr.logsf(t[c])))
    return ll if np.isfinite(ll) else -np.inf


def _nll_theta(dist, t, c):
    def f(th):
        ll = loglikelihood(dist, _from_theta(dist, th), t, c)
        return -ll if np.isfinite(ll) else 1e300
    return f


def prob_transform(dist, F):
    """Probability-paper ordinate of cumulative probability F."""
    F = np.asarray(F, float)
    with np.errstate(all="ignore"):
        if dist == "weibull":
            return np.log(-np.log1p(-F))
        if dist == "lognormal":
            return sps.norm.ppf(F)
        _check_dist(dist)
        return -np.log1p(-F)


def prob_inverse(dist, y):
    """Cumulative probability from a probability-paper ordinate."""
    y = np.asarray(y, float)
    with np.errstate(all="ignore"):
        if dist == "weibull":
            return -np.expm1(-np.exp(y))
        if dist == "lognormal":
            return sps.norm.cdf(y)
        _check_dist(dist)
        return -np.expm1(-y)


def _x_coord(dist, t):
    return np.log(t) if dist in ("weibull", "lognormal") else np.asarray(t, float)


def rank_positions(times, censored=None):
    """Failure plotting positions.

    Benard median rank (i - 0.3) / (n + 0.4). With censoring, i is the Johnson
    adjusted rank. Failures sort before suspensions at equal times.
    Returns dict with failure times `t`, adjusted `rank`, and `F`.
    """
    t, c = _clean(times, censored)
    n = len(t)
    order = np.lexsort((c.astype(int), t))
    ts, cs = t[order], c[order]
    prev = 0.0
    tf, rk = [], []
    for i in range(n):
        if cs[i]:
            continue
        prev += (n + 1 - prev) / (1 + n - i)
        tf.append(ts[i])
        rk.append(prev)
    rk = np.array(rk)
    return {"t": np.array(tf), "rank": rk, "F": (rk - 0.3) / (n + 0.4)}


def _weibull_mle(t, c):
    lt = np.log(t)
    lmax = lt.max()
    lf = lt[~c]
    r = len(lf)

    def g(b):
        w = np.exp(b * (lt - lmax))
        return np.sum(w * lt) / np.sum(w) - 1.0 / b - lf.mean()

    try:
        beta = optimize.brentq(g, 1e-3, 1e3, xtol=1e-12, rtol=1e-12)
    except ValueError:
        raise ValueError("Weibull MLE does not exist for these data") from None
    w = np.exp(beta * (lt - lmax))
    eta = math.exp(lmax + math.log(np.sum(w) / r) / beta)
    return {"beta": beta, "eta": eta}


def _lognormal_mle(t, c):
    lt = np.log(t)
    if np.ptp(lt[~c]) == 0:
        raise ValueError("times have no spread")
    if not c.any():
        return {"mu": float(lt.mean()), "sigma": float(lt.std())}
    lf = lt[~c]
    start = np.array([lf.mean(), math.log(max(lf.std(), 1e-3))])
    f = _nll_theta("lognormal", t, c)
    res = optimize.minimize(f, start, method="Nelder-Mead",
                            options={"xatol": 1e-10, "fatol": 1e-12, "maxiter": 4000})
    res = optimize.minimize(f, res.x, method="BFGS")
    return _from_theta("lognormal", res.x)


def _rank_regression(dist, t, c, method):
    pos = rank_positions(t, c)
    tf, F = pos["t"], pos["F"]
    x, y = _x_coord(dist, tf), prob_transform(dist, F)
    if dist == "exponential":
        if method == "rry":
            mean = np.sum(x * x) / np.sum(x * y)
        else:
            mean = np.sum(x * y) / np.sum(y * y)
        r2 = float(np.corrcoef(x, y)[0, 1] ** 2) if len(x) > 1 else float("nan")
        return {"mean": float(mean)}, r2
    if len(x) < 2:
        raise ValueError("rank regression needs at least 2 failures")
    r2 = float(np.corrcoef(x, y)[0, 1] ** 2)
    if method == "rry":
        s, i = np.polyfit(x, y, 1)
        if s <= 0:
            raise ValueError("rank regression gave a non-positive slope")
        shape, loc = 1.0 / s, -i / s
    else:
        s, i = np.polyfit(y, x, 1)
        if s <= 0:
            raise ValueError("rank regression gave a non-positive slope")
        shape, loc = s, i
    if dist == "weibull":
        return {"beta": float(1.0 / shape), "eta": float(math.exp(loc))}, r2
    return {"mu": float(loc), "sigma": float(shape)}, r2


def _bp_from_theta(dist, p):
    def f(th):
        return math.log(float(_frozen(dist, _from_theta(dist, th)).ppf(p)))
    return f


def fit_life(times, censored=None, dist="weibull", method="mle", conf=0.95, bp=(0.1,)):
    """Fit a life distribution.

    method: "mle" (maximum likelihood), "rry" (rank regression of y on x),
    "rrx" (rank regression of x on y). Rank regression uses Benard ranks with
    Johnson adjustment for censoring.
    Intervals are Wald intervals from the observed information at the
    estimate (log scale for positive parameters), for every method.
    `bp` lists failure fractions p (0.1 gives B10). Bp intervals use the delta
    method on ln(t_p).
    Returns dict: dist, method, params, ci {name: (lo, hi)}, loglik, aic, bic,
    n, n_fail, n_cens, bp {p: {t, lo, hi}}, cov_theta, r2 (rank regression).
    """
    _check_dist(dist)
    t, c = _clean(times, censored)
    r = int((~c).sum())
    need = 1 if dist == "exponential" else 2
    if r < need:
        raise ValueError("need at least %d failure(s) for %s" % (need, dist))
    r2 = None
    if method == "mle":
        if dist == "weibull":
            params = _weibull_mle(t, c)
        elif dist == "lognormal":
            params = _lognormal_mle(t, c)
        else:
            params = {"mean": float(t.sum() / r)}
    elif method in ("rrx", "rry"):
        params, r2 = _rank_regression(dist, t, c, method)
    else:
        raise ValueError("method must be mle, rrx or rry")

    theta = _to_theta(dist, params)
    nll = _nll_theta(dist, t, c)
    cov = _cov_from_hess(_num_hess(nll, theta))
    z = _z(conf)
    se = np.sqrt(np.diag(cov))
    ci = {}
    for i, name in enumerate(PARAM_NAMES[dist]):
        if _LOG_PARAM[dist][i]:
            ci[name] = (math.exp(theta[i] - z * se[i]), math.exp(theta[i] + z * se[i]))
        else:
            ci[name] = (float(theta[i] - z * se[i]), float(theta[i] + z * se[i]))
    ll = loglikelihood(dist, params, t, c)
    k = len(theta)
    bps = {}
    for p in bp:
        f = _bp_from_theta(dist, p)
        lt = f(theta)
        g = _num_grad(f, theta)
        s = math.sqrt(max(float(g @ cov @ g), 0.0)) if np.all(np.isfinite(cov)) else float("nan")
        bps[p] = {"t": math.exp(lt), "lo": math.exp(lt - z * s), "hi": math.exp(lt + z * s)}
    out = {"dist": dist, "method": method, "params": params, "ci": ci, "loglik": ll,
           "aic": 2 * k - 2 * ll, "bic": k * math.log(len(t)) - 2 * ll,
           "n": len(t), "n_fail": r, "n_cens": int(c.sum()), "bp": bps, "cov_theta": cov}
    if r2 is not None:
        out["r2"] = r2
    return out


def bp_life(dist, params, p=0.1):
    """Time by which fraction p has failed. Weibull: eta * (-ln(1-p))^(1/beta)."""
    return float(_frozen(dist, params).ppf(p))


def life_functions(dist, params, t):
    """R(t), F(t), pdf(t) and hazard h(t) as arrays."""
    t = np.asarray(t, float)
    fr = _frozen(dist, params)
    with np.errstate(all="ignore"):
        pdf = fr.pdf(t)
        R = fr.sf(t)
        h = np.exp(fr.logpdf(t) - fr.logsf(t))
    return {"t": t, "R": R, "F": fr.cdf(t), "pdf": pdf, "h": h}


def anderson_darling(times, censored, dist, params):
    """Anderson-Darling A^2 of the failures against the fitted distribution.

    With censoring the statistic uses the failures only. It is then an
    indicator for ranking distributions on the same data, not a test value.
    """
    t, c = _clean(times, censored)
    tf = np.sort(t[~c])
    n = len(tf)
    if n < 2:
        raise ValueError("need at least 2 failures")
    F = np.clip(_frozen(dist, params).cdf(tf), 1e-12, 1 - 1e-12)
    i = np.arange(1, n + 1)
    return float(-n - np.sum((2 * i - 1) * (np.log(F) + np.log1p(-F[::-1]))) / n)


def compare_distributions(times, censored=None, dists=DISTS, conf=0.95):
    """MLE fit of each distribution with loglik, AIC, BIC and A^2.

    Returns {"results": [...sorted by AIC...], "best": name}. Each entry holds
    the fit_life dict plus "ad" and "delta_aic".
    """
    t, c = _clean(times, censored)
    rows = []
    for d in dists:
        f = fit_life(t, c, dist=d, method="mle", conf=conf)
        f["ad"] = anderson_darling(t, c, d, f["params"])
        rows.append(f)
    rows.sort(key=lambda r: r["aic"])
    for r in rows:
        r["delta_aic"] = r["aic"] - rows[0]["aic"]
    return {"results": rows, "best": rows[0]["dist"]}


def _w_and_grad(dist, theta, x):
    # w is linear in the plot ordinate for Weibull and lognormal. For the
    # exponential, w = ln(ordinate), so the band stays positive.
    if dist == "weibull":
        w = math.exp(theta[0]) * (x - theta[1])
        return w, np.column_stack([w, np.full_like(x, -math.exp(theta[0]))])
    if dist == "lognormal":
        s = math.exp(-theta[1])
        w = (x - theta[0]) * s
        return w, np.column_stack([np.full_like(x, -s), -w])
    return x - theta[0], np.full((len(x), 1), -1.0)


def probability_plot(times, censored=None, dist="weibull", method="mle", conf=0.95,
                     n_line=100, t_range=None):
    """Arrays for a probability plot. Nothing is drawn.

    Returns dict:
      t, F, rank       failure points (Benard, Johnson-adjusted if censored)
      x, y             point coordinates on probability paper
      line             {t, x, y}: fitted line over t_range (default 0.5*min to
                       1.5*max of all times, log spaced)
      band             {y_lo, y_hi, F_lo, F_hi}: pointwise two-sided bounds on
                       the line from the parameter covariance (delta method)
      fit              the fit_life result
    """
    t, c = _clean(times, censored)
    fit = fit_life(t, c, dist=dist, method=method, conf=conf)
    pos = rank_positions(t, c)
    lo, hi = t_range if t_range else (0.5 * t.min(), 1.5 * t.max())
    tl = np.geomspace(lo, hi, n_line)
    xl = _x_coord(dist, tl)
    theta = _to_theta(dist, fit["params"])
    # Exponential w uses ln t, not t.
    xw = np.log(tl) if dist == "exponential" else xl
    w, g = _w_and_grad(dist, theta, xw)
    cov = fit["cov_theta"]
    se = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", g, cov, g), 0.0))
    z = _z(conf)
    if dist == "exponential":
        y = np.exp(w)
        ylo, yhi = np.exp(w - z * se), np.exp(w + z * se)
    else:
        y = w
        ylo, yhi = w - z * se, w + z * se
    return {"t": pos["t"], "F": pos["F"], "rank": pos["rank"],
            "x": _x_coord(dist, pos["t"]), "y": prob_transform(dist, pos["F"]),
            "line": {"t": tl, "x": xl, "y": y},
            "band": {"y_lo": ylo, "y_hi": yhi,
                     "F_lo": prob_inverse(dist, ylo), "F_hi": prob_inverse(dist, yhi)},
            "fit": fit}


def _stress_x(model, stress, temp_unit):
    s = np.asarray(stress, float)
    if model == "arrhenius":
        if temp_unit not in ("C", "K"):
            raise ValueError("temp_unit must be C or K")
        tk = s + 273.15 if temp_unit == "C" else s
        if np.any(tk <= 0):
            raise ValueError("temperature must be above absolute zero")
        return 1.0 / tk
    if model == "inverse_power":
        if np.any(s <= 0):
            raise ValueError("stress must be positive")
        return np.log(s)
    raise ValueError("model must be arrhenius or inverse_power")


def _al_nll(dist, lt, c, z):
    fail = ~c

    def f(th):
        lnL = th[0] + th[1] * z
        sh = math.exp(th[2])
        with np.errstate(all="ignore"):
            if dist == "weibull":
                w = np.exp(sh * (lt - lnL))
                ll = np.sum((th[2] + sh * (lt - lnL) - lt - w)[fail]) - np.sum(w[c])
            else:
                u = (lt - lnL) / sh
                ll = np.sum((-lt - th[2] + sps.norm.logpdf(u))[fail]) + np.sum(sps.norm.logsf(u[c]))
        return -ll if np.isfinite(ll) else 1e300
    return f


def _al_logquantile(dist, p):
    q = math.log(-math.log1p(-p)) if dist == "weibull" else float(sps.norm.ppf(p))

    def f(th, zu):
        lnL = th[0] + th[1] * zu
        return lnL + q / math.exp(th[2]) if dist == "weibull" else lnL + q * math.exp(th[2])
    return f


def extrapolate_life(fit, stress, bp=(0.1,), conf=0.95):
    """Life at a stress level from an accelerated_life fit.

    Returns dict: stress, scale (Weibull eta, lognormal median), scale_ci,
    bp {p: {t, lo, hi}}. Intervals are delta-method on the log scale.
    """
    x = float(_stress_x(fit["model"], stress, fit["temp_unit"]))
    zu = (x - fit["x0"]) / fit["xs"]
    th, cov, z = fit["theta_scaled"], fit["cov_scaled"], _z(conf)

    def ci_of(f):
        v = f(th)
        g = _num_grad(f, th)
        s = math.sqrt(max(float(g @ cov @ g), 0.0)) if np.all(np.isfinite(cov)) else float("nan")
        return math.exp(v), math.exp(v - z * s), math.exp(v + z * s)

    s0, s_lo, s_hi = ci_of(lambda t_: t_[0] + t_[1] * zu)
    out = {"stress": stress, "scale": s0, "scale_ci": (s_lo, s_hi), "bp": {}}
    for p in bp:
        q = _al_logquantile(fit["dist"], p)
        t0, lo, hi = ci_of(lambda t_, q=q: q(t_, zu))
        out["bp"][p] = {"t": t0, "lo": lo, "hi": hi}
    return out


def acceleration_factor(fit, stress_use, stress_test):
    """Life at use stress divided by life at test stress (same shape, so it is
    the ratio of scale parameters)."""
    xu = float(_stress_x(fit["model"], stress_use, fit["temp_unit"]))
    xt = float(_stress_x(fit["model"], stress_test, fit["temp_unit"]))
    return math.exp(fit["b"] * (xu - xt))


def accelerated_life(stress, times, censored=None, model="arrhenius", dist="weibull",
                     use_stress=None, temp_unit="C", conf=0.95, bp=(0.1,)):
    """Fit a life-stress model by joint MLE and extrapolate to a use stress.

    ln(scale) = a + b * x, with x = 1/T (Arrhenius, T in kelvin) or
    x = ln(stress) (inverse power law). The scale is Weibull eta or the
    lognormal median. Weibull beta or lognormal sigma is common to all levels.
    temp_unit: "C" or "K" for Arrhenius stress values.
    Returns dict: a, b, shape, shape_name, ci {b, shape}, loglik, aic, n,
    ea_ev (Arrhenius, b * k_B), power_n (inverse power, -b), use (if given).
    """
    if dist not in ("weibull", "lognormal"):
        raise ValueError("dist must be weibull or lognormal")
    t, c = _clean(times, censored)
    s = np.asarray(stress, float).ravel()
    if len(s) != len(t):
        raise ValueError("stress and times must have the same length")
    x = _stress_x(model, s, temp_unit)
    if np.ptp(x) == 0:
        raise ValueError("need at least 2 stress levels")
    if (~c).sum() < 2:
        raise ValueError("need at least 2 failures")
    # Scaling x keeps the optimiser and the Hessian well conditioned
    # (1/T differs only in the 4th digit between levels).
    x0, xs = float(x.mean()), float(x.std())
    zs = (x - x0) / xs
    lt = np.log(t)
    lf, zf = lt[~c], zs[~c]
    b1, a1 = np.polyfit(zf, lf, 1) if np.ptp(zf) > 0 else (0.0, lf.mean())
    resid = lf - (a1 + b1 * zf)
    sd = max(float(resid.std()), 1e-2)
    start = np.array([a1, b1, math.log(math.pi / (math.sqrt(6) * sd)) if dist == "weibull"
                      else math.log(sd)])
    f = _al_nll(dist, lt, c, zs)
    res = optimize.minimize(f, start, method="Nelder-Mead",
                            options={"xatol": 1e-10, "fatol": 1e-12, "maxiter": 6000})
    res = optimize.minimize(f, res.x, method="BFGS")
    th = res.x
    cov = _cov_from_hess(_num_hess(f, th))
    zc = _z(conf)
    se = np.sqrt(np.diag(cov))
    bb = th[1] / xs
    a = th[0] - th[1] * x0 / xs
    shape = math.exp(th[2])
    ll = -float(f(th))
    out = {"model": model, "dist": dist, "temp_unit": temp_unit, "a": float(a), "b": float(bb),
           "shape_name": "beta" if dist == "weibull" else "sigma", "shape": shape,
           "ci": {"b": (float(bb - zc * se[1] / xs), float(bb + zc * se[1] / xs)),
                  "shape": (math.exp(th[2] - zc * se[2]), math.exp(th[2] + zc * se[2]))},
           "loglik": ll, "aic": 6 - 2 * ll, "n": len(t), "n_fail": int((~c).sum()),
           "x0": x0, "xs": xs, "theta_scaled": th, "cov_scaled": cov}
    if model == "arrhenius":
        out["ea_ev"] = float(bb * BOLTZMANN_EV)
    else:
        out["power_n"] = float(-bb)
    if use_stress is not None:
        out["use"] = extrapolate_life(out, use_stress, bp=bp, conf=conf)
    return out


def basquin_fit(stress, cycles, runout=None, method="ls", conf=0.95):
    """Basquin S-N fit on log-log axes.

    Model: log10 N = c0 + c1 * log10 S + e, e ~ Normal(0, sigma). The usual
    forms follow: N = C * S^-m with m = -c1, and S = A * N^b with b = 1/c1.
    Cycles are the random variable, so N is regressed on S.
    runout: boolean array, True = specimen survived `cycles` without failure.
    method "ls": runouts are dropped (biases the slope when many runouts).
    method "mle": runouts are right-censored in N, scatter is lognormal.
    Returns dict: c0, c1, m, A, b, sigma, r2 (ls), m_ci, n, n_runout.
    """
    S = np.asarray(stress, float).ravel()
    N = np.asarray(cycles, float).ravel()
    ro = np.zeros(len(S), bool) if runout is None else np.asarray(runout, bool).ravel()
    if not (len(S) == len(N) == len(ro)):
        raise ValueError("stress, cycles and runout must have the same length")
    if not (np.all(np.isfinite(S)) and np.all(np.isfinite(N))):
        raise ValueError("stress and cycles must be finite")
    if np.any(S <= 0) or np.any(N <= 0):
        raise ValueError("stress and cycles must be positive")
    x, y = np.log10(S), np.log10(N)
    xf, yf = x[~ro], y[~ro]
    if len(xf) < 3 or np.ptp(xf) == 0:
        raise ValueError("need at least 3 failures at 2 or more stress levels")
    n = len(xf)
    c1, c0 = np.polyfit(xf, yf, 1)
    resid = yf - (c0 + c1 * xf)
    sigma = float(math.sqrt(np.sum(resid ** 2) / (n - 2)))
    r2 = float(1 - np.sum(resid ** 2) / np.sum((yf - yf.mean()) ** 2))
    sxx = float(np.sum((xf - xf.mean()) ** 2))
    se_c1 = sigma / math.sqrt(sxx)
    tq = float(sps.t.ppf(1 - (1 - conf) / 2, n - 2))
    c1_ci = (c1 - tq * se_c1, c1 + tq * se_c1)
    if method == "mle":
        def nll(th):
            u = (y - th[0] - th[1] * x) / math.exp(th[2])
            ll = np.sum((-th[2] + sps.norm.logpdf(u))[~ro]) + np.sum(sps.norm.logsf(u[ro]))
            return -ll if np.isfinite(ll) else 1e300
        start = np.array([c0, c1, math.log(max(sigma, 1e-3))])
        res = optimize.minimize(nll, start, method="Nelder-Mead",
                                options={"xatol": 1e-10, "fatol": 1e-12, "maxiter": 6000})
        res = optimize.minimize(nll, res.x, method="BFGS")
        c0, c1, sigma = float(res.x[0]), float(res.x[1]), math.exp(res.x[2])
        cov = _cov_from_hess(_num_hess(nll, res.x))
        se_c1 = math.sqrt(cov[1, 1])
        zc = _z(conf)
        c1_ci = (c1 - zc * se_c1, c1 + zc * se_c1)
        r2 = None
    elif method != "ls":
        raise ValueError("method must be ls or mle")
    out = {"method": method, "c0": float(c0), "c1": float(c1), "m": float(-c1),
           "b": float(1.0 / c1), "A": float(10 ** (-c0 / c1)), "sigma": float(sigma),
           "m_ci": (float(-c1_ci[1]), float(-c1_ci[0])),
           "n": len(x), "n_runout": int(ro.sum())}
    if r2 is not None:
        out["r2"] = r2
    return out


def basquin_life(fit, stress, p=0.5):
    """Cycles to failure at `stress`; p is the failure probability (0.5 = median)."""
    x = np.log10(np.asarray(stress, float))
    return 10 ** (fit["c0"] + fit["c1"] * x + float(sps.norm.ppf(p)) * fit["sigma"])


def basquin_strength(fit, cycles, p=0.5):
    """Stress giving failure probability p at `cycles`."""
    y = np.log10(np.asarray(cycles, float))
    return 10 ** ((y - fit["c0"] - float(sps.norm.ppf(p)) * fit["sigma"]) / fit["c1"])


def fatigue_limit_staircase(stress, failed):
    """Fatigue limit from a staircase (up-and-down) test, Dixon-Mood method.

    One entry per specimen: its stress and whether it failed (False = runout).
    Levels must be equally spaced. The less frequent event is analysed. With
    S0 the lowest level where it occurred, i the level index from S0, n_i the
    event count, F = sum n_i, A = sum i n_i, B = sum i^2 n_i:
      mean = S0 + d (A/F +- 1/2)  (+ for runouts, - for failures)
      sd   = 1.62 d ((F B - A^2) / F^2 + 0.029)
    The sd formula holds when (F B - A^2) / F^2 > 0.3. Otherwise sd is
    approximated as 0.53 d and `sd_valid` is False.
    """
    S = np.asarray(stress, float).ravel()
    fl = np.asarray(failed, bool).ravel()
    if len(S) != len(fl):
        raise ValueError("stress and failed must have the same length")
    if not np.all(np.isfinite(S)):
        raise ValueError("stress must be finite")
    levels = np.unique(S)
    if len(levels) < 2:
        raise ValueError("need at least 2 stress levels")
    diffs = np.diff(levels)
    d = float(np.median(diffs))
    if not np.allclose(diffs, d, rtol=1e-6):
        raise ValueError("stress levels must be equally spaced")
    use_fail = fl.sum() <= (~fl).sum()
    ev = fl if use_fail else ~fl
    if not ev.any():
        raise ValueError("no events to analyse")
    idx = np.rint((S[ev] - levels[0]) / d).astype(int)
    idx -= idx.min()
    s0 = float(S[ev].min())
    F = len(idx)
    A = float(idx.sum())
    B = float((idx ** 2).sum())
    mean = s0 + d * (A / F + (-0.5 if use_fail else 0.5))
    q = (F * B - A * A) / F ** 2
    valid = q > 0.3
    sd = 1.62 * d * (q + 0.029) if valid else 0.53 * d
    return {"mean": float(mean), "sd": float(sd), "sd_valid": bool(valid), "d": d,
            "event": "failure" if use_fail else "runout", "n_events": int(F)}


def fatigue_limit_logistic(stress, failed, p=0.5, conf=0.95):
    """Stress with failure probability p at the test life, by logistic regression.

    One entry per specimen tested to the same target life: `failed` False means
    runout. P(fail) = 1 / (1 + exp(-(a + b S))). The limit is the stress where
    P(fail) = p (default 0.5). The data must overlap: some failures below some
    runouts, otherwise the likelihood has no maximum.
    Returns dict: limit, limit_ci, a, b.
    """
    S = np.asarray(stress, float).ravel()
    fl = np.asarray(failed, bool).ravel()
    if len(S) != len(fl):
        raise ValueError("stress and failed must have the same length")
    if not np.all(np.isfinite(S)):
        raise ValueError("stress must be finite")
    if fl.all() or not fl.any():
        raise ValueError("need both failures and runouts")
    if np.ptp(S) == 0:
        raise ValueError("need at least 2 stress levels")
    if S[~fl].max() < S[fl].min() or S[fl].max() < S[~fl].min():
        raise ValueError("failures and runouts do not overlap; limit lies between levels")
    s0, ss = float(S.mean()), float(S.std())
    zs = (S - s0) / ss

    def nll(th):
        eta = th[0] + th[1] * zs
        return float(np.sum(np.logaddexp(0, eta)) - np.sum(eta[fl]))

    res = optimize.minimize(nll, np.array([0.0, 1.0]), method="BFGS")
    th = res.x
    cov = _cov_from_hess(_num_hess(nll, th))
    lg = math.log(p / (1 - p))

    def lim(t_):
        return s0 + ss * (lg - t_[0]) / t_[1]

    v = lim(th)
    g = _num_grad(lim, th)
    se = math.sqrt(max(float(g @ cov @ g), 0.0)) if np.all(np.isfinite(cov)) else float("nan")
    zc = _z(conf)
    return {"limit": float(v), "limit_ci": (float(v - zc * se), float(v + zc * se)),
            "a": float(th[0] - th[1] * s0 / ss), "b": float(th[1] / ss)}


def degradation_fit(ids, t, y, threshold, model="linear", dist="weibull", conf=0.95, bp=(0.1,),
                    direction="auto"):
    """Degradation paths to a life distribution (pseudo failure time method).

    Each unit path is fitted by least squares: linear y = a + b t, or
    exponential y = a exp(b t) (fitted on ln y, so y and threshold must be
    positive). The path is extrapolated to `threshold`. A unit whose path
    never reaches the threshold at t > 0 is right-censored at its last
    measurement time. The pseudo times are then fitted with fit_life.
    direction: the failure direction, "increasing" (fails above the
    threshold), "decreasing" (fails below it) or "auto" (sign of the mean
    fitted slope; zero counts as increasing). A unit whose path moves away
    from the threshold is censored. A unit already beyond the threshold at
    its first measurement is a failure at that first measurement time, which
    must be positive.
    Returns dict: ids, a, b, t_star, censored (arrays per unit), direction
    (as resolved), life (fit_life).
    """
    ids = np.asarray(ids).ravel()
    t = np.asarray(t, float).ravel()
    y = np.asarray(y, float).ravel()
    if not (len(ids) == len(t) == len(y)):
        raise ValueError("ids, t and y must have the same length")
    if model not in ("linear", "exponential"):
        raise ValueError("model must be linear or exponential")
    if direction not in ("auto", "increasing", "decreasing"):
        raise ValueError("direction must be auto, increasing or decreasing")
    if not (np.all(np.isfinite(t)) and np.all(np.isfinite(y)) and np.isfinite(threshold)):
        raise ValueError("t, y and threshold must be finite")
    if model == "exponential" and (np.any(y <= 0) or threshold <= 0):
        raise ValueError("exponential path needs positive y and threshold")
    units = np.unique(ids)
    A, Bs, first = [], [], []
    for u in units:
        m = ids == u
        tu, yu = t[m], y[m]
        if len(np.unique(tu)) < 2:
            raise ValueError("unit %s needs at least 2 distinct times" % (u,))
        if model == "linear":
            b, a = np.polyfit(tu, yu, 1)
        else:
            b, la = np.polyfit(tu, np.log(yu), 1)
            a = math.exp(la)
        A.append(a)
        Bs.append(b)
        t0 = float(tu.min())
        first.append((t0, float(yu[tu == t0].mean()), float(tu.max())))
    if direction == "auto":
        direction = "increasing" if np.mean(Bs) >= 0 else "decreasing"
    sign = 1.0 if direction == "increasing" else -1.0
    ts, cens = [], []
    for u, a, b, (t0, y0, tmax) in zip(units, A, Bs, first):
        if sign * (y0 - threshold) >= 0:
            if t0 <= 0:
                raise ValueError("unit %s is beyond the threshold at t = %g" % (u, t0))
            ts.append(t0)
            cens.append(False)
            continue
        ok = sign * b > 0
        if ok:
            tc = (threshold - a) / b if model == "linear" else math.log(threshold / a) / b
            ok = tc > 0
        ts.append(tc if ok else tmax)
        cens.append(not ok)
    ts, cens = np.array(ts), np.array(cens)
    life = fit_life(ts, cens, dist=dist, method="mle", conf=conf, bp=bp)
    return {"ids": units, "a": np.array(A), "b": np.array(Bs), "t_star": ts,
            "censored": cens, "direction": direction, "life": life}


def crow_amsaa(times, T=None, conf=0.95):
    """Crow-AMSAA (NHPP power law) fit: N(t) = lam * t^beta.

    times: cumulative failure times of one system.
    T given: time-terminated test, beta = n / sum ln(T/t_i).
    T None: failure-terminated at t_n, beta = n / sum_{i<n} ln(t_n/t_i).
    lam = n / T^beta. `beta_unbiased` uses (n-1)/n or (n-2)/n. The beta
    interval is exact: 2 beta S ~ chi-square with 2n (or 2(n-1)) degrees of
    freedom, S the log sum. beta < 1 means reliability growth.
    Returns dict: n, T, beta, lam, beta_unbiased, beta_ci, mtbf_inst (at T),
    mtbf_cum (T / n), terminated.
    """
    t = np.sort(np.asarray(times, float).ravel())
    n = len(t)
    if n < 3:
        raise ValueError("need at least 3 failure times")
    if np.any(t <= 0) or not np.all(np.isfinite(t)):
        raise ValueError("times must be finite and positive")
    if T is None:
        T, kind, dof = float(t[-1]), "failure", 2 * (n - 1)
        S = float(np.sum(np.log(T / t[:-1])))
        unb = (n - 2) / n
    else:
        T, kind, dof = float(T), "time", 2 * n
        if T < t[-1]:
            raise ValueError("T must not be less than the last failure time")
        S = float(np.sum(np.log(T / t)))
        unb = (n - 1) / n
    if S <= 0:
        raise ValueError("failure times carry no trend information")
    beta = n / S
    lam = n / T ** beta
    a = 1 - conf
    ci = (float(sps.chi2.ppf(a / 2, dof) / (2 * S)), float(sps.chi2.ppf(1 - a / 2, dof) / (2 * S)))
    return {"n": n, "T": T, "beta": beta, "lam": lam, "beta_unbiased": beta * unb,
            "beta_ci": ci, "mtbf_inst": 1.0 / (lam * beta * T ** (beta - 1)),
            "mtbf_cum": T / n, "terminated": kind}


def crow_amsaa_curve(fit, t):
    """Model curves at times t: expected cumulative failures, intensity,
    instantaneous MTBF and cumulative MTBF."""
    t = np.asarray(t, float)
    b, lam = fit["beta"], fit["lam"]
    with np.errstate(all="ignore"):
        return {"t": t, "N": lam * t ** b, "intensity": lam * b * t ** (b - 1),
                "mtbf_inst": 1.0 / (lam * b * t ** (b - 1)), "mtbf_cum": t ** (1 - b) / lam}


def series_reliability(R):
    """Product of component reliabilities. Axis 0 indexes components."""
    return np.prod(np.asarray(R, float), axis=0)


def parallel_reliability(R):
    """1 - product of component unreliabilities. Axis 0 indexes components."""
    return 1.0 - np.prod(1.0 - np.asarray(R, float), axis=0)


def k_out_of_n(k, R, n=None):
    """Probability that at least k of n independent components work.

    R is a scalar (identical components, give n) or an array with axis 0 over
    components (they may differ). Trailing axes, such as time, are kept.
    """
    R = np.asarray(R, float)
    if R.ndim == 0:
        if n is None:
            raise ValueError("give n when R is a scalar")
        R = np.full(int(n), float(R))
    n = R.shape[0]
    if not 1 <= k <= n:
        raise ValueError("k must satisfy 1 <= k <= n")
    # P[j] = probability that exactly j of the components seen so far work.
    P = np.zeros((n + 1,) + R.shape[1:])
    P[0] = 1.0
    for r in R:
        P[1:] = P[1:] * (1 - r) + P[:-1] * r
        P[0] = P[0] * (1 - r)
    return P[k:].sum(axis=0)
