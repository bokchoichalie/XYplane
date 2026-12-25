"""The graph tab, the Plot commands and the graph tools. `install(window)` plugs all of it into the main window.

Every change to a graph goes through GraphEditor.edit(): it snapshots Graph.settings before and after and
pushes one QUndoCommand on window.undo_stack. Properties and the view never write settings directly."""

import copy
import itertools
import math
import time

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QActionGroup, QColor, QFont, QFontMetrics, QFontMetricsF, QGuiApplication, QPainter, QPen, QUndoCommand,
)
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QInputDialog, QLineEdit, QMenu, QVBoxLayout, QWidget

from xyplane import plot, prefs
from xyplane.model import Book, Graph, legend_text
from xyplane.plot.render import hidden_point_count, highlight_series, mark_positions, overlay_axes, tilt_limits, view_3d_numbers
from xyplane.plot.data import ColumnIndex
from xyplane.plot.export import pixel_size
from xyplane.plot import scale as axis_scale
from xyplane.plot import settings as st
from xyplane.plot import statistical
from xyplane.ui import numbers, theme
from xyplane.ui.commands import Command
from xyplane.ui.kit import (
    CopyButton, Dropdown, Lbl, NumberField, SegmentedButton, export_button,
)
from xyplane.ui.mainwindow import iter_nodes
from xyplane.ui.picker import (
    BY_ID, CATEGORIES, PLOT_TYPES, PlotPicker, PlotType, icon_for, plot_settings, recent, remember, unavailable_reason,
)
from xyplane.ui.properties import (
    ElidedLabel, FormatButtons, PropertiesPanel, annotation_path, clipboard, copy_series_style, paste_series_style,
)

QWIDGETSIZE_MAX = 16777215
MERGE_WINDOW_S = 0.8
SHAPE_MIN_PT = 5.0
WHEEL_STEP = 1.15
RANGE_LIMITS = (1e-3, 100.0)
VIEW_MARGIN = 16
PX_PER_PT = 96 / 72
ZOOM_RANGE = (0.25, 4.0)
ROTATE_DEG_PER_PX = 0.5
MARK_GRAB_PX = 5
READER_GRAB_PX = 12
READER_NOTICE_MS = 1200
# Every drag of the Rotate 3D tool gets its own number, across all graph views, so two drags never merge.
_DRAG_IDS = itertools.count(1)
VIEW_BACKGROUND = theme.VIEW_BACKGROUND
EXPORT_FORMATS = (("png", "PNG"), ("tif", "TIF"), ("jpg", "JPG"), ("pdf", "PDF"), ("svg", "SVG"))
FILE_FILTERS = {"png": "PNG image (*.png)", "tif": "TIFF image (*.tif)", "jpg": "JPEG image (*.jpg)",
                "pdf": "PDF document (*.pdf)", "svg": "SVG image (*.svg)"}
KIND_TO_PICKER = {t.kind: t.id for t in reversed(PLOT_TYPES) if t.kind}

# (command id, text, icon, tool name, tip)
TOOLS = (
    ("graph.pointer", "Pointer", "Pointer", "pointer", "Select graph objects"),
    ("graph.pan_scale", "Pan and Scale", "Pan_and_Scale", "pan_scale",
     "Drag to move the data. Wheel changes Y, Shift + wheel changes X"),
    ("graph.zoom_box", "Zoom", "Zoom", "zoom", "Drag a box on the graph to zoom into that range"),
    ("graph.rotate_3d", "Rotate 3D", "Rotate_3D", "rotate_3d", "Drag to turn the 3D view. Double-click to reset"),
    ("graph.data_reader", "Data reader", "Data_Reader", "data_reader",
     "Click a data point to read its X and Y coordinates"),
    ("graph.mask_points", "Mask points", "Mask_Points", "mask_points",
     "Click or drag over points to mask them from the graph"),
    ("graph.text", "Text", "Text", "text", "Click the graph to add a text label"),
    ("graph.line", "Line", "Line_Tool", "line", "Drag to draw a line"),
    ("graph.arrow", "Arrow", "Arrow", "arrow", "Drag to draw an arrow"),
    ("graph.rect", "Rectangle", "Rectangle", "rect", "Drag to draw a rectangle"),
    ("graph.ellipse", "Ellipse", "Ellipse", "ellipse", "Drag to draw an ellipse"),
)
SHAPE_TOOLS = ("text", "line", "arrow", "rect", "ellipse")
# (command id, text, icon, kind)
PLOT_COMMANDS = (
    ("plot.line", "Line", "Line", "line"),
    ("plot.scatter", "Scatter", "Scatter", "scatter"),
    ("plot.line_symbol", "Line + Symbol", "Line_and_Symbol", "line+symbol"),
    ("plot.column", "Column", "Column", "column"),
    ("plot.bar", "Bar", "Bar", "bar"),
    ("plot.area", "Area", "", "area"),
)


class GraphHub(QObject):
    """One per window. Tells every open graph tab that a graph changed, whoever changed it."""

    graph_changed = Signal(object)


def hub_for(window):
    hub = getattr(window, "_graph_hub", None)
    if hub is None:
        hub = GraphHub(window)
        window._graph_hub = hub
    return hub


class SettingsCommand(QUndoCommand):
    """Replace Graph.settings with a snapshot. Quick edits of the same field merge into one undo step."""

    def __init__(self, hub, graph, before, after, text, key):
        super().__init__(text)
        self._hub, self._graph = hub, graph
        self._before, self._after = before, after
        self._key = key
        self._stamp = time.monotonic()

    def id(self):
        return 0x5859 if self._key is not None else -1

    def mergeWith(self, other):
        # A drag is one undo step however long the pointer rests during it.
        held = isinstance(self._key, tuple) and self._key[:1] == ("drag",)
        if (other._graph is not self._graph or other._key != self._key
                or (other._stamp - self._stamp > MERGE_WINDOW_S and not held)):
            return False
        self._after, self._stamp = other._after, other._stamp
        return True

    def _apply(self, snapshot):
        self._graph.settings.clear()
        self._graph.settings.update(copy.deepcopy(snapshot))
        self._hub.graph_changed.emit(self._graph)

    def redo(self):
        self._apply(self._after)

    def undo(self):
        self._apply(self._before)


def push_settings(window, graph, text, fn, key=None):
    """Apply fn(settings) to a copy of graph.settings and push the result as one undo step. Works for graphs
    that have no open tab. Returns False when nothing changed."""
    before = copy.deepcopy(graph.settings)
    after = copy.deepcopy(before)
    fn(after)
    if after == before:
        return False
    window.undo_stack.push(SettingsCommand(hub_for(window), graph, before, after, text, key))
    return True


class _TextEdit(QLineEdit):
    cancelled = False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.cancelled = True
            self.clearFocus()
            return
        super().keyPressEvent(event)


