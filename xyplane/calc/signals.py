import numpy as np
from scipy.special import i0

WINDOWS = [("rect", "Rectangle"), ("welch", "Welch"), ("tri", "Triangular"), ("bartlett", "Bartlett"), ("hanning", "Hanning"),
           ("hamming", "Hamming"), ("blackman", "Blackman"), ("gauss", "Gaussian"), ("kaiser", "Kaiser")]


class SignalError(ValueError):
    pass


def window(kind, N, alpha=0.0, beta=0.0):
    n = np.arange(N, dtype=float)
    M = max(N - 1, 1)
    if kind == "rect":
        return np.ones(N)
    if kind == "welch":
        return 1 - ((n - 0.5 * (N - 1)) / (0.5 * (N + 1))) ** 2
    if kind == "tri":
        if N % 2:
            return 2 / (N + 1) * ((N + 1) / 2 - np.abs(n + 1 - (N + 1) / 2))
        return 2 / N * (N / 2 - np.abs(n + 1 - (N + 1) / 2))
    if kind == "bartlett":
        return 2 / M * (M / 2 - np.abs(n - M / 2))
    if kind == "hanning":
        return 0.5 * (1 - np.cos(2 * np.pi * n / M))
    if kind == "hamming":
        return 0.54 - 0.46 * np.cos(2 * np.pi * n / M)
    if kind == "blackman":
        return 0.42 - 0.5 * np.cos(2 * np.pi * n / M) + 0.08 * np.cos(4 * np.pi * n / M)
    if kind == "gauss":
        return np.exp(-0.5 * (alpha * (2 * n / M - 1)) ** 2)
    if kind == "kaiser":
        return i0(beta * np.sqrt(np.clip(1 - (2 * n / M - 1) ** 2, 0, None))) / i0(beta)
    raise SignalError(f"Unknown window type: {kind}")


def interval_of(x, n):
    if x is None:
        return 1.0
    x = np.asarray(x, float)[:n]
    x = x[np.isfinite(x)]
    if len(x) < 2 or x[-1] == x[0]:
        return 1.0
    return float((x[-1] - x[0]) / (len(x) - 1))


def _clean(y):
    y = np.asarray(y, dtype=complex if np.iscomplexobj(y) else float)
    ok = np.isfinite(y)
    return y[ok]


def _phase(F, unwrap):
    ph = np.degrees(np.arctan2(F.imag, F.real))
    if unwrap and len(ph) > 1:
        ph = np.unwrap(ph, period=360)
    return ph


def fft1(y, dt=1.0, win="rect", alpha=0.0, beta=0.0, correct="amp", norma=False, shift=True, unwrap=True,
         factor="ee", st="auto", norm="msa"):
    y = _clean(y)
    N = len(y)
    if N < 2:
        raise SignalError("At least 2 points are required")
    w = window(win, N, alpha, beta)
    F = np.fft.fft(y * w) if factor == "ee" else np.fft.ifft(y * w) * N
    if correct == "amp":
        F = F * (N / np.sum(w))
    elif correct == "power":
        F = F * np.sqrt(N / np.sum(w * w))
    two = st == "twoside" or (st == "auto" and np.iscomplexobj(y))
    freq = np.arange(N) / (N * dt)
    m2 = (F.real ** 2 + F.imag ** 2)
    pd = {"msa": m2 / N ** 2, "ssa": m2 / N, "tisa": dt * m2 / N}[norm]
    if two:
        amp = np.sqrt(m2) / N
        power = pd
        nf = np.full(N, 1.0 / N)
        if shift:
            k = N // 2 + 1
            idx = np.r_[np.arange(k, N), np.arange(0, k)]
            F, amp, power, nf = F[idx], amp[idx], power[idx], nf[idx]
            freq = np.r_[freq[k:] - 1 / dt, freq[:k]]
    else:
        K = N // 2 + 1
        F, freq = F[:K], freq[:K]
        sc = np.full(K, 2.0)
        sc[0] = 1
        if N % 2 == 0:
            sc[-1] = 1
        amp = np.sqrt(m2[:K]) / N * sc
        power = pd[:K] * sc
        nf = np.full(K, 1.0 / N)
    mag = np.abs(F)
    re, im = F.real.copy(), F.imag.copy()
    if norma:
        re, im, mag = re * nf, im * nf, mag * nf
    with np.errstate(divide="ignore"):
        db = 20 * np.log10(amp)
    fin = db[np.isfinite(db)]
    return {"freq": freq, "re": re, "im": im, "mag": mag, "amp": amp, "phase": _phase(F, unwrap), "power": power,
            "db": db, "ndb": db - (fin.max() if fin.size else 0), "rms": amp * np.sqrt(2) / 2, "sqamp": amp ** 2,
            "sqmag": mag ** 2, "two": two, "dt": dt, "n": N}


