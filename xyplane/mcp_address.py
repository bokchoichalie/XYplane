"""Address file that lets an external stdio bridge find the running MCP server."""

import json
import logging
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from xyplane.recovery import _pid_alive


def address_path():
    """Return the path of the file that holds the running server's URL and token."""
    if os.environ.get("XYPLANE_MCP_ADDRESS"):
        return Path(os.environ["XYPLANE_MCP_ADDRESS"])
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "XYplane" / "mcp.json"
    return Path.home() / ".xyplane" / "mcp.json"


LOCK_STALE_SECONDS = 5.0
LOCK_WAIT_SECONDS = 2.0


def _write_atomic(path, url, token):
    # Replace, not truncate, so a reader never sees a half-written file.
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temp.write_text(json.dumps({"url": url, "token": token, "pid": os.getpid()}), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _locked(path):
    """Hold a short exclusive lock next to the address file; yield False when it cannot be taken."""
    lock = path.with_name(f"{path.name}.lock")
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    held = False
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            held = True
            break
        except FileExistsError:
            try:
                # A crashed holder leaves its lock behind, so an old lock is ignored.
                if time.time() - lock.stat().st_mtime > LOCK_STALE_SECONDS:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                continue
            if time.monotonic() >= deadline:
                break
            time.sleep(0.01)
        except OSError:
            break
    try:
        yield held
    finally:
        if held:
            lock.unlink(missing_ok=True)


def publish(url, token):
    """Write the address unless a live other process holds it; return whether this process now holds it."""
    path = address_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _locked(path) as held:
            if not held:
                logging.warning("Could not lock the MCP address file")
                return False
            data = read_address()
            if data is not None and data["pid"] != os.getpid():
                return False
            _write_atomic(path, url, token)
            return True
    except OSError:
        logging.warning("Could not write the MCP address file")
        return False


def read_address():
    """Return the address dict, or None when there is no file or its process has ended."""
    try:
        data = json.loads(address_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("url"), str) or not isinstance(data.get("token"), str):
        return None
    pid = data.get("pid")
    if not isinstance(pid, int) or not _pid_alive(pid):
        return None
    return data


def clear_address():
    """Delete the file, but only when this process wrote it."""
    path = address_path()
    try:
        with _locked(path) as held:
            if not held:
                return
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("pid") == os.getpid():
                path.unlink()
    except (OSError, ValueError):
        pass
