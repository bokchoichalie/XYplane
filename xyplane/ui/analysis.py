"""Analyze and Statistics menus.

install(window)   Register one command per analysis, fill the Analyze, Statistics, DOE and Reliability menus (with a
                  Recent submenu) and the Modify Design commands. It also creates the ANALYSIS panel
                  (window.analysis_panel). Call it after sheet.install and graph.install.
run_command(window, op)   The menu command: add the analysis of `op` in Preview state to the current graph or
                  book, open the ANALYSIS panel and show its form. Nothing is written until Apply.
execute(window, op_id, source, inputs=None, params=None, place='columns', sheet_name=None) -> Outcome
                  Create and apply an analysis without the panel. Numbers go to a new sheet of the source book,
                  curves to new columns (a graph source also gets them as series). One undo step.
apply_record(window, owner, record) -> Outcome    Calculate a record again and write the result. A record that
                  was applied before is updated in place.
status_of(project, record, index=None) -> 'Preview' | 'Applied' | 'Changed' | 'Error' | 'Input missing'
recalculate_book(window, book) -> int    Update the applied analyses that read `book` and whose input values changed.
                  install() registers it as a window.data_edit_hooks entry, so a sheet edit and the recalculation are
                  one undo step. Apply also recalculates the analyses that read its result, in the same step.
source_from_window(window) -> Source or None    The sheet selection or the graph in the current tab.
origin_info(project, sheet), show_source(window, sheet)   The source line of a result sheet, and its Show graph button:
                  go to the graph (record selected in the ANALYSIS panel) or the input sheet that started the analysis.

The records are kept in Graph.settings["analyses"] or Book.meta["analyses"] (see analysis_core). The operations are
listed in xyplane.ui.analysis_ops.OPS; the panel is in xyplane.ui.analysis_panel."""

import copy
import logging
import weakref

import numpy as np
from shiboken6 import isValid

from xyplane.calc import doe
from xyplane.model import Book, Folder, Graph, Sheet
from xyplane.plot.data import ColumnIndex
from xyplane.ui import doe_ops
from xyplane.ui.analysis_core import (
    AnalysisError, Outcome, Source, check_inputs, commit, default_inputs, edit_records, find_record, fingerprint,
    find_sheet, graph_source, name_record, new_record, record_source, records, resolve_inputs, result_graph, run_op,
    set_show, store, write,
)
from xyplane.ui.analysis_ops import OPS, SUBMENUS
from xyplane.ui.background import Cancelled
from xyplane.ui.analysis_panel import AnalysisPanel
from xyplane.ui.analysis_picker import AnalysisPicker
from xyplane.ui.commands import Command
from xyplane.ui.graph import GraphEditor
from xyplane.ui.sheet import SheetEditor, refresh_book_editors

__all__ = ["AnalysisError", "Outcome", "Source", "OPS", "apply_record", "execute", "install", "origin_info",
           "recalculate_book", "run_command", "set_show", "show_source", "source_from_window", "status_of"]

log = logging.getLogger(__name__)

RECENT_LIMIT = 8
# The menu history of each window. It lives here, not on the window, so the window class stays free of it.
_recent = weakref.WeakKeyDictionary()


def sheet_source(book, sheet, columns=None):
    return Source(book, sheet, list(sheet.columns if columns is None else columns))


def source_from_window(window):
    """The Source of the current tab: the selected columns of a sheet, or the selected series of a graph.
    None when the tab is neither. Raises AnalysisError when the graph has no usable series."""
    editor = window.current_editor()
    if isinstance(editor, GraphEditor):
        target = editor.target
        return graph_source(window.project, editor.graph, target[1] if target and target[0] == "series" else None)
    if getattr(editor, "editor_kind", None) == "book":
        book, sheet, columns = editor.selected_columns()
        if isinstance(book, Book):
            return Source(book, sheet, list(columns))
    return None


def _owner(source):
    return source.graph if source.graph is not None else source.book


def status_of(project, record, index=None):
    op = OPS.get(record.get("op"))
    applied = record.get("applied")
    if op is None:
        return "Unknown"
    if applied is None:
        return "Preview"
    index = index or ColumnIndex(project)
    try:
        resolve_inputs(op, record.get("inputs", {}), index)
    except AnalysisError:
        return "Input missing"
    current = fingerprint(op, record, index)
    if current == applied["fingerprint"]:
        return "Applied"
    error = record.get("error")
    return "Error" if error and error.get("fingerprint") == current else "Changed"


