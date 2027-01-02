"""Make the pictures of the homepage and the README with the program as it is now: `python tools/site_images.py`

The data are invented for the pictures. The graphs go to docs/img/gallery, the windows to docs/img.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
# Sharp on a high-density screen.
os.environ.setdefault("QT_SCALE_FACTOR", "1.5")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from xyplane.app import build_window  # noqa: E402
from xyplane.headless import Session  # noqa: E402
from xyplane.ui import analysis  # noqa: E402
from xyplane.ui.analysis_ops import OPS  # noqa: E402
from xyplane.ui.mainwindow import iter_nodes  # noqa: E402

IMG = ROOT / "docs" / "img"
WINDOW = (1360, 820)
TEAL, ORANGE, NAVY, RED, GREEN = "#0992AA", "#FF6D1A", "#0B2242", "#D1383D", "#2E8B57"


def tensile(xy):
    strain = np.linspace(0, 12, 61)
    columns = {"Strain": strain}
    for name, strength, rate in (("As built", 620, 1.1), ("Annealed", 480, 0.8), ("Aged", 760, 1.6)):
        columns[name] = strength * (1 - np.exp(-rate * strain)) + 6 * strain
    book = xy.add_book("Tensile", {k: v.tolist() for k, v in columns.items()},
                       units={"Strain": "%", "As built": "MPa", "Annealed": "MPa", "Aged": "MPa"})
    graph = xy.plot(book, "Strain", list(columns)[1:], kind="line", name="Tensile test")
    xy.set_axis(graph, "x", 0, 12, title="Strain (%)")
    xy.set_axis(graph, "y", 0, 1000, title="Stress (MPa)")
    xy.set_format(graph, {"legend": {"place": "inside_bottom_right"}, "series": {
        i: {"color": c, "linewidth": 2.5} for i, c in enumerate((NAVY, TEAL, ORANGE))}})
    return graph


def decay(xy, rng):
    time = np.arange(0, 21.0)
    value = 92 * np.exp(-0.18 * time) + 12 + rng.normal(0, 1.6, time.size)
    book = xy.add_book("Decay", {"Time": time.tolist(), "Concentration": value.round(2).tolist(),
                                 "Error": [3.0] * time.size},
                       units={"Time": "min", "Concentration": "mmol/L"}, roles={"Error": "YErr"})
    graph = xy.plot(book, "Time", "Concentration", yerr="Error", kind="scatter", name="Decay kinetics")
    xy.set_axis(graph, "x", -1, 21, title="Time (min)")
    xy.set_axis(graph, "y", 0, 120, title="Concentration (mmol/L)")
    xy.set_format(graph, {"legend": {"place": "inside_top_right"}, "series": {
        0: {"name": "Measured", "marker": "circle", "marker_color": TEAL, "color": TEAL, "markersize": 10}}})
    return graph


def grid(size=41, reach=3.0):
    x, y = np.meshgrid(np.linspace(-reach, reach, size), np.linspace(-reach, reach, size))
    z = (3 * (1 - x) ** 2 * np.exp(-x ** 2 - (y + 1) ** 2)
         - 10 * (x / 5 - x ** 3 - y ** 5) * np.exp(-x ** 2 - y ** 2) - np.exp(-(x + 1) ** 2 - y ** 2) / 3)
    return {"X": x.ravel().tolist(), "Y": y.ravel().tolist(), "Height": z.ravel().tolist()}


def maps(xy):
    book = xy.add_book("Height map", grid(), roles={"Height": "Z"})
    contour = xy.plot(book, "X", "Y", z="Height", kind="contour", name="Contour map")
    for axis in ("x", "y"):
        xy.set_axis(contour, axis, -3, 3)
    surface = xy.plot(book, "X", "Y", z="Height", kind="surface", name="3D surface")
    return contour, surface


def diffraction(xy, rng):
    angle = np.linspace(20, 80, 601)
    columns = {"2θ": angle}
    for i, (name, shift) in enumerate((("400 °C", 0.0), ("600 °C", 0.25), ("800 °C", 0.5))):
        trace = 4 + rng.normal(0, 0.5, angle.size)
        for center, height in ((33.2, 45), (38.4, 70 + 12 * i), (44.7, 100), (55.0, 28 + 8 * i), (65.0, 40), (74.2, 22)):
            trace = trace + height / (1 + ((angle - center - shift) / (0.32 - 0.05 * i)) ** 2)
        columns[name] = trace
    book = xy.add_book("Diffraction", {k: v.round(3).tolist() for k, v in columns.items()}, units={"2θ": "deg"})
    graph = xy.plot(book, "2θ", list(columns)[1:], kind="offset-lines", name="XRD patterns", options={"y_offset": 110})
    xy.set_axis(graph, "x", 20, 80, title="2θ (deg)")
    xy.set_axis(graph, "y", -20, 450, title="Intensity (a.u.)")
    xy.set_format(graph, {"series": {i: {"color": c, "linewidth": 1.5} for i, c in enumerate((NAVY, TEAL, ORANGE))}})
    return graph


def violins(xy, rng):
    groups = {"Control": (52, 5), "Dose 1": (58, 6), "Dose 2": (67, 7), "Dose 3": (73, 5)}
    book = xy.add_book("Response", {k: rng.normal(m, s, 60).round(2).tolist() for k, (m, s) in groups.items()},
                       roles={"Control": "Y"})
    graph = xy.plot(book, y=list(groups), kind="violin", name="Dose response")
    xy.set_axis(graph, "y", title="Response (%)")
    return graph


def ternary(xy):
    points = [(a, b, 100 - a - b) for a in range(0, 101, 5) for b in range(0, 101 - a, 5)]
    a, b, c = (np.array(v, dtype=float) for v in zip(*points))
    value = 300 + 4 * np.minimum(a, 60) + 0.09 * b * c
    book = xy.add_book("Alloy", {"Fe": a.tolist(), "Cr": b.tolist(), "Ni": c.tolist(), "Hardness": value.tolist()},
                       roles={"Fe": "Y", "Hardness": "Z"})
    return xy.plot(book, y=["Fe", "Cr", "Ni"], z="Hardness", kind="ternary-contour", name="Alloy hardness")


def matrix(xy, rng):
    base = rng.normal(0, 1, 70)
    book = xy.add_book("Properties", {"Density": (7.8 + 0.1 * base).tolist(),
                                      "Hardness": (240 + 25 * base + rng.normal(0, 12, 70)).tolist(),
                                      "Wear": (5 - 0.8 * base + rng.normal(0, 0.5, 70)).tolist()}, roles={"Density": "Y"})
    return xy.plot(book, y=["Density", "Hardness", "Wear"], kind="scatter-matrix", name="Scatter matrix")


def picture(app, window, name):
    for _ in range(5):
        app.processEvents()
    if not window.grab().save(str(IMG / name), "PNG"):
        raise RuntimeError(f"Could not write {name}")


def main():
    rng = np.random.default_rng(7)
    gallery = IMG / "gallery"
    gallery.mkdir(parents=True, exist_ok=True)
    with Session() as xy:
        curve = decay(xy, rng)
        stress = tensile(xy)
        contour, surface = maps(xy)
        graphs = {"contour": contour, "surface": surface, "xrd": diffraction(xy, rng), "violin": violins(xy, rng),
                  "ternary": ternary(xy), "matrix": matrix(xy, rng), "tensile": stress}
        fit = xy.run_analysis("fit.nl", curve, series=0, params={"model": "ExpDec1"})["graph"]
        xy.set_format(fit, {"series": {1: {"name": "Exponential fit", "color": ORANGE, "linewidth": 2.5}}})
        for name, graph in {**graphs, "fit": fit}.items():
            xy.export(graph, gallery / f"{name}.png", dpi=90, overwrite=True)
        project = xy.project

        app = QApplication.instance()
        window = build_window(project, autostart_mcp=False)
        window.resize(*WINDOW)
        window.show()
        nodes = {node.id: node for node in iter_nodes(project.root)}
        for graph in (stress, contour, fit):
            window.open_item(nodes[graph])
        picture(app, window, "workspace.png")
        window.set_overview(True)
        picture(app, window, "overview.png")
        window.set_overview(False)
        window.open_item(nodes[curve])
        analysis.run_command(window, OPS["fit.nl"])
        window.expand_analysis(True)
        picture(app, window, "analysis.png")
        window.setWindowModified(False)
        window.close()
    print("Pictures are in", IMG)


if __name__ == "__main__":
    main()
