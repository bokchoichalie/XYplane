"""Shared pieces of the analysis commands: the data source, the result types, the analysis records and the
undo step that writes a result into a book (and into a graph).

An analysis is a record (a JSON-safe dict) kept in the list of its owner: Graph.settings["analyses"] for an
analysis started in a graph, Book.meta["analyses"] for one started in a sheet. The record keeps the
form values (input column ids, parameters), what was applied last, and the ids of the columns it wrote.
Both places are saved in the .xyp file.

Every analysis writes through commit(): it snapshots the book and the graph settings before and after, and
pushes one QUndoCommand on window.undo_stack. Other changes of the records (add, edit, revert, remove) go through
edit_records(), so they sit on the same stack."""

import copy
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from PySide6.QtGui import QUndoCommand
from shiboken6 import isValid

from xyplane.model import Book, Column, Folder, Graph, Sheet
from xyplane.plot.data import ColumnIndex, resolve
from xyplane.ui.graph import MERGE_WINDOW_S, hub_for, push_settings
from xyplane.ui.sheet import SheetEditor, refresh_book_editors, restore_book, snapshot_book


class AnalysisError(ValueError):
    """The input cannot be analyzed. The message is shown to the user."""


@dataclass
class Source:
    """Where an analysis starts: a sheet with the selected columns, or a graph with one chosen series."""

    book: Book
    sheet: Sheet
    columns: list
    graph: object = None
    x: Optional[Column] = None
    y: Optional[Column] = None


@dataclass
class Curve:
    """A result that is a column. `x` None means the curve shares the X values of the input."""

    name: str
    y: np.ndarray
    x: Optional[np.ndarray] = None
    x_name: str = ""
    long_name: str = ""
    comment: str = ""
    plot: bool = True


@dataclass
class Result:
    """What an analysis calculated. `tables` are (column name, values) pairs; they become a new sheet."""

    tables: list = field(default_factory=list)
    curves: list = field(default_factory=list)
    note: str = ""


@dataclass
class Outcome:
    sheet: Optional[Sheet]
    columns: list
    series: list
    graph: object

    def message(self, title):
        parts = []
        if self.sheet is not None:
            parts.append(f"sheet {self.sheet.name}")
        if self.columns:
            parts.append(f"{len(self.columns)} column{'s' if len(self.columns) != 1 else ''}")
        if self.series:
            parts.append(f"{len(self.series)} graph series")
        return f"{title}: added " + ", ".join(parts) if parts else f"{title}: done"


# Sources

def find_sheet(project, sheet_id):
    """(book, sheet) with this sheet id, or (None, None)."""
    stack = [project.root]
    while stack:
        folder = stack.pop()
        for node in folder.children:
            if isinstance(node, Folder):
                stack.append(node)
            elif isinstance(node, Book):
                for sheet in node.sheets:
                    if sheet.id == sheet_id:
                        return node, sheet
    return None, None


def graph_source(project, graph, index=None):
    """The Source of a graph: the series at `index` (the first series when None)."""
    raw = graph.settings.get("series", [])
    series = [s for s in raw if isinstance(s, dict)]
    if not series:
        raise AnalysisError("The graph has no series.")
    s = raw[index] if index is not None and 0 <= index < len(raw) and isinstance(raw[index], dict) else series[0]
    book, sheet, xcol, ycol, _ = resolve(s, project)
    if ycol is None or not ycol.is_numeric:
        raise AnalysisError("The series has no numeric Y column.")
    if xcol is not None and not xcol.is_numeric:
        xcol = None
    owner = ColumnIndex(project).owner.get(ycol.id)
    if owner is None:
        raise AnalysisError("The data of the series is not in a book of this project.")
    book, sheet = owner
    return Source(book, sheet, [c for c in (xcol, ycol) if c is not None], graph, xcol, ycol)


def default_inputs(op, source):
    """The input columns an operation starts with: the selection, else the sheet."""
    sheet = source.sheet
    numeric = [c for c in source.columns if c.is_numeric]
    in_sheet = [c for c in sheet.columns if c.is_numeric]
    candidates = ([c for c in numeric if c.role != "X"] or numeric
                  or [c for c in in_sheet if c.role != "X"] or in_sheet)
    out, used = {}, []
    for spec in op.inputs:
        if spec.kind == "x":
            if source.graph is not None:
                col = source.x
            else:
                col = next((c for c in numeric if c.role == "X"), None) or next(
                    (c for c in in_sheet if c.role == "X"), None)
            out[spec.key] = col
        elif spec.kind == "opt":
            out[spec.key] = None
        elif spec.kind == "nums":
            pick = [c for c in candidates if c not in used]
            if not pick and used:
                pick = [c for c in in_sheet if c.role != "X" and c not in used]
            out[spec.key] = pick or list(candidates)
        elif spec.kind == "num":
            col = next((c for c in candidates if c not in used), candidates[0] if candidates else None)
            out[spec.key] = col
            used.append(col)
        else:
            pool = [c for c in sheet.columns if c not in used]
            pool.sort(key=lambda c: 0 if (not c.is_numeric or c.role in ("X", "Z", "Label")) else 1)
            col = pool[0] if pool else None
            out[spec.key] = col
            used.append(col)
    return out


