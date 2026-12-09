import csv
import io
import math
import re
from datetime import date, datetime, time
from pathlib import Path

import numpy as np

from xyplane.model import Book, Column, Sheet

SEPARATORS = {"comma": ",", "tab": "\t", "semicolon": ";", "space": " ", "pipe": "|", "whitespace": "whitespace"}
EXCEL_SUFFIXES = (".xlsx", ".xlsm")
MAX_HEADER_ROWS = 3
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")


def read_csv(path, warnings=None, **opts):
    """opts: sep (None or "auto", a SEPARATORS key, or one character), skip (lines to drop at the top),
    header (None for auto, or 0 to 3 header rows: name, unit, long name), encoding.
    Notes about cells read as empty are appended to `warnings`."""
    path = Path(path)
    unknown = set(opts) - {"sep", "skip", "header", "encoding"}
    if unknown:
        raise TypeError(f"unknown option: {sorted(unknown)[0]}")
    text = _decode(path.read_bytes(), opts.get("encoding") or None)
    skip = max(0, int(opts.get("skip") or 0))
    if skip:
        text = "".join(text.splitlines(keepends=True)[skip:])
    sep = opts.get("sep")
    sep = detect_separator(text) if sep in (None, "", "auto") else SEPARATORS.get(sep, sep)
    rows = split_rows(text, sep)
    return Book(path.stem, [_build_sheet("Sheet1", rows, opts.get("header"), warnings)])


def read_excel(path, sheet=None, warnings=None, **opts):
    """sheet: None for all sheets, or a sheet name, a zero-based index, or a list of them. opts: skip, header.
    Notes about cells read as empty are appended to `warnings`."""
    from openpyxl import load_workbook

    path = Path(path)
    unknown = set(opts) - {"skip", "header"}
    if unknown:
        raise TypeError(f"unknown option: {sorted(unknown)[0]}")
    skip = max(0, int(opts.get("skip") or 0))
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        names = wb.sheetnames
        if sheet is None:
            chosen = names
        else:
            chosen = [_pick_sheet(names, s) for s in (sheet if isinstance(sheet, (list, tuple)) else [sheet])]
        sheets = []
        for name in chosen:
            rows = [list(r) for r in wb[name].iter_rows(values_only=True)][skip:]
            sheets.append(_build_sheet(name, rows, opts.get("header"), warnings))
    finally:
        wb.close()
    return Book(path.stem, sheets)


def write_csv(sheet, path, delimiter=","):
    # The BOM lets Excel open Korean text correctly; read_csv strips it.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=delimiter)
        for row in _sheet_rows(sheet):
            w.writerow("" if v is None else v for v in row)


def write_excel(book, path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    used = set()
    for sheet in book.sheets or [Sheet("Sheet1")]:
        ws = wb.create_sheet(_excel_sheet_name(sheet.name, used))
        for row in _sheet_rows(sheet):
            ws.append(row)
    wb.save(path)


def values_from_cells(cells, lost=None):
    """Numeric column (NaN for blanks) when at least half of the filled cells are numbers, otherwise text.
    For a numeric column, the count of filled cells that became NaN is appended to the list `lost`."""
    parsed = [None if _blank(v) else _number(v) for v in cells]
    filled = sum(not _blank(v) for v in cells)
    numeric = sum(p is not None for p in parsed)
    if filled == 0 or numeric * 2 >= filled:
        if lost is not None and filled > numeric:
            lost.append(filled - numeric)
        return np.array([math.nan if p is None else p for p in parsed], dtype=np.float64)
    return np.array(["" if _blank(v) else _cell_text(v) for v in cells], dtype=str)


def _decode(raw, encoding=None):
    for enc in ([encoding] if encoding else []) + ["utf-8-sig", "cp949", "latin-1"]:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    raise ValueError("cannot decode file")


def detect_separator(text):
    lines = [ln for ln in text.splitlines() if ln.strip()][:50]
    best, best_score = None, (0, 0)
    for cand in (",", "\t", ";", "|"):
        counts = [len(r) for r in csv.reader(lines, delimiter=cand)]
        score = _consistency(counts)
        if score[1] > 1 and score[0] >= 0.5 and score > best_score:
            best, best_score = cand, score
    if best is not None:
        return best
    score = _consistency([len(ln.split()) for ln in lines])
    return "whitespace" if score[1] > 1 and score[0] >= 0.8 else ","


def _consistency(counts):
    if not counts:
        return 0, 0
    top = max(set(counts), key=lambda c: (counts.count(c), c))
    return counts.count(top) / len(counts), top


def split_rows(text, sep):
    if sep == "whitespace":
        rows = [ln.split() for ln in text.splitlines()]
    else:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=sep))
    # An empty line is not a row, but a row of empty cells ("" or ",") is: it can be a blank unit row.
    return [r for r in rows if r]


