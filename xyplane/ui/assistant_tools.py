"""The tools of the Anthropic Assistant, run on the UI thread against the open project.

Tools.run(name, input) returns a JSON-safe dict and raises ToolError with a message for the model. Changes go
through the project undo stack, so the caller can group a whole request into one Undo step."""

import copy
import math
import re
from types import SimpleNamespace

from xyplane.model import ROLES, Board, Book, Folder, Graph, Note
from xyplane.plot import settings as st
from xyplane.plot.data import ColumnIndex
from xyplane.plot.scale import canon_scale, valid_range
from xyplane.ui import analysis, properties
from xyplane.ui.analysis_core import AnalysisError, Source, graph_source
from xyplane.ui.graph import push_settings
from xyplane.ui.mainwindow import iter_nodes
from xyplane.ui.sheet import SheetEditor

# Commands that open dialogs the model cannot answer, repeat what a tool does, or need arguments.
HIDDEN_PREFIXES = ("help.", "analysis.", "edit.", "window.")
HIDDEN = {"app.palette", "file.settings", "file.recovered", "graph.set_range", "plot.picker", "tree.rename"}
ACTS_ON = {"file": "the project", "tree": "the selected tree item", "view": "the window", "data": "a book tab",
           "doe": "a book tab", "plot": "the selected columns or the open graph", "graph": "a graph tab",
           "board": "a board tab"}
VALUE_LIMIT = 200
COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


class ToolError(Exception):
    pass


def _number(text, label, low=None, high=None):
    try:
        value = float(str(text).strip())
    except ValueError:
        raise ToolError(f"{label} must be a number.") from None
    if not math.isfinite(value) or (low is not None and value < low) or (high is not None and value > high):
        raise ToolError(f"{label} is out of range.")
    return value


def _flag(text, label):
    word = str(text).strip().lower()
    if word not in ("true", "false"):
        raise ToolError(f"{label} must be true or false.")
    return word == "true"


def _color(text, label):
    if not COLOR.fullmatch(str(text).strip()):
        raise ToolError(f"{label} must look like #RRGGBB.")
    return str(text).strip().upper()


def _family(text):
    if not str(text).strip():
        raise ToolError("Font family is empty.")
    return str(text).strip()


def _cell(value):
    return None if isinstance(value, float) and not math.isfinite(value) else value


