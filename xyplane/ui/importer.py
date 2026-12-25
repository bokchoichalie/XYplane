"""File > Import and File > Export: CSV, Excel and project-archive import, CSV and Excel export, file drops.

install(window) registers the commands and the drop handler. The import_* and export_* functions
work without dialogs, so scripts and tests call them directly.
"""

import logging
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QListWidget,
    QListWidgetItem, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)
from shiboken6 import isValid

from xyplane import io as xyio
from xyplane.io import table as xytable
from xyplane.model import Book, Folder
from xyplane.ui import theme
from xyplane.ui.background import Cancelled, run_with_progress
from xyplane.ui.commands import Command

log = logging.getLogger(__name__)

CSV_SUFFIXES = (".csv", ".txt", ".tsv", ".dat")
EXCEL_SUFFIXES = (".xlsx", ".xlsm")
OPJU_SUFFIX = ".opju"
XYP_SUFFIX = ".xyp"
CSV_FILTER = "Text data (*.csv *.txt *.tsv *.dat);;All files (*)"
EXCEL_FILTER = "Excel workbook (*.xlsx *.xlsm)"
OPJU_FILTER = "Project archive (*.opju)"

SEPARATOR_CHOICES = [("Auto", None), ("Comma", "comma"), ("Tab", "tab"), ("Semicolon", "semicolon"),
                     ("Space", "space"), ("Pipe", "pipe"), ("Any whitespace", "whitespace")]
HEADER_CHOICES = [("Auto", None), ("None", 0), ("1 row: name", 1), ("2 rows: name, unit", 2),
                  ("3 rows: name, unit, title", 3)]
ENCODING_CHOICES = [("Auto", None), ("UTF-8", "utf-8"), ("Korean (CP949)", "cp949"),
                    ("Western (Latin-1)", "latin-1"), ("UTF-16", "utf-16")]
PREVIEW_BYTES = 64 * 1024
PREVIEW_LINES = 12
PREVIEW_COLUMNS = 30


def _descendants(node):
    if isinstance(node, Folder):
        for child in node.children:
            yield child
            yield from _descendants(child)


def _fail(window, name, error):
    window.show_error(f"Could not import {name}.", str(error) or type(error).__name__)


# Import

def _import_book(window, path, reader, label):
    path = Path(path)
    warnings = []
    try:
        book = run_with_progress(window, f"Importing {path.name}…", reader, path, warnings)
        if not any(s.columns for s in book.sheets):
            raise ValueError("The file contains no data.")
    except Cancelled:
        window.status_message("Import cancelled")
        return None
    except Exception as e:
        log.info("import of %s failed: %s", path, e)
        _fail(window, path.name, e)
        return None
    window.push_add_nodes([book], label)
    window.open_item(book)
    rows = max((len(c.values) for s in book.sheets for c in s.columns), default=0)
    note = f" with {len(warnings)} warning(s)" if warnings else ""
    window.status_message(f"Imported {path.name}: {len(book.sheets)} sheet(s), up to {rows} rows{note}")
    if warnings:
        show_warnings(window, path.name, warnings)
    return book


def import_csv(window, path, **opts):
    """opts: sep, skip, header, encoding (see xyplane.io.read_csv). Returns the new Book, or None on error."""
    return _import_book(window, path, lambda p, w: xyio.read_csv(p, w, **opts), "Import CSV")


def import_excel(window, path, sheets=None):
    """sheets: None for every sheet, or a list of sheet names. Returns the new Book, or None on error."""
    return _import_book(window, path, lambda p, w: xyio.read_excel(p, sheet=sheets, warnings=w), "Import Excel")


def import_project(window, path):
    """Puts the books and graphs of an .opju file into a new folder. Returns the folder, or None on error."""
    path = Path(path)
    warnings = []
    try:
        project = run_with_progress(window, f"Importing {path.name}…", xyio.import_opju, path, warnings)
    except Cancelled:
        window.status_message("Import cancelled")
        return None
    except Exception as e:
        log.info("import of %s failed: %s", path, e)
        _fail(window, path.name, e)
        return None
    folder = Folder(f"Imported - {path.stem}", list(project.root.children))
    window.push_add_nodes([folder], "Import project archive")
    first = next((n for n in _descendants(folder) if isinstance(n, Book)), None)
    if first is not None:
        window.open_item(first)
    count = sum(1 for _ in _descendants(folder))
    note = f" with {len(warnings)} warning(s)" if warnings else ""
    window.status_message(f"Imported {path.name}: {count} item(s){note}")
    if warnings:
        show_warnings(window, path.name, warnings)
    return folder