class GraphView(QWidget):
    """Draws the graph page and turns the mouse into selections, drags and annotations."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.zoom = 1.0
        self.offset = QPointF(0, 0)
        self._drag = None
        self._edit = None
        self._edit_kind = None
        self._edit_id = None
        self._cancel_context_menu = False
        # Data reader: the page point under the cursor while free, and the short "No data nearby" note.
        self._reader_free = None
        self._reader_notice = None
        self._notice_timer = QTimer(self)
        self._notice_timer.setSingleShot(True)
        self._notice_timer.timeout.connect(self._clear_reader_notice)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(200, 150)

    # Geometry

    def page_transform(self):
        if getattr(self, "card_transform", None) is not None:
            return self.card_transform
        scene = self.editor.scene
        avail_w, avail_h = max(self.width() - 2 * VIEW_MARGIN, 1), max(self.height() - 2 * VIEW_MARGIN, 1)
        s = min(avail_w / scene.page_w, avail_h / scene.page_h) * self.zoom
        origin = QPointF((self.width() - scene.page_w * s) / 2, (self.height() - scene.page_h * s) / 2) + self.offset
        return s, origin

    def to_page(self, pos):
        s, origin = self.page_transform()
        return QPointF((pos.x() - origin.x()) / s, (pos.y() - origin.y()) / s)

    def to_widget(self, pt):
        s, origin = self.page_transform()
        return QPointF(origin.x() + pt.x() * s, origin.y() + pt.y() * s)

    def fit_page(self):
        self.zoom, self.offset = 1.0, QPointF(0, 0)
        self.update()
        self.editor.notify_zoom()

    def zoom_at(self, pos, factor):
        pt = self.to_page(pos)
        current = self.zoom_factor()
        # A fitted page can already lie outside the range; zooming must not pull it back across the current value.
        target = min(max(current * factor, min(ZOOM_RANGE[0], current)), max(ZOOM_RANGE[1], current))
        self.zoom *= factor if target == current * factor else target / current
        self.offset += pos - self.to_widget(pt)
        self.update()
        self.editor.notify_zoom()

    def zoom_factor(self):
        """Screen size of the page relative to its real size at 96 px per inch; 1.0 is 100%."""
        return self.page_transform()[0] / PX_PER_PT

    def set_zoom_factor(self, factor):
        target = min(max(float(factor), ZOOM_RANGE[0]), ZOOM_RANGE[1])
        self.zoom_at(QPointF(self.width() / 2, self.height() / 2), target / self.zoom_factor())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.editor.notify_zoom()

    # Painting

    def paintEvent(self, event):
        scene = self.editor.scene
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(VIEW_BACKGROUND))
        s, origin = self.page_transform()
        page = QRectF(origin, QSizeF(scene.page_w * s, scene.page_h * s))
        p.setPen(QColor(theme.LINE2))
        p.drawRect(page.adjusted(-1, -1, 1, 1))
        plot.draw_scene(scene, p, page, self.editor.overlays)
        p.setRenderHints(QPainter.Antialiasing)
        p.translate(origin)
        p.scale(s, s)
        self._paint_overlay(p, scene, s)
        p.end()

    def _paint_overlay(self, p, scene, s):
        ed = self.editor
        accent = QColor(theme.ACCENT)
        if ed.show_selection:
            t = ed.target
            if t[0] == "series":
                parts = scene.series_parts(t[1])
                if parts:
                    p.save()
                    for ss in parts:
                        # A panel graph clips each series to its own panel.
                        area = ss.frame if ss.frame is not None else scene.frame
                        p.setClipRect(area.adjusted(-8, -8, 8, 8))
                        highlight_series(p, ss)
                    p.restore()
            else:
                rect = scene.bounds(t)
                if rect is not None:
                    pen = QPen(accent, 1.0, Qt.DashLine)
                    pen.setCosmetic(True)
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(rect)
                    pen.setStyle(Qt.SolidLine)
                    p.setPen(pen)
                    p.setBrush(QColor("#FFFFFF"))
                    h = 3.0 / s
                    for pt in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight(),
                               QPointF(rect.center().x(), rect.top()), QPointF(rect.center().x(), rect.bottom()),
                               QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y())):
                        p.drawRect(QRectF(pt.x() - h, pt.y() - h, 2 * h, 2 * h))
        if self._drag and self._drag[0] == "shape":
            _, tool, a, b = self._drag
            pen = QPen(accent, 1.0, Qt.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            if tool in ("line", "arrow"):
                p.drawLine(a, b)
            else:
                p.drawRect(QRectF(a, b).normalized())
        elif self._drag and self._drag[0] in ("zoom_box", "mask_box"):
            kind, a, b = self._drag
            color = accent if kind == "zoom_box" else QColor("#D9383A")
            pen = QPen(color, 1.0, Qt.DashLine)
            pen.setCosmetic(True)
            fill = QColor(color)
            fill.setAlpha(30)
            p.setPen(pen)
            p.setBrush(fill)
            p.drawRect(QRectF(a, b).normalized())
        if ed.tool == "data_reader" and ed.reader_point is not None:
            hit = ed.reader_point
            source = scene.series_by_index(hit.series_index)
            frame = source.frame if source is not None and source.frame is not None else scene.frame
            p.save()
            cross = QPen(accent, 0.8, Qt.DashLine)
            cross.setCosmetic(True)
            p.setPen(cross)
            p.drawLine(QPointF(frame.left(), hit.py), QPointF(frame.right(), hit.py))
            p.drawLine(QPointF(hit.px, frame.top()), QPointF(hit.px, frame.bottom()))
            ring = QPen(accent, 1.8)
            ring.setCosmetic(True)
            p.setPen(ring)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(hit.px, hit.py), 5.0 / s, 5.0 / s)

            self._draw_reader_box(p, QPointF(hit.px, hit.py), frame,
                                  [f"{hit.series_name}  #{hit.point_index + 1}",
                                   f"X = {numbers.format_reader(hit.x, on_point=True)}",
                                   f"Y = {numbers.format_reader(hit.y, on_point=True)}"])
            p.restore()
        elif ed.tool == "data_reader" and self._reader_notice is not None:
            at, text = self._reader_notice
            self._draw_reader_box(p, at, scene.frame, [text])
        elif ed.tool == "data_reader" and self._reader_free is not None:
            vals = scene.axis_values_at(self._reader_free)
            layer = scene.layer_at(self._reader_free)
            if vals is not None:
                steps = [self._tick_step(scene, base, layer.index) for base in ("x", "y")]
                self._draw_reader_box(p, self._reader_free, layer.frame,
                                      [f"X = {numbers.format_reader(vals[0], steps[0])}",
                                       f"Y = {numbers.format_reader(vals[1], steps[1])}"])

    @staticmethod
    def _tick_step(scene, base, layer_index):
        """The tick step the renderer chose for the axis of `layer_index`, or None on a log axis (its step is a
        count of decades)."""
        ax = scene.axes.get(st.axis_name(base, layer_index)) or scene.axes.get(base)
        if ax is None or axis_scale.canon_scale(ax.scale) == "log10":
            return None
        return ax.ticks.step

    def _draw_reader_box(self, p, at, frame, lines):
        """A small box beside page point `at`, kept inside `frame`. Draws in widget pixels."""
        p.save()
        p.resetTransform()
        wpt = self.to_widget(at)
        font = QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)
        fm = QFontMetricsF(font)
        bw = max(fm.horizontalAdvance(t) for t in lines) + 12
        bh = fm.height() * len(lines) + 6
        f_tl = self.to_widget(frame.topLeft())
        f_br = self.to_widget(frame.bottomRight())
        bx = min(max(wpt.x() + 12, f_tl.x() + 4), max(f_tl.x() + 4, f_br.x() - bw - 4))
        by = min(max(wpt.y() - bh - 8, f_tl.y() + 4), max(f_tl.y() + 4, f_br.y() - bh - 4))
        box = QRectF(bx, by, bw, bh)
        p.setPen(QPen(QColor(theme.LINE2), 1.0))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(box, 4, 4)
        p.setPen(QColor(theme.INK))
        p.drawText(box, Qt.AlignCenter, "\n".join(lines))
        p.restore()

    # Mouse

    def mousePressEvent(self, event):
        ed = self.editor
        pos = event.position()
        self.setFocus()
        if event.button() == Qt.MiddleButton:
            self._drag = ("view", pos, QPointF(self.offset))
            return
        if event.button() == Qt.RightButton:
            if ed.tool != "pointer":
                self._drag = None
                self._cancel_context_menu = True
                ed.set_tool("pointer")
                event.accept()
                return
            return
        if event.button() != Qt.LeftButton:
            return
        pt = self.to_page(pos)
        scene = ed.scene
        tool = ed.tool
        if tool != "pointer" and not QRectF(0, 0, scene.page_w, scene.page_h).contains(pt):
            ed.set_tool("pointer")
            return
        if tool == "pointer":
            grab = self._mark_grab(pos)
            if grab is not None:
                self._drag = grab
                self.setCursor(Qt.SizeHorCursor if grab[0] == "mark" else Qt.CrossCursor)
                return
            target = scene.hit_test(pt)
            if target is None:
                ed.deselect()
                return
            ed.select(target)
            if target[0] == "annot":
                self._drag = ("annot", target[1], pt, copy.deepcopy(ed.annotation(target[1])))
            elif target == ("legend",) and scene.legend is not None:
                self._drag = ("legend", pt, scene.legend.rect.topLeft(), ("legend", next(_DRAG_IDS)))
                self.setCursor(Qt.ClosedHandCursor)
        elif tool == "pan_scale":
            axes = scene.pan_axes(pt)
            if axes:
                self._drag = ("pan", pt, {src: (scene.axes[src].lo, scene.axes[src].hi, own) for src, own in axes})
        elif tool == "zoom":
            if scene.frame.contains(pt):
                self._drag = ("zoom_box", pt, pt)
        elif tool == "rotate_3d":
            if ed.is_3d():
                turn, tilt = view_3d_numbers(ed.graph.settings.get("view_3d"))
                # The tilt limits come from the frame once, so a drag that starts past a limit does not stall.
                limits = ed.tilt_limits()
                tilt = min(max(tilt, limits[0]), limits[1])
                self._drag = ("rotate", pos, turn, tilt, ("drag", next(_DRAG_IDS)), limits)
                self.setCursor(Qt.ClosedHandCursor)
        elif tool == "data_reader":
            self._click_reader(pt, pos)
        elif tool == "mask_points":
            if scene.frame.adjusted(-10, -10, 10, 10).contains(pt):
                self._drag = ("mask_box", pt, pt)
        elif tool == "text":
            ed.add_annotation("text", x_mm=pt.x() / st.PT_PER_MM, y_mm=pt.y() / st.PT_PER_MM)
            ed.set_tool("pointer")
        elif tool in SHAPE_TOOLS:
            self._drag = ("shape", tool, pt, pt)

    def mouseMoveEvent(self, event):
        ed, pos = self.editor, event.position()
        if not self._drag:
            if ed.tool == "data_reader":
                self._reader_free = self.to_page(pos)
                self.update()
            grab = self._mark_grab(pos)
            if grab is not None:
                self.setCursor(Qt.SizeHorCursor if grab[0] == "mark" else Qt.CrossCursor)
                return
            on_legend = ed.tool == "pointer" and ed.scene.hit_test(self.to_page(pos)) == ("legend",)
            self.setCursor(Qt.SizeAllCursor if ed.tool == "pan_scale" else
                           Qt.OpenHandCursor if ed.tool == "rotate_3d" or on_legend else
                           Qt.CrossCursor if ed.tool in (*SHAPE_TOOLS, "zoom", "data_reader", "mask_points")
                           else Qt.ArrowCursor)
            return
        kind = self._drag[0]
        if kind == "view":
            self.offset = self._drag[2] + (pos - self._drag[1])
            self.update()
            return
        if kind == "rotate":
            _, start, turn, tilt, key, limits = self._drag
            if not ed.is_3d():
                self._drag = None
                self.setCursor(Qt.ArrowCursor)
                return
            # Dragging right moves the near side right, and dragging up looks from higher above.
            ed.set_view_3d(turn - (pos.x() - start.x()) * ROTATE_DEG_PER_PX,
                           tilt - (pos.y() - start.y()) * ROTATE_DEG_PER_PX, key, limits=limits)
            return
        pt = self.to_page(pos)
        if kind == "shape":
            self._drag = ("shape", self._drag[1], self._drag[2], pt)
            self.update()
        elif kind in ("zoom_box", "mask_box"):
            self._drag = (kind, self._drag[1], pt)
            self.update()
        elif kind == "pan":
            _, start, ranges = self._drag
            d = pt - start
            new = {}
            for name, (lo, hi, own) in ranges.items():
                a = ed.scene.axes[own]
                frac = -d.x() / a.frame.width() if a.horizontal else d.y() / a.frame.height()
                new[name] = axis_scale.pan_range(lo, hi, frac, ed.scene.axes[name].scale)
            ed.set_ranges(new)
        elif kind == "annot":
            _, ann_id, start, ann0 = self._drag
            ed.move_annotation(ann_id, ann0, pt - start)
        elif kind == "legend":
            _, start, top_left, key = self._drag
            if (pt - start).manhattanLength() > 0:
                ed.move_legend(top_left, pt - start, key)
        elif kind == "mark":
            _, ov, i, values = self._drag
            values[i] = self._mark_value(ov, pt)
            ov["on_move"](list(values))
        elif kind == "mark_new":
            _, ov, start, values = self._drag
            if (self.to_widget(pt) - self.to_widget(start)).manhattanLength() >= 3:
                ov["on_move"](self._new_marks(ov, values, start, pt))

    # Marks: vertical lines at X values that an analysis form shows on the graph (see render._draw_marks).

    def _mark_grab(self, pos):
        """("mark", overlay, index, values) when `pos` is on a mark line, ("mark_new", overlay, start, values) when
        a mark has no value yet and `pos` is inside its layer, else None. Only the Pointer tool moves marks."""
        ed = self.editor
        if ed.tool != "pointer":
            return None
        ov = next((o for o in ed.overlays if "marks" in o and o.get("on_move")), None)
        placed = mark_positions(ed.scene, ov) if ov is not None else None
        if placed is None:
            return None
        xs, clip = placed
        pt = self.to_page(pos)
        tol = MARK_GRAB_PX / self.page_transform()[0]
        if clip.top() - tol <= pt.y() <= clip.bottom() + tol:
            near = [(abs(pt.x() - x), i) for i, x in enumerate(xs) if x is not None]
            if near and min(near)[0] <= tol:
                return "mark", ov, min(near)[1], list(ov["marks"])
        if None in ov["marks"] and clip.contains(pt):
            # The legend and notes keep their own drag.
            hit = ed.scene.hit_test(pt)
            if hit is not None and hit[0] in ("legend", "annot"):
                return None
            return "mark_new", ov, pt, list(ov["marks"])
        return None

    def _mark_value(self, ov, pt):
        """The X value under page point `pt`, kept inside the layer and rounded to a ten-thousandth of the axis."""
        x_axis, _, clip = overlay_axes(self.editor.scene, ov)
        v = x_axis.value(min(max(pt.x(), clip.left()), clip.right()))
        span = abs(x_axis.hi - x_axis.lo)
        if span > 0 and math.isfinite(span) and x_axis.scale == "linear":
            v = round(v, max(0, 4 - math.floor(math.log10(span))))
        elif v != 0 and math.isfinite(v):
            v = round(v, max(0, 3 - math.floor(math.log10(abs(v)))))
        return v + 0.0

    def _new_marks(self, ov, values, start, pt):
        """Two empty marks span the drag; otherwise the first empty mark goes where the pointer is."""
        values = list(values)
        if len(values) >= 2 and values[0] is None and values[1] is None:
            values[0], values[1] = sorted((self._mark_value(ov, start), self._mark_value(ov, pt)))
        else:
            values[values.index(None)] = self._mark_value(ov, pt)
        return values

    def mouseReleaseEvent(self, event):
        drag, self._drag = self._drag, None
        if drag and drag[0] == "mark":
            self.setCursor(Qt.SizeHorCursor)
        elif drag and drag[0] == "mark_new":
            _, ov, start, values = drag
            moved = (self.to_widget(self.to_page(event.position())) - self.to_widget(start)).manhattanLength() >= 3
            if not moved and len(values) >= 2 and values[0] is None and values[1] is None:
                # A click without a drag selects, as the Pointer tool always does.
                target = self.editor.scene.hit_test(start)
                self.editor.select(target) if target is not None else self.editor.deselect()
            elif not moved:
                ov["on_move"](self._new_marks(ov, values, start, start))
        if drag and drag[0] == "shape":
            self.editor.finish_shape(drag[1], drag[2], drag[3])
        elif drag and drag[0] == "zoom_box":
            self.editor.zoom_to_rect(QRectF(drag[1], drag[2]))
        elif drag and drag[0] in ("rotate", "legend"):
            self.setCursor(Qt.OpenHandCursor)
        elif drag and drag[0] == "mask_box":
            r = QRectF(drag[1], drag[2]).normalized()
            if r.width() < 4 and r.height() < 4:
                hit = self.editor.scene.nearest_point(drag[1])
                if hit is not None:
                    self.editor.mask_points({hit.series_index: [hit.point_index]})
            else:
                pts = self.editor.scene.points_in_rect(r)
                if pts:
                    self.editor.mask_points(pts)
        self.update()

    # Data reader: free (box with the cursor's axis values), or riding on one data point.

    def _click_reader(self, pt, pos):
        ed = self.editor
        if ed.reader_point is not None:
            ed.reader_point = ed.reader_ref = None
        else:
            found = ed.scene.locate_point(pt, READER_GRAB_PX / self.page_transform()[0])
            if found is None:
                self._reader_notice = (pt, "No data nearby")
                self._notice_timer.start(READER_NOTICE_MS)
            else:
                self._ride(found[0], found[1], found[2])
        self._reader_free = self.to_page(pos)
        self.update()

    def _ride(self, ss, j, dist=0.0):
        ed = self.editor
        self._reader_notice = None
        ed.reader_ref = (ss, j)
        hit = ed.reader_point = ed.scene.point_hit(ss, j, dist)
        ed.main_window.status_message(f"{hit.series_name} [#{hit.point_index + 1}]: "
                                      f"X = {numbers.format_reader(hit.x, on_point=True)}, "
                                      f"Y = {numbers.format_reader(hit.y, on_point=True)}")

    def _clear_reader_notice(self):
        self._reader_notice = None
        self.update()

    def _step_reader(self, key):
        """Move the ridden point: Left and Right along the curve, Up and Down to the previous or next curve of the
        layer (the point with the closest X there). Nothing moves past an end."""
        ed = self.editor
        ss, j = ed.reader_ref
        scene = ed.scene
        if not any(s is ss for s in scene.series):
            ed.reader_point = ed.reader_ref = None
            return
        ok = [k for k in range(len(ss.px)) if math.isfinite(float(ss.px[k])) and math.isfinite(float(ss.py[k]))]
        # Horizontal bars put their categories on the page Y axis, so the keys swap roles: Up and Down walk the
        # curve, Left and Right change the curve.
        along = (Qt.Key_Up, Qt.Key_Down) if ss.swapped else (Qt.Key_Left, Qt.Key_Right)
        if key in along:
            # The next point is the closest one further along the screen in that direction. Point order would
            # run backward on a reversed axis.
            if j in ok:
                pos = ss.py if ss.swapped else ss.px
                here = float(pos[j])
                sign = 1 if key == along[1] else -1
                ahead = [k for k in ok if (float(pos[k]) - here) * sign > 0]
                if ahead:
                    self._ride(ss, min(ahead, key=lambda k: (abs(float(pos[k]) - here), k)))
            return
        curves = [s for s in scene.series if s.index is not None and s.layer == ss.layer]
        later = Qt.Key_Right if ss.swapped else Qt.Key_Down
        k = next(i for i, s in enumerate(curves) if s is ss) + (1 if key == later else -1)
        if not 0 <= k < len(curves):
            return
        target = curves[k]
        cand = [i for i in range(len(target.px))
                if math.isfinite(float(target.px[i])) and math.isfinite(float(target.py[i]))]
        if cand:
            # The data X runs along the page Y of a swapped curve.
            pos0, pos1 = (ss.py, target.py) if ss.swapped else (ss.px, target.px)
            x0 = float(pos0[j])
            self._ride(target, min(cand, key=lambda i: abs(float(pos1[i]) - x0)))

    def leaveEvent(self, event):
        self._reader_free = None
        self.update()
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.editor.tool == "rotate_3d":
            if event.button() == Qt.LeftButton and self.editor.is_3d():
                self.editor.reset_view_3d()
            return
        pt = self.to_page(event.position())
        target = self.editor.scene.hit_test(pt)
        if target and target[0] == "annot" and self.editor.annotation(target[1]).get("type") == "text":
            self.begin_text_edit(target[1])
        elif target == ("legend",) and self.editor.scene.legend is not None:
            rows = self.editor.scene.legend.rows
            row = next(((ss, r) for ss, r in rows if r.top() <= pt.y() <= r.bottom()), None)
            if row is None:
                row = next(((ss, r) for ss, r in rows if r.contains(pt)), None)
            if row is not None and row[0].index is not None:
                self.begin_legend_edit(row[0].index, row[1])

    def wheelEvent(self, event):
        ed = self.editor
        delta = event.angleDelta()
        steps = (delta.y() or delta.x()) / 120.0
        if not steps:
            return
        pos = event.position()
        if event.modifiers() & Qt.ControlModifier:
            self.zoom_at(pos, 1.1 ** steps)
            return
        pt = self.to_page(pos)
        if ed.tool == "pan_scale" and ed.scene.frame.contains(pt):
            ed.wheel_axis("x" if event.modifiers() & Qt.ShiftModifier else "y", steps, pt)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.editor.delete_selected()
        elif event.key() == Qt.Key_Escape:
            if self.editor.tool == "data_reader" and self.editor.reader_point is not None:
                self.editor.reader_point = self.editor.reader_ref = None
                self.update()
            else:
                self.editor.set_tool("pointer")
        elif (self.editor.tool == "data_reader" and self.editor.reader_ref is not None
              and event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down)):
            self._step_reader(event.key())
            self.update()
        else:
            super().keyPressEvent(event)

    # Context menu

    def contextMenuEvent(self, event):
        if self._cancel_context_menu:
            self._cancel_context_menu = False
            event.accept()
            return
        page_pt = self.to_page(QPointF(event.pos()))
        target = self.editor.scene.hit_test(page_pt)
        if target is None:
            return
        self.editor.select(target)
        menu = self.build_context_menu(target, page_pt)
        if menu is not None:
            menu.exec(event.globalPos())
            menu.deleteLater()

    def build_context_menu(self, target, page_pt=None):
        """The right-click menu of `target`. `page_pt` is where a new text goes."""
        ed = self.editor
        settings = ed.graph.settings
        menu = QMenu(self)
        kind = target[0]
        if kind == "series":
            menu.addAction("Hide Series").triggered.connect(lambda: ed.set_series_hidden(target[1], True))
            menu.addSeparator()
            menu.addAction("Copy Series Style").triggered.connect(lambda: copy_series_style(ed, target[1]))
            paste = menu.addAction("Paste Series Style")
            paste.setEnabled(clipboard.series_style is not None)
            paste.triggered.connect(lambda: paste_series_style(ed, target[1]))
        elif kind == "annot":
            ann = ed.annotation(target[1])
            if ann.get("type") == "text":
                menu.addAction("Edit Text").triggered.connect(lambda: self.begin_text_edit(target[1]))
            menu.addAction("Delete").triggered.connect(ed.delete_selected)
        elif kind == "axis":
            layer, base = st.split_axis(target[1])
            path = lambda key: ("layers", layer, f"{base}_{key}")
            menu.addAction("Rescale Axis").triggered.connect(lambda: ed.edit(
                "Rescale axis", lambda s: [st.set_path(s, path(k), st.DELETE) for k in ("range", "step")]))
            menu.addAction("Rescale All").triggered.connect(lambda: ed.rescale())
            menu.addSeparator()
            grid = menu.addAction("Show Grid")
            grid.setCheckable(True)
            grid.setChecked(bool(st.get_path(settings, path("grid_major"), False)))
            grid.triggered.connect(lambda on: ed.set_value(path("grid_major"), on, "Show grid" if on else "Hide grid"))
            menu.addAction("Hide Axis").triggered.connect(lambda: ed.edit(
                "Hide axis", lambda s: [st.set_path(s, path(k), False) for k in ("line", "ticks", "labels")]))
        elif kind == "legend":
            menu.addAction("Hide Legend").triggered.connect(
                lambda: ed.set_value(("legend", "show"), False, "Hide legend"))
            entries = menu.addAction("Show All Entries")
            entries.setEnabled(bool(st.get_path(settings, ("legend", "hidden"))))
            entries.triggered.connect(lambda: ed.set_value(("legend", "hidden"), st.DELETE, "Show all legend entries"))
        elif kind in ("frame", "page"):
            menu.addAction("Rescale All").triggered.connect(lambda: ed.rescale())
            hidden = any(s.get("hidden") for s in settings.get("series", []))
            show = menu.addAction("Show All Series")
            show.setEnabled(hidden)
            show.triggered.connect(lambda: ed.edit("Show all series", lambda s: [
                st.set_path(s, ("series", i, "hidden"), st.DELETE) for i in range(len(s.get("series", [])))]))
            if page_pt is not None:
                text = menu.addAction("Add Text")
                text.triggered.connect(lambda: self.begin_text_edit(ed.add_annotation(
                    "text", x_mm=page_pt.x() / st.PT_PER_MM, y_mm=page_pt.y() / st.PT_PER_MM)))
            menu.addSeparator()
            menu.addAction("Copy Image").triggered.connect(ed.copy_image)
            menu.addAction("Export…").triggered.connect(ed.export_dialog)
        else:
            return None
        return menu

    # Text editing on the graph

    def begin_text_edit(self, ann_id, host=None):
        self.end_text_edit(commit=False)
        rect = next((a.bounds for a in self.editor.scene.annotations if a.ann["id"] == ann_id), None)
        if rect is None:
            return None
        s, _ = self.page_transform()
        edit = _TextEdit(host or self)
        edit.setText(self.editor.annotation(ann_id).get("text", ""))
        top_left = self.to_widget(rect.topLeft())
        edit.setGeometry(int(top_left.x()), int(top_left.y()), max(int(rect.width() * s) + 40, 120), 26)
        edit.show()
        edit.setFocus()
        edit.selectAll()
        edit.editingFinished.connect(lambda: self.end_text_edit(commit=True))
        self._edit, self._edit_kind, self._edit_id = edit, "annot", ann_id
        return edit

    def begin_legend_edit(self, series_index, row_rect, host=None):
        self.end_text_edit(commit=False)
        ss = self.editor.scene.series_by_index(series_index)
        if ss is None:
            return None
        s, _ = self.page_transform()
        edit = _TextEdit(host or self)
        edit.setText(ss.name)
        top_left = self.to_widget(row_rect.topLeft())
        edit.setGeometry(int(top_left.x()), int(top_left.y()), max(int(row_rect.width() * s) + 40, 140), 26)
        edit.show()
        edit.setFocus()
        edit.selectAll()
        edit.editingFinished.connect(lambda: self.end_text_edit(commit=True))
        self._edit, self._edit_kind, self._edit_id = edit, "legend", series_index
        return edit

    def end_text_edit(self, commit):
        edit, self._edit = self._edit, None
        kind, target_id = self._edit_kind, self._edit_id
        self._edit_kind = self._edit_id = None
        if edit is None:
            return
        if commit and not edit.cancelled:
            if kind == "legend":
                text = edit.text().strip()
                self.editor.set_value(("series", target_id, "name"), text or st.DELETE, "Rename legend item")
            else:
                self.editor.set_value(self.editor.annotation_path(target_id, "text"), edit.text(), "Change text")
        edit.hide()
        edit.deleteLater()
        parent = edit.parentWidget()
        if parent is not None and parent.isVisible():
            parent.setFocus()


class GraphEditor(QWidget):
    """The content of a graph tab: page bar on top, the graph view below, and Properties in the side panel."""

    selection_changed = Signal(object)
    changed = Signal()
    tool_changed = Signal(str)
    zoom_changed = Signal(float)
    hidden_points_changed = Signal(int)
    editor_kind = "graph"

    def __init__(self, graph, window):
        super().__init__()
        self.graph, self.main_window = graph, window
        self.hub = hub_for(window)
        self.target = ("frame",)
        self.tool = "pointer"
        self.reader_point = None
        # (series scene, array position) of reader_point, which the arrow keys step from.
        self.reader_ref = None
        self.show_selection = True
        self.export_format = prefs.default_export_format()
        self.export_dpi = prefs.default_export_dpi()
        self._scene = None
        self.hidden_points = 0
        self._last_zoom = None
        self._was_3d = self.is_3d()
        self.overlays = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.page_bar = _PageBar(self)
        self.view = GraphView(self)
        layout.addWidget(self.page_bar)
        layout.addWidget(self.view, 1)
        self.properties = PropertiesPanel(self)
        # The PROPERTIES panel takes the widget as its child, so it does not die with the editor by itself.
        self.destroyed.connect(self.properties.deleteLater)

        self.hub.graph_changed.connect(self._on_graph_changed)
        window.project_changed.connect(self.refresh)
        window.undo_stack.indexChanged.connect(self._invalidate)

    # State

    @property
    def project(self):
        return self.main_window.project

    @property
    def scene(self):
        if self._scene is None:
            self._scene = plot.build_scene(self.graph, self.project)
            self._count_hidden(self._scene)
            self._resync_reader(self._scene)
        return self._scene

    def _count_hidden(self, scene):
        n = hidden_point_count(scene)
        if n != self.hidden_points:
            self.hidden_points = n
            self.hidden_points_changed.emit(n)

    def _resync_reader(self, scene):
        """Put the ridden point on the same curve and point number of a rebuilt scene. The old scene is gone, so
        its pixel positions and the series scene held by reader_ref are stale. The reader lets go when the curve or
        the point no longer exists."""
        if self.reader_ref is None:
            return
        old, j = self.reader_ref
        key = (old.index, old.data.group if old.data is not None else None)
        new = next((s for s in scene.series
                    if s.index == key[0] and (s.data.group if s.data is not None else None) == key[1]), None)
        if (new is None or not 0 <= j < len(new.px)
                or not (math.isfinite(float(new.px[j])) and math.isfinite(float(new.py[j])))):
            self.reader_point = self.reader_ref = None
            return
        self.reader_ref = (new, j)
        self.reader_point = scene.point_hit(new, j, self.reader_point.dist if self.reader_point is not None else 0.0)

    def _invalidate(self, *_):
        self._scene = None
        self.view.update()

    def zoom_factor(self):
        return self.view.zoom_factor()

    def notify_zoom(self):
        self._last_zoom = self.zoom_factor()
        self.zoom_changed.emit(self._last_zoom)

    def set_zoom(self, factor):
        self.view.set_zoom_factor(factor)

    def zoom_fit(self):
        self.view.fit_page()

    def refresh(self, *_):
        """Redraw after data or the project changed."""
        self._invalidate()
        self.notify_zoom()
        self.page_bar.load()
        self.properties.refresh()

    def set_overlays(self, overlays):
        """Show temporary curves above the series (see plot.render.draw_scene). They live only on screen: they
        are not in Graph.settings, so undo, saving, Copy and Export never see them."""
        self.overlays = list(overlays or [])
        self.view.update()

    def _on_graph_changed(self, graph):
        if graph is not self.graph:
            return
        self._invalidate()
        if self.is_3d() != self._was_3d:
            # Plot type changes, in Properties or by Undo, turn the Rotate 3D command on or off.
            self._was_3d = not self._was_3d
            if not self._was_3d and self.tool == "rotate_3d":
                self.set_tool("pointer")
                self.view.setCursor(Qt.ArrowCursor)
            self.main_window.commands.refresh()
        # The page is not in the Selection list (a click on the blank page selects it), so a graph change keeps it.
        if self.target != ("page",) and self.target not in [t for _, t in self.targets()]:
            self.target = ("frame",)
            self.selection_changed.emit(self.target)
        self.page_bar.load()
        # A new page size changes the screen scale of the page.
        if self._last_zoom is None or abs(self.zoom_factor() - self._last_zoom) > 1e-9:
            self.notify_zoom()
        self.changed.emit()

    def targets(self):
        out = [("Plot frame", ("frame",))]
        scene = self.scene
        out += [(st.axis_label(name), ("axis", name)) for name, ax in scene.axes.items() if ax.selectable]
        out.append(("Legend", ("legend",)))
        layer0 = [(i, s) for i, s in enumerate(self.graph.settings.get("series", []))
                  if st.in_view(self.graph.settings, s)]
        if len(layer0) >= 2:
            out.append(("All series", ("all_series",)))
        index = None
        for i, s in layer0:
            ss = scene.series_by_index(i)
            # A Line Series draws one curve for each label, so its first curve's name is not the series name.
            column = ss.data.ycol if ss is not None and ss.data is not None else None
            if column is None and s.get("hidden"):
                # A hidden series has no curve; its Y column gives the same name it has when shown.
                index = index or ColumnIndex(self.project)
                column = index.by_id.get(s.get("y_id"))
            name = s.get("name") or (legend_text(column) if column is not None
                                     else ss.name if ss else s.get("y", ""))
            out.append((f"Series {i + 1}: {name}", ("series", i)))
        for a in self.graph.settings.get("annotations", []):
            if a.get("type") in st.ANNOTATION_TYPES:
                out.append((a.get("name", a["type"]), ("annot", a["id"])))
        return out

    def annotation(self, ann_id):
        return next((a for a in self.graph.settings.get("annotations", []) if a.get("id") == ann_id), {})

    def annotation_path(self, ann_id, *tail):
        """Settings path of an annotation, or None when no annotation has this id."""
        return annotation_path(self.graph.settings, ann_id, *tail)

    # Selection and tools

    def select(self, target):
        self.target = tuple(target)
        self.show_selection = True
        self.selection_changed.emit(self.target)
        self.view.update()

    def deselect(self):
        """A click on the gray background hides the selection mark. Properties keeps the last target."""
        self.show_selection = False
        self.view.update()

    def set_tool(self, tool):
        self.tool = tool
        if tool != "data_reader":
            self.reader_point = self.reader_ref = None
            self.view._reader_free = self.view._reader_notice = None
        self.tool_changed.emit(tool)
        self.view.update()

    def properties_widget(self):
        return self.properties

    # Editing

    def edit(self, text, fn, key=None):
        """Apply fn(settings) to a copy of the settings and push the result as one undo step.
        Edits with the same `key` in quick succession merge into one step. Returns False when nothing changed."""
        return push_settings(self.main_window, self.graph, text, fn, key)

    def set_value(self, path, value, text, key=None):
        if path is None:
            return False
        path = tuple(path)
        return self.edit(text, lambda s: st.set_path(s, path, value), key if key is not None else ("set",) + path)

    def set_series_hidden(self, index, hidden):
        """Hide or show one series as one undo step. The series stays in the graph with its settings."""
        series = self.graph.settings.get("series", [])
        if not 0 <= index < len(series):
            return False
        name = series[index].get("name") or series[index].get("y") or f"series {index + 1}"
        return self.set_value(("series", index, "hidden"), True if hidden else st.DELETE,
                              f"{'Hide' if hidden else 'Show'} {name}", key=("hide", index, hidden))

    def set_ranges(self, ranges):
        """`ranges` maps axis names ("x", "y", "y2", ...) to [low, high]."""
        def fn(s):
            for name, rng in ranges.items():
                layer, base = st.split_axis(name)
                st.set_path(s, ("layers", layer, f"{base}_range"), [float(rng[0]), float(rng[1])])
                st.set_path(s, ("layers", layer, f"{base}_step"), st.DELETE)
        return self.edit("Scale axes", fn, key=("scale",))

    def rescale(self, which="both"):
        """Fit the axes of every layer to the data: both, only X, or only Y."""
        axes = {"both": ("x", "y"), "x": ("x",), "y": ("y",)}[which]
        layers = self.graph.settings.get("layers")

        def fn(s):
            for n in range(max(len(layers) if isinstance(layers, list) else 0, 1)):
                for a in axes:
                    for k in ("range", "step"):
                        st.set_path(s, ("layers", n, f"{a}_{k}"), st.DELETE)
        return self.edit("Rescale", fn)

    def zoom_to_rect(self, rect):
        """Zoom the X and Y axes of the frame under `rect` (page space) to fit it, clamped to that frame."""
        scene = self.scene
        rect = rect.normalized()
        layer = scene.layer_at(rect.center()) or next(
            (l for l in reversed(scene.layer_list) if l.frame.intersects(rect)), None)
        if layer is None:
            return False
        r = rect.intersected(layer.frame)
        if r.width() < 4 or r.height() < 4:
            return False
        new = {}
        for source, own in scene.pan_axes(r.center()):
            a, target = scene.axes[own], scene.axes[source]
            v1, v2 = (a.value(r.left()), a.value(r.right())) if a.horizontal else (a.value(r.bottom()), a.value(r.top()))
            rng = [min(v1, v2), max(v1, v2)]
            if not axis_scale.valid_range(rng, target.scale):
                return False
            new[source] = rng
        return self.set_ranges(new) if new else False

    def is_3d(self):
        """True for a graph with a 3D box: the 3D Surface and the 3D kinds."""
        spec = self.graph.settings.get("stat_plot")
        return isinstance(spec, dict) and spec.get("kind") in st.KINDS_3D

    def tilt_limits(self):
        """(lowest, highest) tilt in degrees that still changes the view."""
        return tilt_limits(self.scene.frame)

    def set_view_3d(self, turn, tilt, key=None, text="Rotate 3D view", limits=None):
        """Set the turn and tilt of the 3D view in degrees from the default view. The tilt is cut to `limits`
        (default: `tilt_limits()`). A drag passes the same `key` for all its moves, so it is one undo step."""
        low, high = limits or self.tilt_limits()
        turn = round(turn % 360.0, 2) % 360.0
        tilt = min(max(round(tilt, 2), low), high)

        def fn(s):
            if turn == 0.0 and tilt == 0.0:
                s.pop("view_3d", None)
            else:
                # A saved file can hold anything under this key, so the value is replaced as a whole.
                s["view_3d"] = {"turn": turn, "tilt": tilt}
        return self._use_project_undo(self.edit(text, fn, key))

    def reset_view_3d(self):
        return self._use_project_undo(self.edit("Reset 3D view", lambda s: s.pop("view_3d", None)))

    def set_floor_grid(self, on):
        """Show or hide the floor grid of the 3D box. On is the default, so it is stored only when off."""
        def fn(s):
            if on:
                s.pop("floor_grid_3d", None)
            else:
                s["floor_grid_3d"] = False
        return self._use_project_undo(self.edit("Show floor grid" if on else "Hide floor grid", fn))

    def _use_project_undo(self, changed):
        """In the Overview, Undo and Redo follow the project stack for this edit, as for a change of plot type."""
        overview = getattr(self.parentWidget(), "use_project_undo", None)
        if changed and callable(overview) and not getattr(self.parentWidget(), "project_undo", True):
            overview()
        return changed

    def has_masked_points(self):
        return any(bool(s.get("masked")) for s in self.graph.settings.get("series", []) if isinstance(s, dict))

    def mask_points(self, by_series):
        """Hide selected point indices per series (`{series_index: [point_index, ...]}`) as one undo step."""
        def fn(s):
            series = s.get("series", [])
            for idx, pts in by_series.items():
                if 0 <= idx < len(series) and pts:
                    cur = {int(k) for k in (series[idx].get("masked") or ()) if isinstance(k, int)}
                    cur.update(int(k) for k in pts)
                    series[idx]["masked"] = sorted(cur)

        done = self.edit("Mask points", fn)
        if done:
            self.main_window.commands.refresh()
        return done

    def unmask_all_points(self):
        """Restore all masked points across every series in this graph."""
        def fn(s):
            for entry in s.get("series", []):
                if isinstance(entry, dict):
                    entry.pop("masked", None)

        done = self.edit("Unmask points", fn)
        if done:
            self.main_window.commands.refresh()
        return done

    def wheel_axis(self, axis, steps, pt):
        """Zoom one axis around the data value under the pointer. The span stays within 1/1000 to 100 of the auto span."""
        scene = self.scene
        new = {}
        # Every axis of this direction in the frame under the pointer scales together (Double Y has two Y axes).
        for source, own in scene.pan_axes(pt):
            a, target = scene.axes[own], scene.axes[source]
            if a.base != axis:
                continue
            anchor = a.value(pt.x() if a.horizontal else pt.y())
            lo, hi = axis_scale.zoom_range(target.lo, target.hi, anchor, WHEEL_STEP ** steps, target.scale)
            if not axis_scale.valid_range([lo, hi], target.scale):
                continue

            def span(p, q):
                return math.log10(q / p) if target.scale == "log10" else q - p
            auto_span = span(*target.auto)
            if auto_span > 0 and not RANGE_LIMITS[0] <= span(lo, hi) / auto_span <= RANGE_LIMITS[1]:
                continue
            new[source] = [lo, hi]
        if not new:
            return False

        def fn(s):
            for name, rng in new.items():
                layer, base = st.split_axis(name)
                st.set_path(s, ("layers", layer, f"{base}_range"), rng)
                st.set_path(s, ("layers", layer, f"{base}_step"), st.DELETE)
        return self.edit("Scale axis", fn, key=("scale",))

    # Annotations

    def add_annotation(self, kind, **values):
        ann = st.new_annotation(kind, self.graph.settings, **values)
        self.edit(f"Add {st.ANNOTATION_LABELS[kind].lower()}", lambda s: s.setdefault("annotations", []).append(ann))
        self.select(("annot", ann["id"]))
        return ann["id"]

    def delete_selected(self):
        if self.target[0] != "annot":
            return False
        ann_id = self.target[1]
        done = self.edit("Delete annotation", lambda s: s.__setitem__(
            "annotations", [a for a in s.get("annotations", []) if a.get("id") != ann_id]))
        return done

    def move_annotation(self, ann_id, start, delta):
        """Move an annotation by `delta` (page pt) from its state `start` at the beginning of the drag."""
        k = st.PT_PER_MM
        new = {}
        if start["type"] in ("line", "arrow"):
            ax, ay = self.scene.axes["x"], self.scene.axes["y"]
            for a, b in (("x1", "y1"), ("x2", "y2")):
                new[a] = ax.value(float(ax.pos(start[a])) + delta.x())
                new[b] = ay.value(float(ay.pos(start[b])) + delta.y())
        else:
            new = {"x_mm": start["x_mm"] + delta.x() / k, "y_mm": start["y_mm"] + delta.y() / k}
        path = self.annotation_path(ann_id)
        if path is None:
            return False
        return self.edit("Move annotation", lambda s: s["annotations"][path[1]].update(new), key=("move", ann_id))

    def move_legend(self, start, delta, key):
        """Put the legend at `start` (its top left in page pt at the beginning of the drag) plus `delta`. All moves
        of one drag (`key`) are one undo step."""
        frame, k = self.scene.frame, st.PT_PER_MM
        new = {"place": "free", "x_mm": round((start.x() + delta.x() - frame.left()) / k, 2),
               "y_mm": round((start.y() + delta.y() - frame.top()) / k, 2)}
        return self.edit("Move legend", lambda s: s.setdefault("legend", {}).update(new), key=key)

    def finish_shape(self, tool, a, b):
        k = st.PT_PER_MM
        dragged = (b - a).manhattanLength() >= SHAPE_MIN_PT
        if tool in ("line", "arrow"):
            if not dragged:
                b = a + QPointF(60, 0)
            ax, ay = self.scene.axes["x"], self.scene.axes["y"]
            values = {"x1": ax.value(a.x()), "y1": ay.value(a.y()), "x2": ax.value(b.x()), "y2": ay.value(b.y())}
        else:
            r = QRectF(a, b).normalized() if dragged else QRectF(a, QSizeF(30 * k, 20 * k))
            values = {"x_mm": r.x() / k, "y_mm": r.y() / k, "w_mm": r.width() / k, "h_mm": r.height() / k}
        self.add_annotation(tool, **values)
        self.set_tool("pointer")

    # Page bar actions

    def export_pixel_size(self):
        return pixel_size(self.scene, self.export_dpi)

    def copy_image(self):
        QGuiApplication.clipboard().setImage(plot.render_image(self.graph, self.project, self.export_dpi))
        self.main_window.status_message("Copied the graph to the clipboard")

    def export_to(self, path):
        try:
            plot.export(self.graph, self.project, path, self.export_format, self.export_dpi,
                        prefs.export_transparent())
        except Exception as e:
            self.main_window.show_error(f"Could not export {self.graph.name}.", str(e))
            return False
        self.main_window.status_message(f"Exported {path}")
        return True

    def export_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export graph", f"{self.graph.name}.{self.export_format}",
                                              FILE_FILTERS[self.export_format])
        return self.export_to(path) if path else False


class _PageBar(QWidget):
    """The row above the graph: Copy graph format and Paste on the left; export format, resolution, pixel size,
    Copy and Export on the right. The page size is set in Properties (Page). It is one 36 px row. The input
    boxes and buttons never shrink or wrap. When the width is short, the row folds the least important part
    first: the pixel size shrinks with "…", the format buttons become a drop-down, the "Copy format" label goes,
    then Style, All and Paste become one "Format" menu button. Copy and Export stay in view."""

    HEIGHT = 36
    GAP = 6
    MARGIN = 10
    FULL, DROPDOWN, COMPACT, MENU = range(4)

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.stage = self.FULL
        self.setObjectName("PageBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#PageBar {{ background: {theme.WORK}; border-bottom: 1px solid {theme.LINE}; }}")
        self.setFixedHeight(self.HEIGHT)
        self.setAccessibleName("Page and export")
        self._row = QHBoxLayout(self)
        # Export sits one button gap from the right edge, like the gap between Copy and Export.
        self._row.setContentsMargins(self.MARGIN, 0, self.GAP, 0)
        self._row.setSpacing(self.GAP)
        # The bar must be able to get narrower than its current row so that the resize can fold the next part.
        self._row.setSizeConstraint(QHBoxLayout.SetNoConstraint)
        self.format_label = Lbl("Copy format")
        self.formats = FormatButtons(editor)

        formats = [v for v, _ in EXPORT_FORMATS]
        self.format = SegmentedButton([label for _, label in EXPORT_FORMATS], current=formats.index(editor.export_format))
        self.format.setAccessibleName("Export format")
        self.format.currentChanged.connect(self._format_changed)
        # Fixed, so a short row cuts the pixel size label and never the format buttons.
        self.format.setFixedWidth(self.format.sizeHint().width())
        self.format_menu = Dropdown([label for _, label in EXPORT_FORMATS])
        self.format_menu.setCurrentIndex(formats.index(editor.export_format))
        self.format_menu.setAccessibleName("Export format")
        fm = QFontMetrics(self.format_menu.font())
        # Text, 8 px left padding, 22 px right padding, the 18 px arrow box that the style also takes from the
        # text area, and the border.
        self.format_menu.setFixedWidth(max(fm.horizontalAdvance(label) for _, label in EXPORT_FORMATS) + 8 + 22 + 18 + 4)
        self.format_menu.currentIndexChanged.connect(self._format_changed)

        # No step arrows: the narrowest page bar has no room for them, and a resolution is typed, not stepped.
        self.dpi = NumberField(editor.export_dpi, unit="dpi", minimum=1, maximum=2400, step=1, decimals=0,
                               arrows=False)
        self.dpi.setAccessibleName("Resolution")
        self.dpi.setInputChars(4)
        self.dpi.valueChanged.connect(self._dpi_changed)
        # Not `fill`: the label keeps its text width beside Copy, and only a short row cuts it.
        self.pixels = ElidedLabel(color=theme.TEXT2, px=11)

        self.copy = CopyButton()
        self.copy.set_tip("Copy the graph to the clipboard")
        self.copy.clicked.connect(self._copy)
        self.export = export_button("Export…")
        self.export.clicked.connect(lambda: editor.export_dialog())
        self._arrange()
        self.load()

    @staticmethod
    def _fixed_width(widget):
        # A fixed-size box reports its size as the minimum; anything else asks for its hint.
        if widget.minimumWidth() and widget.minimumWidth() == widget.maximumWidth():
            return widget.minimumWidth()
        return max(widget.sizeHint().width(), widget.minimumSizeHint().width())

    def _widgets_for(self, stage):
        """The widgets in the row at `stage`, left to right. None is the stretch between the two groups."""
        head = [self.format_label, self.formats] if stage <= self.DROPDOWN else [self.formats]
        fmt = self.format if stage == self.FULL else self.format_menu
        return head + [None, fmt, self.dpi, self.pixels, self.copy, self.export]

    def _needed(self, stage):
        # A hidden dpi box takes no room, so the vector formats fold later.
        widgets = [w for w in self._widgets_for(stage) if w is not self.dpi or self._dpi_shown]
        # The pixel size label and the stretch can shrink to nothing, so they add only their gap.
        total = sum(0 if w is None or w is self.pixels or w is self.formats else self._fixed_width(w) for w in widgets)
        # The format buttons take the width of the stage asked about, not of the stage shown now.
        total += self.formats.width_for(stage == self.MENU)
        return total + self.GAP * len(widgets) + self.MARGIN

    @property
    def _dpi_shown(self):
        return self.editor.export_format not in ("pdf", "svg")

    def minimumSizeHint(self):
        return QSize(self._needed(self.MENU), self.HEIGHT)

    def _stage_for(self, width):
        return next((s for s in (self.FULL, self.DROPDOWN, self.COMPACT) if width >= self._needed(s)), self.MENU)

    def update_stage(self):
        stage = self._stage_for(self.width())
        if stage != self.stage:
            self.stage = stage
            self._arrange()

    def _arrange(self):
        """Put the widgets of the current stage in the row and the others out of sight."""
        while self._row.count():
            self._row.takeAt(0)
        keep = self._widgets_for(self.stage)
        for widget in keep:
            if widget is None:
                self._row.addStretch(1)
            else:
                self._row.addWidget(widget)
        for widget in (self.format_label, self.format, self.format_menu, self.dpi):
            widget.setVisible(widget in keep and (widget is not self.dpi or self._dpi_shown))
        self.formats.set_compact(self.stage == self.MENU)
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_stage()

    def showEvent(self, event):
        super().showEvent(event)
        self.update_stage()

    def _format_changed(self, index):
        self.editor.export_format = EXPORT_FORMATS[index][0]
        self.load()

    def _dpi_changed(self, v):
        self.editor.export_dpi = int(v)
        self.load()

    def _copy(self):
        self.editor.copy_image()
        self.copy.show_copied()

    def load(self):
        ed = self.editor
        self.formats.update_paste()
        vector = ed.export_format in ("pdf", "svg")
        index = [v for v, _ in EXPORT_FORMATS].index(ed.export_format)
        for chooser in (self.format, self.format_menu):
            if chooser.currentIndex() != index:
                chooser.blockSignals(True)
                chooser.setCurrentIndex(index)
                chooser.blockSignals(False)
        if vector:
            self.pixels.setText("Vector, same page size")
            self.pixels.setToolTip("")
        else:
            w_px, h_px = pixel_size(ed.scene, ed.export_dpi)
            self.pixels.setText(f"{w_px} × {h_px} px")
            self.pixels.setToolTip(self.pixels.text())
        self.dpi.setVisible(not vector)
        # The dpi box counts in the width the row needs, so a format change can change the stage.
        self.update_stage()


# Plot commands

def selected_columns(window):
    """(book, sheet, columns) from the current editor's selected_columns(), or None."""
    editor = window.current_editor()
    getter = getattr(editor, "selected_columns", None)
    if not callable(getter):
        return None
    sel = getter()
    return sel if sel and sel[2] else None


