"""The page's script interface: a tool that drives the browser tab calls `xyplane.call(name, args)` and gets
JSON back (web/README.md, "Driving the page from a script").

The tools work on the open window. The data and graph tools take the checks and the error texts of the background
mode (xyplane.headless) and enter each change as one Undo step. Commands go the way those of an outside MCP
client go on the desktop, so a command that writes or deletes waits for the approval card in the window.
No tool returns cell values.
"""

import inspect
import logging
from concurrent.futures import Future

from PySide6.QtWidgets import QApplication

from xyplane import headless
from xyplane.headless import HeadlessError
from xyplane.model import Book, Folder, Graph
from xyplane.ui.assistant import Assistant
from xyplane.ui.assistant import summary as window_summary
from xyplane.ui.graph import push_settings

ABOUT = ("XYplane in the browser. The tools work on the open window, and each change is one Undo step. "
         "Typical flow: add_data, make_graph, then set_axis and set_title; look at the page to check the graph. "
         "A book or graph is named by its id or, when the name is unique, by its name. "
         "A result with 'error' says what to fix. {'status': 'busy'} means a dialog or a menu is open, or a "
         "request waits for the user's approval in the window.")
CONTEXT_KEYS = ("editor", "active_book", "sheet", "selected_columns", "graph", "tree_selection")


class _Client:
    """What the Assistant keeps of an outside client: the outcomes of its approval requests."""

    def __init__(self):
        self.approvals = {}

    def record(self, ticket, result):
        self.approvals[ticket] = result
        if len(self.approvals) > 32:
            del self.approvals[next(iter(self.approvals))]


_CLIENT = _Client()


def _ask_window(window, action, argument=None):
    """The answer the window gives an outside MCP client."""
    chat = window.findChild(Assistant)
    answer = Future()
    running, chat.mcp = chat.mcp, _CLIENT
    try:
        chat.handle_mcp((_CLIENT, action, argument, answer))
    finally:
        chat.mcp = running
    return answer.result(0)


def _busy(window):
    chat = window.findChild(Assistant)
    return (chat.job is not None or chat.pending is not None or chat.executing
            or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None)


def _on_project(window):
    """The background mode on the window's own project, for its lookups and its edits."""
    session = headless.Session()
    session.project = window.project
    return session


def _take(folder, node_id):
    """Remove a node from the tree under `folder`. Returns (node, the folder that held it)."""
    for index, child in enumerate(folder.children):
        if child.id == node_id:
            return folder.children.pop(index), folder
        if isinstance(child, Folder):
            found = _take(child, node_id)
            if found:
                return found
    return None


def _edit_graph(window, graph, text, edit):
    """Run an edit of the background mode on a copy of the graph's settings, and enter the result as one Undo
    step. `edit(session, graph_id)` gets a session that holds that copy beside the items of the project."""
    node = _on_project(window)._find(Graph, graph, "graph")

    def on_copy(settings):
        scratch = headless.Session()
        copied = Graph(node.name, settings)
        scratch.project.root.children = [copied, *window.project.root.children]
        edit(scratch, copied.id)

    push_settings(window, node, text, on_copy)
    return {"status": "ok"}


def project_summary(window):
    summary = _on_project(window).summary()
    summary["path"] = str(window.project_path) if window.project_path else None
    summary["unsaved_changes"] = bool(window.isWindowModified())
    shown = window_summary(window, False)
    summary["current"] = {key: shown[key] for key in CONTEXT_KEYS}
    return summary


def plot_kinds(window):
    return headless.Session.plot_kinds()


def add_data(window, columns, name=None, units=None, roles=None):
    scratch = headless.Session()
    book_id = scratch.add_book(name or window.next_name("Book"), columns, units=units, roles=roles)
    book, _folder = _take(scratch.project.root, book_id)
    window.push_add_nodes([book], f"Add {book.name}")
    window.open_item(book)
    return {"book": book.id}