class Tools:
    def __init__(self, window, send_values=lambda: False):
        self.window = window
        self.send_values = send_values

    # Lookup

    def project_items(self):
        """{id: object} of every folder, book, sheet, graph, board and note."""
        found = {}
        for node in iter_nodes(self.window.project.root):
            found[node.id] = node
            if isinstance(node, Book):
                found.update({s.id: s for s in node.sheets})
        return found

    def node(self, item_id, kinds=None):
        found = self.project_items().get(item_id)
        if found is None or (kinds and not isinstance(found, kinds)):
            raise ToolError(f"No such item: {item_id}. Use list_items to see the ids.")
        return found

    def graphs(self, ids):
        if not ids:
            raise ToolError("Give at least one graph id.")
        return [self.node(i, Graph) for i in dict.fromkeys(ids)]

    def kind_of(self, obj):
        for kind, cls in (("folder", Folder), ("book", Book), ("graph", Graph), ("board", Board), ("note", Note)):
            if isinstance(obj, cls):
                return kind
        return "sheet"

    def snapshot(self):
        return {i: o.name for i, o in self.project_items().items()}

    # Entry points

    def approval(self, name, args):
        """The question for the user when the call needs approval, else None."""
        if name == "run_command":
            command = self.command(args["command_id"])
            if not self.needs_approval(command.id):
                return None
            target = args["target_id"]
            where = f" on {self.node(target).name}" if target else ""
            if command.id == "tree.delete" and not target:
                names = [n.name for n in self.window._selected_tree_nodes()]
                where = " " + ", ".join(names) if names else ""
            return f"Assistant asks to run: {command.text}{where}"
        return None

    @staticmethod
    def needs_approval(command_id):
        return (command_id in {"file.save", "file.save_as", "file.new", "file.open", "file.exit"}
                or "delete" in command_id or "export" in command_id)

    def run(self, name, args):
        before = self.snapshot()
        result = getattr(self, "tool_" + name)(**args)
        after = self.snapshot()
        created = [{"id": i, "name": n} for i, n in after.items() if i not in before]
        removed = [n for i, n in before.items() if i not in after]
        if created:
            result["created"] = created
        if removed:
            result["removed"] = removed
        return result

    # Read tools

    def tool_list_items(self):
        items = []

        def walk(folder, parent):
            for node in folder.children:
                items.append({"id": node.id, "name": node.name, "kind": self.kind_of(node), "parent": parent})
                if isinstance(node, Folder):
                    walk(node, node.id)
                elif isinstance(node, Book):
                    items.extend({"id": s.id, "name": s.name, "kind": "sheet", "parent": node.id}
                                 for s in node.sheets)
        walk(self.window.project.root, None)
        editor = self.window.current_editor()
        shown = getattr(editor, "graph", None) or getattr(editor, "book", None)
        return {"items": items, "open_item": getattr(shown, "id", None)}

    def tool_describe_item(self, id):
        obj = self.node(id)
        kind = self.kind_of(obj)
        if kind == "sheet":
            return self.sheet_info(obj)
        if kind == "book":
            return {"id": obj.id, "name": obj.name, "kind": kind, "sheets": [self.sheet_info(s) for s in obj.sheets]}
        if kind == "graph":
            return self.graph_info(obj)
        if kind == "folder":
            return {"id": obj.id, "name": obj.name, "kind": kind, "children": [c.id for c in obj.children]}
        if kind == "board":
            return {"id": obj.id, "name": obj.name, "kind": kind}
        return {"id": obj.id, "name": obj.name, "kind": kind, "characters": len(obj.text)}

    def sheet_info(self, sheet):
        columns = []
        for c in sheet.columns:
            info = {"id": c.id, "name": c.name, "unit": c.unit, "role": c.role, "long_name": c.long_name,
                    "numeric": c.is_numeric, "rows": int(len(c.values))}
            if self.send_values():
                info["values"] = [_cell(v) for v in c.values[:VALUE_LIMIT].tolist()]
            columns.append(info)
        return {"id": sheet.id, "name": sheet.name, "kind": "sheet", "columns": columns}

    def graph_info(self, graph):
        eff = st.effective(graph.settings)
        layer = eff["layer"]
        index = ColumnIndex(self.window.project)
        series = []
        for n, s in enumerate(graph.settings.get("series", [])):
            if not isinstance(s, dict):
                continue
            style = st.series_style(s, n, all_series=eff["all_series"])
            x, y = index.by_id.get(s.get("x_id")), index.by_id.get(s.get("y_id"))
            series.append({"index": n, "name": s.get("name") or s.get("y"), "kind": st.canon_kind(s.get("kind")),
                           "x_column_id": x.id if x else None, "y_column_id": y.id if y else None,
                           "color": style["color"], "linewidth": style["linewidth"], "marker_size": style["markersize"],
                           "dash": style["dash"], "hidden": bool(s.get("hidden"))})
        axes = {a: {"range": layer.get(f"{a}_range") or "auto", "scale": layer.get(f"{a}_scale", "linear"),
                    "step": layer.get(f"{a}_step") or "auto", "title": layer.get(f"{a}_title", "")} for a in ("x", "y")}
        return {"id": graph.id, "name": graph.name, "kind": "graph", "series": series, "axes": axes,
                "fonts": {"family": eff["text"]["family"], "tick_pt": eff["text"]["tick_pt"],
                          "title_pt": eff["text"]["title_pt"], "color": eff["text"]["color"]},
                "frame_line_width": eff["frame"]["line_width"], "legend_show": eff["legend"]["show"]}

    def tool_list_commands(self):
        commands = []
        for c in self.window.commands:
            if c.id in HIDDEN or c.id.startswith(HIDDEN_PREFIXES):
                continue
            commands.append({"id": c.id, "description": c.tip or c.text, "acts_on": ACTS_ON.get(c.id.split(".")[0], ""),
                             "needs_approval": self.needs_approval(c.id), "enabled_now": c.is_enabled()})
        return {"commands": commands}

    def tool_list_analyses(self, query):
        words = query.lower().split()
        found = []
        for op in analysis.OPS.values():
            menu = " > ".join(m for m in op.menu if m)
            text = f"{op.id} {op.title} {menu}".lower()
            if not all(w in text for w in words):
                continue
            found.append({
                "id": op.id, "title": op.title, "menu": menu,
                "inputs": [{"key": i.key, "label": i.label, "kind": i.kind} for i in op.inputs],
                "params": [{"key": f.key, "label": f.label, "kind": f.kind, "default": f.default,
                            **({"choices": [c for c, _ in f.choices]} if f.choices else {})} for f in op.fields]})
        return {"analyses": found}

    # Action tools

    def command(self, command_id):
        if command_id in HIDDEN or command_id.startswith(HIDDEN_PREFIXES) or command_id not in self.window.commands:
            raise ToolError(f"Command {command_id} is not available. Use list_commands.")
        return self.window.commands.get(command_id)

    def focus(self, obj):
        """Open the item (or a book for a sheet) and select its tree row, so commands act on it."""
        window = self.window
        node = obj
        if not isinstance(obj, (Folder, Book, Graph, Board, Note)):
            node = next(b for b in iter_nodes(window.project.root) if isinstance(b, Book) and obj in b.sheets)
        if not isinstance(node, Folder):
            editor = window.open_item(node)
            if isinstance(editor, SheetEditor) and node is not obj:
                editor.tabs.setCurrentIndex(node.sheets.index(obj))
        row = window._tree_items.get(node.id)
        if row is not None:
            window._tree.clearSelection()
            window._tree.setCurrentItem(row)
            row.setSelected(True)

    def tool_run_command(self, command_id, target_id):
        command = self.command(command_id)
        if target_id:
            self.focus(self.node(target_id))
        if not command.is_enabled():
            raise ToolError(f"{command.text} is not available now. It may need another open item or selection.")
        if command.run() is False:
            raise ToolError(f"{command.text} did not run or was cancelled.")
        return {"ok": True, "command": command_id}

    def tool_run_analysis(self, op_id, target_id, inputs, params):
        op = analysis.OPS.get(op_id)
        if op is None:
            raise ToolError(f"Unknown analysis {op_id}. Use list_analyses.")
        index = ColumnIndex(self.window.project)
        specs = {i.key: i for i in op.inputs}
        chosen = {}
        for item in inputs:
            spec = specs.get(item["key"])
            if spec is None:
                raise ToolError(f"{op.title} has no input {item['key']}.")
            columns = []
            for cid in item["column_ids"]:
                if cid not in index.by_id:
                    raise ToolError(f"No such column: {cid}. Use describe_item on the sheet.")
                columns.append(index.by_id[cid])
            chosen[spec.key] = columns if spec.kind == "nums" else (columns[0] if columns else None)
        fields = {f.key: f for f in op.fields}
        values = {}
        for item in params:
            field = fields.get(item["key"])
            if field is None:
                raise ToolError(f"{op.title} has no parameter {item['key']}.")
            values[field.key] = self.parse_param(field, item["value"])
        source = self.analysis_source(op, target_id, chosen)
        try:
            outcome = analysis.execute(self.window, op_id, source, inputs=chosen, params=values)
        except (AnalysisError, ValueError) as error:
            raise ToolError(str(error)) from None
        result = {"ok": True, "analysis": op.title}
        if outcome.sheet is not None:
            result["sheet"] = {"id": outcome.sheet.id, "name": outcome.sheet.name}
        if outcome.plot is not None:
            result["graph"] = {"id": outcome.plot.id, "name": outcome.plot.name}
        return result

    @staticmethod
    def parse_param(field, text):
        if field.kind == "bool":
            return _flag(text, field.label)
        if field.kind == "multi":
            return [p.strip() for p in str(text).split(",") if p.strip()]
        if field.kind == "optfloat" and not str(text).strip():
            return None
        return text

    def analysis_source(self, op, target_id, chosen):
        if not target_id:
            if op.make is None:
                raise ToolError("Give the sheet, book or graph the analysis reads.")
            return None
        obj = self.node(target_id)
        if isinstance(obj, Graph):
            try:
                return graph_source(self.window.project, obj)
            except AnalysisError as error:
                raise ToolError(str(error)) from None
        if isinstance(obj, Book):
            if not obj.sheets:
                raise ToolError("The book has no sheets.")
            book, sheet = obj, obj.sheets[0]
        elif self.kind_of(obj) == "sheet":
            book, sheet = next((b, obj) for b in iter_nodes(self.window.project.root)
                               if isinstance(b, Book) and obj in b.sheets)
        else:
            raise ToolError("An analysis reads a sheet, a book or a graph.")
        picked = [c for v in chosen.values() for c in (v if isinstance(v, list) else [v]) if c is not None]
        return Source(book, sheet, picked or list(sheet.columns))

    def tool_copy_format(self, source_graph_id, scope):
        properties.copy_graph_format(SimpleNamespace(graph=self.node(source_graph_id, Graph)), scope)
        return {"ok": True, "copied_from": properties.clipboard.graph_source, "scope": scope}

    def tool_paste_format(self, target_graph_ids):
        targets = self.graphs(target_graph_ids)
        fmt = properties.clipboard.graph_format
        if fmt is None:
            raise ToolError("Nothing is copied. Call copy_format first.")
        changed, same = [], []
        for graph in targets:
            done = push_settings(self.window, graph, "Paste graph format",
                                 lambda s: st.apply_format(s, copy.deepcopy(fmt)))
            (changed if done else same).append(graph.name)
        return {"ok": True, "pasted": changed, "already_the_same": same}

    def tool_rescale(self, graph_ids, axes):
        names = {"both": ("x", "y"), "x": ("x",), "y": ("y",)}[axes]
        done = []
        for graph in self.graphs(graph_ids):
            layers = graph.settings.get("layers")
            count = max(len(layers) if isinstance(layers, list) else 0, 1)

            # Same edit as GraphEditor.rescale, which needs an open tab.
            def fn(s, count=count):
                for n in range(count):
                    for a in names:
                        for k in ("range", "step"):
                            st.set_path(s, ("layers", n, f"{a}_{k}"), st.DELETE)
            push_settings(self.window, graph, "Rescale", fn)
            done.append(graph.name)
        return {"ok": True, "rescaled": done}

    def tool_set_property(self, target_id, property, series_index, value):
        obj = self.node_or_column(target_id)
        if property == "item_name":
            if isinstance(obj, tuple) or self.kind_of(obj) == "sheet":
                raise ToolError("item_name works on folders, books, graphs, boards and notes.")
            if not self.window.rename_item(obj, value):
                raise ToolError("The name is empty or unchanged.")
            return {"ok": True}
        if property.startswith("column_"):
            return self.set_column(obj, property[7:], value)
        if not isinstance(obj, Graph):
            raise ToolError(f"{property} needs a graph id.")
        fn = self.graph_edit(obj, property, series_index, value)
        if not push_settings(self.window, obj, f"Set {property.replace('_', ' ')}", fn):
            return {"ok": True, "note": "The value was already set."}
        return {"ok": True}

    def node_or_column(self, target_id):
        column = ColumnIndex(self.window.project).by_id.get(target_id)
        return (column, ) if column is not None else self.node(target_id)

    def set_column(self, obj, attr, value):
        if not isinstance(obj, tuple):
            raise ToolError("Column properties need a column id.")
        column = obj[0]
        book, sheet = ColumnIndex(self.window.project).owner[column.id]
        if attr == "role" and value not in ROLES:
            raise ToolError(f"role must be one of {', '.join(ROLES)}.")
        editor = self.window.open_item(book)
        position = book.sheets.index(sheet)
        if editor.sheet_index != position:
            editor.tabs.setCurrentIndex(position)
        if not editor.set_column_attr(sheet.columns.index(column), attr, value):
            raise ToolError("The column was not changed. Names must be unique and not empty.")
        return {"ok": True}

    def graph_edit(self, graph, prop, series_index, value):
        axis = prop[:1] if prop[:2] in ("x_", "y_") else None
        if axis:
            key = prop[2:]
            if key == "range":
                parts = [p for p in str(value).split(",")]
                if len(parts) != 2:
                    raise ToolError("Range must be \"min,max\".")
                low, high = _number(parts[0], "min"), _number(parts[1], "max")
                scale = graph.settings.get("layers", [{}])[0].get(f"{axis}_scale", "linear") \
                    if graph.settings.get("layers") else "linear"
                if not valid_range((low, high), canon_scale(scale)):
                    raise ToolError("The range is not valid for the axis scale.")
                return lambda s: (st.set_path(s, ("layers", 0, f"{axis}_range"), [low, high]),
                                  st.set_path(s, ("layers", 0, f"{axis}_step"), st.DELETE))
            if key == "scale":
                if value not in ("linear", "log10"):
                    raise ToolError("Scale must be linear or log10.")
                return lambda s: st.set_path(s, ("layers", 0, f"{axis}_scale"), value)
            if key == "step":
                step = _number(value, "Step", 0)
                if step <= 0:
                    raise ToolError("Step must be above 0.")
                return lambda s: st.set_path(s, ("layers", 0, f"{axis}_step"), step)
            return lambda s: st.set_path(s, ("layers", 0, f"{axis}_title"), str(value))
        simple = {"title_font_pt": (("text", "title_pt"), lambda v: _number(v, "Size", 1, 200)),
                  "tick_font_pt": (("text", "tick_pt"), lambda v: _number(v, "Size", 1, 200)),
                  "font_family": (("text", "family"), _family),
                  "text_color": (("text", "color"), lambda v: _color(v, "Color")),
                  "frame_line_width": (("frame", "line_width"), lambda v: _number(v, "Width", 0, 20)),
                  "legend_show": (("legend", "show"), lambda v: _flag(v, "legend_show"))}
        if prop in simple:
            path, parse = simple[prop]
            parsed = parse(value)
            return lambda s: st.set_path(s, path, parsed)
        if prop.startswith("series_"):
            series = graph.settings.get("series", [])
            if not 0 <= series_index < len(series) or not isinstance(series[series_index], dict):
                raise ToolError("Give series_index from describe_item.")
            if prop == "series_kind":
                if value not in st.KINDS:
                    raise ToolError(f"Kind must be one of {', '.join(st.KINDS)}.")
                return lambda s: st.set_path(s, ("series", series_index, "kind"), value)
            if prop == "series_dash" and value not in st.SERIES_DASHES:
                raise ToolError(f"Dash must be one of {', '.join(st.SERIES_DASHES)}.")
            parsed = {"series_color": lambda: _color(value, "Color"),
                      "series_linewidth": lambda: _number(value, "Width", 0, 20),
                      "series_marker_size": lambda: _number(value, "Size", 0, 100),
                      "series_dash": lambda: value}[prop]()
            style = {"series_color": "color", "series_linewidth": "linewidth", "series_marker_size": "markersize",
                     "series_dash": "dash"}[prop]
            return lambda s: st.set_path(s, ("series", series_index, "style", style), parsed)
        raise ToolError(f"{prop} does not apply to a graph.")
