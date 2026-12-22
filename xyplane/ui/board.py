"""The board tab: graph cards on one gray work area, and the Figure export of the whole arrangement.

A board is a project item (`model.Board`). Its settings are stored in the .xyp file:
  graphs  [graph id, ...]  the graphs on the board, in board order. Ids that no longer exist are skipped.
  layout  {mode 'fit'|'grid'|'free', cols, rows, h_offset_mm, v_offset_mm}  The offsets are the gaps between
          graphs and between a graph and the board edge. Grid fills rows or columns, whichever is longer.
          Free places every card by `free`; the Figure export of a Free board uses the Fit arrangement.
  free    {graph id: [x_mm, y_mm]}  top-left corner of each card in Free mode. A graph with no entry sits where
          the Fit arrangement puts it. The entries stay when the mode changes, so Free returns to the same places.
  free_size  {graph id: [w_mm, h_mm]}  size of a resized Free card. The graph keeps its aspect and is drawn scaled
          to the card, so the stored size is the largest fit. A graph with no entry has its natural size.
          Files without the key open as before.
  notes   [{id, text, x, y, w, h}]  memo cards in mm. They show in Free mode only.
  export  {format, dpi, width_mm, panel_letters}  Figure export; width_mm 0 keeps the actual size of the
          graphs; a new board starts at 90 mm. panel_letters writes (a), (b), (c) at the top-left of each
          card, in board order.

Zoom and pan of the Free view belong to the editor, not to the file.

`OverviewEditor` is a board that is not in the project: it lists every graph of the project, and the trash only
takes a graph off the Overview. Its settings are kept for the session and never saved; "Save as board" turns
what it shows into a project board. Its edits go on its own undo stack, which does not mark the project as modified;
only a change to real graphs (Paste graph format) or items (Save as board) goes on the project stack.

Every change goes through BoardEditor.edit() as one undo step. `install(window)` plugs the editor, the board
commands and their menu entries into the main window. The layout code is in `xyplane.ui.figure`.
"""

import copy
import time
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from xyplane import plot, prefs
from xyplane.model import Board, Folder, Graph
from xyplane.plot import settings as st
from xyplane.ui import figure, kit, theme
from xyplane.ui.commands import Command
from xyplane.ui.graph import FILE_FILTERS, MERGE_WINDOW_S, GraphEditor, SettingsCommand, hub_for
from xyplane.ui.mainwindow import dragged_node_ids, iter_nodes
from xyplane.ui.properties import ElidedLabel, FormatButtons, clipboard

VIEW_BACKGROUND = theme.VIEW_BACKGROUND
TAB_H = 22
NUMBER_PX = 16
TRASH_PX = 22
DRAG_PX = 4
DEFAULT_VIEW = (1000, 700)
DEFAULT_LAYOUT = {"mode": "fit", "cols": 2, "rows": 2, "h_offset_mm": 5.0, "v_offset_mm": 5.0}
DEFAULT_EXPORT = {"format": "png", "dpi": 300, "width_mm": 90.0, "panel_letters": False}
WIDTH_PRESETS = ((0.0, "Actual size"), (90.0, "90 mm"), (180.0, "180 mm"))
MODES = ("fit", "grid", "free")
VECTOR_FORMATS = ("pdf", "svg")
MM_PER_INCH = 25.4
FREE_PX_PER_MM = 3.0
ZOOM_RANGE = (0.1, 8.0)
ZOOM_STEP = 1.25
FREE_MARGIN_PX = 24
FREE_SNAP_PX = 8.0
GRAB_PX = 40.0
NOTE_SIZE_MM = (45.0, 28.0)
NOTE_TEXT_MM = 3.4
NOTE_FILL = "#FFF6C8"
NOTE_MIN_MM = 5.0
RESIZE_PX = 10


def _number(value, default, lo, hi, cast=float):
    try:
        return min(max(cast(value), lo), hi)
    except (TypeError, ValueError):
        return default


def layout_settings(settings):
    """The layout of a board with every default filled in and every value in range."""
    raw = settings.get("layout") if isinstance(settings.get("layout"), dict) else {}
    out = dict(DEFAULT_LAYOUT)
    if raw.get("mode") in MODES:
        out["mode"] = raw["mode"]
    for key in ("cols", "rows"):
        out[key] = _number(raw.get(key), DEFAULT_LAYOUT[key], 1, figure.MAX_GRID, int)
    for key in ("h_offset_mm", "v_offset_mm"):
        out[key] = _number(raw.get(key), DEFAULT_LAYOUT[key], 0.0, 1000.0)
    return out


def export_settings(settings):
    raw = settings.get("export") if isinstance(settings.get("export"), dict) else {}
    default_dpi = prefs.default_export_dpi()
    out = dict(DEFAULT_EXPORT)
    out["format"] = prefs.default_export_format()
    out["dpi"] = default_dpi
    if raw.get("format") in figure.FIGURE_FORMATS:
        out["format"] = raw["format"]
    out["dpi"] = _number(raw.get("dpi"), default_dpi, 1, 2400, int)
    out["width_mm"] = _number(raw.get("width_mm"), DEFAULT_EXPORT["width_mm"], 0.0, 10000.0)
    out["panel_letters"] = raw.get("panel_letters") is True
    return out


