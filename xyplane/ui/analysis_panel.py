"""The ANALYSIS panel: the analyses of the current graph or book, and the form of the chosen one.

AnalysisPanel(window, apply, status)   `apply(window, owner, record)` runs and writes a record,
                                        `status(project, record, index)` gives its state.
The panel puts itself into window.set_analysis_widget() while a graph or a book is the editor of the window and
takes itself out for other editors. A detached window gets a panel of its own (`clone_for`) for its one editor. Its form edits the record directly (input column ids, parameters), so the record
always holds the form; Apply writes the result and Revert goes back to the last applied form.

While the record of a graph is a Preview (or Changed), the panel calculates it again on every form edit and shows
the curves as red overlays on the graph tab (GraphEditor.set_overlays). The chosen analysis also gets its
applied series drawn at 3 pt. Overlays are never written to the model."""

import copy
import logging
import time

import numpy as np
from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QScrollArea, QSizePolicy, QStyledItemDelegate,
    QVBoxLayout, QWidget,
)

from xyplane.model import Book, Folder, Graph
from xyplane.plot.data import ColumnIndex
from xyplane.ui import theme
from xyplane.ui.analysis_core import (
    AnalysisError, check_inputs, edit_records, find_record, find_sheet, next_sheet_name, records, resolve_inputs,
    run_op, set_show, store,
)
from xyplane.ui.analysis_ops import OPS
from xyplane.ui.graph import GraphEditor, hub_for
from xyplane.ui.kit import (
    PANEL_EDGE_PX, SEMIBOLD, CheckBox, Dropdown, NumberField, PropertyRow, SectionGrid, StackedField, TextField,
    accent_button, keep_panel_edge, push_button,
)
from xyplane.ui.properties import ElidedLabel

log = logging.getLogger(__name__)

PREVIEW_COLOR = "#E53935"
PREVIEW_WIDTH_PT = 1.5
CHOSEN_WIDTH_PT = 3.0
# A calculation slower than this waits PREVIEW_DELAY_MS after the last edit, so typing stays smooth.
PREVIEW_SLOW_S = 0.05
PREVIEW_DELAY_MS = 150

EMPTY_HINT = "No analyses yet. Use the Analyze or Statistics menu."
ROW_NUMBER = "(row number)"
NO_COLUMN = "(none)"
PLACES = (("columns", "This sheet"), ("sheet", "New sheet"))
NAME_WIDTH = 84
ROW_HEIGHT = 28
ROW_GAP = 8
NAME_ROLE = Qt.UserRole + 1
STATE_ROLE = Qt.UserRole + 2


class _PickDelegate(QStyledItemDelegate):
    """A row of the open Analysis list: the name on the left, its state in small gray on the right. The closed box
    shows the name alone, in semibold, like the Selection box of Properties."""

    PAD = 8

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.text = ""

    def paint(self, p, option, index):
        super().paint(p, option, index)
        rect = option.rect.adjusted(self.PAD, 0, -self.PAD, 0)
        small = QFont(option.font)
        small.setPixelSize(11)
        small.setWeight(QFont.Weight.Normal)
        state = index.data(STATE_ROLE) or ""
        p.save()
        p.setFont(small)
        p.setPen(QColor(theme.TEXT2))
        p.drawText(rect, Qt.AlignVCenter | Qt.AlignRight, state)
        font = QFont(option.font)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor(theme.INK))
        room = max(0, rect.width() - QFontMetrics(small).horizontalAdvance(state) - self.PAD)
        p.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(font).elidedText(index.data(NAME_ROLE) or "", Qt.ElideRight, room))
        p.restore()


def _step(field):
    return 0.1 if field.hi - field.lo <= 10 else 1.0


_ANY_OWNER = object()


def owner_of(editor):
    """The Graph or Book whose analyses the panel lists for this editor, or None."""
    if isinstance(editor, GraphEditor):
        return editor.graph
    if getattr(editor, "editor_kind", None) == "book" and isinstance(getattr(editor, "book", None), Book):
        return editor.book
    return None


def _column_label(c):
    return f"{c.name} ({c.long_name})" if c.long_name else c.name


def _fill_checks(widget, items, selected):
    widget.clear()
    for value, label in items:
        item = QListWidgetItem(label)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if value in selected else Qt.Unchecked)
        item.setData(Qt.UserRole, value)
        widget.addItem(item)
    widget.setFixedHeight(min(max(len(items), 1), 5) * 28 + 4)


def _checked(widget):
    return [widget.item(i).data(Qt.UserRole) for i in range(widget.count())
            if widget.item(i).checkState() == Qt.Checked]


def make_widget(field):
    """The widget that edits one Field, set to its default."""
    k = field.kind
    # Number boxes are live: the preview follows each digit typed.
    if k == "int":
        w = NumberField(minimum=int(field.lo), maximum=int(min(field.hi, 2_000_000_000)), step=1, decimals=0,
                        live=True)
    elif k == "float":
        w = NumberField(minimum=field.lo, maximum=field.hi, step=_step(field), decimals=field.decimals, live=True)
    elif k == "optfloat":
        w = TextField(placeholder="Required" if field.need else "Auto")
    elif k == "choice":
        w = Dropdown()
        for value, label in field.choices:
            w.addItem(label, value)
    elif k == "bool":
        w = CheckBox(field.label)
    elif k == "text":
        w = TextField(placeholder="Required" if field.need else "")
    elif k == "multi":
        w = QListWidget()
        _fill_checks(w, field.choices, [])
    else:
        raise ValueError(f"unknown field kind: {k!r}")
    if field.tip:
        w.setToolTip(field.tip)
    set_widget_value(field, w, list(field.default) if k == "multi" else field.default)
    return w


