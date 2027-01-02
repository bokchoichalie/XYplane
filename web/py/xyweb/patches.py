"""What a browser does not have, bridged before the desktop code is imported: threads, local servers, folders
of the file manager and other processes."""

import importlib.util
import io
import os
import sys
import threading
import types
import zipfile

DESKTOP_ONLY = "This needs the desktop version of XYplane."
HOMEPAGE_URL = "https://bokchoichalie.github.io/XYplane/"


def _of_application(thread):
    target = getattr(thread, "_target", None)
    return str(getattr(target, "__module__", "")).startswith("xyplane")


def _threads():
    """A browser tab gives Python one thread, so the work of a thread runs where it is started. The page is
    brought up to date first: the wait cursor the caller set is on screen while the work runs. Under CPython
    (a test) only the application's threads run this way; the test's own tools keep real threads."""
    start, join, is_alive = threading.Thread.start, threading.Thread.join, threading.Thread.is_alive
    everywhere = sys.platform == "emscripten"

    def start_inline(thread):
        if not everywhere and not _of_application(thread):
            return start(thread)
        from PySide6._widget import GUI
        GUI.flush()
        thread._xy_inline = True
        thread.run()

    def join_inline(thread, timeout=None):
        if not getattr(thread, "_xy_inline", False):
            return join(thread, timeout)

    def alive_inline(thread):
        return False if getattr(thread, "_xy_inline", False) else is_alive(thread)

    threading.Thread.start = start_inline
    threading.Thread.join = join_inline
    threading.Thread.is_alive = alive_inline
    _futures()


def _futures():
    """Work that waits for an answer of the window (an approval) waits on a future. With one thread the window
    can only answer while the wait runs the event loop."""
    from concurrent.futures import Future
    result = Future.result
    if getattr(result, "_xy_bridge", False):
        return

    def result_with_events(future, timeout=None):
        if not future.done() and threading.current_thread() is threading.main_thread():
            from PySide6.QtCore import QEventLoop, QTimer
            loop = QEventLoop()
            future.add_done_callback(lambda _future: loop.quit())
            if timeout is not None:
                QTimer.singleShot(max(1, int(timeout * 1000)), loop.quit)
            if not future.done():
                loop.exec()
            return result(future, 0)
        return result(future, timeout)

    result_with_events._xy_bridge = True
    Future.result = result_with_events


class _Unavailable:
    def __init__(self, *args, **kwargs):
        raise OSError(DESKTOP_ONLY)


def _module(name, **members):
    module = types.ModuleType(name)
    module.__dict__.update(members)
    sys.modules[name] = module
    parent, _, child = name.rpartition(".")
    if parent:
        setattr(sys.modules[parent], child, module)
    return module


def _missing(top):
    if top in sys.modules:
        return False
    try:
        return importlib.util.find_spec(top) is None
    except (ImportError, ValueError):
        return True


def _local_servers(force):
    """The Assistant's server for outside tools listens on a socket of this computer. Its imports must load;
    starting it fails with the error the settings dialog already reports."""
    if force or _missing("mcp"):
        _module("mcp")
        _module("mcp.server")
        _module("mcp.server.fastmcp", FastMCP=_Unavailable)
        _module("mcp.types", ToolAnnotations=_Unavailable)
    if force or _missing("starlette"):
        _module("starlette")
        _module("starlette.responses", Response=_Unavailable)
    if force or _missing("uvicorn"):
        _module("uvicorn", Config=_Unavailable, Server=_Unavailable)
        _module("uvicorn.protocols")
        _module("uvicorn.protocols.http")
        _module("uvicorn.protocols.http.h11_impl", H11Protocol=_Unavailable)


def _folder_as_zip(folder):
    """(bytes, file count) of a zip with the files under `folder`."""
    buffer = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, _dirs, names in os.walk(folder):
            for name in sorted(names):
                path = os.path.join(root, name)
                archive.write(path, os.path.relpath(path, folder).replace("\\", "/"))
                count += 1
    return buffer.getvalue(), count


def _show_folder(folder):
    """A folder of the application has no window in a browser. Its files are offered as one download."""
    from PySide6._widget import GUI
    from PySide6.QtWidgets import QApplication, QMessageBox
    data, count = _folder_as_zip(folder) if os.path.isdir(folder) else (b"", 0)
    if not count:
        QMessageBox.information(QApplication.activeWindow(), "XYplane", "This folder is empty.")
        return True
    name = "xyplane-" + (os.path.basename(os.path.normpath(folder)) or "files").lower() + ".zip"
    GUI.flush()
    GUI.host.post_bytes({"t": "ui", "cmds": [{"c": "download", "name": name, "mime": "application/zip"}]}, data)
    return True


def _desktop():
    """What the desktop does outside the application's own windows."""
    from PySide6 import _core, _gui
    from PySide6._widget import GUI

    open_url = _gui.QDesktopServices.openUrl
    if getattr(open_url, "_xy_bridge", False):
        return

    def open_url_or_folder(url):
        if getattr(url, "isLocalFile", lambda: False)():
            return _show_folder(url.toLocalFile())
        return open_url(url)

    def start_detached(program, arguments=None, working_directory=None):
        # Another XYplane is another tab of this page.
        GUI.cmds.append({"c": "new-window"})
        return True, 0

    open_url_or_folder._xy_bridge = True
    _gui.QDesktopServices.openUrl = staticmethod(open_url_or_folder)
    _core.QProcess.startDetached = staticmethod(start_detached)


def add_homepage_item():
    """The menu bar gets a way back to the web site after Help. The site opens in a new tab: the work in this
    one stays."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QMenuBar
    from xyplane.ui.mainwindow import MainWindow

    build_menus = MainWindow._build_menus

    def build_menus_with_homepage(window):
        build_menus(window)
        action = window.menuWidget().findChild(QMenuBar).addAction("Go to homepage")
        action.triggered.connect(lambda _=False: QDesktopServices.openUrl(QUrl(HOMEPAGE_URL)))

    MainWindow._build_menus = build_menus_with_homepage


def use_browser_eyedropper():
    """A page sees only itself. The browser's own eyedropper also reaches what is outside the page. Without one
    the color panel has no eyedropper button."""
    from PySide6._widget import GUI
    from xyplane.ui import eyedropper

    found = []

    def available():
        if not found:
            found.append(bool(GUI.request("pick-color", probe=True)))
        return found[0]

    def start(slot):
        from PySide6.QtWidgets import QApplication
        popup = QApplication.activePopupWidget()
        if popup is not None:
            popup.close()
        color = GUI.request("pick-color")
        if color:
            slot(color)

    eyedropper.available = available
    eyedropper.start = start


def install(force=False):
    """`force` replaces the modules even where they exist: a test under CPython then takes the browser's path."""
    if force or sys.platform == "emscripten":
        _threads()
        _desktop()
    _local_servers(force)