def make_graph(window, book, y=None, x=None, kind="line", name=None, sheet=None, z=None, label=None, yerr=None,
               options=None):
    graph_id = _on_project(window).plot(book, x, y, kind=kind, name=name, sheet=sheet, z=z, label=label, yerr=yerr,
                                        options=options)
    # The background mode put the graph into the tree itself. It goes in again as a step Undo can take back.
    graph, folder = _take(window.project.root, graph_id)
    window.push_add_nodes([graph], f"Plot {graph.name}", folder=folder)
    window.open_item(graph)
    window.status_message(f"Created {graph.name}")
    return {"graph": graph.id}


def set_axis(window, graph, axis, minimum=None, maximum=None, log=None, title=None):
    return _edit_graph(window, graph, "Set axis", lambda session, name: session.set_axis(
        name, axis, minimum=minimum, maximum=maximum, log=log, title=title))


def set_title(window, graph, text):
    return _edit_graph(window, graph, "Set title", lambda session, name: session.set_title(name, text))


def get_format(window, graph):
    return _on_project(window).get_format(graph)


def set_format(window, graph, changes):
    return _edit_graph(window, graph, "Format graph", lambda session, name: session.set_format(name, changes))


def list_analyses(window, query=""):
    return headless.Session.list_analyses(query)


def run_analysis(window, analysis, item=None, inputs=None, params=None, sheet=None, series=None, update=None):
    session = _on_project(window)
    session._window = window
    result = session.run_analysis(analysis, item, inputs=inputs, params=params, sheet=sheet, series=series,
                                  update=update)
    # The numbers stay on the page, like the cell values.
    return {key: result[key] for key in ("analysis", "sheet", "columns", "graph", "book") if key in result}


def open_item(window, item):
    window.open_item(_on_project(window)._find((Graph, Book), item, "graph or book"))
    return {"status": "ok"}


def list_commands(window):
    return _ask_window(window, "list_commands")


def run_commands(window, commands):
    if not isinstance(commands, list):
        raise HeadlessError("commands must be a list of objects.")
    return _ask_window(window, "run_commands", commands)


def approval_status(window, ticket):
    return _ask_window(window, "approval_status", ticket)


