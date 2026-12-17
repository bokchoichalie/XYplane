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
from typing import Callable, Optional

import numpy as np
from PySide6.QtGui import QUndoCommand
from shiboken6 import isValid

from xyplane import __version__
from xyplane.calc import doe
from xyplane.model import Book, Column, Folder, Graph, Sheet, x_for
from xyplane.plot.data import ColumnIndex, resolve
from xyplane.ui.background import run_with_progress
from xyplane.ui.graph import MERGE_WINDOW_S, hub_for, push_settings
from xyplane.ui.sheet import SheetEditor, refresh_book_editors, restore_book, snapshot_book


class AnalysisError(ValueError):
    """The input cannot be analyzed. The message is shown to the user."""


@dataclass
class Field:
    """One parameter. kind: int, float, optfloat (blank means automatic), choice, bool, text, multi.
    `need` names a group of fields the analysis cannot run without: while every shown field of the group is
    blank, the form marks them. Two fields with the same name ask for one of the two."""

    key: str
    label: str
    kind: str
    default: object = None
    choices: tuple = ()
    lo: float = 0.0
    hi: float = 1e12
    decimals: int = 4
    when: tuple = None
    tip: str = ""
    need: str = ""


@dataclass
class Input:
    """One input column. kind: x (numeric, or row numbers), opt (numeric or none), num, any, nums (several
    numeric columns)."""

    key: str
    label: str
    kind: str


@dataclass
class Op:
    """`design` True: run() also gets inp["design"], the DOE design of the book that holds the input columns.
    `make` set: the operation has no input columns; make(params) returns a Made and Apply adds it as a new book.
    `marks`: keys of fields that hold X values of the input. The panel shows the visible ones as lines on the graph
    that the Pointer tool drags. `marks_blank` says what a blank mark field means: "pick" (no value yet; a drag
    across the graph sets it) or "ends" (the whole data; the line sits at the first or last X of the input)."""

    id: str
    title: str
    menu: tuple
    prefix: str
    run: Callable
    inputs: tuple = ()
    fields: tuple = ()
    tables: bool = False
    curves: bool = False
    tip: str = ""
    design: bool = False
    make: Callable = None
    marks: tuple = ()
    marks_blank: str = "pick"
    # The preview also marks each point, for results whose point count is what the user is choosing.
    preview_points: bool = False

    def defaults(self):
        return {f.key: (list(f.default) if f.kind == "multi" else f.default) for f in self.fields}

    def resolve(self, params):
        """The parameters with defaults filled in and every value converted to its kind."""
        given = dict(params or {})
        unknown = set(given) - {f.key for f in self.fields}
        if unknown:
            raise AnalysisError(f"Unknown parameter: {sorted(unknown)[0]}")
        out = self.defaults()
        for f in self.fields:
            if f.key not in given:
                continue
            v = given[f.key]
            try:
                if f.kind == "int":
                    v = int(v)
                elif f.kind == "float":
                    v = float(v)
                elif f.kind == "optfloat":
                    v = None if v is None or v == "" else float(v)
                elif f.kind == "bool":
                    v = bool(v)
                elif f.kind == "text":
                    v = str(v)
                elif f.kind == "multi":
                    v = list(v)
            except (TypeError, ValueError):
                raise AnalysisError(f"{f.label} must be a number.") from None
            if f.kind == "choice" and v not in [c for c, _ in f.choices]:
                raise AnalysisError(f"Unknown {f.label.lower()}: {v}")
            out[f.key] = v
        return out


@dataclass
class Made:
    """What a `make` operation builds: the columns of the first sheet and the book meta (for example "doe")."""

    prefix: str
    columns: list
    meta: dict = field(default_factory=dict)
    sheet_name: str = "Sheet1"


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
    kind: str = "line"


@dataclass
class Result:
    """What an analysis calculated. `tables` are (column name, values) pairs; they become a new sheet.
    `graph` asks for a new Graph of table columns: {name, x_title, y_title, x_scale, y_scale, series: [{x, y,
    kind, name, style}]} where x and y are table column names. Statistical graphs can also refer to table
    columns by name through stat_plot.columns or to source columns by id through stat_plot.column_ids.
    `starts` names the table columns that begin a table of the report, for results whose tables the report
    cannot tell apart by itself; without it the report finds the tables from the columns."""

    tables: list = field(default_factory=list)
    curves: list = field(default_factory=list)
    note: str = ""
    graph: Optional[dict] = None
    starts: tuple = ()


