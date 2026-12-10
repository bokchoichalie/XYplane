import io
import json
import zipfile

import numpy as np
import pytest

from xyplane import xypfile
from xyplane.model import Board, Book, Column, Folder, Graph, Note, Project, Sheet


def make_project():
    raw = Sheet("Raw", [
        Column("Strain", [0.0, 0.1, 0.2], unit="%", role="X"),
        Column("Stress", [1.5, np.nan, -np.inf, 1e-300], long_name="Stress", unit="MPa"),
        Column("Sample", ["A-1", "시편 2", ""], role="Label"),
        Column("Empty", []),
        Column("Height", [3.0, 4.0, 5.0], role="Z", comments="laser, 2 runs", formula="Strain * 2"),
    ])
    processed = Sheet("Processed", [Column("Mean", [2.0, 3.0])])
    book = Book("Tensile", [raw, processed])
    graph = Graph("Stress-Strain", {"x": raw.columns[0].id, "width_mm": 90})
    sub = Folder("Run 1", [book, graph, Note("Memo", "line 1\nline 2")])
    return Project(Folder("Project", [sub, Board("Overview", {"cards": [graph.id]})]))


def assert_same_sheet(got, want):
    assert (got.id, got.name) == (want.id, want.name)
    assert [c.id for c in got.columns] == [c.id for c in want.columns]
    for g, w in zip(got.columns, want.columns):
        assert (g.name, g.long_name, g.unit, g.role, g.comments, g.formula) == \
            (w.name, w.long_name, w.unit, w.role, w.comments, w.formula)
        assert g.values.dtype == w.values.dtype
        np.testing.assert_array_equal(g.values, w.values)


def test_round_trip(tmp_path):
    project = make_project()
    path = tmp_path / "a.xyp"
    xypfile.save(project, path)
    loaded = xypfile.load(path)

    sub, board = loaded.root.children
    book, graph, note = sub.children
    orig_book = project.root.children[0].children[0]

    assert loaded.root.id == project.root.id
    assert (book.id, book.name) == (orig_book.id, "Tensile")
    assert len(book.sheets) == 2
    for got, want in zip(book.sheets, orig_book.sheets):
        assert_same_sheet(got, want)
    assert graph.settings == {"x": orig_book.sheets[0].columns[0].id, "width_mm": 90}
    assert board.settings == {"cards": [graph.id]}
    assert note.text == "line 1\nline 2"


def test_decimals_round_trip_and_old_files_default(tmp_path):
    project = Project(Folder("P", [Book("B", [Sheet("S", [
        Column("A", [1.0, 2.0], decimals=3), Column("B", [1.0]), Column("C", [1.0], decimals=0)])])]))
    path = tmp_path / "d.xyp"
    xypfile.save(project, path)
    cols = xypfile.load(path).root.children[0].sheets[0].columns
    assert [c.decimals for c in cols] == [3, None, 0]
    with pytest.raises(ValueError):
        Column("X", decimals=99)

    doc = {"format": "xyplane-project", "version": 1, "root": {
        "type": "folder", "id": "r", "name": "P", "children": [{
            "type": "book", "id": "b", "name": "B", "sheets": [{
                "id": "s", "name": "S", "columns": [{
                    "id": "c", "name": "A", "long_name": "", "unit": "",
                    "role": "Y", "kind": "text", "values": ["x"], "decimals": 99}]}]}]}}
    write_zip(path, doc)
    with pytest.raises(xypfile.XypError):
        xypfile.load(path)
    del doc["root"]["children"][0]["sheets"][0]["columns"][0]["decimals"]
    write_zip(path, doc)
    assert xypfile.load(path).root.children[0].sheets[0].columns[0].decimals is None


def test_book_meta_round_trip_and_old_files_default(tmp_path):
    meta = {"analyses": [{"id": "a1", "op": "signal.smooth", "params": {"npts": 5}, "applied": None}]}
    project = Project(Folder("P", [Book("B", [Sheet("S", [Column("A", [1.0])])], meta=meta),
                                   Book("Plain", [Sheet("S", [Column("A", [1.0])])])]))
    path = tmp_path / "m.xyp"
    xypfile.save(project, path)
    books = xypfile.load(path).root.children
    assert books[0].meta == meta and books[1].meta == {}
    with zipfile.ZipFile(path) as zf:
        doc = json.loads(zf.read(xypfile.PROJECT_JSON))
    assert "meta" not in doc["root"]["children"][1]


@pytest.mark.parametrize("bad", [None, [], [1], "x", 3])
def test_book_meta_that_is_not_a_dict_loads_as_empty(tmp_path, bad):
    doc = {"format": "xyplane-project", "version": 1, "root": {
        "type": "folder", "id": "r", "name": "P", "children": [{
            "type": "book", "id": "b", "name": "B", "meta": bad, "sheets": []}]}}
    path = tmp_path / "bad.xyp"
    write_zip(path, doc)
    assert xypfile.load(path).root.children[0].meta == {}