# name: (function, whether it changes the project itself, description)
TOOLS = {
    "project_summary": (project_summary, False,
                        "Books (id, name, sheets, columns with unit, role and length), graphs (id, name, series), "
                        "the file path, unsaved_changes, and 'current': what is open and selected in the window."),
    "plot_kinds": (plot_kinds, False, "The graph kinds make_graph accepts: kind, label, category, the columns it needs, "
                                      "and its options with the default and the allowed values."),
    "add_data": (add_data, True,
                 "Add a book with one sheet and open it. columns: {column name: list of numbers}, in sheet order "
                 "(null is an empty cell; a list with text stays text). The first column is X and the others are "
                 "Y unless roles says otherwise (X, Y, Z, YErr, Label). units and roles: {column: value} or lists "
                 "in column order. Returns {book: id}. "
                 "Example: {name: 'Tensile', columns: {Strain: [0, 0.1, 0.2], Stress: [0, 210, 320]}, "
                 "units: {Stress: 'MPa'}}."),
    "make_graph": (make_graph, True,
                   "Plot column(s) y (a name or a list of names) against column x of a book, and open the graph. "
                   "Without x the sheet's X column is used. kind comes from plot_kinds (default 'line'), which says "
                   "what columns it needs. yerr pairs with y in order. z is the height or color of a contour, "
                   "heatmap or 3D kind, and label a text column. options are those of the kind, or for a kind of "
                   "series the series keys of set_format. sheet is a sheet name (default: the first). "
                   "Returns {graph: id}. "
                   "Example: {book: 'Tensile', x: 'Strain', y: 'Stress', kind: 'scatter'}."),
    "set_axis": (set_axis, True,
                 "Change one axis of a graph. axis: 'x' or 'y' (also 'top', 'right'). A range needs both minimum "
                 "and maximum. log true gives a log10 scale, false a linear one. title sets the axis title; '' "
                 "hides it. Arguments left out stay as they are. "
                 "Example: {graph: 'Graph 1', axis: 'y', minimum: 0, maximum: 400, title: 'Stress (MPa)'}."),
    "set_title": (set_title, True, "Put a title above the plot of a graph. An empty text removes it."),
    "get_format": (get_format, False,
                   "The look of a graph with every value, in the shape set_format takes: page, frame, text, ticks, "
                   "legend, axes, series, all_series, annotations, options."),
    "set_format": (set_format, True,
                   "Change the look of a graph. changes has the shape of get_format with only the values that "
                   "change. A series is named by its position ('0' is the first), name or Y column. null puts a "
                   "value back to automatic, or removes a whole series or annotation. "
                   "Example: {graph: 'Graph 1', changes: {series: {'0': {color: '#C0392B'}}, "
                   "axes: {x: {grid_major: true}}}}."),
    "list_analyses": (list_analyses, False,
                      "The analyses run_analysis accepts: id, title, menu. query is an id or words of the title, and "
                      "adds the inputs and the parameters with their defaults."),
    "run_analysis": (run_analysis, True,
                     "Run an analysis on a book, or on a series of a graph, and open the result, as Apply does in the "
                     "ANALYSIS panel. item is the book or graph. inputs: {input key: column name or a list}; params: "
                     "{parameter key: value}; what is left out takes the default. update names an analysis that ran "
                     "before on this item, to run it again. Returns the names of what it added; read the numbers on "
                     "the page. Example: {analysis: 'fit.linear', item: 'Graph 1'}."),
    "open_item": (open_item, True, "Make a book or a graph the current tab, so the page shows it."),
    "list_commands": (list_commands, False,
                      "The commands run_commands accepts: command, label, description, enabled (in what is "
                      "current now), requires_approval."),
    "run_commands": (run_commands, False,
                     "Run commands in what is current in the window, as one Undo step. commands: a list of "
                     "objects, each with a command id in 'command'. graph.set_range also takes axis ('x' or "
                     "'y'), minimum and maximum. A command with requires_approval goes alone; the result is "
                     "{status: 'approval_required', ticket} and the user answers the card in the window. "
                     "Example: {commands: [{command: 'graph.rescale'}]}."),
    "approval_status": (approval_status, False, "The outcome of a command that waits for approval, by its ticket."),
}


def _arguments(function):
    """The argument names of a tool; a `?` marks one that can be left out."""
    parameters = list(inspect.signature(function).parameters.values())[1:]
    return [p.name + ("" if p.default is p.empty else "?") for p in parameters]


def describe():
    return {"about": ABOUT, "tools": [{"name": name, "arguments": _arguments(function), "description": text}
                                      for name, (function, _changes, text) in TOOLS.items()]}


def call(name, arguments=None):
    """Run one tool for the page. The result is JSON data, also when the call is wrong."""
    from PySide6._widget import GUI
    if name == "help":
        return describe()
    if name not in TOOLS:
        return {"error": f"Unknown tool '{name}'. Tools: help, {', '.join(TOOLS)}."}
    window = GUI.main_window
    if window is None or window.findChild(Assistant) is None:
        return {"error": "XYplane is still starting. Call again in a moment."}
    function, changes, _text = TOOLS[name]
    arguments = {} if arguments is None else arguments
    try:
        inspect.signature(function).bind(window, **arguments)
    except TypeError as error:
        return {"error": f"Wrong arguments for '{name}': {error}. Arguments: {', '.join(_arguments(function))}."}
    if changes and _busy(window):
        return {"status": "busy"}
    try:
        return function(window, **arguments)
    except HeadlessError as error:
        return {"error": str(error)}
    except Exception:
        logging.exception("A script call failed")
        return {"error": f"'{name}' failed."}
