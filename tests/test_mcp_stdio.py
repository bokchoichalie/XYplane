import asyncio
import base64
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from xyplane import mcp_address, mcp_stdio
from xyplane.ui.assistant_mcp import MCPServer

PNG = b"\x89PNG\r\n\x1a\n"
DATA = {"Strain": [0, 0.1, 0.2, 0.3], "Stress": [0, 210, 320, 360]}


@asynccontextmanager
async def server_session(home, address):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "XYPLANE_MCP_HOME": str(home),
           "XYPLANE_MCP_ADDRESS": str(address)}
    params = StdioServerParameters(command=sys.executable, args=["-m", "xyplane", "--mcp"], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


def run(home, address, work):
    async def go():
        async with server_session(home, address) as session:
            return await work(session)
    return asyncio.run(asyncio.wait_for(go(), 120))


def text_of(result):
    return " ".join(getattr(part, "text", "") for part in result.content)


def test_flow_from_data_to_image_and_files(tmp_path):
    home = tmp_path / "docs"
    address = tmp_path / "none.json"

    async def work(s):
        names = {t.name for t in (await s.list_tools()).tools}
        assert {"plot_kinds", "new_project", "open_project", "project_summary", "add_data", "import_data",
                "make_graph", "set_axis", "set_title", "show_graph", "export_graph", "save_project",
                "open_in_app", "app_status", "app_list_commands", "app_project_summary", "app_run_commands",
                "app_approval_status"} <= names
        kinds = (await s.call_tool("plot_kinds", {})).structuredContent["result"]
        assert any(k["kind"] == "line" for k in kinds)
        book = (await s.call_tool("add_data", {"name": "Tensile", "columns": DATA,
                                               "units": {"Stress": "MPa"}})).structuredContent
        graph = (await s.call_tool("make_graph", {"book": book["book"], "x": "Strain", "y": "Stress"})
                 ).structuredContent["graph"]
        await s.call_tool("set_axis", {"graph": graph, "axis": "y", "minimum": 0, "maximum": 400,
                                       "title": "Stress (MPa)"})
        await s.call_tool("set_title", {"graph": graph, "text": "Tensile test"})
        shown = await s.call_tool("show_graph", {"graph": graph})
        assert not shown.isError
        image = shown.content[0]
        assert image.type == "image" and image.mimeType == "image/png"
        data = base64.b64decode(image.data)
        assert data.startswith(PNG) and len(data) <= 1_000_000

        summary = (await s.call_tool("project_summary", {})).structuredContent
        assert summary["unsaved_changes"] is True and len(summary["graphs"]) == 1

        saved = (await s.call_tool("save_project", {"path": "sub/tensile"})).structuredContent["path"]
        again = await s.call_tool("save_project", {"path": "sub/tensile.xyp"})
        assert again.isError is False  # the project's own file may be saved again
        other = await s.call_tool("new_project", {})
        assert not other.isError
        clash = await s.call_tool("add_data", {"name": "B", "columns": DATA})
        assert not clash.isError
        refused = await s.call_tool("save_project", {"path": "sub/tensile.xyp"})
        assert refused.isError and "overwrite" in text_of(refused)
        denied = await s.call_tool("new_project", {})
        assert denied.isError and "unsaved" in text_of(denied)

        exported = (await s.call_tool("export_graph", {"graph": "Graph 1", "path": "x.png"}))
        assert exported.isError  # this project has no graph
        reopened = await s.call_tool("open_project", {"path": "sub/tensile.xyp", "discard": True})
        assert not reopened.isError
        out = (await s.call_tool("export_graph", {"graph": graph, "path": "plot.png", "dpi": 80})
               ).structuredContent["path"]
        again = await s.call_tool("export_graph", {"graph": graph, "path": "plot.png"})
        assert again.isError and "overwrite" in text_of(again)
        return saved, out

    saved, out = run(home, address, work)
    assert saved == str((home / "sub" / "tensile.xyp").resolve())
    assert (home / "sub" / "tensile.xyp").is_file()
    assert out == str((home / "plot.png").resolve())
    assert (home / "plot.png").read_bytes().startswith(PNG)


def test_bad_input_is_a_tool_error_and_app_is_not_running(tmp_path):
    async def work(s):
        await s.call_tool("add_data", {"name": "T", "columns": DATA})
        bad = await s.call_tool("make_graph", {"book": "T", "x": "Strain", "y": "Nope"})
        assert bad.isError and "Nope" in text_of(bad)
        status = (await s.call_tool("app_status", {})).structuredContent
        assert status["running"] is False and "not running" in status["message"]
        listed = await s.call_tool("app_list_commands", {})
        assert listed.isError and "not running" in text_of(listed)
        wide = await s.call_tool("show_graph", {"graph": "x", "dpi": 5000})
        assert wide.isError

    run(tmp_path / "docs", tmp_path / "none.json", work)


def test_relative_paths_stay_inside_the_documents_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("XYPLANE_MCP_HOME", str(tmp_path / "docs"))
    path = mcp_stdio.resolve_path("a/b.xyp")
    assert path == (tmp_path / "docs" / "a" / "b.xyp").resolve() and path.parent.is_dir()
    with pytest.raises(Exception, match="inside"):
        mcp_stdio.resolve_path("../escape.xyp")


def call_in_process(workspace, name, arguments):
    server = mcp_stdio.build_server(workspace)
    return asyncio.run(server.call_tool(name, arguments))


def test_tools_reach_every_part_of_the_project(tmp_path, monkeypatch):
    """The chat tools pass their arguments on as the background mode names them."""
    monkeypatch.setenv("XYPLANE_MCP_HOME", str(tmp_path))
    ws = mcp_stdio.Workspace()

    def call(tool, **arguments):
        result = call_in_process(ws, tool, arguments)
        content, structured = result if isinstance(result, tuple) else (result, None)
        return structured if structured is not None else content

    try:
        call("add_data", name="T", columns={"x": [1, 2, 3, 4, 5, 6], "y": [2.1, 3.9, 6.2, 8.0, 9.8, 12.1],
                                            "e": [0.1] * 6, "z": [1, 4, 2, 5, 3, 6]}, roles={"e": "YErr", "z": "Z"})
        call("make_graph", book="T", x="x", y="y", kind="scatter", yerr="e", name="G", options={"marker": "circle"})
        call("make_graph", book="T", y="y", kind="histogram", name="H", options={"bins": 3})
        call("add_series", graph="G", book="T", y="z", kind="line")
        call("set_format", graph="G", changes={"series": {"0": {"color": "#C0392B"}}, "axes": {"x": {"step": 1}}})
        look = call("get_format", graph="G")
        assert look["series"][0]["color"] == "#C0392B" and look["axes"]["x"]["step"] == 1
        named = call("annotate", graph="G", kind="text", x=2, y=8, values={"text": "Note"})["annotation"]
        call("set_format", graph="G", changes={"annotations": {named: None}})
        call("copy_format", source="G", targets=["H"])

        assert any(a["id"] == "fit.linear" for a in call("list_analyses")["result"])
        fit = call("run_analysis", analysis="fit.linear", item="G", series="0")
        assert fit["table"] and fit["graph"]
        again = call("run_analysis", analysis="fit.linear", item="T", inputs={"x": "x", "y": "z"}, place="sheet",
                     sheet_name="Line")
        assert again["sheet"] == "Line"
        call("delete_analysis", item="T", name=again["analysis"])
        with pytest.raises(Exception, match="Unknown analysis"):
            call("run_analysis", analysis="fit.none", item="T")

        call("set_column", book="T", column="double", formula="y * 2", unit="MPa")
        assert call("read_data", book="T", columns="double", count=1)["columns"][0]["values"] == [4.2]
        call("edit_rows", book="T", insert_at=0)
        call("edit_rows", book="T", delete=[0])
        call("delete_columns", book="T", columns=["double"])
        call("add_sheet", book="T", columns={"p": [1]}, name="More")
        call("rename_item", item="T", name="Extra", sheet="More")
        call("delete_item", item="T", sheet="Extra")
        design = call("run_analysis", analysis="doe.full", params={"factors": 2})["book"]
        call("change_design", book=design, center_points=1, randomize=True, seed=1)

        board = call("make_board", graphs=["G", "H"], columns=2, width_mm=90, letters=True)["board"]
        call("set_board", board=board, gap_mm=1)
        assert base64.b64decode(call("show_graph", graph=board, dpi=40)[0].data).startswith(PNG)
        note = call("write_note", text="One")["note"]
        call("write_note", text="Two", note=note)
        assert call("read_note", note=note)["text"] == "Two"
        folder = call("add_folder", name="Old")["folder"]
        call("move_item", item=note, folder=folder)
        call("duplicate_item", item="G", name="G2")
        call("delete_item", item="G2")
        assert Path(call("export_data", book="T", path="t.csv")["path"]).is_file()
        assert Path(call("export_graph", graph=board, path="b.png", dpi=40, transparent=True)["path"]).is_file()
        back = call("import_data", path="t.csv", name="Back", header=2)["book"]
        assert back in [b["id"] for b in call("project_summary")["books"]]
    finally:
        ws.close()


def test_open_in_app_builds_a_detached_command_without_the_offscreen_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("XYPLANE_MCP_HOME", str(tmp_path))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    launched = []
    monkeypatch.setattr(mcp_stdio, "_launch_detached", lambda command, env: launched.append((command, env)))
    ws = mcp_stdio.Workspace(own_env=["QT_QPA_PLATFORM"])
    try:
        call_in_process(ws, "add_data", {"name": "T", "columns": DATA})
        with pytest.raises(Exception, match="Save the project first"):
            call_in_process(ws, "open_in_app", {})
        call_in_process(ws, "save_project", {"path": "p.xyp"})
        call_in_process(ws, "open_in_app", {})
        command, env = launched[0]
        assert command == [sys.executable, "-m", "xyplane", str((tmp_path / "p.xyp").resolve())]
        assert "QT_QPA_PLATFORM" not in env
        assert ws.session is None  # the file lock is free for the window
    finally:
        ws.close()


def test_open_in_app_gives_the_user_platform_back(tmp_path, monkeypatch):
    monkeypatch.setenv("XYPLANE_MCP_HOME", str(tmp_path))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    launched = []
    monkeypatch.setattr(mcp_stdio, "_launch_detached", lambda command, env: launched.append(env))
    ws = mcp_stdio.Workspace(user_env={"QT_QPA_PLATFORM": "windows", "QT_QPA_FONTDIR": None})
    try:
        call_in_process(ws, "add_data", {"name": "T", "columns": DATA})
        call_in_process(ws, "save_project", {"path": "p.xyp"})
        call_in_process(ws, "open_in_app", {})
        assert launched[0]["QT_QPA_PLATFORM"] == "windows"
    finally:
        ws.close()


def test_mcp_without_a_console_logs_a_hint_and_exits_2(tmp_path, monkeypatch):
    from xyplane import app, crashlog

    monkeypatch.setattr(crashlog, "logs_dir", lambda: tmp_path / "logs")
    monkeypatch.setattr(sys, "argv", ["XYplane.exe", "--mcp"])
    monkeypatch.setattr(sys, "stdin", None)
    assert app.main() == 2
    assert "xyplane-cli.exe" in (tmp_path / "logs" / "cli.log").read_text(encoding="utf-8")


def test_app_tools_reach_a_running_server_without_leaking_the_token(tmp_path, monkeypatch):
    monkeypatch.setenv("XYPLANE_MCP_ADDRESS", str(tmp_path / "mcp.json"))

    def answer(payload):
        _server, action, argument, result = payload
        result.set_result({"status": "ok", "action": action, "argument": argument})

    app = MCPServer(SimpleNamespace(mcp_request=SimpleNamespace(emit=answer)))
    ws = mcp_stdio.Workspace()
    try:
        assert mcp_address.read_address()["token"] == app.token
        status = call_in_process(ws, "app_status", {})
        assert app.token not in json.dumps(status, default=str) and app.url in json.dumps(status, default=str)
        summary = call_in_process(ws, "app_project_summary", {})
        assert "project_summary" in json.dumps(summary, default=str)
        approval = call_in_process(ws, "app_approval_status", {"ticket": "t1"})
        assert "t1" in json.dumps(approval, default=str)
    finally:
        app.stop()
        app.worker.join(timeout=5)
        ws.close()


def test_documents_folder_follows_the_system_documents_location(tmp_path, monkeypatch):
    from PySide6.QtCore import QStandardPaths

    from xyplane import mcp_stdio

    monkeypatch.delenv(mcp_stdio.HOME_ENV, raising=False)
    moved = tmp_path / "Synced" / "Documents"
    monkeypatch.setattr(QStandardPaths, "writableLocation", staticmethod(lambda location: str(moved)))
    assert mcp_stdio.documents_dir() == moved / "XYplane"
