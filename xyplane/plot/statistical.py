"""Resolve the live sheet columns and compute coordinates for statistical graphs."""

import copy
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import Delaunay, QhullError

from xyplane.calc import multivariate, reliability
from xyplane.plot import kinds
from xyplane.plot.data import SeriesData
from xyplane.plot.settings import series_style


PCA_KINDS = {"biplot", "pca-scores", "pca-loadings", "pca-scree"}
PLOT_KINDS = {"pareto", "effects-pareto", "probability", "contour", "surface", "dendrogram", "scatter-matrix",
              "main-effects", "interaction"} | PCA_KINDS


def is_stat_kind(kind):
    """True for the built-in kinds and for any kind a module of `xyplane.plot.kinds` registered."""
    return kind in PLOT_KINDS or kinds.has(kind)


def needs_text(kind):
    registered = kinds.get(kind)
    return registered.needs if registered else NEEDS[kind]


def selected_inputs(kind, columns):
    registered = kinds.get(kind)
    if registered:
        return list(registered.inputs(columns))
    numeric = [c for c in columns if c.is_numeric]
    if kind == "pareto":
        return [c for c in columns if c.role == "Label"][:1]
    if kind == "effects-pareto":
        label = next((c for c in columns if c.role == "Label"), None)
        value = next((c for c in numeric if c.role == "Y"), None)
        return [label, value] if label is not None and value is not None else []
    if kind in ("contour", "surface", "main-effects", "interaction"):
        roles = ("X", "Y", "Z") if kind in ("contour", "surface") else ("X", "Y")
        selected = [next((c for c in numeric if c.role == role), None) for role in roles]
        if kind == "interaction":
            selected.insert(1, next((c for c in numeric if c.role == "X" and c is not selected[0]), None))
        return selected if all(c is not None for c in selected) else []
    if kind == "probability":
        return [c for c in numeric if c.role == "Y"][:1]
    if kind in PCA_KINDS and len(numeric) < 2:
        return []
    if kind == "scatter-matrix" and len(numeric) < 3:
        return []
    return numeric


NEEDS = {
    "pareto": "Needs a Label column.", "effects-pareto": "Needs Label and Y columns.",
    "probability": "Needs a Y column.", "contour": "Needs numeric X, Y and Z columns.",
    "surface": "Needs numeric X, Y and Z columns.", "main-effects": "Needs numeric X and Y columns.",
    "interaction": "Needs two X columns and one Y column.", "pca-scores": "Needs two numeric columns.",
    "biplot": "Needs two numeric columns.", "scatter-matrix": "Needs three numeric columns.",
    "pca-loadings": "Needs two numeric columns.", "pca-scree": "Needs two numeric columns.",
    "dendrogram": "Needs a numeric column.",
}


def settings_for(kind, columns):
    inputs = selected_inputs(kind, columns)
    if not inputs:
        raise ValueError(needs_text(kind))
    spec = {"kind": kind, "columns": [c.id for c in inputs]}
    registered = kinds.get(kind)
    settings = {"stat_plot": spec}
    if registered:
        if registered.options:
            spec["options"] = copy.deepcopy(registered.options)
        settings.update(copy.deepcopy(registered.defaults))
    prepare(spec, inputs)
    return settings


def _paired(columns):
    n = min(len(c.values) for c in columns)
    return np.column_stack([c.values[:n] for c in columns])


def _complete(columns):
    a = _paired(columns)
    return a[np.isfinite(a).all(axis=1)]


