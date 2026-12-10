"""Crash log writer and global unhandled-exception hooks."""

import os
import platform
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from xyplane import __version__

MAX_LOG_FILES = 20


def logs_dir():
    """Return the directory where crash logs are stored."""
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "XYplane" / "logs"
    return Path.home() / ".xyplane" / "logs"


def _prune_old_logs(directory):
    files = sorted(
        (p for p in directory.glob("crash-*.log") if p.is_file()),
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    for old in files[MAX_LOG_FILES:]:
        try:
            old.unlink()
        except OSError:
            pass


def write_crash_log(exc_type, exc_value, exc_tb, *, context=""):
    """Write a UTF-8 crash report file and prune older logs beyond MAX_LOG_FILES."""
    directory = logs_dir()
    directory.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    stem = f"crash-{now.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    target = directory / f"{stem}.log"
    counter = 1
    while target.exists():
        target = directory / f"{stem}-{counter}.log"
        counter += 1

    header = [
        f"Timestamp: {now.isoformat(timespec='seconds')}",
        f"XYplane: {__version__}",
        f"Python: {sys.version.splitlines()[0]}",
        f"Platform: {platform.platform()}",
    ]
    if context:
        header.append(f"Context: {context}")
    header.append("")
    tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    target.write_text("\n".join(header) + tb_text, encoding="utf-8")
    _prune_old_logs(directory)
    return target


def install_hooks():
    """Install sys.excepthook and threading.excepthook to record unhandled exceptions."""
    prev_sys = sys.excepthook

    def _sys_hook(exc_type, exc_value, exc_tb):
        if not issubclass(exc_type, KeyboardInterrupt):
            try:
                write_crash_log(exc_type, exc_value, exc_tb)
            except Exception:
                pass
        prev_sys(exc_type, exc_value, exc_tb)

    sys.excepthook = _sys_hook

    if hasattr(threading, "excepthook"):
        prev_thread = threading.excepthook

        def _thread_hook(args):
            if not issubclass(args.exc_type, SystemExit):
                try:
                    tname = args.thread.name if args.thread is not None else "unknown"
                    write_crash_log(args.exc_type, args.exc_value, args.exc_traceback, context=f"thread:{tname}")
                except Exception:
                    pass
            prev_thread(args)

        threading.excepthook = _thread_hook
