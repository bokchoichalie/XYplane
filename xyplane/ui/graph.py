"""The graph tab, the Plot commands and the graph tools. `install(window)` plugs all of it into the main window.

Every change to a graph goes through GraphEditor.edit(): it snapshots Graph.settings before and after and
pushes one QUndoCommand on window.undo_stack. Properties and the view never write settings directly."""

import copy
import math
import time

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen, QUndoCommand
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLayout,
    QLineEdit, QMenu, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from xyplane import plot, prefs
from xyplane.model import Graph
from xyplane.plot.render import highlight_series
from xyplane.plot.export import pixel_size
from xyplane.plot import scale as axis_scale
from xyplane.plot import settings as st
from xyplane.ui import theme
from xyplane.ui.commands import Command
from xyplane.ui.mainwindow import iter_nodes
from xyplane.ui.picker import (
    BY_ID, CATEGORIES, PLOT_TYPES, PlotPicker, PlotType, icon_for, plot_settings, recent, remember, unavailable_reason,
)
from xyplane.ui.properties import (
    FlowLayout, PropertiesPanel, annotation_path, clipboard, copy_series_style, paste_series_style,
)

QWIDGETSIZE_MAX = 16777215
MERGE_WINDOW_S = 0.8
SHAPE_MIN_PT = 5.0
WHEEL_STEP = 1.15
RANGE_LIMITS = (1e-3, 100.0)
VIEW_MARGIN = 16
PX_PER_PT = 96 / 72
ZOOM_RANGE = (0.25, 4.0)
VIEW_BACKGROUND = "#E9EEF5"
EXPORT_FORMATS = (("png", "PNG"), ("tif", "TIF"), ("jpg", "JPG"), ("pdf", "PDF"), ("svg", "SVG"))
FILE_FILTERS = {"png": "PNG image (*.png)", "tif": "TIFF image (*.tif)", "jpg": "JPEG image (*.jpg)",
                "pdf": "PDF document (*.pdf)", "svg": "SVG image (*.svg)"}
KIND_TO_PICKER = {t.kind: t.id for t in reversed(PLOT_TYPES) if t.implemented}