@dataclass
class Outcome:
    sheet: Optional[Sheet]
    columns: list
    series: list
    graph: object
    plot: object = None

    def message(self, title):
        parts = []
        if self.sheet is not None:
            parts.append(f"sheet {self.sheet.name}")
        if self.columns:
            parts.append(f"{len(self.columns)} column{'s' if len(self.columns) != 1 else ''}")
        if self.series:
            parts.append(f"{len(self.series)} graph series")
        if self.plot is not None:
            parts.append(f"graph {self.plot.name}")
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
    plan = source.book.meta.get("doe") if op.design else None
    if plan:
        # The factor columns are not responses, so a design analysis starts from the other columns.
        skip = {"Run order", *(f["name"] for f in plan["factors"])}
        candidates = ([c for c in numeric if c.name not in skip] or [c for c in in_sheet if c.name not in skip]
                      or candidates)
    out, used = {}, []
    for spec in op.inputs:
        if spec.kind == "x":
            if source.graph is not None:
                col = source.x
            else:
                # The X of the first data column picked, as a graph of it would use.
                first = next((c for c in candidates if c.role != "X"), None)
                chosen = [c for c in numeric if c.role == "X"] or None
                col = (x_for(sheet.columns, first, chosen) if first is not None else None) or next(
                    (c for c in numeric if c.role == "X"), None) or next((c for c in in_sheet if c.role == "X"), None)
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


def design_for(project, chosen, index=None):
    """The DOE design of the book that holds the chosen columns."""
    index = index or ColumnIndex(project)
    for value in chosen.values():
        for col in (value if isinstance(value, list) else [value]):
            owner = index.owner.get(col.id) if col is not None else None
            if owner is not None and owner[0].meta.get("doe"):
                design = doe.from_meta(owner[0].meta["doe"])
                # Imported here because doe_ops imports this module.
                from xyplane.ui.doe_ops import check_table
                check_table(owner[0], design)
                return design
    raise AnalysisError("The input columns must be in a design table made with DOE > Create Design.")


def run_op(project, op, chosen, params, index=None, progress=None):
    """op.run(), with the design of the input book added for an operation that needs it. `progress` is the window
    that shows the Cancel dialog of a slow calculation; it raises background.Cancelled when the user cancels.
    The design is read here on the UI thread, so only the pure op.run goes to the worker thread."""
    if op.design:
        chosen = {**chosen, "design": design_for(project, chosen, index)}
    if progress is None:
        return op.run(chosen, params)
    return run_with_progress(progress, f"Calculating {op.title}…", op.run, chosen, params)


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
    return {"id": uuid.uuid4().hex, "op": op.id, "name": "", "sheet": source.sheet.id if source is not None else None,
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


def _graph_sheet_name(book, graph, record):
    """'Graph · Analysis' for the result sheet of an analysis started in a graph; None when that name is taken."""
    if graph is None or not (record or {}).get("name"):
        return None
    name = f"{graph.name} · {record['name']}"
    return None if name in {s.name for s in book.sheets} else name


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
            copy.deepcopy(book.meta.get("analyses")), copy.deepcopy(book.meta.get("doe")))


def _restore(book, graph, snap):
    sheets, settings, analyses, plan = snap
    restore_book(book, sheets)
    if graph is not None and settings is not None:
        graph.settings.clear()
        graph.settings.update(copy.deepcopy(settings))
    for key, value in (("analyses", analyses), ("doe", plan)):
        if value is None:
            book.meta.pop(key, None)
        else:
            book.meta[key] = copy.deepcopy(value)


def _show(window, book, graph, show=None):
    if show is not None and show in book.sheets:
        for editor in window.all_editors("book"):
            if isinstance(editor, SheetEditor) and editor.book is book:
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

def _report_columns(result):
    cols = []
    used = set()
    for name, values in result.tables:
        arr = to_array(values)
        cols.append(Column(_unique(name, used), arr, role="Label" if arr.dtype.kind == "U" else "Y"))
    if cols and result.note:
        cols[0].comments = result.note
    return cols