def check_inputs(op, inputs):
    for spec in op.inputs:
        value = inputs.get(spec.key)
        if spec.kind in ("x", "opt"):
            if value is not None and not value.is_numeric:
                raise AnalysisError(f"Column {value.name} is not numeric.")
        elif spec.kind == "nums":
            if not value:
                raise AnalysisError(f"Select at least one numeric column for {spec.label}.")
            for c in value:
                if not c.is_numeric:
                    raise AnalysisError(f"Column {c.name} is not numeric.")
        else:
            if value is None:
                raise AnalysisError(f"Select a column for {spec.label}.")
            if spec.kind == "num" and not value.is_numeric:
                raise AnalysisError(f"Column {value.name} is not numeric.")


# Records

def store(owner):
    """The list of analysis records of a Graph or a Book. It is created on first use."""
    if isinstance(owner, Graph):
        return owner.settings.setdefault("analyses", [])
    return owner.meta.setdefault("analyses", [])


def records(owner):
    return list((owner.settings if isinstance(owner, Graph) else owner.meta).get("analyses", []))


def find_record(owner, record_id):
    return next((r for r in records(owner) if r.get("id") == record_id), None)


def input_ids(inputs):
    """The record form of input columns: a column becomes its id, a list of columns a list of ids."""
    return {k: ([c.id for c in v] if isinstance(v, list) else (v.id if v is not None else None))
            for k, v in inputs.items()}


def resolve_inputs(op, ids, index):
    """The Columns a record points at. Raises AnalysisError when one of them is gone."""
    out = {}
    for spec in op.inputs:
        value = ids.get(spec.key)
        if spec.kind == "nums":
            cols = [index.by_id.get(i) for i in (value or [])]
            if any(c is None for c in cols):
                raise AnalysisError(f"An input column of {spec.label} no longer exists.")
            out[spec.key] = cols
        elif value is None:
            out[spec.key] = None
        else:
            col = index.by_id.get(value)
            if col is None:
                raise AnalysisError(f"The input column of {spec.label} no longer exists.")
            out[spec.key] = col
    return out


def fingerprint(op, record, index):
    """A hash of everything that decides the result: the operation, its parameters and the input values."""
    h = hashlib.sha1()
    h.update(json.dumps([op.id, record.get("params", {})], sort_keys=True, default=str).encode())
    ids = record.get("inputs", {})
    for spec in op.inputs:
        value = ids.get(spec.key)
        for cid in (value if spec.kind == "nums" else [value]) or []:
            col = index.by_id.get(cid) if cid else None
            h.update(f"|{spec.key}:{cid}".encode())
            if col is None:
                h.update(b"?")
            elif col.is_numeric:
                h.update(col.values.tobytes())
            else:
                h.update("\x1f".join(col.values).encode())
    return h.hexdigest()


def new_record(op, source, inputs, params, place="columns", sheet_name=None):
    return {"id": uuid.uuid4().hex, "op": op.id, "name": "", "sheet": source.sheet.id,
            "inputs": input_ids(inputs), "initial": input_ids(inputs), "params": op.resolve(params),
            "place": place, "sheet_name": sheet_name, "applied": None, "outputs": {}}


def name_record(owner, op, record):
    used = {r.get("name") for r in records(owner)}
    n = 1
    while f"{op.title} {n}" in used:
        n += 1
    record["name"] = f"{op.title} {n}"


def record_source(project, owner, record, inputs):
    """The Source a record applies to. `inputs` are its resolved columns."""
    book, sheet = find_sheet(project, record.get("sheet"))
    if sheet is None:
        raise AnalysisError("The sheet of the analysis no longer exists.")
    columns = []
    for value in inputs.values():
        for c in (value if isinstance(value, list) else [value]):
            if c is not None and c not in columns:
                columns.append(c)
    return Source(book, sheet, columns, owner if isinstance(owner, Graph) else None, inputs.get("x"), inputs.get("y"))


# Names

def next_sheet_name(book, prefix):
    used = {s.name for s in book.sheets}
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


def _unique(base, used):
    name, n = base, 1
    while name in used:
        n += 1
        name = f"{base}{n}"
    used.add(name)
    return name


