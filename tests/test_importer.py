import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication

from xyplane.model import Book, Folder, Graph
from xyplane.ui import importer, sheet
from xyplane.ui.mainwindow import MainWindow, iter_nodes

OPJU = Path(__file__).parent / "io" / "data" / "sample.opju"


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, monkeypatch):
    w = MainWindow()
    sheet.install(w)
    importer.install(w)
    w.errors = []
    monkeypatch.setattr(w, "show_error", lambda text, details="": w.errors.append((text, details)))
    monkeypatch.setattr(importer, "show_warnings", lambda *a: w.errors.append(("warnings", a[2])))
    w.show()
    yield w
    w.setWindowModified(False)
    w.close()


def books(window):
    return [n for n in iter_nodes(window.project.root) if isinstance(n, Book)]


def test_import_csv_adds_book_and_opens_it(window, tmp_path):
    path = tmp_path / "run.csv"
    path.write_text("x,y\nmm,MPa\n1,10\n2,20\n3,30\n", encoding="utf-8")
    book = importer.import_csv(window, path, header=2)
    assert book is books(window)[0] and book.name == "run"
    cols = book.sheets[0].columns
    assert [c.name for c in cols] == ["x", "y"] and cols[1].unit == "MPa"
    assert list(cols[1].values) == [10, 20, 30]
    assert window._tree_items[book.id].text(0) == "run"
    assert window.current_editor().book is book


def test_import_csv_options(window, tmp_path):
    path = tmp_path / "d.txt"
    path.write_text("junk line\n1;2\n3;4\n", encoding="utf-8")
    book = importer.import_csv(window, path, sep="semicolon", skip=1, header=0)
    assert [list(c.values) for c in book.sheets[0].columns] == [[1, 3], [2, 4]]


