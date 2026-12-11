"""Axis math: ranges, ticks and tick labels. Pure functions with no Qt."""

import math
from dataclasses import dataclass, field

import numpy as np

NICE_STEPS = (1.0, 2.0, 2.5, 5.0)
MIN_TICKS = 3
MAX_TICKS = 10
TARGET_TICKS = 6
EPS = 1e-9


def canon_scale(scale):
    return "log10" if scale in ("log", "log10") else "linear"


def nice_step(span, target=TARGET_TICKS):
    """The step 1, 2, 2.5 or 5 times a power of 10 that gives about `target` major ticks over `span`."""
    if not (span > 0) or not math.isfinite(span):
        return 1.0
    exp = math.floor(math.log10(span / target))
    best, best_key = 1.0, None
    for e in (exp - 1, exp, exp + 1):
        for m in NICE_STEPS:
            step = m * 10.0 ** e
            n = span / step + 1
            key = (abs(n - target), -step)
            if best_key is None or key < best_key:
                best, best_key = step, key
    return best


def valid_range(rng, scale="linear"):
    try:
        lo, hi = float(rng[0]), float(rng[1])
    except (TypeError, ValueError, IndexError):
        return False
    if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
        return False
    return lo > 0 if canon_scale(scale) == "log10" else True


def _round(v):
    return float(f"{v:.12g}")


def auto_range(lo, hi, scale="linear", pad_lo=True, pad_hi=True):
    """A range with round ends that covers lo..hi with breathing room so points do not touch the box."""
    log = canon_scale(scale) == "log10"
    if not (lo is not None and hi is not None and math.isfinite(lo) and math.isfinite(hi)):
        return (1.0, 10.0) if log else (0.0, 1.0)
    lo, hi = min(lo, hi), max(lo, hi)
    if log:
        if hi <= 0:
            return (1.0, 10.0)
        if lo <= 0:
            lo = hi / 1e3
        log_lo, log_hi = math.log10(lo), math.log10(hi)
        a, b = math.floor(log_lo + EPS), math.ceil(log_hi - EPS)
        if a == b:
            b += 1
        span_log = b - a
        if pad_lo and (log_lo - a) < 0.02 * span_log:
            a -= 1
        if pad_hi and (b - log_hi) < 0.02 * span_log:
            b += 1
        return (10.0 ** a, 10.0 ** b)
    if lo == hi:
        delta = abs(lo) * 0.5 or 1.0
        lo, hi = lo - delta, hi + delta
    # The step that make_ticks picks for the rounded range must equal the step used to round,
    # otherwise the range ends fall between ticks.
    step = nice_step(hi - lo)
    r_lo = _round(math.floor(lo / step + EPS) * step)
    r_hi = _round(math.ceil(hi / step - EPS) * step)
    r_span = r_hi - r_lo
    if pad_lo and (lo - r_lo) < 0.02 * r_span:
        r_lo = _round(r_lo - step)
    if pad_hi and (r_hi - hi) < 0.02 * r_span:
        r_hi = _round(r_hi + step)
    if (r_hi - r_lo) / step + 1 > MAX_TICKS + EPS:
        step = nice_step(r_hi - r_lo)
        r_lo = _round(math.floor(r_lo / step + EPS) * step)
        r_hi = _round(math.ceil(r_hi / step - EPS) * step)
    return (r_lo, r_hi)


def data_extent(arrays, scale="linear"):
    """Min and max of the finite values in the arrays. Log scale ignores values <= 0. None when nothing is left."""
    lo, hi = math.inf, -math.inf
    for a in arrays:
        a = np.asarray(a, dtype=float)
        a = a[np.isfinite(a)]
        if canon_scale(scale) == "log10":
            a = a[a > 0]
        if a.size:
            lo, hi = min(lo, float(a.min())), max(hi, float(a.max()))
    return None if lo > hi else (lo, hi)


@dataclass
class Ticks:
    major: list = field(default_factory=list)
    minor: list = field(default_factory=list)
    step: float = 1.0


def _aligned_step(lo, hi):
    """The nice step that puts ticks on both ends of the range and gives the number of ticks closest to 6.
    None when no nice step does, as for a range typed by hand."""
    span = hi - lo
    exp = math.floor(math.log10(span / TARGET_TICKS))
    best, best_key = None, None
    for e in (exp - 1, exp, exp + 1):
        for m in NICE_STEPS:
            step = m * 10.0 ** e
            n = span / step + 1
            on_ends = all(abs(v / step - round(v / step)) < 1e-6 for v in (lo, hi))
            if on_ends and MIN_TICKS <= n <= MAX_TICKS:
                key = (abs(n - TARGET_TICKS), -step)
                if best_key is None or key < best_key:
                    best, best_key = step, key
    return best


def _linear_ticks(lo, hi, step, minor):
    span = hi - lo
    if not (step and step > 0 and MIN_TICKS <= span / step + 1 <= MAX_TICKS + EPS):
        step = _aligned_step(lo, hi) or nice_step(span)
    first = math.ceil(lo / step - EPS)
    last = math.floor(hi / step + EPS)
    major = [_round(k * step) for k in range(first, last + 1)]
    minors = []
    n = max(int(minor), 0)
    if n:
        sub = step / (n + 1)
        for k in range(first - 1, last + 1):
            for j in range(1, n + 1):
                v = _round(k * step + j * sub)
                if lo - EPS * span <= v <= hi + EPS * span:
                    minors.append(v)
    return Ticks(major, minors, step)