def _series_dict(book, sheet, x_ref, ycol, name, kind="line"):
    s = {"book": book.name, "sheet": sheet.name, "x": x_ref.name if x_ref else "", "y": ycol.name,
         "y_id": ycol.id, "kind": kind, "style": {"linewidth": 1.5}, "layer": 0, "name": name}
    if x_ref is not None:
        s["x_id"] = x_ref.id
    return s


def _plot_graph(window, book, sheet, spec):
    """A new Graph of columns of the result sheet, as the `graph` of a Result describes."""
    by_name = {c.name: c for c in sheet.columns}
    series = []
    for item in spec.get("series", []):
        xcol, ycol = by_name.get(item["x"]), by_name.get(item["y"])
        if xcol is None or ycol is None:
            continue
        series.append({"book": book.name, "sheet": sheet.name, "x": xcol.name, "y": ycol.name, "x_id": xcol.id,
                       "y_id": ycol.id, "kind": item.get("kind", "line"), "style": dict(item.get("style") or {}),
                       "layer": 0, "name": item.get("name", ycol.name)})
    layer = {k: spec[k] for k in ("x_title", "y_title", "x_scale", "y_scale") if spec.get(k)}
    settings = {"series": series, "layers": [layer]}
    if spec.get("stat_plot"):
        details = copy.deepcopy(spec["stat_plot"])
        details["columns"] = details.pop("column_ids", []) or [by_name[name].id for name in details.get("columns", [])]
        settings["stat_plot"] = details
    if spec.get("legend") is not None:
        settings["legend"] = {"show": spec["legend"]}
    return Graph(window.next_name(spec.get("name") or "Graph"), settings)


def _result_copy(window, graph, record, series):
    """The result graph of an analysis of `graph`: a copy of it, without its analyses, plus the result curves."""
    settings = copy.deepcopy(graph.settings)
    settings.pop("analyses", None)
    settings.setdefault("series", []).extend(copy.deepcopy(series))
    name = f"{graph.name} · {(record or {}).get('name') or 'Result'}"
    used, stack = set(), [window.project.root]
    while stack:
        for node in stack.pop().children:
            used.add(node.name)
            if isinstance(node, Folder):
                stack.append(node)
    if name in used:
        name = window.next_name(name)
    return Graph(name, settings)


def _update_result_copy(child, series, show, out, old_ids):
    """Bring the result curves of the result graph up to date. The other series and every style stay."""
    have = child.settings.setdefault("series", [])
    new_ids = {s["y_id"] for s in series}
    have[:] = [s for s in have if not (isinstance(s, dict) and s.get("y_id") in old_ids - new_ids)]
    present = {s.get("y_id") for s in have if isinstance(s, dict)}
    if show:
        have.extend(copy.deepcopy(s) for s in series if s["y_id"] not in present)
    return out


def result_graph(project, record):
    """The result graph from an earlier Apply, if it is still in the project."""
    graph_id = ((record or {}).get("outputs") or {}).get("graph")
    stack = [project.root]
    while graph_id and stack:
        for node in stack.pop().children:
            if isinstance(node, Folder):
                stack.append(node)
            elif isinstance(node, Graph) and node.id == graph_id:
                return node
    return None