def show_warnings(window, name, warnings):
    dialog = QDialog(window)
    dialog.setWindowTitle("Import warnings")
    dialog.setMinimumSize(420, 260)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(f"{name} was imported, but some parts were skipped or changed."))
    box = QListWidget()
    box.addItems(warnings)
    layout.addWidget(box, 1)
    buttons = QDialogButtonBox(QDialogButtonBox.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()


# Export

def _book_editor(window):
    editor = window.current_editor()
    return editor if getattr(editor, "editor_kind", None) == "book" else None


def export_csv(window, path=None, delimiter=None):
    """Writes the sheet of the current Book tab. Returns True when the file was written."""
    editor = _book_editor(window)
    if editor is None:
        return False
    if path is None:
        path, _ = QFileDialog.getSaveFileName(window, "Export sheet as CSV", _suggest(window, editor.book.name, ".csv"),
                                              "CSV (*.csv);;Tab-separated (*.tsv)")
        if not path:
            return False
    path = Path(path)
    if delimiter is None:
        delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    return _write(window, path, lambda: xyio.write_csv(editor.sheet, path, delimiter))


def export_excel(window, path=None):
    """Writes every sheet of the current Book tab. Returns True when the file was written."""
    editor = _book_editor(window)
    if editor is None:
        return False
    if path is None:
        path, _ = QFileDialog.getSaveFileName(window, "Export book as Excel", _suggest(window, editor.book.name, ".xlsx"),
                                              "Excel workbook (*.xlsx)")
        if not path:
            return False
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        path = path.with_suffix(".xlsx")
    return _write(window, path, lambda: xyio.write_excel(editor.book, path))


def _write(window, path, run):
    try:
        run()
    except Exception as e:
        log.info("export to %s failed: %s", path, e)
        window.show_error(f"Could not export {path.name}.", str(e) or type(e).__name__)
        return False
    window.status_message(f"Exported {path.name}")
    return True


def _start_dir(window):
    return str(window.project_path.parent) if window.project_path else str(Path.home())


def _suggest(window, name, suffix):
    return str(Path(_start_dir(window)) / f"{name}{suffix}")


# Dialogs

def read_preview_bytes(path):
    """The first PREVIEW_BYTES of a file, cut after the last line break. A cut inside a multi-byte character would
    make a valid UTF-8 file look like another encoding."""
    with open(path, "rb") as f:
        raw = f.read(PREVIEW_BYTES + 1)
    if len(raw) <= PREVIEW_BYTES:
        return raw
    raw = raw[:PREVIEW_BYTES]
    cut = raw.rfind(b"\n")
    if cut < 0:
        return raw
    # UTF-16 LE writes a line break as two bytes.
    return raw[:cut + 1 + (raw[:2] == b"\xff\xfe" and raw[cut + 1:cut + 2] == b"\x00")]


def _decode_preview(raw, encoding):
    for enc in ([encoding] if encoding else []) + ["utf-8-sig", "cp949", "latin-1"]:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return ""


def preview_rows(raw, encoding=None, sep=None, skip=0, header=None):
    """Return (rows, header_count): the first rows of the file as the import would split them."""
    text = _decode_preview(raw, encoding)
    text = "".join(text.splitlines(keepends=True)[max(0, skip):])
    if sep in (None, "", "auto"):
        sep = xytable.detect_separator(text)
    rows = xytable.split_rows(text, xytable.SEPARATORS.get(sep, sep))
    while rows and all(not c.strip() for c in rows[0]):
        rows.pop(0)
    if header in (None, ""):
        header = xytable.detect_header(rows)
    return rows[:PREVIEW_LINES], max(0, min(xytable.MAX_HEADER_ROWS, int(header)))


def _combo(choices):
    box = QComboBox()
    for text, value in choices:
        box.addItem(text, value)
    return box


class CsvImportDialog(QDialog):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import CSV/Text")
        self.setMinimumWidth(560)
        try:
            self._raw = read_preview_bytes(path)
        except OSError:
            self._raw = b""
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(Path(path).name))

        form = QFormLayout()
        self.separator = _combo(SEPARATOR_CHOICES)
        self.header = _combo(HEADER_CHOICES)
        self.skip = QSpinBox()
        self.skip.setRange(0, 10000)
        self.encoding = _combo(ENCODING_CHOICES)
        form.addRow("Separator", self.separator)
        form.addRow("Header rows", self.header)
        form.addRow("Skip rows", self.skip)
        form.addRow("Encoding", self.encoding)
        layout.addLayout(form)

        layout.addWidget(QLabel("Preview"))
        self.preview = QTableWidget()
        self.preview.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preview.setSelectionMode(QAbstractItemView.NoSelection)
        self.preview.setFont(QFont(["Consolas", "Menlo"], 10))
        self.preview.verticalHeader().setDefaultSectionSize(22)
        self.preview.setFixedHeight(PREVIEW_LINES * 22 + 30)
        layout.addWidget(self.preview)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Import")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.skip.valueChanged.connect(self._update_preview)
        for widget in (self.separator, self.header, self.encoding):
            widget.currentIndexChanged.connect(self._update_preview)
        self._update_preview()

    def options(self):
        return {"sep": self.separator.currentData(), "header": self.header.currentData(),
                "skip": self.skip.value(), "encoding": self.encoding.currentData()}

    def _update_preview(self, *_):
        rows, header = preview_rows(self._raw, self.encoding.currentData(), self.separator.currentData(),
                                    self.skip.value(), self.header.currentData())
        width = min(max((len(r) for r in rows), default=0), PREVIEW_COLUMNS)
        self.preview.clear()
        self.preview.setRowCount(len(rows))
        self.preview.setColumnCount(width)
        self.preview.setHorizontalHeaderLabels([str(j + 1) for j in range(width)])
        for i, row in enumerate(rows):
            for j, text in enumerate(row[:width]):
                item = QTableWidgetItem(text)
                if i < header:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setBackground(QColor(theme.ACCENT_BG))
                self.preview.setItem(i, j, item)


