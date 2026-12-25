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
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations

from xyplane import guigc, headless, mcp_address
from xyplane.headless import HeadlessError

HOME_ENV = "XYPLANE_MCP_HOME"
MAX_SHOW_DPI = 300
MAX_IMAGE_BYTES = 1_000_000
NOT_RUNNING = ("XYplane is not running with the MCP server on. Open XYplane, then start it in Settings > "
               "External MCP, or turn on 'Start the MCP server when XYplane starts'.")
APP_TIMEOUT_S = 60

INSTRUCTIONS = """XYplane makes scientific graphs and saves them as .xyp project files. These tools work without \
the XYplane window.

Recommended flow:
1. add_data (numbers you have) or import_data (a CSV or Excel file) to make a book.
2. make_graph to plot columns of that book. plot_kinds lists the kinds.
3. show_graph to look at the picture. Check it before you go on.
4. set_axis and set_title to fix ranges, scales and titles. Call show_graph again.
5. save_project, and export_graph for an image file.

The project lives in memory until save_project. A relative path means a file under the XYplane documents folder.
open_in_app opens a saved project in the XYplane window. The app_* tools control a XYplane window that is
already running with its MCP server on; the other tools do not need one."""

_RO = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_EDIT = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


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

    @mcp.tool(annotations=_RO)
    def plot_kinds() -> list[dict]:
        """List the graph kinds make_graph accepts: kind id, label and how many Y columns it needs.
        Example result: [{"kind": "line", "label": "Line", "y_columns": 1}, ...]."""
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
        """Describe the current project: books with their columns (name, unit, role, length), graphs with their
        series, the file path, and whether there are unsaved changes."""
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
    def import_data(path: str, name: str | None = None) -> dict[str, Any]:
        """Import a CSV, TXT, TSV, DAT or Excel (.xlsx, .xlsm) file as a new book. A relative path is under the
        XYplane documents folder. Starts an empty project if none is open. Returns the book id and any notes
        about cells that were read as empty."""
        target = resolve_path(path)
        session = ws.current()
        book = session.import_file(target, name=name)
        ws.dirty = True
        return {"book": book, "warnings": list(session.import_warnings)}

    @mcp.tool(annotations=_EDIT)
    def make_graph(book: str, x: str | None, y: str | list[str], kind: str = "line", name: str | None = None) -> dict[str, Any]:
        """Plot column(s) `y` (a name, or a list of names) against column `x` of a book. `book` is an id or a
        unique book name. `x` may be null to use the sheet's X column. `kind` comes from plot_kinds (default
        "line"); kinds such as fill_between need two Y columns. Returns the graph id.
        Example: make_graph("Tensile", "Strain", "Stress", kind="scatter")."""
        graph = ws.need().plot(book, x, y, kind=kind, name=name)
        ws.dirty = True
        return {"graph": graph}

    @mcp.tool(annotations=_EDIT)
    def set_axis(graph: str, axis: str, minimum: float | None = None, maximum: float | None = None,
                 log: bool | None = None, title: str | None = None) -> dict[str, Any]:
        """Change one axis of a graph. `axis` is "x" or "y" (also "top", "right"). A range needs both minimum and
        maximum. `log` True gives a log10 scale, False a linear one. `title` sets the axis title; "" hides it.
        Arguments left out stay as they are. Example: set_axis("Graph 1", "y", minimum=0, maximum=400,
        title="Stress (MPa)")."""
        ws.need().set_axis(graph, axis, minimum=minimum, maximum=maximum, log=log, title=title)
        ws.dirty = True
        return {"status": "ok"}

    @mcp.tool(annotations=_EDIT)
    def set_title(graph: str, text: str) -> dict[str, Any]:
        """Put a title above the plot of a graph. An empty text removes it."""
        ws.need().set_title(graph, text)
        ws.dirty = True
        return {"status": "ok"}

    @mcp.tool(annotations=_RO)
    def show_graph(graph: str, dpi: int = 110) -> Image:
        """Draw the graph and return it as a PNG image, so you can check the result and adjust it. `dpi` is 1 to
        300; the picture is shrunk when it would pass about 1 MB."""
        session = ws.need()
        if not 1 <= dpi <= MAX_SHOW_DPI:
            raise HeadlessError(f"dpi must be from 1 to {MAX_SHOW_DPI}.")
        data = session.render_png(graph, dpi=dpi)
        while len(data) > MAX_IMAGE_BYTES and dpi > 30:
            dpi = max(30, int(dpi * 0.7))
            data = session.render_png(graph, dpi=dpi)
        return Image(data=data, format="png")

    @mcp.tool(annotations=_EDIT)
    def export_graph(graph: str, path: str, dpi: int = 300, overwrite: bool = False) -> dict[str, Any]:
        """Write a graph to an image file. The suffix picks the format: .png, .jpg, .tif, .svg or .pdf. A relative
        path is under the XYplane documents folder. An existing file is replaced only with overwrite=True.
        Returns the absolute path. Example: export_graph("Graph 1", "stress.png")."""
        session = ws.need()
        target = resolve_path(path)
        return {"path": session.export(graph, target, dpi=dpi, overwrite=overwrite)}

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

