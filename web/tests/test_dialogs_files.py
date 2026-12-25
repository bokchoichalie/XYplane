"""The file bridge between the page and the application's paths."""

import os

import pytest

from PySide6 import _filebridge as fb
from PySide6._widget import GUI


@pytest.fixture
def bridge(session):
    fb.reset()
    yield session.host
    fb.reset()


def test_filter_parsing():
    groups = fb.parse_filter("Text data (*.csv *.txt *.tsv *.dat);;All files (*)")
    assert groups[0][1] == ["*.csv", "*.txt", "*.tsv", "*.dat"]
    assert fb.accept_list(groups) == []
    assert fb.accept_list(fb.parse_filter("Excel workbook (*.xlsx *.xlsm)")) == [".xlsx", ".xlsm"]
    assert fb.accept_list(fb.parse_filter("CSV (*.csv);;Tab-separated (*.tsv)")) == [".csv", ".tsv"]
    assert fb.accept_list(fb.parse_filter("Anything (*.*)")) == []
    assert fb.accept_list(fb.parse_filter("")) == []


def test_sanitize():
    assert fb.sanitize("a/b\\c:d?.csv") == "c_d_.csv"
    assert fb.sanitize("..") == "file"
    assert fb.sanitize("  x .txt ") == "x .txt"


def test_open_reads_back(bridge):
    host = bridge
    seen = {}
    host.reply_for["open-file"] = lambda msg: seen.update(msg) or [host.register_file("my:data.csv", b"a,b\n1,2\n")]
    paths, selected = fb.open_files("Import", "Text data (*.csv *.txt);;All files (*)", "", False)
    assert seen["accept"] == []
    assert seen["multiple"] is False and seen["title"] == "Import"
    assert len(paths) == 1
    assert open(paths[0], "rb").read() == b"a,b\n1,2\n"
    assert os.path.basename(paths[0]) == "my_data.csv"
    assert selected == "Text data (*.csv *.txt)"
    assert paths[0] in fb.known_paths()


def test_open_cancel_and_accept(bridge):
    bridge.reply_for["open-file"] = []
    assert fb.open_files("Open", "XYplane project (*.xyp)") == ([], "")
    seen = {}
    bridge.reply_for["open-file"] = lambda msg: seen.update(msg) or []
    fb.open_files("Open", "XYplane project (*.xyp)")
    assert seen["accept"] == [".xyp"]


def test_open_multiple_gets_separate_folders(bridge):
    host = bridge
    host.reply_for["open-file"] = [host.register_file("a.txt", b"1"), host.register_file("a.txt", b"2")]
    paths, _ = fb.open_files("Open", "", "", True)
    assert len(paths) == 2 and paths[0] != paths[1]
    assert [open(p, "rb").read() for p in paths] == [b"1", b"2"]


def test_save_to_download(session):
    host = session.host
    fb.reset()
    seen = {}
    host.reply_for["save-file"] = lambda msg: seen.update(msg) or {"name": "fig", "handle": 0}
    path, selected = fb.save_file("Export graph", "Graph1.png", "PNG image (*.png)")
    assert seen["name"] == "Graph1.png" and seen["accept"] == [".png"] and seen["mime"] == "image/png"
    assert os.path.basename(path) == "fig.png"
    session.pump()
    assert not [c for c in host.commands if c.get("c") == "download"]
    with open(path, "wb") as fh:
        fh.write(b"PNGDATA")
    session.pump()
    downloads = [c for c in host.commands if c.get("c") == "download"]
    assert len(downloads) == 1
    assert downloads[0]["bytes"] == b"PNGDATA" and downloads[0]["name"] == "fig.png"
    session.pump()
    assert len([c for c in host.commands if c.get("c") == "download"]) == 1
    with open(path, "wb") as fh:
        fh.write(b"PNGDATA2")
    session.pump()
    downloads = [c for c in host.commands if c.get("c") == "download"]
    assert len(downloads) == 2 and downloads[1]["bytes"] == b"PNGDATA2"
    fb.reset()


def test_save_to_handle_then_again(session):
    host = session.host
    fb.reset()
    host.reply_for["save-file"] = {"name": "p.xyp", "handle": 7}
    path, _ = fb.save_file("Save project as", "p", "XYplane project (*.xyp)")
    with open(path, "wb") as fh:
        fh.write(b"one")
    session.pump()
    assert host.writes == [(7, b"one")]
    with open(path, "wb") as fh:
        fh.write(b"two!")
    session.pump()
    assert host.writes[-1] == (7, b"two!")
    assert not [c for c in host.commands if c.get("c") == "download"]
    fb.reset()


def test_handle_error_falls_back_to_download(session):
    host = session.host
    fb.reset()
    host.reply_for["save-file"] = {"name": "p.xyp", "handle": 3}
    host.reply_for["write-handle"] = "permission denied"
    path, _ = fb.save_file("Save", "p.xyp", "XYplane project (*.xyp)")
    with open(path, "wb") as fh:
        fh.write(b"x")
    session.pump()
    assert [c["bytes"] for c in host.commands if c.get("c") == "download"] == [b"x"]
    fb.reset()


def test_save_name_rules(session):
    host = session.host
    fb.reset()
    seen = []
    host.reply_for["save-file"] = lambda msg: seen.append(msg) or None
    assert fb.save_file("Save", "D:/work/", "CSV (*.csv);;Tab-separated (*.tsv)") == ("", "")
    assert seen[-1]["name"] == "untitled.csv"
    fb.save_file("Save", "D:/work/Book1", "CSV (*.csv)")
    assert seen[-1]["name"] == "Book1.csv"
    fb.save_file("Save", "/x/Book1.tsv", "CSV (*.csv);;Tab-separated (*.tsv)", "Tab-separated (*.tsv)")
    assert seen[-1]["name"] == "Book1.tsv" and seen[-1]["accept"] == [".tsv"]
    host.reply_for["save-file"] = {"name": "noext", "handle": 0}
    path, _ = fb.save_file("Save", "", "CSV (*.csv)")
    assert path.endswith("noext.csv")
    fb.reset()


def test_import_file_and_hook_is_single(session):
    fb.reset()
    entry = session.host.register_file("drop.xlsx", b"zip", handle=5)
    path = fb.import_file(entry)
    assert open(path, "rb").read() == b"zip"
    fb.install()
    assert GUI.idle_hooks.count(fb._idle) == 1
    with open(path, "wb") as fh:
        fh.write(b"zip2")
    assert fb.deliver(path) is True
    assert session.host.writes[-1] == (5, b"zip2")
    assert fb.deliver(path) is False
    assert fb.deliver(path, force=True) is True
    fb.forget(path)
    assert fb.deliver(path, force=True) is False
    fb.reset()


def test_status_bar_names_a_bridged_file_without_its_private_folder(session):
    from PySide6.QtWidgets import QMainWindow
    fb.reset()
    session.host.reply_for["save-file"] = {"name": "Graph 1", "handle": 0}
    path, _ = fb.save_file("Export graph", "Graph 1.png", "PNG image (*.png)")
    window = QMainWindow()
    window.show()
    session.pump()
    window.statusBar().showMessage(f"Exported {path}", 5000)
    assert window.statusBar().currentMessage() == "Exported Graph 1.png"
    window.statusBar().showMessage("Opened /somewhere/else.csv")
    assert window.statusBar().currentMessage() == "Opened /somewhere/else.csv"
    fb.reset()