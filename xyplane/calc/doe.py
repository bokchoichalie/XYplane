import itertools
import math
from dataclasses import dataclass, field

import numpy as np
from scipy import optimize
from scipy import stats as sps

_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# Standard fractional designs per factor count, ordered by fraction size
# (p = number of generators). Resolution is computed from the generators.
_FRACTIONS = {
    3: [["C=AB"]],
    4: [["D=ABC"]],
    5: [["E=ABCD"], ["D=AB", "E=AC"]],
    6: [["F=ABCDE"], ["E=ABC", "F=BCD"], ["D=AB", "E=AC", "F=BC"]],
    7: [["G=ABCDEF"], ["F=ABCD", "G=ABCE"], ["E=ABC", "F=BCD", "G=ACD"],
        ["D=AB", "E=AC", "F=BC", "G=ABC"]],
    8: [["H=ABCDEFG"], ["G=ABCD", "H=ABEF"], ["F=ABC", "G=ABD", "H=BCDE"],
        ["E=BCD", "F=ACD", "G=ABC", "H=ABD"]],
}

TAGUCHI_ARRAYS = ("L4", "L8", "L9", "L12", "L16", "L18", "L27")

_L18 = [
    [1, 1, 1, 1, 1, 1, 1, 1], [1, 1, 2, 2, 2, 2, 2, 2], [1, 1, 3, 3, 3, 3, 3, 3],
    [1, 2, 1, 1, 2, 2, 3, 3], [1, 2, 2, 2, 3, 3, 1, 1], [1, 2, 3, 3, 1, 1, 2, 2],
    [1, 3, 1, 2, 1, 3, 2, 3], [1, 3, 2, 3, 2, 1, 3, 1], [1, 3, 3, 1, 3, 2, 1, 2],
    [2, 1, 1, 3, 3, 2, 2, 1], [2, 1, 2, 1, 1, 3, 3, 2], [2, 1, 3, 2, 2, 1, 1, 3],
    [2, 2, 1, 2, 3, 1, 3, 2], [2, 2, 2, 3, 1, 2, 1, 3], [2, 2, 3, 1, 2, 3, 2, 1],
    [2, 3, 1, 3, 2, 3, 1, 2], [2, 3, 2, 1, 3, 1, 2, 3], [2, 3, 3, 2, 1, 2, 3, 1],
]

_PB12 = "++-+++---+-"

# Prefer independent columns for the first factors (for example, L8 column 3 is the interaction of 1 and 2).
_TAGUCHI_ORDER = {
    "L8": (1, 2, 4, 7, 3, 5, 6),
    "L16": (1, 2, 4, 8, 15, 3, 5, 6, 7, 9, 10, 11, 12, 13, 14),
    "L27": (1, 2, 5, 9, 3, 4, 6, 7, 8, 10, 11, 12, 13),
}
# Pick the L16 columns together for 6–8 factors so main effects stay clear of two-factor interactions.
_TAGUCHI_L16_MODERATE_COLUMNS = (1, 2, 4, 7, 8, 11, 13, 14)
TAGUCHI_L16_MODERATE_COUNTS = range(6, 9)


@dataclass(frozen=True)
class Factor:
    name: str
    levels: tuple

    @property
    def low(self):
        return float(min(self.levels))

    @property
    def high(self):
        return float(max(self.levels))

    @property
    def center(self):
        return (self.low + self.high) / 2.0

    @property
    def half(self):
        h = (self.high - self.low) / 2.0
        return h if h > 0 else 1.0

    def to_actual(self, coded):
        return self.center + self.half * np.asarray(coded, float)

    def to_coded(self, actual):
        return (np.asarray(actual, float) - self.center) / self.half

    def level_index(self, actual):
        a = np.atleast_1d(np.asarray(actual, float))
        lv = np.asarray(self.levels, float)
        return np.abs(a[:, None] - lv[None, :]).argmin(axis=1)


@dataclass(eq=False)
class Design:
    factors: list
    coded: np.ndarray
    actual: np.ndarray
    run_order: np.ndarray
    kind: str
    meta: dict = field(default_factory=dict)

    @property
    def n_runs(self):
        return self.coded.shape[0]

    @property
    def k(self):
        return len(self.factors)

    @property
    def names(self):
        return [f.name for f in self.factors]


def _plain(obj):
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return _plain(obj.tolist())
    if isinstance(obj, np.generic):
        return obj.item()
    return obj


def to_meta(design):
    return {
        "version": 1,
        "kind": design.kind,
        "factors": [{"name": f.name, "levels": [float(v) for v in f.levels]}
                    for f in design.factors],
        "coded": design.coded.tolist(),
        "actual": design.actual.tolist(),
        "run_order": [int(v) for v in design.run_order],
        "meta": _plain(design.meta),
    }


def from_meta(d):
    factors = [Factor(f["name"], tuple(float(v) for v in f["levels"])) for f in d["factors"]]
    k = len(factors)
    return Design(
        factors,
        np.asarray(d["coded"], float).reshape(-1, k),
        np.asarray(d["actual"], float).reshape(-1, k),
        np.asarray(d["run_order"], int),
        d["kind"],
        dict(d.get("meta", {})),
    )


