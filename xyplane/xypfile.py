import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from xyplane.model import ROLES, Board, Book, Column, Folder, Graph, Note, Project, Sheet, new_id

FORMAT = "xyplane-project"
VERSION = 1
PROJECT_JSON = "project.json"


class XypError(Exception):
    pass


def save(project, path, keep_backup=False):
    path = Path(path)
    arrays = {}
    doc = {"format": FORMAT, "version": VERSION, "root": _node_to_dict(project.root, arrays)}

    # Write to a temporary file first so a failed save never damages the existing file.
    fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(PROJECT_JSON, json.dumps(doc, ensure_ascii=False, indent=1))
                for col_id, values in arrays.items():
                    buf = io.BytesIO()
                    np.save(buf, values, allow_pickle=False)
                    zf.writestr(f"data/{col_id}.npy", buf.getvalue())
            # Without fsync a power loss after the rename can leave an empty file.
            f.flush()
            os.fsync(f.fileno())
        _verify(tmp, arrays)
        bak = path.with_name(path.name + ".bak")
        moved = keep_backup and path.exists()
        if moved:
            os.replace(path, bak)
        try:
            os.replace(tmp, path)
        except BaseException:
            # The old file is already moved aside; put it back so the path never ends up empty.
            if moved:
                try:
                    os.replace(bak, path)
                except OSError:
                    pass
            raise
    except BaseException:
        # A failed cleanup must not hide the error that caused it.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _verify(tmp, arrays):
    try:
        with zipfile.ZipFile(tmp) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise XypError(f"saved file failed verification: {bad}")
            json.loads(zf.read(PROJECT_JSON).decode("utf-8"))
            names = set(zf.namelist())
    except XypError:
        raise
    except Exception as e:
        raise XypError(f"saved file failed verification: {e}") from e
    for col_id in arrays:
        if f"data/{col_id}.npy" not in names:
            raise XypError(f"saved file failed verification: missing data/{col_id}.npy")


def load(path):
    return load_with_report(path)[0]


def load_with_report(path):
    """(project, notes). `notes` lists, in English, what was repaired while reading."""
    try:
        with zipfile.ZipFile(path) as zf:
            try:
                doc = json.loads(zf.read(PROJECT_JSON).decode("utf-8"))
            except KeyError:
                raise XypError("not an XYplane project file") from None
            if doc.get("format") != FORMAT:
                raise XypError("not an XYplane project file")
            if not isinstance(doc.get("version"), int) or doc["version"] > VERSION:
                raise XypError(f"unsupported file version: {doc.get('version')!r}")
            ctx = _Load(zf)
            root = _node_from_dict(doc["root"], ctx)
            if not isinstance(root, Folder):
                raise XypError("damaged project file: the root is not a folder")
            project = Project(root=root)
            return project, ctx.notes()
    except XypError:
        raise
    except zipfile.BadZipFile:
        raise XypError("not an XYplane project file") from None
    except OSError:
        raise
    except Exception as e:
        # Corrupt data can fail in many ways (zlib.error, RecursionError, unsupported
        # compression); none of them may escape as a crash.
        raise XypError(f"damaged project file: {e}") from e


def _node_to_dict(node, arrays):
    if isinstance(node, Folder):
        return {"type": "folder", "id": node.id, "name": node.name,
                "children": [_node_to_dict(c, arrays) for c in node.children]}
    if isinstance(node, Book):
        d = {"type": "book", "id": node.id, "name": node.name,
             "sheets": [_sheet_to_dict(s, arrays) for s in node.sheets]}
        if node.meta:
            d["meta"] = node.meta
        return d
    if isinstance(node, Graph):
        return {"type": "graph", "id": node.id, "name": node.name, "settings": node.settings}
    if isinstance(node, Board):
        return {"type": "board", "id": node.id, "name": node.name, "settings": node.settings}
    if isinstance(node, Note):
        return {"type": "note", "id": node.id, "name": node.name, "text": node.text}
    raise TypeError(f"cannot save {type(node).__name__}")


def _sheet_to_dict(sheet, arrays):
    d = {"id": sheet.id, "name": sheet.name,
         "columns": [_column_to_dict(c, arrays) for c in sheet.columns]}
    if sheet.origin:
        d["origin"] = sheet.origin
    return d


def _column_to_dict(col, arrays):
    d = {"id": col.id, "name": col.name, "long_name": col.long_name,
         "unit": col.unit, "role": col.role, "comments": col.comments, "formula": col.formula}
    if col.decimals is not None:
        d["decimals"] = col.decimals
    if col.is_numeric:
        d["kind"] = "number"
        arrays[col.id] = col.values
    else:
        d["kind"] = "text"
        d["values"] = col.values.tolist()
    return d


