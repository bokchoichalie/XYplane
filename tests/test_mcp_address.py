import json
import os
import subprocess
import sys
import time

import pytest
from PySide6.QtCore import QSettings

from xyplane import mcp_address, prefs


@pytest.fixture
def path(tmp_path, monkeypatch):
    target = tmp_path / "config" / "mcp.json"
    monkeypatch.setattr(mcp_address, "address_path", lambda: target)
    return target


def test_write_then_read_round_trip(path):
    mcp_address.publish("http://127.0.0.1:1/mcp", "secret")
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "url": "http://127.0.0.1:1/mcp", "token": "secret", "pid": os.getpid()}
    assert mcp_address.read_address() == {"url": "http://127.0.0.1:1/mcp", "token": "secret", "pid": os.getpid()}
    assert [p.name for p in path.parent.iterdir()] == ["mcp.json"]


def test_read_returns_none_without_a_usable_file(path):
    assert mcp_address.read_address() is None
    path.parent.mkdir(parents=True)
    path.write_text("not json", encoding="utf-8")
    assert mcp_address.read_address() is None
    path.write_text(json.dumps({"url": "u", "pid": os.getpid()}), encoding="utf-8")
    assert mcp_address.read_address() is None


def test_read_returns_none_for_a_dead_pid(path, monkeypatch):
    mcp_address.publish("u", "t")
    monkeypatch.setattr(mcp_address, "_pid_alive", lambda pid: False)
    assert mcp_address.read_address() is None


def test_clear_removes_only_its_own_file(path):
    mcp_address.publish("u", "t")
    mcp_address.clear_address()
    assert not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"url": "u", "token": "t", "pid": os.getpid() + 1}), encoding="utf-8")
    mcp_address.clear_address()
    assert path.exists()
    path.unlink()
    mcp_address.clear_address()


def test_publish_yields_to_a_live_foreign_pid(path, monkeypatch):
    assert mcp_address.publish("u", "t")
    assert mcp_address.publish("u2", "t2")
    path.write_text(json.dumps({"url": "other", "token": "x", "pid": os.getpid() + 1}), encoding="utf-8")
    monkeypatch.setattr(mcp_address, "_pid_alive", lambda pid: True)
    assert not mcp_address.publish("u", "t")
    assert json.loads(path.read_text(encoding="utf-8"))["url"] == "other"
    monkeypatch.setattr(mcp_address, "_pid_alive", lambda pid: False)
    assert mcp_address.publish("u", "t")
    assert json.loads(path.read_text(encoding="utf-8"))["url"] == "u"
    assert not path.with_name("mcp.json.lock").exists()


def test_publish_ignores_a_stale_lock(path):
    path.parent.mkdir(parents=True)
    lock = path.with_name("mcp.json.lock")
    lock.write_text("", encoding="utf-8")
    old = time.time() - 60
    os.utime(lock, (old, old))
    assert mcp_address.publish("u", "t")
    assert not lock.exists()


def test_publish_fails_while_a_fresh_lock_is_held(path, monkeypatch):
    monkeypatch.setattr(mcp_address, "LOCK_WAIT_SECONDS", 0.1)
    path.parent.mkdir(parents=True)
    lock = path.with_name("mcp.json.lock")
    lock.write_text("", encoding="utf-8")
    assert not mcp_address.publish("u", "t")
    assert not path.exists()
    assert lock.exists()


def test_clear_leaves_a_live_foreign_file(path):
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"url": "u", "token": "t", "pid": os.getpid() + 1}), encoding="utf-8")
    mcp_address.clear_address()
    assert path.exists()


_CHILD = """
import os, sys, time
from pathlib import Path
from xyplane import mcp_address
gate, done, out, name = (Path(arg) for arg in sys.argv[1:5])
while not gate.exists():
    time.sleep(0.001)
won = mcp_address.publish("url-" + name.name, "token-" + name.name)
out.write_text(f"{won} {os.getpid()}", encoding="utf-8")
while not done.exists():
    time.sleep(0.01)
"""


def test_concurrent_publish_has_exactly_one_winner(tmp_path):
    env = dict(os.environ, XYPLANE_MCP_ADDRESS=str(tmp_path / "cfg" / "mcp.json"))
    for round_number in range(5):
        gate, done = tmp_path / f"gate{round_number}", tmp_path / f"done{round_number}"
        outs = [tmp_path / f"out{round_number}-{i}" for i in range(3)]
        children = [subprocess.Popen([sys.executable, "-c", _CHILD, str(gate), str(done), str(out), f"c{i}"], env=env)
                    for i, out in enumerate(outs)]
        try:
            gate.write_text("", encoding="utf-8")
            deadline = time.monotonic() + 20
            while not all(out.exists() and out.read_text(encoding="utf-8") for out in outs):
                assert time.monotonic() < deadline
                time.sleep(0.01)
            reports = [out.read_text(encoding="utf-8").split() for out in outs]
            results = [report[0] == "True" for report in reports]
            assert results.count(True) == 1
            data = json.loads((tmp_path / "cfg" / "mcp.json").read_text(encoding="utf-8"))
            winner = results.index(True)
            assert data["url"] == f"url-c{winner}" and data["pid"] == int(reports[winner][1])
        finally:
            done.write_text("", encoding="utf-8")
            for child in children:
                child.wait(timeout=20)
        (tmp_path / "cfg" / "mcp.json").unlink()


def test_autostart_defaults_off_and_persists(tmp_path):
    store = QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)
    assert prefs.mcp_autostart(store) is False
    prefs.set_mcp_autostart(True, store)
    assert prefs.mcp_autostart(store) is True
    store.sync()
    again = QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)
    assert prefs.mcp_autostart(again) is True
    prefs.set_mcp_autostart(False, again)
    assert prefs.mcp_autostart(again) is False
