import math

import numpy as np
import pytest

from xyplane.io import read_csv, read_excel, write_csv, write_excel
from xyplane.model import Book, Column, Sheet


def test_text_cells_in_numeric_column_are_counted(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("x,y,note\n1,1,a\n2,N/A,b\n3,<0.1,c\n4,4,d\n", encoding="utf-8")
    warnings = []
    sheet = read_csv(path, warnings=warnings).sheets[0]
    assert math.isnan(sheet.columns[1].values[1]) and sheet.columns[1].values[3] == 4.0
    assert warnings == ["Sheet1/y: 2 non-numeric cell(s) were read as empty."]
    assert read_csv(path).sheets[0].columns[1].is_numeric


def _write(path, text, encoding="utf-8"):
    path.write_bytes(text.encode(encoding))
    return path


def _first(book):
    assert isinstance(book, Book)
    return book.sheets[0]


def test_comma_with_name_row(tmp_path):
    book = read_csv(_write(tmp_path / "a.csv", "x,y\n1,2.5\n2,3.5\n"))
    sheet = _first(book)
    assert book.name == "a"
    assert [c.name for c in sheet.columns] == ["x", "y"]
    assert [c.role for c in sheet.columns] == ["X", "Y"]
    assert sheet.columns[1].values.tolist() == [2.5, 3.5]


@pytest.mark.parametrize("sep", [",", ";", "\t", "|"])
def test_separator_detection(tmp_path, sep):
    text = "\n".join(sep.join(r) for r in [["t", "v", "w"], ["1", "2", "3"], ["4", "5", "6"]])
    sheet = _first(read_csv(_write(tmp_path / "s.txt", text)))
    assert [c.name for c in sheet.columns] == ["t", "v", "w"]
    assert sheet.columns[2].values.tolist() == [3.0, 6.0]


def test_whitespace_separator(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "w.dat", "t  v\n1  2\n3   4\n")))
    assert [c.name for c in sheet.columns] == ["t", "v"]
    assert sheet.columns[1].values.tolist() == [2.0, 4.0]


def test_explicit_separator_and_skip(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "p.csv", "comment line\na;b\n1,5;2\n"), sep="semicolon", skip=1))
    assert [c.name for c in sheet.columns] == ["a", "b"]
    assert sheet.columns[1].values.tolist() == [2.0]
    assert sheet.columns[0].is_numeric is False


def test_no_header_gets_letter_names(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "n.csv", "1,2\n3,4\n")))
    assert [c.name for c in sheet.columns] == ["A", "B"]
    assert sheet.columns[0].values.tolist() == [1.0, 3.0]


def test_name_unit_long_name_rows(tmp_path):
    text = "t,T\ns,K\nTime,Temperature\n0,300\n1,310\n"
    sheet = _first(read_csv(_write(tmp_path / "h.csv", text)))
    t, temp = sheet.columns
    assert (t.name, t.unit, t.long_name) == ("t", "s", "Time")
    assert (temp.name, temp.unit, temp.long_name) == ("T", "K", "Temperature")
    assert temp.values.tolist() == [300.0, 310.0]


def test_explicit_header_count(tmp_path):
    text = "x,y\nm,s\n1,2\n"
    sheet = _first(read_csv(_write(tmp_path / "h.csv", text), header=1))
    assert len(sheet.columns[0].values) == 2
    assert np.isnan(sheet.columns[0].values[0])


def test_duplicate_and_empty_names(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "d.csv", "a,a,\n1,2,3\n")))
    assert [c.name for c in sheet.columns] == ["a", "a2", "C"]


def test_missing_values_and_text_column(tmp_path):
    text = "name,v\nfoo,1\n,\nbar,\n\nbaz,4\n"
    sheet = _first(read_csv(_write(tmp_path / "m.csv", text)))
    name, v = sheet.columns
    assert name.values.tolist() == ["foo", "bar", "baz"]
    assert name.role == "X"
    assert v.values[[0, 2]].tolist() == [1.0, 4.0] and math.isnan(v.values[1])
    sheet = _first(read_csv(_write(tmp_path / "m2.csv", "name,v\nfoo,1\n,2\nbar,3\n")))
    assert sheet.columns[0].values.tolist() == ["foo", "", "bar"]


def test_mostly_numeric_column_stays_numeric(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "q.csv", "v\n1\n2\nn/a\n")))
    values = sheet.columns[0].values
    assert values.dtype == np.float64 and math.isnan(values[2])


def test_second_column_text_is_label(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "l.csv", "x,tag\n1,a\n2,b\n")))
    assert sheet.columns[1].role == "Label"


def test_cp949_text(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "k.csv", "시간,재료\n1,강철\n", "cp949")))
    assert [c.name for c in sheet.columns] == ["시간", "재료"]
    assert sheet.columns[1].values.tolist() == ["강철"]


def test_quoted_separator(tmp_path):
    sheet = _first(read_csv(_write(tmp_path / "qq.csv", 'x,label\n1,"a,b"\n2,"c"\n')))
    assert sheet.columns[1].values.tolist() == ["a,b", "c"]


def test_unknown_option(tmp_path):
    with pytest.raises(TypeError):
        read_csv(_write(tmp_path / "a.csv", "x\n1\n"), bogus=1)