class ExcelImportDialog(QDialog):
    def __init__(self, path, sheet_names, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Excel")
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"{Path(path).name}: choose the sheets to import."))
        self.sheets = QListWidget()
        for name in sheet_names:
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.sheets.addItem(item)
        self.sheets.itemChanged.connect(self._update_ok)
        layout.addWidget(self.sheets)
        self._buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._buttons.button(QDialogButtonBox.Ok).setText("Import")
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

    def chosen(self):
        return [self.sheets.item(i).text() for i in range(self.sheets.count())
                if self.sheets.item(i).checkState() == Qt.Checked]

    def _update_ok(self, *_):
        self._buttons.button(QDialogButtonBox.Ok).setEnabled(bool(self.chosen()))


def _pick_file(window, title, file_filter):
    path, _ = QFileDialog.getOpenFileName(window, title, _start_dir(window), file_filter)
    return path or None


def run_import_csv(window, path=None):
    path = path or _pick_file(window, "Import CSV/Text", CSV_FILTER)
    if not path:
        return None
    dialog = CsvImportDialog(path, window)
    if dialog.exec() != QDialog.Accepted:
        return None
    return import_csv(window, path, **dialog.options())


def run_import_excel(window, path=None):
    path = path or _pick_file(window, "Import Excel", EXCEL_FILTER)
    if not path:
        return None
    try:
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True)
        try:
            names = list(wb.sheetnames)
        finally:
            wb.close()
    except Exception as e:
        _fail(window, Path(path).name, e)
        return None
    dialog = ExcelImportDialog(path, names, window)
    if dialog.exec() != QDialog.Accepted:
        return None
    chosen = dialog.chosen()
    return import_excel(window, path, None if len(chosen) == len(names) else chosen)