def test_import_excel_all_sheets(window, tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.title = "First"
    wb.active.append(["t", "v"])
    wb.active.append([1, 5])
    wb.active.append([2, 6])
    wb.create_sheet("Second").append(["a"])
    wb["Second"].append([9])
    path = tmp_path / "w.xlsx"
    wb.save(path)

    book = importer.import_excel(window, path)
    assert [s.name for s in book.sheets] == ["First", "Second"]
    assert list(book.sheets[0].columns[1].values) == [5, 6]
    only = importer.import_excel(window, path, ["Second"])
    assert [s.name for s in only.sheets] == ["Second"]


def test_excel_dialog_lists_sheets(qapp):
    dialog = importer.ExcelImportDialog("w.xlsx", ["A", "B"])
    assert dialog.chosen() == ["A", "B"]
    dialog.sheets.item(0).setCheckState(Qt.Unchecked)
    assert dialog.chosen() == ["B"]


@pytest.mark.skipif(not OPJU.exists(), reason="sample.opju is missing")
def test_import_opju_goes_into_new_folder(window):
    folder = importer.import_project(window, OPJU)
    assert isinstance(folder, Folder) and folder.name == "Imported - sample"
    assert folder in window.project.root.children
    assert any(isinstance(n, Book) for n in folder.children)
    assert all(isinstance(n, (Book, Graph, Folder)) for n in folder.children)
    assert window.current_editor() is not None
    assert not [e for e in window.errors if e[0] != "warnings"]


def test_import_is_one_undo_step(window, tmp_path):
    path = tmp_path / "u.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    book = importer.import_csv(window, path)
    assert window.undo_stack.count() == 1
    window.undo_stack.undo()
    assert books(window) == [] and book.id not in window._tree_items
    assert book.id not in window.open_items()
    window.undo_stack.redo()
    assert books(window) == [book] and book.id in window._tree_items


def test_export_needs_book_tab(window, tmp_path):
    assert not window.commands.get("file.export_csv").is_enabled()
    assert importer.export_csv(window, tmp_path / "x.csv") is False
    path = tmp_path / "in.csv"
    path.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    importer.import_csv(window, path)
    assert window.commands.get("file.export_csv").is_enabled()
    assert window.commands.get("file.export_excel").is_enabled()


def test_export_files(window, tmp_path):
    path = tmp_path / "in.csv"
    path.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    importer.import_csv(window, path)
    csv_out, xlsx_out = tmp_path / "out.csv", tmp_path / "out.xlsx"
    assert importer.export_csv(window, csv_out)
    assert importer.export_excel(window, xlsx_out)
    assert csv_out.read_text(encoding="utf-8-sig").splitlines() == ["a,b", "1.0,2.0", "3.0,4.0"]
    assert [s.name for s in importer.xyio.read_excel(xlsx_out).sheets] == ["Sheet1"]


def test_export_to_bad_path_reports(window, tmp_path):
    path = tmp_path / "in.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    importer.import_csv(window, path)
    assert importer.export_csv(window, tmp_path / "missing" / "o.csv") is False
    assert window.errors[-1][0] == "Could not export o.csv."


def test_bad_files_report_errors(window, tmp_path):
    bad_xlsx = tmp_path / "bad.xlsx"
    bad_xlsx.write_text("not a workbook", encoding="utf-8")
    bad_opju = tmp_path / "bad.opju"
    bad_opju.write_bytes(b"nothing useful here")
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")

    assert importer.import_excel(window, bad_xlsx) is None
    assert importer.import_project(window, bad_opju) is None
    assert importer.import_csv(window, empty) is None
    assert importer.import_csv(window, tmp_path / "none.csv") is None
    texts = [e[0] for e in window.errors]
    assert texts == ["Could not import bad.xlsx.", "Could not import bad.opju.",
                     "Could not import empty.csv.", "Could not import none.csv."]
    assert window.errors[1][1] == "Not an .opju project file"
    assert window.errors[2][1] == "The file contains no data."
    assert books(window) == [] and window.undo_stack.count() == 0


def test_handle_drop_by_extension(window, tmp_path):
    csv_path = tmp_path / "d.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    other = tmp_path / "pic.png"
    other.write_bytes(b"x")
    assert importer.handle_drop(window, [csv_path, other]) == 1
    assert [b.name for b in books(window)] == ["d"]
    assert "unsupported" in window.statusBar().currentMessage()


def test_drop_event_on_window(window, tmp_path, qapp):
    csv_path = tmp_path / "e.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(csv_path))])
    event = QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    drop_filter = window.findChild(importer.DropFilter)
    # QApplication.sendEvent does not route a hand-made QDropEvent to a widget, so call the filter itself.
    assert drop_filter.eventFilter(window, event)
    assert event.isAccepted()
    qapp.processEvents()
    assert [b.name for b in books(window)] == ["e"]


def test_menus_and_commands(window):
    file_menu = window.menu("File")
    subs = {a.text(): a.menu() for a in file_menu.actions() if a.menu()}
    assert list(subs) == ["Open Recent", "Import", "Export"]
    assert [a.text() for a in subs["Import"].actions()] == [
        "CSV/Text…", "Excel…", "Project archive (.opju)…"]
    assert [a.text() for a in subs["Export"].actions()] == ["Current sheet as CSV…", "Current book as Excel…"]
    assert window.acceptDrops()


def test_toolbar_import_picks_the_import_by_extension(window, monkeypatch):
    # New Book and Import sit together after Save, before Overview, and show for every tab.
    order = [cid for cid, _ in window._toolbar_specs if cid]
    assert order[:6] == ["file.new", "file.open", "file.save", "file.new_book", "file.import", "view.overview"]
    kinds = dict(window._toolbar_specs)
    assert kinds["file.new_book"] is None and kinds["file.import"] is None and kinds["view.overview"] is None
    assert window.commands.action("file.import").shortcut().toString() == "Ctrl+I"
    assert window.commands.action("file.new_book").shortcut().toString() == "Ctrl+B"
    calls = []
    for name in ("run_import_csv", "run_import_excel", "run_import_project"):
        monkeypatch.setattr(importer, name, lambda w, path, name=name: calls.append((name, Path(path).name)))
    for path in ("a.csv", "b.TXT", "c.xlsx", "d.opju"):
        importer.run_import(window, path)
    assert calls == [("run_import_csv", "a.csv"), ("run_import_csv", "b.TXT"), ("run_import_excel", "c.xlsx"),
                     ("run_import_project", "d.opju")]


def test_csv_dialog_preview_and_options(qapp, tmp_path):
    path = tmp_path / "p.csv"
    path.write_text("skip me\na;b\n1;2\n", encoding="utf-8")
    dialog = importer.CsvImportDialog(path)
    assert dialog.options() == {"sep": None, "header": None, "skip": 0, "encoding": None}
    assert preview_cells(dialog)[0] == ["skip me"]
    dialog.skip.setValue(1)
    dialog.separator.setCurrentIndex(3)
    assert preview_cells(dialog)[:2] == [["a", "b"], ["1", "2"]]
    assert dialog.options()["sep"] == "semicolon" and dialog.options()["skip"] == 1


def preview_cells(dialog):
    t = dialog.preview
    return [[t.item(i, j).text() for j in range(t.columnCount()) if t.item(i, j)] for i in range(t.rowCount())]


def test_csv_preview_follows_separator_header_and_skip(qapp, tmp_path):
    path = tmp_path / "p.txt"
    path.write_text("note\nx;y\nmm;MPa\n1,5;2\n3;4\n", encoding="utf-8")
    dialog = importer.CsvImportDialog(path)
    dialog.separator.setCurrentIndex(1)  # comma
    assert preview_cells(dialog)[3] == ["1", "5;2"]
    dialog.separator.setCurrentIndex(3)  # semicolon
    dialog.skip.setValue(1)
    assert preview_cells(dialog)[0] == ["x", "y"] and dialog.preview.columnCount() == 2
    dialog.header.setCurrentIndex(3)  # 2 header rows
    bold = [dialog.preview.item(i, 0).font().bold() for i in range(4)]
    assert bold == [True, True, False, False]
    dialog.header.setCurrentIndex(1)  # None
    assert not any(dialog.preview.item(i, 0).font().bold() for i in range(4))
    dialog.skip.setValue(4)
    assert preview_cells(dialog) == [["3", "4"]]


def test_import_csv_reports_warnings(window, tmp_path):
    path = tmp_path / "w.csv"
    path.write_text("a,b\n1,x\n2,3\n4,5\n", encoding="utf-8")
    book = importer.import_csv(window, path)
    assert book is not None
    assert window.errors[-1][0] == "warnings"
    assert any("non-numeric" in w for w in window.errors[-1][1])
    assert "1 warning(s)" in window.statusBar().currentMessage()
    clean = tmp_path / "c.csv"
    clean.write_text("a,b\n1,2\n", encoding="utf-8")
    count = len(window.errors)
    importer.import_csv(window, clean)
    assert len(window.errors) == count and "warning" not in window.statusBar().currentMessage()


def test_import_excel_reports_warnings(window, tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["t", "v"])
    for row in ([1, 1], [2, 2], [3, 3], [4, "bad"]):
        ws.append(row)
    path = tmp_path / "w.xlsx"
    wb.save(path)
    assert importer.import_excel(window, path) is not None
    assert window.errors[-1][0] == "warnings" and "non-numeric" in window.errors[-1][1][0]


def test_import_undo_uses_public_tree_api(window, tmp_path):
    path = tmp_path / "p.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    book = importer.import_csv(window, path)
    assert window._tree.currentItem() is window._tree_items[book.id]
    window.undo_stack.undo()
    assert window.current_editor() is None and not window.isWindowModified()


def test_preview_of_a_long_utf8_file_stays_utf8(qapp, tmp_path):
    body = "".join(f"{'한글'}{i},{i}\n" for i in range(9000)).encode("utf-8")
    for pad in range(3):
        raw = ("이름".rjust(len("이름") + pad, "x") + ",값\n").encode("utf-8") + body
        if raw[importer.PREVIEW_BYTES] & 0xC0 == 0x80:
            break
    # The 64 KB cut must fall inside a character, or the test proves nothing.
    assert len(raw) > importer.PREVIEW_BYTES and raw[importer.PREVIEW_BYTES] & 0xC0 == 0x80
    path = tmp_path / "long.csv"
    path.write_bytes(raw)
    cut = importer.read_preview_bytes(path)
    assert cut.endswith(b"\n") and len(cut) <= importer.PREVIEW_BYTES
    cut.decode("utf-8")
    dialog = importer.CsvImportDialog(path)
    cells = preview_cells(dialog)
    assert cells[0] == [("x" * pad) + "이름", "값"] and cells[1] == ["한글0", "0"]
