"""What xyweb.patches puts in place of the desktop outside the application's windows."""

import io
import sys
import threading
import zipfile

import pytest
from PySide6.QtCore import QProcess, QUrl
from PySide6.QtGui import QDesktopServices

from xyweb import patches


@pytest.fixture
def session(session):
    """The session with the browser's bridges, which are taken out again for the other tests."""
    modules = dict(sys.modules)
    thread = {name: getattr(threading.Thread, name) for name in ("start", "join", "is_alive")}
    qt = ((QProcess, "startDetached", QProcess.__dict__["startDetached"]),
          (QDesktopServices, "openUrl", QDesktopServices.__dict__["openUrl"]))
    patches.install(force=True)
    yield session
    for owner, name, value in qt:
        setattr(owner, name, value)
    for name, value in thread.items():
        setattr(threading.Thread, name, value)
    for name in set(sys.modules) - set(modules):
        del sys.modules[name]
    sys.modules.update(modules)


def commands(session, name):
    found = []
    for message in session.host.messages:
        if message.get("t") == "ui":
            found += [c for c in message.get("cmds", ()) if c.get("c") == name]
    return found


def test_another_process_is_another_tab(session):
    assert QProcess.startDetached("xyplane", ["--new"], ".") == (True, 0)
    session.pump()
    assert len(commands(session, "new-window")) == 1


def test_a_local_folder_is_offered_as_a_zip(session, tmp_path):
    (tmp_path / "logs" / "old").mkdir(parents=True)
    (tmp_path / "logs" / "crash-1.log").write_text("one", encoding="utf-8")
    (tmp_path / "logs" / "old" / "crash-0.log").write_text("zero", encoding="utf-8")
    assert QDesktopServices.openUrl(QUrl.fromLocalFile(str(tmp_path / "logs")))
    sent = commands(session, "download")
    assert [c["name"] for c in sent] == ["xyplane-logs.zip"]
    with zipfile.ZipFile(io.BytesIO(sent[0]["bytes"])) as archive:
        assert sorted(archive.namelist()) == ["crash-1.log", "old/crash-0.log"]
        assert archive.read("old/crash-0.log") == b"zero"


def test_a_web_address_still_opens_in_a_tab(session):
    assert QDesktopServices.openUrl(QUrl("https://example.org/"))
    session.pump()
    assert [c["url"] for c in commands(session, "open-url")] == ["https://example.org/"]


def test_the_menu_bar_leads_back_to_the_homepage(themed, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    from PySide6.QtWidgets import QMenuBar
    from xyplane.app import build_window
    from xyplane.ui.mainwindow import MainWindow
    monkeypatch.setattr(MainWindow, "_build_menus", MainWindow._build_menus)
    patches.add_homepage_item()
    window = build_window(autostart_mcp=False)
    window.resize(1280, 800)
    window.show()
    themed.pump()
    bar = window.menuWidget().findChild(QMenuBar)
    assert [a.text() for a in bar.actions()][-2:] == ["Help", "Go to homepage"]
    center = bar.mapToGlobal(bar.actionGeometry(bar.actions()[-1]).center())
    themed.click(center.x(), center.y())
    themed.pump()
    assert [c["url"] for c in commands(themed, "open-url")] == [patches.HOMEPAGE_URL]
