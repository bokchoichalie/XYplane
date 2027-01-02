"""A stdio MCP server that lets an AI chat build XYplane projects and graphs with no window.

FastMCP calls a synchronous tool function directly on the event loop thread, and `run()` puts that loop on the
thread that called it. So every Session call runs on the main thread, the thread that made the QApplication.
The app tools are async and never touch Qt.
"""

import asyncio
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations

from xyplane import guigc, headless, mcp_address
from xyplane.headless import HeadlessError

HOME_ENV = "XYPLANE_MCP_HOME"
MAX_SHOW_DPI = 300
MAX_IMAGE_BYTES = 1_000_000
# Rows that read_data returns in one call, so a long sheet does not fill the chat.
MAX_READ_ROWS = 500
NOT_RUNNING = ("XYplane is not running with the MCP server on. Open XYplane, then start it in Settings > "
               "External MCP, or turn on 'Start the MCP server when XYplane starts'.")
APP_TIMEOUT_S = 60

INSTRUCTIONS = """XYplane makes scientific graphs and saves them as .xyp project files. These tools work without \
the XYplane window.

Recommended flow:
1. add_data (numbers you have) or import_data (a CSV, Excel or .opju file) to make a book.
2. make_graph to plot columns of that book. plot_kinds lists the kinds, from line and scatter to contour, heatmap, 3D,
   histogram, box plot and ternary, with the columns and the options of each.
3. show_graph to look at the picture. Check it before you go on.
4. set_axis and set_title to fix ranges, scales and titles, and set_format for every other part of the look.
   Call show_graph again.
5. save_project, and export_graph for an image file.

run_analysis fits curves and runs statistics, signal, peak, materials, reliability and DOE analyses. list_analyses names
them; give it one id to see the inputs and the parameters. make_board puts several graphs into one figure.

The project lives in memory until save_project. A relative path means a file under the XYplane documents folder.
open_in_app opens a saved project in the XYplane window. The app_* tools control a XYplane window that is
already running with its MCP server on; the other tools do not need one."""

_RO = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_EDIT = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
_DELETE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)


def documents_dir():
    """The folder that relative paths resolve under."""
    override = os.environ.get(HOME_ENV)
    if override:
        return Path(override)
    # The Documents folder may live elsewhere, for example in a synced cloud folder.
    from PySide6.QtCore import QStandardPaths
    documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    return (Path(documents) if documents else Path.home() / "Documents") / "XYplane"


def resolve_path(path):
    """An absolute path. A relative one goes under the documents folder, which is made when it is missing."""
    if not isinstance(path, str) or not path.strip():
        raise HeadlessError("path must be a non-empty string.")
    given = Path(path.strip()).expanduser()
    if given.is_absolute():
        return given
    base = documents_dir()
    try:
        target = (base / given).resolve()
        if base.resolve() != target and base.resolve() not in target.parents:
            raise HeadlessError("A relative path must stay inside the XYplane documents folder.")
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise HeadlessError(f"Could not use the folder {base}: {e.strerror or e}") from e
    return target


