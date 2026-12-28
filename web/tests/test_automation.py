"""The page's script interface on the real window: what a tool that drives the tab can call."""

import pytest
from PySide6.QtWidgets import QDialog

from xyweb import automation

DATA = {"name": "Tensile", "columns": {"Strain": [0, 0.1, 0.2, 0.3], "Stress": [0, 210, 320, 365]},
        "units": {"Stress": "MPa"}}


@pytest.fixture
def window(themed, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from xyplane.app import build_window
    window = build_window(autostart_mcp=False)
    window.resize(1280, 800)
    window.show()
    themed.pump()
    yield window
    themed.gui.script_call = None


def call(tool, /, **arguments):
    return automation.call(tool, arguments)


def graph_node(window, graph_id):
    from xyplane.ui.mainwindow import iter_nodes
    return next(n for n in iter_nodes(window.project.root) if n.id == graph_id)


def test_help_lists_the_tools_with_their_arguments(window):
    described = call("help")
    tools = {tool["name"]: tool for tool in described["tools"]}
    assert set(tools) == set(automation.TOOLS)
    assert tools["make_graph"]["arguments"] == [
        "book", "y?", "x?", "kind?", "name?", "sheet?", "z?", "label?", "yerr?", "options?"]
    assert all(tool["description"] for tool in tools.values())


def test_add_data_is_one_undo_step_and_opens_the_book(window, themed):
    before = window.undo_stack.index()
    book_id = call("add_data", **DATA)["book"]
    themed.pump()
    summary = call("project_summary")
    book = next(b for b in summary["books"] if b["id"] == book_id)
    assert book["name"] == "Tensile"
    assert book["sheets"][0]["columns"] == [
        {"name": "Strain", "unit": "", "role": "X", "length": 4},
        {"name": "Stress", "unit": "MPa", "role": "Y", "length": 4}]
    assert summary["current"]["active_book"] == "Tensile"
    assert summary["unsaved_changes"] is True
    assert window.undo_stack.index() == before + 1
    window.undo_stack.undo()
    assert all(b["id"] != book_id for b in call("project_summary")["books"])


def test_make_graph_plots_next_to_the_book_and_undo_takes_it_back(window, themed):
    call("add_data", **DATA)
    before = window.undo_stack.index()
    graph_id = call("make_graph", book="Tensile", x="Strain", y="Stress", kind="scatter")["graph"]
    themed.pump()
    summary = call("project_summary")
    graph = next(g for g in summary["graphs"] if g["id"] == graph_id)
    assert [(s["x"], s["y"], s["kind"]) for s in graph["series"]] == [("Strain", "Stress", "scatter")]
    assert summary["current"]["graph"] == graph["name"]
    assert any(n.name == "Tensile" for n in window.folder_of(graph_node(window, graph_id)).children)
    assert window.undo_stack.index() == before + 1
    window.undo_stack.undo()
    assert call("project_summary")["graphs"] == []


def test_set_axis_and_set_title_change_the_graph_as_undo_steps(window, themed):
    call("add_data", **DATA)
    graph_id = call("make_graph", book="Tensile", y="Stress")["graph"]
    graph = graph_node(window, graph_id)
    assert call("set_axis", graph=graph_id, axis="y", minimum=0, maximum=400, title="Stress (MPa)") == {"status": "ok"}
    layer = graph.settings["layers"][0]
    assert layer["y_range"] == [0.0, 400.0] and layer["y_title"] == "Stress (MPa)"
    assert call("set_title", graph=graph.name, text="Tensile test") == {"status": "ok"}
    assert [a["text"] for a in graph.settings["annotations"] if a.get("name") == "Title"] == ["Tensile test"]
    window.undo_stack.undo()
    assert "annotations" not in graph.settings
    window.undo_stack.undo()
    assert "y_range" not in graph.settings.get("layers", [{}])[0]


def test_kinds_format_and_analyses_work_on_the_open_window(window, themed):
    call("add_data", name="Map", columns={"X": [0, 1, 2, 0, 1, 2], "Y": [0, 0, 0, 1, 1, 1], "H": [1, 2, 3, 2, 3, 5]},
         roles={"H": "Z"})
    drawn = call("make_graph", book="Map", x="X", y="Y", z="H", kind="contour")["graph"]
    assert call("get_format", graph=drawn)["kind"] == "contour"
    call("add_data", **DATA)
    graph_id = call("make_graph", book="Tensile", x="Strain", y="Stress", kind="scatter")["graph"]
    before = window.undo_stack.index()
    changes = {"series": {"0": {"color": "#C0392B", "size_by": "Stress"}}}
    assert call("set_format", graph=graph_id, changes=changes) == {"status": "ok"}
    assert window.undo_stack.index() == before + 1
    assert graph_node(window, graph_id).settings["series"][0]["style"]["color"] == "#C0392B"
    assert "color must be a color" in call("set_format", graph=graph_id,
                                           changes={"series": {"0": {"color": "x"}}})["error"]
    detail, = call("list_analyses", query="fit.linear")
    assert [i["key"] for i in detail["inputs"]] == ["x", "y"]
    result = call("run_analysis", analysis="fit.linear", item=graph_id)
    assert result["analysis"] == "Linear Fit 1" and "table" not in result
    assert result["graph"] in [g["id"] for g in call("project_summary")["graphs"]]
    window.undo_stack.undo()
    assert result["graph"] not in [g["id"] for g in call("project_summary")["graphs"]]
    fitted = call("run_analysis", analysis="fit.poly", item="Tensile", inputs={"x": "Strain", "y": "Stress"})
    before = window.undo_stack.index()
    again = call("run_analysis", analysis="fit.poly", item="Tensile", params={"order": 1}, update=fitted["analysis"])
    assert again["sheet"] == fitted["sheet"] and window.undo_stack.index() == before + 1
    assert "has no input 'q'" in call("run_analysis", analysis="fit.poly", item="Tensile", inputs={"q": "x"})["error"]
    assert window.undo_stack.index() == before + 1


def test_a_wrong_call_says_what_to_fix_and_changes_nothing(window):
    call("add_data", **DATA)
    graph_id = call("make_graph", book="Tensile", y="Stress")["graph"]
    before = window.undo_stack.index()
    assert "Unknown tool 'draw'" in call("draw")["error"]
    assert "Wrong arguments for 'make_graph'" in call("make_graph", y="Stress")["error"]
    assert "y must name" in call("make_graph", book="Tensile")["error"]
    assert "No book 'Missing'" in call("make_graph", book="Missing", y="Stress")["error"]
    assert "No column 'Force'" in call("make_graph", book="Tensile", y="Force")["error"]
    assert "Invalid range" in call("set_axis", graph=graph_id, axis="y", minimum=5, maximum=1)["error"]
    assert window.undo_stack.index() == before
    assert "y_range" not in graph_node(window, graph_id).settings.get("layers", [{}])[0]


def test_nothing_changes_while_a_dialog_is_open(window, themed):
    dialog = QDialog(window)
    dialog.setModal(True)
    dialog.show()
    themed.pump()
    assert call("add_data", **DATA) == {"status": "busy"}
    assert call("plot_kinds")
    dialog.close()
    themed.pump()
    assert "book" in call("add_data", **DATA)


def test_commands_run_in_the_current_graph(window, themed):
    call("add_data", **DATA)
    graph_id = call("make_graph", book="Tensile", y="Stress")["graph"]
    themed.pump()
    listed = {c["command"]: c for c in call("list_commands")["commands"]}
    assert listed["graph.set_range"]["enabled"] and not listed["graph.set_range"]["requires_approval"]
    done = call("run_commands", commands=[{"command": "graph.set_range", "axis": "x", "minimum": 0, "maximum": 1}])
    assert done == {"status": "completed", "results": [{"command": "graph.set_range", "status": "completed"}]}
    assert graph_node(window, graph_id).settings["layers"][0]["x_range"] == [0.0, 1.0]


def test_a_command_that_writes_waits_for_the_approval_card(window, themed):
    from xyplane.ui.assistant import Assistant
    call("add_data", **DATA)
    asked = call("run_commands", commands=[{"command": "file.save_as"}])
    assert asked["status"] == "approval_required"
    chat = window.findChild(Assistant)
    assert chat.pending is not None and chat.mcp is None
    assert call("approval_status", ticket=asked["ticket"])["status"] == "approval_required"
    assert call("add_data", **DATA) == {"status": "busy"}
    chat.decline()
    assert call("approval_status", ticket=asked["ticket"]) == {"status": "cancelled"}


def test_the_page_gets_the_answer_after_the_batch_that_shows_the_change(window, themed):
    themed.gui.script_call = automation.call
    del themed.host.messages[:]
    themed.send({"e": "api", "id": 7, "name": "add_data", "args": DATA})
    kinds = [m["t"] for m in themed.host.messages]
    answer = next(m for m in themed.host.messages if m["t"] == "api")
    assert answer["id"] == 7 and "book" in answer["result"]
    assert "ui" in kinds[:kinds.index("api")]
