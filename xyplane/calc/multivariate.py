"""Multivariate calculations: PCA, hierarchical clustering, K-means, LDA, PLS regression and correlation matrices.

Every function takes plain arrays and returns a dict of arrays. The data matrix has one row per observation and one
column per variable. Rows with missing values are removed by the caller, except in correlation_matrix and
scatter_pairs, which use the pairs of values that exist."""

import numpy as np
from scipy import stats as sps
from scipy.cluster import hierarchy
from scipy.spatial.distance import pdist

LINKAGES = ("single", "complete", "average", "ward")
METRICS = ("euclidean", "sqeuclidean", "cityblock", "chebyshev", "correlation", "cosine")


def _matrix(x, min_rows, min_cols=1):
    a = np.asarray(x, dtype=float)
    if a.ndim != 2:
        raise ValueError("The data must be a table of rows and columns.")
    if a.shape[0] < min_rows:
        raise ValueError(f"At least {min_rows} complete rows are required.")
    if a.shape[1] < min_cols:
        raise ValueError(f"At least {min_cols} columns are required.")
    if not np.all(np.isfinite(a)):
        raise ValueError("The data contain missing values.")
    return a


def _standardize(a):
    sd = a.std(axis=0, ddof=1)
    if np.any(sd == 0):
        raise ValueError("A column has no variation, so it cannot be standardized.")
    return (a - a.mean(axis=0)) / sd


def pca(x, standardize=True, n_components=None):
    """Principal components from the SVD of the centered (and optionally scaled) data.

    Returns scores (n x k), loadings (p x k, unit-length eigenvectors), eigenvalues and explained and cumulative
    variance of all components, and the biplot coordinates: scores scaled to unit variance and loadings scaled by
    the square root of the eigenvalue. The sign of each component makes its largest loading positive, because
    the SVD leaves the sign free."""
    a = _matrix(x, 3, 2)
    n, p = a.shape
    z = _standardize(a) if standardize else a - a.mean(axis=0)
    u, s, vt = np.linalg.svd(z, full_matrices=False)
    m = min(n - 1, p)
    u, s, vt = u[:, :m].copy(), s[:m], vt[:m].copy()
    for j in range(m):
        if vt[j, np.argmax(np.abs(vt[j]))] < 0:
            vt[j] *= -1
            u[:, j] *= -1
    eig = s ** 2 / (n - 1)
    total = eig.sum()
    ratio = eig / total if total > 0 else np.zeros(m)
    k = m if not n_components else int(n_components)
    if not 1 <= k <= m:
        raise ValueError(f"The number of components must be between 1 and {m}.")
    loadings = vt.T[:, :k]
    return {"scores": (u * s)[:, :k], "loadings": loadings, "eigenvalues": eig, "explained": ratio,
            "cumulative": np.cumsum(ratio), "biplot_scores": u[:, :k] * np.sqrt(n - 1),
            "biplot_loadings": loadings * np.sqrt(eig[:k])}


def hcluster(x, method="average", metric="euclidean", n_clusters=3, standardize=False):
    """Agglomerative clustering with scipy.cluster.hierarchy.

    Returns the linkage matrix, the cluster number of each row (1 to n_clusters), the leaf order and the dendrogram
    as one polyline: every link is a U shape of four points, and a NaN row separates the links so that a single
    line series draws all of them."""
    a = _matrix(x, 2, 1)
    if method not in LINKAGES:
        raise ValueError(f"Unknown linkage method: {method}")
    if metric not in METRICS:
        raise ValueError(f"Unknown distance: {metric}")
    if method == "ward" and metric != "euclidean":
        raise ValueError("Ward linkage needs the Euclidean distance.")
    n = a.shape[0]
    if not 1 <= n_clusters <= n:
        raise ValueError(f"The number of clusters must be between 1 and {n}.")
    if standardize:
        a = _standardize(a)
    d = pdist(a, metric)
    if not np.all(np.isfinite(d)):
        raise ValueError("The distance is undefined for some rows. Try another distance.")
    z = hierarchy.linkage(d, method)
    labels = hierarchy.fcluster(z, n_clusters, "maxclust")
    tree = hierarchy.dendrogram(z, no_plot=True)
    px, py = [], []
    for ic, dc in zip(tree["icoord"], tree["dcoord"]):
        px += list(ic) + [np.nan]
        py += list(dc) + [np.nan]
    coph, _ = hierarchy.cophenet(z, d)
    return {"linkage": z, "labels": labels, "leaves": np.asarray(tree["leaves"]), "dendrogram_x": np.array(px),
            "dendrogram_y": np.array(py), "cophenetic": float(coph)}


