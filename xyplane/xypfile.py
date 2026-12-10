import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from xyplane.model import Board, Book, Column, Folder, Graph, Note, Project, Sheet

FORMAT = "xyplane-project"
VERSION = 1
PROJECT_JSON = "project.json"


class XypError(Exception):
    pass


def save(project, path):
    path = Path(path)
    arrays = {}
    doc = {"format": FORMAT, "version": VERSION, "root": _node_to_dict(project.root, arrays)}

    # Write to a temporary file first so a failed save never damages the existing file.
    fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f, zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(PROJECT_JSON, json.dumps(doc, ensure_ascii=False, indent=1))
            for col_id, values in arrays.items():
                buf = io.BytesIO()
                np.save(buf, values, allow_pickle=False)
                zf.writestr(f"data/{col_id}.npy", buf.getvalue())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def load(path):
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
            return Project(root=_node_from_dict(doc["root"], zf))
    except zipfile.BadZipFile:
        raise XypError("not an XYplane project file") from None
    except (AttributeError, KeyError, TypeError, ValueError) as e:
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


def _node_from_dict(d, zf):
    kind = d.get("type")
    if kind == "folder":
        return Folder(d["name"], [_node_from_dict(c, zf) for c in d["children"]], id=d["id"])
    if kind == "book":
        return Book(d["name"], [_sheet_from_dict(s, zf) for s in d["sheets"]], id=d["id"],
                    meta=d["meta"] if isinstance(d.get("meta"), dict) else {})
    if kind == "graph":
        return Graph(d["name"], d["settings"], id=d["id"])
    if kind == "board":
        return Board(d["name"], d["settings"], id=d["id"])
    if kind == "note":
        return Note(d["name"], d["text"], id=d["id"])
    raise XypError(f"unknown item type: {kind!r}")


def _sheet_from_dict(d, zf):
    origin = d.get("origin")
    return Sheet(d["name"], [_column_from_dict(c, zf) for c in d["columns"]], id=d["id"],
                 origin=origin if isinstance(origin, dict) else None)


def _column_from_dict(d, zf):
    if d["kind"] == "number":
        try:
            raw = zf.read(f"data/{d['id']}.npy")
        except KeyError:
            raise XypError(f"missing data for column {d['name']!r}") from None
        # allow_pickle=False: a project file from someone else must not run code on open.
        values = np.load(io.BytesIO(raw), allow_pickle=False)
        if values.dtype != np.float64 or values.ndim != 1:
            raise XypError(f"bad data for column {d['name']!r}")
    elif d["kind"] == "text":
        values = np.array(d["values"], dtype=str)
    else:
        raise XypError(f"unknown column kind: {d['kind']!r}")
    return Column(d["name"], values, long_name=d["long_name"], unit=d["unit"], role=d["role"],
                  comments=d.get("comments", ""), formula=d.get("formula", ""), id=d["id"], decimals=d.get("decimals"))