def to_array(values):
    """A column array: float for numbers (None becomes NaN), str when every item is text."""
    if isinstance(values, np.ndarray):
        if values.dtype.kind in "biuf":
            return values.astype(np.float64)
        if values.dtype.kind in "US":
            return values.astype(str)
    items = list(values)
    if items and all(isinstance(v, str) for v in items):
        return np.array(items, dtype=str)
    out = np.full(len(items), np.nan)
    for i, v in enumerate(items):
        if v is not None and not isinstance(v, str):
            out[i] = float(v)
    return out


# Undo

def _snapshot(book, graph):
    # Columns change in place on a recalculation, so the book snapshot keeps their values and labels.
    return (snapshot_book(book), copy.deepcopy(graph.settings) if graph is not None else None,
            copy.deepcopy(book.meta.get("analyses")))


def _restore(book, graph, snap):
    sheets, settings, analyses = snap
    restore_book(book, sheets)
    if graph is not None and settings is not None:
        graph.settings.clear()
        graph.settings.update(copy.deepcopy(settings))
    if analyses is None:
        book.meta.pop("analyses", None)
    else:
        book.meta["analyses"] = copy.deepcopy(analyses)


def _show(window, book, graph, show=None):
    if show is not None and show in book.sheets:
        for editor in window.findChildren(SheetEditor):
            if editor.book is book:
                editor.sheet_index = book.sheets.index(show)
    refresh_book_editors(window, book)
    if graph is not None:
        hub_for(window).graph_changed.emit(graph)


class _Step(QUndoCommand):
    def __init__(self, window, book, graph, text, before, after):
        super().__init__(text)
        self._window, self._book, self._graph = window, book, graph
        self._before, self._after = before, after
        self._first = True

    def redo(self):
        # commit() made the change already when it pushed this command.
        if self._first:
            self._first = False
            return
        self._apply(self._after)

    def undo(self):
        self._apply(self._before)

    def _apply(self, snap):
        _restore(self._book, self._graph, snap)
        if isValid(self._window):
            _show(self._window, self._book, self._graph)


def commit(window, text, book, graph, change, follow=True):
    """Run change() and push the book and graph differences as one undo step. A failure restores both.
    With `follow` the open sheet tab switches to the sheet of a new result; a recalculation leaves the tab alone."""
    before = _snapshot(book, graph)
    try:
        out = change()
    except Exception:
        _restore(book, graph, before)
        raise
    after = _snapshot(book, graph)
    window.undo_stack.push(_Step(window, book, graph, text, before, after))
    window.mark_modified()
    _show(window, book, graph, show=out.sheet if follow and isinstance(out, Outcome) else None)
    return out


class _RecordStep(QUndoCommand):
    """Replace the analysis records of a book. Quick edits of the same record merge into one undo step."""

    def __init__(self, window, book, before, after, text, key):
        super().__init__(text)
        self._window, self._book = window, book
        self._before, self._after = before, after
        self._key = key
        self._stamp = time.monotonic()

    def id(self):
        return 0x5841 if self._key is not None else -1

    def mergeWith(self, other):
        if (other._book is not self._book or other._key != self._key
                or other._stamp - self._stamp > MERGE_WINDOW_S):
            return False
        self._after, self._stamp = other._after, other._stamp
        return True

    def _apply(self, records_):
        self._book.meta["analyses"] = copy.deepcopy(records_)
        if isValid(self._window):
            self._window.mark_modified()

    def redo(self):
        self._apply(self._after)

    def undo(self):
        self._apply(self._before)


def edit_records(window, owner, text, change, key=None):
    """Change the analysis records of `owner` as one undo step. change(list) edits a copy of the record list in
    place. The records of a graph are part of its settings, so they go through push_settings and undo together
    with the other graph edits. Returns False when nothing changed."""
    if isinstance(owner, Graph):
        done = push_settings(window, owner, text, lambda s: change(s.setdefault("analyses", [])), key)
        if done:
            window.mark_modified()
        return done
    before = copy.deepcopy(records(owner))
    after = copy.deepcopy(before)
    change(after)
    if after == before:
        return False
    window.undo_stack.push(_RecordStep(window, owner, before, after, text, key))
    window.mark_modified()
    return True

# Writing a result

def _report_columns(result, origin):
    cols = []
    used = set()
    for name, values in result.tables:
        arr = to_array(values)
        cols.append(Column(_unique(name, used), arr, role="Label" if arr.dtype.kind == "U" else "Y"))
    if cols:
        cols[0].comments = f"{result.note}\n{origin}" if result.note else origin
    return cols