def free_positions(settings):
    """{graph id: (x_mm, y_mm)} of the Free cards; entries that are not two numbers are dropped."""
    raw = settings.get("free") if isinstance(settings.get("free"), dict) else {}
    out = {}
    for gid, xy in raw.items():
        try:
            x, y = float(xy[0]), float(xy[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if isinstance(gid, str) and x == x and y == y:
            out[gid] = (x, y)
    return out


def free_sizes(settings):
    """{graph id: (w_mm, h_mm)} of the resized Free cards; entries that are not two positive numbers are dropped."""
    raw = settings.get("free_size") if isinstance(settings.get("free_size"), dict) else {}
    out = {}
    for gid, wh in raw.items():
        try:
            w, h = float(wh[0]), float(wh[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if isinstance(gid, str) and w > 0 and h > 0 and w < 1e5 and h < 1e5:
            out[gid] = (w, h)
    return out


def notes_of(settings):
    """The memo cards, each with every field filled in. Entries without an id are dropped."""
    out = []
    for raw in settings.get("notes") if isinstance(settings.get("notes"), list) else []:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
            continue
        out.append({"id": raw["id"], "text": str(raw.get("text", "")),
                    "x": _number(raw.get("x"), 0.0, -1e5, 1e5), "y": _number(raw.get("y"), 0.0, -1e5, 1e5),
                    "w": _number(raw.get("w"), NOTE_SIZE_MM[0], NOTE_MIN_MM, 1000.0),
                    "h": _number(raw.get("h"), NOTE_SIZE_MM[1], NOTE_MIN_MM, 1000.0)})
    return out


def _free_dict(settings):
    """settings['free'] as a dict that can be edited in place; a damaged value is replaced."""
    if not isinstance(settings.get("free"), dict):
        settings["free"] = {}
    return settings["free"]


def _seed_free(settings, seed):
    if not seed:
        return
    free = _free_dict(settings)
    for gid, xy in seed.items():
        free.setdefault(gid, list(xy))


def graph_ids(settings):
    ids = settings.get("graphs")
    out = []
    for gid in ids if isinstance(ids, list) else []:
        if isinstance(gid, str) and gid not in out:
            out.append(gid)
    return out


class BoardHub(QObject):
    """One per window. Tells every open board that board settings changed, whoever changed them."""

    board_changed = Signal(object)


def board_hub_for(window):
    hub = getattr(window, "_board_hub", None)
    if hub is None:
        hub = BoardHub(window)
        window._board_hub = hub
    return hub


class BoardCommand(QUndoCommand):
    """Replace Board.settings with a snapshot. Quick edits of the same field merge into one undo step."""

    def __init__(self, hub, board, before, after, text, key):
        super().__init__(text)
        self._hub, self._board = hub, board
        self._before, self._after = before, after
        self._key = key
        self._stamp = time.monotonic()

    def id(self):
        return 0x5842 if self._key is not None else -1

    def mergeWith(self, other):
        if (other._board is not self._board or other._key != self._key
                or other._stamp - self._stamp > MERGE_WINDOW_S):
            return False
        self._after, self._stamp = other._after, other._stamp
        return True

    def _apply(self, snapshot):
        self._board.settings.clear()
        self._board.settings.update(copy.deepcopy(snapshot))
        self._hub.board_changed.emit(self._board)

    def redo(self):
        self._apply(self._after)

    def undo(self):
        self._apply(self._before)


class BoardEditor(QWidget):
    """The content of a board tab: the canvas. Layout, paste and export controls are in `panel`,
    which goes to the Properties area."""

    selection_changed = Signal()
    changed = Signal()
    view_changed = Signal()
    zoom_changed = Signal(float)
    editor_kind = "board"
    is_overview = False

    def __init__(self, board, window):
        super().__init__()
        self.board, self.main_window = board, window
        self.selected = []
        self.selected_notes = []
        self.zoom = 1.0
        self.pan = [FREE_MARGIN_PX, FREE_MARGIN_PX]
        self.preview_move = None
        self.preview_resize = None
        self._scenes = {}
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = BoardCanvas(self)
        layout.addWidget(self.canvas)
        self.panel = BoardPanel(self)
        self._graph_editors = {}
        self._properties = OverviewPanel(self)
        # The PROPERTIES panel takes the widget as its child, so it does not die with the editor by itself.
        self.destroyed.connect(self._properties.deleteLater)

        self.view_changed.connect(self.panel.load)
        self.hub = board_hub_for(window)
        self.graph_hub = hub_for(window)
        self.hub.board_changed.connect(self._on_board_changed)
        self.graph_hub.graph_changed.connect(self._on_graph_changed)
        window.project_changed.connect(self.refresh)
        window.undo_stack.indexChanged.connect(self._invalidate)

    # State

    @property
    def project(self):
        return self.main_window.project

    def layout_settings(self):
        return layout_settings(self.board.settings)

    def export_settings(self):
        return export_settings(self.board.settings)

    def graphs(self):
        """The graphs on the board, in board order. Ids of deleted graphs are skipped."""
        by_id = {n.id: n for n in iter_nodes(self.project.root) if isinstance(n, Graph)}
        return [by_id[i] for i in graph_ids(self.board.settings) if i in by_id]

    def selected_graphs(self):
        return [g for g in self.graphs() if g.id in self.selected]

    def scene_of(self, graph):
        scene = self._scenes.get(graph.id)
        if scene is None:
            scene = self._scenes[graph.id] = plot.build_scene(graph, self.project)
        return scene

    def entries(self, graphs=None):
        return [(g.id, self.scene_of(g)) for g in (self.graphs() if graphs is None else graphs)]

    def scenes(self):
        return {g.id: self.scene_of(g) for g in self.graphs()}

    def view_size(self):
        size = self.canvas.size()
        return (size.width(), size.height()) if size.width() > 1 and size.height() > 1 else DEFAULT_VIEW

    def is_free(self):
        return self.layout_settings()["mode"] == "free"

    def geometry(self, view_w, view_h, scroll=(0.0, 0.0)):
        if self.is_free():
            return figure.free_geometry(self.free_layout_now(), self.free_scale(), QPointF(*self.pan))
        return figure.view_geometry(self.entries(), self.layout_settings(), view_w, view_h, scroll, TAB_H)

    def figure_layout(self, graphs=None):
        """The layout of `graphs` (default: all) as the board shows it now: same mode, offsets and columns.
        A Free board gives its Fit arrangement: that is what the Figure export draws."""
        w, h = self.view_size()
        return figure.make_layout(self.entries(graphs), self.layout_settings(), w, max(h - TAB_H, 1))[0]

    def show_full_screen(self):
        if not self.graphs():
            return None
        view = BoardFullScreen(self)
        view.showFullScreen()
        return view

    # Free layout, zoom and notes

    def free_positions(self):
        return free_positions(self.board.settings)

    def free_layout_now(self):
        """The Free layout, with the cards of an unfinished drag (`preview_move`) shifted."""
        ls = self.layout_settings()
        entries, positions, sizes = self.entries(), self.free_positions(), self.free_sizes()
        if self.preview_resize is not None:
            sizes[self.preview_resize[0]] = self.preview_resize[1:]
        lay = figure.free_layout(entries, positions, ls["h_offset_mm"], ls["v_offset_mm"], sizes)
        if self.preview_move is not None:
            ids, _, dx, dy = self.preview_move
            moved = {pl.graph_id: (pl.card.x() + (dx if pl.graph_id in ids else 0.0),
                                   pl.card.y() + (dy if pl.graph_id in ids else 0.0)) for pl in lay.placements}
            lay = figure.free_layout(entries, moved, ls["h_offset_mm"], ls["v_offset_mm"], sizes)
        return lay

    def free_sizes(self):
        return free_sizes(self.board.settings)

    def notes(self):
        """The memo cards, with the cards of an unfinished drag shifted or resized."""
        out = notes_of(self.board.settings)
        if self.preview_move is not None:
            _, ids, dx, dy = self.preview_move
            for n in out:
                if n["id"] in ids:
                    n["x"] += dx
                    n["y"] += dy
        if self.preview_resize is not None:
            for n in out:
                if n["id"] == self.preview_resize[0]:
                    n["w"], n["h"] = self.preview_resize[1:]
        return out

    def natural_card_mm(self, graph):
        """(w, h) in mm of the card of `graph` at its own size."""
        r = figure.card_rect(self.scene_of(graph))
        return r.width() / st.PT_PER_MM, r.height() / st.PT_PER_MM

    def card_size_for(self, item_id, w_mm, h_mm):
        """The size in mm that a card gets when it is resized to about (w_mm, h_mm): memo cards take it within
        their limits, graph cards keep their aspect. None when `item_id` is not a card of the board."""
        if any(n["id"] == item_id for n in notes_of(self.board.settings)):
            return (round(min(max(w_mm, NOTE_MIN_MM), 1000.0), 3), round(min(max(h_mm, NOTE_MIN_MM), 1000.0), 3))
        graph = next((g for g in self.graphs() if g.id == item_id), None)
        if graph is None:
            return None
        nw, nh = self.natural_card_mm(graph)
        s = figure.card_scale(nw, nh, (w_mm, h_mm))
        return round(nw * s, 3), round(nh * s, 3)

    def resize_card(self, item_id, w_mm, h_mm):
        """Resize a Free graph card or memo card as one undo step. A graph card keeps its aspect: the graph is drawn
        scaled to fit (w_mm, h_mm). Returns False when nothing changed."""
        size = self.card_size_for(item_id, w_mm, h_mm) if self.is_free() else None
        if size is None:
            return False
        is_note = any(n["id"] == item_id for n in notes_of(self.board.settings))
        graph = None if is_note else next(g for g in self.graphs() if g.id == item_id)
        natural = None if graph is None else tuple(round(v, 3) for v in self.natural_card_mm(graph))

        def fn(s):
            if is_note:
                for n in s.get("notes", []):
                    if n.get("id") == item_id:
                        n["w"], n["h"] = size
                return
            sizes = s.get("free_size") if isinstance(s.get("free_size"), dict) else {}
            if size == natural:
                sizes.pop(item_id, None)
            else:
                sizes[item_id] = list(size)
            if sizes:
                s["free_size"] = sizes
            else:
                s.pop("free_size", None)
        return self.edit("Resize card", fn, key=("resize", item_id))

    def free_scale(self):
        """View px per mm in Free mode."""
        return FREE_PX_PER_MM * self.zoom

    def set_zoom(self, zoom, anchor=None):
        """Zoom the Free view, keeping the board point under `anchor` (view px; default the view center) in place."""
        zoom = min(max(float(zoom), ZOOM_RANGE[0]), ZOOM_RANGE[1])
        w, h = self.view_size()
        ax, ay = (w / 2, h / 2) if anchor is None else (anchor.x(), anchor.y())
        old, new = self.free_scale(), FREE_PX_PER_MM * zoom
        self.pan = [ax - (ax - self.pan[0]) / old * new, ay - (ay - self.pan[1]) / old * new]
        self.zoom = zoom
        self._view_moved()

    def zoom_factor(self):
        return self.zoom

    def zoom_enabled(self):
        return self.is_free()

    def zoom_in(self, anchor=None):
        self.set_zoom(self.zoom * ZOOM_STEP, anchor)

    def zoom_out(self, anchor=None):
        self.set_zoom(self.zoom / ZOOM_STEP, anchor)

    def content_bounds(self):
        """The rect in mm around every card and memo card of a Free board; None when it is empty."""
        rect = QRectF()
        for pl in self.free_layout_now().placements:
            rect = rect.united(pl.card)
        for n in self.notes():
            rect = rect.united(QRectF(n["x"], n["y"], n["w"], n["h"]))
        return None if rect.isNull() else rect

    def zoom_fit(self):
        """Zoom and pan so that every card is in view."""
        rect = self.content_bounds()
        w, h = self.view_size()
        if rect is None:
            self.zoom, self.pan = 1.0, [FREE_MARGIN_PX, FREE_MARGIN_PX]
        else:
            fit = min((w - 2 * FREE_MARGIN_PX) / rect.width(), (h - 2 * FREE_MARGIN_PX) / rect.height())
            self.zoom = min(max(fit / FREE_PX_PER_MM, ZOOM_RANGE[0]), ZOOM_RANGE[1])
            k = self.free_scale()
            self.pan = [(w - rect.width() * k) / 2 - rect.x() * k, (h - rect.height() * k) / 2 - rect.y() * k]
        self._view_moved()

    def pan_by(self, dx, dy):
        self.pan = [self.pan[0] + dx, self.pan[1] + dy]
        self._view_moved()

    def _view_moved(self):
        self.canvas.invalidate()
        self.view_changed.emit()
        self.zoom_changed.emit(self.zoom)

    def _invalidate(self, *_):
        self._scenes.clear()
        self.canvas.invalidate()

    def refresh(self, *_):
        self._invalidate()
        self.panel.load()
        self.push_tree_badges()
        # The layout mode decides whether zoom applies.
        self.zoom_changed.emit(self.zoom)

    def tree_badges(self):
        """{graph id: (number, selected)} for the Project tree: the number is the place on the board."""
        selected = set(self.selected)
        return {g.id: (i + 1, g.id in selected) for i, g in enumerate(self.graphs())}

    def push_tree_badges(self):
        """Show the board numbers in the Project tree while this editor is the current one."""
        if self.main_window.current_editor() is self:
            self.main_window.set_tree_badges(self.tree_badges())

    def _on_graph_changed(self, graph):
        if graph.id in self.board.settings.get("graphs", []):
            self._invalidate()
            self.panel.load()

    def _on_board_changed(self, board):
        if board is not self.board:
            return
        present = {g.id for g in self.graphs()}
        self.selected = [i for i in self.selected if i in present]
        note_ids = {n["id"] for n in notes_of(self.board.settings)}
        self.selected_notes = [i for i in self.selected_notes if i in note_ids]
        self.refresh()
        self.selection_changed.emit()
        self.changed.emit()

    def graph_target(self):
        """The GraphEditor that the graph buttons and Properties act on: it belongs to the selected graph (the one
        selected last), or is None."""
        by_id = {g.id: g for g in self.selected_graphs()}
        graph = next((by_id[i] for i in reversed(self.selected) if i in by_id), None)
        if graph is None:
            return None
        ed = self._graph_editors.get(graph.id)
        if ed is None or ed.graph is not graph:
            ed = GraphEditor(graph, self.main_window)
            ed.setParent(self)
            ed.hide()
            self._graph_editors[graph.id] = ed
        return ed

    def properties_widget(self):
        self.panel.load()
        self._properties.update_graph()
        return self._properties

    # Selection

    def select(self, graph_ids_, additive=False, notes=()):
        """Select graphs, or one memo card when `notes` has its id. The two kinds do not mix."""
        ids, note_ids = list(graph_ids_), list(notes)
        if note_ids:
            ids = []
        elif additive:
            ids = [i for i in self.selected if i not in ids] if all(i in self.selected for i in ids) \
                else self.selected + [i for i in ids if i not in self.selected]
        if ids == self.selected and note_ids == self.selected_notes:
            return
        self.selected, self.selected_notes = ids, note_ids
        self.canvas.update()
        self.panel.load()
        self.push_tree_badges()
        self.selection_changed.emit()

    def select_all(self):
        self.select([g.id for g in self.graphs()])

    # Editing

    def edit(self, text, fn, key=None):
        """Apply fn(settings) to a copy of the board settings and push the result as one undo step.
        Returns False when nothing changed."""
        before = copy.deepcopy(self.board.settings)
        after = copy.deepcopy(before)
        fn(after)
        if after == before:
            return False
        self.edit_stack().push(BoardCommand(self.hub, self.board, before, after, text, key))
        return True

    def edit_stack(self):
        """The undo stack for edits of the board settings."""
        return self.main_window.undo_stack

    def add_graphs(self, graphs, index=None, at=None):
        """Put graphs on the board, at `index` (default: at the end). A graph that is on the board already moves.
        In Free mode `at` (x, y in mm) is where the first card goes; the default is right of the other cards."""
        new_ids = [g.id for g in graphs]
        places = self._free_places(graphs, at) if self.is_free() else {}

        def fn(s):
            ids = [i for i in graph_ids(s) if i not in new_ids]
            pos = len(ids) if index is None else max(0, min(index, len(ids)))
            s["graphs"] = ids[:pos] + new_ids + ids[pos:]
            if places:
                free = _free_dict(s)
                for gid, xy in places.items():
                    free.setdefault(gid, list(xy))
        return self.edit("Add to board" if len(new_ids) == 1 else "Add graphs to board", fn)

    def _free_places(self, graphs, at):
        """Positions in mm for graphs that have none yet: in a row from `at`, or right of the existing cards."""
        ls, placed = self.layout_settings(), self.free_positions()
        rect = self.content_bounds()
        x, y = at if at is not None else \
            ((rect.right() + ls["h_offset_mm"], rect.top()) if rect is not None else
             (ls["h_offset_mm"], ls["v_offset_mm"]))
        out = {}
        for g in graphs:
            if g.id in placed or g.id in out:
                continue
            out[g.id] = (round(x, 3), round(y, 3))
            if at is None:
                x += figure.card_rect(self.scene_of(g)).width() / st.PT_PER_MM + ls["h_offset_mm"]
            else:
                x, y = x + 5.0, y + 5.0
        return out

    def add_graph(self, graph, index=None, at=None):
        return self.add_graphs([graph], index, at)

    def remove_graphs(self, graphs):
        """Take graphs off the board. The graphs stay in the project."""
        gone = {g.id for g in graphs}
        return self.edit("Remove from board", lambda s: s.__setitem__(
            "graphs", [i for i in graph_ids(s) if i not in gone]))

    def remove_graph(self, graph):
        return self.remove_graphs([graph])

    def remove_selected(self):
        if self.selected_notes:
            return self.remove_notes(self.selected_notes)
        return self.remove_graphs(self.selected_graphs())

    def swap_graphs(self, a, b):
        def fn(s):
            ids = graph_ids(s)
            if a.id in ids and b.id in ids:
                i, j = ids.index(a.id), ids.index(b.id)
                ids[i], ids[j] = ids[j], ids[i]
                s["graphs"] = ids
        return self.edit("Swap graphs", fn)

    def set_layout(self, **values):
        """Change mode, cols, rows, h_offset_mm or v_offset_mm."""
        unknown = set(values) - set(DEFAULT_LAYOUT)
        if unknown:
            raise ValueError(f"unknown layout setting: {sorted(unknown)}")

        seed = self._free_seed() if values.get("mode") == "free" else {}

        def fn(s):
            merged = layout_settings(s)
            merged.update(values)
            s["layout"] = layout_settings({"layout": merged})
            _seed_free(s, seed)
        return self.edit("Change board layout", fn, key=("layout",) + tuple(sorted(values)))

    def _free_seed(self):
        """Where the cards are now, in mm, so that Free starts from the arrangement on screen. Empty when the
        board is Free already."""
        if self.is_free():
            return {}
        return {pl.graph_id: (round(pl.card.x(), 3), round(pl.card.y(), 3)) for pl in self.figure_layout().placements}

    def move_items(self, graph_ids_, dx, dy, note_ids=()):
        """Move Free cards and memo cards by (dx, dy) mm as one undo step."""
        graph_ids_, note_ids = set(graph_ids_), set(note_ids)
        base = {pl.graph_id: (pl.card.x(), pl.card.y()) for pl in self.free_layout_now().placements}

        def fn(s):
            free = _free_dict(s)
            for gid in graph_ids_ & set(base):
                free[gid] = [round(base[gid][0] + dx, 3), round(base[gid][1] + dy, 3)]
            for n in s.get("notes", []):
                if n.get("id") in note_ids:
                    n["x"], n["y"] = round(n.get("x", 0.0) + dx, 3), round(n.get("y", 0.0) + dy, 3)
        return self.edit("Move cards", fn)

    def add_note(self, text="Note", at=None):
        """Put a memo card on the board and select it. The board switches to Free, where memo cards show.
        `at` is (x, y) in mm; the default is the middle of the view. Returns the note id."""
        note_id = uuid.uuid4().hex
        if at is None:
            w, h = self.view_size()
            k = self.free_scale()
            at = ((w / 2 - self.pan[0]) / k - NOTE_SIZE_MM[0] / 2, (h / 2 - self.pan[1]) / k - NOTE_SIZE_MM[1] / 2)
        seed = self._free_seed()

        def fn(s):
            merged = layout_settings(s)
            merged["mode"] = "free"
            s["layout"] = merged
            _seed_free(s, seed)
            s.setdefault("notes", []).append({"id": note_id, "text": text, "x": round(at[0], 3), "y": round(at[1], 3),
                                              "w": NOTE_SIZE_MM[0], "h": NOTE_SIZE_MM[1]})
        if self.edit("Add note", fn):
            self.select([], notes=[note_id])
        return note_id

    def set_note_text(self, note_id, text):
        def fn(s):
            for n in s.get("notes", []):
                if n.get("id") == note_id:
                    n["text"] = text
        return self.edit("Edit note", fn, key=("note", note_id))

    def remove_notes(self, note_ids):
        gone = set(note_ids)
        return self.edit("Remove note", lambda s: s.__setitem__(
            "notes", [n for n in s.get("notes", []) if n.get("id") not in gone]))

    def edit_note_dialog(self, note_id):
        note = next((n for n in notes_of(self.board.settings) if n["id"] == note_id), None)
        if note is None:
            return False
        text, ok = QInputDialog.getMultiLineText(self, "Note", "Text", note["text"])
        return ok and self.set_note_text(note_id, text)

    def duplicate_board(self):
        """Add a copy of this board to the project, next to it, as one undo step, and open it."""
        window = self.main_window
        taken = {n.name for n in iter_nodes(self.project.root)}
        name, i = f"{self.board.name} copy", 2
        while name in taken:
            name, i = f"{self.board.name} copy {i}", i + 1
        new = Board(name, copy.deepcopy(self.board.settings))
        window.push_add_nodes([new], "Duplicate board", folder=window.parent_folder(self.board) or self.project.root)
        window.open_item(new)
        return new

    def save_as_board(self, selected_only=None):
        """Add a new project board with the graphs that are shown: the selected ones when `selected_only` is True
        (default: when two or more are selected), otherwise all. Layout, export settings and, in Free mode, card
        places and sizes come along. It is one undo step. Returns the new Board, or None when there is nothing to save."""
        if selected_only is None:
            selected_only = len(self.selected) > 1
        graphs = self.selected_graphs() if selected_only else self.graphs()
        if not graphs:
            return None
        keep = {g.id for g in graphs}
        settings = {"graphs": [g.id for g in graphs], "layout": self.layout_settings(),
                    "export": self.export_settings()}
        if self.is_free():
            # A subset has a different Fit arrangement, so the places on screen are written out.
            lay = self.free_layout_now()
            settings["free"] = {pl.graph_id: [round(pl.card.x(), 3), round(pl.card.y(), 3)]
                                for pl in lay.placements if pl.graph_id in keep}
            sizes = {gid: list(wh) for gid, wh in self.free_sizes().items() if gid in keep}
            if sizes:
                settings["free_size"] = sizes
            if len(graphs) == len(self.graphs()):
                settings["notes"] = copy.deepcopy(notes_of(self.board.settings))
        window = self.main_window
        board = Board(window.next_name("Board"), settings)
        window.push_add_nodes([board], "Save as board", folder=window.parent_folder(self.board) or self.project.root)
        window.status_message(f"Saved {board.name} with {len(graphs)} graph{'s' if len(graphs) != 1 else ''}")
        return board

    def set_export(self, **values):
        unknown = set(values) - set(DEFAULT_EXPORT)
        if unknown:
            raise ValueError(f"unknown export setting: {sorted(unknown)}")

        def fn(s):
            merged = export_settings(s)
            merged.update(values)
            s["export"] = export_settings({"export": merged})
        return self.edit("Change figure export", fn, key=("export",) + tuple(sorted(values)))

    def paste_format(self):
        """Paste the copied graph format on every selected graph as one undo step. Returns how many graphs changed."""
        fmt = clipboard.graph_format
        if fmt is None:
            return 0
        changes = []
        for graph in self.selected_graphs():
            before = copy.deepcopy(graph.settings)
            after = copy.deepcopy(before)
            st.apply_format(after, copy.deepcopy(fmt))
            if after != before:
                changes.append((graph, before, after))
        if not changes:
            return 0
        stack = self.main_window.undo_stack
        stack.beginMacro("Paste graph format")
        for graph, before, after in changes:
            stack.push(SettingsCommand(self.graph_hub, graph, before, after, "Paste graph format", None))
        stack.endMacro()
        return len(changes)

    def can_paste_format(self):
        return clipboard.graph_format is not None and bool(self.selected_graphs())

    # Figure

    def export_figure(self, path, fmt=None, dpi=None, width_mm=None, selected_only=False, letters=None):
        """Write the board (or only the selected graphs) as a Figure. fmt, dpi, width_mm and letters (panel
        letters) default to the board's export settings. Returns (path, width_mm, height_mm)."""
        ex = self.export_settings()
        graphs = self.selected_graphs() if selected_only and self.selected else self.graphs()
        if not graphs:
            raise ValueError("The board has no graphs to export.")
        layout = self.figure_layout(graphs)
        return figure.export_figure(layout, self.scenes(), path, fmt or Path(path).suffix.lstrip(".") or ex["format"],
                                    ex["dpi"] if dpi is None else dpi,
                                    ex["width_mm"] if width_mm is None else width_mm,
                                    ex["panel_letters"] if letters is None else letters,
                                    prefs.export_transparent())

    def figure_size(self, width_mm=None, selected_only=False):
        graphs = self.selected_graphs() if selected_only and self.selected else self.graphs()
        if not graphs:
            return 0.0, 0.0
        ex = self.export_settings()
        return figure.figure_size(self.figure_layout(graphs), ex["width_mm"] if width_mm is None else width_mm)

    def copy_figure(self, selected_only=False):
        """Render the board (or only the selected graphs) to a QImage and copy it to the clipboard."""
        ex = self.export_settings()
        graphs = self.selected_graphs() if selected_only and self.selected else self.graphs()
        if not graphs:
            return False
        layout = self.figure_layout(graphs)
        image = figure.figure_image(layout, self.scenes(), ex["dpi"], ex["width_mm"], ex["panel_letters"])
        QGuiApplication.clipboard().setImage(image)
        self.main_window.status_message("Copied the board figure to the clipboard")
        return True

    def export_to(self, path, **kwargs):
        try:
            self.export_figure(path, **kwargs)
        except Exception as e:
            self.main_window.show_error(f"Could not export {self.board.name}.", str(e))
            return False
        self.main_window.status_message(f"Exported {path}")
        return True

    def export_dialog(self):
        fmt = self.export_settings()["format"]
        path, _ = QFileDialog.getSaveFileName(self, "Export figure", f"{self.board.name}.{fmt}", FILE_FILTERS[fmt])
        return self.export_to(path, selected_only=self.panel.selected_only()) if path else False

    # Drops from the Project tree

    def graphs_from_ids(self, ids):
        wanted = set(ids)
        out = []
        for node in iter_nodes(self.project.root):
            if node.id in wanted:
                found = [n for n in iter_nodes(node) if isinstance(n, Graph)] if isinstance(node, Folder) else \
                    [node] if isinstance(node, Graph) else []
                out += [g for g in found if g not in out]
        return out


class OverviewEditor(BoardEditor):
    """All graphs of the project on one board that is not a project item. A graph that the project gets later joins
    at the end; the trash takes a graph off the Overview only (`seen` remembers the graphs so that it stays off)."""

    is_overview = True

    def __init__(self, window):
        graphs = [n.id for n in iter_nodes(window.project.root) if isinstance(n, Graph)]
        super().__init__(Board("Overview", {"graphs": graphs, "seen": list(graphs)}), window)
        # The Overview is not saved, so its edits must not mark the project as modified or be undone by a later
        # Ctrl+Z in a tab. MainWindow.active_undo_stack picks this stack while the Overview is on.
        self.undo_stack = QUndoStack(self)
        self.project_undo = False
        self.undo_stack.indexChanged.connect(self._use_layout_undo)
        self.undo_stack.canUndoChanged.connect(lambda _: window.commands.refresh())
        self.undo_stack.canRedoChanged.connect(lambda _: window.commands.refresh())
        self.select_first()

    def select_first(self):
        """Pick the first graph when nothing is picked, so that Properties always has a graph to show."""
        graphs = self.graphs()
        if graphs and not self.selected:
            self.select([graphs[0].id])

    def edit_stack(self):
        return self.undo_stack

    def use_project_undo(self):
        self.project_undo = True
        self.main_window.commands.refresh()

    def _use_layout_undo(self, *_):
        self.project_undo = False
        self.main_window.commands.refresh()

    def sync_graphs(self):
        """Append the graphs the Overview has not seen yet. It changes the settings without an undo step."""
        s = self.board.settings
        seen = s.get("seen") if isinstance(s.get("seen"), list) else []
        new = [n.id for n in iter_nodes(self.project.root) if isinstance(n, Graph) and n.id not in seen]
        if new:
            s["graphs"] = graph_ids(s) + new
            s["seen"] = seen + new

    def refresh(self, *_):
        self.sync_graphs()
        super().refresh()


class OverviewPanel(QWidget):
    """Properties area of a board: the Layout panel on top, the Figure options panel (closed) under it, and the
    Properties of the selected graph below, and under them Copy graph format and Paste for that graph. The graph
    tab has those buttons in its page bar, which the Overview does not show."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Both fold panels keep their natural height: the Layout controls never scroll or get cut.
        self.layout_panel = kit.FoldPanel("Layout")
        self.layout_panel.body_layout.addWidget(editor.panel)
        outer.addWidget(self.layout_panel)
        self.options_panel = kit.FoldPanel("Figure options", open=False)
        self.options_panel.body_layout.addWidget(editor.panel.options)
        outer.addWidget(self.options_panel)

        self._stack = QStackedWidget()
        self._hint = QLabel("Select a graph to see its Properties")
        self._hint.setObjectName("EmptyHint")
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setWordWrap(True)
        self._stack.addWidget(self._hint)
        outer.addWidget(self._stack, 1)

        self.format_row = QFrame()
        self.format_row.setObjectName("FormatRow")
        self.format_row.setStyleSheet(
            f"QFrame#FormatRow {{ border: 0; border-top: 1px solid {theme.LINE}; background: {theme.WORK}; }}")
        row = QHBoxLayout(self.format_row)
        # The same left inset as the panel fields above, and the short label of the graph page bar so it fits.
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(6)
        row.addWidget(ElidedLabel("Copy format", color=theme.TEXT2, px=12, fill=True), 1)
        self.formats = FormatButtons()
        row.addWidget(self.formats)
        outer.addWidget(self.format_row)

        self._properties_open = True
        # Takes the room of the folded Properties, so the fold panels above stay at the top.
        self._fill = QWidget()
        self._fill.hide()
        outer.addWidget(self._fill, 1)

        editor.selection_changed.connect(self.update_graph)
        self.update_graph()

    def set_properties_open(self, open):
        """Fold or open what is under the PROPERTIES header: the graph Properties and the format row."""
        self._properties_open = open
        self._stack.setVisible(open)
        self._fill.setVisible(not open)
        self.update_graph()

    def update_graph(self, *_):
        """Show the Properties of the selected graph, or a hint when no graph is selected."""
        target = self.editor.graph_target()
        self.formats.editor = target
        self.format_row.setVisible(target is not None and self._properties_open)
        if target is None:
            self._stack.setCurrentWidget(self._hint)
            return
        self.formats.update_paste()
        panel = target.properties_widget()
        if self._stack.indexOf(panel) < 0:
            self._stack.addWidget(panel)
        panel.refresh()
        self._stack.setCurrentWidget(panel)


class BoardFullScreen(QDialog):
    """Read-only view of the board's arrangement with independent zoom and pan."""

    def __init__(self, editor):
        super().__init__(editor)
        self.setWindowTitle("Board - Full screen")
        self.setWindowModality(Qt.WindowModal)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.arrangement = editor.figure_layout()
        self.scenes = editor.scenes()
        self.bounds = figure.figure_bounds(self.arrangement)
        self.zoom = 1.0
        self.pan = QPointF()
        self.press = None
        self.dragging = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        controls = QHBoxLayout()
        controls.addStretch(1)
        for label, callback in (("Fit to screen", self.reset_view), ("Exit full screen", self.reject)):
            button = QPushButton(label)
            button.setFixedHeight(28)
            button.clicked.connect(callback)
            controls.addWidget(button)
        outer.addLayout(controls)
        outer.addStretch(1)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_0:
            self.reset_view()
            event.accept()
        else:
            super().keyPressEvent(event)

    def reset_view(self):
        self.zoom = 1.0
        self.pan = QPointF()
        self.update()

    def _scale(self):
        return self.zoom * min(self.width() / self.bounds.width(), self.height() / self.bounds.height())

    def _limit_pan(self):
        scale = self._scale()
        content = self.bounds.size() * scale
        width, height = content.width(), content.height()
        limit_x = (self.width() + width) / 2 - min(80, width, self.width())
        limit_y = (self.height() + height) / 2 - min(80, height, self.height())
        self.pan.setX(max(-limit_x, min(limit_x, self.pan.x())))
        self.pan.setY(max(-limit_y, min(limit_y, self.pan.y())))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(VIEW_BACKGROUND))
        scale = self._scale()
        origin = QRectF(self.rect()).center() + self.pan - self.bounds.center() * scale
        for placement in self.arrangement.placements:
            rect = self.arrangement.expanded(placement.cell)
            rect = QRectF(origin + rect.topLeft() * scale, rect.size() * scale)
            painter.fillRect(rect, QColor("#FFFFFF"))
        figure.draw_layout(painter, self.arrangement, self.scenes, scale, origin)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._limit_pan()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        zoom = min(8.0, max(0.5, self.zoom * 1.1 ** steps))
        anchor = event.position() - QRectF(self.rect()).center()
        self.pan = anchor - (anchor - self.pan) * (zoom / self.zoom)
        self.zoom = zoom
        self._limit_pan()
        self.update()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press = event.position()
            self.start_pan = QPointF(self.pan)
            event.accept()

    def mouseMoveEvent(self, event):
        if self.press is None:
            return
        delta = event.position() - self.press
        if self.dragging or delta.manhattanLength() > 5:
            self.dragging = True
            self.pan = self.start_pan + delta
            self._limit_pan()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press = None
            self.dragging = False


class BoardCanvas(QWidget):
    """Draws the cards and handles selection, handle drags, Free moves, pan, zoom and drops."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setMinimumSize(200, 150)
        self._geo = None
        self._scroll = [0.0, 0.0]
        self._hover = None
        self._press = None
        self._drag = None
        self._graph_drag = None

    def _graph_view(self, graph_id):
        get_target = getattr(self.editor, "graph_target", None)
        ed = get_target() if get_target is not None else None
        if ed is None or ed.graph.id != graph_id:
            return None
        geo = self.geometry_now()
        card = next((pl for pl in geo.layout.placements if pl.graph_id == graph_id), None)
        if card is None:
            return None
        ed.view.card_transform = (geo.scale * card.scale / st.PT_PER_MM, geo.to_view(card.origin))
        return ed.view

    def fit_graph(self):
        target = self.editor.graph_target()
        geo = self.geometry_now()
        card = next((p for p in geo.layout.placements if p.graph_id == target.graph.id), None)
        if card is None:
            return
        if self.editor.is_free():
            fit = min((self.width() - 2 * FREE_MARGIN_PX) / card.card.width(),
                      (self.height() - 2 * FREE_MARGIN_PX) / card.card.height())
            self.editor.zoom = min(max(fit / FREE_PX_PER_MM, ZOOM_RANGE[0]), ZOOM_RANGE[1])
            center = card.card.center() * self.editor.free_scale()
            self.editor.pan = [self.width() / 2 - center.x(), self.height() / 2 - center.y()]
            self.editor._view_moved()
        else:
            center = card.cell.center() * geo.scale
            if geo.scroll_x:
                self._scroll[0] = max(0, center.x() - self.width() / 2)
            if geo.scroll_y:
                self._scroll[1] = max(0, center.y() - (self.height() - TAB_H) / 2)
            self.invalidate()

    # Geometry

    def invalidate(self):
        self._geo = None
        self.update()

    def geometry_now(self):
        if self._geo is None:
            self._geo = self.editor.geometry(self.width(), self.height(), tuple(self._scroll))
        return self._geo

    def resizeEvent(self, event):
        self._geo = None
        super().resizeEvent(event)

    def area_rect(self, pl):
        """The view rect of a graph: its card in Free mode, otherwise its cell grown by half of the gap."""
        geo = self.geometry_now()
        if self.editor.is_free():
            return geo.rect_to_view(pl.card)
        return geo.rect_to_view(geo.layout.expanded(pl.cell))

    def note_rect(self, note):
        return self.geometry_now().rect_to_view(QRectF(note["x"], note["y"], note["w"], note["h"]))

    def number_rect(self, pl):
        area = self.area_rect(pl)
        # The panel letter is drawn at the top-left corner, so the number moves to the top-right.
        if self.editor.export_settings()["panel_letters"]:
            return QRectF(area.right() - NUMBER_PX, area.top(), NUMBER_PX, NUMBER_PX)
        return QRectF(area.left(), area.top(), NUMBER_PX, NUMBER_PX)

    def tab_rect(self, pl, name):
        area = self.area_rect(pl)
        width = QFontMetricsF(self.font()).horizontalAdvance(name) + 12 + TRASH_PX
        return QRectF(area.left(), area.top() - TAB_H, min(max(width, 70.0), 220.0), TAB_H)

    def trash_rect(self, tab):
        return QRectF(tab.right() - TRASH_PX, tab.top(), TRASH_PX, tab.height())

    def graph_name(self, graph_id):
        return next((g.name for g in self.editor.graphs() if g.id == graph_id), "")

    def resize_handles(self):
        """[(id, handle rect)] at the bottom-right corner of every selected card in Free mode."""
        if not self.editor.is_free():
            return []
        geo = self.geometry_now()
        rects = [(pl.graph_id, geo.rect_to_view(pl.card)) for pl in geo.layout.placements
                 if pl.graph_id in self.editor.selected]
        rects += [(n["id"], self.note_rect(n)) for n in self.editor.notes() if n["id"] in self.editor.selected_notes]
        return [(i, QRectF(r.right() - RESIZE_PX, r.bottom() - RESIZE_PX, RESIZE_PX, RESIZE_PX)) for i, r in rects]

    def card_origin_mm(self, item_id):
        """Top-left corner in mm of a graph card or memo card, or None."""
        for n in self.editor.notes():
            if n["id"] == item_id:
                return n["x"], n["y"]
        pl = next((p for p in self.geometry_now().layout.placements if p.graph_id == item_id), None)
        return None if pl is None else (pl.card.x(), pl.card.y())

    def hit(self, pos):
        """('resize', id), ('trash', id), ('tab', id), ('note', id), ('card', id) or None."""
        geo = self.geometry_now()
        for item_id, handle in self.resize_handles():
            if handle.contains(pos):
                return ("resize", item_id)
        if self._hover is not None:
            pl = next((p for p in geo.layout.placements if p.graph_id == self._hover), None)
            if pl is not None:
                tab = self.tab_rect(pl, self.graph_name(pl.graph_id))
                if self.trash_rect(tab).contains(pos):
                    return ("trash", pl.graph_id)
                if tab.contains(pos):
                    return ("tab", pl.graph_id)
        if self.editor.is_free():
            for note in reversed(self.editor.notes()):
                if self.note_rect(note).contains(pos):
                    return ("note", note["id"])
        for pl in geo.layout.placements:
            if self.number_rect(pl).contains(pos):
                return ("tab", pl.graph_id)
        for pl in reversed(geo.layout.placements):
            if self.area_rect(pl).contains(pos):
                return ("card", pl.graph_id)
        return None

    def slot_at(self, pos):
        """The cell index under pos, or None. Free boards have no cells."""
        geo = self.geometry_now()
        for j, _, _, rect in geo.layout.cells:
            if geo.rect_to_view(geo.layout.expanded(rect)).contains(pos):
                return j
        return None

    # Painting

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(VIEW_BACKGROUND))
        graphs = self.editor.graphs()
        free = self.editor.is_free()
        notes = self.editor.notes() if free else []
        if not graphs and not notes:
            p.setPen(QColor(theme.TEXT3))
            p.drawText(self.rect(), Qt.AlignCenter, "Drag graphs here from the Project panel.")
            return
        geo = self.geometry_now()
        lay, k = geo.layout, geo.scale
        p.setRenderHint(QPainter.Antialiasing, True)
        occupied = {pl.index for pl in lay.placements}
        for j, _, _, rect in lay.cells:
            view = geo.rect_to_view(lay.expanded(rect))
            if j in occupied:
                p.fillRect(view, QColor("#FFFFFF"))
            else:
                pen = QPen(QColor(theme.LINE2), 1, Qt.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawRect(geo.rect_to_view(rect))
        if free:
            for pl in lay.placements:
                p.fillRect(geo.rect_to_view(pl.card), QColor("#FFFFFF"))
        figure.draw_layout(p, lay, self.editor.scenes(), k, geo.origin, self.editor.export_settings()["panel_letters"])
        if free:
            for note in notes:
                self._paint_note(p, note, k)
        selected = set(self.editor.selected)
        for pl in lay.placements:
            if pl.graph_id in selected:
                view = self._graph_view(pl.graph_id)
                if view is not None:
                    scale, origin = view.page_transform()
                    p.save()
                    p.setClipRect(geo.rect_to_view(pl.card), Qt.IntersectClip)
                    p.translate(origin)
                    p.scale(scale, scale)
                    view._paint_overlay(p, view.editor.scene, scale)
                    p.restore()
                p.setPen(QPen(QColor(theme.ORANGE), 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(geo.rect_to_view(pl.card).adjusted(-1, -1, 1, 1))
        if self._drag is not None and self._drag["active"] and self._drag["kind"] == "handle":
            slot = self.slot_at(self._drag["pos"])
            if slot is not None:
                _, _, _, rect = lay.cells[slot]
                p.setPen(QPen(QColor(theme.ACCENT), 2, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(geo.rect_to_view(lay.expanded(rect)))
        for pl in lay.placements:
            self._paint_handle(p, pl, pl.graph_id in selected)
        p.setPen(QPen(QColor("#FFFFFF"), 1))
        p.setBrush(QColor(theme.ORANGE))
        for _, handle in self.resize_handles():
            p.drawRect(handle)
        p.end()

    def _paint_note(self, p, note, k):
        rect = self.note_rect(note)
        selected = note["id"] in self.editor.selected_notes
        p.setPen(QPen(QColor(theme.ORANGE if selected else theme.LINE2), 2 if selected else 1))
        p.setBrush(QColor(NOTE_FILL))
        p.drawRect(rect)
        font = QFont(p.font())
        font.setPixelSize(max(round(NOTE_TEXT_MM * k), 5))
        p.save()
        p.setFont(font)
        p.setPen(QColor(theme.INK))
        p.setClipRect(rect)
        p.drawText(rect.adjusted(6, 4, -6, -4), Qt.AlignTop | Qt.AlignLeft | Qt.TextWordWrap, note["text"])
        p.restore()

    def _paint_handle(self, p, pl, selected):
        color = QColor(theme.ORANGE if selected else theme.ACCENT)
        dragging = self._drag is not None and self._drag["active"] and self._drag["kind"] == "handle" \
            and self._drag["id"] == pl.graph_id
        if pl.graph_id == self._hover or dragging:
            name = self.graph_name(pl.graph_id)
            tab = self.tab_rect(pl, name)
            if dragging:
                tab.moveTo(self._drag["pos"].x() - 10, self._drag["pos"].y() - TAB_H / 2)
            p.setPen(QPen(color, 1))
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(tab, 4, 4)
            p.setPen(QColor(theme.INK))
            text = QRectF(tab.left() + 6, tab.top(), tab.width() - TRASH_PX - 8, tab.height())
            p.drawText(text, Qt.AlignVCenter | Qt.AlignLeft,
                       p.fontMetrics().elidedText(name, Qt.ElideRight, int(text.width())))
            theme.icon("Delete").paint(p, self.trash_rect(tab).adjusted(4, 4, -4, -4).toRect())
        else:
            square = self.number_rect(pl)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(square, 2, 2)
            badge_font = QFont(p.font())
            badge_font.setPixelSize(10)
            badge_font.setBold(True)
            p.save()
            p.setFont(badge_font)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(square, Qt.AlignCenter, str(pl.index + 1))
            p.restore()

    # Mouse and keys

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._graph_drag is not None:
            self._graph_drag.mouseMoveEvent(event)
            self.update()
            return
        press = self._press
        if press is not None and event.buttons() & (Qt.LeftButton | Qt.MiddleButton):
            if not press["active"] and (pos - press["start"]).manhattanLength() > DRAG_PX:
                press["active"] = True
            if press["active"]:
                snap = not bool(event.modifiers() & Qt.AltModifier)
                self._move_press(press, pos, snap=snap)
            return
        hit = self.hit(pos)
        self.setCursor(Qt.SizeFDiagCursor if hit and hit[0] == "resize" else Qt.ArrowCursor)
        hover = hit[1] if hit and hit[0] in ("tab", "card", "trash") else None
        if hover != self._hover:
            self._hover = hover
            self.update()

    def _move_rects(self, press):
        """(bounding view rect of the cards being dragged, view rects of all other cards) before the drag moves."""
        geo = self.geometry_now()
        moving, others = [], []
        for pl in geo.layout.placements:
            (moving if pl.graph_id in press["ids"] else others).append(geo.rect_to_view(pl.card))
        for n in self.editor.notes():
            (moving if n["id"] in press["notes"] else others).append(self.note_rect(n))
        union = moving[0] if moving else None
        for r in moving[1:]:
            union = union.united(r)
        return union, others

    def _snap_axis(self, d, moving, others, work, horizontal):
        """`d` moved onto the nearest edge of the workspace or of another card within FREE_SNAP_PX.
        Grid rounding applies only where no edge is near, so an edge hit is not pulled off by the grid."""
        if moving is None:
            return d
        if horizontal:
            mine = (moving.left() + d, moving.right() + d)
            targets = [work.left(), work.right()] + [v for r in others for v in (r.left(), r.right())]
        else:
            mine = (moving.top() + d, moving.bottom() + d)
            targets = [work.top(), work.bottom()] + [v for r in others for v in (r.top(), r.bottom())]
        best = None
        for m in mine:
            for t in targets:
                if abs(t - m) <= FREE_SNAP_PX and (best is None or abs(t - m) < abs(best)):
                    best = t - m
        if best is not None:
            return d + best
        return round(d / FREE_SNAP_PX) * FREE_SNAP_PX

    @staticmethod
    def _keep_inside(d, lo_edge, hi_edge, lo_limit, hi_limit):
        """`d` limited so the dragged cards stay inside the workspace. A part that is already outside may only
        move back in. The Free cascade also starts cards larger than the workspace; only for those the near
        edge is kept inside, with a strip left to grab, so they can still be dragged."""
        lo = min(lo_limit - lo_edge, 0.0)
        if hi_edge - lo_edge <= hi_limit - lo_limit:
            return min(max(d, lo), max(hi_limit - hi_edge, 0.0))
        return min(max(d, lo), max(hi_limit - GRAB_PX - lo_edge, 0.0))

    def _move_press(self, press, pos, snap=True):
        press["pos"] = pos
        kind = press["kind"]
        if kind == "pan":
            self.editor.pan = [press["pan0"][0] + pos.x() - press["start"].x(),
                               press["pan0"][1] + pos.y() - press["start"].y()]
            self.editor._view_moved()
            return
        if kind == "move":
            k = self.editor.free_scale()
            dx_px = pos.x() - press["start"].x()
            dy_px = pos.y() - press["start"].y()
            if "rects" not in press:
                press["rects"] = self._move_rects(press)
            moving, others = press["rects"]
            work = QRectF(0, 0, self.width(), self.height())
            if snap:
                dx_px = self._snap_axis(dx_px, moving, others, work, True)
                dy_px = self._snap_axis(dy_px, moving, others, work, False)
            if moving is not None:
                dx_px = self._keep_inside(dx_px, moving.left(), moving.right(), work.left(), work.right())
                dy_px = self._keep_inside(dy_px, moving.top(), moving.bottom(), work.top(), work.bottom())
            self.editor.preview_move = (set(press["ids"]), set(press["notes"]), dx_px / k, dy_px / k)
            self._geo = None
        elif kind == "resize":
            tl = press["topleft"]
            at = self.geometry_now().to_board(pos + press["grab"])
            w, h = at.x() - tl[0], at.y() - tl[1]
            # A graph card keeps its aspect, so the width alone decides its size.
            size = self.editor.card_size_for(press["id"], w, h if press["note"] else 1e9)
            if size is not None:
                self.editor.preview_resize = (press["id"], *size)
                self._geo = None
        else:
            self._drag = press
        self.update()

    def mousePressEvent(self, event):
        self.setFocus()
        pos = event.position()
        free = self.editor.is_free()
        if event.button() == Qt.MiddleButton and free:
            self._press = {"kind": "pan", "start": pos, "pos": pos, "active": False, "pan0": list(self.editor.pan)}
            return
        if event.button() != Qt.LeftButton:
            return
        hit = self.hit(pos)
        if hit is None:
            self.editor.select([])
            if free:
                self._press = {"kind": "pan", "start": pos, "pos": pos, "active": False,
                               "pan0": list(self.editor.pan)}
            return
        kind, gid = hit
        if kind == "resize":
            corner = dict(self.resize_handles())[gid].bottomRight()
            # The card follows the corner, not the pointer, so a grab off the corner does not jump.
            self._press = {"kind": "resize", "id": gid, "start": pos, "pos": pos, "active": False,
                           "topleft": self.card_origin_mm(gid), "note": gid in self.editor.selected_notes,
                           "grab": corner - pos}
            return
        if kind == "trash":
            graph = next((g for g in self.editor.graphs() if g.id == gid), None)
            if graph is not None:
                self._hover = None
                self.editor.remove_graph(graph)
            return
        if kind == "note":
            if gid not in self.editor.selected_notes:
                self.editor.select([], notes=[gid])
            self._press = {"kind": "move", "id": gid, "ids": [], "notes": [gid], "start": pos, "pos": pos,
                           "active": False, "additive": False}
            return
        additive = bool(event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        already_selected = gid in self.editor.selected
        if additive:
            self.editor.select([gid], additive=True)
        elif free and gid in self.editor.selected:
            pass
        elif gid not in self.editor.selected or len(self.editor.selected) > 1:
            self.editor.select([gid])
        if kind == "card" and not additive:
            view = self._graph_view(gid)
            if view is not None:
                ed = view.editor
                target = ed.scene.hit_test(view.to_page(pos))
                if not already_selected:
                    if target is not None:
                        ed.select(target)
                    else:
                        ed.deselect()
                elif not free or ed.tool != "pointer" or (target and target[0] == "annot"):
                    view.mousePressEvent(event)
                    if view._drag:
                        self._graph_drag = view
                    self.update()
                    return
                elif target is not None:
                    ed.select(target)
        if free:
            self._press = {"kind": "move", "id": gid, "ids": list(self.editor.selected) or [gid], "notes": [],
                           "start": pos, "pos": pos, "active": False, "additive": additive}
        elif kind == "tab":
            self._press = {"kind": "handle", "id": gid, "start": pos, "pos": pos, "active": False}

    def mouseReleaseEvent(self, event):
        if self._graph_drag is not None:
            view, self._graph_drag = self._graph_drag, None
            view.mouseReleaseEvent(event)
            self.update()
            return
        press, self._press, self._drag = self._press, None, None
        preview, self.editor.preview_move = self.editor.preview_move, None
        resized, self.editor.preview_resize = self.editor.preview_resize, None
        if press is not None and press["active"]:
            if press["kind"] == "resize":
                if resized is not None:
                    self.editor.resize_card(*resized)
            elif press["kind"] == "handle":
                self.drop_handle(press["id"], event.position())
            elif press["kind"] == "move" and preview is not None:
                self.editor.move_items(preview[0], preview[2], preview[3], preview[1])
        elif press is not None and press["kind"] == "move" and not press["additive"] and press["notes"] == [] \
                and len(self.editor.selected) > 1:
            self.editor.select([press["id"]])
        self._geo = None
        self.update()

    def drop_handle(self, graph_id, pos):
        """A handle dropped on a cell: the two graphs swap; on an empty cell the graph goes last."""
        slot = self.slot_at(pos)
        graphs = self.editor.graphs()
        moved = next((g for g in graphs if g.id == graph_id), None)
        if slot is None or moved is None:
            return False
        if slot < len(graphs):
            return graphs[slot] is not moved and self.editor.swap_graphs(moved, graphs[slot])
        return self.editor.add_graph(moved)

    def mouseDoubleClickEvent(self, event):
        hit = self.hit(event.position())
        if hit is None:
            return
        if hit[0] == "note":
            self.editor.edit_note_dialog(hit[1])
        elif hit[0] == "card":
            view = self._graph_view(hit[1])
            if view is not None:
                target = view.editor.scene.hit_test(view.to_page(event.position()))
                if target and target[0] == "annot" and view.editor.annotation(target[1]).get("type") == "text":
                    view.begin_text_edit(target[1], host=self)
                    return
            graph = next((g for g in self.editor.graphs() if g.id == hit[1]), None)
            if graph is not None:
                self.editor.main_window.open_item(graph)

    def leaveEvent(self, event):
        if self._press is None:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        view = self._graph_view(self.editor.selected[-1]) if self.editor.selected else None
        if view is not None and event.key() == Qt.Key_Escape:
            if self._graph_drag is not None:
                self._graph_drag._drag = None
                self._graph_drag = None
            view.editor.set_tool("pointer")
            self.update()
        elif view is not None and event.key() == Qt.Key_Delete and view.editor.target[0] == "annot":
            view.editor.delete_selected()
        elif event.key() == Qt.Key_Delete and (self.editor.selected or self.editor.selected_notes):
            self.editor.remove_selected()
        elif event.key() == Qt.Key_A and event.modifiers() & Qt.ControlModifier:
            self.editor.select_all()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.angleDelta().x()
        hit = self.hit(event.position())
        if hit is not None and hit[0] == "card" and not event.modifiers() & Qt.ControlModifier:
            view = self._graph_view(hit[1])
            if view is not None and view.editor.tool == "pan_scale":
                point = view.to_page(event.position())
                if view.editor.scene.frame.contains(point):
                    axis = "x" if event.modifiers() & Qt.ShiftModifier else "y"
                    view.editor.wheel_axis(axis, delta / 120, point)
                    return
        if self.editor.is_free():
            self.editor.set_zoom(self.editor.zoom * ZOOM_STEP ** (delta / 120), event.position())
            return
        geo = self.geometry_now()
        horizontal = geo.scroll_x and (not geo.scroll_y or event.modifiers() & Qt.ShiftModifier)
        if not (geo.scroll_x or geo.scroll_y):
            return
        axis = 0 if horizontal else 1
        self._scroll[axis] = max(self._scroll[axis] - delta, 0.0)
        self._geo = None
        self.update()

    # Drops from the Project tree

    def dragEnterEvent(self, event):
        if dragged_node_ids(event.mimeData()):
            event.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        graphs = self.editor.graphs_from_ids(dragged_node_ids(event.mimeData()))
        if not graphs:
            return
        if self.editor.is_free():
            at = self.geometry_now().to_board(event.position())
            self.editor.add_graphs(graphs, at=(at.x(), at.y()))
        else:
            slot = self.slot_at(event.position())
            index = slot if slot is not None and slot < len(self.editor.graphs()) else None
            self.editor.add_graphs(graphs, index)
        event.acceptProposedAction()


class BoardPanel(QWidget):
    """The Layout section: mode, columns and rows (Grid), offsets (Fit and Grid), Full screen, Copy, Export and the
    export format. The rarer Figure settings are in `options`, which the Properties area puts in its own panel.
    Memo cards, Duplicate, Save as board and zoom have toolbar and menu commands, so they have no button here."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self._loading = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        self.mode = kit.SegmentedButton([m.capitalize() for m in MODES], equal=True)
        self.mode.currentChanged.connect(lambda i: self._set(mode=MODES[i]))
        outer.addWidget(self.mode)

        self.cols = self._number(2, 1, figure.MAX_GRID, 0, lambda v: self._set(cols=int(v)))
        self.rows = self._number(2, 1, figure.MAX_GRID, 0, lambda v: self._set(rows=int(v)))
        self.grid_row = self._pair(kit.StackedField("Columns", self.cols), kit.StackedField("Rows", self.rows))
        outer.addWidget(self.grid_row)
        self.h_offset = self._number(5.0, 0, 1000, 1, lambda v: self._set(h_offset_mm=self._to_mm(v)), "mm")
        self.v_offset = self._number(5.0, 0, 1000, 1, lambda v: self._set(v_offset_mm=self._to_mm(v)), "mm")
        self.offset_row = self._pair(kit.StackedField("Horizontal offset", self.h_offset),
                                     kit.StackedField("Vertical offset", self.v_offset))
        outer.addWidget(self.offset_row)

        self.full_screen_button = kit.push_button("Full screen", height=28, tip="Show the graphs over the whole window")
        self.full_screen_button.clicked.connect(editor.show_full_screen)
        outer.addWidget(self.full_screen_button)

        self.copy_button = kit.CopyButton()
        self.copy_button.set_tip("Copy the arranged graphs as one picture")
        self.copy_button.clicked.connect(self.copy)
        self.export_button = kit.export_button("Export…")
        self.export_button.set_tip("Save the arranged graphs as one picture")
        self.export_button.clicked.connect(self.editor.export_dialog)
        export_row = QHBoxLayout()
        export_row.setContentsMargins(0, 0, 0, 0)
        export_row.setSpacing(8)
        export_row.addWidget(self.copy_button, 1)
        export_row.addWidget(self.export_button, 1)
        outer.addLayout(export_row)

        self.format = kit.SegmentedButton([f.upper() for f in figure.FIGURE_FORMATS], equal=True)
        self.format.currentChanged.connect(lambda i: self._set_export(format=figure.FIGURE_FORMATS[i]))
        outer.addWidget(self.format)
        self.dpi = self._number(300, 1, 2400, 0, lambda v: self._set_export(dpi=int(v)), "dpi", step=10)
        self.dpi.setInputChars(4)
        self.dpi_row = QWidget()
        dpi_layout = QHBoxLayout(self.dpi_row)
        dpi_layout.setContentsMargins(0, 0, 0, 0)
        dpi_layout.addWidget(self.dpi)
        dpi_layout.addStretch(1)
        outer.addWidget(self.dpi_row)
        self.vector_label = kit.Lbl("Vector, same page size")
        outer.addWidget(self.vector_label)
        self.size_label = kit.Lbl()
        self.size_label.setWordWrap(True)
        outer.addWidget(self.size_label)

        self.options = QWidget()
        options = QVBoxLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        options.setSpacing(8)
        self.width_preset = kit.Dropdown()
        for mm, text in WIDTH_PRESETS:
            self.width_preset.addItem(text, mm)
        self.width_preset.addItem("Custom", None)
        self.width_preset.activated.connect(self._pick_width)
        self.width_mm = self._number(90.0, 0, 10000, 1, lambda v: self._set_export(width_mm=self._to_mm(v)), "mm")
        self.width_mm.setToolTip("0 keeps the actual size of the graphs")
        self.letters = kit.CheckBox("Panel letters (a), (b), (c)")
        self.letters.toggled.connect(lambda on: self._set_export(panel_letters=bool(on)))
        self.only_selected = kit.CheckBox("Selected graphs only")
        self.only_selected.toggled.connect(lambda _: self._update_size())
        options.addWidget(kit.StackedField("Figure width", self.width_preset))
        options.addWidget(self.width_mm)
        options.addWidget(self.letters)
        options.addWidget(self.only_selected)
        self.load()

    def _number(self, value, lo, hi, decimals, on_change, unit="", step=1.0):
        field = kit.NumberField(value, unit=unit, minimum=lo, maximum=hi, step=step, decimals=decimals)
        field.valueChanged.connect(lambda v: None if self._loading else on_change(v))
        return field

    def _pair(self, left, right):
        row = QWidget()
        grid = QGridLayout(row)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.addWidget(left, 0, 0)
        grid.addWidget(right, 0, 1)
        return row

    def selected_only(self):
        return self.only_selected.isChecked()

    def _set(self, **values):
        if not self._loading:
            self.editor.set_layout(**values)

    def _set_export(self, **values):
        if not self._loading:
            self.editor.set_export(**values)
        self._update_size()

    def copy(self):
        if self.editor.copy_figure(selected_only=self.selected_only()):
            self.copy_button.show_copied()

    def paste(self):
        n = self.editor.paste_format()
        self.editor.main_window.status_message(
            f"Pasted the graph format on {n} graph{'s' if n != 1 else ''}" if n else "Nothing changed")

    # The board keeps its sizes in mm; the boxes and the size label show the unit of Settings.

    @property
    def _inch(self):
        return prefs.size_unit() == "inch"

    def _to_mm(self, value):
        return float(value) * (MM_PER_INCH if self._inch else 1.0)

    def _from_mm(self, mm):
        return mm / MM_PER_INCH if self._inch else mm

    def _show_unit(self):
        unit, decimals = ("in", 2) if self._inch else ("mm", 1)
        for field, limit in ((self.h_offset, 1000), (self.v_offset, 1000), (self.width_mm, 10000)):
            field.setUnit(unit)
            field.setDecimals(decimals)
            field.setRange(0, self._from_mm(limit))
            field.setStep(0.1 if self._inch else 1.0)
        for index in range(self.width_preset.count()):
            mm = self.width_preset.itemData(index)
            if mm:
                self.width_preset.setItemText(index, f"{mm / MM_PER_INCH:.2f} in" if self._inch else f"{mm:g} mm")

    def _pick_width(self, index):
        mm = self.width_preset.itemData(index)
        if mm is not None:
            self.width_mm.setValue(self._from_mm(mm))

    def _update_size(self):
        w, h = self.editor.figure_size(selected_only=self.selected_only())
        if not w:
            self.size_label.setText("No graphs")
            return
        text = f"{self._from_mm(w):.2f} × {self._from_mm(h):.2f} in" if self._inch else f"{w:.1f} × {h:.1f} mm"
        ex = self.editor.export_settings()
        if ex["format"] not in VECTOR_FORMATS:
            text += f" · {round(w / MM_PER_INCH * ex['dpi'])} × {round(h / MM_PER_INCH * ex['dpi'])} px"
        self.size_label.setText(text)

    def load(self):
        """Show the current settings. Columns and rows show in Grid only; offsets hide in Free, where cards have
        places of their own (the settings stay)."""
        editor = self.editor
        ls, ex = editor.layout_settings(), editor.export_settings()
        self._loading = True
        try:
            self._show_unit()
            self.mode.setCurrentIndex(MODES.index(ls["mode"]))
            self.cols.setValue(ls["cols"])
            self.rows.setValue(ls["rows"])
            self.h_offset.setValue(self._from_mm(ls["h_offset_mm"]))
            self.v_offset.setValue(self._from_mm(ls["v_offset_mm"]))
            self.grid_row.setVisible(ls["mode"] == "grid")
            self.offset_row.setVisible(ls["mode"] != "free")
            self.format.setCurrentIndex(figure.FIGURE_FORMATS.index(ex["format"]))
            self.dpi.setValue(ex["dpi"])
            vector = ex["format"] in VECTOR_FORMATS
            self.dpi_row.setVisible(not vector)
            self.vector_label.setVisible(vector)
            self.width_mm.setValue(self._from_mm(ex["width_mm"]))
            preset = self.width_preset.findData(ex["width_mm"])
            self.width_preset.setCurrentIndex(preset if preset >= 0 else self.width_preset.count() - 1)
            self.letters.setChecked(ex["panel_letters"])
            has_graphs = bool(editor.graphs())
            for b in (self.copy_button, self.export_button, self.full_screen_button):
                b.setEnabled(has_graphs)
            self._update_size()
        finally:
            self._loading = False


def _board_editor(window):
    editor = window.current_editor()
    return editor if isinstance(editor, BoardEditor) else None


def install(window):
    """Register the board editor, the board commands and their Plot > Board menu entries."""
    board_hub_for(window)
    window.register_editor("board", lambda item, win: BoardEditor(item, win))
    window.register_overview(lambda win: OverviewEditor(win))
    reg = window.commands.register

    def in_board():
        return _board_editor(window) is not None

    def in_board_tab():
        ed = _board_editor(window)
        return ed is not None and not ed.is_overview

    def has_graphs():
        ed = _board_editor(window)
        return ed is not None and bool(ed.graphs())

    def call(fn):
        def run():
            ed = _board_editor(window)
            if ed is not None:
                fn(ed)
        return run

    def paste_enabled():
        ed = _board_editor(window)
        return ed is not None and ed.can_paste_format()

    def has_selection():
        ed = _board_editor(window)
        return ed is not None and bool(ed.selected or ed.selected_notes)

    reg(Command("board.fit", "Fit layout", "Fit_to_Window", "", "Arrange all graphs to fill the board",
                call(lambda ed: ed.set_layout(mode="fit")), in_board))
    reg(Command("board.grid", "Grid layout", "Board", "", "Arrange the graphs on a grid of columns and rows",
                call(lambda ed: ed.set_layout(mode="grid")), in_board))
    def in_free():
        ed = _board_editor(window)
        return ed is not None and ed.is_free()

    reg(Command("board.free", "Free layout", "Board", "", "Place the graph cards anywhere on the board",
                call(lambda ed: ed.set_layout(mode="free")), in_board))
    reg(Command("board.zoom_in", "Zoom in", "Zoom", "", "Zoom in on the board",
                call(lambda ed: ed.zoom_in()), in_free))
    reg(Command("board.zoom_out", "Zoom out", "Zoom", "", "Zoom out of the board",
                call(lambda ed: ed.zoom_out()), in_free))
    reg(Command("board.zoom_fit", "Zoom to fit", "Rescale", "", "Show every card on the board",
                call(lambda ed: ed.zoom_fit()), in_free))
    reg(Command("board.add_note", "Add note", "Note", "", "Put a memo card on the board",
                call(lambda ed: ed.add_note()), in_board_tab))
    reg(Command("board.duplicate", "Duplicate board", "Duplicate", "", "Add a copy of this board to the project",
                call(lambda ed: ed.duplicate_board()), in_board_tab))
    reg(Command("board.save_as", "Save as board", "New_Board", "",
                "Add a board with the graphs shown here to the project",
                call(lambda ed: ed.save_as_board()), has_graphs))
    reg(Command("board.paste_format", "Paste Graph Format", "Paste", "",
                "Paste the copied graph format on the selected graphs",
                call(lambda ed: ed.panel.paste()), paste_enabled))
    reg(Command("board.remove", "Remove from board", "Delete", "", "Take the selected graphs off this board",
                call(lambda ed: ed.remove_selected()), has_selection))
    reg(Command("board.export_figure", "Export Figure", "Figure", "", "Export the board as one figure (PNG, TIF, JPG, PDF, SVG)",
                call(lambda ed: ed.export_dialog()), has_graphs))
    reg(Command("board.full_screen", "Full screen", "", "", "View the board in full screen",
                call(lambda ed: ed.show_full_screen()), has_graphs))

    sub = window.menu("Plot").addMenu("Board")
    for cid in ("board.save_as", "board.fit", "board.grid", "board.free", "board.zoom_in", "board.zoom_out",
                "board.zoom_fit", "board.add_note", "board.duplicate", "board.paste_format", "board.remove",
                "board.export_figure", "board.full_screen"):
        sub.addAction(window.commands.action(cid))
    save_as = window.add_to_toolbar("board.save_as", "board", before="graph.pointer")
    save_as.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    for cid in ("board.fit", "board.grid", "board.free", "board.zoom_in", "board.zoom_out",
                "board.zoom_fit", "board.add_note", "board.duplicate", "board.paste_format", "board.export_figure"):
        window.add_to_toolbar(cid, "board")

    def sync(*_):
        window.commands.refresh()

    def on_current(editor):
        if isinstance(editor, BoardEditor) and not getattr(editor, "_synced", False):
            editor.selection_changed.connect(sync)
            editor.changed.connect(sync)
            editor.view_changed.connect(sync)
            editor._synced = True
        if isinstance(editor, BoardEditor) and editor.is_overview:
            editor.select_first()
        window.set_tree_badges(editor.tree_badges() if isinstance(editor, BoardEditor) else None)

    window.current_editor_changed.connect(on_current)