def test_empty_file(tmp_path):
    assert _first(read_csv(_write(tmp_path / "e.csv", ""))).columns == []


def _sample_sheet():
    return Sheet("Sheet1", [
        Column("t", np.array([0.0, 0.1, 1 / 3, 1e-12]), role="X", unit="s", long_name="Time"),
        Column("v", np.array([1.5, np.nan, -2.0, 1e30]), unit="V", long_name="Voltage"),
        Column("tag", np.array(["a", "", "c,d", "é"]), role="Label"),
    ])


def _same_values(a, b):
    assert [c.name for c in a.columns] == [c.name for c in b.columns]
    for ca, cb in zip(a.columns, b.columns):
        assert (ca.unit, ca.long_name) == (cb.unit, cb.long_name)
        assert ca.is_numeric == cb.is_numeric
        if ca.is_numeric:
            np.testing.assert_array_equal(ca.values, cb.values)
        else:
            assert ca.values.tolist() == cb.values.tolist()


def test_csv_round_trip(tmp_path):
    sheet = _sample_sheet()
    write_csv(sheet, tmp_path / "r.csv")
    _same_values(sheet, _first(read_csv(tmp_path / "r.csv")))


def test_csv_round_trip_without_units(tmp_path):
    sheet = Sheet("Sheet1", [Column("a", np.array([1.0, 2.0]), role="X"), Column("b", np.array([3.0, 4.0]))])
    write_csv(sheet, tmp_path / "r.csv")
    _same_values(sheet, _first(read_csv(tmp_path / "r.csv")))


def test_csv_round_trip_long_name_only(tmp_path):
    sheet = Sheet("Sheet1", [Column("a", np.array([1.0, 2.0]), role="X", long_name="Alpha")])
    write_csv(sheet, tmp_path / "r.csv")
    _same_values(sheet, _first(read_csv(tmp_path / "r.csv")))


def test_csv_round_trip_semicolon(tmp_path):
    sheet = _sample_sheet()
    write_csv(sheet, tmp_path / "r.csv", delimiter=";")
    _same_values(sheet, _first(read_csv(tmp_path / "r.csv")))


def test_csv_pads_short_columns(tmp_path):
    sheet = Sheet("S", [Column("a", np.array([1.0, 2.0, 3.0])), Column("b", np.array([4.0]))])
    write_csv(sheet, tmp_path / "p.csv")
    back = _first(read_csv(tmp_path / "p.csv"))
    assert back.columns[1].values[0] == 4.0 and np.isnan(back.columns[1].values[1:]).all()


def test_excel_round_trip_all_sheets(tmp_path):
    book = Book("b", [_sample_sheet(), Sheet("Second", [Column("z", np.array([7.0, 8.0]), role="X")])])
    book.sheets[0].name = "First"
    write_excel(book, tmp_path / "r.xlsx")
    back = read_excel(tmp_path / "r.xlsx")
    assert back.name == "r"
    assert [s.name for s in back.sheets] == ["First", "Second"]
    for a, b in zip(book.sheets, back.sheets):
        _same_values(a, b)


def test_excel_select_sheet(tmp_path):
    book = Book("b", [Sheet("One", [Column("a", np.array([1.0]))]), Sheet("Two", [Column("b", np.array([2.0]))])])
    write_excel(book, tmp_path / "s.xlsx")
    assert [s.name for s in read_excel(tmp_path / "s.xlsx", sheet="Two").sheets] == ["Two"]
    assert [s.name for s in read_excel(tmp_path / "s.xlsx", sheet=0).sheets] == ["One"]
    with pytest.raises(ValueError):
        read_excel(tmp_path / "s.xlsx", sheet="Nope")


def test_excel_sheet_name_is_made_valid(tmp_path):
    book = Book("b", [Sheet("a/b" + "x" * 40, [Column("a", np.array([1.0]))]), Sheet("a/b" + "x" * 40, [Column("a", np.array([2.0]))])])
    write_excel(book, tmp_path / "n.xlsx")
    names = [s.name for s in read_excel(tmp_path / "n.xlsx").sheets]
    assert len(names) == 2 and len(set(n.lower() for n in names)) == 2 and all(len(n) <= 31 for n in names)


def test_excel_reads_cells_written_by_hand(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    for row in [("x", "y"), ("m", "s"), (1, 2.5), (2, None), (3, "text")]:
        ws.append(row)
    wb.save(tmp_path / "h.xlsx")
    sheet = _first(read_excel(tmp_path / "h.xlsx"))
    assert sheet.name == "Data"
    assert [(c.name, c.unit) for c in sheet.columns] == [("x", "m"), ("y", "s")]
    assert sheet.columns[0].values.tolist() == [1.0, 2.0, 3.0]
    assert sheet.columns[1].values[0] == 2.5 and np.isnan(sheet.columns[1].values[1:]).all()


def test_preview_helpers_are_public():
    from xyplane.io import table

    text = "a;b\n1;2\n3;4\n"
    sep = table.detect_separator(text)
    rows = table.split_rows(text, sep)
    assert sep == ";" and rows == [["a", "b"], ["1", "2"], ["3", "4"]]
    assert table.detect_header(rows) == 1