def apply_record(window, owner, record, chosen=None, form=None, follow=True, cascade=True, background=True):
    """Run the analysis of `record` and write the result. `form` (inputs, params, place, sheet_name) replaces
    those fields of the record in the same undo step. With `cascade`, applied analyses that read the columns of
    the result are recalculated inside the same undo step. `follow` False keeps the open sheet tab where it is.
    `background` False runs the calculation on the UI thread, for a recalculation inside the undo macro of a
    data edit that must not be cancelled half way. A slow calculation otherwise shows a progress dialog; Cancel
    raises AnalysisError and changes nothing.
    Raises AnalysisError (or the calc module's ValueError) and changes nothing on failure."""
    op = OPS.get(record.get("op"))
    if op is None:
        raise AnalysisError("This analysis is not available in this version.")
    view = {**record, **copy.deepcopy(form)} if form else record
    index = ColumnIndex(window.project)
    if op.make is not None:
        return _apply_make(window, owner, record, op, view, form, index)
    chosen = chosen or resolve_inputs(op, view.get("inputs", {}), index)
    check_inputs(op, chosen)
    try:
        result = run_op(window.project, op, chosen, op.resolve(view.get("params")), index,
                        window if background else None)
    except Cancelled:
        window.status_message("Calculation cancelled")
        raise AnalysisError("Calculation cancelled") from None
    source = record_source(window.project, owner, view, chosen)
    previous = result_graph(window.project, record)
    plot = result.graph
    if previous is not None and plot is not None and "stat_plot" not in plot and "stat_plot" not in previous.settings:
        plot = None
    applied = {"fingerprint": fingerprint(op, view, index), "inputs": copy.deepcopy(view["inputs"]),
               "params": copy.deepcopy(view["params"])}
    # Only a record that wrote columns before can have readers. The macro starts after the calculation, so a
    # failed Apply leaves no empty step on the stack.
    written = set((record.get("outputs") or {}).get("cols", {}).values())
    macro = cascade and bool(written) and any(
        r.get("id") != record.get("id") and written & _input_ids(r) for o in _owners(window.project) for r in records(o))
    stack = window.undo_stack
    if macro:
        stack.beginMacro(op.title)
    try:
        outcome = write(window, op.title, source, result, view.get("place", "columns"), view.get("sheet_name"),
                        op.prefix, chosen.get("x"), owner, record, applied, form, follow,
                        view.get("show", True), plot)
        record.pop("error", None)
        if macro:
            recalculate_book(window, source.book, skip={record["id"]})
    finally:
        if macro:
            stack.endMacro()
    window.status_message(outcome.message(op.title))
    return outcome


def _find_book(project, book_id):
    return next((o for o in _owners(project) if isinstance(o, Book) and o.id == book_id), None) if book_id else None


def _apply_make(window, owner, record, op, view, form, index):
    """Run an operation that builds a book (a DOE plan). The record lives in the new book, so its Apply again
    updates that book. The record and the book change in one undo step."""
    existing = _find_book(window.project, (record.get("outputs") or {}).get("book"))
    made = doe_ops.make_design(op, op.resolve(view.get("params")), existing)
    applied = {"fingerprint": fingerprint(op, view, index), "inputs": {}, "params": copy.deepcopy(view["params"])}
    with window.undo_stack.group_changes(op.title):
        if existing is not None:
            book, note = _update_design(window, owner, record, op, existing, made, form, applied)
        else:
            book = _create_design(window, owner, record, op, made, form, applied)
            note = f"created {book.name}"
    window.open_item(book)
    window.status_message(f"{op.title}: {note}")
    return Outcome(book.sheets[0], list(made.columns), [], None)


def _create_design(window, owner, record, op, made, form, applied):
    book = Book(window.next_name(made.prefix), [Sheet(made.sheet_name, made.columns)], meta=made.meta)
    final = {**copy.deepcopy(record), **copy.deepcopy(form or {}), "outputs": {"book": book.id}, "applied": applied}
    if owner is not None and find_record(owner, record.get("id")) is not None:
        # The preview record leaves its temporary owner; the new book keeps the record from now on.
        def drop(recs):
            recs[:] = [r for r in recs if r.get("id") != record["id"]]

        edit_records(window, owner, f"Add {op.title}", drop)
    window.push_add_nodes([book], f"Create {book.name}")
    commit(window, op.title, book, None, lambda: store(book).append(final), follow=False)
    return book


