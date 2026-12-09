import math

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import curve_fit
from scipy.signal import savgol_filter
from scipy.special import voigt_profile

METHODS = [("max", "Local Maximum"), ("win", "Window Search"), ("first", "1st Derivative"), ("second", "2nd Derivative (Hidden Peaks)")]
FILTERS = [("none", "None"), ("h", "By Height"), ("num", "By Number"), ("hp", "By Height %")]


class PeakError(ValueError):
    pass


def _smooth(y, win):
    win = int(win or 0)
    if win < 3:
        return np.asarray(y, float)
    if win % 2 == 0:
        win += 1
    win = min(win, len(y) - (1 - len(y) % 2))
    return savgol_filter(y, win, 2, mode="interp") if win >= 3 else np.asarray(y, float)


def _deriv(x, y):
    d = np.empty_like(y)
    s = np.diff(y) / np.diff(x)
    d[1:-1] = (s[:-1] + s[1:]) / 2
    d[0], d[-1] = s[0], s[-1]
    return d


def find_peaks(x, y, method="max", direction="b", npts=2, smooth=0, filt="h", value=0.0, option="p", height=20.0, width=50.0):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    idx = np.flatnonzero(ok)
    xs, ys = x[ok], y[ok]
    n = len(ys)
    if n < 3:
        raise PeakError("At least 3 points are required")
    ys_s = _smooth(ys, smooth)
    cands = []
    signs = {"p": [1], "n": [-1], "b": [1, -1]}[direction]
    if method == "max":
        k = max(1, int(npts))
        for sg in signs:
            v = sg * ys_s
            for i in range(k, n - k):
                if v[i] > 0 and v[i] > v[i - k:i].max() and v[i] >= v[i + 1:i + k + 1].max():
                    cands.append((i, sg))
    elif method == "win":
        span = float(np.ptp(xs)) or 1.0
        hh = height / 100 * (float(np.max(np.abs(ys_s))) or 1) if option == "p" else height
        ww = width / 100 * span if option == "p" else width
        o = np.argsort(xs, kind="stable")
        for sg in signs:
            v = sg * ys_s
            for i in range(n):
                if not v[i] > 0:
                    continue
                hw = min(ww / 2, xs[i] - xs[o[0]], xs[o[-1]] - xs[i])
                lo = int(np.searchsorted(xs[o], xs[i] - hw, side="left"))
                hi = int(np.searchsorted(xs[o], xs[i] + hw, side="right")) - 1
                seg = o[lo:hi + 1]
                if len(seg) < 3:
                    continue
                a, b = int(seg[0]), int(seg[-1])
                left, right = seg[seg < i], seg[seg > i]
                if (len(left) and v[i] <= v[left].max()) or (len(right) and v[i] < v[right].max()):
                    continue
                if v[i] - max(v[a], v[b]) >= hh:
                    cands.append((i, sg))
    elif method in ("first", "second"):
        d1 = _deriv(xs, ys_s)
        if method == "first":
            for sg in signs:
                for i in range(1, n - 1):
                    if sg * d1[i - 1] > 0 and sg * d1[i + 1] < 0 and sg * ys_s[i] >= sg * ys_s[i - 1] and sg * ys_s[i] >= sg * ys_s[i + 1]:
                        cands.append((i, sg))
        else:
            d2 = _deriv(xs, d1)
            for sg in signs:
                v = -sg * d2
                for i in range(1, n - 1):
                    if v[i] > v[i - 1] and v[i] >= v[i + 1] and v[i] > 0:
                        cands.append((i, sg))
    else:
        raise PeakError(f"Unknown method: {method}")
    cands = sorted(set(cands))
    ref = max(abs(float(np.max(ys))), abs(float(np.min(ys))))
    hgt = lambda c: abs(ys[c[0]])
    if filt == "h" and value:
        cands = [c for c in cands if hgt(c) >= value]
    elif filt == "hp" and value:
        cands = [c for c in cands if hgt(c) >= value / 100 * ref]
    elif filt == "num" and value:
        cands = sorted(sorted(cands, key=lambda c: (hgt(c), c[0]), reverse=True)[:int(value)])
    center = [c[0] for c in cands]
    left, right = [], []
    for i, sg in cands:
        v = sg * ys
        half = v[i] - (v[i] - min(v)) / 2
        l = i
        while l > 0 and v[l - 1] >= half and v[l - 1] <= v[l] + 1e-300:
            l -= 1
        r = i
        while r < n - 1 and v[r + 1] >= half and v[r + 1] <= v[r] + 1e-300:
            r += 1
        left.append(l)
        right.append(r)
    m = lambda a: [int(idx[i]) for i in a]
    return {"center": m(center), "left": m(left), "right": m(right), "sign": [c[1] for c in cands]}