def write(window, title, source, result, place="columns", sheet_name=None, prefix="Result", x_col=None,
          owner=None, record=None, applied=None, form=None, follow=True, show=True, plot=None):
    """Add the result to the source book: the tables as a new sheet, the curves as new columns of the source
    sheet (place 'columns') or in a new sheet (place 'sheet'). A graph source also gets the curves as series
    when `show` is True.

    With a `record` that was applied before, the columns it wrote are updated in place, so graph series that
    show them keep their style. The record then gets the ids of the columns and `applied`, and it joins the
    list of `owner` when it is not there yet. `form` (input ids, parameters, place) is stored into the record
    inside the same undo step, so saving the form and applying it undo together.
    `plot` (the `graph` of a Result) adds a new Graph of the result tables, in the same undo step."""
    if not result.tables and not result.curves:
        raise AnalysisError("The analysis gave no result.")
    if place not in ("columns", "sheet"):
        raise AnalysisError(f"Unknown output place: {place!r}")
    book, sheet, graph = source.book, source.sheet, source.graph
    existing = result_graph(window.project, record) if graph is None else None
    # An analysis of a graph leaves that graph as it is: its curves go to a copy, the result graph, under it.
    child = result_graph(window.project, record) if graph is not None else None
    child_series = []
    old_ids = {c.get("y") for c in ((record or {}).get("outputs") or {}).get("curves") or []}
    want_plot = plot is not None and graph is None and bool(result.tables)
    replace_plot = want_plot and existing is not None
    previous_sheet_id = ((record or {}).get("outputs") or {}).get("sheet")
    first = previous_sheet_id is None
    if want_plot and sheet_name and first and sheet_name in {s.name for s in book.sheets}:
        raise AnalysisError(f"The book already has a sheet named {sheet_name}.")

    def change():
        if form and record is not None:
            record.update(copy.deepcopy(form))
        old = (record or {}).get("outputs") or {}
        old_cols = dict(old.get("cols", {}))
        sheets = {s.id: s for s in book.sheets}
        holder = {c.id: c for s in book.sheets for c in s.columns}

        def sheet_for_new():
            name = sheet_name or _graph_sheet_name(book, graph, record) or next_sheet_name(book, prefix)
            if name in {s.name for s in book.sheets}:
                raise AnalysisError(f"The book already has a sheet named {name}.")
            created = Sheet(name, [])
            book.sheets.append(created)
            return created

        new_sheet = sheets.get(old.get("sheet"))
        if result.tables:
            cols = _report_columns(result)
            if new_sheet is None:
                new_sheet = sheet_for_new()
                new_sheet.columns = cols
            else:
                live = set(old_cols.values())
                if existing is not None:
                    previous = {c.name: c.id for c in new_sheet.columns if c.id not in live}
                    for c in cols:
                        c.id = previous.get(c.name, c.id)
                new_sheet.columns = cols + [c for c in new_sheet.columns if c.id in live]
        if new_sheet is not None and owner is not None and record is not None and not new_sheet.origin:
            # Ids, not names, so the link survives a rename and the .xyp round trip.
            new_sheet.origin = {"owner": owner.id, "record": record["id"], "app_version": __version__}
        if result.tables and new_sheet is not None and new_sheet.origin:
            origin = {k: v for k, v in new_sheet.origin.items() if k != "tables"}
            origin["app_version"] = __version__
            if result.starts:
                origin["tables"] = [c.id for c, (name, _) in zip(cols, result.tables) if name in result.starts]
            new_sheet.origin = origin
        added, series, new_cols, shown = [], [], {}, []
        target = None
        if result.curves:
            target = sheets.get(old.get("target")) if old else None
            if target is None:
                if place == "sheet":
                    new_sheet = new_sheet or sheet_for_new()
                    target = new_sheet
                    if owner is not None and record is not None and not new_sheet.origin:
                        new_sheet.origin = {"owner": owner.id, "record": record["id"], "app_version": __version__}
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
                shown.append({"y": ycol.id, "x": x_ref.id if x_ref is not None else None, "plot": bool(curve.plot),
                              "name": curve.long_name or curve.name})
                if graph is not None and show and curve.plot:
                    child_series.append(
                        _series_dict(book, target, x_ref, ycol, curve.long_name or curve.name, curve.kind))
        stale = {cid for key, cid in old_cols.items() if key not in new_cols}
        if stale:
            for s in book.sheets:
                s.columns = [c for c in s.columns if c.id not in stale]
            if graph is not None:
                graph.settings["series"] = [s for s in graph.settings.get("series", [])
                                            if not (isinstance(s, dict) and s.get("y_id") in stale)]
        node = _plot_graph(window, book, new_sheet, plot) if want_plot and new_sheet is not None else None
        if child is None and child_series:
            node = _result_copy(window, graph, record, child_series)
            series.extend(child_series)
        if replace_plot:
            # Keep the graph object and its layout when changing the statistical inputs or distribution.
            settings = node.settings
            old_layer = existing.settings.get("layers") or [{}]
            old_layer = old_layer[0]
            labels = ("x_title", "y_title")
            layer = {k: v for k, v in old_layer.items() if k not in labels}
            layer.update(settings["layers"][0])
            previous_series = {s.get("name"): s.get("style") for s in existing.settings.get("series", [])}
            for series_item in settings["series"]:
                style = previous_series.get(series_item.get("name"))
                if style is not None:
                    series_item["style"] = style
            existing.settings.update(series=settings["series"], layers=[layer, *(existing.settings.get("layers") or [])[1:]])
            existing.settings.pop("stat_plot", None)
            if "stat_plot" in settings:
                existing.settings["stat_plot"] = settings["stat_plot"]
            node = None
        if record is not None:
            record["outputs"] = {"sheet": new_sheet.id if new_sheet is not None else None,
                                 "target": target.id if target is not None else None, "cols": new_cols,
                                 "curves": shown}
            if node is not None:
                record["outputs"]["graph"] = node.id
            elif old.get("graph"):
                record["outputs"]["graph"] = old["graph"]
            record["applied"] = applied
            if owner is not None and not any(r is record for r in store(owner)):
                store(owner).append(record)
        return Outcome(new_sheet, added, series, graph, node)

    stack = window.undo_stack
    grouped = want_plot or graph is not None
    if grouped:
        stack.beginMacro(title)
    try:
        out = commit(window, title, book, existing if replace_plot else graph, change, follow)
        if out.plot is not None:
            folder = window.parent_folder(graph) if graph is not None else None
            window.push_add_nodes([out.plot], f"Plot {out.plot.name}", folder=folder)
        elif child is not None:
            commit(window, title, book, child,
                   lambda: _update_result_copy(child, child_series, show, out, old_ids), follow=False)
    finally:
        if grouped:
            stack.endMacro()
    if follow and out.plot is not None and graph is None:
        window.open_item(out.plot)
        return out
    if follow and out.plot is not None:
        window.open_item(out.plot, after=graph)
    if follow and graph is not None and out.sheet is not None and out.sheet.id != previous_sheet_id:
        editor = window.open_item(book, after=graph)
        if isinstance(editor, SheetEditor):
            editor.sheet_index = book.sheets.index(out.sheet)
            editor.after_restore()
    elif follow and out.plot is not None:
        # The analysed graph stays in front, so its ANALYSIS panel keeps the analysis for the next change.
        window.open_item(graph)
    return out