def _update_design(window, owner, record, op, book, made, form, applied):
    """Replace the design of `book` in place. Returns (book, status text)."""
    sheet = book.sheets[0]
    old = doe.from_meta(book.meta["doe"])
    old_names = [doe_ops.RUN_ORDER, *old.names]
    by_name = {c.name: c for c in reversed(sheet.columns)}
    old_cols = [by_name.get(n) for n in old_names]
    others = [c for c in sheet.columns if not any(c is o for o in old_cols)]
    occupied = {c.name for c in others}
    for factor in made.columns[1:-1]:
        if factor.name in occupied:
            raise AnalysisError(f"A column named {factor.name!r} already exists. Use a different factor name.")
    n_new = len(made.columns[0].values)
    same = old.n_runs == n_new

    def fields(target):
        if form:
            target.update(copy.deepcopy(form))
        target["outputs"] = {"book": book.id}
        target["applied"] = applied

    def change():
        # Column objects keep their ids, so analyses that read them stay linked.
        designed = []
        for j, col in enumerate(made.columns[:-1]):
            keep = old_cols[j] if j < len(old_cols) else None
            if keep is None:
                designed.append(col)
                continue
            keep.name, keep.values, keep.role = col.name, col.values, col.role
            designed.append(keep)
        if not same:
            for c in others:
                c.values = np.full(n_new, np.nan) if c.is_numeric else np.full(n_new, "", dtype=str)
        if not any(c.name == doe_ops.RESPONSE for c in others):
            others.append(made.columns[-1])
        sheet.columns = designed + others
        book.meta["doe"] = copy.deepcopy(made.meta["doe"])
        live = find_record(book, record.get("id"))
        if live is not None:
            fields(live)

    if owner is not None and owner is not book and find_record(owner, record.get("id")) is not None:
        edit_records(window, owner, f"Update {op.title}",
                     lambda recs: [fields(r) for r in recs if r.get("id") == record["id"]])
    commit(window, op.title, book, None, change, follow=False)
    note = (f"updated {book.name}, Response values kept" if same else
            f"updated {book.name}, Response values cleared because the number of runs changed "
            f"from {old.n_runs} to {n_new}")
    return book, note


# Recalculation: an applied analysis follows its input columns.

def _input_ids(record):
    out = set()
    for value in (record.get("inputs") or {}).values():
        out.update(value if isinstance(value, list) else [value])
    out.discard(None)
    return out


def _owners(project):
    out, stack = [], [project.root]
    while stack:
        for node in stack.pop().children:
            if isinstance(node, Folder):
                stack.append(node)
            elif isinstance(node, (Graph, Book)):
                out.append(node)
    return out


# Source of a result sheet

def origin_info(project, sheet):
    """Return the source line, the source record and its analysis title for a result sheet."""
    origin = getattr(sheet, "origin", None)
    if not origin:
        return None
    owner = next((o for o in _owners(project) if o.id == origin.get("owner")), None)
    record = find_record(owner, origin.get("record")) if owner is not None else None
    if record is None:
        return {"alive": False, "text": "Source deleted", "owner": None, "record": None}
    book, input_sheet = find_sheet(project, record.get("sheet"))
    if isinstance(owner, Book) and input_sheet is None:
        return {"alive": False, "text": "Source deleted", "owner": None, "record": None}
    text = f"From {owner.name}"
    if input_sheet is not None:
        index = ColumnIndex(project)
        names = []
        for value in (record.get("inputs") or {}).values():
            for cid in (value if isinstance(value, list) else [value]):
                col = index.by_id.get(cid) if cid else None
                if col is not None and col.name not in names:
                    names.append(col.name)
        text += f" · {input_sheet.name}" + (f" ({', '.join(names)})" if names else "")
    op = OPS.get(record.get("op"))
    return {"alive": True, "text": text, "owner": owner, "record": record,
            "analysis_title": op.title if op is not None else None}