def _build_sheet(name, rows, header, warnings=None):
    rows = [list(r) for r in rows]
    while rows and all(_blank(v) for v in rows[0]):
        rows.pop(0)
    width = max((len(r) for r in rows), default=0)
    rows = [r + [None] * (width - len(r)) for r in rows]
    if header in (None, ""):
        header = detect_header(rows)
    header = max(0, min(MAX_HEADER_ROWS, int(header)))
    heads = [[_cell_text(v) for v in r] for r in rows[:header]]
    body = [r for r in rows[header:] if not all(_blank(v) for v in r)]
    columns, seen = [], set()
    for j in range(width):
        base = heads[0][j] if heads and heads[0][j] else _letters(j)
        col_name, k = base, 2
        while col_name in seen:
            col_name, k = f"{base}{k}", k + 1
        seen.add(col_name)
        lost = []
        values = values_from_cells([r[j] for r in body], lost)
        if lost and warnings is not None:
            warnings.append(f"{name}/{col_name}: {lost[0]} non-numeric cell(s) were read as empty.")
        role = "X" if j == 0 else "Y" if values.dtype == np.float64 else "Label"
        columns.append(Column(col_name, values, role=role,
                              unit=heads[1][j] if len(heads) > 1 else "",
                              long_name=heads[2][j] if len(heads) > 2 else ""))
    return Sheet(name, columns)


def detect_header(rows):
    for k, r in enumerate(rows[:MAX_HEADER_ROWS + 1]):
        if any(_is_number(v) for v in r):
            return k
    return 1 if rows else 0


def _sheet_rows(sheet):
    cols = sheet.columns
    n = max((len(c.values) for c in cols), default=0)
    rows = [[c.name for c in cols]]
    has_units, has_long = any(c.unit for c in cols), any(c.long_name for c in cols)
    if has_units or has_long:
        rows.append([c.unit for c in cols])
    if has_long:
        rows.append([c.long_name for c in cols])
    for i in range(n):
        rows.append([_out_value(c, i) for c in cols])
    return rows


def _out_value(col, i):
    if i >= len(col.values):
        return None
    v = col.values[i]
    if col.is_numeric:
        return None if math.isnan(v) else float(v)
    return v or None


def _excel_sheet_name(name, used):
    base = re.sub(r"[\[\]:*?/\\]", "_", name or "Sheet")[:31] or "Sheet"
    out, k = base, 2
    while out.lower() in used:
        suffix = f"_{k}"
        out, k = base[:31 - len(suffix)] + suffix, k + 1
    used.add(out.lower())
    return out


def _pick_sheet(names, sheet):
    if isinstance(sheet, int):
        if not -len(names) <= sheet < len(names):
            raise ValueError(f"sheet index out of range: {sheet}")
        return names[sheet]
    if sheet not in names:
        raise ValueError(f"no such sheet: {sheet!r}")
    return sheet


def _letters(j):
    s, j = "", j + 1
    while j:
        j, r = divmod(j - 1, 26)
        s = chr(65 + r) + s
    return s


def _blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def _is_number(v):
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return True
    return isinstance(v, str) and _NUMBER.fullmatch(v.strip()) is not None


def _number(v):
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return None
    return None


def _cell_text(v):
    if v is None:
        return ""
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()
