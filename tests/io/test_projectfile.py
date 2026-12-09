import json
from pathlib import Path

import numpy as np
import pytest

from xyplane import xypfile
from xyplane.io import ProjectFileError, import_opju
from xyplane.model import Book, Graph, Project

SAMPLE = Path(__file__).parent / "data" / "sample.opju"
needs_sample = pytest.mark.skipif(not SAMPLE.exists(), reason="sample.opju is missing")


@needs_sample
def test_books_sheets_columns():
    project = import_opju(SAMPLE)
    assert isinstance(project, Project)
    books = [c for c in project.root.children if isinstance(c, Book)]
    assert [b.name for b in books] == ["Book1"]
    sheet = books[0].sheets[0]
    assert sheet.name == "Sheet1"
    assert [(c.name, c.role, c.long_name, c.unit) for c in sheet.columns] == [
        ("A", "X", "Time", "s"), ("B", "Y", "Strain", "%"), ("C", "Y", "Stress", "MPa")]
    a, b, c = (col.values for col in sheet.columns)
    assert len(a) == 21 and a[:3].tolist() == [0.0, 1.0, 2.0]
    np.testing.assert_allclose(b[:3], [0.0, 1.0, np.sqrt(2)])
    assert c[2] == 0.5


@needs_sample
def test_graph_name_and_settings():
    project = import_opju(SAMPLE)
    graphs = [c for c in project.root.children if isinstance(c, Graph)]
    assert [g.name for g in graphs] == ["Graph1"]
    series = graphs[0].settings["series"]
    assert [(s["book"], s["sheet"], s["x"], s["y"], s["kind"], s["layer"]) for s in series] == [
        ("Book1", "Sheet1", "A", "B", "line+symbol", 0), ("Book1", "Sheet1", "A", "C", "line+symbol", 0)]
    assert series[0]["style"]["color"] == "#FF0000"
    layer = graphs[0].settings["layers"][0]
    assert layer["x_range"] == pytest.approx([-0.6, 20.6]) and layer["y_scale"] == "linear"


@needs_sample
def test_imported_project_saves_as_xyp(tmp_path):
    project = import_opju(SAMPLE)
    xypfile.save(project, tmp_path / "p.xyp")
    back = xypfile.load(tmp_path / "p.xyp")
    assert [c.name for c in back.root.children] == [c.name for c in project.root.children]
    json.dumps(project.root.children[-1].settings)


def test_rejects_other_files(tmp_path):
    bad = tmp_path / "x.opju"
    bad.write_bytes(b"not a project")
    with pytest.raises(ProjectFileError):
        import_opju(bad)
    legacy = tmp_path / "old.opj"
    legacy.write_bytes(b"CPYA 4.0" + bytes(100))
    with pytest.raises(ProjectFileError, match="This file format is not supported."):
        import_opju(legacy)


def _graph_columns(project, graph):
    from xyplane.plot.data import resolve
    return [resolve(s, project) for s in graph.settings["series"]]


@needs_sample
def test_series_carry_column_ids():
    project = import_opju(SAMPLE)
    graph = next(c for c in project.root.children if isinstance(c, Graph))
    for s, (book, sheet, x, y, _) in zip(graph.settings["series"], _graph_columns(project, graph)):
        assert (book.name, sheet.name, x.name, y.name) == (s["book"], s["sheet"], s["x"], s["y"])


@needs_sample
def test_second_import_graphs_keep_their_own_book():
    first = import_opju(SAMPLE)
    second = import_opju(SAMPLE)
    root = first.root
    root.children.extend(second.root.children)  # same names twice, as after importing a file twice
    books = [c for c in root.children if isinstance(c, Book)]
    graphs = [c for c in root.children if isinstance(c, Graph)]
    assert len(books) == len(graphs) == 2 and books[0].name == books[1].name
    for book, graph in zip(books, graphs):
        for res in _graph_columns(first, graph):
            assert res[0] is book


@needs_sample
def test_extra_layer_is_merged_or_reported(monkeypatch):
    from xyplane.io import projectfile as pf
    real = pf._graphs

    def two_layers(raw, names):
        out = []
        for g, plots, layers in real(raw, names):
            moved = [(y, x, t, p, 1, st) for y, x, t, p, _, st in plots[:1]]
            out.append((g, plots[1:] + moved, [layers[0], dict(layers[0])] if variant["same"] else
                        [layers[0], {"x_range": [0.0, 1.0]}]))
        return out

    variant = {"same": True}
    monkeypatch.setattr(pf, "_graphs", two_layers)
    warnings = []
    graph = next(c for c in import_opju(SAMPLE, warnings).root.children if isinstance(c, Graph))
    assert [s["layer"] for s in graph.settings["series"]] == [0, 0] and not warnings
    variant["same"] = False
    graph = next(c for c in import_opju(SAMPLE, warnings).root.children if isinstance(c, Graph))
    assert [s["layer"] for s in graph.settings["series"]] == [0]
    assert warnings == ["Layer 2 of graph Graph1 was not imported."]


@needs_sample
def test_truncated_file_does_not_crash(tmp_path):
    cut = tmp_path / "cut.opju"
    cut.write_bytes(SAMPLE.read_bytes()[:3000])
    try:
        import_opju(cut)
    except ProjectFileError:
        pass