def _seed_centers(a, k, rng):
    """k-means++ seeding: each new center is drawn with probability proportional to its squared distance."""
    n = a.shape[0]
    centers = [a[rng.integers(n)]]
    d2 = ((a - centers[0]) ** 2).sum(axis=1)
    for _ in range(1, k):
        total = d2.sum()
        idx = rng.choice(n, p=d2 / total) if total > 0 else rng.integers(n)
        centers.append(a[idx])
        d2 = np.minimum(d2, ((a - a[idx]) ** 2).sum(axis=1))
    return np.array(centers)


def _distances(a, centers):
    return ((a[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)


def _lloyd(a, centers, max_iter):
    k = centers.shape[0]
    labels = None
    for it in range(1, max_iter + 1):
        d = _distances(a, centers)
        new = d.argmin(axis=1)
        nearest = d[np.arange(len(a)), new]
        for j in range(k):
            members = a[new == j]
            if len(members):
                centers[j] = members.mean(axis=0)
            else:
                # An empty cluster takes the point that is farthest from its center.
                far = int(np.argmax(nearest))
                centers[j] = a[far]
                nearest[far] = -1.0
        if labels is not None and np.array_equal(new, labels):
            break
        labels = new
    d = _distances(a, centers)
    labels = d.argmin(axis=1)
    return centers, labels, float(d[np.arange(len(a)), labels].sum()), it


def kmeans(x, k, seed=1, max_iter=100, n_init=10):
    """K-means with k-means++ seeding. The best of n_init runs (lowest inertia) is kept.

    Returns labels (0 to k-1, numbered by first appearance), centers, inertia (the sum of squared distances to the
    center), the cluster sizes and the iteration count of the best run."""
    a = _matrix(x, 1, 1)
    n = a.shape[0]
    if not 1 <= k <= n:
        raise ValueError(f"The number of clusters must be between 1 and {n}.")
    if max_iter < 1:
        raise ValueError("The iteration limit must be at least 1.")
    rng = np.random.default_rng(seed)
    best = None
    for _ in range(n_init):
        run = _lloyd(a, _seed_centers(a, k, rng), max_iter)
        if best is None or run[2] < best[2] - 1e-12:
            best = run
    centers, labels, inertia, iters = best
    order = {old: new for new, old in enumerate(dict.fromkeys(labels.tolist()))}
    # A cluster that ended empty keeps its center and comes last.
    order.update({j: len(order) + i for i, j in enumerate(j for j in range(k) if j not in order)})
    labels = np.array([order[v] for v in labels])
    inv = np.argsort([order[j] for j in range(k)])
    return {"labels": labels, "centers": centers[inv], "inertia": inertia,
            "sizes": np.bincount(labels, minlength=k), "iterations": iters}


def lda(x, groups, priors="proportional"):
    """Linear discriminant analysis with a pooled within-group covariance matrix.

    The classification functions give one score per class (constant + coefficients . x); a row goes to the class
    with the highest score. The canonical axes are the Fisher directions that separate the class means best."""
    a = _matrix(x, 3, 1)
    g = np.asarray(groups).astype(str)
    if len(g) != len(a):
        raise ValueError("The group column and the data have different lengths.")
    classes = sorted(set(g.tolist()))
    kc = len(classes)
    n, p = a.shape
    if kc < 2:
        raise ValueError("At least 2 groups are required.")
    if n - kc < 1:
        raise ValueError("There are too few rows for the number of groups.")
    idx = np.array([classes.index(v) for v in g])
    counts = np.bincount(idx, minlength=kc)
    means = np.array([a[idx == j].mean(axis=0) for j in range(kc)])
    sw = sum((a[idx == j] - means[j]).T @ (a[idx == j] - means[j]) for j in range(kc)) / (n - kc)
    evals, evecs = np.linalg.eigh(sw)
    if evals.min() <= 1e-12 * max(evals.max(), 1e-300):
        raise ValueError("The within-group covariance matrix is singular. Remove a column that is constant "
                         "within the groups or repeats another column.")
    prior = counts / n if priors == "proportional" else np.full(kc, 1.0 / kc)
    coef = means @ np.linalg.inv(sw)
    const = -0.5 * (coef * means).sum(axis=1) + np.log(prior)
    pred = (a @ coef.T + const).argmax(axis=1)
    confusion = np.zeros((kc, kc), dtype=int)
    np.add.at(confusion, (idx, pred), 1)
    grand = a.mean(axis=0)
    white = evecs / np.sqrt(evals)
    mw = (means - grand) @ white
    sb = (mw * counts[:, None]).T @ mw / (n - kc)
    bvals, bvecs = np.linalg.eigh(sb)
    m = min(kc - 1, p)
    top = np.argsort(bvals)[::-1][:m]
    axes = white @ bvecs[:, top]
    for j in range(m):
        if axes[np.argmax(np.abs(axes[:, j])), j] < 0:
            axes[:, j] *= -1
    values = np.clip(bvals[top], 0, None)
    return {"classes": classes, "coefficients": coef, "constants": const, "predicted": [classes[i] for i in pred],
            "confusion": confusion, "accuracy": float(np.trace(confusion) / n), "axes": axes,
            "scores": (a - grand) @ axes, "eigenvalues": values,
            "proportion": values / values.sum() if values.sum() > 0 else np.zeros(m)}


def pls(x, y, n_components=2, standardize=True, max_iter=500, tol=1e-12):
    """PLS regression by NIPALS. Y may have several columns.

    The coefficients and the intercept are in the units of the input data, so predicted = x @ coefficients +
    intercept. With as many components as variables (and more rows than variables) the fit equals least squares."""
    a = _matrix(x, 3, 1)
    b = np.asarray(y, dtype=float)
    b = b.reshape(-1, 1) if b.ndim == 1 else b
    if b.shape[0] != a.shape[0]:
        raise ValueError("X and Y have different numbers of rows.")
    if not np.all(np.isfinite(b)):
        raise ValueError("The data contain missing values.")
    n, p = a.shape
    q = b.shape[1]
    k = int(n_components)
    if not 1 <= k <= min(n - 1, p):
        raise ValueError(f"The number of components must be between 1 and {min(n - 1, p)}.")
    xm, ym = a.mean(axis=0), b.mean(axis=0)
    xs = a.std(axis=0, ddof=1) if standardize else np.ones(p)
    ys = b.std(axis=0, ddof=1) if standardize else np.ones(q)
    if np.any(xs == 0) or np.any(ys == 0):
        raise ValueError("A column has no variation, so it cannot be standardized." if standardize
                         else "A Y column has no variation.")
    e, f = (a - xm) / xs, (b - ym) / ys
    sst_x, sst_y = float((e ** 2).sum()), float((f ** 2).sum())
    w_all, p_all, q_all, t_all, r2x, r2y = [], [], [], [], [], []
    for _ in range(k):
        u = f[:, np.argmax(f.var(axis=0))].copy()
        t_old = np.zeros(n)
        for _ in range(max_iter):
            w = e.T @ u / (u @ u)
            w /= np.linalg.norm(w)
            t = e @ w
            qv = f.T @ t / (t @ t)
            u = f @ qv / (qv @ qv)
            if np.linalg.norm(t - t_old) <= tol * np.linalg.norm(t):
                break
            t_old = t
        tt = float(t @ t)
        if tt <= 1e-12 * max(sst_x, 1e-300):
            raise ValueError("The data have no more variation to extract. Use fewer components.")
        pv = e.T @ t / tt
        qv = f.T @ t / tt
        e = e - np.outer(t, pv)
        f = f - np.outer(t, qv)
        w_all.append(w), p_all.append(pv), q_all.append(qv), t_all.append(t)
        r2x.append(tt * float(pv @ pv) / sst_x)
        r2y.append(tt * float(qv @ qv) / sst_y)
    w_m, p_m, q_m, t_m = (np.array(v).T for v in (w_all, p_all, q_all, t_all))
    scaled = w_m @ np.linalg.inv(p_m.T @ w_m) @ q_m.T
    coef = scaled / xs[:, None] * ys[None, :]
    intercept = ym - xm @ coef
    fitted = a @ coef + intercept
    sse = ((b - fitted) ** 2).sum(axis=0)
    sst = ((b - ym) ** 2).sum(axis=0)
    return {"coefficients": coef, "intercept": intercept, "predicted": fitted, "scores": t_m, "weights": w_m,
            "loadings": p_m, "y_loadings": q_m, "r2": 1.0 - sse / sst, "r2x": np.array(r2x), "r2y": np.array(r2y),
            "cumulative_r2x": np.cumsum(r2x), "cumulative_r2y": np.cumsum(r2y)}


def _pair(u, v, method):
    ok = np.isfinite(u) & np.isfinite(v)
    u, v = u[ok], v[ok]
    if u.size < 3 or np.ptp(u) == 0 or np.ptp(v) == 0:
        return int(u.size), np.nan, np.nan
    res = sps.pearsonr(u, v) if method == "pearson" else sps.spearmanr(u, v)
    return int(u.size), float(res[0]), float(res[1])


def correlation_matrix(x, method="pearson"):
    """Correlation, p-value and pair count of every pair of columns. Each pair uses the rows where both values exist."""
    if method not in ("pearson", "spearman"):
        raise ValueError(f"Unknown correlation: {method}")
    a = np.asarray(x, dtype=float)
    if a.ndim != 2 or a.shape[1] < 2:
        raise ValueError("At least 2 columns are required.")
    p = a.shape[1]
    r, pv, cnt = np.eye(p), np.zeros((p, p)), np.zeros((p, p), dtype=int)
    for i in range(p):
        cnt[i, i] = int(np.isfinite(a[:, i]).sum())
        for j in range(i + 1, p):
            cnt[i, j], r[i, j], pv[i, j] = _pair(a[:, i], a[:, j], method)
            cnt[j, i], r[j, i], pv[j, i] = cnt[i, j], r[i, j], pv[i, j]
    return {"r": r, "p": pv, "n": cnt}


def scatter_pairs(x, method="pearson"):
    """The panels of a scatter matrix: for each pair of columns (i < j), the counts, the correlation and the
    least-squares line of column j on column i. The panels plot the columns themselves."""
    a = np.asarray(x, dtype=float)
    cm = correlation_matrix(a, method)
    pairs = []
    for i in range(a.shape[1]):
        for j in range(i + 1, a.shape[1]):
            ok = np.isfinite(a[:, i]) & np.isfinite(a[:, j])
            slope = intercept = np.nan
            if ok.sum() >= 2 and np.ptp(a[ok, i]) > 0:
                fit = sps.linregress(a[ok, i], a[ok, j])
                slope, intercept = float(fit.slope), float(fit.intercept)
            pairs.append({"i": i, "j": j, "n": int(cm["n"][i, j]), "r": float(cm["r"][i, j]),
                          "p": float(cm["p"][i, j]), "slope": slope, "intercept": intercept})
    return pairs