def create_graph(window, book, sheet, columns, kind="line+symbol", *, picker_id=None):
    """Add a Graph item to the project, plot the columns in it and open it. X is the X-role column,
    the other numeric Y columns are Y. Raises ValueError when there is no Y column."""
    settings = plot_settings(book, sheet, columns, kind)
    font = prefs.default_font()
    if font != "Arial":
        settings.setdefault("text", {}).setdefault("family", font)
    graph = Graph(window.next_name("Graph"), settings)
    # A graph sits next to the book its data comes from, whatever folder the tree has selected.
    window.push_add_nodes([graph], f"Plot {graph.name}", folder=window.folder_of(book))
    window.open_item(graph)
    recent_id = picker_id or KIND_TO_PICKER.get(kind)
    if recent_id:
        remember(recent_id)
    window.status_message(f"Created {graph.name}")
    return graph


def plot_selected(window, kind, picker_id=None):
    sel = selected_columns(window)
    if sel is None:
        window.status_message("Select columns in a sheet first.")
        return None
    try:
        return create_graph(window, *sel, kind, picker_id=picker_id)
    except ValueError as e:
        window.status_message(str(e))
        return None


def project_graphs(window):
    return [n for n in iter_nodes(window.project.root) if isinstance(n, Graph)]


def add_data_to_graph(window, graph, book, sheet, columns, kind=None):
    """Append the plotted columns to `graph` as new series, as one undo step. The new series take `kind`
    or the plot type of the graph's last series. Raises ValueError when there is no Y column."""
    if graph.settings.get("stat_plot"):
        raise ValueError("Use the Plot picker to create a statistical graph from these columns.")
    old = [s for s in graph.settings.get("series", []) if isinstance(s, dict)]
    if kind is None:
        kind = old[-1].get("kind") if old else "line+symbol"
    if statistical.is_stat_kind(kind):
        raise ValueError("Use the Plot picker to create a statistical graph from these columns.")
    # The picker path also applies the Options (Band, Size by, ...) the columns carry.
    series = plot_settings(book, sheet, columns, kind)["series"]
    push_settings(window, graph, "Add data to graph", lambda s: s.setdefault("series", []).extend(series))
    window.status_message(f"Added {len(series)} series to {graph.name}")
    return series


