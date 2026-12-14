"""The Report view of a result sheet: the tables that an analysis put side by side, one under the other.

report_blocks(columns) -> [[Column]]   The tables of a result sheet, in order.
report_html(sheet) -> str              The sheet as a report page.
ReportView                             The widget that shows report_html.
"""

from html import escape

import numpy as np
from PySide6.QtWidgets import QFrame, QTextBrowser

from xyplane.ui import theme

# A table longer than this is cut in the report; the Data view shows every row.
MAX_ROWS = 200


def report_blocks(columns, starts=None):
    """Split the columns of a result sheet into its tables. A table ends where the length of the columns changes.
    With `starts` (the ids of the columns that begin a table, from the analysis) a table also begins at those
    columns. Without it a table also begins at a text column that labels the rows of the numbers after it
    (Parameter, Statistic, Source); a text column at the end of a table (Reject H0, Normal) stays in that table."""
    blocks = []
    for i, col in enumerate(columns):
        block = blocks[-1] if blocks else None
        nxt = columns[i + 1] if i + 1 < len(columns) else None
        if starts is not None:
            starts_table = col.id in starts
        else:
            starts_table = (not col.is_numeric and nxt is not None and nxt.is_numeric
                            and len(nxt.values) == len(col.values) and any(c.is_numeric for c in block or []))
        if block is None or len(col.values) != len(block[0].values) or starts_table:
            blocks.append([col])
        else:
            block.append(col)
    return blocks


def cell_text(col, value):
    if not col.is_numeric:
        return str(value)
    if not np.isfinite(value):
        return "--"
    if col.decimals is not None:
        return format(value, f".{col.decimals}f")
    return format(value, ".6g")


def _table(block):
    rows = len(block[0].values)
    shown = min(rows, MAX_ROWS)
    head = "".join(
        f'<th align="{"right" if c.is_numeric else "left"}" style="border-bottom:1px solid {theme.LINE2};">'
        f"{escape(c.long_name or c.name)}</th>" for c in block)
    body = []
    for r in range(shown):
        cells = "".join(
            f'<td align="{"right" if c.is_numeric else "left"}" style="border-bottom:1px solid {theme.LINE};">'
            f"{escape(cell_text(c, c.values[r]))}</td>" for c in block)
        body.append(f"<tr>{cells}</tr>")
    more = (f'<p style="color:{theme.TEXT3};">{rows - shown} more rows. Open Data to see every row.</p>'
            if rows > shown else "")
    return (f'<table cellspacing="0" cellpadding="5" style="border-collapse:collapse; margin-bottom:18px;">'
            f'<tr style="background:{theme.PANEL_HEAD};">{head}</tr>{"".join(body)}</table>{more}')


def report_html(sheet):
    columns = [c for c in sheet.columns if len(c.values)]
    title = sheet.columns[0].comments if sheet.columns else ""
    parts = [f'<p style="font-size:14px; font-weight:600; color:{theme.INK};">{escape(title)}</p>'] if title else []
    starts = (sheet.origin or {}).get("tables")
    parts += [_table(block) for block in report_blocks(columns, set(starts) if starts else None)]
    if not columns:
        parts.append(f'<p style="color:{theme.TEXT3};">This sheet has no values.</p>')
    return f'<body style="color:{theme.INK};">{"".join(parts)}</body>'


class ReportView(QTextBrowser):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ReportView")
        self.setFrameShape(QFrame.NoFrame)
        self.setOpenLinks(False)
        self.document().setDocumentMargin(16)
        self.setStyleSheet(f"QTextBrowser#ReportView {{ background: {theme.WORK}; border: 0; }}")

    def show_sheet(self, sheet):
        bar = self.verticalScrollBar()
        top = bar.value()
        self.setHtml(report_html(sheet))
        bar.setValue(top)
