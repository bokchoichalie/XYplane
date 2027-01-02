"""XYplane without a window: build books and graphs, save projects and draw graph images from code.

Qt objects belong to the thread that made them, and a QApplication has one GUI thread. Call every Session method
from the thread that made the Session; code that runs under asyncio must route calls to one worker thread.
"""

import argparse
import copy
import dataclasses
import inspect
import itertools
import math
import numbers
import os
import runpy
import sys
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QProgressDialog
from shiboken6 import isValid

from xyplane import filelock, prefs, recovery, xypfile
from xyplane.io import table
from xyplane.model import (
    ROLES, Board, Book, Column, Folder, Graph, Note, Project, Sheet, keep_items_in_folders, x_for,
)
from xyplane.plot import formatting
from xyplane.plot import layout as plot_layout
from xyplane.plot import settings as st

BACKGROUND_FLAG = "--background"
DATA_SUFFIXES = (".csv", ".txt", ".tsv", ".dat", ".xlsx", ".xlsm", ".opju")
TABLE_SUFFIXES = (".csv", ".tsv", ".txt", ".xlsx")
EXPORT_SUFFIXES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg", ".pdf")
MAX_DPI = 1200
# The rows of an analysis table that run_analysis returns. read_data gives the others.
TABLE_ROWS = 100
# The series kinds whose symbols or lines a third column can color.
_COLOR_KINDS = ("scatter", "line+symbol", "line_series")
# What each kind of analysis input accepts, for list_analyses.
_INPUT_TEXT = {"x": "one numeric column (null: row numbers)", "opt": "one numeric column, or none",
               "num": "one numeric column", "any": "one column, numbers or text", "nums": "one or more numeric columns"}


class HeadlessError(Exception):
    """A problem the caller can fix: a wrong name, a missing file, a locked project. The text is short English."""


_app = None
_user_env = {}


def force_offscreen():
    """Select the offscreen platform even when the user's environment names another one. Returns the user's
    original values ({name: value or None}), which a GUI process started from here must get back."""
    for name in ("QT_QPA_PLATFORM", "QT_QPA_FONTDIR"):
        _user_env.setdefault(name, os.environ.get(name))
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    # Without a font folder the offscreen platform finds no fonts on Windows, so text would measure wrong.
    if not os.environ.get("QT_QPA_FONTDIR"):
        os.environ["QT_QPA_FONTDIR"] = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    return dict(_user_env)


def ensure_app():
    """The QApplication, made on first use. The offscreen platform draws nothing on screen and needs no display."""
    global _app
    app = QApplication.instance()
    if app is None:
        force_offscreen()
        app = QApplication(sys.argv[:1])
    _app = app
    return app


def _iter_nodes(folder):
    for child in folder.children:
        yield child
        if isinstance(child, Folder):
            yield from _iter_nodes(child)


def _new_project():
    return Project(Folder("Project", [Folder("Folder 1")]))


def _numbers_or_text(name, raw):
    if isinstance(raw, (str, bytes)) or not hasattr(raw, "__iter__"):
        raise HeadlessError(f"Column '{name}' must be a list of values.")
    items = list(raw)
    if all(v is None or isinstance(v, numbers.Real) for v in items):
        return np.array([np.nan if v is None else float(v) for v in items], dtype=np.float64)
    return np.array(["" if v is None else str(v) for v in items], dtype=str)


def _names(given):
    """A column argument (a name, a list of names or None) as a list."""
    if given is None:
        return []
    return [given] if isinstance(given, str) else list(given)


def _native(value):
    """`value` without numpy types: a project is saved as JSON, and a script often passes numpy numbers."""
    if isinstance(value, (np.generic, np.ndarray)):
        return value.tolist()
    if isinstance(value, dict):
        return {key: _native(v) for key, v in value.items()}
    return [_native(v) for v in value] if isinstance(value, (list, tuple)) else value


def _json_values(values):
    """Column values as JSON values. An empty cell is None, and an infinite number is the text "inf" or "-inf"."""
    if values.dtype != np.float64:
        return [str(v) for v in values]
    return [v if math.isfinite(v) else None if math.isnan(v) else str(v) for v in values.tolist()]


def _by_column(label, given, names):
    """`given` as {column name: value}. A list pairs with the columns in order."""
    if given is None:
        return {}
    if isinstance(given, dict):
        unknown = [k for k in given if k not in names]
        if unknown:
            raise HeadlessError(f"{label} names an unknown column '{unknown[0]}'. Columns: {', '.join(names)}.")
        return dict(given)
    given = list(given)
    if len(given) > len(names):
        raise HeadlessError(f"{label} has {len(given)} entries for {len(names)} columns.")
    return dict(zip(names, given))


