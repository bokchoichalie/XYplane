"""Analyze and Statistics menus.

install(window)   Register one command per analysis, fill the Analyze and Statistics menus (with a Recent submenu)
                  and give DOE and Reliability a "Not available yet" entry. It also creates the ANALYSIS panel
                  (window.analysis_panel). Call it after sheet.install and graph.install.
run_command(window, op)   The menu command: add the analysis of `op` in Preview state to the current graph or
                  book, open the ANALYSIS panel and show its form. Nothing is written until Apply.
execute(window, op_id, source, inputs=None, params=None, place='columns', sheet_name=None) -> Outcome
                  Create and apply an analysis without the panel. Numbers go to a new sheet of the source book,
                  curves to new columns (a graph source also gets them as series). One undo step.
apply_record(window, owner, record) -> Outcome    Calculate a record again and write the result. A record that
                  was applied before is updated in place.
status_of(project, record, index=None) -> 'Preview' | 'Applied' | 'Changed' | 'Input missing'
source_from_window(window) -> Source or None    The sheet selection or the graph in the current tab.

The records are kept in Graph.settings["analyses"] or Book.analyses (see analysis_core). The operations are
listed in xyplane.ui.analysis_ops.OPS; the panel is in xyplane.ui.analysis_panel."""

import copy
import weakref

from xyplane.model import Book
from xyplane.plot.data import ColumnIndex
from xyplane.ui.analysis_core import (
    AnalysisError, Outcome, Source, check_inputs, default_inputs, edit_records, fingerprint, graph_source, name_record,
    new_record, record_source, resolve_inputs, write,
)
from xyplane.ui.analysis_ops import OPS, SUBMENUS
from xyplane.ui.analysis_panel import AnalysisPanel
from xyplane.ui.commands import Command
from xyplane.ui.graph import GraphEditor

__all__ = ["AnalysisError", "Outcome", "Source", "OPS", "apply_record", "execute", "install", "run_command",
           "source_from_window", "status_of"]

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
    return "Applied" if fingerprint(op, record, index) == applied["fingerprint"] else "Changed"


def apply_record(window, owner, record, chosen=None):
    """Run the analysis of `record` with its form values and write the result. Raises AnalysisError (or the calc
    module's ValueError) and changes nothing on failure."""
    op = OPS.get(record.get("op"))
    if op is None:
        raise AnalysisError("This analysis is not available in this version.")
    index = ColumnIndex(window.project)
    chosen = chosen or resolve_inputs(op, record.get("inputs", {}), index)
    check_inputs(op, chosen)
    result = op.run(chosen, op.resolve(record.get("params")))
    source = record_source(window.project, owner, record, chosen)
    applied = {"fingerprint": fingerprint(op, record, index), "inputs": copy.deepcopy(record["inputs"]),
               "params": copy.deepcopy(record["params"])}
    outcome = write(window, op.title, source, result, record.get("place", "columns"), record.get("sheet_name"),
                    op.prefix, chosen.get("x"), owner, record, applied)
    window.status_message(outcome.message(op.title))
    return outcome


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


def _available(window):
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
                    lambda o=op: run_command(window, o), lambda: _available(window)))
        submenus[op.menu].addAction(window.commands.action(command_id))

    for command_id, menu_name in (("doe.unavailable", "DOE"), ("reliability.unavailable", "Reliability")):
        reg(Command(command_id, "Not available yet", "", "", f"{menu_name} analysis comes in a later version",
                    lambda n=menu_name: window.status_message(f"{n} is not available yet."), False))
        window.add_to_menu(menu_name, command_id)

    window.analysis_panel = AnalysisPanel(window, apply_record, status_of)
    window.analysis_panel.follow_editor()
    window.commands.refresh()
