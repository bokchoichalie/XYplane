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

The records are kept in Graph.settings["analyses"] or Book.meta["analyses"] (see analysis_core). The operations are
listed in xyplane.ui.analysis_ops.OPS; the panel is in xyplane.ui.analysis_panel."""

import copy
import logging
import weakref

from xyplane.model import Book, Folder, Graph, Sheet
from xyplane.plot.data import ColumnIndex
from xyplane.ui import doe_ops
from xyplane.ui.analysis_core import (
    AnalysisError, Outcome, Source, check_inputs, commit, default_inputs, edit_records, find_record, fingerprint,
    graph_exists, graph_source, name_record, new_record, record_source, records, resolve_inputs, run_op, set_show,
    store, write,
)
from xyplane.ui.analysis_ops import OPS, SUBMENUS
from xyplane.ui.analysis_panel import AnalysisPanel
from xyplane.ui.commands import Command
from xyplane.ui.graph import GraphEditor

__all__ = ["AnalysisError", "Outcome", "Source", "OPS", "apply_record", "execute", "install", "recalculate_book",
           "run_command", "set_show", "source_from_window", "status_of"]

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


def apply_record(window, owner, record, chosen=None, form=None, follow=True, cascade=True):
    """Run the analysis of `record` and write the result. `form` (inputs, params, place, sheet_name) replaces
    those fields of the record in the same undo step. With `cascade`, applied analyses that read the columns of
    the result are recalculated inside the same undo step. `follow` False keeps the open sheet tab where it is.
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
    result = run_op(window.project, op, chosen, op.resolve(view.get("params")), index)
    source = record_source(window.project, owner, view, chosen)
    plot = None if graph_exists(window.project, record) else result.graph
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


def _apply_make(window, owner, record, op, view, form, index):
    """Run an operation that builds a new book (a DOE plan). The record and the new book go in one undo step."""
    if not isinstance(owner, Book):
        raise AnalysisError("Open a sheet first.")
    made = op.make(op.resolve(view.get("params")))
    book = Book(window.next_name(made.prefix), [Sheet(made.sheet_name, made.columns)], meta=made.meta)
    applied = {"fingerprint": fingerprint(op, view, index), "inputs": {}, "params": copy.deepcopy(view["params"])}

    def change():
        if form:
            record.update(copy.deepcopy(form))
        record["outputs"] = {"book": book.id}
        record["applied"] = applied
        if not any(r is record for r in store(owner)):
            store(owner).append(record)

    stack = window.undo_stack
    stack.beginMacro(op.title)
    try:
        commit(window, op.title, owner, None, change, follow=False)
        window.push_add_nodes([book], f"Create {book.name}")
    finally:
        stack.endMacro()
    window.open_item(book)
    window.status_message(f"{op.title}: created {book.name}")
    return Outcome(book.sheets[0], list(made.columns), [], None)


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
                apply_record(window, owner, rec, follow=False, cascade=False)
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
    chosen = default_inputs(op, source)
    chosen.update(inputs or {})
    check_inputs(op, chosen)
    owner = _owner(source)
    record = new_record(op, source, chosen, params, place, sheet_name)
    name_record(owner, op, record)
    return apply_record(window, owner, record, chosen)


def create_preview(window, op):
    """Add `op` with default values to the current graph or book. Returns (owner, record), or None with a
    message in the status bar when there is nothing to analyze."""
    try:
        source = source_from_window(window)
    except AnalysisError as e:
        window.status_message(str(e))
        return None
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
    made = create_preview(window, op)
    if made is None:
        return None
    owner, record = made
    recent = _recent.setdefault(window, [])
    if op.id in recent:
        recent.remove(op.id)
    recent.insert(0, op.id)
    del recent[RECENT_LIMIT:]
    panel = window.analysis_panel
    panel.set_owner(owner)
    panel.select(record["id"])
    window.expand_analysis(True)
    return record


def _available(window, op=None):
    editor = window.current_editor()
    if isinstance(editor, GraphEditor):
        return (op is None or op.make is None) and bool(editor.graph.settings.get("series"))
    return getattr(editor, "editor_kind", None) == "book"


def _fill_recent(window, menu, menu_name):
    menu.clear()
    ids = [i for i in _recent.get(window, []) if OPS[i].menu[0] == menu_name]
    for op_id in ids:
        menu.addAction(window.commands.action(f"analysis.{op_id}"))
    if not ids:
        menu.addAction("No recent analyses").setEnabled(False)


def install(window):
    """Register the analysis commands and show them in the Analyze, Statistics, DOE and Reliability menus,
    and put the ANALYSIS panel into the window."""
    reg = window.commands.register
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
        # A group of None puts the item straight into the menu, after its submenus.
        target = submenus[op.menu] if op.menu[1] is not None else window.menu(op.menu[0])
        target.addAction(window.commands.action(command_id))
    doe_ops.install_modify(window, submenus["DOE", "Modify Design"])

    window.analysis_panel = AnalysisPanel(window, apply_record, status_of)
    window.analysis_panel.follow_editor()
    window.data_edit_hooks.append(lambda book: recalculate_book(window, book))
    window.commands.refresh()