def _log_ticks(lo, hi):
    a, b = math.ceil(math.log10(lo) - EPS), math.floor(math.log10(hi) + EPS)
    n = b - a + 1
    stride = 1 if n <= MAX_TICKS else math.ceil(n / TARGET_TICKS)
    major = [10.0 ** k for k in range(a, b + 1, stride)]
    minors = []
    if stride == 1:
        for k in range(math.floor(math.log10(lo)), math.ceil(math.log10(hi)) + 1):
            for m in range(2, 10):
                v = m * 10.0 ** k
                if lo <= v <= hi:
                    minors.append(v)
    return Ticks(major, minors, float(stride))


def make_ticks(lo, hi, scale="linear", step=None, minor=1):
    """Major and minor tick values in lo..hi. A valid `step` stays while it gives 3 to 10 major ticks."""
    if canon_scale(scale) == "log10":
        return _log_ticks(lo, hi)
    return _linear_ticks(lo, hi, step, minor)


def _decimals(step):
    for d in range(0, 12):
        if abs(round(step, d) - step) <= 1e-9 * max(abs(step), 1e-300):
            return d
    return 12


def _clean_zero(label):
    stripped = label.replace(",", "")
    try:
        if float(stripped) == 0.0 and label.startswith("-"):
            return label[1:]
    except ValueError:
        pass
    return label


def format_ticks(ticks, scale="linear", fmt="decimal", decimals=-1):
    """Labels for the major ticks. By default decimals follow the step."""
    if canon_scale(scale) == "log10" and fmt == "decimal" and decimals < 0:
        out = []
        for v in ticks.major:
            k = round(math.log10(v))
            out.append(f"{v:.{max(-k, 0)}f}" if -3 <= k <= 4 else f"1E{k}")
        return out
    if not ticks.major:
        return []
    if fmt == "decimal" and decimals < 0:
        big = max(abs(v) for v in ticks.major)
        small = min((abs(v) for v in ticks.major if v), default=1.0)
        if big >= 1e7 or small < 1e-4:
            return [_clean_zero(f"{v:g}") for v in ticks.major]
        d = _decimals(ticks.step)
        return [_clean_zero(f"{v:.{d}f}") for v in ticks.major]
    if fmt == "scientific":
        d = 2 if decimals < 0 else decimals
        return ["0" if v == 0 else _clean_zero(f"{v:.{d}E}") for v in ticks.major]
    if fmt == "engineering":
        d = 1 if decimals < 0 else decimals
        out = []
        for v in ticks.major:
            if v == 0:
                out.append("0")
                continue
            exp3 = 3 * math.floor(math.log10(abs(v)) / 3.0)
            mant = v / (10.0 ** exp3)
            if abs(round(mant, d)) >= 1000.0:
                exp3 += 3
                mant /= 1000.0
            out.append(_clean_zero(f"{mant:.{d}f}E{exp3:+d}"))
        return out
    d = _decimals(ticks.step) if decimals < 0 else decimals
    sep = "," if fmt == "thousands" else ""
    return [_clean_zero(f"{v:{sep}.{d}f}") for v in ticks.major]


def to_unit(values, lo, hi, scale="linear"):
    """Map data values to 0..1 across the range. Log scale gives NaN for values <= 0."""
    v = np.asarray(values, dtype=float)
    if canon_scale(scale) == "log10":
        with np.errstate(divide="ignore", invalid="ignore"):
            v = np.where(v > 0, np.log10(np.where(v > 0, v, 1.0)), np.nan)
        lo, hi = math.log10(lo), math.log10(hi)
    return (v - lo) / (hi - lo)


def from_unit(frac, lo, hi, scale="linear"):
    f = np.asarray(frac, dtype=float)
    if canon_scale(scale) == "log10":
        a, b = math.log10(lo), math.log10(hi)
        return 10.0 ** (a + f * (b - a))
    return lo + f * (hi - lo)


def zoom_range(lo, hi, anchor, factor, scale="linear"):
    """Scale the span by 1/factor around the data value `anchor`, which stays where it is."""
    f = float(to_unit(anchor, lo, hi, scale))
    a, b = (math.log10(lo), math.log10(hi)) if canon_scale(scale) == "log10" else (lo, hi)
    span = (b - a) / factor
    na = (a + f * (b - a)) - f * span
    nb = na + span
    if canon_scale(scale) == "log10":
        return 10.0 ** na, 10.0 ** nb
    return na, nb


def pan_range(lo, hi, frac, scale="linear"):
    """Shift the range by `frac` of its span (positive moves the view toward larger values)."""
    if canon_scale(scale) == "log10":
        a, b = math.log10(lo), math.log10(hi)
        d = frac * (b - a)
        return 10.0 ** (a + d), 10.0 ** (b + d)
    d = frac * (hi - lo)
    return lo + d, hi + d