def _names(names, k):
    if names is None:
        return [_LETTERS[i] if k <= 26 else f"X{i + 1}" for i in range(k)]
    names = [str(n) for n in names]
    if len(names) != k:
        raise ValueError(f"need {k} factor names, got {len(names)}")
    return names


def _ranges(ranges, k):
    if ranges is None:
        return [(-1.0, 1.0)] * k
    if len(ranges) != k:
        raise ValueError(f"need {k} ranges, got {len(ranges)}")
    out = []
    for lo, hi in ranges:
        if not float(hi) > float(lo):
            raise ValueError("range needs high > low")
        out.append((float(lo), float(hi)))
    return out


def _two_level_factors(names, ranges):
    return [Factor(n, (lo, hi)) for n, (lo, hi) in zip(names, ranges)]


def _from_coded(factors, coded, kind, meta):
    coded = np.asarray(coded, float)
    actual = np.column_stack([f.to_actual(coded[:, j]) for j, f in enumerate(factors)])
    return Design(list(factors), coded, actual, np.arange(1, coded.shape[0] + 1), kind, dict(meta))


def _from_actual(factors, actual, kind, meta):
    actual = np.asarray(actual, float)
    coded = np.column_stack([f.to_coded(actual[:, j]) for j, f in enumerate(factors)])
    return Design(list(factors), coded, actual, np.arange(1, actual.shape[0] + 1), kind, dict(meta))


def _std_two_level(k):
    r = np.arange(2 ** k)
    return np.column_stack([((r >> j) & 1) * 2.0 - 1.0 for j in range(k)])


