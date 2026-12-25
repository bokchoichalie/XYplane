"""The desktop plot code runs on the stand-in Qt and records a display list for every plot kind."""

import json
from pathlib import Path

import numpy as np
import pytest

import conftest  # noqa: F401  (puts the stand-in PySide6 first on sys.path)
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter

from xyplane import plot
from xyplane.model import Book, Column, Folder, Graph, Project, Sheet
from xyplane.plot import kinds, statistical
from xyplane.plot import settings as st

SAMPLE = Path(__file__).resolve().parent / "sample_ops.json"
X = np.linspace(0.0, 10.0, 40)


def table(names_and_data):
    sheet = Sheet("Sheet1", [Column(name, data, role=role) if role else Column(name, data) for name, data, role in names_and_data])
    book = Book("Book1", [sheet])
    return book, sheet, Project(Folder("Project", [book]))


def numeric_table():
    return table([
        ("A", X, "X"), ("B", 5 + 3 * np.sin(X), None), ("C", np.cos(X) * 4 + 6, "Z"), ("D", 0.02 * X ** 2, None),
        ("E", np.cos(X) * 40 + 50, None),
    ])


def grid_table():
    gx, gy = np.meshgrid(np.arange(6.0), np.arange(5.0))
    return table([("A", gx.ravel(), "X"), ("B", gy.ravel(), None), ("C", np.sin(gx.ravel()) + gy.ravel(), "Z")])


def label_table():
    return table([("A", np.array(["a", "b", "c", "a", "b", "c"] * 4, dtype=object), "Label"), ("B", np.arange(24.0) % 7 + 1, None)])


def scene_of(book, sheet, project, kind, count):
    columns = sheet.columns[:count]
    if statistical.is_stat_kind(kind):
        settings = statistical.settings_for(kind, columns)
    else:
        settings = {"series": st.make_series(book, sheet, columns, kind), "layers": [{}]}
    return plot.build_scene(Graph("G", settings), project)


def record(scene, size=(420, 320)):
    image = QImage(size[0], size[1], QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    painter = QPainter(image)
    plot.draw_scene(scene, painter, QRectF(0, 0, *size))
    painter.end()
    return image._ops


def first_working(make, kind, counts):
    last = None
    for count in counts:
        try:
            book, sheet, project = make()
            return scene_of(book, sheet, project, kind, count)
        except ValueError as err:
            last = err
    raise last


def test_every_registered_kind_is_covered():
    # A kind added to a plots/kinds module appears in the list below through the registry.
    modules = {kind: type(kinds.get(kind)).__module__ for kind in kinds.names()}
    assert len(modules) >= 20


@pytest.mark.parametrize("kind", ["line", "scatter", "column"] + sorted(kinds.names()))
def test_kind_records_a_display_list(kind):
    makers = {"heatmap": grid_table, "waterfall-3d": grid_table, "grouped-box": label_table}
    make = makers.get(kind, numeric_table)
    scene = first_working(make, kind, (2, 3, 4, 5))
    ops = record(scene)
    assert ops
    assert any(op[0] in ("PS", "P", "L", "LS", "PL", "R", "FR", "FP", "SP", "E") for op in ops)
    assert any(op[0] == "t" for op in ops) or kind in ("heatmap",)
    json.dumps(ops)
    for op in ops:
        assert isinstance(op[0], str)


def test_save_and_restore_are_balanced():
    scene = first_working(numeric_table, "line", (2,))
    ops = record(scene)
    depth = 0
    for op in ops:
        if op[0] == "s":
            depth += 1
        elif op[0] == "r":
            depth -= 1
            assert depth >= 0
    assert depth == 0


def test_hit_tests_run_on_the_scene():
    scene = first_working(numeric_table, "line", (3,))
    frame = scene.frame
    assert scene.hit_test(QPointF(frame.center().x(), frame.center().y())) is not None
    assert scene.hit_test(QPointF(-50.0, -50.0)) is None


def test_sample_ops_file_is_current_enough():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    assert data["w"] > 0 and data["h"] > 0 and data["ops"]


def write_sample():
    book, sheet, project = numeric_table()
    scene = scene_of(book, sheet, project, "line", 3)
    ops = record(scene, (420, 320))
    SAMPLE.write_text(json.dumps({"w": 420, "h": 320, "ops": ops}, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    write_sample()
