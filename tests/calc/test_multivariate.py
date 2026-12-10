import numpy as np
import pytest
from scipy import stats as sps
from scipy.cluster import hierarchy
from scipy.spatial.distance import pdist

from xyplane.calc import multivariate as mv

RNG = np.random.default_rng(7)
CORR = np.array([[1.0, 0.8, 0.3], [0.8, 1.0, 0.5], [0.3, 0.5, 1.0]])
DATA = RNG.multivariate_normal([1.0, -2.0, 5.0], CORR * np.outer([2.0, 1.0, 3.0], [2.0, 1.0, 3.0]), size=40)


def blobs(centers, per=15, spread=0.3, seed=3):
    rng = np.random.default_rng(seed)
    pts = np.vstack([rng.normal(c, spread, size=(per, len(c))) for c in centers])
    return pts, np.repeat(np.arange(len(centers)), per)


def same_partition(a, b):
    pairs = set(zip(a.tolist(), b.tolist()))
    return len(pairs) == len(set(a.tolist())) == len(set(b.tolist()))


# PCA

@pytest.mark.parametrize("standardize", [True, False])
def test_pca_matches_the_numpy_svd(standardize):
    r = mv.pca(DATA, standardize)
    z = DATA - DATA.mean(axis=0)
    if standardize:
        z = z / DATA.std(axis=0, ddof=1)
    s = np.linalg.svd(z, compute_uv=False)
    assert r["eigenvalues"] == pytest.approx(s ** 2 / (len(DATA) - 1))
    assert r["explained"].sum() == pytest.approx(1.0)
    assert r["cumulative"][-1] == pytest.approx(1.0)
    # Eigenvectors of the covariance matrix give the same axes up to sign.
    cov = np.cov(z, rowvar=False)
    vals, vecs = np.linalg.eigh(cov)
    vecs = vecs[:, ::-1]
    assert np.abs(r["loadings"]) == pytest.approx(np.abs(vecs))
    assert np.abs(r["scores"]) == pytest.approx(np.abs(z @ vecs))
    assert r["scores"].var(axis=0, ddof=1) == pytest.approx(r["eigenvalues"])


def test_pca_of_standardized_data_has_total_variance_equal_to_the_column_count():
    assert mv.pca(DATA, True)["eigenvalues"].sum() == pytest.approx(3.0)


def test_pca_biplot_coordinates():
    r = mv.pca(DATA, True)
    assert r["biplot_scores"].var(axis=0, ddof=1) == pytest.approx([1.0, 1.0, 1.0])
    # With standardized data the scaled loadings are the correlations between variables and components.
    z = (DATA - DATA.mean(axis=0)) / DATA.std(axis=0, ddof=1)
    want = [[np.corrcoef(z[:, i], r["scores"][:, j])[0, 1] for j in range(3)] for i in range(3)]
    assert r["biplot_loadings"] == pytest.approx(np.array(want))


def test_pca_component_count_and_errors():
    assert mv.pca(DATA, True, 2)["scores"].shape == (40, 2)
    assert len(mv.pca(DATA, True, 2)["eigenvalues"]) == 3
    with pytest.raises(ValueError):
        mv.pca(DATA, True, 4)
    with pytest.raises(ValueError):
        mv.pca(np.c_[DATA[:, 0], np.ones(40)], True)
    with pytest.raises(ValueError):
        mv.pca(DATA[:, :1])


# Hierarchical clustering

@pytest.mark.parametrize("method", mv.LINKAGES)
def test_hcluster_matches_scipy(method):
    z = mv.hcluster(DATA, method, "euclidean", 4)
    want = hierarchy.linkage(pdist(DATA), method)
    assert z["linkage"] == pytest.approx(want)
    assert list(z["labels"]) == list(hierarchy.fcluster(want, 4, "maxclust"))
    tree = hierarchy.dendrogram(want, no_plot=True)
    assert list(z["leaves"]) == tree["leaves"]
    ok = np.isfinite(z["dendrogram_x"])
    assert z["dendrogram_x"][ok] == pytest.approx(np.concatenate(tree["icoord"]))
    assert z["dendrogram_y"][ok] == pytest.approx(np.concatenate(tree["dcoord"]))
    assert len(z["dendrogram_x"]) == 5 * (len(DATA) - 1)