def graph_labels(window, graphs):
    """One unique list label per graph: the name, plus the folder path when another graph has the same name.
    Every graph sits in a folder, so a path on each label would only repeat it."""
    counts = {}
    for g in graphs:
        counts[g.name] = counts.get(g.name, 0) + 1
    labels = []
    for g in graphs:
        names, node = [], window.parent_folder(g)
        while counts[g.name] > 1 and node is not None and node is not window.project.root:
            names.append(node.name)
            node = window.parent_folder(node)
        label = f"{g.name} ({'/'.join(reversed(names))})" if names else g.name
        base, k = label, 2
        while label in labels:
            label, k = f"{base} #{k}", k + 1
        labels.append(label)
    return labels


def add_data_dialog(window):
    sel = selected_columns(window)
    if sel is None:
        window.status_message("Select columns in a sheet first.")
        return None
    graphs = project_graphs(window)
    if not graphs:
        window.status_message("The project has no graph yet.")
        return None
    labels = graph_labels(window, graphs)
    label, ok = QInputDialog.getItem(window, "Add Data to Graph", "Graph", labels, 0, False)
    if not ok:
        return None
    graph = graphs[labels.index(label)]
    try:
        add_data_to_graph(window, graph, *sel)
    except ValueError as e:
        window.status_message(str(e))
        return None
    window.open_item(graph)
    return graph