def set_widget_value(field, w, value):
    k = field.kind
    if k in ("int", "float"):
        w.setValue(value if k == "float" else int(value))
    elif k == "optfloat":
        w.setText("" if value is None else str(value))
    elif k == "choice":
        w.setCurrentIndex(max(0, w.findData(value)))
    elif k == "bool":
        w.setChecked(bool(value))
    elif k == "text":
        w.setText(str(value or ""))
    else:
        for i in range(w.count()):
            w.item(i).setCheckState(Qt.Checked if w.item(i).data(Qt.UserRole) in (value or []) else Qt.Unchecked)


def read_widget(field, w):
    k = field.kind
    if k in ("int", "float"):
        return int(w.value()) if k == "int" else w.value()
    if k == "optfloat":
        text = w.text().strip()
        try:
            return float(text) if text else None
        except ValueError:
            raise AnalysisError(f"{field.label} must be a number.") from None
    if k == "choice":
        return w.currentData()
    if k == "bool":
        return w.isChecked()
    if k == "text":
        return w.text()
    return _checked(w)


def _change_signal(field, w):
    return {"int": "valueChanged", "float": "valueChanged", "optfloat": "textChanged", "choice": "currentIndexChanged",
            "bool": "toggled", "text": "textChanged", "multi": "itemChanged"}[field.kind], w