# (command id, text, icon, tool name, tip)
TOOLS = (
    ("graph.pointer", "Pointer", "Pointer", "pointer", "Select graph objects"),
    ("graph.pan_scale", "Pan and Scale", "Pan_and_Scale", "pan_scale",
     "Drag to move the data. Wheel changes Y, Shift + wheel changes X"),
    ("graph.zoom_box", "Zoom", "Zoom", "zoom", "Drag a box on the graph to zoom into that range"),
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
    ("plot.bar", "Bar", "", "bar"),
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
        if (other._graph is not self._graph or other._key != self._key
                or other._stamp - self._stamp > MERGE_WINDOW_S):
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
                ss = scene.series_by_index(t[1])
                if ss is not None:
                    p.save()
                    p.setClipRect(scene.frame.adjusted(-8, -8, 8, 8), Qt.IntersectClip)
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
            frame = scene.frame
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

            label = f"X={hit.x:g}, Y={hit.y:g}"
            p.resetTransform()
            wpt = self.to_widget(QPointF(hit.px, hit.py))
            font = QFont(self.font())
            font.setPointSize(9)
            p.setFont(font)
            fm = QFontMetricsF(font)
            bw = fm.horizontalAdvance(label) + 12
            bh = fm.height() + 6
            f_tl = self.to_widget(frame.topLeft())
            f_br = self.to_widget(frame.bottomRight())
            bx = min(max(wpt.x() + 10, f_tl.x() + 4), max(f_tl.x() + 4, f_br.x() - bw - 4))
            by = min(max(wpt.y() - bh - 8, f_tl.y() + 4), max(f_tl.y() + 4, f_br.y() - bh - 4))
            pill = QRectF(bx, by, bw, bh)
            p.setPen(QPen(QColor(theme.LINE2), 1.0))
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(pill, 4, 4)
            p.setPen(QColor(theme.INK))
            p.drawText(pill, Qt.AlignCenter, label)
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
            target = scene.hit_test(pt)
            if target is None:
                ed.deselect()
                return
            ed.select(target)
            if target[0] == "annot":
                self._drag = ("annot", target[1], pt, copy.deepcopy(ed.annotation(target[1])))
        elif tool == "pan_scale":
            if scene.frame.contains(pt):
                self._drag = ("pan", pt, {n: (scene.axes[n].lo, scene.axes[n].hi) for n in ("x", "y")})
        elif tool == "zoom":
            if scene.frame.contains(pt):
                self._drag = ("zoom_box", pt, pt)
        elif tool == "data_reader":
            self._pick_reader(pt)
            self._drag = ("reader",)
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
            self.setCursor(Qt.SizeAllCursor if ed.tool == "pan_scale" else
                           Qt.CrossCursor if ed.tool in (*SHAPE_TOOLS, "zoom", "data_reader", "mask_points")
                           else Qt.ArrowCursor)
            return
        kind = self._drag[0]
        if kind == "view":
            self.offset = self._drag[2] + (pos - self._drag[1])
            self.update()
            return
        pt = self.to_page(pos)
        if kind == "shape":
            self._drag = ("shape", self._drag[1], self._drag[2], pt)
            self.update()
        elif kind in ("zoom_box", "mask_box"):
            self._drag = (kind, self._drag[1], pt)
            self.update()
        elif kind == "reader":
            self._pick_reader(pt)
        elif kind == "pan":
            _, start, ranges = self._drag
            f = ed.scene.frame
            d = pt - start
            new = {}
            for name, frac in (("x", -d.x() / f.width()), ("y", d.y() / f.height())):
                lo, hi = ranges[name]
                new[name] = axis_scale.pan_range(lo, hi, frac, ed.scene.axes[name].scale)
            ed.set_ranges(new)
        elif kind == "annot":
            _, ann_id, start, ann0 = self._drag
            ed.move_annotation(ann_id, ann0, pt - start)

    def mouseReleaseEvent(self, event):
        drag, self._drag = self._drag, None
        if drag and drag[0] == "shape":
            self.editor.finish_shape(drag[1], drag[2], drag[3])
        elif drag and drag[0] == "zoom_box":
            self.editor.zoom_to_rect(QRectF(drag[1], drag[2]))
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

    def _pick_reader(self, pt):
        hit = self.editor.scene.nearest_point(pt)
        self.editor.reader_point = hit
        if hit is not None:
            self.editor.main_window.status_message(
                f"{hit.series_name} [#{hit.point_index + 1}]: X = {hit.x:g}, Y = {hit.y:g}"
            )
        self.update()

    def mouseDoubleClickEvent(self, event):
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
            self.editor.set_tool("pointer")
        else:
            super().keyPressEvent(event)

    # Context menu

    def contextMenuEvent(self, event):
        if self._cancel_context_menu:
            self._cancel_context_menu = False
            event.accept()
            return
        target = self.editor.scene.hit_test(self.to_page(QPointF(event.pos())))
        if target is None:
            return
        self.editor.select(target)
        menu = self.build_context_menu(target)
        if menu is not None:
            menu.exec(event.globalPos())

    def build_context_menu(self, target):
        ed = self.editor
        menu = QMenu(self)
        if target[0] == "series":
            menu.addAction("Copy Series Style").triggered.connect(lambda: copy_series_style(ed, target[1]))
            paste = menu.addAction("Paste Series Style")
            paste.setEnabled(clipboard.series_style is not None)
            paste.triggered.connect(lambda: paste_series_style(ed, target[1]))
        elif target[0] == "annot":
            menu.addAction("Delete").triggered.connect(ed.delete_selected)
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
    editor_kind = "graph"

    def __init__(self, graph, window):
        super().__init__()
        self.graph, self.main_window = graph, window
        self.hub = hub_for(window)
        self.target = ("frame",)
        self.tool = "pointer"
        self.reader_point = None
        self.show_selection = True
        self.export_format = prefs.default_export_format()
        self.export_dpi = prefs.default_export_dpi()
        self._scene = None
        self._last_zoom = None
        self.overlays = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.page_bar = _PageBar(self)
        self.view = GraphView(self)
        layout.addWidget(self.page_bar)
        layout.addWidget(self.view, 1)
        self.properties = PropertiesPanel(self)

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
        return self._scene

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
        if self.target not in [t for _, t in self.targets()]:
            self.target = ("frame",)
            self.selection_changed.emit(self.target)
        self.page_bar.load()
        # A new page size changes the screen scale of the page.
        if self._last_zoom is None or abs(self.zoom_factor() - self._last_zoom) > 1e-9:
            self.notify_zoom()
        self.changed.emit()

    def targets(self):
        out = [("Page", ("page",)), ("Plot frame", ("frame",))]
        out += [(st.AXIS_LABELS[a], ("axis", a)) for a in st.AXES]
        out.append(("Legend", ("legend",)))
        scene = self.scene
        layer0 = [(i, s) for i, s in enumerate(self.graph.settings.get("series", []))
                  if int(s.get("layer", 0) or 0) == 0]
        if len(layer0) >= 2:
            out.append(("All series", ("all_series",)))
        for i, s in layer0:
            ss = scene.series_by_index(i)
            name = s.get("name") or (ss.name if ss else s.get("y", ""))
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
            self.reader_point = None
        self.tool_changed.emit(tool)
        self.view.update()

    def properties_widget(self):
        self.properties.update_paste()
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

    def set_ranges(self, ranges):
        def fn(s):
            for name, rng in ranges.items():
                st.set_path(s, ("layers", 0, f"{name}_range"), [float(rng[0]), float(rng[1])])
                st.set_path(s, ("layers", 0, f"{name}_step"), st.DELETE)
        return self.edit("Scale axes", fn, key=("scale",))

    def rescale(self, which="both"):
        axes = {"both": ("x", "y"), "x": ("x",), "y": ("y",)}[which]

        def fn(s):
            for a in axes:
                for k in ("range", "step"):
                    st.set_path(s, ("layers", 0, f"{a}_{k}"), st.DELETE)
        return self.edit("Rescale", fn)

    def zoom_to_rect(self, rect):
        """Zoom X and Y axes to fit the normalized page-space `rect` clamped to the plot frame."""
        scene = self.scene
        r = rect.normalized().intersected(scene.frame)
        if r.width() < 4 or r.height() < 4:
            return False
        ax, ay = scene.axes["x"], scene.axes["y"]
        x1, x2 = ax.value(r.left()), ax.value(r.right())
        y1, y2 = ay.value(r.bottom()), ay.value(r.top())
        xr = [min(x1, x2), max(x1, x2)]
        yr = [min(y1, y2), max(y1, y2)]
        if not (axis_scale.valid_range(xr, ax.scale) and axis_scale.valid_range(yr, ay.scale)):
            return False
        return self.set_ranges({"x": xr, "y": yr})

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
        ax = self.scene.axes[axis]
        anchor = ax.value(pt.x() if ax.horizontal else pt.y())
        lo, hi = axis_scale.zoom_range(ax.lo, ax.hi, anchor, WHEEL_STEP ** steps, ax.scale)
        if not axis_scale.valid_range([lo, hi], ax.scale):
            return False

        def span(a, b):
            return math.log10(b / a) if ax.scale == "log10" else b - a
        auto_span = span(*ax.auto)
        if auto_span > 0 and not RANGE_LIMITS[0] <= span(lo, hi) / auto_span <= RANGE_LIMITS[1]:
            return False
        return self.edit("Scale axis", lambda s: [st.set_path(s, ("layers", 0, f"{axis}_range"), [lo, hi]),
                                                   st.set_path(s, ("layers", 0, f"{axis}_step"), st.DELETE)],
                         key=("scale",))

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
            plot.export(self.graph, self.project, path, self.export_format, self.export_dpi)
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
    """Page and export controls with compact formats and a page settings popup."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setObjectName("PageBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#PageBar {{ background: {theme.WORK}; border-bottom: 1px solid {theme.LINE}; }}")
        self.gap = 6
        self.row = FlowLayout(self, (10, 4, 10, 4), self.gap)
        self.dimensions_host = QWidget()
        inline = QHBoxLayout(self.dimensions_host)
        inline.setContentsMargins(0, 0, 0, 0)
        self.dimensions = QWidget()
        fields = QHBoxLayout(self.dimensions)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(self.gap)
        self.width_mm = self._spin("W", "page", "width_mm", fields)
        self.height_mm = self._spin("H", "page", "height_mm", fields)
        self.dpi = QSpinBox()
        self.dpi.setAccessibleName("Resolution")
        self.dpi.setRange(1, 2400)
        self.dpi.setValue(editor.export_dpi)
        self.dpi.setSuffix(" dpi")
        self.dpi.setKeyboardTracking(False)
        self.dpi.setFixedWidth(self.dpi.fontMetrics().horizontalAdvance("2400 dpi") + 36)
        self.dpi.valueChanged.connect(self._dpi_changed)
        fields.addWidget(self.dpi)
        inline.addWidget(self.dimensions)
        self.page_button = self._button("Page…", theme.LINE2, self._open_settings)
        self.page_dialog = QDialog(self, Qt.Popup)
        self.page_dialog.setWindowTitle("Page settings")
        QVBoxLayout(self.page_dialog)

        self.format = QComboBox()
        self.format.setAccessibleName("Export format")
        self.format_options = QWidget()
        self.format_options.setAccessibleName("Export format")
        options = QHBoxLayout(self.format_options)
        options.setContentsMargins(0, 0, 0, 0)
        options.setSpacing(0)
        group = QButtonGroup(self)
        self.format_buttons = {}
        for i, (value, label) in enumerate(EXPORT_FORMATS):
            self.format.addItem(label, value)
            button = QPushButton(label)
            button.setCheckable(True)
            button.setStyleSheet(f"QPushButton {{ background: {theme.WORK}; border: 1px solid {theme.LINE2};"
                                 f" padding: 3px 6px; }} QPushButton:checked {{ background: {theme.ACCENT_BG}; }}")
            group.addButton(button, i)
            options.addWidget(button)
            self.format_buttons[value] = button
        group.idClicked.connect(self.format.setCurrentIndex)
        self.format.currentIndexChanged.connect(self._format_changed)

        self.pixels = QLabel()
        self.pixels.setObjectName("EmptyHint")
        self.action_space = QWidget()
        self.copy = self._button("Copied", theme.ACCENT, self._copy)
        self.copy.setFixedWidth(self.copy.sizeHint().width())
        self.copy.setText("Copy")
        self.export = self._button("Export…", theme.ORANGE, editor.export_dialog)
        self.copy_timer = QTimer(self, singleShot=True, interval=1000)
        self.copy_timer.timeout.connect(lambda: self.copy.setText("Copy"))
        for widget in (self.dimensions_host, self.page_button, self.format_options, self.format, self.pixels,
                       self.action_space, self.copy, self.export):
            self.row.addWidget(widget)
        self.load()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_controls()

    def _fit_controls(self):
        margins = self.row.contentsMargins()
        width = self.width() - margins.left() - margins.right()
        metrics = self.pixels.fontMetrics()
        ellipsis = metrics.horizontalAdvance("…")
        actions = self.copy.width() + self.export.sizeHint().width() + 4 * self.gap
        dimensions = self.dimensions.sizeHint().width()
        compact_format = dimensions + self.format_options.sizeHint().width() + actions + ellipsis > width
        format_widget = self.format if compact_format else self.format_options
        narrow_page = dimensions + format_widget.sizeHint().width() + actions + ellipsis > width
        self.format.setVisible(compact_format)
        self.format_options.setVisible(not compact_format)
        self.dimensions_host.setVisible(not narrow_page)
        self.page_button.setVisible(narrow_page)
        target = self.page_dialog if narrow_page else self.dimensions_host
        if self.dimensions.parentWidget() is not target:
            self.page_dialog.hide()
            target.layout().addWidget(self.dimensions)
            self.dimensions.show()
        page_width = self.page_button.sizeHint().width() if narrow_page else dimensions
        remaining = width - page_width - format_widget.sizeHint().width() - actions
        pixels = self.pixels.toolTip()
        label_width = min(metrics.horizontalAdvance(pixels), max(0, remaining))
        self.pixels.setFixedWidth(label_width)
        self.pixels.setVisible(label_width >= ellipsis)
        self.pixels.setText(metrics.elidedText(pixels, Qt.ElideRight, label_width))
        space = max(0, remaining - label_width - self.gap)
        self.action_space.setFixedWidth(space)
        self.action_space.setVisible(space > 0)

    def _open_settings(self):
        popup = self.page_dialog
        popup.adjustSize()
        box = self.screen().availableGeometry()
        pos = self.page_button.mapToGlobal(self.page_button.rect().bottomLeft())
        popup.move(max(box.left(), min(pos.x(), box.right() - popup.width() + 1)),
                   max(box.top(), min(pos.y() + 1, box.bottom() - popup.height() + 1)))
        popup.show()

    def _spin(self, label, group, key, row):
        pair = QWidget()
        pair_row = QHBoxLayout(pair)
        pair_row.setContentsMargins(0, 0, 0, 0)
        pair_row.setSpacing(6)
        pair_row.addWidget(QLabel(label))
        w = QDoubleSpinBox()
        w.setRange(20, 2000)
        w.setDecimals(2)
        w.setSuffix(" mm")
        w.setAccessibleName("Page width" if key == "width_mm" else "Page height")
        w.setKeyboardTracking(False)
        w.setFixedWidth(w.fontMetrics().horizontalAdvance("2000.00 mm") + 36)
        w.valueChanged.connect(lambda v: self.editor.set_value((group, key), float(v), "Change page size"))
        pair_row.addWidget(w)
        row.addWidget(pair)
        return w

    def _button(self, text, border, on_click):
        b = QPushButton(text)
        b.setStyleSheet(f"QPushButton {{ background: #FFFFFF; border: 1px solid {border}; border-radius: 4px;"
                        f" color: {theme.INK}; padding: 3px 12px; }} QPushButton:hover {{ background: {theme.PANEL}; }}")
        b.clicked.connect(lambda: on_click())
        return b

    def _format_changed(self, _):
        self.editor.export_format = self.format.currentData()
        self.load()

    def _dpi_changed(self, v):
        self.editor.export_dpi = v
        self.load()

    def _copy(self):
        self.editor.copy_image()
        self.copy.setText("Copied")
        self.copy_timer.start()

    def load(self):
        ed = self.editor
        eff = st.effective(ed.graph.settings)["page"]
        for w, key in ((self.width_mm, "width_mm"), (self.height_mm, "height_mm")):
            w.blockSignals(True)
            w.setValue(eff[key])
            w.blockSignals(False)
        w_px, h_px = pixel_size(ed.scene, ed.export_dpi)
        vector = ed.export_format in ("pdf", "svg")
        self.format_buttons[ed.export_format].setChecked(True)
        self.pixels.setToolTip("Vector" if vector else f"{w_px} × {h_px} px")
        self.dpi.setEnabled(not vector)
        self._fit_controls()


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
    window.push_add_nodes([graph], f"Plot {graph.name}")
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
    series = st.make_series(book, sheet, columns, kind)
    push_settings(window, graph, "Add data to graph", lambda s: s.setdefault("series", []).extend(series))
    window.status_message(f"Added {len(series)} series to {graph.name}")
    return series


def graph_labels(window, graphs):
    """One unique list label per graph: the name, plus the folder path when the graph is not at the root."""
    labels = []
    for g in graphs:
        names, node = [], window.parent_folder(g)
        while node is not None and node is not window.project.root:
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
    if picker is not None and picker.isVisible():
        picker.set_graphs(graphs)
        picker.set_selection(sel)
    else:
        def on_pick(ptype):
            # The click must plot what the preview showed, not what the sheet selects by now.
            current = window.plot_picker.selection
            if current is None:
                return None
            book, sheet, columns = current
            if (not any(book is node for node in iter_nodes(window.project.root))
                    or not any(sheet is item for item in book.sheets)
                    or not {c.id for c in columns} <= {c.id for c in sheet.columns}):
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
        picker = PlotPicker(sel, on_pick, window, graphs=graphs)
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
        reg(Command(cid, text, icon, "", tip, call(lambda ed, t=tool: ed.set_tool(t)), in_graph))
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
            types.append(PlotType("Bar", "Bar", "", "2D", "bar", "y"))
        _add_plot_types(window, plot_menu.addMenu(category), types)
    plot_menu.addSeparator()
    window.add_to_menu("Plot", "plot.add_data")
    plot_menu.aboutToShow.connect(window.commands.refresh)

    window.add_toolbar_separator("book")
    plot_button = window.add_to_toolbar("plot.picker", "book")
    plot_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    plot_button.setMinimumSize(0, plot_button.height())
    plot_button.setMaximumSize(QWIDGETSIZE_MAX, plot_button.height())
    plot_button.setText("Plot")
    # The toolbar button reads "Plot" while the menu entry keeps its "…". Qt copies the action text back
    # whenever the action changes, so the text is set again then.
    window.commands.action("plot.picker").changed.connect(lambda: plot_button.setText("Plot"))
    window.add_toolbar_separator("book")

    for cid in ("graph.pointer", "graph.pan_scale", "graph.zoom_box", "graph.data_reader",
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



