from __future__ import annotations

import math
import warnings

import numpy as np
from scipy import interpolate as sint
from scipy.signal import savgol_coeffs


class AnalysisError(ValueError):
    pass


SMOOTH_METHODS = ["sg", "aav", "pf", "fft"]
BOUNDARIES = ["none", "reflect", "repeat", "periodic", "extrap"]
INTERP_METHODS = ["linear", "spline", "bspline", "akima"]


def _arr(v):
    if isinstance(v, np.ndarray):
        return v.astype(float).ravel()
    return np.array([x if isinstance(x, (int, float)) and not isinstance(x, bool) and x is not None else np.nan
                     for x in (v or [])], dtype=float)


def _pairs(x, y):
    x, y = _arr(x), _arr(y)
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    ok = np.isfinite(x) & np.isfinite(y)
    return x[ok], y[ok], np.nonzero(ok)[0], n


def _put_back(vals, idx, n):
    out = [None] * n
    for k, i in enumerate(idx):
        v = float(vals[k])
        out[int(i)] = v if math.isfinite(v) else None
    return out


def _out(v):
    v = float(v)
    return v if math.isfinite(v) else None


def _deriv_once(x, y):
    n = len(x)
    d = np.empty(n)
    dx = np.diff(x)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.diff(y) / dx
    d[0] = s[0]
    d[-1] = s[-1]
    d[1:-1] = 0.5 * (s[:-1] + s[1:])
    return d


def _evenly_spaced(x, tol=1e-6):
    dx = np.diff(x)
    return dx.size > 0 and np.all(np.abs(dx - dx.mean()) <= tol * max(abs(dx.mean()), 1e-300))


def differentiate(x, y, order=1, smooth=False, polyorder=2, npts=5):
    order = int(order)
    if not 1 <= order <= 9:
        raise AnalysisError("Derivative Order must be between 1 and 9")
    xs, ys, idx, n = _pairs(x, y)
    if xs.size < 2:
        raise AnalysisError("At least 2 numeric points are required")
    if smooth:
        if not _evenly_spaced(xs):
            raise AnalysisError("Savitzky-Golay differentiation requires evenly spaced X")
        w = _odd(npts)
        polyorder = int(polyorder)
        if not 1 <= polyorder <= 9:
            raise AnalysisError("Polynomial Order must be between 1 and 9")
        if polyorder < order:
            raise AnalysisError("Polynomial Order must be greater than or equal to Derivative Order")
        if w <= polyorder or w > xs.size:
            raise AnalysisError("Points of Window must be greater than Polynomial Order and not more than the number of points")
        dx = float(np.mean(np.diff(xs)))
        d = _sg_interp(ys, w, polyorder, order, dx)
    else:
        if np.any(np.diff(xs) == 0):
            raise AnalysisError("Cannot compute the slope: neighboring points have the same X value")
        d = ys
        for _ in range(order):
            d = _deriv_once(xs, d)
    return _put_back(d, idx, n)


def integrate(x, y, area_type="math", baseline=False):
    xs, ys, idx, n = _pairs(x, y)
    if xs.size < 2:
        raise AnalysisError("At least 2 numeric points are required")
    base = np.zeros_like(ys)
    if baseline:
        x0, x1 = xs[0], xs[-1]
        base = ys[0] + (ys[-1] - ys[0]) * (xs - x0) / (x1 - x0) if x1 != x0 else np.full_like(ys, ys[0])
    h = ys - base
    traps = 0.5 * (h[1:] + h[:-1]) * np.diff(xs)
    if area_type == "abs":
        traps = np.abs(traps)
    cum = np.concatenate([[0.0], np.cumsum(traps)])
    k = int(np.argmax(np.abs(h)))
    ymax, xmax = h[k], xs[k]
    return {"cumulative": _put_back(cum, idx, n),
            "area": _out(cum[-1]), "x1": _out(xs[0]), "x2": _out(xs[-1]),
            "ymax": _out(ymax), "xmax": _out(xmax), "fwhm": _fwhm(xs, h, k)}


def _fwhm(x, h, k):
    half = h[k] / 2
    if half == 0:
        return None
    sgn = 1 if half > 0 else -1
    g = sgn * (h - half)

    def cross(i, j):
        return x[i] + (x[j] - x[i]) * g[i] / (g[i] - g[j])

    left = right = None
    for i in range(k, 0, -1):
        if g[i - 1] <= 0 < g[i] or g[i - 1] < 0 <= g[i]:
            left = cross(i, i - 1)
            break
    for i in range(k, len(x) - 1):
        if g[i + 1] <= 0 < g[i] or g[i + 1] < 0 <= g[i]:
            right = cross(i, i + 1)
            break
    if left is None or right is None:
        return None
    return _out(abs(right - left))


def _odd(npts):
    try:
        npts = int(npts)
    except (TypeError, ValueError):
        raise AnalysisError("Points of Window must be an integer") from None
    if npts < 1:
        raise AnalysisError("Points of Window must be at least 1")
    return npts if npts % 2 else npts + 1


def _pad(y, half, mode):
    if half == 0 or mode == "none":
        return y
    n = len(y)
    if mode == "reflect":
        left = [y[min(k, n - 1)] for k in range(half - 1, -1, -1)]
        right = [y[max(n - 1 - k, 0)] for k in range(half)]
    elif mode == "repeat":
        left, right = [y[0]] * half, [y[-1]] * half
    elif mode == "periodic":
        left = [y[(n - half + k) % n] for k in range(half)]
        right = [y[k % n] for k in range(half)]
    elif mode == "extrap":
        s0 = y[1] - y[0] if n > 1 else 0.0
        s1 = y[-1] - y[-2] if n > 1 else 0.0
        left = [y[0] - s0 * (half - k) for k in range(half)]
        right = [y[-1] + s1 * (k + 1) for k in range(half)]
    else:
        raise AnalysisError("Unknown boundary condition")
    return np.concatenate([left, y, right])


def _aa_weights(w):
    j = np.arange(w) - (w - 1) / 2
    wt = 1 - (j / ((w + 1) / 2)) ** 2
    return wt / wt.sum()


