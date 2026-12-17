"""Advisory lock file next to a project, so a second window can warn before it overwrites the first."""

import json
import os
from pathlib import Path

from xyplane import recovery


def lock_path(path):
    path = Path(path)
    return path.with_name(path.name + ".lock")


def _read(lock):
    try:
        data = json.loads(lock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def acquire(path, session_id):
    """Write the lock for `path`. Returns the holder dict when another running process has it, else None.
    A lock that cannot be written is ignored: the lock helps the user but must never block opening."""
    lock = lock_path(path)
    held = _read(lock)
    if held is not None and held.get("session_id") != session_id:
        pid = held.get("pid")
        if isinstance(pid, int) and recovery._pid_alive(pid):
            return held
    try:
        lock.write_text(json.dumps({"pid": os.getpid(), "session_id": session_id}),
                        encoding="utf-8")
    except OSError:
        pass
    return None


def release(path, session_id):
    """Delete the lock of `path` if this session owns it."""
    lock = lock_path(path)
    try:
        held = _read(lock)
        if held is not None and held.get("session_id") == session_id:
            lock.unlink()
    except OSError:
        pass