class Session:
    """One project in memory, with no window.

    `Session(path)` opens a `.xyp` file and holds its lock until `close()`. `Session()` starts an empty project.
    Methods take and return JSON values: ids and names are strings, data are lists of numbers.
    A book or graph is named by its id or, when the name is unique, by its name.
    Single-threaded: see the module docstring.
    """

    def __init__(self, path=None):
        ensure_app()
        self._session_id = recovery.new_session_id()
        self._window = None
        self._closed = False
        self.path = None
        self.import_warnings = []
        if path is None:
            self.project = _new_project()
            return
        path = Path(path)
        if not path.is_file():
            raise HeadlessError(f"File not found: {path}")
        if filelock.acquire(path, self._session_id) is not None:
            raise HeadlessError(f"{path.name} is open in another XYplane window.")
        try:
            project, _repairs = xypfile.load_with_report(path)
            self.project = keep_items_in_folders(project)
        except (xypfile.XypError, OSError) as e:
            filelock.release(path, self._session_id)
            raise HeadlessError(f"Could not open {path.name}: {e}") from e
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def close(self):
        """Release the project lock and drop the hidden window. Safe to call twice."""
        if self._closed:
            return
        self._closed = True
        if self._window is not None:
            # A window that is marked modified asks the user before it closes.
            self._window.setWindowModified(False)
            self._window.close()
            self._window.deleteLater()
            self._window = None
            # No event loop runs here, so nothing else would ever carry out the deletion.
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        if self.path is not None:
            filelock.release(self.path, self._session_id)

    # Lookup

    def _find(self, cls, ref, label):
        nodes = [n for n in _iter_nodes(self.project.root) if isinstance(n, cls)]
        for node in nodes:
            if node.id == ref:
                return node
        named = [n for n in nodes if n.name == ref]
        if len(named) == 1:
            return named[0]
        if len(named) > 1:
            raise HeadlessError(f"{len(named)} {label}s are named '{ref}'. Use an id.")
        have = ", ".join(f"{n.name} ({n.id})" for n in nodes) or "none"
        raise HeadlessError(f"No {label} '{ref}'. Available {label}s: {have}.")

    def _parent(self, node):
        stack = [self.project.root]
        while stack:
            folder = stack.pop()
            for child in folder.children:
                if child is node:
                    return folder
                if isinstance(child, Folder):
                    stack.append(child)
        return self.project.root

    def _target_folder(self):
        # Items sit in a folder under the project, never loose in the root.
        root = self.project.root
        folder = next((c for c in root.children if isinstance(c, Folder)), None)
        if folder is None:
            folder = Folder(self._next_name("Folder"))
            root.children.append(folder)
        return folder

    def _next_name(self, label):
        used = {n.name for n in _iter_nodes(self.project.root)}
        number = 1
        while f"{label} {number}" in used:
            number += 1
        return f"{label} {number}"

    @staticmethod
    def _sheet(book, name):
        if name is None:
            if not book.sheets:
                raise HeadlessError(f"Book '{book.name}' has no sheet.")
            return book.sheets[0]
        for sheet in book.sheets:
            if sheet.name == name:
                return sheet
        have = ", ".join(s.name for s in book.sheets)
        raise HeadlessError(f"No sheet '{name}' in book '{book.name}'. Sheets: {have}.")

    @staticmethod
    def _column(book, sheet, name):
        for col in sheet.columns:
            if name in (col.name, col.id):
                return col
        have = ", ".join(c.name for c in sheet.columns) or "none"
        raise HeadlessError(f"No column '{name}' in sheet '{sheet.name}' of book '{book.name}'. Columns: {have}.")

    def _item(self, ref):
        return self._find((Book, Graph, Board, Note, Folder), ref, "item")

    def _changed(self, *nodes):
        """Bring the hidden window in line after an edit that did not go through it."""
        window = self._window
        if window is None:
            return
        from xyplane.ui.graph import hub_for
        from xyplane.ui.sheet import refresh_book_editors

        # Its Undo steps hold the values from before this edit, and an Undo would bring them back.
        window.undo_stack.clear()
        window.refresh_tree()
        for node in nodes:
            if isinstance(node, Graph):
                hub_for(window).graph_changed.emit(node)
            elif isinstance(node, Book):
                refresh_book_editors(window, node)

    def _add_node(self, node, folder):
        folder.children.append(node)
        self._changed()
        return node.id

    # Inspect

    def summary(self):
        """The items of the project in tree order: books (sheets, columns with unit, role and length), graphs
        (kind and series), boards, notes and folders. An item that has analyses lists them."""
        out = {"path": str(self.path) if self.path else None, "books": [], "graphs": []}
        for node in _iter_nodes(self.project.root):
            info = {"id": node.id, "name": node.name}
            records = []
            if isinstance(node, Book):
                records = node.meta.get("analyses", [])
                info["sheets"] = [
                    {"name": s.name, "columns": [
                        {"name": c.name, "unit": c.unit, "role": c.role, "length": int(len(c.values))}
                        for c in s.columns]} for s in node.sheets]
            elif isinstance(node, Graph):
                records = node.settings.get("analyses", [])
                kind = formatting.graph_kind(node.settings)
                if kind is not None:
                    info["kind"] = kind
                info["series"] = [{"book": s.get("book", ""), "sheet": s.get("sheet", ""), "x": s.get("x", ""),
                                   "y": s.get("y", ""), "kind": s.get("kind", "")}
                                  for s in node.settings.get("series", []) if isinstance(s, dict)]
            elif isinstance(node, Board):
                info["graphs"] = list(node.settings.get("graphs") or [])
            if records:
                info["analyses"] = [{"name": r.get("name", ""), "analysis": r.get("op", ""),
                                     **({"error": r["error"].get("message", "")} if r.get("error") else {})}
                                    for r in records]
            key = next(k for cls, k in ((Book, "books"), (Graph, "graphs"), (Board, "boards"), (Note, "notes"),
                                        (Folder, "folders")) if isinstance(node, cls))
            out.setdefault(key, []).append(info)
        return out

    @staticmethod
    def plot_kinds():
        """The graph kinds `plot` accepts: kind, label, category, the columns it needs, and its options with the
        default and the allowed values. A kind of series has no options here: it takes the series keys of
        `set_format`."""
        out = []
        for kind, tile in _kind_tiles().items():
            info = {"kind": kind, "label": tile.label, "category": tile.category, "needs": _needs(tile)}
            options = formatting.option_summary(kind)
            if options:
                info["options"] = options
            out.append(info)
        return out

    def commands(self):
        """The ids of the commands `run` accepts."""
        return sorted(c.id for c in self._main_window().commands)

    # Data

    @staticmethod
    def _make_columns(columns, units, roles):
        if not isinstance(columns, dict) or not columns:
            raise HeadlessError("columns must be a non-empty {column name: list of values}.")
        names = list(columns)
        unit_of = _by_column("units", units, names)
        role_of = {n: ("X" if i == 0 else "Y") for i, n in enumerate(names)}
        role_of.update(_by_column("roles", roles, names))
        cols = []
        for n in names:
            if role_of[n] not in ROLES:
                raise HeadlessError(f"Unknown role '{role_of[n]}' for column '{n}'. Roles: {', '.join(ROLES)}.")
            cols.append(Column(str(n), _numbers_or_text(n, columns[n]), unit=str(unit_of.get(n) or ""),
                               role=role_of[n]))
        return cols

    def add_book(self, name, columns, units=None, roles=None):
        """Add a book with one sheet. `columns` is {column name: list of numbers} in sheet order (None is a
        blank cell; a list with text is kept as text). `units` and `roles` are {column name: value} or lists
        in column order. The first column is X and the others are Y unless `roles` says otherwise
        (X, Y, Z, YErr, Label). Returns the book id."""
        cols = self._make_columns(columns, units, roles)
        return self._add_node(Book(str(name) if name else self._next_name("Book"), [Sheet("Sheet1", cols)]),
                              self._target_folder())

    def import_file(self, path, name=None, sheets=None, separator=None, skip=0, header=None, encoding=None):
        """Import a CSV, TXT, TSV, DAT or Excel file as a new book, or a project archive (.opju) as a new folder.
        Returns the id of the book or the folder. Notes about cells that were read as empty are kept in
        `import_warnings`.

        `sheets` names the Excel sheets to read (default: all). `skip` drops lines at the top, and `header` is the
        number of header rows, 0 to 3: name, unit, long name (default: automatic). `separator` (comma, tab,
        semicolon, space, pipe, whitespace, or one character) and `encoding` are for text files."""
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix not in DATA_SUFFIXES:
            raise HeadlessError(f"Unsupported file type '{suffix}'. Use {', '.join(DATA_SUFFIXES)}.")
        if not path.is_file():
            raise HeadlessError(f"File not found: {path}")
        warnings = []
        try:
            if suffix == ".opju":
                from xyplane.io import import_opju

                node = Folder(str(name) if name else f"Imported - {path.stem}",
                              list(import_opju(path, warnings).root.children))
                empty = not node.children
            else:
                if suffix in table.EXCEL_SUFFIXES:
                    node = table.read_excel(path, sheet=sheets, warnings=warnings, skip=skip, header=header)
                else:
                    node = table.read_csv(path, warnings, sep=separator, skip=skip, header=header, encoding=encoding)
                node.name = str(name) if name else node.name
                empty = not any(s.columns for s in node.sheets)
        except Exception as e:
            raise HeadlessError(f"Could not read {path.name}: {str(e) or type(e).__name__}") from e
        if empty:
            raise HeadlessError(f"{path.name} contains no data.")
        self.import_warnings = warnings
        return self._add_node(node, self.project.root if suffix == ".opju" else self._target_folder())

    def read_data(self, book, sheet=None, columns=None, start=0, count=None):
        """The values of a sheet from row `start` (the first row is 0), `count` rows or all. `columns` names the
        columns (default: all). Returns {"sheet", "rows": the length of the sheet, "columns": [...]}, each column
        with its values, unit, role, title, legend and formula. An empty cell is None."""
        book = self._find(Book, book, "book")
        sheet = self._sheet(book, sheet)
        cols = [self._column(book, sheet, n) for n in _names(columns)] or sheet.columns
        if start < 0 or (count is not None and count < 0):
            raise HeadlessError("start and count must not be negative.")
        end = None if count is None else start + count
        return {"sheet": sheet.name, "rows": max((len(c.values) for c in sheet.columns), default=0), "columns": [
            {"name": c.name, "unit": c.unit, "role": c.role, "title": c.long_name, "legend": c.comments,
             "formula": c.formula, "values": _json_values(c.values[start:end])} for c in cols]}

    def _edit_book(self, book, change):
        """Run change(), calculate the formulas, and update the analyses that read the book. A failure puts the
        book back. Returns {column name: error} of the formulas."""
        from xyplane.formula import recalculate
        from xyplane.ui.sheet import restore_book, snapshot_book

        def formulas():
            names = {c.id: c.name for s in book.sheets for c in s.columns}
            return {names[cid]: text for s in book.sheets for cid, text in recalculate(s).items()}

        before = snapshot_book(book)
        try:
            change()
            errors = formulas()
        except Exception:
            restore_book(book, before)
            raise
        if any((n.meta if isinstance(n, Book) else n.settings).get("analyses")
               for n in _iter_nodes(self.project.root) if isinstance(n, (Book, Graph))):
            window = self._main_window()
            self._guarded(lambda: window.data_edited(book), "The update of the analyses")
            # A formula can read a result column that has just changed.
            errors = formulas()
        self._changed(book, *(n for n in _iter_nodes(self.project.root) if isinstance(n, Graph)))
        return errors

    def set_column(self, book, column, sheet=None, values=None, formula=None, name=None, unit=None, role=None,
                   title=None, legend=None, decimals=None, convert=False):
        """Change a column, or add it when the sheet has no such column and `values` or `formula` is given.

        `values` is a list. `formula` calculates the column from others, for example "col(A) * 2" or "A / B"; an
        empty text removes the formula and keeps the values. `name` renames the column. `role` is X, Y, Z, YErr or
        Label. `title` is the text for an axis, and `legend` the text for the legend. `decimals` is 0 to 15, or -1
        for automatic. `unit` replaces the unit; with `convert` True the values change with it, between units of
        the same quantity. An argument left as None stays as it is. Returns {"column", "added", "formula_errors"}."""
        from xyplane.formula import FormulaError, evaluate
        from xyplane.units import UNITS, conversion

        book = self._find(Book, book, "book")
        sheet = self._sheet(book, sheet)
        if values is not None and formula:
            raise HeadlessError("Give values or a formula, not both.")
        col = next((c for c in sheet.columns if column in (c.name, c.id)), None)
        added = col is None and (values is not None or bool(formula))
        if col is None:
            col = Column(str(column)) if added else self._column(book, sheet, column)
        if name is not None:
            name = str(name).strip()
            if not name or any(c is not col and c.name == name for c in sheet.columns):
                raise HeadlessError("Column names must be unique and not empty.")
        if role is not None and role not in ROLES:
            raise HeadlessError(f"Unknown role '{role}'. Roles: {', '.join(ROLES)}.")
        if decimals is not None and decimals not in range(-1, 16):
            raise HeadlessError("decimals must be a whole number from -1 to 15.")
        data = None if values is None else _numbers_or_text(column, values)
        if formula:
            formula = str(formula).strip().removeprefix("=").strip()
            try:
                evaluate(formula, sheet, target=col)
            except FormulaError as e:
                raise HeadlessError(f"Formula error: {e}.") from e
        factor = None
        if convert:
            source, target = UNITS.get(col.unit), UNITS.get(unit)
            if source is None or target is None or source.group != target.group:
                raise HeadlessError(f"Cannot convert '{col.unit}' to '{unit}'. Units: {', '.join(UNITS)}.")
            if data is not None or formula or not col.is_numeric:
                raise HeadlessError("convert works on the numbers that the column has now.")
            factor = conversion(source, target)

        def change():
            if added:
                sheet.columns.append(col)
            if data is not None:
                col.values, col.formula = data, ""
            if formula is not None:
                col.formula = formula
            if factor is not None:
                scale, shift = factor
                if col.formula:
                    col.formula = f"({col.formula}) * {scale!r} + ({shift!r})"
                else:
                    col.values = col.values * scale + shift
            for key, value in (("name", name), ("unit", unit), ("role", role), ("long_name", title),
                               ("comments", legend)):
                if value is not None:
                    setattr(col, key, str(value))
            if decimals is not None:
                col.decimals = None if decimals < 0 else int(decimals)

        errors = self._edit_book(book, change)
        return {"column": col.name, "added": added, "formula_errors": errors}

    def _refuse_used(self, columns, what, force):
        """Stop a deletion that would take data from a graph, unless `force` is True."""
        from xyplane.ui.mainwindow import graphs_using_book

        graphs = [] if force else graphs_using_book(self.project, Book("\0", [Sheet("", list(columns))]))
        if graphs:
            raise HeadlessError(f"These graphs read data from {what}: {', '.join(g.name for g in graphs)}. "
                                "Pass force=True to delete it.")

    def delete_columns(self, book, columns, sheet=None, force=False):
        """Delete columns of a sheet. Columns that a graph reads need `force=True`."""
        book = self._find(Book, book, "book")
        sheet = self._sheet(book, sheet)
        gone = [self._column(book, sheet, n) for n in _names(columns)]
        self._refuse_used(gone, "these columns", force)
        ids = {c.id for c in gone}
        self._edit_book(book, lambda: sheet.columns.__setitem__(
            slice(None), [c for c in sheet.columns if c.id not in ids]))

    def edit_rows(self, book, insert_at=None, count=1, delete=None, sheet=None):
        """Insert `count` empty rows before row `insert_at`, or delete the rows in the list `delete`. The first
        row is 0."""
        from xyplane.ui.sheet import _pad

        book = self._find(Book, book, "book")
        sheet = self._sheet(book, sheet)
        rows = max((len(c.values) for c in sheet.columns), default=0)
        if (insert_at is None) == (delete is None):
            raise HeadlessError("Give insert_at or delete.")
        asked = _native([insert_at] if delete is None else list(delete))
        if not all(isinstance(r, int) and 0 <= r <= rows - (delete is not None) for r in asked) or count < 1:
            raise HeadlessError(f"Row numbers must be whole numbers from 0; the sheet has {rows} rows.")

        def change():
            for c in sheet.columns:
                if delete is None:
                    c.values = np.insert(_pad(c.values, rows), [insert_at] * count, np.nan if c.is_numeric else "")
                else:
                    c.values = np.delete(c.values, sorted({r for r in asked if r < len(c.values)}))

        self._edit_book(book, change)

    def add_sheet(self, book, columns, name=None, units=None, roles=None):
        """Add a sheet to a book. The columns are given as in `add_book`. Returns the sheet name."""
        book = self._find(Book, book, "book")
        used = {s.name for s in book.sheets}
        name = str(name) if name else next(n for n in (f"Sheet{i}" for i in itertools.count(len(used) + 1))
                                           if n not in used)
        if name in used:
            raise HeadlessError(f"The book already has a sheet named {name}.")
        sheet = Sheet(name, self._make_columns(columns, units, roles))
        self._edit_book(book, lambda: book.sheets.append(sheet))
        return name

    def add_center_points(self, book, count=1):
        """Add center-point runs to a design table that an analysis of the DOE group made. Returns the number of
        runs."""
        return self._edit_design(book, lambda ops, window, node: ops.add_center_points(window, node, count))

    def randomize_runs(self, book, seed=None):
        """Give the runs of a design table a random order; the same `seed` gives the same order."""
        self._edit_design(book, lambda ops, window, node: ops.randomize_run_order(window, node, seed))

    def _edit_design(self, book, edit):
        from xyplane.ui import doe_ops

        book = self._find(Book, book, "book")
        if not book.meta.get("doe"):
            raise HeadlessError(f"Book '{book.name}' is not a design table. Make one with a doe analysis.")
        window = self._main_window()
        return self._guarded(lambda: edit(doe_ops, window, book), "The change of the design")

    # Project tree

    def add_folder(self, name=None, parent=None):
        """Add a folder to the project, or into the folder `parent`. Returns the folder id."""
        parent = self.project.root if parent is None else self._find(Folder, parent, "folder")
        return self._add_node(Folder(str(name) if name else self._next_name("Folder")), parent)

    def add_note(self, text, name=None):
        """Add a note with plain text. Returns the note id."""
        return self._add_node(Note(str(name) if name else self._next_name("Note"), str(text)), self._target_folder())

    def read_note(self, note):
        """The text of a note."""
        return self._find(Note, note, "note").text

    def set_note(self, note, text):
        """Replace the text of a note."""
        note = self._find(Note, note, "note")
        self._close_tabs(note)
        note.text = str(text)
        self._changed()

    def _close_tabs(self, node):
        # An open tab writes its own copy back to the item, so it goes before the item changes.
        if self._window is not None:
            self._window.close_item(node)

    def rename(self, item, name, sheet=None):
        """Rename a book, graph, board, note or folder, or with `sheet` a sheet of a book."""
        node = self._item(item) if sheet is None else self._sheet(self._find(Book, item, "book"), sheet)
        name = str(name).strip()
        if not name:
            raise HeadlessError("The name must not be empty.")
        if sheet is not None:
            book = self._find(Book, item, "book")
            if any(s is not node and s.name == name for s in book.sheets):
                raise HeadlessError(f"The book already has a sheet named {name}.")
        node.name = name
        self._changed(*(n for n in _iter_nodes(self.project.root) if isinstance(n, (Book, Graph))))

    def move(self, item, folder=None):
        """Move an item into a folder. Without `folder` a folder goes to the top of the project."""
        node = self._item(item)
        if folder is None and not isinstance(node, Folder):
            raise HeadlessError("Give the folder; only a folder can stand at the top of the project.")
        target = self.project.root if folder is None else self._find(Folder, folder, "folder")
        if node is target or (isinstance(node, Folder) and any(n is target for n in _iter_nodes(node))):
            raise HeadlessError("A folder cannot go into itself.")
        parent = self._parent(node)
        parent.children[:] = [c for c in parent.children if c is not node]
        self._add_node(node, target)

    def duplicate(self, item, name=None):
        """Copy an item next to the original. The graphs of a copied folder still read the original books.
        Returns the id of the copy."""
        from xyplane.ui.mainwindow import _clone_node

        node = self._item(item)
        return self._add_node(_clone_node(node, str(name) if name else self._next_name(type(node).__name__)),
                              self._parent(node))

    def delete(self, item, sheet=None, force=False):
        """Delete an item with all it holds, or with `sheet` one sheet of a book. Data that a graph reads need
        `force=True`. There is no undo."""
        if sheet is not None:
            book = self._find(Book, item, "book")
            sheet = self._sheet(book, sheet)
            if len(book.sheets) == 1:
                raise HeadlessError("A book keeps at least one sheet. Delete the book instead.")
            self._refuse_used(sheet.columns, f"sheet '{sheet.name}'", force)
            self._edit_book(book, lambda: book.sheets.remove(sheet))
            return
        node = self._item(item)
        gone = [node, *(_iter_nodes(node) if isinstance(node, Folder) else ())]
        inside = {id(n) for n in gone}
        if not force:
            from xyplane.ui.mainwindow import graphs_using_book

            used = {g.name for b in gone if isinstance(b, Book) for g in graphs_using_book(self.project, b)
                    if id(g) not in inside}
            if used:
                raise HeadlessError(f"These graphs read data from '{node.name}': {', '.join(sorted(used))}. "
                                    "Pass force=True to delete it.")
        if self._window is not None:
            self._window.remove_nodes([node])
        else:
            parent = self._parent(node)
            parent.children[:] = [c for c in parent.children if c is not node]
        self._changed()

    # Graphs

    def plot(self, book, x=None, y=None, kind="line", name=None, sheet=None, z=None, label=None, yerr=None,
             options=None):
        """Add a graph of columns of `book`. `kind` is one of `plot_kinds()`, which says what columns it needs.

        `x`, `y`, `z`, `label` and `yerr` are a column name or a list of names. With `x` left out, each Y uses the
        X column of the sheet. One `x` serves every Y, and a list gives one X for each Y. `yerr` pairs with `y` in
        order (None for a Y without error bars). `z` is the height or the color of a contour, heatmap or 3D kind;
        on a scatter, line+symbol or line_series graph it colors the points. `label` is a text column. `options`
        are the options of the kind, or for a kind of series the series keys of `set_format`. `sheet` is a sheet
        name (default: the first). The graph sits next to its book. Returns the graph id."""
        ensure_app()
        book = self._find(Book, book, "book")
        sheet = self._sheet(book, sheet)
        settings = self._plot_settings(book, sheet, kind, x, y, z, label, yerr, options)
        # The same default font the Plot command gives a new graph.
        font = prefs.default_font()
        if font != "Arial":
            settings.setdefault("text", {}).setdefault("family", font)
        return self._add_node(Graph(str(name) if name else self._next_name("Graph"), settings), self._parent(book))

    def _plot_settings(self, book, sheet, kind, x, y, z, label, yerr, options):
        from xyplane.plot import statistical
        from xyplane.ui import picker

        options = _native(options)
        tiles = _kind_tiles()
        if kind not in tiles:
            raise HeadlessError(f"Unknown kind '{kind}'. Kinds: {', '.join(tiles)}.")
        xs, ys, zs = ([self._numeric(book, sheet, n, role) for n in _names(given)]
                      for given, role in ((x, "X"), (y, "Y"), (z, "Z")))
        labels = [dataclasses.replace(self._column(book, sheet, n), role="Label") for n in _names(label)]
        errors = [n and self._numeric(book, sheet, n, "YErr") for n in _names(yerr)]
        try:
            if not statistical.is_stat_kind(kind):
                return self._series_settings(book, sheet, kind, xs, ys, zs, labels, errors, options)
            if errors:
                raise HeadlessError(f"Kind '{kind}' takes no yerr.")
            chosen = [*xs, *ys, *zs, *labels]
            # Like the Plot picker, a kind that still lacks a column takes the one that has the role in the sheet.
            for role, given in (("X", xs), ("Z", zs), ("Label", labels)):
                if not given and not statistical.selected_inputs(kind, chosen):
                    found = [c for c in sheet.columns if c.role == role]
                    chosen = found + chosen if role == "X" else chosen + found
            settings = picker.plot_settings(book, sheet, chosen, kind)
            if options:
                spec = settings["stat_plot"]
                spec.setdefault("options", {}).update(formatting.check_options(kind, options))
                statistical.prepare(spec, statistical.selected_inputs(kind, chosen))
            return settings
        except ValueError as e:
            raise HeadlessError(str(e)) from e

    def _series_settings(self, book, sheet, kind, xs, ys, zs, labels, errors, options):
        from xyplane.ui import picker

        if not ys:
            raise HeadlessError("y must name at least one column.")
        if zs and kind not in _COLOR_KINDS:
            raise HeadlessError(f"Kind '{kind}' takes no z. It works with {', '.join(_COLOR_KINDS)}.")
        if labels and kind != "line_series":
            raise HeadlessError(f"Kind '{kind}' takes no label.")
        paired = kind in st.NO_ERROR_KINDS
        if errors and (paired or len(errors) > len(ys)):
            raise HeadlessError(f"Kind '{kind}' takes no yerr." if paired else "yerr has more columns than y.")
        if len(xs) > 1 and (paired or len(xs) != len(ys)):
            raise HeadlessError("Give one x" + (" for this kind." if paired else ", or one x for each y."))
        xs = xs * (1 if len(xs) > 1 else len(ys)) or [x_for(sheet.columns, c) for c in ys]
        if kind == "line_series" and not labels:
            labels = [c for c in sheet.columns if c.role == "Label"][:1]
        # A sheet with only the chosen columns, so the series keep the order in which they were named.
        view = dataclasses.replace(sheet, columns=[c for c in (xs[0], *ys, *zs, *labels) if c is not None])
        settings = picker.plot_settings(book, view, view.columns, kind)
        series = settings["series"]
        if not paired:
            for s, xcol, err in zip(series, xs, errors + [None] * len(ys)):
                s["x"] = xcol.name if xcol is not None else ""
                s.pop("x_id", None)
                if xcol is not None:
                    s["x_id"] = xcol.id
                if err:
                    s["y_err"], s["y_err_id"] = err.name, err.id
        options = dict(options or {})
        if zs:
            options.setdefault("color_by", zs[0].name)
        if st.is_layout_kind(kind):
            given = formatting.check_options(kind, options)
            settings["layout"].update({k: v for k, v in given.items() if v is not None})
        elif options:
            formatting.change(settings, {"series": {i: options for i in range(len(series))}}, self._series_column)
        return settings

    def _series_column(self, series, name):
        """The column that a series setting names, from the sheet of the series."""
        from xyplane.plot.data import resolve

        book, sheet, *_ = resolve(series, self.project)
        if sheet is None:
            raise HeadlessError("The data of this series is not in the project.")
        return self._numeric(book, sheet, name, "Y")

    def _numeric(self, book, sheet, name, role):
        col = self._column(book, sheet, name)
        if not col.is_numeric:
            raise HeadlessError(f"Column '{name}' is not numeric.")
        # The copy keeps the id, so the series still points at the sheet column.
        return dataclasses.replace(col, role=role)

    def add_series(self, graph, book, y, x=None, kind=None, sheet=None, z=None, label=None, yerr=None, layer=0,
                   options=None):
        """Add columns of a book to a graph, as in `plot`. `kind` is a kind of series (default: the kind of the
        first series). `layer` is the axis or panel of a double-y, multi-y, panels or stacked-panels graph: 0 is the
        first, and the next free number adds one."""
        graph = self._find(Graph, graph, "graph")
        book = self._find(Book, book, "book")
        settings = graph.settings
        if settings.get("stat_plot"):
            raise HeadlessError(f"A graph of kind '{formatting.graph_kind(settings)}' takes no more series.")
        layout = st.active_layout(settings)
        last = 0
        if layout is not None and layout["kind"] not in (*st.OFFSET_LAYOUTS, "marginal"):
            last = 1 if layout["kind"] == "double-y" else min(
                plot_layout.layer_count(settings, layout), plot_layout.MAX_LAYERS - 1)
        layer = _native(layer)
        if not isinstance(layer, int) or not 0 <= layer <= last:
            raise HeadlessError(f"layer must be from 0 to {last} on this graph.")
        if kind is None:
            kind = next((s.get("kind") for s in settings.get("series", []) if isinstance(s, dict)), None) or "line"
        if kind not in st.KINDS:
            raise HeadlessError(f"Unknown kind '{kind}' of series. Kinds: {', '.join(st.KINDS)}.")
        made = self._plot_settings(book, self._sheet(book, sheet), kind, x, y, z, label, yerr, options)["series"]
        layers = settings.setdefault("layers", [{}])
        while len(layers) <= layer:
            layers.append({})
        settings.setdefault("series", []).extend({**s, "layer": layer} for s in made)
        self._changed(graph)

    def set_axis(self, graph, axis, minimum=None, maximum=None, log=None, title=None):
        """Set the range, scale and title of the "x" or "y" axis (also "top", "right", and "y2", "x2" and so on of
        a graph with several axes or panels). A range needs both `minimum` and `maximum`. `log` True or False picks
        a log10 or linear scale. `title` replaces the axis title; an empty string hides it. An argument left as
        None stays as it is."""
        if (minimum is None) != (maximum is None):
            raise HeadlessError("Give both minimum and maximum, or neither.")
        values = {}
        if log is not None:
            values["scale"] = "log10" if log else "linear"
        if minimum is not None:
            values["range"] = [minimum, maximum]
        if title is not None:
            values["title"] = str(title)
        self.set_format(graph, {"axes": {axis: values}})

    def set_title(self, graph, text):
        """Put a title above the plot frame. The graph has no title field, so the title is a text annotation
        named Title. An empty text removes it."""
        from xyplane.plot.render import text_size

        graph = self._find(Graph, graph, "graph")
        notes = [a for a in graph.settings.get("annotations", []) if isinstance(a, dict) and a.get("name") != "Title"]
        text = str(text)
        if text:
            eff = st.effective(graph.settings)
            font = eff["text"]
            pt = float(st.ANNOTATION_DEFAULTS["text"]["font_pt"])
            w_pt, h_pt = text_size(text, pt, font["family"])
            frame = eff["frame"]
            x_mm = frame["left_mm"] + frame["width_mm"] / 2 - w_pt / st.PT_PER_MM / 2
            y_mm = max((frame["top_mm"] - h_pt / st.PT_PER_MM) / 2, 1.0)
            notes.append(st.new_annotation("text", graph.settings, text=text, name="Title", x_mm=x_mm, y_mm=y_mm,
                                           family=font["family"]))
        if notes:
            graph.settings["annotations"] = notes
        else:
            graph.settings.pop("annotations", None)
        self._changed(graph)

    def get_format(self, graph):
        """The look of a graph with every value, in the shape that `set_format` takes: page, frame, text, ticks,
        legend, axes, series, all_series, annotations, the options of the kind, and the colors of the elements of a
        statistical graph."""
        graph = self._find(Graph, graph, "graph")
        look = formatting.describe(graph.settings)
        slots = self._color_slots(graph)
        if slots:
            look["colors"] = {name: color for name, (_key, color) in slots.items()}
        return look

    def _color_slots(self, graph):
        """{name: (key, drawn color)} of the elements of a statistical graph whose color can be set. Of two elements
        with one name, the later one goes by its key."""
        from xyplane.plot.render import build_scene
        data = build_scene(graph, self.project).statistical
        out = {}
        for key, (label, _automatic, color) in (data.slots if data is not None else {}).items():
            out[key if label in out else label] = (key, color)
        return out

    def set_format(self, graph, changes):
        """Change the look of a graph. `changes` has the shape of `get_format` with only the values that change:

            {"axes": {"x": {"range": [0, 10], "step": 2, "grid_major": True}}, "legend": {"show": False},
             "series": {0: {"color": "#C0392B", "marker": "circle", "name": "Steel"}, "Fit": {"dash": "dash"}},
             "frame": {"width_mm": 120}, "options": {"bins": 20}}

        A series is named by its position (the first is 0), its name or its Y column, and an annotation by its
        name. None puts a value back to automatic; for a whole series or annotation it removes it. Nothing changes
        when one value is wrong."""
        graph = self._find(Graph, graph, "graph")
        changes = _native(changes)
        if isinstance(changes, dict) and isinstance(changes.get("colors"), dict) and graph.settings.get("stat_plot"):
            slots = self._color_slots(graph)
            unknown = next((name for name in changes["colors"] if name not in slots), None)
            if unknown is not None:
                raise HeadlessError(f"No element is named '{unknown}'. Elements: {', '.join(slots) or 'none'}.")
            changes = {**changes, "colors": {slots[name][0]: c for name, c in changes["colors"].items()}}
        try:
            formatting.change(graph.settings, changes, self._series_column)
        except ValueError as e:
            raise HeadlessError(str(e)) from e
        self._changed(graph)

    def copy_format(self, source, targets, scope="style"):
        """Give graphs the look of `source`. The scope "style" keeps ranges and sizes, and "all" copies them too."""
        source = self._find(Graph, source, "graph")
        nodes = [self._find(Graph, t, "graph") for t in _names(targets)]
        if scope not in ("style", "all"):
            raise HeadlessError("scope must be 'style' or 'all'.")
        fmt = st.extract_format(source.settings, scope)
        for node in nodes:
            st.apply_format(node.settings, copy.deepcopy(fmt))
        self._changed(*nodes)

    def annotate(self, graph, kind, x=None, y=None, **values):
        """Add a text, line, arrow, rect or ellipse. `x` and `y` place the top-left corner of a text, rect or
        ellipse in the units of the axes; `x_mm` and `y_mm` place it on the page instead. A line or an arrow goes
        from x1, y1 to x2, y2 in the units of the axes. The other values are those that `get_format` shows, for
        example text, font_pt, color, width, dash. Returns the name of the annotation."""
        from xyplane.plot.render import build_scene

        ensure_app()
        graph = self._find(Graph, graph, "graph")
        if (x is None) != (y is None):
            raise HeadlessError("Give both x and y, or neither.")
        try:
            values = formatting.checked_annotation(kind, _native(values))
            if x is not None:
                if kind in ("line", "arrow"):
                    raise HeadlessError("A line or an arrow takes x1, y1, x2 and y2.")
                axes = build_scene(graph, self.project).axes
                if "x" not in axes or "y" not in axes:
                    raise HeadlessError("This graph has no X and Y axes. Use x_mm and y_mm.")
                values["x_mm"], values["y_mm"] = (float(axes[a].pos(float(v))) / st.PT_PER_MM
                                                  for a, v in (("x", x), ("y", y)))
                if not (math.isfinite(values["x_mm"]) and math.isfinite(values["y_mm"])):
                    raise HeadlessError("The axes cannot show this x and y.")
        except ValueError as e:
            raise HeadlessError(str(e)) from e
        made = st.new_annotation(kind, graph.settings, **values)
        graph.settings.setdefault("annotations", []).append(made)
        self._changed(graph)
        return made["name"]

    # Analyses

    @staticmethod
    def list_analyses(query=""):
        """The analyses `run_analysis` accepts. Without a query: id, title and menu of each. A query is an id or
        words from the title or the menu, and adds the inputs and the parameters with their defaults."""
        from xyplane.ui.analysis_ops import OPS

        words = query.lower().split()
        out = []
        for op in OPS.values():
            menu = " > ".join(m for m in op.menu if m)
            if query != op.id and (query in OPS or not all(w in f"{op.id} {op.title} {menu}".lower() for w in words)):
                continue
            info = {"id": op.id, "title": op.title, "menu": menu}
            if words:
                info["about"] = op.tip
                info["inputs"] = [{"key": i.key, "label": i.label, "columns": _INPUT_TEXT[i.kind]} for i in op.inputs]
                info["params"] = [{"key": f.key, "label": f.label, "type": f.kind, "default": f.default,
                                   **({"choices": [c for c, _text in f.choices]} if f.choices else {}),
                                   **({"about": f.tip} if f.tip else {})} for f in op.fields]
            out.append(info)
        return out

    def run_analysis(self, analysis, item=None, inputs=None, params=None, sheet=None, series=None, place="columns",
                     sheet_name=None, update=None):
        """Run an analysis of `list_analyses()` on a book or on a series of a graph, and write the result into the
        project. `item` is the book or the graph; only an analysis that makes a design table needs none.

        `inputs` is {input key: column name, or a list of names}, and `params` is {parameter key: value}; the keys
        come from list_analyses(analysis). What is left out takes the default. `series` is the position or the name
        of the series of a graph (default: the first). Report tables go to a new sheet, and curves to new columns of
        the sheet, or to a new sheet with place="sheet". `sheet_name` names the new sheet. The curves of an
        analysis of a graph are drawn on a copy of the graph. `update` names an analysis that ran before on this
        item: it runs again with the given inputs and params changed, and its results are replaced.

        Returns {"analysis": its name, "note", "sheet", "table": {column: values}, "columns": new columns of curves,
        "graph": id of a new graph, "book": id of the book with the results}."""
        from xyplane.ui import analysis as engine
        from xyplane.ui import analysis_core as core

        op = engine.OPS.get(analysis)
        if op is None:
            raise HeadlessError(f"Unknown analysis '{analysis}'. Use list_analyses() for the list.")
        window = self._main_window()
        node = None if item is None else self._find((Book, Graph), item, "book or graph")
        if node is None and op.make is None:
            raise HeadlessError("Give the book or the graph to analyze.")

        def work():
            source = None
            if isinstance(node, Graph):
                at = None if series is None else formatting.series_position(node.settings, series)
                source = core.graph_source(self.project, node, at)
            elif node is not None:
                source = engine.sheet_source(node, self._sheet(node, sheet))
            chosen = self._analysis_inputs(op, source, inputs)
            if update is None:
                return engine.execute(window, op.id, source, inputs=chosen, params=params, place=place,
                                      sheet_name=sheet_name)
            record = next((r for r in core.records(node) if r.get("name") == update and r.get("op") == op.id), None) \
                if node is not None else None
            if record is None:
                have = ", ".join(r.get("name", "") for r in core.records(node)) if node is not None else ""
                raise HeadlessError(f"No {op.title} analysis '{update}'. Analyses: {have or 'none'}.")
            form = {"inputs": {**record["inputs"], **core.input_ids(chosen)},
                    "params": op.resolve({**record["params"], **(params or {})})}
            return engine.apply_record(window, node, record, form=form)

        try:
            outcome = self._guarded(work, op.title)
        except (ArithmeticError, IndexError, KeyError, RuntimeError, TypeError, np.linalg.LinAlgError) as e:
            raise HeadlessError(f"{op.title} failed on this data: {str(e) or type(e).__name__}") from e
        return self._analysis_result(op, node, outcome, update)

    def _analysis_inputs(self, op, source, inputs):
        specs = {i.key: i for i in op.inputs}
        chosen = {}
        for key, given in (inputs or {}).items():
            if key not in specs:
                raise HeadlessError(f"{op.title} has no input '{key}'. Inputs: {', '.join(specs) or 'none'}.")
            cols = [self._column(source.book, source.sheet, n) for n in _names(given)]
            if specs[key].kind != "nums" and len(cols) > 1:
                raise HeadlessError(f"Input '{key}' takes one column.")
            chosen[key] = cols if specs[key].kind == "nums" else (cols[0] if cols else None)
        return chosen

    def _analysis_result(self, op, node, outcome, update):
        from xyplane.ui import analysis_core as core

        book = None if outcome.sheet is None else core.find_sheet(self.project, outcome.sheet.id)[0]
        records = core.records(node if op.make is None else book)
        record = next((r for r in records if r.get("name") == update), records[-1])
        out = {"analysis": record["name"]}
        if outcome.sheet is not None and op.make is None:
            cols = outcome.sheet.columns
            out["note"] = cols[0].comments if cols else ""
            out["sheet"] = outcome.sheet.name
            out["table"] = {c.name: _json_values(c.values[:TABLE_ROWS]) for c in cols}
            longest = max((len(c.values) for c in cols), default=0)
            if longest > TABLE_ROWS:
                out["rows"] = longest
        if outcome.columns:
            out["columns"] = [c.name for c in outcome.columns]
        graph = core.result_graph(self.project, record)
        if graph is not None:
            out["graph"] = graph.id
        if book is None:
            book = core.find_sheet(self.project, record.get("sheet"))[0]
        out["book"] = book.id
        return out

    def delete_analysis(self, item, name):
        """Take an analysis off a book or graph, so it no longer follows the data. Its results stay."""
        node = self._find((Book, Graph), item, "book or graph")
        store = node.meta if isinstance(node, Book) else node.settings
        kept = [r for r in store.get("analyses", []) if r.get("name") != name]
        if len(kept) == len(store.get("analyses", [])):
            have = ", ".join(r.get("name", "") for r in kept) or "none"
            raise HeadlessError(f"No analysis '{name}'. Analyses: {have}.")
        store["analyses"] = kept
        self._changed(node)

    # Boards

    def add_board(self, graphs, name=None, **layout):
        """Add a board: several graphs in one figure. `layout` takes the values of `set_board`. Returns its id."""
        board = Board(str(name) if name else self._next_name("Board"), {})
        self._set_board(board, graphs=graphs, **layout)
        return self._add_node(board, self._target_folder())

    def set_board(self, board, graphs=None, columns=None, gap_mm=None, width_mm=None, letters=None):
        """Change a board. `graphs` lists its graphs in order. `columns` is the number of columns, 1 to 8, or 0 for
        the best fit. `gap_mm` is the space between the graphs, `width_mm` the width of the exported figure (0 is
        the actual size), and `letters` True writes (a), (b), (c) on the graphs."""
        board = self._find(Board, board, "board")
        self._close_tabs(board)
        self._set_board(board, graphs, columns, gap_mm, width_mm, letters)
        self._changed()

    def _set_board(self, board, graphs=None, columns=None, gap_mm=None, width_mm=None, letters=None):
        from xyplane.ui import board as boards
        from xyplane.ui import figure

        settings = copy.deepcopy(board.settings)
        if graphs is not None:
            settings["graphs"] = list(dict.fromkeys(self._find(Graph, g, "graph").id for g in _names(graphs)))
            if not settings["graphs"]:
                raise HeadlessError("A board needs at least one graph.")
        layout, export = boards.layout_settings(settings), boards.export_settings(settings)
        for key, value, high in (("columns", columns, figure.MAX_GRID), ("gap_mm", gap_mm, 1000),
                                 ("width_mm", width_mm, 10000)):
            if value is not None and (not isinstance(value, numbers.Real) or not 0 <= value <= high):
                raise HeadlessError(f"{key} must be a number from 0 to {high}.")
        if columns is not None:
            layout["mode"] = "grid" if columns else "fit"
            layout["cols"] = int(columns) or layout["cols"]
        if layout["mode"] == "grid":
            layout["rows"] = min(math.ceil(len(boards.graph_ids(settings)) / layout["cols"]), figure.MAX_GRID)
        if gap_mm is not None:
            layout["h_offset_mm"] = layout["v_offset_mm"] = float(gap_mm)
        if width_mm is not None:
            export["width_mm"] = float(width_mm)
        if letters is not None:
            export["panel_letters"] = bool(letters)
        board.settings = {**settings, "layout": layout, "export": export}

    def _figure(self, board):
        """(layout, scenes, width in mm, letters) of a board, as its window tab exports it."""
        from xyplane.plot.render import build_scene
        from xyplane.ui import board as boards
        from xyplane.ui import figure

        graphs = {n.id: n for n in _iter_nodes(self.project.root) if isinstance(n, Graph)}
        scenes = {gid: build_scene(graphs[gid], self.project) for gid in boards.graph_ids(board.settings)
                  if gid in graphs}
        if not scenes:
            raise HeadlessError(f"Board '{board.name}' has no graphs.")
        width, height = boards.DEFAULT_VIEW
        layout, _scale = figure.make_layout(list(scenes.items()), boards.layout_settings(board.settings), width,
                                            height - boards.TAB_H)
        export = boards.export_settings(board.settings)
        return layout, scenes, export["width_mm"], export["panel_letters"]

    # Output

    def _check_dpi(self, dpi):
        if not isinstance(dpi, numbers.Real) or not 1 <= dpi <= MAX_DPI:
            raise HeadlessError(f"dpi must be from 1 to {MAX_DPI}.")
        return int(dpi)

    def _new_file(self, path, suffixes, what, overwrite):
        """`path` when a file of this type can be written there."""
        path = Path(path)
        if path.suffix.lower() not in suffixes:
            raise HeadlessError(f"Unsupported {what} type '{path.suffix}'. Use {', '.join(suffixes)}.")
        if not path.parent.is_dir():
            raise HeadlessError(f"Folder does not exist: {path.parent}")
        if path.exists() and not overwrite:
            raise HeadlessError(f"{path.name} already exists. Pass overwrite=True (--overwrite on the command line) to replace it.")
        return path

    def export(self, graph, path, dpi=300, overwrite=False, transparent=False):
        """Write a graph or a board to `path`. The suffix picks the format: png, jpg, tif, svg or pdf.
        `transparent` leaves out the white page (not for jpg). A file that exists is replaced only with
        `overwrite=True`. Returns the path."""
        from xyplane.plot.export import export as write_graph
        from xyplane.ui import figure

        ensure_app()
        node = self._find((Graph, Board), graph, "graph or board")
        path = self._new_file(path, EXPORT_SUFFIXES, "image", overwrite)
        dpi = self._check_dpi(dpi)
        try:
            if isinstance(node, Graph):
                write_graph(node, self.project, path, dpi=dpi, transparent=transparent)
            else:
                layout, scenes, width_mm, letters = self._figure(node)
                figure.export_figure(layout, scenes, path, dpi=dpi, width_mm=width_mm, letters=letters,
                                     transparent=transparent)
        except (OSError, ValueError) as e:
            raise HeadlessError(f"Could not write {path.name}: {e}") from e
        return str(path)

    def render_png(self, graph, dpi=150):
        """A graph or a board as PNG bytes, without a file."""
        from xyplane.plot.export import render_image
        from xyplane.ui import figure

        ensure_app()
        node = self._find((Graph, Board), graph, "graph or board")
        dpi = self._check_dpi(dpi)
        if isinstance(node, Graph):
            image = render_image(node, self.project, dpi=dpi)
        else:
            layout, scenes, width_mm, letters = self._figure(node)
            image = figure.figure_image(layout, scenes, dpi, width_mm, letters)
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise HeadlessError("Could not encode the PNG image.")
        return bytes(buffer.data())

    def export_data(self, book, path, sheet=None, overwrite=False):
        """Write the data of a book: one sheet as .csv, .txt or .tsv, or the whole book as .xlsx. Returns the path."""
        book = self._find(Book, book, "book")
        path = self._new_file(path, TABLE_SUFFIXES, "table", overwrite)
        try:
            if path.suffix.lower() == ".xlsx":
                if sheet is not None:
                    raise HeadlessError("An Excel file takes the whole book. Leave out sheet.")
                table.write_excel(book, path)
            else:
                table.write_csv(self._sheet(book, sheet), path, "," if path.suffix.lower() == ".csv" else "\t")
        except OSError as e:
            raise HeadlessError(f"Could not write {path.name}: {e}") from e
        return str(path)

    # Project file

    def save(self, path=None, overwrite=False):
        """Save the project and return the path. A file that exists is replaced only with `overwrite=True`;
        the old file stays as `<name>.bak`. A path another XYplane holds is refused."""
        path = Path(path) if path is not None else self.path
        if path is None:
            raise HeadlessError("This project has no path yet. Pass a path to save it.")
        if path.suffix.lower() != ".xyp":
            path = path.with_suffix(".xyp")
        if path.exists() and not overwrite:
            raise HeadlessError(f"{path.name} already exists. Pass overwrite=True (--overwrite on the command line) to replace it.")
        if not path.parent.is_dir():
            raise HeadlessError(f"Folder does not exist: {path.parent}")
        new_lock = self.path != path
        if new_lock and filelock.acquire(path, self._session_id) is not None:
            raise HeadlessError(f"{path.name} is open in another XYplane window.")
        try:
            xypfile.save(self.project, path, keep_backup=True)
        except Exception as e:
            if new_lock:
                filelock.release(path, self._session_id)
            raise HeadlessError(f"Could not save {path.name}: {str(e) or type(e).__name__}") from e
        if new_lock and self.path is not None:
            filelock.release(self.path, self._session_id)
        self.path = path
        return str(path)

    # Commands

    def _main_window(self):
        """The hidden window, made at the first need. It is never shown."""
        if self._window is None:
            from xyplane.app import build_window
            from xyplane.ui import theme

            app = ensure_app()
            theme.apply(app)
            window = build_window(self.project, autostart_mcp=False)

            def refuse(text, details=""):
                raise HeadlessError(f"{text} {details}".strip())

            # A dialog would wait for a click that nobody can give.
            window.show_error = refuse
            self._window = window
        return self._window

    def run(self, command_id, item=None, **kwargs):
        """Run a registered command (see `commands()`) in the hidden window. `item` names a graph or book
        to make current first, for commands that act on the current tab. `kwargs` go to the command.
        A command that opens a dialog is cancelled and raises HeadlessError. Returns the command's result when
        it is a plain value or a node id, else None."""
        window = self._main_window()
        if command_id not in window.commands:
            raise HeadlessError(f"Unknown command '{command_id}'. Use commands() for the list.")
        command = window.commands.get(command_id)
        if item is not None:
            node = self._find((Graph, Book), item, "graph or book")
            window.open_item(node)
        if not command.is_enabled():
            raise HeadlessError(f"Command '{command_id}' is not available now.")
        try:
            inspect.signature(command.run).bind(**kwargs)
        except TypeError as e:
            raise HeadlessError(f"Wrong arguments for '{command_id}': {e}") from e
        return _plain(self._guarded(lambda: command.run(**kwargs), f"Command '{command_id}'"))

    @staticmethod
    def _guarded(work, what):
        """Run `work` and close every dialog that opens in it. A dialog or a ValueError becomes HeadlessError."""
        guard = _ModalGuard()
        app = ensure_app()
        app.installEventFilter(guard)
        failure = None
        result = None
        try:
            result = work()
        except HeadlessError:
            raise
        except ValueError as e:
            failure = HeadlessError(" ".join(str(e).split()) or "Invalid value.")
            failure.__cause__ = e
        finally:
            app.removeEventFilter(guard)
        if guard.dialogs:
            raise HeadlessError(f"{what} needs a dialog ({guard.dialogs[0]}). "
                                "Dialogs are not available in background mode.")
        if failure is not None:
            raise failure
        return result