def _window_apply(y, w, mode, fn):
    n, half = len(y), w // 2
    out = np.empty(n)
    if mode == "none":
        for i in range(n):
            h = min(half, i, n - 1 - i)
            out[i] = fn(y[i - h:i + h + 1], np.arange(-h, h + 1))
        return out
    yp = _pad(y, half, mode)
    offs = np.arange(-half, half + 1)
    for i in range(n):
        out[i] = fn(yp[i:i + w], offs)
    return out


def _pf_value(win, p):
    v = np.sort(win)
    m = len(v)
    pos = m * p / 100
    j = int(math.floor(pos + 1e-12))
    g = pos - j
    r = j if g < 1e-12 else j + 1
    return v[min(max(r, 1), m) - 1]


def _sg_interp(y, w, order, deriv=0, delta=1.0):
    n, half = len(y), w // 2
    c = savgol_coeffs(w, order, deriv=deriv, delta=delta, use="dot")
    out = np.empty(n)
    for i in range(half, n - half):
        out[i] = np.dot(c, y[i - half:i + half + 1])
    t = np.arange(w, dtype=float)
    for seg, rng in ((y[:w], range(0, half)), (y[-w:], range(n - half, n))):
        coef = np.polyfit(t, seg, order)
        if deriv:
            coef = np.polyder(coef, deriv)
        base = 0 if rng.start == 0 else n - w
        for i in rng:
            out[i] = np.polyval(coef, i - base) / delta ** deriv
    return out


