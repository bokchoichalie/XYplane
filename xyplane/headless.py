"""XYplane without a window: build books and graphs, save projects and draw graph images from code.

Qt objects belong to the thread that made them, and a QApplication has one GUI thread. Call every Session method
from the thread that made the Session; code that runs under asyncio must route calls to one worker thread.
"""

import argparse
import dataclasses
import inspect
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
from xyplane.model import ROLES, Book, Column, Folder, Graph, Project, Sheet, keep_items_in_folders
from xyplane.plot import scale as axis_scale
from xyplane.plot import settings as st

BACKGROUND_FLAG = "--background"
DATA_SUFFIXES = (".csv", ".txt", ".tsv", ".dat", ".xlsx", ".xlsm")
EXPORT_SUFFIXES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg", ".pdf")
MAX_DPI = 1200
# What a graph kind needs from the Y columns. The other kinds take one or more.
_TWO_Y_KINDS = ("fill_between", "grouped_columns", "floating_column")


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
            if col.name == name:
                return col
        have = ", ".join(c.name for c in sheet.columns) or "none"
        raise HeadlessError(f"No column '{name}' in sheet '{sheet.name}' of book '{book.name}'. Columns: {have}.")

    # Inspect

    def summary(self):
        """Books (sheets, columns with unit, role and length) and graphs (series), in tree order."""
        books, graphs = [], []
        for node in _iter_nodes(self.project.root):
            if isinstance(node, Book):
                books.append({"id": node.id, "name": node.name, "sheets": [
                    {"name": s.name, "columns": [
                        {"name": c.name, "unit": c.unit, "role": c.role, "length": int(len(c.values))}
                        for c in s.columns]} for s in node.sheets]})
            elif isinstance(node, Graph):
                series = [{"book": s.get("book", ""), "sheet": s.get("sheet", ""), "x": s.get("x", ""),
                           "y": s.get("y", ""), "kind": s.get("kind", "")}
                          for s in node.settings.get("series", []) if isinstance(s, dict)]
                graphs.append({"id": node.id, "name": node.name, "series": series})
        return {"path": str(self.path) if self.path else None, "books": books, "graphs": graphs}

    @staticmethod
    def plot_kinds():
        """The graph kinds `plot` accepts, each with its label and how many Y columns it needs."""
        return [{"kind": k, "label": st.KIND_LABELS[k], "y_columns": 2 if k in _TWO_Y_KINDS else 1}
                for k in st.KINDS if k != "line_series"]

    def commands(self):
        """The ids of the commands `run` accepts."""
        return sorted(c.id for c in self._main_window().commands)

    # Data

    def add_book(self, name, columns, units=None, roles=None):
        """Add a book with one sheet. `columns` is {column name: list of numbers} in sheet order (None is a
        blank cell; a list with text is kept as text). `units` and `roles` are {column name: value} or lists
        in column order. The first column is X and the others are Y unless `roles` says otherwise
        (X, Y, Z, YErr, Label). Returns the book id."""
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
        book = Book(str(name) if name else self._next_name("Book"), [Sheet("Sheet1", cols)])
        self._target_folder().children.append(book)
        return book.id

    def import_file(self, path, name=None):
        """Import a CSV, TXT, TSV, DAT or Excel file as a new book. Returns the book id. Notes about cells that
        were read as empty are kept in `import_warnings`."""
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix not in DATA_SUFFIXES:
            raise HeadlessError(f"Unsupported file type '{suffix}'. Use {', '.join(DATA_SUFFIXES)}.")
        if not path.is_file():
            raise HeadlessError(f"File not found: {path}")
        warnings = []
        try:
            if suffix in table.EXCEL_SUFFIXES:
                book = table.read_excel(path, warnings=warnings)
            else:
                book = table.read_csv(path, warnings)
        except Exception as e:
            raise HeadlessError(f"Could not read {path.name}: {str(e) or type(e).__name__}") from e
        if not any(s.columns for s in book.sheets):
            raise HeadlessError(f"{path.name} contains no data.")
        if name:
            book.name = str(name)
        self.import_warnings = warnings
        self._target_folder().children.append(book)
        return book.id

    # Graphs

    def plot(self, book, x, y, kind="line", name=None, sheet=None):
        """Add a graph that plots column(s) `y` (a name or a list of names) against column `x` of `book`.
        `x` may be None to use the X column of the sheet. `sheet` is a sheet name (default: the first).
        `kind` is one of `plot_kinds()`. The graph sits next to its book. Returns the graph id."""
        from xyplane.ui import picker

        ensure_app()
        if kind not in st.KINDS or kind == "line_series":
            have = ", ".join(k["kind"] for k in self.plot_kinds())
            raise HeadlessError(f"Unknown kind '{kind}'. Kinds: {have}.")
        book = self._find(Book, book, "book")
        sheet = self._sheet(book, sheet)
        ynames = [y] if isinstance(y, str) else list(y or [])
        if not ynames:
            raise HeadlessError("y must name at least one column.")
        chosen = []
        if x is not None:
            chosen.append(self._numeric(book, sheet, x, "X"))
        chosen += [self._numeric(book, sheet, n, "Y") for n in ynames]
        try:
            settings = picker.plot_settings(book, sheet, chosen, kind)
        except ValueError as e:
            raise HeadlessError(str(e)) from e
        # The same default font the Plot command gives a new graph.
        font = prefs.default_font()
        if font != "Arial":
            settings.setdefault("text", {}).setdefault("family", font)
        graph = Graph(str(name) if name else self._next_name("Graph"), settings)
        folder = self._parent(book)
        folder.children.append(graph)
        return graph.id

    def _numeric(self, book, sheet, name, role):
        col = self._column(book, sheet, name)
        if not col.is_numeric:
            raise HeadlessError(f"Column '{name}' is not numeric.")
        # The copy keeps the id, so the series still points at the sheet column.
        return dataclasses.replace(col, role=role)

    def set_axis(self, graph, axis, minimum=None, maximum=None, log=None, title=None):
        """Set the range, scale and title of the "x" or "y" axis (also "top", "right"). A range needs both
        `minimum` and `maximum`. `log` True or False picks a log10 or linear scale. `title` replaces the axis
        title; an empty string hides it. An argument left as None stays as it is."""
        graph = self._find(Graph, graph, "graph")
        if axis not in st.AXES:
            raise HeadlessError(f"Unknown axis '{axis}'. Axes: {', '.join(st.AXES)}.")
        if (minimum is None) != (maximum is None):
            raise HeadlessError("Give both minimum and maximum, or neither.")
        layers = graph.settings.setdefault("layers", [{}])
        if not layers:
            layers.append({})
        layer = layers[0]
        scale = axis_scale.canon_scale(layer.get(f"{axis}_scale", "linear")) if log is None else (
            "log10" if log else "linear")
        rng = [float(minimum), float(maximum)] if minimum is not None else layer.get(f"{axis}_range")
        if rng is not None and not axis_scale.valid_range(rng, scale):
            raise HeadlessError("Invalid range: minimum must be below maximum, and above 0 on a log axis.")
        if log is not None:
            layer[f"{axis}_scale"] = scale
        if minimum is not None:
            layer[f"{axis}_range"] = rng
            # A step from the old range would not fit the new one.
            layer.pop(f"{axis}_step", None)
        if title is not None:
            layer[f"{axis}_title"] = str(title)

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

    # Output

    def _check_dpi(self, dpi):
        if not isinstance(dpi, numbers.Real) or not 1 <= dpi <= MAX_DPI:
            raise HeadlessError(f"dpi must be from 1 to {MAX_DPI}.")
        return int(dpi)

    def export(self, graph, path, dpi=300, overwrite=False):
        """Write the graph to `path`. The suffix picks the format: png, jpg, tif, svg or pdf. A file that exists
        is replaced only with `overwrite=True`. Returns the path."""
        from xyplane.plot.export import export as write_graph

        ensure_app()
        graph = self._find(Graph, graph, "graph")
        path = Path(path)
        if path.suffix.lower() not in EXPORT_SUFFIXES:
            raise HeadlessError(f"Unsupported image type '{path.suffix}'. Use {', '.join(EXPORT_SUFFIXES)}.")
        if not path.parent.is_dir():
            raise HeadlessError(f"Folder does not exist: {path.parent}")
        if path.exists() and not overwrite:
            raise HeadlessError(f"{path.name} already exists. Pass overwrite=True (--overwrite on the command line) to replace it.")
        try:
            write_graph(graph, self.project, path, dpi=self._check_dpi(dpi))
        except (OSError, ValueError) as e:
            raise HeadlessError(f"Could not write {path.name}: {e}") from e
        return str(path)

    def render_png(self, graph, dpi=150):
        """The graph as PNG bytes, without a file."""
        from xyplane.plot.export import render_image

        ensure_app()
        graph = self._find(Graph, graph, "graph")
        image = render_image(graph, self.project, dpi=self._check_dpi(dpi))
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise HeadlessError("Could not encode the PNG image.")
        return bytes(buffer.data())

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
        guard = _ModalGuard()
        app = ensure_app()
        app.installEventFilter(guard)
        failure = None
        result = None
        try:
            result = command.run(**kwargs)
        except HeadlessError:
            raise
        except ValueError as e:
            failure = HeadlessError(str(e) or "Invalid value.")
            failure.__cause__ = e
        finally:
            app.removeEventFilter(guard)
        if guard.dialogs:
            raise HeadlessError(f"Command '{command_id}' needs a dialog ({guard.dialogs[0]}). "
                                "Dialogs are not available in background mode.")
        if failure is not None:
            raise failure
        return _plain(result)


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
    parser.add_argument("file", nargs="?", help="a .xyp project to open, or a CSV or Excel file to import")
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
