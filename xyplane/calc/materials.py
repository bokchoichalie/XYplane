"""Elastic modulus of a stress–strain curve.

Every function takes strain as a plain ratio (mm/mm) and stress in Pa, and gives the modulus in Pa. Only the
rising part of the curve, up to the highest stress, is used: after the peak the same strain can carry another
stress, and a slope there is not an elastic modulus."""

import numpy as np

METHODS = (("fit", "Fit"), ("chord", "Chord"), ("tangent", "Tangent"))


def rising_part(strain, stress):
    """The finite points up to the highest stress, in strain order. The strain must increase there."""
    strain = np.asarray(strain, float)
    stress = np.asarray(stress, float)
    ok = np.isfinite(strain) & np.isfinite(stress)
    strain, stress = strain[ok], stress[ok]
    if strain.size < 2:
        raise ValueError("Needs at least 2 points with both strain and stress.")
    end = int(np.argmax(stress)) + 1
    strain, stress = strain[:end], stress[:end]
    if strain.size < 2:
        raise ValueError("The highest stress is at the first point, so there is no rising part.")
    if np.any(np.diff(strain) <= 0):
        raise ValueError("The strain must increase up to the highest stress.")
    return strain, stress


def _line(x, y, through_origin):
    """(slope, intercept, R², standard error of the slope) of a least-squares line."""
    n = x.size
    if through_origin:
        sxx = float(np.dot(x, x))
        if sxx == 0:
            raise ValueError("All strains in the range are zero.")
        slope, intercept = float(np.dot(x, y)) / sxx, 0.0
        resid = y - slope * x
        dof = n - 1
        se = float(np.sqrt(np.dot(resid, resid) / dof / sxx)) if dof > 0 else float("nan")
        total = float(np.dot(y, y))
    else:
        xm, ym = x.mean(), y.mean()
        sxx = float(np.dot(x - xm, x - xm))
        if sxx == 0:
            raise ValueError("All strains in the range are equal.")
        slope = float(np.dot(x - xm, y - ym)) / sxx
        intercept = float(ym - slope * xm)
        resid = y - (slope * x + intercept)
        dof = n - 2
        se = float(np.sqrt(np.dot(resid, resid) / dof / sxx)) if dof > 0 else float("nan")
        total = float(np.dot(y - ym, y - ym))
    r2 = 1.0 - float(np.dot(resid, resid)) / total if total > 0 else float("nan")
    return slope, intercept, r2, se


def modulus_fit(strain, stress, start, end, through_origin=False):
    """The slope of the least-squares line through the points with start <= strain <= end."""
    if not start < end:
        raise ValueError("The start of the strain range must be below its end.")
    x, y = rising_part(strain, stress)
    inside = (x >= start) & (x <= end)
    if inside.sum() < 2:
        raise ValueError("The strain range holds fewer than 2 points.")
    slope, intercept, r2, se = _line(x[inside], y[inside], through_origin)
    return {"modulus": slope, "intercept": intercept, "r2": r2, "se": se, "n": int(inside.sum()),
            "start": float(start), "end": float(end)}


def modulus_chord(strain, stress, start, end):
    """The slope of the line between the stresses at two strains, read off the curve by linear interpolation."""
    if not start < end:
        raise ValueError("The first strain must be below the second.")
    x, y = rising_part(strain, stress)
    if start < x[0] or end > x[-1]:
        raise ValueError("Both strains must lie within the rising part of the curve.")
    s1, s2 = np.interp([start, end], x, y)
    slope = float((s2 - s1) / (end - start))
    return {"modulus": slope, "intercept": float(s1 - slope * start), "r2": float("nan"), "se": float("nan"),
            "n": 2, "start": float(start), "end": float(end)}


def modulus_tangent(strain, stress, at, points=5):
    """The slope at one strain: a least-squares line through the `points` measured points nearest to it."""
    if points < 2:
        raise ValueError("The tangent needs at least 2 points.")
    x, y = rising_part(strain, stress)
    if at < x[0] or at > x[-1]:
        raise ValueError("The strain must lie within the rising part of the curve.")
    if x.size < points:
        raise ValueError(f"The rising part has fewer than {points} points.")
    nearest = np.sort(np.argsort(np.abs(x - at), kind="stable")[:points])
    slope, intercept, r2, se = _line(x[nearest], y[nearest], False)
    return {"modulus": slope, "intercept": intercept, "r2": r2, "se": se, "n": int(points),
            "start": float(x[nearest[0]]), "end": float(x[nearest[-1]])}
