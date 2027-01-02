"""Start of the browser build. The page calls main(); a test calls start() with its own host."""

import base64
import json
import logging
import sys

CLOSED_TEXT = "XYplane was closed"
CLOSED_DETAILS = "Reload the page to start it again."
BYTES_KEY = "@bytes"


def _for_page(value):
    """A setting as the page can keep it: JSON. Bytes travel as base64 text."""
    if isinstance(value, (bytes, bytearray)):
        return {BYTES_KEY: base64.b64encode(bytes(value)).decode("ascii")}
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return str(value)
    return value


def _from_page(value):
    if isinstance(value, dict) and set(value) == {BYTES_KEY}:
        from PySide6.QtCore import QByteArray
        return QByteArray(base64.b64decode(value[BYTES_KEY]))
    return value


def _sync_settings(gui, store):
    """QSettings lives in one dictionary. A change goes to the page with the next batch, which keeps it in the
    browser's local storage."""
    state = {"changed": False}

    def changed():
        state["changed"] = True

    def send():
        if state["changed"]:
            state["changed"] = False
            gui.cmds.append({"c": "settings", "values": {key: _for_page(value) for key, value in store.values.items()}})

    store.on_change = changed
    gui.idle_hooks.append(send)


def _keep_backups(gui, host, kept, staging):
    """The recovery backups outlive the tab: the page keeps them, and gives back those of a tab that ended
    with unsaved work. The application then asks its own question about them."""
    from xyplane import recovery

    from . import keep

    def back_up_recovered_work():
        # The application deletes the backup it recovered and writes the next one only after a change or the
        # autosave interval. On the desktop a copy in the Recovered folder covers that time; here that folder
        # goes with the tab.
        window = gui.main_window
        if window is not None and window.isWindowModified():
            window.save_recovery_backup()

    backups = keep.KeptFolder(host, recovery.recovery_dir())
    backups.after_take = back_up_recovered_work
    try:
        backups.restore(staging, kept)
    except OSError:
        # A backup that cannot come back must not keep the application from starting.
        logging.exception("Could not take back the kept backups")
    gui.idle_hooks.append(backups.sync)


def _script_call(name, arguments):
    from . import automation
    return automation.call(name, arguments)


def start(host, settings=None, width=1280, height=800, dpr=1.0, browser_paths=False, kept=(), staging=""):
    """Join the toolkit to the page. `browser_paths` makes a test under CPython take the browser's code paths.
    `kept` lists the backups the page kept ({name, at}), which lie in the folder `staging`."""
    from PySide6 import _core, _paint, _widget

    from . import patches
    gui = _widget.GUI
    gui.host = host
    _paint.set_text_measurer(host.measure_text)
    store = _core.settings_store()
    store.values = {key: _from_page(value) for key, value in (settings or {}).items()}
    _sync_settings(gui, store)
    patches.install(browser_paths)
    gui.viewport(width, height, dpr)
    _keep_backups(gui, host, kept, staging)
    gui.script_call = _script_call
    return gui


def main(settings_json, width, height, dpr, kept_json="[]"):
    from . import host as page
    from .keep import STAGING
    host = page.Host()
    gui = start(host, json.loads(settings_json or "{}"), width, height, dpr, kept=json.loads(kept_json),
                staging=STAGING)
    gui.raise_errors = False
    sys.argv = ["xyplane"]
    from xyplane import app

    from . import patches
    patches.add_homepage_item()
    patches.use_browser_eyedropper()
    code = app.main()
    host.post({"t": "fatal", "text": CLOSED_TEXT, "details": CLOSED_DETAILS})
    return code
