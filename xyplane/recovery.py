"""Autosave backups and crash recovery entries."""

import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from xyplane import xypfile


@dataclass
class RecoveryEntry:
    session_id: str
    xyp_path: Path
    meta_path: Path
    source_path: str | None
    saved_at: str
    title: str


def recovery_dir():
    """Return the directory where session recovery backups are kept."""
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "XYplane" / "recovery"
    return Path.home() / ".xyplane" / "recovery"


def new_session_id():
    """Return a unique backup identifier for the current window session."""
    return f"session-{os.getpid()}-{uuid4().hex[:8]}"


def save_backup(session_id, project, source_path=None):
    """Atomically write `<session_id>.xyp` and `<session_id>.json` in recovery_dir()."""
    directory = recovery_dir()
    directory.mkdir(parents=True, exist_ok=True)
    src = Path(source_path) if source_path is not None else None
    final_xyp = directory / f"{session_id}.xyp"
    tmp_xyp = directory / f"{session_id}.xyp.tmp"
    xypfile.save(project, tmp_xyp)
    os.replace(tmp_xyp, final_xyp)

    meta = {
        "session_id": session_id,
        "source_path": str(src) if src is not None else None,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "title": src.name if src is not None else "Untitled",
    }
    final_json = directory / f"{session_id}.json"
    tmp_json = directory / f"{session_id}.json.tmp"
    tmp_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_json, final_json)
    return final_xyp


def clear_backup(session_id):
    """Remove all backup and temp files belonging to `session_id`."""
    directory = recovery_dir()
    for suffix in (".xyp", ".xyp.tmp", ".json", ".json.tmp"):
        (directory / f"{session_id}{suffix}").unlink(missing_ok=True)


def pending_backups(exclude_session_id=None):
    """Return unrecovered backups ordered newest-first, skipping `exclude_session_id`."""
    directory = recovery_dir()
    if not directory.is_dir():
        return []
    entries = []
    for xyp_path in directory.glob("session-*.xyp"):
        session_id = xyp_path.stem
        if exclude_session_id and session_id == exclude_session_id:
            continue
        meta_path = directory / f"{session_id}.json"
        source_path = None
        saved_at = datetime.fromtimestamp(xyp_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        title = "Untitled"
        if meta_path.is_file():
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    source_path = data.get("source_path") or None
                    saved_at = str(data.get("saved_at") or saved_at)
                    title = str(data.get("title") or (Path(source_path).name if source_path else "Untitled"))
            except (OSError, ValueError):
                pass
        entries.append((xyp_path.stat().st_mtime, RecoveryEntry(
            session_id=session_id,
            xyp_path=xyp_path,
            meta_path=meta_path,
            source_path=source_path,
            saved_at=saved_at,
            title=title,
        )))
    entries.sort(key=lambda item: item[0], reverse=True)
    return [entry for _, entry in entries]


def discard_backup(entry):
    """Delete the backup and metadata files for a RecoveryEntry."""
    entry.xyp_path.unlink(missing_ok=True)
    entry.meta_path.unlink(missing_ok=True)