def show_source(window, sheet):
    """Go to the source of a result sheet: the graph tab with the record selected in the ANALYSIS panel, or the
    input sheet of the book. Returns False when the source is gone."""
    info = origin_info(window.project, sheet)
    if info is None or not info["alive"]:
        return False
    owner, record = info["owner"], info["record"]
    if isinstance(owner, Book):
        _, input_sheet = find_sheet(window.project, record.get("sheet"))
        editor = window.open_item(owner)
        if isinstance(editor, SheetEditor) and input_sheet in owner.sheets:
            editor.sheet_index = owner.sheets.index(input_sheet)
            refresh_book_editors(window, owner)
    else:
        window.open_item(owner)
    window.analysis_panel.show_record(owner, record["id"])
    return True


def _is_stale(op, record, index):
    """True when the input values changed since the last Apply and the user has no pending form edit. A form
    edit waits for Apply, which reads the fresh values anyway. A failed recalculation is not tried again for
    the same input values."""
    applied = record.get("applied")
    if op is None or applied is None:
        return False
    if record.get("inputs") != applied.get("inputs") or record.get("params") != applied.get("params"):
        return False
    try:
        resolve_inputs(op, record.get("inputs", {}), index)
    except AnalysisError:
        return False
    current = fingerprint(op, record, index)
    error = record.get("error")
    return current != applied["fingerprint"] and not (error and error.get("fingerprint") == current)


def _mark_error(window, owner, record_id, message):
    live = find_record(owner, record_id)
    op = OPS.get(live.get("op")) if live is not None else None
    if op is not None:
        live["error"] = {"fingerprint": fingerprint(op, live, ColumnIndex(window.project)), "message": message}


def recalculate_book(window, book, skip=()):
    """Recalculate the applied analyses that read a column of `book` and whose input values changed. The calls
    push their steps on the undo stack, so call it inside the macro of the command that changed the data.
    Each record runs at most once, in repeated passes so a result that feeds another analysis is followed. A
    record that is stale again after its own run belongs to a cycle and gets the Error state, so nothing
    runs again until its inputs change. A failure marks the record Error and keeps its result columns.
    `skip` holds record ids that were just applied. Returns the number of records recalculated."""
    project = window.project
    ids = {c.id for s in book.sheets for c in s.columns}
    candidates = [(owner, rec["id"]) for owner in _owners(project) for rec in records(owner)
                  if _input_ids(rec) & ids]
    if not candidates:
        return 0
    ran, done, progress = [], set(skip), True
    while progress:
        progress = False
        index = ColumnIndex(project)
        for owner, record_id in candidates:
            rec = find_record(owner, record_id)
            if record_id in done or rec is None or not _is_stale(OPS.get(rec.get("op")), rec, index):
                continue
            done.add(record_id)
            progress = True
            op = OPS[rec["op"]]
            try:
                apply_record(window, owner, rec, follow=False, cascade=False, background=False)
                ran.append((owner, record_id))
            except Exception as e:
                if not isinstance(e, ValueError):
                    log.exception("analysis %s failed", op.id)
                _mark_error(window, owner, record_id, str(e) or type(e).__name__)
                window.status_message(f"{op.title}: {e}")
            index = ColumnIndex(project)
    index = ColumnIndex(project)
    for owner, record_id in ran:
        rec = find_record(owner, record_id)
        if rec is not None and _is_stale(OPS.get(rec.get("op")), rec, index):
            _mark_error(window, owner, record_id, "The analysis depends on its own result.")
    panel = getattr(window, "analysis_panel", None)
    if panel is not None:
        panel.refresh()
    return len(ran)


def execute(window, op_id, source, inputs=None, params=None, place="columns", sheet_name=None):
    """Create the analysis `op_id` and apply it. `inputs` maps the Op input keys to Columns (missing keys take
    the selection defaults). Raises AnalysisError (or the calc module's ValueError) and changes nothing on failure."""
    op = OPS[op_id]
    if source is None and op.make is None:
        raise AnalysisError("Open a sheet or a graph first.")
    chosen = default_inputs(op, source) if source is not None else {}
    chosen.update(inputs or {})
    check_inputs(op, chosen)
    owner = _owner(source) if source is not None else None
    record = new_record(op, source, chosen, params, place, sheet_name)
    if owner is not None:
        name_record(owner, op, record)
    else:
        record["name"] = f"{op.title} 1"
    return apply_record(window, owner, record, chosen)