def write(window, title, source, result, place="columns", sheet_name=None, prefix="Result", x_col=None,
          owner=None, record=None, applied=None, form=None, follow=True):
    """Add the result to the source book: the tables as a new sheet, the curves as new columns of the source
    sheet (place 'columns') or in a new sheet (place 'sheet'). A graph source also gets the curves as series.

    With a `record` that was applied before, the columns it wrote are updated in place, so graph series that
    show them keep their style. The record then gets the ids of the columns and `applied`, and it joins the
    list of `owner` when it is not there yet. `form` (input ids, parameters, place) is stored into the record
    inside the same undo step, so saving the form and applying it undo together."""
    if not result.tables and not result.curves:
        raise AnalysisError("The analysis gave no result.")
    if place not in ("columns", "sheet"):
        raise AnalysisError(f"Unknown output place: {place!r}")
    book, sheet, graph = source.book, source.sheet, source.graph
    origin = (f"From {(graph.name if graph is not None else book.name)} · {sheet.name} "
              f"({', '.join(c.name for c in source.columns)})")

    def change():
        if form and record is not None:
            record.update(copy.deepcopy(form))
        old = (record or {}).get("outputs") or {}
        old_cols = dict(old.get("cols", {}))
        sheets = {s.id: s for s in book.sheets}
        holder = {c.id: c for s in book.sheets for c in s.columns}

        def sheet_for_new():
            name = sheet_name or next_sheet_name(book, prefix)
            if name in {s.name for s in book.sheets}:
                raise AnalysisError(f"The book already has a sheet named {name}.")
            created = Sheet(name, [])
            book.sheets.append(created)
            return created

        new_sheet = sheets.get(old.get("sheet"))
        if result.tables:
            cols = _report_columns(result, origin)
            if new_sheet is None:
                new_sheet = sheet_for_new()
                new_sheet.columns = cols
            else:
                live = set(old_cols.values())
                new_sheet.columns = cols + [c for c in new_sheet.columns if c.id in live]
        added, series, new_cols = [], [], {}
        target = None
        if result.curves:
            target = sheets.get(old.get("target")) if old else None
            if target is None:
                if place == "sheet":
                    new_sheet = new_sheet or sheet_for_new()
                    target = new_sheet
                else:
                    target = sheet
            reserved = {c.name for c in target.columns}

            def put(key, values, role, name, **meta):
                col = holder.get(old_cols.get(key))
                if col is None:
                    col = Column(_unique(name, reserved), to_array(values), role=role)
                    target.columns.append(col)
                    added.append(col)
                else:
                    col.values = to_array(values)
                for attr, value in meta.items():
                    setattr(col, attr, value)
                new_cols[key] = col.id
                return col

            shared_x = x_col
            if target is not sheet and x_col is not None and any(c.x is None for c in result.curves):
                n = max(len(c.y) for c in result.curves if c.x is None)
                shared_x = put("xs", x_col.values[:n].copy(), "X", x_col.name,
                               long_name=x_col.long_name, unit=x_col.unit)
            own = {}
            for i, curve in enumerate(result.curves):
                x_ref = shared_x
                if curve.x is not None:
                    key = id(curve.x)
                    if key not in own:
                        own[key] = put(f"x{i}", curve.x, "X", curve.x_name or f"{curve.name}X")
                    x_ref = own[key]
                ycol = put(f"y{i}", curve.y, "Y", curve.name, long_name=curve.long_name, comments=curve.comment)
                if graph is not None and curve.plot and not any(
                        isinstance(s, dict) and s.get("y_id") == ycol.id for s in graph.settings.get("series", [])):
                    s = {"book": book.name, "sheet": target.name, "x": x_ref.name if x_ref else "", "y": ycol.name,
                         "y_id": ycol.id, "kind": "line", "style": {"linewidth": 1.5}, "layer": 0,
                         "name": curve.long_name or curve.name}
                    if x_ref is not None:
                        s["x_id"] = x_ref.id
                    series.append(s)
            if series:
                graph.settings.setdefault("series", []).extend(series)
        stale = {cid for key, cid in old_cols.items() if key not in new_cols}
        if stale:
            for s in book.sheets:
                s.columns = [c for c in s.columns if c.id not in stale]
            if graph is not None:
                graph.settings["series"] = [s for s in graph.settings.get("series", [])
                                            if not (isinstance(s, dict) and s.get("y_id") in stale)]
        if record is not None:
            record["outputs"] = {"sheet": new_sheet.id if new_sheet is not None else None,
                                 "target": target.id if target is not None else None, "cols": new_cols}
            record["applied"] = applied
            if owner is not None and not any(r is record for r in store(owner)):
                store(owner).append(record)
        return Outcome(new_sheet, added, series, graph)

    return commit(window, title, book, graph, change, follow)