BASE_MODES = [("none", "None"), ("const", "Constant"), ("user", "User Defined (anchor points)"), ("als", "Asymmetric Least Squares Smoothing"),
              ("endw", "End Points Weighted")]
CONST_KINDS = [("min", "Minimum"), ("max", "Maximum"), ("mean", "Mean"), ("median", "Median"), ("custom", "Custom")]
ANCHOR_METHODS = [("d2", "2nd Derivative (zero)"), ("ends", "End Points"), ("even", "Evenly Spaced (lower envelope)")]
CONNECT = [("line", "Line"), ("spline", "Spline"), ("poly", "Fitting: Polynomial")]


def anchor_points(x, y, n=8, method="d2", smooth=0):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    N = len(y)
    n = max(2, int(n))
    if method == "ends" or N <= n:
        return [0, N - 1] if method == "ends" else list(range(N))
    win = int(smooth) or max(5, (N // 50) | 1)
    ys = _smooth(y, win)
    if method == "d2":
        d2 = _deriv(x, _deriv(x, ys))
        thr = 2 * np.median(np.abs(d2 - np.median(d2))) + 1e-300
        bad = np.abs(d2) > 3 * thr
        k = max(1, win)
        bad = np.convolve(bad.astype(float), np.ones(2 * k + 1), mode="same") > 0
        good = np.flatnonzero(~bad)
        if len(good) < n:
            good = np.arange(N)
    else:
        good = np.arange(N)
    seg = np.array_split(good, n)
    out = []
    for s in seg:
        if len(s):
            out.append(int(s[np.argmin(ys[s])]) if method == "even" else int(s[np.argmin(np.abs(ys[s] - np.median(ys[s])))]))
    out[0] = int(good[0])
    out[-1] = int(good[-1])
    return sorted(set(out))


def baseline(x, y, mode="user", const="min", cval=0.0, anchors=None, connect="line", order=2, als_lambda=1e4, als_p=0.001,
             als_iter=10, endw_pct=5.0):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    N = len(y)
    if mode == "none":
        return np.zeros(N)
    if mode == "const":
        v = {"min": np.min(y), "max": np.max(y), "mean": np.mean(y), "median": np.median(y)}.get(const, cval)
        return np.full(N, float(v))
    if mode == "als":
        from scipy import sparse
        from scipy.sparse.linalg import spsolve
        D = sparse.diags([1, -2, 1], [0, -1, -2], shape=(N, N - 2), dtype=float)
        L = als_lambda * D.dot(D.T)
        w = np.ones(N)
        z = y
        for _ in range(int(als_iter)):
            W = sparse.spdiags(w, 0, N, N)
            z = spsolve((W + L).tocsc(), w * y)
            w = als_p * (y > z) + (1 - als_p) * (y < z)
        return np.asarray(z, float)
    if mode == "endw":
        k = max(1, int(round(N * endw_pct / 100)))
        i = np.r_[0:k, N - k:N]
        b, a = np.polyfit(x[i], y[i], 1)
        return a + b * x
    a = sorted(set(int(i) for i in (anchors if anchors is not None else anchor_points(x, y))))
    ax, ay = x[a], y[a]
    if len(a) < 2:
        return np.full(N, float(ay[0]) if len(a) else 0.0)
    if connect == "spline" and len(a) >= 3:
        return CubicSpline(ax, ay, bc_type="not-a-knot")(x)
    if connect == "poly":
        c = np.polyfit(ax, ay, min(int(order), len(a) - 1))
        return np.polyval(c, x)
    return np.interp(x, ax, ay)


def integrate_peaks(x, y, centers, sign=None):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    cs = sorted(int(c) for c in centers)
    N = len(y)
    out = []
    for k, c in enumerate(cs):
        sg = 1 if y[c] >= 0 else -1
        v = sg * y
        lo_lim = cs[k - 1] if k else 0
        hi_lim = cs[k + 1] if k + 1 < len(cs) else N - 1
        l = c
        while l > lo_lim and v[l - 1] > 0:
            l -= 1
        if l > lo_lim or (k and l == lo_lim):
            pass
        if k and l <= lo_lim:
            l = lo_lim + int(np.argmin(v[lo_lim:c + 1]))
        r = c
        while r < hi_lim and v[r + 1] > 0:
            r += 1
        if k + 1 < len(cs) and r >= hi_lim:
            r = c + int(np.argmin(v[c:hi_lim + 1]))
        xs, ys = x[l:r + 1], y[l:r + 1]
        area = float(np.trapezoid(ys, xs)) if len(xs) > 1 else 0.0
        h = float(y[c])
        half = abs(h) / 2
        def cross(i, step):
            j = i
            while 0 <= j + step < N and sg * y[j + step] > half:
                j += step
            if not 0 <= j + step < N:
                return x[j]
            y1, y2 = sg * y[j], sg * y[j + step]
            return x[j] + (x[j + step] - x[j]) * (y1 - half) / (y1 - y2) if y1 != y2 else x[j]
        fw = abs(cross(c, 1) - cross(c, -1))
        cen = float(np.trapezoid(xs * ys, xs) / area) if area else float(x[c])
        out.append({"index": k + 1, "area": area, "row": c + 1, "x1": float(x[l]), "x2": float(x[r]), "fwhm": float(fw),
                    "center": float(x[c]), "height": h, "centroid": cen})
    tot = sum(abs(p["area"]) for p in out) or 1
    for p in out:
        p["pct"] = abs(p["area"]) / tot * 100
    return out


PEAK_FUNCS = [("Gauss", "Gaussian"), ("Lorentz", "Lorentzian"), ("Voigt", "Voigt")]
FUNC_PARAMS = {"Gauss": ["xc", "w", "A"], "Lorentz": ["xc", "w", "A"], "Voigt": ["xc", "A", "wG", "wL"]}


def _one(func, x, p):
    if func == "Gauss":
        xc, w, A = p
        return A / (w * math.sqrt(math.pi / 2)) * np.exp(-2 * ((x - xc) / w) ** 2)
    if func == "Lorentz":
        xc, w, A = p
        return 2 * A / math.pi * w / (4 * (x - xc) ** 2 + w ** 2)
    xc, A, wG, wL = p
    return A * voigt_profile(x - xc, abs(wG) / (2 * math.sqrt(2 * math.log(2))), abs(wL) / 2)


def fwhm_of(func, p):
    if func == "Gauss":
        return abs(p[1]) * math.sqrt(math.log(4))
    if func == "Lorentz":
        return abs(p[1])
    wG, wL = abs(p[2]), abs(p[3])
    return 0.5346 * wL + math.sqrt(0.2166 * wL * wL + wG * wG)


def height_of(func, p):
    return float(_one(func, np.array([p[0]]), p)[0])


def multi_peak_fit(x, y, centers, func="Gauss", fix_y0=None):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    xs, ys = x[ok], y[ok]
    o = np.argsort(xs)
    xs, ys = xs[o], ys[o]
    cs = sorted(float(c) for c in centers)
    if not cs:
        raise PeakError("Select at least one peak center")
    k = max(1, len(xs) // 20)
    y0 = float(np.median(np.r_[ys[:k], ys[-k:]])) if fix_y0 is None else float(fix_y0)
    span = float(np.ptp(xs)) or 1.0
    p0 = []
    for j, c in enumerate(cs):
        i = int(np.argmin(np.abs(xs - c)))
        h = float(ys[i] - y0) or 1e-6
        gap = min([abs(c - d) for d in cs if d != c] or [span / 4])
        half = np.flatnonzero(np.abs(ys - y0) >= abs(h) / 2)
        run_l = i
        while run_l > 0 and abs(ys[run_l - 1] - y0) >= abs(h) / 2:
            run_l -= 1
        run_r = i
        while run_r < len(ys) - 1 and abs(ys[run_r + 1] - y0) >= abs(h) / 2:
            run_r += 1
        fw = float(xs[run_r] - xs[run_l]) or span / 20
        fw = min(fw, gap) if len(cs) > 1 else fw
        if func == "Gauss":
            w = fw / 1.1774100225154747
            p0 += [c, w, h * w * math.sqrt(math.pi / 2)]
        elif func == "Lorentz":
            p0 += [c, fw, h * math.pi * fw / 2]
        else:
            p0 += [c, h * fw * 1.3, fw / 2, fw / 2]
    np_ = len(FUNC_PARAMS[func])
    free_y0 = fix_y0 is None

    def model(t, *q):
        b = q[0] if free_y0 else y0
        r = q[1:] if free_y0 else q
        s = np.full_like(t, b, dtype=float)
        for j in range(len(cs)):
            s = s + _one(func, t, r[j * np_:(j + 1) * np_])
        return s
    q0 = ([y0] if free_y0 else []) + p0
    if len(xs) <= len(q0):
        raise PeakError(f"At least {len(q0) + 1} points are required")
    q, cov = curve_fit(model, xs, ys, p0=q0, maxfev=40000)
    se = np.sqrt(np.clip(np.diag(cov), 0, None)) if np.all(np.isfinite(cov)) else np.full(len(q), np.nan)
    yhat = model(xs, *q)
    dof = len(xs) - len(q)
    rss = float(np.sum((ys - yhat) ** 2))
    tss = float(np.sum((ys - ys.mean()) ** 2))
    params = []
    if free_y0:
        params.append({"peak": "", "name": "y0", "value": float(q[0]), "se": float(se[0])})
    else:
        params.append({"peak": "", "name": "y0", "value": y0, "se": 0.0, "fixed": True})
    off = 1 if free_y0 else 0
    pk = []
    for j in range(len(cs)):
        pj = list(q[off + j * np_: off + (j + 1) * np_])
        for m, nm in enumerate(FUNC_PARAMS[func]):
            params.append({"peak": f"Peak{j + 1}", "name": f"{nm}_{j + 1}", "value": float(pj[m]), "se": float(se[off + j * np_ + m])})
        area = pj[2] if func in ("Gauss", "Lorentz") else pj[1]
        pk.append({"center": float(pj[0]), "height": height_of(func, pj), "area": float(area), "fwhm": float(fwhm_of(func, pj))})
    xc = np.linspace(xs.min(), xs.max(), 1000)
    comp = []
    for j in range(len(cs)):
        pj = q[off + j * np_: off + (j + 1) * np_]
        comp.append(_one(func, xc, pj) + (q[0] if free_y0 else y0))
    st = {"n": len(xs), "dof": dof, "rss": rss, "reduced_chisq": rss / dof if dof > 0 else float("nan"),
          "r2": 1 - rss / tss if tss > 0 else float("nan"),
          "adj_r2": 1 - (rss / dof) / (tss / (len(xs) - 1)) if dof > 0 and tss > 0 else float("nan")}
    return {"func": func, "params": params, "peaks": pk, "stats": st, "curve": {"x": xc, "y": model(xc, *q), "comp": comp},
            "fitted": (xs, yhat)}