def open_picker(window):
    picker = getattr(window, "plot_picker", None)
    sel = selected_columns(window)
    if sel is not None:
        sel = (sel[0], sel[1], list(sel[2]))
    graphs = project_graphs(window)
    sheets = [(n, s) for n in iter_nodes(window.project.root) if isinstance(n, Book) for s in n.sheets]
    if picker is not None and picker.isVisible():
        picker.set_graphs(graphs)
        picker.set_sheets(sheets)
        picker.set_selection(sel)
    else:
        def on_pick(ptype):
            # The click must plot what the preview showed, not what the sheet selects by now.
            current = window.plot_picker.selection
            if current is None:
                return None
            book, sheet, columns = current
            slots = getattr(columns, "slots", None)
            sources = ([(b, s, [c for c in (x, y) if c is not None]) for b, s, x, y in slots] if slots
                       else [(book, sheet, columns)])
            nodes = list(iter_nodes(window.project.root))
            if not all(any(b is node for node in nodes) and any(s is item for item in b.sheets)
                       and {c.id for c in cols} <= {c.id for c in s.columns} for b, s, cols in sources):
                window.status_message("The source columns changed. Open the Plot picker again.")
                return None
            target = window.plot_picker.target_graph()
            try:
                if target is not None and ptype.kind in st.KINDS and any(target is g for g in project_graphs(window)):
                    add_data_to_graph(window, target, *current, kind=ptype.kind)
                    remember(ptype.id)
                    window.open_item(target)
                    return target
                return create_graph(window, *current, ptype.kind, picker_id=ptype.id)
            except ValueError as e:
                window.status_message(str(e))
                return None
        if picker is not None:
            picker.deleteLater()
        picker = PlotPicker(sel, on_pick, window, graphs=graphs, sheets=sheets)
        window.plot_picker = picker
    picker.show()
    picker.raise_()
    return picker