def smooth(x, y, method="sg", npts=5, polyorder=2, boundary="none", weight=False, percent=50.0):
    if method not in SMOOTH_METHODS:
        raise AnalysisError("Unknown smoothing method")
    if boundary not in BOUNDARIES:
        raise AnalysisError("Unknown boundary condition")
    xs, ys, idx, n = _pairs(x, y)
    if xs.size < 3:
        raise AnalysisError("At least 3 numeric points are required")
    if method == "fft":
        return _put_back(_fft_smooth(xs, ys, npts), idx, n)
    w = _odd(npts)
    if w > ys.size:
        raise AnalysisError(f"Points of Window ({w}) exceeds the number of data points ({ys.size}).")
    if method == "aav":
        if weight:
            def fn(win, offs):
                wt = 1 - (offs / ((w + 1) / 2)) ** 2
                return float(np.dot(wt, win) / wt.sum())
        else:
            def fn(win, offs):
                return float(np.mean(win))
        out = _window_apply(ys, w, boundary, fn)
    elif method == "pf":
        p = float(percent)
        if not 0 <= p <= 100:
            raise AnalysisError("Percentile must be between 0 and 100")
        if boundary in ("reflect", "periodic"):
            half = w // 2
            yp = _pad(ys, half, boundary)
            yp[:half] = yp[:half][::-1].copy()
            out = np.array([_pf_value(yp[i:i + w], p) for i in range(ys.size)])
        else:
            out = _window_apply(ys, w, boundary, lambda win, offs: _pf_value(win, p))
    else:
        polyorder = int(polyorder)
        if not 1 <= polyorder <= 9:
            raise AnalysisError("Polynomial Order must be between 1 and 9")
        if polyorder >= w:
            raise AnalysisError("Polynomial Order must be less than Points of Window")
        if boundary == "none":
            out = _sg_interp(ys, w, polyorder)
        else:
            c = savgol_coeffs(w, polyorder, use="dot")
            yp = _pad(ys, w // 2, boundary)
            out = np.array([np.dot(c, yp[i:i + w]) for i in range(ys.size)])
    return _put_back(out, idx, n)


def _fft_smooth(x, y, npts):
    try:
        npts = float(npts)
    except (TypeError, ValueError):
        raise AnalysisError("Points of Window must be a number") from None
    if npts <= 0:
        raise AnalysisError("Points of Window must be greater than 0")
    n = y.size
    dt = (x[-1] - x[0]) / (n - 1)
    if dt == 0:
        raise AnalysisError("X range is zero")
    k = 1 if n <= 10 else max(10, n // 100)
    ya, yb = y[:k].mean(), y[-k:].mean()
    base = ya + (yb - ya) * (x - x[0]) / (x[-1] - x[0])
    spec = np.fft.rfft(y - base)
    kk = np.arange(spec.size)
    win = np.clip(1 - (kk / (n / (2 * npts))) ** 2, 0, None)
    win[:2] = 1
    return np.fft.irfft(spec * win, n) + base


def _sorted_unique(x, y):
    order = np.argsort(x, kind="stable")
    x, y = x[order], y[order]
    ux, inv = np.unique(x, return_inverse=True)
    if ux.size != x.size:
        y = np.bincount(inv, weights=y) / np.bincount(inv)
        x = ux
    return x, y


def _interpolator(x, y, method, sf=0.0):
    if method == "linear":
        def f(t):
            t = np.asarray(t, float)
            out = np.interp(t, x, y)
            lo, hi = t < x[0], t > x[-1]
            out[lo] = y[0] + (y[1] - y[0]) / (x[1] - x[0]) * (t[lo] - x[0])
            out[hi] = y[-1] + (y[-1] - y[-2]) / (x[-1] - x[-2]) * (t[hi] - x[-1])
            return out
        return f
    if method == "spline":
        if x.size < 3:
            raise AnalysisError("Cubic Spline requires at least 3 points")
        return sint.CubicSpline(x, y, bc_type="not-a-knot", extrapolate=True)
    if method == "akima":
        if x.size < 3:
            raise AnalysisError("Akima requires at least 3 points")
        t0 = sint.Akima1DInterpolator(x, y).derivative()(x)
        if x.size >= 4:
            m = np.diff(y) / np.diff(x)
            t0[1], t0[-2] = (m[0] + m[1]) / 2, (m[-2] + m[-1]) / 2
        a = sint.CubicHermiteSpline(x, y, t0)
        return lambda t: a(np.asarray(t, float), extrapolate=True)
    if method == "bspline":
        if x.size < 4:
            raise AnalysisError("Cubic B-Spline requires at least 4 points")
        sp = sint.UnivariateSpline(x, y, k=3, s=max(float(sf or 0), 0.0))
        return lambda t: sp(np.asarray(t, float))
    raise AnalysisError("Unknown interpolation method")


def interpolate(x, y, method="linear", npts=100, x1=None, x2=None, xnew=None, sf=0.0):
    xs, ys, _, _ = _pairs(x, y)
    xs, ys = _sorted_unique(xs, ys)
    if xs.size < 2:
        raise AnalysisError("At least 2 numeric points with different X values are required")
    f = _interpolator(xs, ys, method, sf)
    if xnew is not None:
        t = _arr(xnew)
        out = np.full(t.size, np.nan)
        ok = np.isfinite(t)
        if ok.any():
            out[ok] = f(t[ok])
        return {"x": [_out(v) if math.isfinite(v) else None for v in t], "y": [_out(v) if math.isfinite(v) else None for v in out]}
    npts = int(npts)
    if not 2 <= npts <= 1_000_000:
        raise AnalysisError("Number of Points must be between 2 and 1000000")
    a = xs[0] if x1 is None else float(x1)
    b = xs[-1] if x2 is None else float(x2)
    t = np.linspace(a, b, npts)
    return {"x": [_out(v) for v in t], "y": [_out(v) for v in f(t)]}


def _botev_bandwidth(data, ngrid=256):
    from scipy.fft import dct
    from scipy.optimize import brentq
    N = data.shape[0]
    mx, mn = data.max(0), data.min(0)
    r = mx - mn
    lo, hi = mn - r / 2, mx + r / 2
    sc = hi - lo
    t = (data - lo) / sc
    h, _, _ = np.histogram2d(t[:, 0], t[:, 1], bins=ngrid, range=[[0, 1], [0, 1]])
    a = dct(dct(h / N, axis=0), axis=1)
    a[0, :] /= 2
    a[:, 0] /= 2
    sq = np.arange(ngrid, dtype=float) ** 2
    a2 = a ** 2
    half = np.r_[1.0, 0.5 * np.ones(ngrid - 1)]

    def kk(s):
        return (-1) ** s * np.prod(np.arange(1, 2 * s, 2)) / math.sqrt(2 * math.pi)

    def psi(s, tm):
        w = np.exp(-sq * math.pi ** 2 * tm) * half
        return (-1) ** sum(s) * ((w * sq ** s[1]) @ a2 @ (w * sq ** s[0])) * math.pi ** (2 * sum(s))

    def func(s, tm):
        if sum(s) <= 4:
            f = func([s[0] + 1, s[1]], tm) + func([s[0], s[1] + 1], tm)
            c = (1 + 1 / 2 ** (sum(s) + 1)) / 3
            return psi(s, (-2 * c * kk(s[0]) * kk(s[1]) / N / f) ** (1 / (2 + sum(s))))
        return psi(s, tm)

    def evolve(tm):
        f = func([0, 2], tm) + func([2, 0], tm) + 2 * func([1, 1], tm)
        tt = (2 * math.pi * N * f) ** (-1 / 3)
        return (tm - tt) / tt

    nn = min(max(N, 50), 1050)
    tol = 1e-12 + 0.01 * (nn - 50) / 1000
    while True:
        try:
            ts = brentq(evolve, 0, tol)
            break
        except ValueError:
            if tol >= 0.1:
                raise AnalysisError("Cannot determine the density bandwidth") from None
            tol = min(tol * 2, 0.1)
    p02, p20, p11 = func([0, 2], ts), func([2, 0], ts), func([1, 1], ts)
    ty = (p02 ** 0.75 / (4 * math.pi * N * p20 ** 0.75 * (p11 + math.sqrt(p20 * p02)))) ** (1 / 3)
    tx = (p20 ** 0.75 / (4 * math.pi * N * p02 ** 0.75 * (p11 + math.sqrt(p20 * p02)))) ** (1 / 3)
    return np.sqrt([tx, ty]) * sc


def point_density(x, y):
    x = np.asarray(x, float) if isinstance(x, np.ndarray) else _arr(x)
    y = np.asarray(y, float) if isinstance(y, np.ndarray) else _arr(y)
    m = min(x.size, y.size)
    x, y = x[:m], y[:m]
    ok = np.isfinite(x) & np.isfinite(y)
    out = np.full(m, np.nan)
    if ok.sum() < 3:
        return out
    d = np.c_[x[ok], y[ok]]
    if np.ptp(d[:, 0]) == 0 or np.ptp(d[:, 1]) == 0:
        out[ok] = 1.0
        return out
    wx, wy = _botev_bandwidth(d)
    if d.shape[0] > 5000:
        from scipy.ndimage import gaussian_filter, map_coordinates
        g = 256
        lo = d.min(0) - 3 * np.array([wx, wy])
        hi = d.max(0) + 3 * np.array([wx, wy])
        cell = (hi - lo) / g
        h, _, _ = np.histogram2d(d[:, 0], d[:, 1], bins=g, range=[[lo[0], hi[0]], [lo[1], hi[1]]])
        h = gaussian_filter(h, (wx / cell[0], wy / cell[1]), mode="constant") / (d.shape[0] * cell[0] * cell[1])
        idx = (d - lo) / cell - 0.5
        out[ok] = map_coordinates(h, [idx[:, 0], idx[:, 1]], order=1, mode="nearest")
        return out
    dens = np.zeros(d.shape[0])
    for k in range(0, d.shape[0], 2000):
        dx = (d[k:k + 2000, 0, None] - d[None, :, 0]) / wx
        dy = (d[k:k + 2000, 1, None] - d[None, :, 1]) / wy
        dens[k:k + 2000] = np.exp(-0.5 * (dx * dx + dy * dy)).sum(1)
    out[ok] = dens / (2 * math.pi * wx * wy * d.shape[0])
    return out


DENSITY_COLORS = ["#FF0000", "#FF8000", "#FFFF00", "#80FF00", "#00FF00", "#00FFFF", "#0080FF", "#0000FF"]


def density_colors(x, y):
    d = point_density(x, y)
    ok = np.isfinite(d)
    if not ok.any():
        return [None] * d.size
    lo, hi = d[ok].min(), d[ok].max()
    step = (hi - lo) / 8 or 1.0
    return [None if not math.isfinite(v) else DENSITY_COLORS[min(7, max(0, int((v - lo) // step)))] for v in d]


def average_curves(curves, avex="common", npts=None, interp="linear", x1=None, x2=None, tol=1e-6):
    data = []
    for c in curves:
        xs, ys, _, _ = _pairs(c.get("x"), c.get("y"))
        xs, ys = _sorted_unique(xs, ys)
        if xs.size >= 2:
            data.append((xs, ys))
    if len(data) < 2:
        raise AnalysisError("At least two curves with 2 or more numeric points are required")
    if avex == "same":
        return _average_same_x(data, float(tol))
    if avex == "common":
        a, b = max(d[0][0] for d in data), min(d[0][-1] for d in data)
        if a >= b:
            raise AnalysisError("The X ranges of the curves do not overlap")
    elif avex == "full":
        a, b = min(d[0][0] for d in data), max(d[0][-1] for d in data)
    elif avex == "custom":
        if x1 is None or x2 is None or float(x1) >= float(x2):
            raise AnalysisError("Enter the X minimum and maximum")
        a, b = float(x1), float(x2)
    else:
        raise AnalysisError("Unknown Averaged X method")
    m = int(npts) if npts else 5 * (sum(d[0].size for d in data) // len(data))
    if not 2 <= m <= 1_000_000:
        raise AnalysisError("Number of Points must be between 2 and 1000000")
    t = np.linspace(a, b, m)
    ys = np.full((len(data), m), np.nan)
    for k, (xs, yv) in enumerate(data):
        f = _interpolator(xs, yv, "spline" if interp == "spline" and xs.size >= 3 else "linear")
        inside = (t >= xs[0] - 1e-12 * abs(xs[0])) & (t <= xs[-1] + 1e-12 * abs(xs[-1]))
        if avex in ("custom", "full"):
            inside[:] = True
        ys[k, inside] = f(t[inside])
    return _summary(t, ys)


def _average_same_x(data, tol):
    allx = np.sort(np.concatenate([d[0] for d in data]))
    groups = [[allx[0]]]
    for v in allx[1:]:
        g0 = groups[-1][0]
        den = abs(v) + abs(g0)
        if (den == 0 and v == g0) or (den > 0 and abs(v - g0) / den < tol):
            groups[-1].append(v)
        else:
            groups.append([v])
    t = np.array([np.mean(g) for g in groups])
    ys = np.full((len(data), t.size), np.nan)
    for k, (xs, yv) in enumerate(data):
        for xv, yy in zip(xs, yv):
            j = int(np.argmin(np.abs(t - xv)))
            ys[k, j] = yy if np.isnan(ys[k, j]) else (ys[k, j] + yy) / 2
    return _summary(t, ys)


def _summary(t, ys):
    cnt = np.sum(np.isfinite(ys), axis=0)
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        mean = np.nanmean(ys, axis=0)
        sd = np.array([np.std(col[np.isfinite(col)], ddof=1) if np.sum(np.isfinite(col)) > 1 else np.nan for col in ys.T])
        se = sd / np.sqrt(np.where(cnt > 0, cnt, np.nan))
    keep = cnt > 0
    f = lambda a: [_out(v) if math.isfinite(v) else None for v in a[keep]]
    return {"x": f(t), "mean": f(mean), "sd": f(sd), "se": f(se), "n": [int(v) for v in cnt[keep]]}


def _xy(x, y):
    xs, ys, _, _ = _pairs(x, y)
    return xs, ys


def _akima_interp1(x, y):
    n = x.size
    m = np.diff(y) / np.diff(x)
    t = np.empty(n)

    def par(i0, at):
        x0, x1, x2 = x[i0:i0 + 3]
        f01, f12 = m[i0], m[i0 + 1]
        f012 = (f12 - f01) / (x2 - x0)
        return f01 + f012 * ((at - x0) + (at - x1))
    for i in range(2, n - 2):
        w1, w2 = abs(m[i + 1] - m[i]), abs(m[i - 1] - m[i - 2])
        t[i] = (m[i - 1] + m[i]) / 2 if w1 + w2 == 0 else (w1 * m[i - 1] + w2 * m[i]) / (w1 + w2)
    t[0], t[1] = par(0, x[0]), par(0, x[1])
    t[-2], t[-1] = par(n - 3, x[-2]), par(n - 3, x[-1])
    a = sint.CubicHermiteSpline(x, y, t)
    return lambda q: a(np.asarray(q, float), extrapolate=True)


INTERP1_EXTRAP = ["extrap", "miss", "repeat"]


def interp1(x, y, xnew, method="linear", option="extrap", boundary="notaknot", sf=0.0):
    xs, ys = _sorted_unique(*_xy(x, y))
    if xs.size < 2:
        raise AnalysisError("At least 2 numeric points with different X values are required")
    if method == "linear" or xs.size < 3:
        f = _interpolator(xs, ys, "linear")
    elif method == "spline":
        f = sint.CubicSpline(xs, ys, bc_type="natural" if boundary == "natural" else "not-a-knot", extrapolate=True)
    elif method == "akima":
        f = _akima_interp1(xs, ys)
    elif method == "bspline":
        if xs.size < 4:
            raise AnalysisError("Cubic B-Spline requires at least 4 points")
        sp = sint.UnivariateSpline(xs, ys, k=3, s=max(float(sf or 0), 0.0))
        lin = _interpolator(xs, ys, "linear")

        def f(q):
            q = np.asarray(q, float)
            out = sp(q)
            o = (q < xs[0]) | (q > xs[-1])
            out[o] = lin(q[o])
            return out
    else:
        raise AnalysisError("Unknown interpolation method")
    t = _arr(xnew)
    out = np.full(t.size, np.nan)
    ok = np.isfinite(t)
    if ok.any():
        out[ok] = f(t[ok])
    lo, hi = ok & (t < xs[0]), ok & (t > xs[-1])
    if option == "miss":
        out[lo | hi] = np.nan
    elif option == "repeat":
        out[lo], out[hi] = ys[0], ys[-1]
    return out


def _chord(P):
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    keep = np.r_[True, np.diff(d) > 0]
    return P[keep], d[keep]


def trace_interp(cols, method="linear", npts=None):
    arrs = [_arr(c) for c in cols]
    n = min(a.size for a in arrs)
    P = np.array([a[:n] for a in arrs]).T
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < 2:
        raise AnalysisError("At least 2 numeric points are required")
    m = int(npts) if npts else min(5 * len(P), 1000)
    if not 2 <= m <= 1_000_000:
        raise AnalysisError("Number of Points must be between 2 and 1000000")
    P, d = _chord(P)
    if len(P) < 2:
        raise AnalysisError("At least 2 different points are required")
    t = np.linspace(0, d[-1], m)
    out = []
    for k in range(P.shape[1]):
        if method == "linear" or len(P) < 3:
            out.append(np.interp(t, d, P[:, k]))
        elif method == "spline":
            out.append(sint.CubicSpline(d, P[:, k], bc_type="natural")(t))
        elif method == "bspline":
            out.append(sint.UnivariateSpline(d, P[:, k], k=min(3, len(P) - 1), s=0)(t))
        else:
            raise AnalysisError("Unknown interpolation method")
    return out


def _safe_formula(expr, env):
    import ast
    tree = ast.parse(expr.replace("^", "**"), mode="eval")
    ops = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide, ast.Pow: np.power}

    def ev(nd):
        if isinstance(nd, ast.Expression):
            return ev(nd.body)
        if isinstance(nd, ast.BinOp) and type(nd.op) in ops:
            return ops[type(nd.op)](ev(nd.left), ev(nd.right))
        if isinstance(nd, ast.UnaryOp) and isinstance(nd.op, (ast.USub, ast.UAdd)):
            v = ev(nd.operand)
            return -v if isinstance(nd.op, ast.USub) else v
        if isinstance(nd, ast.Constant) and isinstance(nd.value, (int, float)) and not isinstance(nd.value, bool):
            return float(nd.value)
        if isinstance(nd, ast.Name) and nd.id in env:
            return env[nd.id]
        raise AnalysisError("Formula can contain only numbers, " + ", ".join(env) + ", + - * / ^ and parentheses")
    with np.errstate(all="ignore"):
        return np.asarray(ev(tree), float) * np.ones_like(next(iter(env.values())))


CURVE_OPS = ["add", "sub", "mul", "div", "pow", "custom"]


def _arith(a, b, op, formula=None, names=("y1", "y2")):
    with np.errstate(all="ignore"):
        if op == "add":
            return a + b
        if op == "sub":
            return a - b
        if op == "mul":
            return a * b
        if op == "div":
            return a / b
        if op == "pow":
            return np.power(a, b)
        if op == "custom":
            if not (formula or "").strip():
                raise AnalysisError("Enter a Formula")
            return _safe_formula(formula, {names[0]: a, names[1]: b})
    raise AnalysisError("Unknown operator")


def curve_math(x1, y1, op="add", x2=None, y2=None, const=None, common=False, formula=None):
    xs, ys, idx, n = _pairs(x1, y1)
    if xs.size == 0:
        raise AnalysisError("The input curve has no numeric points")
    if x2 is None:
        return xs, _arith(ys, float(const if const not in (None, "") else 0), op, formula)
    rx, ry = _sorted_unique(*_xy(x2, y2))
    if rx.size < 2:
        raise AnalysisError("The reference curve requires at least 2 points with different X values")
    fr = _interpolator(rx, ry, "linear")
    if common:
        sx, sy = _sorted_unique(xs, ys)
        a, b = max(sx[0], rx[0]), min(sx[-1], rx[-1])
        if a > b:
            raise AnalysisError("The X ranges of the two curves do not overlap")
        u = np.unique(np.r_[sx, rx])
        u = u[(u >= a) & (u <= b)]
        fs = _interpolator(sx, sy, "linear") if sx.size >= 2 else (lambda t: np.full(np.size(t), sy[0]))
        return u, _arith(fs(u), fr(u), op, formula)
    return xs, _arith(ys, fr(xs), op, formula)


def column_math(a, op="add", b=None, const=None, formula=None):
    a = _arr(a)
    if b is None:
        return _arith(a, float(const if const not in (None, "") else 0), op, formula, ("x1", "x2"))
    b = _arr(b)
    n = max(a.size, b.size)
    a, b = np.r_[a, np.full(n - a.size, np.nan)], np.r_[b, np.full(n - b.size, np.nan)]
    return _arith(a, b, op, formula, ("x1", "x2"))


def subtract_line(x, y, x1, y1, x2, y2):
    if x1 == x2:
        raise AnalysisError("The two points have the same X")
    xs, ys = _xy(x, y)
    k = (y2 - y1) / (x2 - x1)
    return xs, ys - (y1 + k * (xs - x1))


def polygon_area(x, y, area_type="math"):
    xs, ys = _xy(x, y)
    if xs.size < 3:
        raise AnalysisError("At least 3 points are required")
    a = 0.5 * float(np.sum(xs * np.roll(ys, -1) - np.roll(xs, -1) * ys))
    return abs(a) if area_type == "abs" else a


CNORM_METHODS = ["range", "range100", "customrange", "snd", "max", "min", "mean", "median", "sd", "norm", "mode", "sum", "specify", "ref", "pt"]


def _stat(v, k):
    v = v[np.isfinite(v)]
    if v.size == 0:
        return np.nan
    if k == "min":
        return v.min()
    if k == "max":
        return v.max()
    if k == "mean":
        return v.mean()
    if k == "median":
        return float(np.median(v))
    if k == "sum":
        return v.sum()
    if k == "sd":
        return v.std(ddof=1) if v.size > 1 else np.nan
    if k == "norm":
        return math.sqrt(float(np.sum(v * v)))
    if k == "range":
        return v.max() - v.min()
    if k == "mode":
        u, c = np.unique(v, return_counts=True)
        return u[np.argmax(c)] if c.max() > 1 else np.nan
    raise AnalysisError("Unknown statistic")


def normalize_curve(y, method="range", val=1.0, ref=None, to="min", v1=0.0, v2=1.0, x=None, pickx=None, picky=None):
    y = _arr(y)
    with np.errstate(all="ignore"):
        if method in ("range", "range100", "customrange"):
            lo, hi = _stat(y, "min"), _stat(y, "max")
            r = (y - lo) / (hi - lo)
            return r * 100 if method == "range100" else (float(v1) + r * (float(v2) - float(v1)) if method == "customrange" else r)
        if method == "snd":
            return (y - _stat(y, "mean")) / _stat(y, "sd")
        if method in ("max", "min", "mean", "median", "sd", "norm", "mode", "sum"):
            return y / _stat(y, method)
        if method == "specify":
            return y / float(val)
        if method == "ref":
            return y * (_stat(_arr(ref), to) / _stat(y, to))
        if method == "pt":
            xs, ys = _sorted_unique(*_xy(x, y))
            return y * (float(picky) / float(_interpolator(xs, ys, "linear")(np.array([float(pickx)]))[0]))
    raise AnalysisError("Unknown normalization method")


def _ystat(v, k):
    n = v.size
    if n == 0:
        return np.nan
    if k in ("ave", "mean"):
        return v.mean()
    if k == "min":
        return v.min()
    if k == "max":
        return v.max()
    if k == "median":
        return float(np.median(v))
    if k == "first":
        return v[0]
    if k == "last":
        return v[-1]
    if k == "sum":
        return v.sum()
    if k == "sd":
        return v.std(ddof=1) if n > 1 else np.nan
    if k == "se":
        return v.std(ddof=1) / math.sqrt(n) if n > 1 else np.nan
    if k == "rms":
        return math.sqrt(float(np.mean(v * v)))
    raise AnalysisError("Unknown statistic")


REDUCEXY_X = ["ave", "median", "first", "last", "xatminy", "xatmaxy", "begin", "center", "end"]
REDUCEXY_Y = ["ave", "min", "max", "median", "first", "last", "sum", "sd", "se", "rms"]


def reduce_by_group(x, y, subgroup="points", divide="src", points=None, xincr=None, groups=None, start=None, end=None,
                    xstats="ave", ystats="ave"):
    xs, ys = _xy(x, y)
    lo = xs.min() if start in (None, "") else float(start)
    hi = xs.max() if end in (None, "") else float(end)
    m = (xs >= lo) & (xs <= hi)
    xs, ys = xs[m], ys[m]
    if xs.size == 0:
        raise AnalysisError("No data in the range")
    n = xs.size
    b0 = w = None
    if subgroup == "points":
        N = max(1, int(points or (10 if n >= 10 else 2)))
        gid = np.arange(n) // N
    elif subgroup in ("groups", "inc"):
        b0 = xs.min() if divide == "src" else lo
        if subgroup == "groups":
            G = max(1, int(groups or n // 10 or 1))
            b1 = xs.max() if divide == "src" else hi
            w = (b1 - b0) / G or 1.0
            gid = np.clip(np.floor((xs - b0) / w).astype(int), 0, G - 1)
        else:
            w = float(xincr) if xincr not in (None, "") else (hi - lo) / n * 5
            if not w > 0:
                raise AnalysisError("X Increment must be greater than 0")
            gid = np.floor((xs - b0) / w + 1e-12).astype(int)
    else:
        raise AnalysisError("Unknown subgroup method")
    ox, oy = [], []
    for g in np.unique(gid):
        k = gid == g
        gx, gy = xs[k], ys[k]
        if xstats in ("begin", "center", "end") and w is not None:
            vx = b0 + g * w + {"begin": 0, "center": w / 2, "end": w}[xstats]
        elif xstats == "xatminy":
            vx = gx[np.argmin(gy)]
        elif xstats == "xatmaxy":
            vx = gx[np.argmax(gy)]
        else:
            vx = _ystat(gx, {"begin": "first", "center": "ave", "end": "last"}.get(xstats, xstats))
        ox.append(vx)
        oy.append(_ystat(gy, ystats))
    return np.array(ox, float), np.array(oy, float)


REDUCE_EX_SUB = ["ratio", "inter", "bins", "freq"]


def reduce_even(x, y, subgroup="ratio", dx=0.25, bins=10, rfactor=4, rfre=8.0, start=None, end=None, method="ymeanxbinc",
                variation=5.0, seed=None, keep=50):
    xs, ys = _xy(x, y)
    if subgroup == "keep":
        # Original points only, in row order: nothing is averaged or sorted, so every point kept lies on the data.
        inside = np.ones(xs.size, bool)
        if start not in (None, ""):
            inside &= xs >= float(start)
        if end not in (None, ""):
            inside &= xs <= float(end)
        xs, ys = xs[inside], ys[inside]
        if xs.size < 2:
            raise AnalysisError("At least 2 numeric points are required in the X range")
        k = max(2, int(keep))
        rows = np.unique(np.round(np.linspace(0, xs.size - 1, min(k, xs.size))).astype(int))
        return xs[rows], ys[rows]
    o = np.argsort(xs, kind="stable")
    xs, ys = xs[o], ys[o]
    if xs.size < 2:
        raise AnalysisError("At least 2 numeric points are required")
    rng = np.random.default_rng(seed)
    # First and random keep a real point, so they take its X too; the mean sits at the group's middle X.
    choose = {"yfirstxfirst": lambda n: 0, "yranxbinc": lambda n: int(rng.integers(n))}.get(method)

    def group(gx, gy, mid):
        if choose is None:
            return mid, gy.mean()
        i = choose(gy.size)
        return gx[i], gy[i]
    if subgroup == "ratio":
        # A range keeps only its points; the spacing check and the grouping start at its first point.
        inside = np.ones(xs.size, bool)
        if start not in (None, ""):
            inside &= xs >= float(start)
        if end not in (None, ""):
            inside &= xs <= float(end)
        xs, ys = xs[inside], ys[inside]
        if xs.size < 2:
            raise AnalysisError("At least 2 numeric points are required in the X range")
        d = np.diff(xs)
        tol = float(variation) / 100
        if np.any(d < d.mean() * (1 - tol)) or np.any(d > d.mean() * (1 + tol)):
            raise AnalysisError(f"X is not evenly spaced (tolerance {variation}%). Select a SubGroup other than Every N Points.")
        N = max(1, int(rfactor))
        h = (N - 1) * d.mean() / 2
        out = [group(xs[i:i + N], ys[i:i + N], xs[i] + h) for i in range(0, xs.size, N)]
        return np.array([p[0] for p in out], float), np.array([p[1] for p in out], float)
    b0 = xs[0] if start in (None, "") else float(start)
    b1 = xs[-1] if end in (None, "") else float(end)
    if not b1 > b0:
        raise AnalysisError("X End must be greater than X Start")
    if subgroup == "bins":
        nb = max(1, int(bins))
        w = (b1 - b0) / nb
    else:
        w = float(dx) if subgroup == "inter" else 1.0 / float(rfre)
        if not w > 0:
            raise AnalysisError("Interval must be greater than 0")
        nb = max(1, int(math.ceil((b1 - b0) / w - 1e-9)))
    m = (xs >= b0) & (xs <= b1)
    xs, ys = xs[m], ys[m]
    gid = np.floor((xs - b0) / w + 1e-9).astype(int)
    xs, ys, gid = xs[gid < nb], ys[gid < nb], gid[gid < nb]
    ox = b0 + np.arange(nb) * w + (0 if method == "yfirstxfirst" else w / 2)
    oy = np.full(nb, np.nan)
    for g in np.unique(gid):
        ox[g], oy[g] = group(xs[gid == g], ys[gid == g], ox[g])
    return ox, oy


REDUCEDUP_Y = ["mean", "median", "min", "max", "sum", "sd", "se", "rms"]


def reduce_dup_x(x, y, method="mean", tol=1e-8):
    xs, ys = _xy(x, y)
    if xs.size == 0:
        raise AnalysisError("No numeric points")
    o = np.argsort(xs, kind="stable")
    xs, ys = xs[o], ys[o]
    dt = float(tol) * (xs[-1] - xs[0])
    cut = np.r_[0, np.nonzero(np.abs(np.diff(xs)) > dt)[0] + 1, xs.size]
    ox, oy, cx, cn = [], [], [], []
    for i, j in zip(cut[:-1], cut[1:]):
        gx, gy = xs[i:j], ys[i:j]
        c = j - i
        ox.append(gx[(c - 1) // 2])
        oy.append(gy[0] if c == 1 else _ystat(gy, method))
        if c > 1:
            cx.append(gx[(c - 1) // 2])
            cn.append(c)
    return np.array(ox), np.array(oy, float), np.array(cx), np.array(cn, float)


def merge_curves(curves, sortx="asc"):
    X, Y = [], []
    for c in curves:
        xs, ys = _xy(c.get("x"), c.get("y"))
        X.append(xs)
        Y.append(ys)
    X, Y = np.concatenate(X) if X else np.array([]), np.concatenate(Y) if Y else np.array([])
    if sortx in ("asc", "desc"):
        o = np.argsort(X if sortx == "asc" else -X, kind="stable")
        X, Y = X[o], Y[o]
    return X, Y


def _shepard(P, F, Q, nq, nw):
    from scipy.spatial import cKDTree
    n, dim = P.shape
    ncoef = dim * (dim + 1) // 2 + dim
    if n < 2:
        raise AnalysisError("At least 2 points are required")
    nq = min(nq, n - 1)
    nw = min(nw, n - 1)
    tree = cKDTree(P)
    kk = min(n, max(nq, nw) + 2)
    dist, ind = tree.query(P, k=kk)
    iu = [(i, j) for i in range(dim) for j in range(i, dim)]

    def terms(dd):
        return np.column_stack([dd[:, i] * dd[:, j] for i, j in iu] + [dd[:, i] for i in range(dim)])
    coef = np.zeros((n, ncoef))
    rw = np.empty(n)
    for k in range(n):
        o = [(d, i) for d, i in zip(dist[k], ind[k]) if i != k]
        rq = o[nq][0] if nq < len(o) else o[-1][0] * 1.0001
        rw[k] = o[nw][0] if nw < len(o) else o[-1][0] * 1.0001
        nb = np.array([i for _, i in o[:nq]])
        dn = np.array([d for d, _ in o[:nq]])
        if nb.size >= ncoef:
            wgt = (rq - dn) / (rq * dn)
            coef[k] = np.linalg.lstsq(terms(P[nb] - P[k]) * wgt[:, None], (F[nb] - F[k]) * wgt, rcond=None)[0]
    num, den = np.zeros(len(Q)), np.zeros(len(Q))
    exact = np.full(len(Q), np.nan)
    for k in range(n):
        dd = Q - P[k]
        d = np.linalg.norm(dd, axis=1)
        exact[d == 0] = F[k]
        m = (d < rw[k]) & (d > 0)
        if not m.any():
            continue
        w = ((rw[k] - d[m]) / (rw[k] * d[m])) ** 2
        num[m] += w * (F[k] + terms(dd[m]) @ coef[k])
        den[m] += w
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    return np.where(np.isfinite(exact), exact, out)


INTERP2_METHODS = ["nr", "rs", "ta", "wa", "rc", "tps", "rk", "sp"]


def interp2(x, y, z, tx, ty, method="nr", radius=2.0, nq=18, nw=9, smooth=None):
    xs, ys, zs = (_arr(v) for v in (x, y, z))
    n = min(xs.size, ys.size, zs.size)
    P = np.c_[xs[:n], ys[:n]]
    F = zs[:n]
    ok = np.all(np.isfinite(P), axis=1) & np.isfinite(F)
    P, F = P[ok], F[ok]
    if len(P) < 1:
        raise AnalysisError("No numeric XYZ points")
    qx, qy = _arr(tx), _arr(ty)
    m = min(qx.size, qy.size)
    Q = np.c_[qx[:m], qy[:m]]
    good = np.all(np.isfinite(Q), axis=1)
    out = np.full(m, np.nan)
    Qg = Q[good]
    if not len(Qg):
        return out
    if method == "nr":
        from scipy.spatial import cKDTree
        out[good] = F[cKDTree(P).query(Qg)[1]]
    elif method == "wa":
        r2 = float(radius) ** 2
        res = []
        for q in Qg:
            d2 = np.sum((P - q) ** 2, axis=1)
            k = d2 <= r2
            w = 1 / (3 * d2[k] + 1)
            res.append(np.sum(w * F[k]) / np.sum(w) if k.any() else np.nan)
        out[good] = res
    elif method in ("ta", "rc"):
        if len(P) < 3:
            raise AnalysisError("Triangulation requires at least 3 points")
        f = (sint.LinearNDInterpolator if method == "ta" else sint.CloughTocher2DInterpolator)(P, F)
        out[good] = f(Qg[:, 0], Qg[:, 1])
    elif method == "rs":
        out[good] = _shepard(P, F, Qg, int(nq), int(nw))
    elif method == "tps":
        out[good] = sint.RBFInterpolator(P, F, kernel="thin_plate_spline")(Qg)
    elif method == "rk":
        out[good] = _kriging(P, F, Qg, 1.5 if smooth is None else float(smooth))
    elif method == "sp":
        out[good] = _e02ddc(P, F, Qg, 1.0 if smooth is None else float(smooth))
    else:
        raise AnalysisError("Unknown method")
    return out


def _kriging(P, F, Q, lam):
    if not 0 < lam < 2:
        raise AnalysisError("Kriging Smoothing Factor (λ) must be between 0 and 2")
    s = np.ptp(P, axis=0)
    s[s == 0] = 1.0
    A0, B = P / s, Q / s
    n = len(F)
    A = np.zeros((n + 1, n + 1))
    A[:n, :n] = np.linalg.norm(A0[:, None] - A0[None], axis=2) ** lam
    A[n, :n] = A[:n, n] = 1
    b = np.vstack([np.linalg.norm(A0[:, None] - B[None], axis=2) ** lam, np.ones(len(B))])
    w = np.linalg.lstsq(A, b, rcond=None)[0] if n > 1 else np.ones((1, len(B)))
    return F @ w[:n]


def _e02ddc(P, F, Q, s):
    import warnings
    if len(F) < 16:
        raise AnalysisError("Spline (e02ddc) requires at least 16 points")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if not s > 0:
            raise AnalysisError("Spline (e02ddc) Smoothing Factor must be greater than 0")
        sp = sint.SmoothBivariateSpline(P[:, 0], P[:, 1], F, s=float(s))
    tx, ty = sp.get_knots()
    C = sp.get_coeffs().reshape(len(tx) - 4, len(ty) - 4)
    Bx = sint.BSpline.design_matrix(Q[:, 0], tx, 3, extrapolate=True).toarray()
    By = sint.BSpline.design_matrix(Q[:, 1], ty, 3, extrapolate=True).toarray()
    return np.einsum("qi,ij,qj->q", Bx, C, By)


def interp3(x, y, z, f, pts=10, rng=None):
    a = [_arr(v) for v in (x, y, z, f)]
    n = min(v.size for v in a)
    D = np.array([v[:n] for v in a]).T
    D = D[np.all(np.isfinite(D), axis=1)]
    if len(D) < 10:
        raise AnalysisError("At least 10 points are required")
    pts = int(pts)
    if not 2 <= pts <= 200:
        raise AnalysisError("Number of Points must be between 2 and 200")
    rng = rng or [None] * 6
    ax = []
    for i in range(3):
        lo = D[:, i].min() if rng[2 * i] in (None, "") else float(rng[2 * i])
        hi = D[:, i].max() if rng[2 * i + 1] in (None, "") else float(rng[2 * i + 1])
        ax.append(np.linspace(lo, hi, pts))
    G = np.array(np.meshgrid(*ax, indexing="ij")).reshape(3, -1).T
    return G[:, 0], G[:, 1], G[:, 2], _shepard(D[:, :3], D[:, 3], G, 17, 32)


GRID2D_METHODS = ["nearest", "linear", "cubic"]


def grid_interp2d(x, y, z, ncols=10, nrows=10, method="linear", x1=None, x2=None, y1=None, y2=None):
    xs, ys, zs = (_arr(v) for v in (x, y, z))
    n = min(xs.size, ys.size, zs.size)
    ok = np.isfinite(xs[:n]) & np.isfinite(ys[:n]) & np.isfinite(zs[:n])
    xs, ys, zs = xs[:n][ok], ys[:n][ok], zs[:n][ok]
    ux, uy = np.unique(xs), np.unique(ys)
    if ux.size < 2 or uy.size < 2 or ux.size * uy.size != xs.size:
        raise AnalysisError("XYZ data is not a complete grid (X values × Y values must equal the number of points)")
    Z = np.full((ux.size, uy.size), np.nan)
    Z[np.searchsorted(ux, xs), np.searchsorted(uy, ys)] = zs
    if np.isnan(Z).any():
        raise AnalysisError("The XYZ grid has empty cells")
    gx = np.linspace(ux[0] if x1 in (None, "") else float(x1), ux[-1] if x2 in (None, "") else float(x2), int(ncols))
    gy = np.linspace(uy[0] if y1 in (None, "") else float(y1), uy[-1] if y2 in (None, "") else float(y2), int(nrows))
    GY, GX = np.meshgrid(gy, gx, indexing="ij")
    if method == "cubic":
        if ux.size < 4 or uy.size < 4:
            raise AnalysisError("Bicubic requires at least 4 points in each direction")
        out = sint.RectBivariateSpline(ux, uy, Z, kx=3, ky=3)(gx, gy).T
    else:
        f = sint.RegularGridInterpolator((ux, uy), Z, method="nearest" if method == "nearest" else "linear", bounds_error=False, fill_value=None)
        out = f(np.c_[GX.ravel(), GY.ravel()]).reshape(GX.shape)
    return GX.ravel(), GY.ravel(), out.ravel()