def test_integer_input_becomes_float():
    col = Column("N", [1, 2, 3])
    assert col.is_numeric and col.values.dtype == np.float64


def test_unknown_role_rejected():
    with pytest.raises(ValueError):
        Column("A", [1.0], role="W")


def test_failed_save_keeps_old_file(tmp_path):
    path = tmp_path / "a.xyp"
    xypfile.save(make_project(), path)
    before = path.read_bytes()
    bad = Project(Folder("P", [Graph("G", {"bad": object()})]))
    with pytest.raises(TypeError):
        xypfile.save(bad, path)
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def write_zip(path, doc, members=None):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("project.json", json.dumps(doc))
        for name, data in (members or {}).items():
            zf.writestr(name, data)


def test_rejects_non_zip(tmp_path):
    path = tmp_path / "a.xyp"
    path.write_text("hello")
    with pytest.raises(xypfile.XypError):
        xypfile.load(path)


def test_rejects_newer_version(tmp_path):
    path = tmp_path / "a.xyp"
    write_zip(path, {"format": "xyplane-project", "version": 99, "root": {}})
    with pytest.raises(xypfile.XypError, match="version"):
        xypfile.load(path)


def test_rejects_pickled_column(tmp_path):
    buf = io.BytesIO()
    np.save(buf, np.array([object()], dtype=object), allow_pickle=True)
    doc = {"format": "xyplane-project", "version": 1, "root": {
        "type": "folder", "id": "r", "name": "P", "children": [{
            "type": "book", "id": "b", "name": "B", "sheets": [{
                "id": "s", "name": "S", "columns": [{
                    "id": "c", "name": "A", "long_name": "", "unit": "",
                    "role": "Y", "kind": "number"}]}]}]}}
    path = tmp_path / "a.xyp"
    write_zip(path, doc, {"data/c.npy": buf.getvalue()})
    with pytest.raises(xypfile.XypError):
        xypfile.load(path)


def test_loads_column_without_comments_and_formula(tmp_path):
    doc = {"format": "xyplane-project", "version": 1, "root": {
        "type": "folder", "id": "r", "name": "P", "children": [{
            "type": "book", "id": "b", "name": "B", "sheets": [{
                "id": "s", "name": "S", "columns": [{
                    "id": "c", "name": "A", "long_name": "", "unit": "",
                    "role": "Y", "kind": "text", "values": ["x"]}]}]}]}}
    path = tmp_path / "a.xyp"
    write_zip(path, doc)
    col = xypfile.load(path).root.children[0].sheets[0].columns[0]
    assert (col.comments, col.formula) == ("", "")


def test_rejects_damaged_json(tmp_path):
    path = tmp_path / "a.xyp"
    write_zip(path, {"format": "xyplane-project", "version": 1, "root": {"type": "folder"}})
    with pytest.raises(xypfile.XypError, match="damaged"):
        xypfile.load(path)


def test_graph_and_board_settings_keys_round_trip(tmp_path):
    record = {"id": "r1", "op": "fit.linear", "name": "Linear Fit 1", "inputs": {"x": "c1", "y": "c2"},
              "params": {"npts": 200}, "place": "columns", "sheet_name": None, "applied": None, "outputs": {}}
    graph = Graph("G", {"analyses": [record], "series": []})
    board = Board("B", {"cards": [graph.id], "free": {graph.id: [1.5, 2.5]},
                        "notes": [{"id": "n1", "text": "memo", "x": 1.0, "y": 2.0}],
                        "export": {"format": "pdf", "dpi": 600, "width_mm": 180.0, "panel_letters": True}})
    path = tmp_path / "keys.xyp"
    xypfile.save(Project(Folder("Project", [graph, board])), path)
    got_graph, got_board = xypfile.load(path).root.children
    assert got_graph.settings["analyses"] == [record]
    assert got_board.settings["free"] == {graph.id: [1.5, 2.5]}
    assert got_board.settings["notes"] == board.settings["notes"]
    assert got_board.settings["export"]["panel_letters"] is True


def test_sheet_origin_round_trip_and_old_files_have_none(tmp_path):
    origin = {"owner": "g1", "record": "r1"}
    project = Project(Folder("P", [Book("B", [Sheet("Plain", [Column("A", [1.0])]),
                                              Sheet("Result", [Column("A", [1.0])], origin=origin)])]))
    path = tmp_path / "o.xyp"
    xypfile.save(project, path)
    plain, result = xypfile.load(path).root.children[0].sheets
    assert plain.origin is None and result.origin == origin
    with zipfile.ZipFile(path) as zf:
        assert "origin" not in json.loads(zf.read(xypfile.PROJECT_JSON))["root"]["children"][0]["sheets"][0]