@dataclass
class PlotData:
    series: list = field(default_factory=list)
    titles: tuple = ("", "")
    x_labels: tuple = ()
    probability: bool = False
    cumulative: object = None
    labels: list = field(default_factory=list)
    geometry: object = None
    # Positive extents for panels with no ordinary series.
    extents: tuple = ((), ())
    # The registered kind that made this data (see xyplane.plot.kinds); it draws `geometry` itself.
    plot_kind: object = None
    # Graph.settings["stat_plot"]["colors"], and {element key: (label, automatic color, drawn color)} of the elements
    # whose color the user can pick, in the order of the Colors section.
    picked: object = None
    slots: dict = field(default_factory=dict)

    def color(self, key, label, automatic):
        """Offer the color of one element in Properties and return the color to draw: the picked one, else `automatic`.
        The key of an element that stands for a column is the column id, so the color stays with the column."""
        picked = self.picked.get(key) if isinstance(self.picked, dict) else None
        self.slots[key] = (label, automatic, kinds.color_text(picked, automatic))
        return self.slots[key][2]

    def shown(self, key, default):
        return self.slots[key][2] if key in self.slots else default

    def add(self, name, x, y, kind, style=None, key=None):
        """A series of the graph. With `key` the user can pick its color."""
        if key is not None:
            automatic = series_style({"style": style or {}}, len(self.series), kind)["color"]
            color = self.color(key, name, automatic)
            if color != automatic:
                style = {**(style or {}), "color": color}
        data = SeriesData(np.asarray(x, float), np.asarray(y, float), None, None, None)
        self.series.append((None, {"name": name, "style": style or {}}, kind, data))


def prepare(spec, columns):
    kind, report = spec["kind"], spec.get("report")
    registered = kinds.get(kind)
    if registered:
        data = registered.prepare(spec, columns)
        data.plot_kind = registered
        return data
    data = PlotData(picked=spec.get("colors"))
    if kind in ("pareto", "effects-pareto"):
        _pareto(data, columns, kind == "effects-pareto", report)
    elif kind == "probability":
        data.probability = True
        data.titles = ("Time", "Unreliability (%)")
        if not report:
            t = columns[0].values
            t = t[np.isfinite(t)]
            fit = reliability.probability_plot(t)
            data.add("Failures", fit["x"], fit["y"], "scatter", key="data")
            data.add("Fit", fit["line"]["x"], fit["line"]["y"], "line", key="fit")
    elif kind in ("contour", "surface"):
        xyz = _complete(columns)
        xy, inverse, counts = np.unique(xyz[:, :2], axis=0, return_inverse=True, return_counts=True)
        if len(xy) < 3 or np.any(np.ptp(xy, axis=0) == 0):
            raise ValueError("Needs at least three noncollinear X and Y points.")
        try:
            triangles = Delaunay((xy - xy.min(axis=0)) / np.ptp(xy, axis=0)).simplices
        except QhullError:
            raise ValueError("Needs at least three noncollinear X and Y points.") from None
        z = np.bincount(inverse.ravel(), weights=xyz[:, 2]) / counts
        data.extents = (xy[:, 0], xy[:, 1])
        data.titles = tuple(c.name for c in columns[:2])
        data.geometry = (kind, (xy, z, triangles, columns[2].name))
    elif kind == "scatter-matrix":
        if len(columns) < 2 or any(not c.is_numeric for c in columns):
            raise ValueError(NEEDS[kind])
        data.color("data", "Bars and symbols", "#26738B")
        data.geometry = (kind, (columns,))
    elif kind in PCA_KINDS:
        _pca(data, columns, kind, report)
    elif kind == "dendrogram":
        _dendrogram(data, columns, report)
    elif kind in ("main-effects", "interaction"):
        _effects(data, columns, kind == "interaction")
    return data


def _pareto(data, columns, effects, report):
    labels = columns[0].values
    if effects:
        n = min(len(labels), len(columns[1].values))
        pairs = [(str(label), abs(float(v))) for label, v in zip(labels[:n], columns[1].values[:n])
                 if str(label).strip() and np.isfinite(v)]
    else:
        pairs = Counter(str(label) for label in labels if str(label).strip()).items()
    ranked = sorted(pairs, key=lambda pair: (-pair[1], pair[0]))
    if not ranked:
        raise ValueError("No nonempty categories or finite effects to plot.")
    labels, values = zip(*ranked)
    x = np.arange(1, len(labels) + 1)
    data.x_labels = (x, labels)
    title = "Absolute effect" if effects else "Count"
    data.titles = ("Term" if effects else columns[0].name, title)
    data.add(title, x, values, "column", {"color": "#26738B"}, key="data")
    if not effects:
        data.color("cumulative", "Cumulative line", "#BE5030")
        data.cumulative = (x, np.cumsum(values) * (100.0 / sum(values)))
    elif report and len(columns) >= 3:
        for i, name in ((1, "ME"), (2, "SME")):
            refs = columns[2].values
            if i < len(refs) and np.isfinite(refs[i]):
                data.add(name, [0.5, len(x) + 0.5], [refs[i], refs[i]], "line", {"dash": "dash", "linewidth": 1.25}, key=name)