def test_hcluster_finds_separated_groups_and_checks_the_distance():
    pts, truth = blobs([(0, 0), (8, 8), (-8, 6)])
    for method in mv.LINKAGES:
        assert same_partition(mv.hcluster(pts, method, "euclidean", 3)["labels"], truth), method
    assert mv.hcluster(pts, "average", "cityblock", 3)["cophenetic"] > 0.9
    with pytest.raises(ValueError):
        mv.hcluster(pts, "ward", "cityblock", 3)
    with pytest.raises(ValueError):
        mv.hcluster(pts, "ward", "euclidean", 0)
    with pytest.raises(ValueError):
        mv.hcluster(pts, "median")


# K-means

def test_kmeans_finds_separated_clusters_exactly():
    pts, truth = blobs([(0, 0), (10, 10), (-10, 8)])
    r = mv.kmeans(pts, 3, seed=5)
    assert same_partition(r["labels"], truth)
    assert list(r["sizes"]) == [15, 15, 15]
    for j in range(3):
        assert r["centers"][j] == pytest.approx(pts[r["labels"] == j].mean(axis=0))
    want = sum(((pts[r["labels"] == j] - r["centers"][j]) ** 2).sum() for j in range(3))
    assert r["inertia"] == pytest.approx(want)
    assert r["labels"][0] == 0


def test_kmeans_is_repeatable_and_checks_k():
    a, b = mv.kmeans(DATA, 3, seed=11), mv.kmeans(DATA, 3, seed=11)
    assert list(a["labels"]) == list(b["labels"]) and a["inertia"] == b["inertia"]
    assert mv.kmeans(DATA, 1)["inertia"] == pytest.approx(((DATA - DATA.mean(axis=0)) ** 2).sum())
    assert mv.kmeans(DATA, len(DATA))["inertia"] == pytest.approx(0.0)
    with pytest.raises(ValueError):
        mv.kmeans(DATA, 0)
    with pytest.raises(ValueError):
        mv.kmeans(DATA, 41)


# LDA

def test_lda_classifies_separated_groups_perfectly():
    pts, truth = blobs([(0, 0, 0), (6, 6, 1)], per=20)
    names = np.array(["low", "high"])[truth]
    r = mv.lda(pts, names)
    assert r["classes"] == ["high", "low"]
    assert r["accuracy"] == 1.0
    assert list(r["predicted"]) == list(names)
    assert r["confusion"].tolist() == [[20, 0], [0, 20]]
    assert r["axes"].shape == (3, 1) and r["scores"].shape == (40, 1)
    assert r["proportion"] == pytest.approx([1.0])
    # The canonical scores separate the two groups on one axis.
    s = r["scores"][:, 0]
    assert (s[truth == 0].max() < s[truth == 1].min()) or (s[truth == 1].max() < s[truth == 0].min())


def test_lda_matches_the_two_class_fisher_direction():
    pts, truth = blobs([(0, 0), (3, 1)], per=30, spread=1.0, seed=9)
    r = mv.lda(pts, truth)
    sw = sum((pts[truth == j] - pts[truth == j].mean(axis=0)).T @ (pts[truth == j] - pts[truth == j].mean(axis=0))
             for j in (0, 1)) / (len(pts) - 2)
    fisher = np.linalg.solve(sw, pts[truth == 1].mean(axis=0) - pts[truth == 0].mean(axis=0))
    axis = r["axes"][:, 0]
    assert axis / np.linalg.norm(axis) == pytest.approx(fisher / np.linalg.norm(fisher))
    # The difference of the two classification functions is the same direction.
    diff = r["coefficients"][1] - r["coefficients"][0]
    assert diff / np.linalg.norm(diff) == pytest.approx(fisher / np.linalg.norm(fisher))


def test_lda_three_groups_and_errors():
    pts, truth = blobs([(0, 0), (7, 0), (0, 7)], per=12)
    r = mv.lda(pts, truth, "equal")
    assert r["accuracy"] == 1.0 and r["axes"].shape == (2, 2)
    assert r["proportion"].sum() == pytest.approx(1.0)
    with pytest.raises(ValueError):
        mv.lda(pts, np.zeros(len(pts)))
    with pytest.raises(ValueError):
        mv.lda(np.c_[pts, pts[:, 0]], truth)


