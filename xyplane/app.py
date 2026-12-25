import ctypes
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from xyplane import crashlog, guigc, prefs
from xyplane.model import Book, Column, Folder, Project, Sheet
from xyplane.ui import theme
from xyplane.ui.splash import SplashScreen

APP_NAME = theme.APP_NAME
ICON_PATH = theme.ROOT / "branding" / "windows" / "xyplane-light.ico"


def starter_project():
    """Return the initial workspace tree: Folder 1 > Book 1 under the project."""
    book = Book("Book 1", [Sheet("Sheet1", [Column("A", role="X"), Column("B")])])
    return Project(Folder("Project", [Folder("Folder 1", [book])]))


def build_window(project=None, autostart_mcp=True):
    """Create a MainWindow with all UI modules installed and, by default, the starter project opened."""
    from xyplane.ui import analysis, assistant, board, graph, importer, note, sheet, statusbar
    from xyplane.ui.mainwindow import MainWindow, iter_nodes

    starter = project is None
    window = MainWindow(starter_project() if starter else project)
    # The order sets the order of toolbar groups. The Book toolbar reads Plot | column buttons | kind
    # buttons, so graph adds its last group after sheet. Menus have a fixed order.
    for module in (graph, sheet):
        module.install(window)
    graph.install_kind_buttons(window)
    for module in (board, importer, note, analysis, statusbar):
        module.install(window)
    assistant.install(window, autostart_mcp=autostart_mcp)
    if starter:
        book = next((node for node in iter_nodes(window.project.root) if isinstance(node, Book)), None)
        if book is not None:
            window.open_item(book)
            item = window._tree_items.get(book.id)
            if item is not None:
                window._tree.setCurrentItem(item)
        window.mark_modified(False)
    return window


def startup_file_arg(argv):
    """Return the first non-flag file path passed on the command line, or None."""
    for raw in argv[1:]:
        text = str(raw).strip()
        if not text or text.startswith("-"):
            continue
        return Path(text)
    return None


def open_startup_arg(window, argv):
    """Open a project or supported data file passed via command-line arguments."""
    path = startup_file_arg(argv)
    if path is None:
        return False
    suffix = path.suffix.lower()
    if suffix == ".xyp":
        return bool(window.open_project(path))
    from xyplane.ui import importer
    supported = importer.CSV_SUFFIXES + importer.EXCEL_SUFFIXES + (importer.OPJU_SUFFIX,)
    if suffix in supported:
        return importer.handle_drop(window, [str(path)]) > 0
    window.show_error(f"Could not open {path.name}.", "Unsupported file type.")
    return False


def last_recent_path():
    """The first entry of the recent list, or None. Read it before building a window: the window prunes
    missing files from the list, which would make an older project look like the last one."""
    recent = prefs.recent_files()
    return Path(recent[0]) if recent else None


def reopen_last_project(window, path):
    """Reopen the project `path` (from last_recent_path). Return False and keep the current project on any
    problem."""
    if path is None:
        return False
    path = Path(path)
    # Data files in the recent list are not projects, so only .xyp is reopened.
    if path.suffix.lower() != ".xyp":
        return False
    if not path.is_file():
        window.status_message(f"Could not reopen {path.name}: file not found.")
        return False
    # A modal dialog must not open at startup, so a bad file goes to the status bar.
    return bool(window.open_project(
        path, on_error=lambda p, text: window.status_message(f"Could not reopen {Path(p).name}: {text}")))


def open_startup_project(window, argv, last_path):
    """Open what the program starts with. Priority: a file on the command line, a recovered backup, the last
    project. Without any of them the starter project stays. A window started by New project keeps the starter
    project: the recovery backups and the last project belong to the windows that are still open."""
    from xyplane.ui.mainwindow import NEW_FLAG
    if NEW_FLAG in argv[1:]:
        return False
    if startup_file_arg(argv) is not None:
        return open_startup_arg(window, argv)
    if window.check_recovery():
        return True
    return reopen_last_project(window, last_path)