def run_import_project(window, path=None):
    path = path or _pick_file(window, "Import project archive", OPJU_FILTER)
    return import_project(window, path) if path else None


ANY_FILTER = ("Data files (" + " ".join(f"*{s}" for s in (*CSV_SUFFIXES, *EXCEL_SUFFIXES, OPJU_SUFFIX)) + ");;"
              + ";;".join((CSV_FILTER.split(";;")[0], EXCEL_FILTER, OPJU_FILTER)))


def run_import(window, path=None):
    """The toolbar Import: one file dialog for every kind; the extension picks the import and its dialog."""
    path = path or _pick_file(window, "Import", ANY_FILTER)
    if not path:
        return None
    suffix = Path(path).suffix.lower()
    if suffix in EXCEL_SUFFIXES:
        return run_import_excel(window, path)
    if suffix == OPJU_SUFFIX:
        return run_import_project(window, path)
    return run_import_csv(window, path)


# Drop

def handle_drop(window, paths):
    """Imports dropped files by extension, without dialogs. Returns the number of files handled."""
    handled = 0
    for path in map(Path, paths):
        suffix = path.suffix.lower()
        if suffix in CSV_SUFFIXES:
            result = import_csv(window, path)
        elif suffix in EXCEL_SUFFIXES:
            result = import_excel(window, path)
        elif suffix == OPJU_SUFFIX:
            result = import_project(window, path)
        elif suffix == XYP_SUFFIX:
            result = window.open_project(path)
        else:
            window.status_message(f"Cannot import {path.name}: unsupported file type.")
            continue
        handled += result is not None and result is not False
    return handled


def _dropped_paths(mime):
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]


def _supported(path):
    return Path(path).suffix.lower() in CSV_SUFFIXES + EXCEL_SUFFIXES + (OPJU_SUFFIX, XYP_SUFFIX)


class DropFilter(QObject):
    def __init__(self, window):
        super().__init__(window)
        self._window = window

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self._window and kind in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            paths = _dropped_paths(event.mimeData()) if event.mimeData().hasUrls() else []
            if not any(_supported(p) for p in paths):
                return False
            event.acceptProposedAction()
            if kind == QEvent.Drop:
                # Import after the drop returns: an error box would otherwise block the drag source.
                QTimer.singleShot(0, lambda: isValid(self._window) and handle_drop(self._window, paths))
            return True
        return False


# Install

def install(window):
    """Register the Import and Export commands and the file-drop handler on `window`."""
    def book_open():
        return _book_editor(window) is not None

    r = window.commands.register
    r(Command("file.import", "Import…", "Import", "Ctrl+I", "Import a CSV, text, Excel or .opju file",
              lambda: run_import(window)))
    r(Command("file.import_csv", "CSV/Text…", "Import", "", "Import a CSV or text file as a book",
              lambda: run_import_csv(window)))
    r(Command("file.import_excel", "Excel…", "Import", "", "Import the sheets of an Excel file as a book",
              lambda: run_import_excel(window)))
    r(Command("file.import_project", "Project archive (.opju)…", "Import", "",
              "Import the books and graphs of an .opju file into a new folder", lambda: run_import_project(window)))
    r(Command("file.export_csv", "Current sheet as CSV…", "Export_Data", "",
              "Save the current sheet as a CSV file", lambda: export_csv(window), book_open))
    r(Command("file.export_excel", "Current book as Excel…", "Export_Data", "",
              "Save every sheet of the current book as an Excel file", lambda: export_excel(window), book_open))

    file_menu = window.menu("File")
    before = window.commands.action("file.settings")
    for title, ids in (("Import", ("file.import_csv", "file.import_excel", "file.import_project")),
                       ("Export", ("file.export_csv", "file.export_excel"))):
        sub = file_menu.addMenu(title)
        for command_id in ids:
            sub.addAction(window.commands.action(command_id))
        file_menu.removeAction(sub.menuAction())
        file_menu.insertMenu(before, sub)
    file_menu.insertSeparator(before)

    # Getting data in is the most common first step, so Import is on the toolbar for every tab, after New Book.
    window.add_to_toolbar("file.import", after="file.new_book")

    window.setAcceptDrops(True)
    window.installEventFilter(DropFilter(window))