def _kind_tiles():
    """{kind: its tile} for every graph kind, in the order of the Plot picker."""
    from xyplane.ui import picker

    tiles = {}
    for tile in picker.PLOT_TYPES:
        if tile.implemented:
            tiles.setdefault(tile.kind, tile)
        if tile.kind == "column":
            # The Plot menu has Bar, but the picker shows it as an option of Column.
            tiles["bar"] = dataclasses.replace(tile, id="bar", label=st.KIND_LABELS["bar"], kind="bar")
    return tiles


def _needs(tile):
    from xyplane.plot import statistical
    from xyplane.ui import picker

    return statistical.needs_text(tile.kind) if statistical.is_stat_kind(tile.kind) else picker._NEED_TEXT[tile.needs]


def _plain(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    node_id = getattr(value, "id", None)
    return node_id if isinstance(node_id, str) else None


class _ModalGuard(QObject):
    """Closes every dialog that opens, so a blocking exec() returns at once."""

    def __init__(self):
        super().__init__()
        self.dialogs = []

    def eventFilter(self, obj, event):
        # A progress window closes itself when its job ends; rejecting it would cancel a job that works.
        if event.type() == QEvent.Show and isinstance(obj, QDialog) and not isinstance(obj, QProgressDialog):
            self.dialogs.append((obj.text() if isinstance(obj, QMessageBox) else "") or obj.windowTitle() or "dialog")
            # The dialog is not in its event loop yet, so the close runs from the loop it starts.
            QTimer.singleShot(0, lambda: obj.reject() if isValid(obj) else None)
        return False


# Command line

def _build_parser():
    parser = argparse.ArgumentParser(
        prog="xyplane-cli" if getattr(sys, "frozen", False) else "python -m xyplane", add_help=True,
        description="Run XYplane without a window. Steps run in this order: open the file, run the script, "
                    "save, export. Put arguments for the script after '--'.")
    parser.add_argument(BACKGROUND_FLAG, action="store_true", required=True, help="run without a window")
    parser.add_argument("file", nargs="?", help="a .xyp project to open, or a data file to import (CSV, Excel, .opju)")
    parser.add_argument("--python", metavar="job.py", help="run this script; it sees xy (the Session), project "
                                                          "and HeadlessError")
    parser.add_argument("--save", metavar="out.xyp", help="save the project here")
    parser.add_argument("--export", metavar="out.png", help="export the first graph (png, jpg, tif, svg, pdf)")
    parser.add_argument("--overwrite", action="store_true", help="let --save and --export replace a file that exists")
    return parser


def _run_script(session, script, script_args):
    script = Path(script)
    scope = {"xy": session, "project": session.project, "HeadlessError": HeadlessError}
    saved_argv, saved_path = sys.argv, list(sys.path)
    sys.argv = [str(script), *script_args]
    sys.path.insert(0, str(script.resolve().parent))
    try:
        runpy.run_path(str(script), init_globals=scope, run_name="__main__")
    except SystemExit as e:
        if e.code not in (None, 0):
            raise HeadlessError(f"The script exited with {e.code}.") from None
    finally:
        sys.argv, sys.path[:] = saved_argv, saved_path


def _say(text):
    stream = sys.stderr
    if stream is not None:
        stream.write(text + "\n")
        stream.flush()


def main(argv):
    """Run the background mode with the arguments after the program name. Returns the exit code:
    0 done, 1 an error in the work or the script, 2 a wrong argument."""
    # A windowed build has no console, so its streams are None.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))
    argv = list(argv)
    script_args = []
    if "--" in argv:
        cut = argv.index("--")
        argv, script_args = argv[:cut], argv[cut + 1:]
    parser = _build_parser()
    try:
        if BACKGROUND_FLAG not in argv:
            argv.append(BACKGROUND_FLAG)
        args = parser.parse_args(argv)
        suffix = Path(args.file).suffix.lower() if args.file else ""
        if args.file and suffix != ".xyp" and suffix not in DATA_SUFFIXES:
            parser.error(f"unsupported file type '{suffix}'")
        if args.python and not Path(args.python).is_file():
            parser.error(f"script not found: {args.python}")
        if args.export and Path(args.export).suffix.lower() not in EXPORT_SUFFIXES:
            parser.error(f"unsupported image type '{Path(args.export).suffix}'")
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2
    session = None
    try:
        session = Session(args.file if suffix == ".xyp" else None)
        if args.file and suffix != ".xyp":
            session.import_file(args.file)
        if args.python:
            _run_script(session, args.python, script_args)
        if args.save:
            session.save(args.save, overwrite=args.overwrite)
        if args.export:
            graphs = session.summary()["graphs"]
            if not graphs:
                raise HeadlessError("The project has no graph to export.")
            session.export(graphs[0]["id"], args.export, overwrite=args.overwrite)
        return 0
    except HeadlessError as e:
        _say(f"error: {e}")
        return 1
    except Exception:
        _say(traceback.format_exc().rstrip())
        return 1
    finally:
        if session is not None:
            session.close()