class _Load:
    """State of one load: the zip, the ids seen so far, and counts of repairs."""

    def __init__(self, zf):
        self.zf = zf
        self.seen = set()
        self.dup_ids = 0
        self.roles = 0
        self.texts = 0
        self.series = []

    def check_id(self, value):
        """The id to use for a node, sheet or column: `value`, or a new one when it was already taken."""
        _need(value, str, "id")
        if value in self.seen:
            self.dup_ids += 1
            value = new_id()
        self.seen.add(value)
        return value

    def notes(self):
        out = []
        if self.dup_ids:
            out.append(f"{self.dup_ids} duplicate ids were replaced")
        if self.roles:
            out.append(f"{self.roles} invalid column roles were reset to Y")
        if self.texts:
            out.append(f"{self.texts} invalid column text fields were cleared")
        out.extend(self.series)
        return out


def _need(value, kind, what):
    if not isinstance(value, kind):
        raise XypError(f"damaged project file: {what} must be {kind.__name__}")
    return value


def _clean_series(settings, name, ctx):
    if "series" not in settings:
        return
    series = settings["series"]
    if not isinstance(series, list):
        settings["series"] = []
        ctx.series.append(f"The series of {name} was not a list and was cleared")
        return
    # A series that points at a missing column is kept: the renderer skips it, and the column may be restored.
    good = [s for s in series if isinstance(s, dict)]
    if len(good) != len(series):
        settings["series"] = good
        ctx.series.append(f"{len(series) - len(good)} broken series was removed from {name}")


def _node_from_dict(d, ctx):
    kind = d.get("type")
    name = _need(d["name"], str, "name")
    if kind == "folder":
        node_id = ctx.check_id(d["id"])
        return Folder(name, [_node_from_dict(c, ctx) for c in _need(d["children"], list, "children")], id=node_id)
    if kind == "book":
        node_id = ctx.check_id(d["id"])
        return Book(name, [_sheet_from_dict(s, ctx) for s in _need(d["sheets"], list, "sheets")], id=node_id,
                    meta=d["meta"] if isinstance(d.get("meta"), dict) else {})
    if kind in ("graph", "board"):
        node_id = ctx.check_id(d["id"])
        settings = _need(d["settings"], dict, "settings")
        if kind == "graph":
            _clean_series(settings, name, ctx)
            return Graph(name, settings, id=node_id)
        return Board(name, settings, id=node_id)
    if kind == "note":
        return Note(name, _need(d["text"], str, "text"), id=ctx.check_id(d["id"]))
    raise XypError(f"unknown item type: {kind!r}")


def _sheet_from_dict(d, ctx):
    origin = d.get("origin")
    sheet_id = ctx.check_id(d["id"])
    return Sheet(_need(d["name"], str, "name"), [_column_from_dict(c, ctx) for c in _need(d["columns"], list, "columns")],
                 id=sheet_id, origin=origin if isinstance(origin, dict) else None)


def _text_field(d, key, ctx):
    value = d.get(key, "")
    if isinstance(value, str):
        return value
    ctx.texts += 1
    return ""


def _column_from_dict(d, ctx):
    col_id = _need(d["id"], str, "id")
    name = _need(d["name"], str, "name")
    if d["kind"] == "number":
        try:
            raw = ctx.zf.read(f"data/{col_id}.npy")
        except KeyError:
            raise XypError(f"missing data for column {name!r}") from None
        # allow_pickle=False: a project file from someone else must not run code on open.
        values = np.load(io.BytesIO(raw), allow_pickle=False)
        if values.dtype != np.float64 or values.ndim != 1:
            raise XypError(f"bad data for column {name!r}")
    elif d["kind"] == "text":
        values = np.array(d["values"], dtype=str)
    else:
        raise XypError(f"unknown column kind: {d['kind']!r}")
    # The id is replaced after the data is read: the .npy member is stored under the original id.
    col_id = ctx.check_id(col_id)
    role = d["role"]
    if role not in ROLES:
        ctx.roles += 1
        role = "Y"
    return Column(name, values, long_name=_text_field(d, "long_name", ctx), unit=_text_field(d, "unit", ctx),
                  role=role, comments=_text_field(d, "comments", ctx), formula=_text_field(d, "formula", ctx),
                  id=col_id, decimals=d.get("decimals"))