def ifft1(re, im=None, dt=1.0, shift=True, win="rect", alpha=0.0, beta=0.0, correct="amp", factor="ee", unwrap=True):
    re = np.asarray(re, float)
    im = np.zeros_like(re) if im is None else np.asarray(im, float)
    n = min(len(re), len(im))
    z = re[:n] + 1j * im[:n]
    z = z[np.isfinite(z)]
    N = len(z)
    if N < 2:
        raise SignalError("At least 2 points are required")
    if shift:
        z = np.roll(z, N // 2 + 1)
    w = window(win, N, alpha, beta)
    zz = z * w
    if correct == "amp":
        zz = zz * (N / np.sum(w))
    elif correct == "power":
        zz = zz * np.sqrt(N / np.sum(w * w))
    f = np.fft.ifft(zz) if factor == "ee" else np.fft.fft(zz) / N
    t = np.arange(N) * (1.0 / (N * dt))
    return {"time": t, "re": f.real, "im": f.imag, "amp": np.abs(f), "phase": _phase(f, unwrap), "n": N}


FILTERS = [("low", "Low Pass"), ("high", "High Pass"), ("bandpass", "Band Pass"), ("bandblock", "Band Block"),
           ("threshold", "Threshold"), ("lowpp", "Low Pass Parabolic")]


def auto_values(x, y):
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    N = int(ok.sum())
    dt = interval_of(None if x is None else np.asarray(x, float)[ok], N)
    fmax = 1 / (2 * dt)
    thr = 0.1 * float(np.max(np.abs(np.fft.fft(y[ok])))) if N else 0.0
    return {"cutoff": 0.25 * fmax, "freq1": 0.25 * fmax, "freq2": 0.75 * fmax, "pass": 0.25 * fmax, "stop": 0.75 * fmax, "thr": thr}


def fft_filter(x, y, kind="low", cutoff=0.0, freq1=0.0, freq2=-1.0, passf=-1.0, stop=-1.0, threshold=-1.0, offset=True):
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    yy = y[ok]
    N = len(yy)
    if N < 4:
        raise SignalError("At least 4 points are required")
    dt = interval_of(None if x is None else np.asarray(x, float)[ok], N)
    F = np.fft.fft(yy)
    f = np.abs(np.fft.fftfreq(N, dt))
    fmax = 1 / (2 * dt)
    auto = lambda v, r: v if v is not None and v > 0 else r * fmax
    if kind == "low":
        g = (f <= auto(cutoff, 0.25)).astype(float)
    elif kind == "high":
        g = (f >= auto(cutoff, 0.25)).astype(float)
    elif kind in ("bandpass", "bandblock"):
        f1 = freq1 if freq1 and freq1 > 0 else 0.25 * fmax
        f2 = freq2 if freq2 is not None and freq2 > 0 else 0.75 * fmax
        if kind == "bandpass":
            g = ((f >= f1) & (f <= f2)).astype(float)
        else:
            df = 1 / (N * dt)
            k = np.rint(f / df)
            g = ~((k >= np.ceil(f1 / df - 1e-9)) & (k <= np.ceil(f2 / df - 1e-9)))
            g = g.astype(float)
    elif kind == "lowpp":
        p1 = passf if passf is not None and passf >= 0 else 0.25 * fmax
        p2 = stop if stop is not None and stop > 0 else 0.75 * fmax
        g = np.where(f <= p1, 1.0, np.where(f >= p2, 0.0, 1 - (f - p1) ** 2 / max(p2 - p1, 1e-300) ** 2))
    elif kind == "threshold":
        mag = np.abs(F)
        th = threshold if threshold is not None and threshold >= 0 else auto_values(x, y)["thr"]
        g = (mag > th).astype(float)
    else:
        raise SignalError(f"Unknown filter type: {kind}")
    if kind in ("high", "bandpass", "bandblock"):
        g[0] = 1.0 if offset else 0.0
    out = np.full(len(y), np.nan)
    out[ok] = np.fft.ifft(F * g).real
    return out


def _resp(r, L, norm, wrap):
    if norm:
        q = float(np.sqrt(np.sum(r * r)))
        r = r / q if q else r
    R = np.zeros(L)
    for k in range(len(r)):
        R[k % L] += r[k]
    if wrap:
        R = np.roll(R, -int(np.argmax(r)) % L)
    return R


def conv(sig, resp, dt=1.0, norm=False, wrap=False, circular=False):
    s = _clean(sig)
    r = _clean(resp)
    if len(s) < 1 or len(r) < 1:
        raise SignalError("Signal and response are required")
    n, m = len(s), len(r)
    L = n if circular else n + m - 1
    S = np.zeros(L)
    S[:n] = s
    out = np.fft.ifft(np.fft.fft(S) * np.fft.fft(_resp(r, L, norm, wrap))).real
    return np.arange(L) * dt, out


def deconv(sig, resp, dt=1.0, norm=True, wrap=False):
    s = _clean(sig)
    r = _clean(resp)
    n, m = len(s), len(r)
    if m > n or m < 1:
        raise SignalError("Response is longer than signal")
    R = np.fft.fft(_resp(r, n, norm, wrap))
    if np.any(np.abs(R) < 1e-300):
        raise SignalError("Cannot solve: the Fourier transform of the response contains zeros")
    q = np.fft.ifft(np.fft.fft(s) / R).real[:n - m + 1]
    return np.arange(len(q)) * dt, q


def corr1(a, b, dt=1.0, kind="linear", norm=False):
    a = _clean(a)
    b = _clean(b)
    n, m = len(a), len(b)
    if n < 1 or m < 1:
        raise SignalError("Two signals are required")
    if kind == "circular":
        N = max(n, m)
        aa = np.zeros(N)
        bb = np.zeros(N)
        aa[:n], bb[:m] = a, b
        r = np.fft.ifft(np.fft.fft(aa) * np.conj(np.fft.fft(bb))).real
        lag = np.arange(N)
    else:
        r = np.correlate(a, b, mode="full")
        lag = np.arange(-(m - 1), n)
    if norm:
        den = np.sqrt(np.sum(a * a) * np.sum(b * b))
        r = r / den if den else r
    return lag * dt, r