def full_factorial(levels, names=None, replicates=1):
    """levels: per factor either an int (evenly spaced from -1 to 1) or a sequence of values.
    First factor varies fastest."""
    specs = []
    for L in levels:
        if isinstance(L, (int, np.integer)):
            if L < 2:
                raise ValueError("each factor needs at least 2 levels")
            vals = tuple(float(v) for v in np.linspace(-1.0, 1.0, int(L)))
        else:
            vals = tuple(float(v) for v in L)
            if len(set(vals)) < 2:
                raise ValueError("each factor needs at least 2 distinct levels")
        specs.append(vals)
    k = len(specs)
    names = _names(names, k)
    sizes = [len(v) for v in specs]
    n = int(np.prod(sizes))
    r = np.arange(n)
    cols = []
    stride = 1
    for j in range(k):
        idx = (r // stride) % sizes[j]
        cols.append(np.asarray(specs[j])[idx])
        stride *= sizes[j]
    actual = np.tile(np.column_stack(cols), (int(replicates), 1))
    factors = [Factor(nm, v) for nm, v in zip(names, specs)]
    return _from_actual(factors, actual, "full_factorial",
                        {"replicates": int(replicates), "center_points": 0})


def _defining_group(k, generators):
    p = len(generators)
    nb = k - p
    if nb < 2:
        raise ValueError("a fractional design needs at least 2 base factors")
    base, gen_letters = _LETTERS[:nb], _LETTERS[nb:k]
    parsed = {}
    for i, g in enumerate(generators):
        g = g.replace(" ", "").upper()
        lhs, rhs = g.split("=", 1) if "=" in g else (gen_letters[i], g)
        sign = 1
        if rhs[:1] in "+-" and rhs:
            sign = -1 if rhs[0] == "-" else 1
            rhs = rhs[1:]
        if lhs not in gen_letters or lhs in parsed:
            raise ValueError(f"generator '{g}': left side must be one of {gen_letters}, once each")
        if not rhs or len(set(rhs)) != len(rhs) or any(c not in base for c in rhs):
            raise ValueError(f"generator '{g}': right side must use base factors {base}")
        parsed[lhs] = (sign, sum(1 << _LETTERS.index(c) for c in rhs))
    if len(parsed) != p:
        raise ValueError("duplicate generators")
    group = {0: 1}
    for lhs, (sign, mask) in parsed.items():
        w = mask | (1 << _LETTERS.index(lhs))
        for m, s in list(group.items()):
            group[m ^ w] = s * sign
    return nb, parsed, group


def _resolution(group):
    lens = [bin(m).count("1") for m in group if m]
    return min(lens) if lens else None


def _word(mask, k):
    return "".join(_LETTERS[i] for i in range(k) if mask >> i & 1)


def _alias_strings(k, group):
    seen, out = set(), []
    effects = [sum(1 << i for i in c) for o in (1, 2) for c in itertools.combinations(range(k), o)]
    for e in effects:
        members = {e ^ w: s for w, s in group.items()}
        key = frozenset(members)
        if key in seen:
            continue
        seen.add(key)
        order = sorted(members, key=lambda m: (bin(m).count("1"), _word(m, k)))
        rep = order[0]
        text = _word(rep, k)
        for m in order[1:]:
            s = group[m ^ rep]
            text += (" + " if s > 0 else " - ") + _word(m, k)
        out.append(text)
    return out


def _pick_generators(k, resolution):
    if k not in _FRACTIONS:
        raise ValueError(f"no default fraction for {k} factors; give generators")
    options = _FRACTIONS[k]
    if resolution is None:
        return options[0]
    best = None
    for gens in options:
        _, _, group = _defining_group(k, gens)
        if _resolution(group) >= resolution:
            best = gens
    if best is None:
        raise ValueError(f"resolution {resolution} is not available for {k} factors")
    return best


def fractional_factorial(k, generators=None, resolution=None, names=None, ranges=None):
    """Two-level 2^(k-p) design. generators: e.g. ["D=ABC"]; empty list gives the full design.
    Without generators, resolution picks the smallest standard fraction that reaches it;
    with neither, the half fraction is used."""
    if k < 3 and generators is None:
        raise ValueError("use full_factorial for fewer than 3 factors")
    gens = list(generators) if generators is not None else _pick_generators(k, resolution)
    nb, parsed, group = _defining_group(k, gens) if gens else (k, {}, {0: 1})
    base = _std_two_level(nb)
    cols = [base[:, j] for j in range(nb)]
    for lhs in _LETTERS[nb:k]:
        sign, mask = parsed[lhs]
        c = np.full(base.shape[0], float(sign))
        for j in range(nb):
            if mask >> j & 1:
                c = c * base[:, j]
        cols.append(c)
    coded = np.column_stack(cols)
    names = _names(names, k)
    factors = _two_level_factors(names, _ranges(ranges, k))
    words = []
    for lhs in _LETTERS[nb:k]:
        sign, mask = parsed[lhs]
        words.append(("I = " + ("-" if sign < 0 else "") + _word(mask | (1 << _LETTERS.index(lhs)), k)))
    meta = {
        "generators": [g.replace(" ", "").upper() for g in gens],
        "defining_relation": words,
        "resolution": _resolution(group),
        "aliases": _alias_strings(k, group),
        "letters": names,
        "center_points": 0,
    }
    return _from_coded(factors, coded, "fractional_factorial", meta)


def _parity_cols(nbits):
    n = 1 << nbits
    r = np.arange(n)
    out = np.empty((n, n - 1), int)
    for j in range(1, n):
        rev = int(format(j, f"0{nbits}b")[::-1], 2)
        out[:, j - 1] = np.array([bin(int(x)).count("1") & 1 for x in (r & rev)]) + 1
    return out


def taguchi_array(name):
    """Orthogonal array as an int array of 1-based levels, shape (runs, columns)."""
    name = name.upper()
    if name == "L4":
        return _parity_cols(2)
    if name == "L8":
        return _parity_cols(3)
    if name == "L16":
        return _parity_cols(4)
    if name in ("L9", "L27"):
        nvar = 2 if name == "L9" else 3
        rows = np.array(list(itertools.product(range(3), repeat=nvar)))
        cols = []
        for last in range(nvar):
            for head in itertools.product(range(3), repeat=last):
                coef = np.zeros(nvar, int)
                # The last variable carries coefficient 1 so the L9 columns match the
                # standard table (col 4 = 2A + B).
                coef[:last] = head
                coef[last] = 1
                cols.append(coef)
        data = np.column_stack([(rows @ c) % 3 for c in cols]) + 1
        return data
    if name == "L12":
        gen = np.array([1 if c == "+" else 0 for c in _PB12])
        rows = [np.zeros(11, int)] + [np.roll(gen, s) for s in range(11)]
        return np.array(rows) + 1
    if name == "L18":
        return np.array(_L18, int)
    raise ValueError(f"unknown array {name}; choose from {', '.join(TAGUCHI_ARRAYS)}")


def taguchi(array, names=None, levels=None, n_factors=None, columns=None):
    """Taguchi design, with default columns chosen for the array and the number of factors.
    columns: 1-based array columns, one per factor, to override that order.
    levels: per factor a sequence of actual values, one per array level."""
    oa = taguchi_array(array)
    ncol = oa.shape[1]
    if n_factors is None:
        if names is not None:
            n_factors = len(names)
        elif levels is not None:
            n_factors = len(levels)
        elif columns is not None:
            n_factors = len(columns)
        else:
            n_factors = ncol
    k = int(n_factors)
    if not 1 <= k <= ncol:
        raise ValueError(f"{array.upper()} takes 1 to {ncol} factors")
    if columns is None:
        order = _TAGUCHI_ORDER.get(array.upper(), range(1, ncol + 1))
        if array.upper() == "L16" and k in TAGUCHI_L16_MODERATE_COUNTS:
            order = _TAGUCHI_L16_MODERATE_COLUMNS
        cols = list(order[:k])
    else:
        cols = [int(c) for c in columns]
        if len(cols) != k:
            raise ValueError(f"need {k} columns, got {len(cols)}")
        if len(set(cols)) != k or not all(1 <= c <= ncol for c in cols):
            raise ValueError(f"columns must be distinct numbers from 1 to {ncol}")
    names = _names(names, k)
    factors = []
    for j in range(k):
        nlev = int(oa[:, cols[j] - 1].max())
        if levels is None or levels[j] is None:
            vals = tuple(float(v) for v in range(1, nlev + 1))
        else:
            vals = tuple(float(v) for v in levels[j])
            if len(vals) != nlev:
                raise ValueError(f"factor {names[j]} needs {nlev} levels")
        factors.append(Factor(names[j], vals))
    actual = np.column_stack([np.asarray(f.levels)[oa[:, c - 1] - 1] for c, f in zip(cols, factors)])
    return _from_actual(factors, actual, "taguchi",
                        {"array": array.upper(), "columns": cols, "center_points": 0})


def ccd_alpha(k, kind="rotatable", n_factorial=None):
    """Star distance in coded units. rotatable and inscribed use n_factorial**0.25;
    face uses 1. For inscribed, the factorial block shrinks by 1/alpha instead."""
    nf = 2 ** int(k) if n_factorial is None else int(n_factorial)
    kind = kind.lower()
    if kind in ("rotatable", "inscribed"):
        return float(nf ** 0.25)
    if kind in ("face", "faced", "face-centered", "face_centered"):
        return 1.0
    raise ValueError("kind must be rotatable, face, or inscribed")


def central_composite(k, kind="rotatable", center_points=3, names=None, ranges=None,
                      factorial_generators=None):
    """Central composite design. ranges give the actual values at coded -1 and +1:
    factorial points for rotatable and face, star points for inscribed."""
    if k < 2:
        raise ValueError("need at least 2 factors")
    if factorial_generators is None:
        fact = _std_two_level(k)
    else:
        fact = fractional_factorial(k, generators=factorial_generators).coded
    nf = fact.shape[0]
    alpha = ccd_alpha(k, kind, nf)
    inscribed = kind.lower() == "inscribed"
    star_d = 1.0 if inscribed else alpha
    if inscribed:
        fact = fact / alpha
    star = np.zeros((2 * k, k))
    for i in range(k):
        star[2 * i, i] = -star_d
        star[2 * i + 1, i] = star_d
    center = np.zeros((int(center_points), k))
    coded = np.vstack([fact, star, center])
    names = _names(names, k)
    factors = _two_level_factors(names, _ranges(ranges, k))
    meta = {"ccd_kind": kind.lower(), "alpha": alpha, "n_factorial": nf,
            "n_star": 2 * k, "center_points": int(center_points)}
    return _from_coded(factors, coded, "central_composite", meta)


def box_behnken(k, center_points=3, names=None, ranges=None):
    if not 3 <= k <= 5:
        raise ValueError("Box-Behnken is supported for 3 to 5 factors")
    rows = []
    for i, j in itertools.combinations(range(k), 2):
        for a, b in itertools.product((-1.0, 1.0), repeat=2):
            r = np.zeros(k)
            r[i], r[j] = a, b
            rows.append(r)
    coded = np.vstack(rows + [np.zeros(k)] * int(center_points))
    names = _names(names, k)
    factors = _two_level_factors(names, _ranges(ranges, k))
    return _from_coded(factors, coded, "box_behnken", {"center_points": int(center_points)})


def add_center_points(design, n=1):
    n = int(n)
    if n < 1:
        raise ValueError("n must be at least 1")
    k = design.k
    coded = np.vstack([design.coded, np.zeros((n, k))])
    actual = np.vstack([design.actual, np.array([[f.center for f in design.factors]] * n)])
    start = int(design.run_order.max()) if design.run_order.size else 0
    run_order = np.concatenate([design.run_order, np.arange(start + 1, start + n + 1)])
    meta = dict(design.meta)
    meta["center_points"] = int(meta.get("center_points", 0)) + n
    return Design(list(design.factors), coded, actual, run_order, design.kind, meta)


def randomize_run_order(design, seed=None):
    """Rows keep their place; run_order gets a random permutation of 1..n."""
    rng = np.random.default_rng(seed)
    meta = dict(design.meta)
    meta["randomized"] = True
    meta["seed"] = seed
    return Design(list(design.factors), design.coded.copy(), design.actual.copy(),
                  rng.permutation(design.n_runs) + 1, design.kind, meta)


def _row(source, ss, df, ms_err=None, df_err=None):
    ms = ss / df if df > 0 else float("nan")
    f = p = float("nan")
    if ms_err is not None and df_err and df > 0:
        if ms_err > 0:
            f = ms / ms_err
            p = float(sps.f.sf(f, df, df_err))
        elif ms > 0:
            f, p = float("inf"), 0.0
    return {"source": source, "ss": float(ss), "df": int(df), "ms": float(ms),
            "f": float(f), "p": float(p)}


def _rss(M, y):
    beta = np.linalg.lstsq(M, y, rcond=None)[0]
    r = y - M @ beta
    return float(r @ r), beta


def _pure_error(X, y):
    groups = {}
    for i, row in enumerate(np.round(X, 9)):
        groups.setdefault(tuple(row), []).append(i)
    ss = sum(float(np.sum((y[g] - y[g].mean()) ** 2)) for g in groups.values())
    return ss, len(y) - len(groups)


def factorial_analysis(design, y, max_order=None):
    """Effects, coefficients and ANOVA for a design with coded levels in {-1, 0, 1}.
    Terms collinear with earlier ones (aliased) are skipped and listed in 'dropped'.
    A curvature term is added when a two-level design has center points.
    Effect = 2 * coefficient. With replicates, the error term is pure error."""
    X = np.asarray(design.coded, float)
    y = np.asarray(y, float).ravel()
    n, k = X.shape
    if y.size != n:
        raise ValueError("y length must equal the number of runs")
    if not np.all(np.isfinite(y)):
        raise ValueError("y must be finite")
    if not np.allclose(np.abs(X) * (np.abs(X) - 1.0), 0.0, atol=1e-9):
        raise ValueError("factorial analysis needs coded levels -1, 0, +1")
    names = design.names
    max_order = k if max_order is None else min(int(max_order), k)
    cols, labels, idx, dropped = [np.ones(n)], ["Intercept"], [()], []
    for o in range(1, max_order + 1):
        for t in itertools.combinations(range(k), o):
            label = "*".join(names[i] for i in t)
            c = np.prod(X[:, t], axis=1)
            if np.linalg.matrix_rank(np.column_stack(cols + [c])) > len(cols):
                cols.append(c)
                labels.append(label)
                idx.append(t)
            else:
                dropped.append(label)
    is_center = np.all(np.abs(X) < 1e-12, axis=1)
    # In a 3-level design a zero is an ordinary level, so only a two-level design
    # with added center points has a separate curvature contrast.
    two_level = np.allclose(np.abs(X[~is_center]), 1.0)
    curvature = False
    if two_level and is_center.any() and not is_center.all():
        c = is_center.astype(float)
        if np.linalg.matrix_rank(np.column_stack(cols + [c])) > len(cols):
            cols.append(c)
            labels.append("Curvature")
            curvature = True
    M = np.column_stack(cols)
    p = M.shape[1]
    rss, beta = _rss(M, y)
    sst = float(np.sum((y - y.mean()) ** 2))
    ss = [_rss(np.delete(M, j, axis=1), y)[0] - rss for j in range(1, p)]
    pe_ss, pe_df = _pure_error(X, y)
    res_df = n - p
    if pe_df > 0:
        ms_err, df_err, source = pe_ss / pe_df, pe_df, "pure"
    elif res_df > 0:
        ms_err, df_err, source = rss / res_df, res_df, "residual"
    else:
        ms_err, df_err, source = None, 0, "none"
    rows = [_row("Model", sst - rss, p - 1, ms_err, df_err)]
    rows += [_row(labels[j + 1], ss[j], 1, ms_err, df_err) for j in range(p - 1)]
    if res_df > 0:
        rows.append(_row("Residual", rss, res_df))
    if pe_df > 0 and res_df - pe_df > 0:
        lof = max(rss - pe_ss, 0.0)
        rows.append(_row("Lack of fit", lof, res_df - pe_df, pe_ss / pe_df, pe_df))
    if pe_df > 0:
        rows.append(_row("Pure error", pe_ss, pe_df))
    rows.append(_row("Total", sst, n - 1))
    nt = len(idx) - 1
    coef = beta[1:1 + nt]
    return {
        "terms": labels[1:1 + nt],
        "term_index": idx[1:],
        "intercept": float(beta[0]),
        "coef": coef,
        "effects": 2.0 * coef,
        "curvature": float(beta[-1]) if curvature else None,
        "ss": np.asarray(ss),
        "anova": rows,
        "error_source": source,
        "pure_error": {"ss": float(pe_ss), "df": int(pe_df)},
        "residual": {"ss": float(rss), "df": int(res_df)},
        "r2": float(1.0 - rss / sst) if sst > 0 else float("nan"),
        "dropped": dropped,
        "fitted": M @ beta,
        "residuals": y - M @ beta,
    }


def sn_ratio(y, kind):
    """Signal-to-noise ratio in dB per run. y is (runs,) or (runs, repeats).
    kind: 'larger', 'smaller' or 'nominal' (mean^2 / sample variance; needs 2+ repeats)."""
    a = np.asarray(y, float)
    if a.ndim == 1:
        a = a[:, None]
    kind = kind.lower()
    if kind in ("larger", "max"):
        return -10.0 * np.log10(np.mean(1.0 / a ** 2, axis=1))
    if kind in ("smaller", "min"):
        return -10.0 * np.log10(np.mean(a ** 2, axis=1))
    if kind in ("nominal", "target"):
        if a.shape[1] < 2:
            return np.full(a.shape[0], np.nan)
        return 10.0 * np.log10(a.mean(axis=1) ** 2 / a.var(axis=1, ddof=1))
    raise ValueError("kind must be larger, smaller or nominal")


def taguchi_analysis(design, y, kind):
    """S/N per run and mean S/N and mean response per factor level.
    A higher S/N is always better, so best_levels picks the maximum."""
    y = np.asarray(y, float)
    if kind.lower() in ("nominal", "target") and (y.ndim < 2 or y.shape[1] < 2):
        raise ValueError("nominal S/N needs 2 or more repeats")
    sn = sn_ratio(y, kind)
    mean = y.mean(axis=1) if y.ndim == 2 else y
    level_sn, level_mean, levels, best = [], [], [], []
    for j, f in enumerate(design.factors):
        li = f.level_index(design.actual[:, j])
        m_sn = np.array([sn[li == i].mean() if np.any(li == i) else np.nan
                         for i in range(len(f.levels))])
        m_y = np.array([mean[li == i].mean() if np.any(li == i) else np.nan
                        for i in range(len(f.levels))])
        level_sn.append(m_sn)
        level_mean.append(m_y)
        levels.append(np.asarray(f.levels, float))
        best.append(float(f.levels[int(np.nanargmax(m_sn))]))
    delta = np.array([np.nanmax(s) - np.nanmin(s) for s in level_sn])
    rank = np.empty(len(delta), int)
    rank[np.argsort(-delta, kind="stable")] = np.arange(1, len(delta) + 1)
    return {"sn": sn, "mean": mean, "factors": design.names, "levels": levels,
            "level_sn": level_sn, "level_mean": level_mean, "delta": delta,
            "rank": rank, "best_levels": best}


def _quad_terms(k, names):
    labels = ["Intercept"] + list(names)
    labels += [f"{names[i]}*{names[j]}" for i, j in itertools.combinations(range(k), 2)]
    labels += [f"{names[i]}^2" for i in range(k)]
    return labels


def _quad_matrix(X):
    n, k = X.shape
    cols = [np.ones(n)] + [X[:, i] for i in range(k)]
    cols += [X[:, i] * X[:, j] for i, j in itertools.combinations(range(k), 2)]
    cols += [X[:, i] ** 2 for i in range(k)]
    return np.column_stack(cols)


def rsm_fit(design, y):
    """Full second-order model in coded units. Coefficients, R^2, ANOVA, stationary point.
    The returned dict also feeds rsm_predict, response_surface_grid and the optimizers."""
    X = np.asarray(design.coded, float)
    y = np.asarray(y, float).ravel()
    n, k = X.shape
    if y.size != n:
        raise ValueError("y length must equal the number of runs")
    if not np.all(np.isfinite(y)):
        raise ValueError("y must be finite")
    M = _quad_matrix(X)
    p = M.shape[1]
    if np.linalg.matrix_rank(M) < p:
        raise ValueError("design cannot support a full quadratic model")
    rss, beta = _rss(M, y)
    sst = float(np.sum((y - y.mean()) ** 2))
    res_df = n - p
    r2 = 1.0 - rss / sst if sst > 0 else float("nan")
    adj = 1.0 - (rss / res_df) / (sst / (n - 1)) if res_df > 0 and sst > 0 else float("nan")
    pe_ss, pe_df = _pure_error(X, y)
    ms_res = rss / res_df if res_df > 0 else None
    rows = [_row("Model", sst - rss, p - 1, ms_res, res_df)]
    if res_df > 0:
        rows.append(_row("Residual", rss, res_df))
    if pe_df > 0 and res_df - pe_df > 0:
        rows.append(_row("Lack of fit", max(rss - pe_ss, 0.0), res_df - pe_df, pe_ss / pe_df, pe_df))
    if pe_df > 0:
        rows.append(_row("Pure error", pe_ss, pe_df))
    rows.append(_row("Total", sst, n - 1))
    b = beta[1:k + 1]
    B = np.zeros((k, k))
    pos = k + 1
    for i, j in itertools.combinations(range(k), 2):
        B[i, j] = B[j, i] = beta[pos] / 2.0
        pos += 1
    for i in range(k):
        B[i, i] = beta[pos]
        pos += 1
    center = np.array([f.center for f in design.factors])
    half = np.array([f.half for f in design.factors])
    eig = np.linalg.eigvalsh(B)
    xs = xs_actual = ys = None
    if np.min(np.abs(eig)) > 1e-9 * max(np.max(np.abs(eig)), 1e-300):
        xs = -0.5 * np.linalg.solve(B, b)
        xs_actual = center + half * xs
        ys = float(beta[0] + 0.5 * b @ xs)
        kind = "maximum" if np.all(eig < 0) else "minimum" if np.all(eig > 0) else "saddle"
    else:
        kind = "ridge"
    return {
        "k": k, "names": design.names, "center": center, "half": half,
        "terms": _quad_terms(k, design.names), "coef": beta,
        "beta0": float(beta[0]), "b": b, "B": B,
        "r2": float(r2), "adj_r2": float(adj),
        "rmse": float(math.sqrt(ms_res)) if ms_res is not None else float("nan"),
        "anova": rows, "fitted": M @ beta, "residuals": y - M @ beta,
        "eigenvalues": eig, "stationary_type": kind,
        "stationary_coded": xs, "stationary_actual": xs_actual, "stationary_value": ys,
    }


def rsm_predict(model, coded):
    """Predicted response at coded points; coded is (k,) or (m, k)."""
    X = np.atleast_2d(np.asarray(coded, float))
    out = model["beta0"] + X @ model["b"] + np.einsum("mi,ij,mj->m", X, model["B"], X)
    return out if np.ndim(coded) > 1 else float(out[0])


def _levels_of(design, j):
    return np.unique(np.round(design.actual[:, j], 12))


def main_effects_data(design, y):
    """Mean response per factor level (actual values ascending)."""
    y = np.asarray(y, float).ravel()
    out = {}
    for j, f in enumerate(design.factors):
        lv = _levels_of(design, j)
        means = np.array([y[np.isclose(design.actual[:, j], v, rtol=0, atol=1e-9)].mean() for v in lv])
        out[f.name] = {"levels": lv, "coded": f.to_coded(lv), "means": means}
    out["grand_mean"] = float(y.mean())
    return out


def interaction_data(design, y, pairs=None):
    """For each factor pair, mean response for every (line level, x level) combination.
    means[a, b] belongs to line_levels[a] and x_levels[b]; NaN where no run exists."""
    y = np.asarray(y, float).ravel()
    if pairs is None:
        pairs = list(itertools.combinations(range(design.k), 2))
    out = []
    for i, j in pairs:
        xl, ll = _levels_of(design, i), _levels_of(design, j)
        means = np.full((len(ll), len(xl)), np.nan)
        for a, lv in enumerate(ll):
            for b, xv in enumerate(xl):
                m = (np.isclose(design.actual[:, j], lv, rtol=0, atol=1e-9)
                     & np.isclose(design.actual[:, i], xv, rtol=0, atol=1e-9))
                if m.any():
                    means[a, b] = y[m].mean()
        out.append({"factors": (design.factors[i].name, design.factors[j].name),
                    "x_levels": xl, "line_levels": ll, "means": means})
    return out


def lenth_pse(effects):
    """Lenth's pseudo standard error."""
    c = np.abs(np.asarray(effects, float))
    s0 = 1.5 * np.median(c)
    trimmed = c[c < 2.5 * s0]
    return float(1.5 * np.median(trimmed)) if trimmed.size else float(s0)


def pareto_data(effects, labels, alpha=0.05):
    """Absolute effects sorted descending with Lenth reference lines.
    me: individual margin of error; sme: simultaneous margin of error."""
    e = np.asarray(effects, float)
    m = e.size
    pse = lenth_pse(e)
    d = m / 3.0
    me = float(sps.t.ppf(1.0 - alpha / 2.0, d) * pse)
    gamma = (1.0 + (1.0 - alpha) ** (1.0 / m)) / 2.0
    sme = float(sps.t.ppf(gamma, d) * pse)
    order = np.argsort(-np.abs(e), kind="stable")
    return {"labels": [labels[i] for i in order], "abs_effects": np.abs(e)[order],
            "effects": e[order], "pse": pse, "me": me, "sme": sme, "df": d}


def _model_bounds(model, bounds, actual_bounds):
    k = model["k"]
    if actual_bounds is not None:
        out = []
        for j, (a, b) in enumerate(actual_bounds):
            lo, hi = sorted(((a - model["center"][j]) / model["half"][j],
                             (b - model["center"][j]) / model["half"][j]))
            out.append((float(lo), float(hi)))
        return out
    if bounds is None:
        return [(-1.0, 1.0)] * k
    return [(float(a), float(b)) for a, b in bounds]


def response_surface_grid(model, i=0, j=1, n=41, bounds=None, fixed=None):
    """Predicted surface over factors i and j on an n x n grid, other factors held at
    coded 0 or at fixed ({index: coded value}). Z[row, col] pairs with y[row], x[col]."""
    k = model["k"]
    bi, bj = bounds if bounds is not None else ((-1.0, 1.0), (-1.0, 1.0))
    xc = np.linspace(bi[0], bi[1], n)
    yc = np.linspace(bj[0], bj[1], n)
    XC, YC = np.meshgrid(xc, yc)
    pts = np.zeros((XC.size, k))
    for idx, v in (fixed or {}).items():
        pts[:, idx] = v
    pts[:, i] = XC.ravel()
    pts[:, j] = YC.ravel()
    Z = rsm_predict(model, pts).reshape(XC.shape)
    c, h = model["center"], model["half"]
    x = c[i] + h[i] * xc
    y = c[j] + h[j] * yc
    return {"names": (model["names"][i], model["names"][j]), "x": x, "y": y,
            "X": c[i] + h[i] * XC, "Y": c[j] + h[j] * YC, "x_coded": xc, "y_coded": yc,
            "Z": Z}


def rsm_optimize(model, goal="max", bounds=None, actual_bounds=None):
    """Best point of the fitted surface inside a box. bounds are coded (default -1..+1);
    actual_bounds are in actual units and take precedence."""
    if goal not in ("max", "min"):
        raise ValueError("goal must be max or min")
    k = model["k"]
    bnds = _model_bounds(model, bounds, actual_bounds)
    lo = np.array([b[0] for b in bnds])
    hi = np.array([b[1] for b in bnds])
    sign = -1.0 if goal == "max" else 1.0
    b0, b, B = model["beta0"], model["b"], model["B"]

    def f(x):
        return sign * (b0 + b @ x + x @ B @ x)

    def g(x):
        return sign * (b + 2.0 * B @ x)

    starts = [(lo + hi) / 2.0]
    if k <= 6:
        starts += [np.array(c) for c in itertools.product(*zip(lo, hi))]
    if model["stationary_coded"] is not None:
        starts.append(np.clip(model["stationary_coded"], lo, hi))
    best = None
    for s in starts:
        r = optimize.minimize(f, s, jac=g, bounds=bnds, method="L-BFGS-B")
        if best is None or r.fun < best.fun - 1e-12:
            best = r
    x = np.clip(best.x, lo, hi)
    return {"goal": goal, "coded": x, "actual": model["center"] + model["half"] * x,
            "value": float(b0 + b @ x + x @ B @ x), "names": model["names"]}


def desirability(y, goal, low, high, target=None, weight=1.0):
    """Derringer-Suich individual desirability in [0, 1].
    max: 0 at or below low, 1 at or above target (default high).
    min: 1 at or below target (default low), 0 at or above high.
    target: 1 at target, 0 outside [low, high]; weight may be (below, above)."""
    a = np.asarray(y, float)
    goal = goal.lower()
    if goal == "max":
        t = high if target is None else target
        if not t > low:
            raise ValueError("max needs target > low")
        d = np.clip((a - low) / (t - low), 0.0, 1.0) ** weight
    elif goal == "min":
        t = low if target is None else target
        if not high > t:
            raise ValueError("min needs high > target")
        d = np.clip((high - a) / (high - t), 0.0, 1.0) ** weight
    elif goal == "target":
        if target is None or not low < target < high:
            raise ValueError("target needs low < target < high")
        s, t2 = weight if isinstance(weight, (tuple, list)) else (weight, weight)
        left = np.clip((a - low) / (target - low), 0.0, 1.0) ** s
        right = np.clip((high - a) / (high - target), 0.0, 1.0) ** t2
        d = np.where(a <= target, left, right)
    else:
        raise ValueError("goal must be max, min or target")
    return float(d) if d.ndim == 0 else d


def overall_desirability(ds, importance=None):
    """Weighted geometric mean of individual desirabilities (list of equal-shape arrays)."""
    arr = np.asarray([np.asarray(d, float) for d in ds])
    w = np.ones(arr.shape[0]) if importance is None else np.asarray(importance, float)
    w = w / w.sum()
    out = np.prod(arr ** w.reshape((-1,) + (1,) * (arr.ndim - 1)), axis=0)
    return float(out) if np.ndim(out) == 0 else out


def _spec_d(pred, spec):
    return desirability(pred, spec["goal"], spec["low"], spec["high"],
                        spec.get("target"), spec.get("weight", 1.0))


def optimize_desirability(models, specs, bounds=None, actual_bounds=None):
    """Maximize the overall desirability of several fitted surfaces over one box.
    specs: one dict per model with goal, low, high and optional target, weight, importance."""
    if len(models) != len(specs):
        raise ValueError("need one spec per model")
    k = models[0]["k"]
    bnds = _model_bounds(models[0], bounds, actual_bounds)
    lo = np.array([b[0] for b in bnds])
    hi = np.array([b[1] for b in bnds])
    imp = [s.get("importance", 1.0) for s in specs]

    def total(X):
        ds = [_spec_d(rsm_predict(m, X), s) for m, s in zip(models, specs)]
        return overall_desirability(ds, imp), ds

    per_axis = int(max(3, min(21, round(4000 ** (1.0 / k)))))
    axes = [np.linspace(lo[j], hi[j], per_axis) for j in range(k)]
    grid = np.array(np.meshgrid(*axes, indexing="ij")).reshape(k, -1).T
    D, _ = total(grid)
    top = np.argsort(-D, kind="stable")[:5]
    best_x, best_D = grid[top[0]], float(D[top[0]])
    for t in top:
        r = optimize.minimize(lambda x: -float(total(x[None, :])[0][0]), grid[t],
                              bounds=bnds, method="L-BFGS-B")
        x = np.clip(r.x, lo, hi)
        v = float(total(x[None, :])[0][0])
        if v > best_D:
            best_x, best_D = x, v
    _, ds = total(best_x[None, :])
    m0 = models[0]
    return {"coded": best_x, "actual": m0["center"] + m0["half"] * best_x,
            "D": best_D, "d": [float(d[0]) for d in ds],
            "y": [float(rsm_predict(m, best_x)) for m in models], "names": m0["names"]}