def create_preview(window, op):
    """Add `op` with default values to the current graph or book. Returns (owner, record), or None with a
    message in the status bar when there is nothing to analyze."""
    try:
        source = source_from_window(window)
    except AnalysisError as e:
        if op.make is None:
            window.status_message(str(e))
            return None
        source = None
    if source is None and op.make is not None:
        # A design needs no input. The preview waits in any book until Apply moves its record to the new book.
        book = next((o for o in _owners(window.project) if isinstance(o, Book) and o.sheets), None)
        source = sheet_source(book, book.sheets[0]) if book is not None else None
        if source is None:
            record = new_record(op, None, {}, {})
            record["name"] = f"{op.title} 1"
            return None, record
    if source is None:
        window.status_message("Open a sheet or a graph first.")
        return None
    owner = _owner(source)
    record = new_record(op, source, default_inputs(op, source), {})
    name_record(owner, op, record)
    edit_records(window, owner, f"Add {op.title}", lambda recs: recs.append(record))
    return owner, record


def run_command(window, op):
    """Show the analysis of `op` in the ANALYSIS panel. The form starts with the selection and the defaults."""
    panel = getattr(window, "analysis_panel", None)
    was_busy = panel._busy if panel is not None else False
    if panel is not None:
        panel._busy = True
    try:
        made = create_preview(window, op)
    finally:
        if panel is not None:
            panel._busy = was_busy
    if made is None:
        return None
    owner, record = made
    recent = _recent.setdefault(window, [])
    if op.id in recent:
        recent.remove(op.id)
    recent.insert(0, op.id)
    del recent[RECENT_LIMIT:]
    panel = window.analysis_panel
    if owner is None:
        panel.show_draft(record)
    else:
        panel.show_record(owner, record["id"])
    return record


def _available(window, op=None):
    if op is not None and op.make is not None:
        return True
    editor = window.current_editor()
    if isinstance(editor, GraphEditor):
        return bool(editor.graph.settings.get("series"))
    return getattr(editor, "editor_kind", None) == "book"


def _fill_recent(window, menu, menu_name):
    menu.clear()
    ids = [i for i in _recent.get(window, []) if OPS[i].menu[0] == menu_name]
    for op_id in ids:
        menu.addAction(window.commands.action(f"analysis.{op_id}"))
    if not ids:
        menu.addAction("No recent analyses").setEnabled(False)


def open_picker(window):
    """Show the analysis picker. Start opens the chosen analysis as the menu command would."""
    picker = getattr(window, "analysis_picker", None)
    if picker is None or not isValid(picker):
        picker = AnalysisPicker(window, lambda op: run_command(window, op), lambda op: _available(window, op))
        window.analysis_picker = picker
        window.current_editor_changed.connect(picker.refresh)
    shown = picker.isVisible()
    picker.show()
    if shown:
        picker.refresh()
    picker.raise_()
    return picker


def install(window):
    """Register the analysis commands and show them in the Analyze, Statistics, DOE and Reliability menus,
    and put the ANALYSIS panel into the window."""
    reg = window.commands.register
    reg(Command("analysis.browse", "Browse Analyses…", "Nonlinear_Fit", "",
                "Choose an analysis by its picture and set it up step by step", lambda: open_picker(window)))
    for menu_name in ("Analyze", "Statistics"):
        window.add_to_menu(menu_name, "analysis.browse")
        window.menu(menu_name).addSeparator()
    submenus = {}
    for menu_name, groups in SUBMENUS.items():
        for group in groups:
            submenus[menu_name, group] = window.menu(menu_name).addMenu(group)
        recent = submenus[menu_name, "Recent"]
        recent.aboutToShow.connect(lambda m=recent, n=menu_name: _fill_recent(window, m, n))
        _fill_recent(window, recent, menu_name)
    for op in OPS.values():
        command_id = f"analysis.{op.id}"
        reg(Command(command_id, f"{op.title}…", "", "", op.tip,
                    lambda o=op: run_command(window, o), lambda o=op: _available(window, o)))
        menu_name, group = op.menu
        target = window.menu(menu_name)
        if group is not None:
            if op.menu not in submenus:
                submenus[op.menu] = target.addMenu(group)
            target = submenus[op.menu]
        target.addAction(window.commands.action(command_id))
    doe_ops.install_modify(window, submenus["DOE", "Modify Design"])

    window.analysis_panel = AnalysisPanel(window, apply_record, status_of)
    window.analysis_panel.follow_editor()
    window.data_edit_hooks.append(lambda book: recalculate_book(window, book))
    window.commands.refresh()