UNHANDLED_ERROR_TEXT = (
    "Something went wrong. The action may not have finished. Details are in Help › Open Logs Folder.")


def note_console_missing():
    """Leave a line in the logs folder, because a process without a console has no stderr to tell the user."""
    try:
        directory = crashlog.logs_dir()
        directory.mkdir(parents=True, exist_ok=True)
        with open(directory / "cli.log", "a", encoding="utf-8") as log:
            log.write("--mcp needs a console. Use xyplane-cli.exe for --mcp.\n")
    except OSError:
        pass


class Application(QApplication):
    """macOS hands over a file opened in Finder as an event, not as an argument."""

    def __init__(self, argv):
        super().__init__(argv)
        self._open_file = None
        self._waiting = []

    def event(self, event):
        if event.type() == QEvent.FileOpen and event.file():
            if self._open_file is None:
                self._waiting.append(event.file())
            else:
                # Opening may ask to save first, and a dialog must not run inside the system's callback.
                QTimer.singleShot(0, lambda path=event.file(): self._open_file(path))
            return True
        return super().event(event)

    def take_waiting_file(self):
        """The last file that arrived before the window could open it, or None."""
        waiting, self._waiting = self._waiting, []
        return waiting[-1] if waiting else None

    def open_files_with(self, open_file):
        self._open_file = open_file


def main():
    args = sys.argv[1:]
    own_args = args[:args.index("--")] if "--" in args else args
    if "--mcp" in own_args:
        if sys.stdin is None or sys.stdout is None:
            # A windowed build has no console streams, so the client would only see a dead process.
            note_console_missing()
            return 2
        from xyplane import mcp_stdio
        return mcp_stdio.main(args)
    if "--background" in own_args or "--help" in own_args or "-h" in own_args:
        from xyplane import headless
        return headless.main(args)
    if sys.platform == "win32":
        # Without its own AppUserModelID, Windows groups the window under
        # python.exe and shows the Python icon in the taskbar.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("XYplane.App")

    app = Application(sys.argv)
    guigc.install(app)
    shown = {}

    def notify_error(log_path, exc_type, exc_value):
        window = shown.get("window")
        if window is not None:
            window.status_message(UNHANDLED_ERROR_TEXT)

    crashlog.install_hooks(on_error=notify_error)
    try:
        crashlog.enable_native_log()
        app.aboutToQuit.connect(crashlog.close_native_log)
    except OSError:
        pass
    app.setApplicationName(APP_NAME)
    if sys.platform != "darwin":
        # On macOS this would replace the Dock icon of the app bundle with the small Windows one.
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    theme.apply(app)

    splash = SplashScreen()
    splash.show()

    def step(text, pct):
        splash.set_step(text, pct)
        app.processEvents()

    try:
        step("Starting…", 5)
        step("Loading interface…", 25)
        step("Preparing the project…", 60)
        last_path = last_recent_path()
        window = build_window()
        window._persist_window_state = True
        window.restore_window_state()
        step("Opening the window…", 90)
        window.show()
        shown["window"] = window
    except Exception:
        crashlog.write_crash_log(*sys.exc_info(), context="startup")
        splash.show_error("XYplane could not start.", traceback.format_exc())
        splash.closed.connect(app.quit)
        return app.exec()

    step("Ready", 100)
    splash.finish(window)
    app.open_files_with(lambda path: open_startup_arg(window, [sys.argv[0], path]))
    waiting = app.take_waiting_file()
    argv = [*sys.argv, waiting] if waiting else sys.argv
    try:
        open_startup_project(window, argv, last_path)
    except Exception:
        crashlog.write_crash_log(*sys.exc_info(), context="startup")
        window.status_message("Could not open the startup project.")
    window.start_autosave()
    return app.exec()
