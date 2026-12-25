"""Tests for CLI startup file handling and GitHub Releases update checking."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox

from xyplane import app as app_mod, prefs, updater, xypfile
from xyplane.model import Book, Folder, Project
from xyplane.ui.mainwindow import iter_nodes


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_startup_file_arg_skips_flags():
    assert app_mod.startup_file_arg(["XYplane.exe"]) is None
    assert app_mod.startup_file_arg(["XYplane.exe", "--flag", "-v", ""]) is None
    assert app_mod.startup_file_arg(["XYplane.exe", "--debug", "D:/data/demo.xyp", "other.xyp"]) == Path(
        "D:/data/demo.xyp"
    )


def test_file_opened_in_finder_waits_for_the_window():
    # The process has one QApplication, so the program's own class needs a process of its own.
    code = """
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QFileOpenEvent
from xyplane.app import Application
app = Application(["XYplane"])
send = lambda name: QCoreApplication.sendEvent(app, QFileOpenEvent(name))
opened = []
send("/tmp/first.xyp"); send("/tmp/second.xyp")
assert app.take_waiting_file() == "/tmp/second.xyp" and app.take_waiting_file() is None
app.open_files_with(opened.append)
send("/tmp/third.xyp")
assert opened == [], "a dialog would open inside the system's callback"
app.processEvents()
assert opened == ["/tmp/third.xyp"], opened
"""
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], check=True, timeout=60)


def test_open_startup_arg_xyp_missing_csv_and_unsupported(qapp, tmp_path, monkeypatch):
    window = app_mod.build_window()
    errors = []
    monkeypatch.setattr(window, "show_error", lambda text, details="": errors.append((text, details)))

    # 1. Valid .xyp file
    proj = Project(Folder("Project", [Book("CliBook")]))
    xyp_path = tmp_path / "cli_project.xyp"
    xypfile.save(proj, xyp_path)
    assert app_mod.open_startup_arg(window, ["XYplane.exe", str(xyp_path)]) is True
    assert window.project_path == xyp_path
    assert any(isinstance(n, Book) and n.name == "CliBook" for n in iter_nodes(window.project.root))
    assert str(xyp_path.resolve()) in prefs.recent_files()

    # 2. Missing .xyp file triggers error and returns False without crashing
    missing = tmp_path / "missing.xyp"
    assert app_mod.open_startup_arg(window, ["XYplane.exe", str(missing)]) is False
    assert errors and "missing.xyp" in errors[-1][0]

    # 3. Supported .csv file imports cleanly into the project
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("x,y\n1,2\n3,4\n", encoding="utf-8")
    assert app_mod.open_startup_arg(window, ["XYplane.exe", str(csv_path)]) is True
    assert any(isinstance(n, Book) and n.name == "sample" for n in iter_nodes(window.project.root))

    # 4. Unsupported extension shows error and returns False
    bad_path = tmp_path / "notes.unknownext"
    bad_path.write_text("hi", encoding="utf-8")
    assert app_mod.open_startup_arg(window, ["XYplane.exe", str(bad_path)]) is False
    assert "Unsupported file type." in errors[-1][1]

    window.setWindowModified(False)
    window.close()


def test_updater_version_parsing_and_comparison():
    assert updater.parse_version("0.1.0") == (0, 1, 0)
    assert updater.parse_version("v0.2.1-beta") == (0, 2, 1)
    assert updater.parse_version("bad") == (0,)

    assert updater.is_newer("0.2.0", "0.1.0")
    assert updater.is_newer("v0.1.1", "0.1.0")
    assert updater.is_newer("0.1.0.1", "0.1.0")
    assert not updater.is_newer("0.1.0", "0.1.0")
    assert not updater.is_newer("0.0.9", "0.1.0")


def test_check_latest_version_outcomes(monkeypatch):
    monkeypatch.setattr(
        updater,
        "fetch_latest_release",
        lambda timeout=8.0: {"tag_name": "v0.2.0", "html_url": "https://github.com/bokchoichalie/XYplane/releases/tag/v0.2.0"},
    )
    res = updater.check_latest_version("0.1.0")
    assert res.status == "update_available"
    assert res.latest_version == "0.2.0"
    assert res.release_url == "https://github.com/bokchoichalie/XYplane/releases/tag/v0.2.0"

    monkeypatch.setattr(
        updater,
        "fetch_latest_release",
        lambda timeout=8.0: {"tag_name": "v0.1.0", "html_url": "https://github.com/bokchoichalie/XYplane/releases/tag/v0.1.0"},
    )
    res_same = updater.check_latest_version("0.1.0")
    assert res_same.status == "up_to_date"
    assert res_same.latest_version == "0.1.0"

    monkeypatch.setattr(updater, "fetch_latest_release", lambda timeout=8.0: {"html_url": "https://example.org"})
    res_missing = updater.check_latest_version("0.1.0")
    assert res_missing.status == "error"
    assert "missing" in res_missing.error.lower()

    for bad in ("https://example.org/releases/v0.2.0", "http://github.com/bokchoichalie/XYplane/releases/tag/v0.2.0",
                "https://github.com/bokchoichalie/XYplane/releases/../../other/repo",
                "https://github.com/bokchoichalie/XYplane/releases/%2e%2e/x",
                "https://github.com.evil.org/bokchoichalie/XYplane/releases",
                "https://github.com/bokchoichalie/XYplane/releasesX"):
        monkeypatch.setattr(
            updater, "fetch_latest_release", lambda timeout=8.0, bad=bad: {"tag_name": "v0.2.0", "html_url": bad}
        )
        assert updater.check_latest_version("0.1.0").release_url == updater.RELEASES_PAGE_URL

    def _fail(timeout=8.0):
        raise OSError("network down")

    monkeypatch.setattr(updater, "fetch_latest_release", _fail)
    res_err = updater.check_latest_version("0.1.0")
    assert res_err.status == "error"
    assert "network down" in res_err.error


def test_mainwindow_update_check_dialogs(qapp, monkeypatch):
    window = app_mod.build_window()
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)

    def _click_label(label):
        def _exec(box):
            box._test_clicked = next(b for b in box.buttons() if b.text() == label)
            return 0
        return _exec

    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: self._test_clicked)

    # 1. update_available -> Download opens release_url; Close does not
    avail = updater.UpdateCheckResult("update_available", "0.1.0", "0.2.0", "https://example.org/v0.2.0")
    monkeypatch.setattr(QMessageBox, "exec", _click_label("Download"))
    window._on_update_check_finished(avail)
    assert opened == [QUrl("https://example.org/v0.2.0")]

    opened.clear()
    monkeypatch.setattr(QMessageBox, "exec", _click_label("Close"))
    window._on_update_check_finished(avail)
    assert opened == []

    # 2. up_to_date -> info box shown without opening URL
    infos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: infos.append(args) or QMessageBox.Ok)
    window._on_update_check_finished(updater.UpdateCheckResult("up_to_date", "0.1.0", "0.1.0"))
    assert len(infos) == 1 and "up to date" in infos[0][2].lower()
    assert opened == []

    # 3. error -> Open Releases Page opens RELEASES_PAGE_URL; Close does not
    err = updater.UpdateCheckResult("error", "0.1.0", error="offline")
    monkeypatch.setattr(QMessageBox, "exec", _click_label("Open Releases Page"))
    window._on_update_check_finished(err)
    assert opened == [QUrl(updater.RELEASES_PAGE_URL)]

    opened.clear()
    monkeypatch.setattr(QMessageBox, "exec", _click_label("Close"))
    window._on_update_check_finished(err)
    assert opened == []

    window.setWindowModified(False)
    window.close()