# PLS

def make_regression(n=30, seed=4):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, 3)) * [1.0, 5.0, 0.2] + [2.0, -1.0, 10.0]
    y = 1.5 + x @ [2.0, -0.5, 4.0] + rng.normal(scale=0.3, size=n)
    return x, y


@pytest.mark.parametrize("standardize", [True, False])
def test_pls_with_all_components_equals_least_squares(standardize):
    x, y = make_regression()
    r = mv.pls(x, y, 3, standardize)
    ols = np.linalg.lstsq(np.c_[np.ones(len(x)), x], y, rcond=None)[0]
    assert r["intercept"][0] == pytest.approx(ols[0])
    assert r["coefficients"][:, 0] == pytest.approx(ols[1:])
    assert r["predicted"][:, 0] == pytest.approx(np.c_[np.ones(len(x)), x] @ ols)
    assert r["r2"][0] == pytest.approx(1 - ((y - r["predicted"][:, 0]) ** 2).sum() / ((y - y.mean()) ** 2).sum())
    assert r["cumulative_r2x"][-1] == pytest.approx(1.0)


def test_pls_one_component_follows_the_covariance_direction():
    x, y = make_regression()
    r = mv.pls(x, y, 1, standardize=False)
    xc, yc = x - x.mean(axis=0), y - y.mean()
    w = xc.T @ yc
    w /= np.linalg.norm(w)
    t = xc @ w
    assert r["weights"][:, 0] == pytest.approx(w)
    assert r["coefficients"][:, 0] == pytest.approx(w * (t @ yc) / (t @ t))
    assert 0 < r["r2"][0] < mv.pls(x, y, 3)["r2"][0]


def test_pls_with_two_y_columns_and_errors():
    x, y = make_regression()
    y2 = np.c_[y, x[:, 0] - x[:, 1]]
    r = mv.pls(x, y2, 3)
    ols = np.linalg.lstsq(np.c_[np.ones(len(x)), x], y2, rcond=None)[0]
    assert r["coefficients"] == pytest.approx(ols[1:])
    assert r["r2"].shape == (2,)
    with pytest.raises(ValueError):
        mv.pls(x, y, 4)
    with pytest.raises(ValueError):
        mv.pls(x, y[:-1], 2)


# Correlation

def test_correlation_matrix_matches_numpy_and_scipy():
    r = mv.correlation_matrix(DATA, "pearson")
    assert r["r"] == pytest.approx(np.corrcoef(DATA, rowvar=False))
    assert r["p"][0, 1] == pytest.approx(sps.pearsonr(DATA[:, 0], DATA[:, 1])[1])
    s = mv.correlation_matrix(DATA, "spearman")
    assert s["r"][0, 2] == pytest.approx(sps.spearmanr(DATA[:, 0], DATA[:, 2])[0])
    assert s["p"][1, 2] == pytest.approx(sps.spearmanr(DATA[:, 1], DATA[:, 2])[1])
    assert (s["r"] == s["r"].T).all() and (s["n"] == 40).all()


def test_correlation_uses_the_pairs_that_exist():
    a = DATA.copy()
    a[3, 0] = np.nan
    r = mv.correlation_matrix(a)
    assert r["n"][0, 1] == 39 and r["n"][1, 2] == 40
    ok = np.arange(40) != 3
    assert r["r"][0, 1] == pytest.approx(np.corrcoef(a[ok, 0], a[ok, 1])[0, 1])
    with pytest.raises(ValueError):
        mv.correlation_matrix(DATA, "kendall")


def test_scatter_pairs_give_the_regression_line():
    pairs = mv.scatter_pairs(DATA)
    assert [(p["i"], p["j"]) for p in pairs] == [(0, 1), (0, 2), (1, 2)]
    slope, intercept = np.polyfit(DATA[:, 0], DATA[:, 1], 1)
    assert pairs[0]["slope"] == pytest.approx(slope) and pairs[0]["intercept"] == pytest.approx(intercept)
    assert pairs[0]["r"] == pytest.approx(np.corrcoef(DATA[:, 0], DATA[:, 1])[0, 1])