def _launch_detached(command, env):
    flags = 0
    if sys.platform == "win32":
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW)
    subprocess.Popen(command, env=env, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def app_command(path):
    """The command line that opens `path` in a new XYplane window."""
    if getattr(sys, "frozen", False):
        name = "XYplane.exe" if sys.platform == "win32" else "XYplane"
        return [str(Path(sys.executable).with_name(name)), str(path)]
    return [sys.executable, "-m", "xyplane", str(path)]


class Workspace:
    """The one current project of this server."""

    def __init__(self, own_env=(), user_env=None):
        self.session = None
        self.dirty = False
        # Variables this process added; a window that it starts must not inherit them.
        self.own_env = tuple(own_env)
        # Variables this process overrode; a window that it starts gets the user's value back.
        self.user_env = dict(user_env or {})

    def close(self):
        if self.session is not None:
            self.session.close()
        self.session = None
        self.dirty = False

    def need(self):
        guigc.collect_due()
        if self.session is None:
            raise HeadlessError("No project is open. Use add_data, import_data, new_project or open_project.")
        return self.session

    def current(self):
        """The project, made empty on first use so the first add_data needs no setup call."""
        guigc.collect_due()
        if self.session is None:
            self.session = headless.Session()
            self.dirty = False
        return self.session

    def guard_unsaved(self, discard):
        if self.session is not None and self.dirty and not discard:
            raise HeadlessError("The current project has unsaved changes. Use save_project, or pass discard=True "
                                "to drop them.")

    def replace(self, make):
        old = self.session
        self.session = None
        self.dirty = False
        if old is not None:
            # The old project holds its file lock, so a new Session on the same file needs it released first.
            old.close()
        self.session = make()

    def child_env(self):
        env = dict(os.environ)
        for name in self.own_env:
            env.pop(name, None)
        for name, value in self.user_env.items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value
        return env


def _text_of(result):
    return "\n".join(getattr(part, "text", "") for part in result.content if getattr(part, "text", None))


async def _call_app(name, arguments):
    address = mcp_address.read_address()
    if address is None:
        raise HeadlessError(NOT_RUNNING)
    url = address["url"]
    if not url.startswith("http://127.0.0.1:"):
        raise HeadlessError("The XYplane address is not on this computer, so it is ignored.")
    import httpx

    headers = {"Authorization": f"Bearer {address['token']}"}

    async def run():
        async with httpx.AsyncClient(headers=headers, trust_env=False) as http:
            async with streamable_http_client(url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return await session.call_tool(name, arguments)

    try:
        result = await asyncio.wait_for(run(), APP_TIMEOUT_S)
    except HeadlessError:
        raise
    except Exception:
        # The address file can outlive a server that was stopped, and the exception text may carry the URL.
        raise HeadlessError("Could not reach XYplane. Check that its MCP server is still on in Settings > "
                            "External MCP.") from None
    if result.isError:
        raise HeadlessError(_text_of(result) or "XYplane refused the request.")
    if result.structuredContent is not None:
        return result.structuredContent
    return {"text": _text_of(result)}


def build_server(workspace=None):
    ws = workspace or Workspace()
    mcp = FastMCP("XYplane", instructions=INSTRUCTIONS)

    def edit(work):
        """Run work(session) for a tool that changes the project. A refused change leaves the project as saved."""
        result = work(ws.need())
        ws.dirty = True
        return result

    @mcp.tool(annotations=_RO)
    def plot_kinds() -> list[dict]:
        """List the graph kinds make_graph accepts: kind id, label, category, the columns it needs, and its options
        with the default and the allowed values.
        Example result: [{"kind": "histogram", "label": "Histogram", "category": "Statistics & Quality",
        "needs": "Needs a Y column.", "options": {"bins": {"default": 10, "min": 1, "max": 200}, ...}}, ...]."""
        return headless.Session.plot_kinds()

    @mcp.tool(annotations=_EDIT)
    def new_project(discard: bool = False) -> dict[str, Any]:
        """Start an empty project in memory. Refused when the current project has unsaved changes, unless
        discard is True."""
        ws.guard_unsaved(discard)
        ws.replace(headless.Session)
        return {"status": "new project"}

    @mcp.tool(annotations=_EDIT)
    def open_project(path: str, discard: bool = False) -> dict[str, Any]:
        """Open a .xyp file as the current project. A relative path is under the XYplane documents folder
        (Documents/XYplane). Refused when the current project has unsaved changes, unless discard is True.
        Example: open_project("fatigue.xyp")."""
        ws.guard_unsaved(discard)
        target = resolve_path(path)
        ws.replace(lambda: headless.Session(target))
        return {"path": str(ws.session.path), "summary": ws.session.summary()}

    @mcp.tool(annotations=_RO)
    def project_summary() -> dict[str, Any]:
        """Describe the current project: books with their columns (name, unit, role, length), graphs with their kind
        and series, boards, notes, folders, the analyses of each item, the file path, and whether there are unsaved
        changes."""
        session = ws.need()
        return {**session.summary(), "unsaved_changes": ws.dirty}

    @mcp.tool(annotations=_EDIT)
    def add_data(name: str, columns: dict[str, list[Any]], units: dict[str, str] | list[str] | None = None,
                 roles: dict[str, str] | list[str] | None = None) -> dict[str, Any]:
        """Add a book with one sheet of data. `columns` maps each column name to a list of numbers (null is an
        empty cell; a list with text stays text), in sheet order. The first column is X and the others are Y
        unless `roles` says otherwise (X, Y, Z, YErr, Label). `units` and `roles` are {column: value} or lists in
        column order. Starts an empty project if none is open. Returns the book id.
        Example: add_data("Tensile", {"Strain": [0, 0.1, 0.2], "Stress": [0, 210, 320]}, units={"Stress": "MPa"})."""
        session = ws.current()
        book = session.add_book(name, columns, units=units, roles=roles)
        ws.dirty = True
        return {"book": book}

    @mcp.tool(annotations=_EDIT)
    def import_data(path: str, name: str | None = None, sheets: list[str] | None = None, separator: str | None = None,
                    skip: int = 0, header: int | None = None, encoding: str | None = None) -> dict[str, Any]:
        """Import a CSV, TXT, TSV, DAT or Excel (.xlsx, .xlsm) file as a new book, or a project archive (.opju) as a new
        folder with its books and graphs. A relative path is under the XYplane documents folder. Starts an empty
        project if none is open. The file is read by itself; when the result is wrong, `skip` drops lines at the top,
        `header` is the number of header rows (0 to 3: name, unit, long name), `separator` is comma, tab, semicolon,
        space, pipe, whitespace or one character, and `sheets` names the Excel sheets. Returns the id of the book or
        folder and any notes about cells that were read as empty."""
        target = resolve_path(path)
        session = ws.current()
        made = session.import_file(target, name=name, sheets=sheets, separator=separator, skip=skip, header=header,
                                   encoding=encoding)
        ws.dirty = True
        return {"folder" if target.suffix.lower() == ".opju" else "book": made,
                "warnings": list(session.import_warnings)}

    @mcp.tool(annotations=_EDIT)
    def make_graph(book: str, x: str | list[str] | None = None, y: str | list[str] | None = None, kind: str = "line",
                   name: str | None = None, sheet: str | None = None, z: str | list[str] | None = None,
                   label: str | None = None, yerr: str | list[str | None] | None = None,
                   options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Plot columns of a book. `book` is an id or a unique book name. `kind` comes from plot_kinds, which says what
        columns it needs and what `options` it takes; for a kind of series, such as line or scatter, `options` are the
        series keys of set_format. `y` is a column or a list. Without `x` the sheet's X column is used; one x serves
        every y, and a list gives one x for each y. `yerr` pairs with y in order. `z` is the height or color of a
        contour, heatmap or 3D kind, and colors the points of a scatter graph. `label` is a text column. `sheet` is a
        sheet name (default: the first). Returns the graph id.
        Examples: make_graph("Tensile", "Strain", "Stress", kind="scatter", yerr="SD"),
        make_graph("Map", "X", "Y", z="Height", kind="contour"),
        make_graph("Run", y="Diameter", kind="histogram", options={"bins": 20})."""
        return {"graph": edit(lambda s: s.plot(book, x, y, kind=kind, name=name, sheet=sheet, z=z, label=label,
                                               yerr=yerr, options=options))}

    @mcp.tool(annotations=_EDIT)
    def add_series(graph: str, book: str, y: str | list[str], x: str | list[str] | None = None, kind: str | None = None,
                   sheet: str | None = None, z: str | None = None, label: str | None = None,
                   yerr: str | list[str | None] | None = None, layer: int = 0,
                   options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Add columns of a book to a graph that exists. The columns are given as in make_graph. `kind` is a kind of
        series (default: the kind of the first series). `layer` is the axis or panel of a double-y, multi-y, panels or
        stacked-panels graph: 0 is the first, and the next free number adds one."""
        edit(lambda s: s.add_series(graph, book, y, x=x, kind=kind, sheet=sheet, z=z, label=label, yerr=yerr,
                                    layer=layer, options=options))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def set_axis(graph: str, axis: str, minimum: float | None = None, maximum: float | None = None,
                 log: bool | None = None, title: str | None = None) -> dict[str, Any]:
        """Change one axis of a graph. `axis` is "x" or "y" (also "top", "right", and "y2" and so on of a graph with
        several axes or panels). A range needs both minimum and maximum. `log` True gives a log10 scale, False a
        linear one. `title` sets the axis title; "" hides it.
        Arguments left out stay as they are. Example: set_axis("Graph 1", "y", minimum=0, maximum=400,
        title="Stress (MPa)")."""
        edit(lambda s: s.set_axis(graph, axis, minimum=minimum, maximum=maximum, log=log, title=title))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def set_title(graph: str, text: str) -> dict[str, Any]:
        """Put a title above the plot of a graph. An empty text removes it."""
        edit(lambda s: s.set_title(graph, text))
        return {"status": "ok"}

    @mcp.tool(annotations=_RO)
    def get_format(graph: str) -> dict[str, Any]:
        """Read the look of a graph with every value, in the shape that set_format takes: page, frame, text, ticks,
        legend, color_scale (the colors of heights), axes, series, all_series, annotations, the options of the kind, and
        colors (the elements of a statistical graph by name). Sizes ending in _mm are
        millimeters and those ending in _pt are points."""
        return ws.need().get_format(graph)

    @mcp.tool(annotations=_EDIT)
    def set_format(graph: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Change the look of a graph. `changes` has the shape of get_format, with only the values that change. A series
        is named by its position ("0" is the first), its name or its Y column, and an annotation by its name. null puts
        a value back to automatic; for a whole series or annotation it removes it. A wrong value changes nothing, and
        the error lists the allowed ones.
        Example: set_format("Graph 1", {"axes": {"x": {"range": [0, 10], "step": 2, "grid_major": true}},
        "series": {"0": {"color": "#C0392B", "marker": "circle", "name": "Steel"}, "Fit": {"dash": "dash"}},
        "legend": {"place": "inside_top_right"}, "frame": {"width_mm": 120}})."""
        edit(lambda s: s.set_format(graph, changes))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def copy_format(source: str, targets: list[str], scope: Literal["style", "all"] = "style") -> dict[str, Any]:
        """Give graphs the look of the graph `source`. The scope "style" keeps ranges and sizes as they are, and "all"
        copies them too."""
        edit(lambda s: s.copy_format(source, targets, scope))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def annotate(graph: str, kind: Literal["text", "line", "arrow", "rect", "ellipse"], x: float | None = None,
                 y: float | None = None, values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Draw a text, line, arrow, rectangle or ellipse on a graph. `x` and `y` place the top-left corner of a text,
        rect or ellipse in the units of the axes; x_mm and y_mm in `values` place it on the page instead. A line or an
        arrow goes from x1, y1 to x2, y2 in the units of the axes. Text takes text, font_pt, color, bold, rotation;
        shapes take w_mm, h_mm, color, width, dash, fill, fill_color. Returns its name, for set_format.
        Examples: annotate("Graph 1", "text", 2.5, 300, {"text": "Yield", "font_pt": 14}),
        annotate("Graph 1", "arrow", values={"x1": 2, "y1": 280, "x2": 1, "y2": 210})."""
        return {"annotation": edit(lambda s: s.annotate(graph, kind, x, y, **(values or {})))}

    @mcp.tool(annotations=_RO)
    def list_analyses(query: str = "") -> list[dict]:
        """List the analyses run_analysis accepts: curve fits, statistics, signal, peaks, materials, reliability and
        design of experiments. Without a query: id, title and menu of each. A query is an id, or words of the title or
        the menu, and adds the inputs and the parameters with defaults and choices. Example: list_analyses("fit.nl")."""
        return headless.Session.list_analyses(query)

    @mcp.tool(annotations=_EDIT)
    def run_analysis(analysis: str, item: str | None = None, inputs: dict[str, str | list[str] | None] | None = None,
                     params: dict[str, Any] | None = None, sheet: str | None = None, series: str | None = None,
                     place: Literal["columns", "sheet"] = "columns", sheet_name: str | None = None,
                     update: str | None = None) -> dict[str, Any]:
        """Run an analysis on a book, or on a series of a graph, and write the result into the project. `item` is the
        book or the graph; only an analysis that makes a design table needs none. `inputs` is {input key: column name,
        or a list of names} and `params` is {parameter key: value}; the keys come from list_analyses(id), and what is
        left out takes the default. `series` is the position or name of the series of a graph (default: the first).
        Report tables go to a new sheet, and curves to new columns, or to a new sheet with place "sheet". The curves of
        an analysis of a graph are drawn on a copy of the graph, whose id is in "graph". `update` names an analysis that
        ran before on this item, to run it again with other inputs or params. Results follow later changes of the data.
        Returns the name of the analysis, a note, the table (100 rows at most), and the names of what it added.
        Example: run_analysis("fit.linear", "Graph 1"),
        run_analysis("stats.t2", "Run", inputs={"a": "Before", "b": "After"})."""
        return edit(lambda s: s.run_analysis(analysis, item, inputs=inputs, params=params, sheet=sheet, series=series,
                                             place=place, sheet_name=sheet_name, update=update))

    @mcp.tool(annotations=_DELETE)
    def delete_analysis(item: str, name: str) -> dict[str, Any]:
        """Take an analysis off a book or graph, so it no longer follows the data. Its results stay."""
        edit(lambda s: s.delete_analysis(item, name))
        return {"status": "ok"}

    @mcp.tool(annotations=_RO)
    def read_data(book: str, sheet: str | None = None, columns: str | list[str] | None = None, start: int = 0,
                  count: int = 100) -> dict[str, Any]:
        """Read the values of a sheet: `count` rows (500 at most) from row `start` (the first is 0). `columns` names the
        columns (default: all). Each column comes with its unit, role, title, legend, formula and values; an empty cell
        is null. "rows" is the length of the sheet."""
        return ws.need().read_data(book, sheet=sheet, columns=columns, start=start, count=min(count, MAX_READ_ROWS))

    @mcp.tool(annotations=_EDIT)
    def set_column(book: str, column: str, sheet: str | None = None, values: list[Any] | None = None,
                   formula: str | None = None, name: str | None = None, unit: str | None = None,
                   role: Literal["X", "Y", "Z", "YErr", "Label"] | None = None, title: str | None = None,
                   legend: str | None = None, decimals: int | None = None, convert: bool = False) -> dict[str, Any]:
        """Change a column of a sheet, or add it when the sheet has no such column and `values` or `formula` is given.
        `formula` calculates it from other columns, for example "Load / 12.5" or "log10(A)"; an empty text removes the
        formula and keeps the values. `name` renames the column. `title` is the text for an axis and `legend` the text
        for the legend. `unit` replaces the unit; with convert True the values change with it (N to kN). `decimals` is 0
        to 15, or -1 for automatic. Formulas and analyses that read the column are calculated again."""
        return edit(lambda s: s.set_column(
            book, column, sheet=sheet, values=values, formula=formula, name=name, unit=unit, role=role, title=title,
            legend=legend, decimals=decimals, convert=convert))

    @mcp.tool(annotations=_DELETE)
    def delete_columns(book: str, columns: str | list[str], sheet: str | None = None,
                       force: bool = False) -> dict[str, Any]:
        """Delete columns of a sheet. There is no undo. Columns that a graph reads are deleted only with force True."""
        edit(lambda s: s.delete_columns(book, columns, sheet=sheet, force=force))
        return {"status": "ok"}

    @mcp.tool(annotations=_DELETE)
    def edit_rows(book: str, insert_at: int | None = None, count: int = 1, delete: list[int] | None = None,
                  sheet: str | None = None) -> dict[str, Any]:
        """Insert `count` empty rows before row `insert_at`, or delete the rows in the list `delete`. The first row is
        0. There is no undo."""
        edit(lambda s: s.edit_rows(book, insert_at=insert_at, count=count, delete=delete, sheet=sheet))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def add_sheet(book: str, columns: dict[str, list[Any]], name: str | None = None,
                  units: dict[str, str] | list[str] | None = None,
                  roles: dict[str, str] | list[str] | None = None) -> dict[str, Any]:
        """Add a sheet to a book. The columns are given as in add_data. Returns the sheet name."""
        return {"sheet": edit(lambda s: s.add_sheet(book, columns, name=name, units=units, roles=roles))}

    @mcp.tool(annotations=_EDIT)
    def change_design(book: str, center_points: int = 0, randomize: bool = False,
                      seed: int | None = None) -> dict[str, Any]:
        """Change a design table that a doe analysis made: add center-point runs, or give the runs a random order (the
        same seed gives the same order)."""
        if center_points:
            edit(lambda s: s.add_center_points(book, center_points))
        if randomize:
            edit(lambda s: s.randomize_runs(book, seed))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def make_board(graphs: list[str], name: str | None = None, columns: int | None = None, gap_mm: float | None = None,
                   width_mm: float | None = None, letters: bool | None = None) -> dict[str, Any]:
        """Put several graphs into one figure, called a board. `columns` is 1 to 8, or 0 for the best fit; with more
        columns than rows the graphs fill column by column. `width_mm` is the width of the exported figure (0 is the
        actual size of the graphs), and `letters` True writes (a), (b), (c) on them. show_graph and export_graph take
        the returned board id. Example: make_board(["Graph 1", "Graph 2"], columns=2, width_mm=180, letters=True)."""
        return {"board": edit(lambda s: s.add_board(graphs, name=name, columns=columns, gap_mm=gap_mm,
                                                    width_mm=width_mm, letters=letters))}

    @mcp.tool(annotations=_EDIT)
    def set_board(board: str, graphs: list[str] | None = None, columns: int | None = None, gap_mm: float | None = None,
                  width_mm: float | None = None, letters: bool | None = None) -> dict[str, Any]:
        """Change a board: its graphs in order, or the values of make_board. What is left out stays as it is."""
        edit(lambda s: s.set_board(board, graphs=graphs, columns=columns, gap_mm=gap_mm, width_mm=width_mm,
                                   letters=letters))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def write_note(text: str, note: str | None = None, name: str | None = None) -> dict[str, Any]:
        """Add a note with plain text to the project, or replace the text of the note `note`."""
        if note is None:
            return {"note": edit(lambda s: s.add_note(text, name=name))}
        edit(lambda s: s.set_note(note, text))
        return {"status": "ok"}

    @mcp.tool(annotations=_RO)
    def read_note(note: str) -> dict[str, Any]:
        """Read the text of a note."""
        return {"text": ws.need().read_note(note)}

    @mcp.tool(annotations=_EDIT)
    def add_folder(name: str | None = None, parent: str | None = None) -> dict[str, Any]:
        """Add a folder to the project, or into the folder `parent`."""
        return {"folder": edit(lambda s: s.add_folder(name, parent=parent))}

    @mcp.tool(annotations=_EDIT)
    def move_item(item: str, folder: str | None = None) -> dict[str, Any]:
        """Move a book, graph, board, note or folder into a folder. Without `folder`, a folder goes to the top."""
        edit(lambda s: s.move(item, folder))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def rename_item(item: str, name: str, sheet: str | None = None) -> dict[str, Any]:
        """Rename a book, graph, board, note or folder, or with `sheet` a sheet of a book."""
        edit(lambda s: s.rename(item, name, sheet=sheet))
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def duplicate_item(item: str, name: str | None = None) -> dict[str, Any]:
        """Copy a book, graph, board, note or folder next to the original. Returns the id of the copy."""
        return {"id": edit(lambda s: s.duplicate(item, name=name))}

    @mcp.tool(annotations=_DELETE)
    def delete_item(item: str, sheet: str | None = None, force: bool = False) -> dict[str, Any]:
        """Delete a book, graph, board, note or folder with all it holds, or with `sheet` one sheet of a book. There is
        no undo. Data that a graph reads are deleted only with force True."""
        edit(lambda s: s.delete(item, sheet=sheet, force=force))
        return {"status": "ok"}

    @mcp.tool(annotations=_RO)
    def show_graph(graph: str, dpi: int = 110) -> Image:
        """Draw a graph or a board and return it as a PNG image, so you can check the result and adjust it. `dpi` is 1
        to 300; the picture is shrunk when it would pass about 1 MB."""
        session = ws.need()
        if not 1 <= dpi <= MAX_SHOW_DPI:
            raise HeadlessError(f"dpi must be from 1 to {MAX_SHOW_DPI}.")
        data = session.render_png(graph, dpi=dpi)
        while len(data) > MAX_IMAGE_BYTES and dpi > 30:
            dpi = max(30, int(dpi * 0.7))
            data = session.render_png(graph, dpi=dpi)
        return Image(data=data, format="png")

    @mcp.tool(annotations=_EDIT)
    def export_graph(graph: str, path: str, dpi: int = 300, overwrite: bool = False,
                     transparent: bool = False) -> dict[str, Any]:
        """Write a graph or a board to an image file. The suffix picks the format: .png, .jpg, .tif, .svg or .pdf. A
        relative path is under the XYplane documents folder. An existing file is replaced only with overwrite=True.
        `transparent` leaves out the white page (not for .jpg).
        Returns the absolute path. Example: export_graph("Graph 1", "stress.png")."""
        session = ws.need()
        target = resolve_path(path)
        return {"path": session.export(graph, target, dpi=dpi, overwrite=overwrite, transparent=transparent)}

    @mcp.tool(annotations=_EDIT)
    def export_data(book: str, path: str, sheet: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        """Write the data of a book to a file: one sheet as .csv, .txt or .tsv, or the whole book as .xlsx. A relative
        path is under the XYplane documents folder. An existing file is replaced only with overwrite=True."""
        return {"path": ws.need().export_data(book, resolve_path(path), sheet=sheet, overwrite=overwrite)}

    @mcp.tool(annotations=_EDIT)
    def save_project(path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        """Save the current project as a .xyp file. A relative path is under the XYplane documents folder, and the
        .xyp suffix is added when missing. Without a path, a project that was opened or saved before is saved
        again to its own file. An existing file is replaced only with overwrite=True. Returns the absolute path.
        Example: save_project("tensile.xyp")."""
        session = ws.need()
        if path is None:
            if session.path is None:
                raise HeadlessError("This project has no path yet. Pass a path to save it.")
            saved = session.save(overwrite=True)
        else:
            target = resolve_path(path)
            if target.suffix.lower() != ".xyp":
                target = target.with_suffix(".xyp")
            saved = session.save(target, overwrite=overwrite or target == session.path)
        ws.dirty = False
        return {"path": saved}

    @mcp.tool(annotations=_EDIT)
    def open_in_app(path: str | None = None) -> dict[str, Any]:
        """Open a saved .xyp project in a XYplane window. Without a path it opens the current project, which
        must have no unsaved changes. This server lets go of the project file so the window can use it; use
        open_project to work on it here again."""
        own = None
        if path is None:
            session = ws.need()
            if session.path is None or ws.dirty:
                raise HeadlessError("Save the project first with save_project, then open it in the app.")
            target = session.path
            own = target
        else:
            target = resolve_path(path)
            if ws.session is not None and ws.session.path == target:
                if ws.dirty:
                    raise HeadlessError("Save the project first with save_project, then open it in the app.")
                own = target
            if target.suffix.lower() != ".xyp" or not target.is_file():
                raise HeadlessError(f"Project file not found: {target}")
        if own is not None:
            ws.close()
        try:
            _launch_detached(app_command(target), ws.child_env())
        except OSError as e:
            if own is not None:
                try:
                    ws.replace(lambda: headless.Session(own))
                except HeadlessError:
                    pass
            raise HeadlessError(f"Could not start XYplane: {e.strerror or e}") from e
        return {"status": "started", "path": str(target)}

    @mcp.tool(annotations=_RO)
    async def app_status() -> dict[str, Any]:
        """Say whether a XYplane window is running with its MCP server on. Gives its local URL, never the token."""
        address = mcp_address.read_address()
        if address is None:
            return {"running": False, "message": NOT_RUNNING}
        return {"running": True, "url": address["url"]}

    @mcp.tool(annotations=_RO)
    async def app_list_commands() -> dict[str, Any]:
        """List the commands of the running XYplane window, with availability and approval requirements."""
        return await _call_app("list_commands", {})

    @mcp.tool(annotations=_RO)
    async def app_project_summary() -> dict[str, Any]:
        """Read the project that is open in the running XYplane window."""
        return await _call_app("project_summary", {})

    @mcp.tool(annotations=_EDIT)
    async def app_run_commands(commands: list[dict]) -> dict[str, Any]:
        """Run commands in the running XYplane window as one Undo step. Each object needs a command id from
        app_list_commands in "command". Commands that change the project wait for the user's approval card in
        the window; poll app_approval_status with the returned ticket.
        Example: [{"command": "graph.set_range", "axis": "y", "minimum": 0, "maximum": 400}]."""
        return await _call_app("run_commands", {"commands": commands})

    @mcp.tool(annotations=_RO)
    async def app_approval_status(ticket: str) -> dict[str, Any]:
        """Check the outcome of a command that waits for approval in the XYplane window."""
        return await _call_app("approval_status", {"ticket": ticket})

    return mcp


def main(argv=None):
    """Serve MCP over stdio until the client closes it. Returns the exit code."""
    # stdout carries JSON-RPC only; everything else goes to stderr.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="xyplane-mcp: %(message)s")
    workspace = Workspace(user_env=headless.force_offscreen())
    # stdin and stdout are served by worker threads, which must not collect Qt objects.
    guigc.hold()
    try:
        build_server(workspace).run("stdio")
    except KeyboardInterrupt:
        pass
    finally:
        workspace.close()
    return 0