def _graph_tab(window):
    """The graph editor of the current tab, or None."""
    editor = window.current_editor()
    return editor if isinstance(editor, GraphEditor) else None


def _graph_editor(window):
    """The graph editor that graph commands act on: the current tab, or the Overview's selected graph."""
    editor = window.current_editor()
    target = getattr(editor, "graph_target", None)
    if callable(target):
        editor = target()
    return editor if isinstance(editor, GraphEditor) else None


def install(window):
    """Register the graph editor, the Plot and graph-tool commands, their menu entries and toolbar buttons."""
    hub_for(window)
    window.register_editor("graph", lambda item, win: GraphEditor(item, win))
    reg = window.commands.register

    def in_graph():
        return _graph_editor(window) is not None

    def call(fn, find=_graph_editor):
        def run():
            ed = find(window)
            if ed is not None:
                fn(ed)
        return run

    reg(Command("plot.picker", "Plot…", "Plot", "", "Choose a graph type for the selected columns",
                lambda: open_picker(window)))
    for cid, text, icon, kind in PLOT_COMMANDS:
        reg(Command(cid, text, icon, "", f"Plot the selected columns as {text.lower()}",
                    lambda k=kind: plot_selected(window, k)))
    group = QActionGroup(window)
    group.setExclusive(True)
    for cid, text, icon, tool, tip in TOOLS:
        enabled = (lambda: in_graph() and _graph_editor(window).is_3d()) if tool == "rotate_3d" else in_graph
        reg(Command(cid, text, icon, "", tip, call(lambda ed, t=tool: ed.set_tool(t)), enabled))
        action = window.commands.action(cid)
        action.setCheckable(True)
        group.addAction(action)
    reg(Command("graph.unmask_points", "Unmask points", "Unmask_Points", "",
                "Restore all masked points in this graph",
                call(lambda ed: ed.unmask_all_points()),
                lambda: in_graph() and _graph_editor(window).has_masked_points()))
    for cid, text, icon, which, tip in (
            ("graph.rescale", "Rescale", "Rescale", "both", "Fit both axes to the data"),
            ("graph.rescale_x", "Rescale X", "Rescale_X", "x", "Fit the X axis to the data"),
            ("graph.rescale_y", "Rescale Y", "Rescale_Y", "y", "Fit the Y axis to the data")):
        reg(Command(cid, text, icon, "", tip, call(lambda ed, w=which: ed.rescale(w)), in_graph))
    def fit_page():
        tab = _graph_tab(window)
        if tab is not None:
            tab.view.fit_page()
        else:
            window.current_editor().canvas.fit_graph()

    reg(Command("graph.fit_page", "Fit page", "Fit_to_Window", "", "Fit the page to the window", fit_page, in_graph))

    reg(Command("plot.add_data", "Add Data to Graph…", "", "", "Add the selected columns to a graph as new series",
                lambda: add_data_dialog(window), lambda: selected_columns(window) is not None))

    plot_menu = window.menu("Plot")
    window.add_to_menu("Plot", "plot.picker")
    recent_menu = plot_menu.addMenu("Recent")
    recent_menu.aboutToShow.connect(lambda: _fill_recent_menu(window, recent_menu))
    _fill_recent_menu(window, recent_menu)
    for category in CATEGORIES:
        types = [t for t in PLOT_TYPES if t.category == category]
        if category == "2D":
            types.append(PlotType("Bar", "Bar", "Bar", "2D", "bar", "y"))
        _add_plot_types(window, plot_menu.addMenu(category), types)
    plot_menu.addSeparator()
    window.add_to_menu("Plot", "plot.add_data")
    plot_menu.aboutToShow.connect(window.commands.refresh)

    # Plot is the first thing to do with a book, so it sits next to Overview with no bar between them; the bar
    # after Overview then parts Plot from the column buttons the sheet module added earlier.
    plot_button = window.add_to_toolbar("plot.picker", "book", after="view.overview")
    plot_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    plot_button.setMinimumSize(0, plot_button.height())
    plot_button.setMaximumSize(QWIDGETSIZE_MAX, plot_button.height())
    plot_button.setText("Plot")
    # The toolbar button reads "Plot" while the menu entry keeps its "…". Qt copies the action text back
    # whenever the action changes, so the text is set again then.
    window.commands.action("plot.picker").changed.connect(lambda: plot_button.setText("Plot"))

    for cid in ("graph.pointer", "graph.pan_scale", "graph.zoom_box", "graph.rotate_3d", "graph.data_reader",
                "graph.mask_points", "graph.unmask_points", "graph.rescale", "graph.rescale_x", "graph.rescale_y"):
        _tool_button(window, cid)
    window.add_toolbar_separator("graph")
    for cid in ("graph.text", "graph.line", "graph.arrow", "graph.rect", "graph.ellipse", "graph.fit_page"):
        _tool_button(window, cid)

    tool_actions = {tool: window.commands.action(cid) for cid, _, _, tool, _ in TOOLS}

    def sync(*_):
        ed = _graph_editor(window)
        if ed is not None and not getattr(ed, "_synced", False):
            ed.tool_changed.connect(sync)
            ed._synced = True
        for tool, action in tool_actions.items():
            action.setChecked(ed is not None and ed.tool == tool)

    def on_current(editor):
        if callable(getattr(editor, "graph_target", None)) and not getattr(editor, "_graph_tools_synced", False):
            editor.selection_changed.connect(sync)
            editor._graph_tools_synced = True
        sync()

    window.current_editor_changed.connect(on_current)
    sync()


