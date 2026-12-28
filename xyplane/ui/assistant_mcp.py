"""Opt-in Streamable HTTP access to the Assistant's commands."""

import asyncio
import socket
from concurrent.futures import Future
from secrets import compare_digest, token_urlsafe
from threading import Thread
from typing import Any

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QPushButton,
)

from xyplane import mcp_address, prefs


class MCPServer:
    def __init__(self, chat):
        # Imported here because the window also opens in the Claude skill, which does not have these packages.
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations
        from starlette.responses import Response
        from uvicorn import Config, Server
        from uvicorn.protocols.http.h11_impl import H11Protocol

        self.token = token_urlsafe(32)
        self.approvals = {}
        self.chat = chat
        mcp = FastMCP("XYplane", stateless_http=True, json_response=True)

        @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
        async def list_commands() -> dict[str, Any]:
            """List Assistant command IDs, availability and approval requirements."""
            return await self.request("list_commands")

        @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
        async def project_summary() -> dict[str, Any]:
            """Read the open project's context. Column values require opt-in in XYplane."""
            return await self.request("project_summary")

        @mcp.tool()
        async def run_commands(commands: list[dict]) -> dict[str, Any]:
            """Run commands in the active XYplane context as one Undo step.

            Each object needs a command ID in 'command'. For graph.set_range also pass
            'axis' (x or y), 'minimum' and 'maximum'. analysis.elastic_modulus and
            analysis.offset_yield take an optional X range as 'minimum' and 'maximum'; without
            it they open the form. Request approval actions separately
            and poll approval_status with the returned ticket.
            """
            return await self.request("run_commands", commands)

        @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
        async def approval_status(ticket: str) -> dict[str, Any]:
            """Check the outcome of a command awaiting approval in XYplane."""
            return await self.request("approval_status", ticket)

        app = mcp.streamable_http_app()
        listener = socket.socket()
        try:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            self.host = f"127.0.0.1:{listener.getsockname()[1]}"
            self.url = f"http://{self.host}/mcp"

            async def authenticated(scope, receive, send):
                if scope["type"] == "http":
                    headers = scope["headers"]
                    hosts = [value for key, value in headers if key == b"host"]
                    if hosts != [self.host.encode()] or any(key == b"origin" for key, _ in headers):
                        await Response(status_code=403)(scope, receive, send)
                        return
                    tokens = [value for key, value in headers if key == b"authorization"]
                    if len(tokens) != 1 or not compare_digest(tokens[0], f"Bearer {self.token}".encode()):
                        await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
                        return
                await app(scope, receive, send)

            config = Config(authenticated, http=H11Protocol, ws="none", lifespan="on", proxy_headers=False,
                            access_log=False, log_config=None, timeout_graceful_shutdown=1)
            self.server = Server(config)
            self.worker = Thread(target=self.serve, args=(listener,), daemon=True)
            self.worker.start()
        except BaseException:
            listener.close()
            raise
        # The window that started first keeps the address file, so one window's stop does not hide the other.
        self.published = mcp_address.publish(self.url, self.token)

    def serve(self, listener):
        with listener:
            asyncio.run(self.server.serve(sockets=[listener]))

    def stop(self):
        self.server.should_exit = True
        mcp_address.clear_address()

    async def request(self, action, argument=None):
        result = Future()
        try:
            self.chat.mcp_request.emit((self, action, argument, result))
            return await asyncio.wait_for(asyncio.wrap_future(result), 30)
        except TimeoutError:
            return {"status": "timeout"}
        except RuntimeError:
            return {"status": "stopped"}

    def record(self, ticket, result):
        self.approvals[ticket] = result
        if len(self.approvals) > 32:
            del self.approvals[next(iter(self.approvals))]


class MCPSettings(QDialog):
    def __init__(self, chat):
        super().__init__(chat.window)
        self.chat = chat
        self.setWindowTitle("External MCP")
        self.setMinimumWidth(390)
        form = QFormLayout(self)
        self.status = QLabel()
        self.url = QLineEdit()
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.url.setReadOnly(True)
        self.token.setReadOnly(True)
        self.copy_token = QPushButton("Copy token")
        self.copy_token.clicked.connect(self.copy)
        self.share_values = QCheckBox("Share data values with MCP clients")
        self.share_values.setChecked(chat.mcp_values)
        self.share_values.toggled.connect(self.set_share_values)
        self.autostart = QCheckBox("Start the MCP server when XYplane starts")
        self.autostart.setChecked(prefs.mcp_autostart())
        self.autostart.toggled.connect(prefs.set_mcp_autostart)
        self.toggle = QPushButton()
        self.toggle.clicked.connect(self.toggle_server)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        for label, field in (("URL", self.url), ("Bearer token", self.token)):
            form.addRow(label, field)
        for field in (self.copy_token, self.share_values, self.autostart, self.status, self.toggle, buttons):
            form.addRow(field)
        self.refresh()

    def refresh(self):
        server = self.chat.mcp
        self.url.setText(server.url if server else "")
        self.token.setText(server.token if server else "")
        self.copy_token.setEnabled(server is not None)
        if not server:
            self.status.setText("Stopped.")
        elif server.published:
            self.status.setText("Listening on this computer.")
        else:
            self.status.setText("Another XYplane window is serving MCP clients.")
        self.toggle.setText("Stop server" if server else "Start server")

    @Slot()
    def toggle_server(self):
        if self.chat.mcp:
            self.chat.stop_mcp()
        else:
            try:
                self.chat.mcp = MCPServer(self.chat)
            except OSError:
                self.status.setText("Could not start the MCP server.")
                return
        self.refresh()

    @Slot(bool)
    def set_share_values(self, enabled):
        self.chat.mcp_values = enabled

    @Slot()
    def copy(self):
        QApplication.clipboard().setText(self.token.text())