def _pca(data, columns, kind, report):
    data.titles = ("PC1", "PC2")
    fit = None if report else multivariate.pca(_complete(columns), standardize=False)
    if kind == "pca-scree":
        if report:
            components, values = _complete(columns).T
        else:
            values = fit["eigenvalues"]
            components = np.arange(1, len(values) + 1)
        data.titles = ("Component", "Eigenvalue")
        data.x_labels = (components, [f"PC{v:g}" for v in components])
        data.extents = ((), [0])
        data.add("Eigenvalue", components, values, "line+symbol", {"markersize": 5.0}, key="data")
        return

    if kind == "pca-loadings":
        loadings = _paired(columns[:2]) if report else fit["loadings"][:, :2]
        names = columns[2].values if report else [c.name for c in columns]
        _loading_vectors(data, loadings, names)
        return

    if report:
        scores = _complete(columns[:2])
    else:
        scores = (fit["biplot_scores"] if kind == "biplot" else fit["scores"])[:, :2]
    data.add("Scores", scores[:, 0], scores[:, 1], "scatter", {"markersize": 5.0}, key="data")
    if kind == "biplot":
        loadings = _paired(columns[2:4]) if report else fit["biplot_loadings"][:, :2]
        names = columns[4].values if report else [c.name for c in columns]
        _loading_vectors(data, loadings, names)


def _loading_vectors(data, loadings, names):
    data.color("vectors", "Vectors", "#BE5030")
    data.color("vector_labels", "Vector names", "#87341D")
    data.labels = [(x, y, str(name)) for (x, y), name in zip(loadings, names)
                   if np.isfinite(x) and np.isfinite(y) and str(name).strip()]
    # Reserve room inside the axes for the labels at the arrow tips.
    data.extents = ([0] + [1.2 * x for x, _, _ in data.labels], [0] + [1.2 * y for _, y, _ in data.labels])


def _dendrogram(data, columns, report):
    if report:
        x, y = _paired(columns[:2]).T
        labels = columns[2].values
        labels = [int(v) for v in labels if np.isfinite(v)]
    else:
        a = _paired(columns)
        rows = np.flatnonzero(np.isfinite(a).all(axis=1))
        fit = multivariate.hcluster(a[rows], n_clusters=min(3, len(rows)))
        x, y = fit["dendrogram_x"], fit["dendrogram_y"]
        labels = rows[fit["leaves"]] + 1
    data.add("Clusters", x, y, "line", {"linewidth": 1.2}, key="data")
    data.x_labels = (5 + 10 * np.arange(len(labels)), [str(v) for v in labels])
    data.titles = ("Sheet row", "Linkage distance")


def _effects(data, columns, interaction):
    a = _complete(columns)
    if not len(a):
        raise ValueError("No complete observations to plot.")
    levels = np.unique(a[:, 0])
    groups = np.unique(a[:, 1]) if interaction else [None]
    for group in groups:
        observations = a if group is None else a[a[:, 1] == group]
        means = {v: observations[observations[:, 0] == v, -1].mean() for v in np.unique(observations[:, 0])}
        name = columns[-1].name if group is None else f"{columns[1].name} = {group:g}"
        data.add(name, levels, [means.get(v, np.nan) for v in levels], "line+symbol",
                 key="data" if group is None else f"{group:g}")
    data.titles = (columns[0].name, f"Mean {columns[-1].name}")