def set_show(window, owner, record_id, show, form=None):
    """Add the result curves of an applied analysis to its result graph (made when missing), or take them off, as
    one undo step. The result columns stay. `form` (the record fields of the panel form) is stored in the same
    step."""
    if not isinstance(owner, Graph):
        raise AnalysisError("Only an analysis of a graph shows its result on the graph.")
    record = find_record(owner, record_id)
    book, _ = find_sheet(window.project, record.get("sheet")) if record else (None, None)
    if book is None:
        raise AnalysisError("The sheet of the analysis no longer exists.")
    child = result_graph(window.project, record)
    made = []

    def change():
        live = find_record(owner, record_id)
        if form:
            live.update(copy.deepcopy(form))
        live["show"] = bool(show)
        shown = ((live.get("outputs") or {}).get("curves")) or []
        holder = {c.id: (s, c) for s in book.sheets for c in s.columns}
        wanted = []
        for item in shown:
            if item["plot"] and item["y"] in holder:
                target, ycol = holder[item["y"]]
                x_ref = holder[item["x"]][1] if item.get("x") in holder else None
                wanted.append(_series_dict(book, target, x_ref, ycol, item["name"]))
        if not show:
            # Results applied by earlier versions sit on the analysed graph itself.
            ids = {item["y"] for item in shown}
            series = owner.settings.setdefault("series", [])
            series[:] = [s for s in series if not (isinstance(s, dict) and s.get("y_id") in ids)]
        elif child is None and wanted:
            node = _result_copy(window, owner, live, wanted)
            live.setdefault("outputs", {})["graph"] = node.id
            made.append(node)
        return wanted

    text = "Show analysis on graph" if show else "Hide analysis from graph"
    ids = {item["y"] for item in ((record.get("outputs") or {}).get("curves")) or []}
    window.undo_stack.beginMacro(text)
    try:
        wanted = commit(window, text, book, owner, change, follow=False)
        if made:
            window.push_add_nodes(made, text, folder=window.parent_folder(owner))
        elif child is not None:
            commit(window, text, book, child,
                   lambda: _update_result_copy(child, wanted if show else [], show, None, ids), follow=False)
    finally:
        window.undo_stack.endMacro()
    return made[0] if made else child