def install_kind_buttons(window):
    """Add the Line, Scatter and Line + Symbol buttons to the Book toolbar. The app calls this after the sheet
    module has added its column buttons, because these buttons come last."""
    window.add_toolbar_separator("book")
    for cid in ("plot.line", "plot.scatter", "plot.line_symbol"):
        window.add_to_toolbar(cid, "book")


def _fill_recent_menu(window, menu):
    menu.clear()
    types = [BY_ID[i] for i in recent if i in BY_ID and BY_ID[i].implemented]
    if not types:
        menu.addAction("Nothing plotted yet").setEnabled(False)
        return
    for ptype in types:
        _plot_type_action(window, menu, ptype)


def _plot_type_action(window, menu, ptype):
    action = menu.addAction(icon_for(ptype), ptype.label)
    action.triggered.connect(lambda _=False: plot_selected(window, ptype.kind, ptype.id if ptype.id in BY_ID else None))
    _refresh_plot_type(window, action, ptype)
    return action


def _refresh_plot_type(window, action, ptype):
    selection = selected_columns(window)
    reason = unavailable_reason(ptype, selection[2] if selection is not None else [])
    action.setEnabled(not reason)
    action.setStatusTip(reason)


def _add_plot_types(window, menu, types):
    entries = [(ptype, _plot_type_action(window, menu, ptype)) for ptype in types]

    def refresh():
        for ptype, action in entries:
            _refresh_plot_type(window, action, ptype)

    menu.aboutToShow.connect(refresh)


def _tool_button(window, command_id):
    button = window.add_to_toolbar(command_id, "graph")
    button.setStyleSheet(f"QToolButton:checked {{ background: {theme.ACCENT_BG}; border: 1px solid {theme.ACCENT}; }}")
    return button