class AnalysisPanel(QWidget):
    # The section shown, or the step buttons it has, changed.
    step_changed = Signal()

    def __init__(self, window, apply, status, host=None, embedded=False):
        """`host` is the window that shows the panel: the main window, or a detached window with one editor.
        The project and the undo stack always come from `window`. An `embedded` panel shows one analysis in a
        dialog that has its own step buttons, so it hides its list of analyses and its buttons."""
        super().__init__()
        self._window, self._apply, self._status = window, apply, status
        self._home = host if host is not None else window
        self.embedded = embedded
        # (owner, text): while the analyses of that owner are being set up somewhere else, the text takes the place
        # of the form. Other owners show as usual.
        self.elsewhere = None
        self._disposed = False
        self.view = None
        self._draft = None
        self.current = None
        self._loading = False
        self._busy = False
        self.fields = {}
        self.inputs = {}
        self.show_box = None
        self._overlay_editor = None
        self._last_recs = None
        self._last_series_sig = None
        self._last_sig = None
        self._preview_cost = 0.0
        self.show_original = True
        self.original_box = None
        self._pulsed = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_DELAY_MS)
        self._timer.timeout.connect(self.update_overlays)

        self._section_name = ""
        self._pages = []
        self._page_index = 0
        # The furthest step reached by each analysis that has not been applied yet.
        self._reached = {}
        self.stepping = False
        self.step_label = self.back_button = self.next_button = None
        self._param_rows = {}
        self.chips = None
        self.state_label = None

        # The form spans the panel: its scroll bar sits in the right margin, and the content keeps PANEL_EDGE_PX from
        # both edges with or without a bar.
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 12)
        root.setSpacing(ROW_GAP)
        # The analyses are picked in one box at the top, set off by a rule, as Selection is in Properties.
        self.top = QFrame()
        self.top.setObjectName("AnalysisTop")
        self.top.setStyleSheet(f"QFrame#AnalysisTop {{ border: 0; border-bottom: 1px solid {theme.LINE}; }}")
        top_layout = QVBoxLayout(self.top)
        top_layout.setContentsMargins(PANEL_EDGE_PX, 8, PANEL_EDGE_PX, 10)
        self.picker = Dropdown()
        self.picker.setAccessibleName("Analysis")
        font = QFont(self.picker.font())
        font.setWeight(SEMIBOLD)
        self.picker.setFont(font)
        self.picker.setItemDelegate(_PickDelegate(self.picker))
        self.picker.currentIndexChanged.connect(self._on_pick)
        # The panel title already names the box, so it has no label of its own.
        top_layout.addWidget(self.picker)
        root.addWidget(self.top)
        self.hint = QLabel(EMPTY_HINT)
        self.hint.setObjectName("EmptyHint")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setContentsMargins(PANEL_EDGE_PX, 0, PANEL_EDGE_PX, 0)
        root.addWidget(self.hint, 1)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._host = QWidget()
        # Ignored keeps a wide row from widening the scrolled page past the panel.
        self._host.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._form = QVBoxLayout(self._host)
        self._form.setSpacing(ROW_GAP)
        self._scroll.setWidget(self._host)
        keep_panel_edge(self._scroll, self._form)
        root.addWidget(self._scroll, 1)

        window.undo_stack.indexChanged.connect(self.refresh)
        hub_for(window).graph_changed.connect(self._on_graph_changed)
        window.project_changed.connect(self.follow_editor)
        if self._home is window:
            window.current_editor_changed.connect(self.follow_editor)
        else:
            # The recalculation hook of the main panel refreshes only its own list.
            self._hook = lambda book: self.refresh()
            window.data_edit_hooks.append(self._hook)

    # Following the window

    def clone_for(self, host, embedded=False):
        """A panel of its own for the detached window `host`; the two panels share nothing but the project."""
        return AnalysisPanel(self._window, self._apply, self._status, host, embedded)

    def dispose(self):
        """Retire a panel of a detached window: stop listening and take the overlays off its editor."""
        if self._disposed:
            return
        self._disposed = True
        self._timer.stop()
        for signal, slot in ((self._window.undo_stack.indexChanged, self.refresh),
                             (hub_for(self._window).graph_changed, self._on_graph_changed),
                             (self._window.project_changed, self.follow_editor)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        hook = getattr(self, "_hook", None)
        if hook in self._window.data_edit_hooks:
            self._window.data_edit_hooks.remove(hook)
        editor = self._overlay_editor
        self._overlay_editor = None
        if editor is not None and isValid(editor):
            editor.set_overlays([])
        self.view = None

    # The panel lists the analyses of `view`, the item of its tab. A result graph also lists, first, the analysis of
    # the graph that made it, so its settings can change from the result. `owner` holds the analysis now chosen.

    @property
    def owner(self):
        return self._owner_for(self.current)

    @owner.setter
    def owner(self, value):
        self.view = value

    def source(self):
        """(owner, record) of the analysis that made the result graph `view`, or None. The owner is the graph or
        book the analysis belongs to."""
        view = self.view
        if not isinstance(view, Graph):
            return None
        stack = [self._window.project.root]
        while stack:
            for node in stack.pop().children:
                if isinstance(node, Folder):
                    stack.append(node)
                elif isinstance(node, (Graph, Book)) and node is not view:
                    for rec in records(node):
                        if (rec.get("outputs") or {}).get("graph") == view.id:
                            return node, rec
        return None

    def _owner_for(self, record_id):
        source = self.source() if record_id else None
        if source is not None and source[1]["id"] == record_id:
            return source[0]
        return self.view

    def _routed(self, owner=_ANY_OWNER):
        """The panel that shows `owner`. A command reaches the panel of the main window only, so it goes to the
        panel of the active detached window when that window's editor belongs to the owner. A draft has no
        owner to compare, so it follows the active window."""
        if self._home is not self._window:
            return self
        win = getattr(self._window, "active_detached_window", None)
        panel = getattr(win, "analysis_panel", None)
        if panel is None:
            return self
        if owner is not _ANY_OWNER and owner_of(win.editor) is not owner:
            return self
        return panel

    def follow_editor(self, *_):
        if self._disposed:
            return
        self.set_owner(owner_of(self._home.own_editor()))

    def set_owner(self, owner):
        if owner is not self.view:
            if owner is not self._draft:
                self._draft = None
            self.view = owner
            self.current = None
        self._home.set_analysis_widget(self if owner is not None else None)
        self.refresh()

    # Records

    def records(self):
        own = records(self.view) if self.view is not None else []
        source = self.source()
        return ([source[1]] if source is not None else []) + own

    def record(self, record_id=None):
        record_id = record_id or self.current
        owner = self._owner_for(record_id)
        return find_record(owner, record_id) if owner is not None and record_id else None

    def status(self, record):
        return self._status(self._window.project, record, ColumnIndex(self._window.project))

    def select(self, record_id):
        """Show the form of this analysis."""
        self.current = record_id
        self.refresh()

    def show_record(self, owner, record_id):
        """Open the panel on `owner` and select its record."""
        target = self._routed(owner)
        if target is not self:
            return target.show_record(owner, record_id)
        source = self.source()
        if owner is not self.view and not (source is not None and source[0] is owner and source[1]["id"] == record_id):
            if owner is not self._draft:
                self._draft = None
            self.view = owner
        self.current = record_id
        self._home.set_analysis_widget(self if owner is not None else None)
        self.refresh(force=True)
        self._home.expand_analysis(True)

    def show_draft(self, record):
        """Keep a source-free design in the panel until Apply creates its book."""
        target = self._routed()
        if target is not self:
            return target.show_draft(record)
        self._draft = Book("Design")
        store(self._draft).append(record)
        self.show_record(self._draft, record["id"])

    def _series_signature(self):
        if not isinstance(self.view, Graph):
            return ()
        return tuple(
            s.get("y_id") for s in self.view.settings.get("series", [])
            if isinstance(s, dict)
        )

    def _on_graph_changed(self, graph=None):
        if graph is not None and graph is not self.view and graph is not self.owner:
            return
        if self._busy:
            self._update_states()
            return
        if (self._last_recs is not None
                and self.records() == self._last_recs
                and self._series_signature() == self._last_series_sig):
            return
        self.refresh()

    def _snapshot_state(self, recs=None):
        recs = self.records() if recs is None else recs
        index = ColumnIndex(self._window.project)
        statuses = tuple(self._status(self._window.project, rec, index) for rec in recs)
        rec = self.record()
        _, sheet = find_sheet(self._window.project, rec.get("sheet")) if rec is not None else (None, None)
        cols_sig = tuple(
            (c.id, c.name, c.role, c.is_numeric)
            for c in (sheet.columns if sheet is not None else ())
        )
        series_sig = self._series_signature()
        sig = (
            self.view.id if self.view is not None else None,
            self._draft is not None,
            self.current,
            statuses,
            cols_sig,
            series_sig,
        )
        return recs, statuses, series_sig, sig

    def _record_snapshot(self):
        recs, _, series_sig, sig = self._snapshot_state()
        self._last_sig = sig
        self._last_recs = copy.deepcopy(recs)
        self._last_series_sig = series_sig

    def set_elsewhere(self, text):
        """Show `text` in place of the form of the current owner, or the form again when `text` is None."""
        self.elsewhere = None if text is None else (self.owner, text)
        self.refresh(force=True)

    def refresh(self, *_, force=False):
        """Show the analyses of the owner again, with their current states, and rebuild the form."""
        if self._busy:
            # The panel itself is changing a record. A rebuild now would drop the focus of the field being edited.
            self._update_states()
            return
        recs = self.records()
        if self.current is None or find_record(self.owner, self.current) is None:
            self.current = recs[-1]["id"] if recs else None
        recs, statuses, series_sig, sig = self._snapshot_state(recs)
        if not force and self._last_sig == sig and self._last_recs == recs:
            return
        self._last_sig = sig
        self._last_recs = copy.deepcopy(recs)
        self._last_series_sig = series_sig
        self._loading = True
        self.picker.clear()
        source = self.source()
        for row, (rec, state_text) in enumerate(zip(recs, statuses)):
            name = rec.get("name", "")
            self.picker.addItem(name, rec["id"])
            if source is not None and rec is source[1]:
                self.picker.setItemText(row, f"{name} (from {source[0].name})")
                self.picker.setItemData(row, f"The analysis of {source[0].name} that made this graph", Qt.ToolTipRole)
            self._set_row_state(row, state_text)
            if rec["id"] == self.current:
                self.picker.setCurrentIndex(row)
        self._loading = False
        away = self.elsewhere[1] if self.elsewhere is not None and self.elsewhere[0] is self.owner else None
        shown = bool(recs) and away is None
        self.hint.setText(away or EMPTY_HINT)
        self.hint.setVisible(not shown)
        self.top.setVisible(shown and not self.embedded)
        self._scroll.setVisible(shown)
        self._build_form()
        self._schedule_overlays()

    def _on_pick(self, row):
        if self._loading or row < 0:
            return
        self.current = self.picker.itemData(row)
        self._build_form()
        self._schedule_overlays()

    # Overlays on the graph

    def _graph_editor(self):
        editor = self._home.own_editor()
        if isinstance(editor, GraphEditor) and self.view is not None and editor.graph is self.view:
            return editor
        return None

    def _schedule_overlays(self):
        if self._preview_cost < PREVIEW_SLOW_S:
            self._timer.stop()
            self.update_overlays()
        else:
            self._timer.start()

    def _set_show_original(self, on):
        self.show_original = bool(on)
        self.update_overlays()

    def update_overlays(self):
        """Put the preview curve and the emphasis of the chosen analysis on the graph tab of the owner, and take
        the overlays off a tab the panel left."""
        previous, self._overlay_editor = self._overlay_editor, self._graph_editor()
        if previous is not None and previous is not self._overlay_editor and isValid(previous):
            previous.set_overlays([])
        editor = self._overlay_editor
        if editor is None:
            return
        overlays = []
        rec = self.record()
        op = OPS.get(rec.get("op")) if rec else None
        if op is not None and rec.get("show", True):
            preview, marks = self._preview_overlays(rec, op), self._mark_overlays(rec, op)
            span = [v for v in (marks[0]["marks"] if marks else []) if v is not None]
            for ov in preview:
                if len(span) == 2:
                    ov["range_x"] = span
                if ov.get("like_input"):
                    ov["show_original"] = self.show_original
            overlays = self._chosen_overlays(rec) + preview + marks
        editor.set_overlays(overlays)

    def _mark_overlays(self, rec, op):
        """The X marks of the form as lines on the graph. Dragging one writes its field as typing would."""
        params = op.resolve(rec.get("params"))
        keys = [k for k in op.marks if self._field_shown(op, params, k)]
        if not keys:
            return []
        values = [params.get(k) for k in keys]
        if op.marks_blank == "ends" and None in values:
            ends = self._x_ends(op, rec)
            if ends is None:
                return []
            # A blank field means the whole data: its line sits at that end of the input X.
            values = [ends[op.marks.index(k) % 2] if v is None else v for k, v in zip(keys, values)]
        shown = tuple(values)
        overlay = {"marks": values, "color": PREVIEW_COLOR, "width": 1.0,
                   "on_move": lambda moved, rid=rec["id"], keys=tuple(keys): self._set_marks(rid, keys, moved, shown)}
        source = self._input_series(rec)
        if source is not None:
            overlay["input_series"] = source
        return [overlay]

    @staticmethod
    def _field_shown(op, params, key):
        f = next(f for f in op.fields if f.key == key)
        return f.when is None or params.get(f.when[0]) in f.when[1]

    def _input_series(self, rec):
        """The index of the graph series drawn from the Y input of the record, or None."""
        y_id = (rec.get("inputs") or {}).get("y")
        series = (getattr(self.view, "settings", None) or {}).get("series", [])
        return next((i for i, s in enumerate(series) if isinstance(s, dict) and y_id and s.get("y_id") == y_id), None)

    def _x_ends(self, op, rec):
        """(first, last) finite X of the input of the record (row numbers without an X column), or None."""
        try:
            chosen = resolve_inputs(op, rec.get("inputs", {}), ColumnIndex(self._window.project))
        except ValueError:
            return None
        x_col, y_col = chosen.get("x"), chosen.get("y")
        if x_col is not None:
            x = np.asarray(x_col.values, dtype=float)
        elif y_col is not None:
            x = np.arange(1, len(y_col.values) + 1, dtype=float)
        else:
            return None
        x = x[np.isfinite(x)]
        return (float(x.min()), float(x.max())) if x.size else None

    def _set_marks(self, record_id, keys, values, shown=None):
        """Write the dragged marks into the form. Only marks that moved from `shown` are written, so a line drawn
        at the end of the data for a blank field leaves that field blank."""
        rec = self.record()
        if rec is None or rec.get("id") != record_id:
            return
        self._loading = True
        try:
            for i, (key, value) in enumerate(zip(keys, values)):
                if shown is not None and value == shown[i]:
                    continue
                if key in self.fields:
                    set_widget_value(*self.fields[key], value)
        finally:
            self._loading = False
        self._on_edit()

    def _chosen_overlays(self, rec):
        written = set(((rec.get("outputs") or {}).get("cols") or {}).values())
        series = self.view.settings.get("series", [])
        return [{"series": i, "width": CHOSEN_WIDTH_PT} for i, s in enumerate(series)
                if isinstance(s, dict) and s.get("y_id") in written]

    def _preview_overlays(self, rec, op):
        """The curves the analysis would write, from the record as it is now. A form that cannot be calculated
        gives no curve and its message under the form."""
        if not op.curves or self.status(rec) not in ("Preview", "Changed"):
            # An op without result curves has nothing to draw, so its calculation waits for Apply.
            return []
        start = time.perf_counter()
        try:
            index = ColumnIndex(self._window.project)
            chosen = resolve_inputs(op, rec.get("inputs", {}), index)
            check_inputs(op, chosen)
            result = run_op(self._window.project, op, chosen, op.resolve(rec.get("params")), index)
        except ValueError as e:
            if self.error is not None:
                self.error.setText(str(e))
            return []
        except Exception:
            log.exception("analysis preview %s failed", op.id)
            return []
        finally:
            self._preview_cost = time.perf_counter() - start
        x_col = chosen.get("x")
        # On a Double Y or panel graph the curve must use the axes of the series it was calculated from.
        y_id = getattr(chosen.get("y"), "id", None)
        series = (getattr(self.view, "settings", None) or {}).get("series", [])
        source = next((i for i, s in enumerate(series) if isinstance(s, dict) and y_id and s.get("y_id") == y_id),
                      None)
        out = []
        for curve in result.curves:
            if not curve.plot:
                continue
            y = curve.y
            if curve.x is not None:
                x = curve.x
            elif x_col is not None:
                x = x_col.values[:len(y)]
            else:
                x = range(1, len(y) + 1)
            overlay = {"x": x, "y": y, "color": PREVIEW_COLOR, "width": PREVIEW_WIDTH_PT}
            if op.preview_points:
                # A reduced curve is shown as the graph would draw it; without a source series, as red dots.
                overlay["points"] = overlay["like_input"] = True
            if source is not None:
                overlay["input_series"] = source
            out.append(overlay)
        return out

    def _update_states(self):
        index = ColumnIndex(self._window.project)
        self._loading = True
        for row in range(self.picker.count()):
            rec = self.record(self.picker.itemData(row))
            if rec is not None:
                self._set_row_state(row, self._status(self._window.project, rec, index))
        self._loading = False
        current = self.record()
        if self.state_label is not None and current is not None:
            self.state_label.setText(self.status(current))

    def _set_row_state(self, row, state):
        # The open list paints the name and the state apart; the accessible text keeps both.
        name = self.picker.itemText(row)
        self.picker.setItemData(row, name, NAME_ROLE)
        self.picker.setItemData(row, state, STATE_ROLE)
        self.picker.setItemData(row, f"{name}  ·  {state}", Qt.AccessibleTextRole)

    # Form

    def _clear_form(self):
        self._drop_layout(self._form)

    def _drop_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget, child = item.widget(), item.layout()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            elif child is not None:
                self._drop_layout(child)

    def _page(self):
        """The body of one section: rows of a name column and a field, 8 px apart."""
        page = QWidget()
        rows = QVBoxLayout(page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(ROW_GAP)
        return page, rows

    @staticmethod
    def _row(label, field):
        """A name column and a field. A list of checks gets its name above it, where it has the full width. A check
        box carries its own text and starts at the name column, so a long sentence is not cut."""
        if isinstance(field, QListWidget):
            return StackedField(label, field)
        if isinstance(field, CheckBox) and field.text():
            field.setFixedHeight(ROW_HEIGHT - 2)
            return field
        field.setMinimumWidth(40)
        return PropertyRow(label, field, name_width=NAME_WIDTH)

    def _show_page(self, index):
        for n, page in enumerate(self._pages):
            page.setVisible(n == index)
        self._page_index = index
        if self.chips is not None:
            self.chips.set_current(index)
            self._section_name = self.chips.labels()[index]
        self._update_steps()

    def show_step(self, index):
        """Show section `index` of the form, with the step buttons it has there."""
        self._show_page(index)

    def step_position(self):
        """(index, count) of the section shown among the sections of the form."""
        return self._page_index, len(self._pages)

    def carry_steps(self, other):
        """Take over how far `other` got with its analysis and the section it shows."""
        for record_id, reached in other._reached.items():
            self._reached[record_id] = max(self._reached.get(record_id, 0), reached)
        self._section_name = other._section_name

    # Steps: until its first Apply an analysis is set up one section at a time, in order.

    def _update_steps(self):
        """Show the step buttons and the step line for the current section. A section past the furthest one reached
        cannot be chosen yet."""
        if self.next_button is None or self.chips is None:
            return
        count, index = len(self._pages), self._page_index
        reached = self._reached.get(self.current, 0) if self.stepping else count - 1
        for n, button in enumerate(self.chips.buttons()):
            button.setEnabled(n <= reached)
        self.step_label.setVisible(self.stepping)
        self.step_label.setText(f"Step {index + 1} of {count}: {self.chips.labels()[index]}")
        last = index == count - 1
        self.back_button.setVisible(self.stepping and index > 0)
        self.next_button.setVisible(self.stepping and not last)
        self.apply_button.setVisible(not self.stepping or last)
        self.revert_button.setVisible(not self.stepping)
        if self.embedded:
            for button in (self.back_button, self.next_button, self.apply_button, self.revert_button,
                           self.remove_button):
                button.setVisible(False)
        self.step_changed.emit()

    def _page_of(self, key):
        row = self._param_rows.get(key)
        return next((n for n, page in enumerate(self._pages) if row is not None and row.parent() is page), None)

    def next_step(self, *_):
        """Go to the next section when this one is complete. Otherwise its missing fields glow, or the reason shows
        under the form, and the step stays. Returns True when the step moved on."""
        rec = self.record()
        op = OPS.get(rec.get("op")) if rec else None
        if op is None or not self.stepping or self._page_index >= len(self._pages) - 1:
            return False
        index = self._page_index
        missing = [key for key in self.needed_fields() if self._page_of(key) == index]
        if missing:
            for key in missing:
                self.fields[key][1].pulse()
            return False
        if self._form_values(rec, op) is None:
            return False
        if self.chips.labels()[index] == "Input":
            try:
                check_inputs(op, resolve_inputs(op, rec.get("inputs", {}), ColumnIndex(self._window.project)))
            except ValueError as e:
                self.error.setText(str(e))
                return False
        self._reached[self.current] = max(self._reached.get(self.current, 0), index + 1)
        self._show_page(index + 1)
        self._update_needed(pulse=True, jump=False)
        return True

    def previous_step(self, *_):
        if self.stepping and self._page_index > 0:
            self._show_page(self._page_index - 1)

    def _build_form(self):
        self._host.setUpdatesEnabled(False)
        try:
            self._build_form_body()
        finally:
            self._host.setUpdatesEnabled(True)

    def _build_form_body(self):
        self._clear_form()
        self.fields, self.inputs = {}, {}
        self._pages, self._param_rows = [], {}
        self.chips = self.state_label = self.original_box = None
        self.place = self.sheet_name = self.apply_button = self.revert_button = self.error = self.show_box = None
        self.step_label = self.back_button = self.next_button = None
        self.stepping = False
        rec = self.record()
        if rec is None:
            return
        self.stepping = rec.get("applied") is None
        op = OPS.get(rec.get("op"))
        if op is None:
            self._form.addWidget(QLabel("This analysis is not available in this version."))
            self._form.addStretch(1)
            return
        project = self._window.project
        index = ColumnIndex(project)
        book, sheet = find_sheet(project, rec.get("sheet"))
        columns = sheet.columns if sheet is not None else []
        numeric = [c for c in columns if c.is_numeric]
        self._loading = True
        pages = []

        if op.inputs:
            page, rows = self._page()
            for spec in op.inputs:
                value = rec["inputs"].get(spec.key)
                if spec.kind == "nums":
                    w = QListWidget()
                    _fill_checks(w, [(c.id, _column_label(c)) for c in numeric], value or [])
                    w.itemChanged.connect(self._on_edit)
                else:
                    w = Dropdown()
                    pool = columns if spec.kind == "any" else numeric
                    if value is not None and index.by_id.get(value) is None:
                        w.addItem("(missing column)", value)
                    if spec.kind in ("x", "opt"):
                        w.addItem(ROW_NUMBER if spec.kind == "x" else NO_COLUMN, None)
                    for c in pool:
                        w.addItem(_column_label(c), c.id)
                    w.setCurrentIndex(max(0, w.findData(value)))
                    w.currentIndexChanged.connect(self._on_edit)
                self.inputs[spec.key] = w
                rows.addWidget(self._row(spec.label, w))
            pages.append(("Input", page))

        if op.fields:
            page, rows = self._page()
            for f in op.fields:
                w = make_widget(f)
                set_widget_value(f, w, rec["params"].get(f.key, f.default))
                self.fields[f.key] = (f, w)
                self._param_rows[f.key] = row = self._row(f.label, w)
                rows.addWidget(row)
                getattr(w, _change_signal(f, w)[0]).connect(self._on_edit)
            if op.preview_points:
                # How the preview looks, not part of the analysis: it stays out of the record and its undo.
                box = CheckBox("Show original")
                box.setChecked(self.show_original)
                box.setToolTip("Keep the original data, faded, under the preview")
                box.toggled.connect(self._set_show_original)
                self.original_box = box
                rows.addWidget(self._row("Preview", box))
            pages.append(("Method", page))

        page, rows = self._page()
        applied = rec.get("applied") is not None
        self.place = Dropdown()
        for value, label in PLACES:
            self.place.addItem(label, value)
        self.place.setCurrentIndex(max(0, self.place.findData(rec.get("place", "columns"))))
        self.show_box = CheckBox("Show on graph")
        self.show_box.setChecked(bool(rec.get("show", True)))
        self.show_box.setToolTip("Add the result curves to the graph, or take them off. Applied results change at once")
        self.sheet_name = TextField(rec.get("sheet_name") or "")
        self.sheet_name.setPlaceholderText(next_sheet_name(book, op.prefix) if book is not None else "")
        self.sheet_name.setToolTip("Name of the sheet that holds the result")
        if op.curves:
            rows.addWidget(self._row("Curves", self.place))
            self.place.currentIndexChanged.connect(self._on_edit)
            if self.owner is not None and not isinstance(self.owner, Book):
                rows.addWidget(self._row("Show", self.show_box))
                self.show_box.toggled.connect(self._on_edit)
        if op.make is None:
            rows.addWidget(self._row("Result sheet", self.sheet_name))
        self.sheet_name.textChanged.connect(self._on_edit)
        # Where the result lives is fixed by the first Apply; a later Apply updates it in place.
        self.place.setEnabled(not applied)
        self.sheet_name.setEnabled(not applied)
        if rows.count():
            pages.append(("Output", page))

        self.step_label = QLabel()
        self.step_label.setObjectName("StepLine")
        self.step_label.setStyleSheet(f"QLabel#StepLine {{ color: {theme.TEXT2}; font-size: 11px; }}")
        self._form.addWidget(self.step_label)
        self.chips = SectionGrid([name for name, _ in pages])
        self._form.addWidget(self.chips)
        self._pages = [page for _, page in pages]
        for page in self._pages:
            self._form.addWidget(page)
        names = [name for name, _ in pages]
        self.chips.currentChanged.connect(self._show_page)
        start = names.index(self._section_name) if self._section_name in names else 0
        if self.stepping:
            start = min(start, self._reached.setdefault(rec["id"], 0))

        self.state_label = ElidedLabel(self.status(rec))
        self._form.addWidget(PropertyRow("Status", self.state_label, name_width=NAME_WIDTH))
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {theme.ERROR};")
        if rec.get("error") and self._status(project, rec, index) == "Error":
            self.error.setText(rec["error"].get("message", ""))
        self._form.addWidget(self.error)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.back_button = push_button("Back", pad=14)
        self.next_button = accent_button("Next", pad=14)
        self.apply_button = accent_button("Apply", pad=14)
        self.revert_button = push_button("Revert", pad=14)
        self.remove_button = push_button("Remove", pad=14)
        self.remove_button.set_tip("Remove this analysis from the list. Its results stay.")
        self.back_button.clicked.connect(self.previous_step)
        self.next_button.clicked.connect(self.next_step)
        self.apply_button.clicked.connect(self.apply)
        self.revert_button.clicked.connect(self.revert)
        self.remove_button.clicked.connect(self.remove)
        for b in (self.back_button, self.next_button, self.apply_button, self.revert_button, self.remove_button):
            row.addWidget(b)
        row.addStretch(1)
        self._form.addLayout(row)
        self._form.addStretch(1)
        self._show_page(start)
        self._loading = False
        self._update_visibility()
        # The form is rebuilt after many changes; only the first look at an analysis draws the eye.
        if rec["id"] != self._pulsed:
            self._pulsed = rec["id"]
            self._update_needed(pulse=True, jump=not self.stepping)

    def _shown(self, f):
        if f.when is None:
            return True
        when_key, values = f.when
        try:
            return read_widget(*self.fields[when_key]) in values
        except AnalysisError:
            return self._param_rows[f.key].isVisibleTo(self._host)

    def _update_visibility(self):
        for key, (f, w) in self.fields.items():
            if f.when is None:
                continue
            show = self._shown(f)
            w.setVisible(show)
            self._param_rows[key].setVisible(show)
        self._update_needed()

    def needed_fields(self):
        """Keys of the shown fields the analysis cannot run without that are still blank."""
        groups = {}
        for key, (f, w) in self.fields.items():
            if f.need and isinstance(w, TextField) and self._shown(f):
                groups.setdefault(f.need, []).append((key, not w.text().strip()))
        return [key for members in groups.values() if all(blank for _, blank in members) for key, _ in members]

    def _update_needed(self, pulse=False, jump=True):
        """Mark the blank fields the analysis needs. `pulse` makes them glow and shows their section; while the
        analysis is set up in steps, `jump=False` keeps the step and makes only its own fields glow."""
        needed = set(self.needed_fields())
        for key, (f, w) in self.fields.items():
            if isinstance(w, TextField):
                w.set_needed(key in needed)
        if not pulse or not needed:
            return
        if self.stepping and not jump:
            # Steps go in order: only the section on screen draws the eye; the rest glow when they come.
            for key in needed:
                if self._page_of(key) == self._page_index:
                    self.fields[key][1].pulse()
            return
        for page_index, page in enumerate(self._pages):
            if any(self._param_rows[key].parent() is page for key in needed):
                if self.stepping:
                    self._reached[self.current] = max(self._reached.get(self.current, 0), page_index)
                self._show_page(page_index)
                break
        for key in needed:
            self.fields[key][1].pulse()

    def _collect(self, op):
        inputs = {}
        for spec in op.inputs:
            w = self.inputs[spec.key]
            inputs[spec.key] = _checked(w) if spec.kind == "nums" else w.currentData()
        params = {key: read_widget(f, w) for key, (f, w) in self.fields.items()}
        return inputs, params

    def _form_values(self, rec, op):
        """The form as record fields, or None when it has an error (shown under the form)."""
        self._update_visibility()
        try:
            inputs, params = self._collect(op)
        except AnalysisError as e:
            self.error.setText(str(e))
            return None
        self.error.setText("")
        values = {"inputs": inputs, "params": params, "show": self.show_box.isChecked()}
        if rec.get("applied") is None:
            values["place"] = self.place.currentData() or "columns"
            values["sheet_name"] = self.sheet_name.text().strip() or None
        return values

    def _on_edit(self, *_):
        """Copy the form into the record as one undo step. Returns False when the form has an error; the record
        then keeps its last good values and the error shows under the form."""
        if self._loading:
            return True
        rec = self.record()
        op = OPS.get(rec.get("op")) if rec else None
        if op is None:
            return False
        values = self._form_values(rec, op)
        if values is None:
            if self._overlay_editor is not None:
                self._overlay_editor.set_overlays([])
            return False
        if rec.get("applied") is not None and values["show"] != rec.get("show", True) and not isinstance(self.owner, Book):
            # An applied result follows the box at once: the series come or go in the same undo step as the form.
            self._busy = True
            try:
                set_show(self._window, self.owner, rec["id"], values["show"], values)
            except AnalysisError as e:
                self.error.setText(str(e))
                self.show_box.blockSignals(True)
                self.show_box.setChecked(not values["show"])
                self.show_box.blockSignals(False)
                return False
            finally:
                self._busy = False
            self._record_snapshot()
            self._update_states()
            self.update_overlays()
            return True
        self._edit(rec["id"], "Edit analysis", lambda r: r.update(copy.deepcopy(values)), key=f"analysis:{rec['id']}")
        self._record_snapshot()
        self._update_states()
        self._schedule_overlays()
        return True

    def _edit(self, record_id, text, change, key=None):
        """Change one record through the undo stack. The form stays as it is: it is the source of the change."""
        def on_records(recs):
            target = next((r for r in recs if r.get("id") == record_id), None)
            if target is not None:
                change(target)

        self._busy = True
        try:
            return self._change_records(text, on_records, key)
        finally:
            self._busy = False

    def _change_records(self, text, change, key=None):
        if self._draft is not None:
            change(store(self._draft))
        else:
            return edit_records(self._window, self.owner, text, change, key)

    # Buttons

    def apply(self, *_):
        """Calculate with the form values and write the result. Returns the Outcome, or None after an error."""
        rec = self.record()
        op = OPS.get(rec.get("op")) if rec else None
        if op is None:
            return None
        values = self._form_values(rec, op)
        if values is None:
            return None
        record_id = rec["id"]
        # The form is saved by the same undo step as the result, so one Ctrl+Z undoes the whole Apply.
        self._busy = True
        try:
            owner = self.owner if self._draft is None else None
            outcome = self._apply(self._window, owner, find_record(self.owner, record_id), form=values)
        except Exception as e:
            self._busy = False
            if not isinstance(e, ValueError):
                log.exception("analysis %s failed", rec.get("op"))
            message = str(e) or type(e).__name__
            self._on_edit()
            self.refresh(force=True)
            if self.error is not None:
                self.error.setText(message)
            self._update_needed(pulse=True)
            return None
        finally:
            self._busy = False
        self.refresh(force=True)
        return outcome

    def revert(self, *_):
        """Put the last applied form back. An analysis that was never applied goes back to its defaults."""
        rec = self.record()
        op = OPS.get(rec.get("op")) if rec else None
        if op is None:
            return

        def back(r):
            applied = r.get("applied")
            if applied is not None:
                r["inputs"], r["params"] = copy.deepcopy(applied["inputs"]), copy.deepcopy(applied["params"])
            else:
                r["inputs"], r["params"] = copy.deepcopy(r.get("initial", {})), op.resolve({})

        self._edit(rec["id"], "Revert analysis", back)
        self.refresh(force=True)

    def remove(self, *_):
        """Take the analysis out of the list. The columns and sheets it wrote stay."""
        rec = self.record()
        if rec is None:
            return
        record_id = rec["id"]
        self._change_records("Remove analysis",
                             lambda recs: recs.__setitem__(slice(None), [r for r in recs if r.get("id") != record_id]))
        self.current = None
        self.refresh(force=True)
