"""Find the columns a series points at."""

from dataclasses import dataclass
from typing import Optional

import numpy as np

from xyplane.model import Book, Folder


@dataclass
class SeriesData:
    x: np.ndarray
    y: np.ndarray
    err: Optional[np.ndarray]
    xcol: object
    ycol: object
    # Second Y (Fill Between, Floating Column) and the Label values (Line Series). `rows` and `group` are set on
    # one curve of a Line Series: the rows of the sheet it holds, its label and its position among the labels.
    y2: Optional[np.ndarray] = None
    labels: Optional[np.ndarray] = None
    rows: Optional[np.ndarray] = None
    group: Optional[str] = None
    group_index: int = 0


class ColumnIndex:
    """Columns of a project by id and by (book, sheet, name)."""

    def __init__(self, project):
        self.by_id = {}
        self.sheets = {}
        self.owner = {}
        self._walk(project.root)

    def _walk(self, folder):
        for node in folder.children:
            if isinstance(node, Folder):
                self._walk(node)
            elif isinstance(node, Book):
                for sheet in node.sheets:
                    self.sheets.setdefault((node.name.lower(), sheet.name.lower()), sheet)
                    for col in sheet.columns:
                        self.by_id[col.id] = col
                        self.owner[col.id] = (node, sheet)

    def find(self, col_id, book, sheet, name):
        # A series that has an id never falls back to the name: a deleted column must not
        # be replaced silently by a new column with the same name.
        if col_id:
            return self.by_id.get(col_id)
        if not name:
            return None
        sh = self.sheets.get(((book or "").lower(), (sheet or "").lower()))
        if sh is None:
            return None
        for col in sh.columns:
            if col.name == name:
                return col
        lowered = name.lower()
        return next((c for c in sh.columns if c.name.lower() == lowered), None)


def resolve(series, project, index=None):
    """(book, sheet, x_col, y_col, err_col) of `series`, read from the columns it points at.
    Each item is None when it cannot be found. Book and sheet are the model nodes that own the
    first column found. A series with an id never matches by name."""
    index = index or ColumnIndex(project)
    ycol = index.find(series.get("y_id"), series.get("book"), series.get("sheet"), series.get("y"))
    xcol = index.find(series.get("x_id"), series.get("book"), series.get("sheet"), series.get("x"))
    ecol = index.find(series.get("y_err_id"), series.get("book"), series.get("sheet"), series.get("y_err"))
    book = sheet = None
    for col in (ycol, xcol, ecol):
        if col is not None:
            book, sheet = index.owner[col.id]
            break
    return book, sheet, xcol, ycol, ecol


def resolve_series(index, s):
    """The data of series `s`, or None when its Y column is missing or not numeric. Without an X column
    (or with a text one) the X values are the row numbers 1, 2, 3, ..."""
    ycol = index.find(s.get("y_id"), s.get("book"), s.get("sheet"), s.get("y"))
    if ycol is None or not ycol.is_numeric:
        return None
    xcol = index.find(s.get("x_id"), s.get("book"), s.get("sheet"), s.get("x"))
    y = ycol.values
    if xcol is not None and xcol.is_numeric:
        x = xcol.values
    else:
        xcol, x = None, np.arange(1, len(y) + 1, dtype=float)
    err = None
    ecol = index.find(s.get("y_err_id"), s.get("book"), s.get("sheet"), s.get("y_err"))
    if ecol is not None and ecol.is_numeric:
        err = np.abs(ecol.values)
    n = min(len(x), len(y))
    y2 = None
    y2col = index.find(s.get("y2_id"), s.get("book"), s.get("sheet"), s.get("y2"))
    if y2col is not None and y2col.is_numeric:
        y2 = _fit(y2col.values, n)
    labels = None
    lcol = index.find(s.get("label_id"), s.get("book"), s.get("sheet"), s.get("label"))
    if lcol is not None:
        raw = lcol.values
        text = raw if not lcol.is_numeric else np.array(["" if np.isnan(v) else f"{v:g}" for v in raw], dtype=str)
        labels = _fit_text(text, n)
    return SeriesData(x[:n], y[:n], None if err is None else _fit(err, n), xcol, ycol, y2, labels)


def _fit_text(a, n):
    if a.dtype.kind not in "USO":
        a = a.astype(str)
    if len(a) >= n:
        return a[:n]
    return np.concatenate([a, np.full(n - len(a), "", dtype=a.dtype)])


def _fit(a, n):
    if len(a) >= n:
        return a[:n]
    return np.concatenate([a, np.full(n - len(a), np.nan)])
